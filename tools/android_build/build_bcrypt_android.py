"""Build and audit the upstream bcrypt sdist with setuptools-rust for Android ARM64."""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from .audit_native_elf import ElfAuditError, audit_native_elf
from .build_native_probe import NativeBuildError, _dependency_closure, _run_readelf
from .pep517_android import AndroidPep517EnvironmentError, create_android_pep517_environment
from .pep517_runner import Pep517WheelBuildError, build_isolated_pep517_wheel
from .rust_android_env import rust_android_environment
from .source_artifacts import safe_extract_source_tarball


BCRYPT_VERSION = "5.1.0"
BCRYPT_SHA256 = "2af663381d5f8846b05b05b375ec6f86f6d483990f4b902e95cf287ed86a8e77"
BCRYPT_SOURCE_URL = (
    "https://files.pythonhosted.org/packages/56/71/"
    "ec2b7986aa3de83aa66d64a7e7d151efef639fba5d731b6cb2001d141b3b/"
    "bcrypt-5.1.0.tar.gz"
)
BCRYPT_ABI_TAG = "cp39-abi3"


def append_bcrypt_soname_rustflag(env: dict[str, str]) -> None:
    """Set the stable-ABI extension's ELF SONAME without losing 16 KiB alignment."""
    key = "CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"
    existing = env.get(key, "").strip()
    if not existing:
        raise NativeBuildError("Android Rust linker flags are missing")
    soname_flag = "-C link-arg=-Wl,-soname,_bcrypt.abi3.so"
    if soname_flag not in existing:
        env[key] = f"{existing} {soname_flag}"


def expected_bcrypt_wheel_name(api: int) -> str:
    return f"bcrypt-{BCRYPT_VERSION}-{BCRYPT_ABI_TAG}-android_{api}_arm64_v8a.whl"


def normalize_bcrypt_abi3_extension(wheel: str | Path) -> None:
    """Normalize setuptools-rust's host-qualified ABI3 member inside the wheel.

    setuptools-rust derives the extension filename from the build host's
    SOABI_PLATFORM even when the wheel itself is correctly tagged for Android.
    Rename only the archive member and regenerate its RECORD entry; the ELF
    SONAME and Android wheel tag remain unchanged.
    """
    wheel = Path(wheel)
    with zipfile.ZipFile(wheel, "r") as source:
        names = source.namelist()
        portable = "bcrypt/_bcrypt.abi3.so"
        candidates = [
            name for name in names
            if name.startswith("bcrypt/_bcrypt.abi3-") and name.endswith(".so")
        ]
        if portable in names:
            if candidates:
                raise NativeBuildError(
                    "bcrypt wheel contains both portable and host-qualified ABI3 extensions"
                )
            return
        if len(candidates) != 1:
            raise NativeBuildError(
                "cannot normalize bcrypt ABI3 extension; expected exactly one "
                f"host-qualified member, found {candidates!r}"
            )
        old_name = candidates[0]
        records = [name for name in names if name.endswith(".dist-info/RECORD")]
        if len(records) != 1:
            raise NativeBuildError(
                f"expected exactly one bcrypt wheel RECORD, found {records!r}"
            )
        record_name = records[0]
        extension_data = source.read(old_name)
        rows = list(csv.reader(io.StringIO(source.read(record_name).decode("utf-8"))))
        record_found = False
        for row in rows:
            if row and row[0] == old_name:
                digest = base64.urlsafe_b64encode(
                    hashlib.sha256(extension_data).digest()
                ).rstrip(b"=").decode("ascii")
                row[0] = portable
                row[1] = f"sha256={digest}"
                row[2] = str(len(extension_data))
                record_found = True
                break
        if not record_found:
            raise NativeBuildError(
                f"bcrypt wheel RECORD does not contain extension member {old_name!r}"
            )
        record_buffer = io.StringIO(newline="")
        writer = csv.writer(record_buffer, lineterminator="\\n")
        writer.writerows(rows)
        record_data = record_buffer.getvalue().encode("utf-8")

        temporary = wheel.with_name(wheel.name + ".normalized")
        try:
            with zipfile.ZipFile(temporary, "w") as destination:
                for info in source.infolist():
                    if info.filename == old_name:
                        destination.writestr(
                            zipfile.ZipInfo(portable, date_time=info.date_time),
                            extension_data,
                            compress_type=info.compress_type,
                        )
                    elif info.filename == record_name:
                        destination.writestr(
                            info, record_data, compress_type=info.compress_type
                        )
                    else:
                        destination.writestr(
                            info, source.read(info.filename),
                            compress_type=info.compress_type,
                        )
            os.replace(temporary, wheel)
        finally:
            if temporary.exists():
                temporary.unlink()

def prefer_portable_abi3_suffix(environment: dict[str, str], shim_dir: str | Path) -> None:
    """Keep CPython 3.15 host suffix discovery from leaking its platform into Android ABI3.

    CPython 3.15 adds platform-qualified ABI3 suffixes ahead of the portable
    .abi3.so suffix on the build host. setuptools-rust selects the first ABI3
    suffix it sees. Frostwork's cp39-abi3 Android wheel must remain loadable by
    CPython 3.14 as well, so the isolated PEP 517 process must prefer .abi3.so.
    """
    shim_dir = Path(shim_dir).resolve()
    shim_dir.mkdir(parents=True, exist_ok=True)
    sitecustomize = shim_dir / "sitecustomize.py"
    source = "\n".join([
        "import importlib.machinery",
        "import sysconfig",
        "_suffixes = importlib.machinery.EXTENSION_SUFFIXES",
        "if '.abi3.so' in _suffixes:",
        "    importlib.machinery.EXTENSION_SUFFIXES = [",
        "        '.abi3.so',",
        "        *(suffix for suffix in _suffixes if suffix != '.abi3.so'),",
        "    ]",
        "# setuptools derives its abi3 suffix from SOABI_PLATFORM, not this list.",
        "sysconfig.get_config_vars()['SOABI_PLATFORM'] = ''",
        "",
    ])
    sitecustomize.write_text(source, encoding="utf-8")
    existing = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = (
        str(shim_dir) + (os.pathsep + existing if existing else "")
    )




def _find_bcrypt_project(extracted: Path) -> Path:
    candidates = [
        path.parent for path in extracted.rglob("pyproject.toml")
        if (path.parent / "src" / "_bcrypt" / "Cargo.toml").is_file()
        and (path.parent / "src" / "_bcrypt" / "Cargo.lock").is_file()
        and (path.parent / "src" / "_bcrypt" / "src" / "lib.rs").is_file()
    ]
    if len(candidates) != 1:
        raise NativeBuildError(
            "bcrypt sdist must contain exactly one setuptools-rust project "
            "with Cargo.toml, Cargo.lock, and Rust sources; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def build_bcrypt_android(
    *,
    prefix: str | Path,
    ndk: str | Path,
    python_minor: str,
    api: int,
    source_archive: str | Path,
    output_dir: str | Path,
) -> Path:
    """Cross-build bcrypt's pinned upstream source through isolated PEP 517."""
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise NativeBuildError(f"unsupported CPython minor: {python_minor}")
    if api != 29:
        raise NativeBuildError("the initial Frostwork Android target is API 29")

    prefix, ndk = Path(prefix).resolve(), Path(ndk).resolve()
    source_archive = Path(source_archive).resolve()
    output_dir = Path(output_dir).resolve()
    if not source_archive.is_file():
        raise NativeBuildError(f"bcrypt source archive does not exist: {source_archive}")

    extension_suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    try:
        toolchain = create_android_pep517_environment(
            prefix=prefix, ndk=ndk, python_minor=python_minor,
            api=api, extension_suffix=extension_suffix,
        )
    except AndroidPep517EnvironmentError as exc:
        raise NativeBuildError(str(exc)) from exc

    try:
        env = rust_android_environment(
            ndk=ndk, prefix=prefix, python_minor=python_minor,
            api=api, base_env=toolchain.environment,
        )
    except ValueError as exc:
        raise NativeBuildError(str(exc)) from exc

    env.update({
        "CARGO_BUILD_TARGET": "aarch64-linux-android",
        "ANDROID_NDK_HOME": str(ndk),
        "ANDROID_NDK_ROOT": str(ndk),
        "PYO3_PYTHON": sys.executable,
        "SETUPTOOLS_RUST_CARGO_PROFILE": "release",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_CACHE_DIR": "1",
    })
    append_bcrypt_soname_rustflag(env)

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="frostwork-bcrypt-setuptools-rust-") as temporary:
        root = Path(temporary)
        if python_minor == "3.15":
            prefer_portable_abi3_suffix(env, root / "python-startup")
        extracted = root / "source"
        safe_extract_source_tarball(source_archive, extracted)
        project = _find_bcrypt_project(extracted)
        wheelhouse = root / "wheelhouse"
        try:
            wheel = build_isolated_pep517_wheel(
                project=project,
                wheelhouse=wheelhouse,
                environment=env,
                pip_args=(
                    "--config-settings",
                    "--build-option=--plat-name=android_29_arm64_v8a "
                    "--py-limited-api=cp39",
                ),
            )
        except Pep517WheelBuildError as exc:
            raise NativeBuildError(str(exc)) from exc

        normalize_bcrypt_abi3_extension(wheel)

        expected_wheel = expected_bcrypt_wheel_name(api)
        if wheel.name != expected_wheel:
            raise NativeBuildError(
                f"setuptools-rust produced unexpected wheel; expected "
                f"{expected_wheel}, got {wheel.name}"
            )

        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise NativeBuildError("bcrypt wheel contains duplicate ZIP paths")
            metadata_files = [name for name in names if name.endswith(".dist-info/WHEEL")]
            extensions = [name for name in names if name.endswith("/_bcrypt.abi3.so")]
            extension_candidates = [
                name for name in names
                if name.endswith(".so") and "bcrypt" in name.lower()
            ]
            if len(metadata_files) != 1:
                raise NativeBuildError(
                    "unexpected bcrypt wheel WHEEL metadata entries: "
                    f"{metadata_files!r}"
                )
            if len(extensions) != 1:
                raise NativeBuildError(
                    "unexpected bcrypt wheel ABI3 extension entries: "
                    "expected exactly one bcrypt/_bcrypt.abi3.so; "
                    f"matching candidates={extension_candidates!r}"
                )
            metadata = archive.read(metadata_files[0]).decode("utf-8")
            expected_tag = f"Tag: {BCRYPT_ABI_TAG}-android_{api}_arm64_v8a"
            if expected_tag not in metadata:
                raise NativeBuildError(f"bcrypt WHEEL metadata is missing {expected_tag}")
            extension_name = extensions[0]
            extension_data = archive.read(extension_name)

        extracted_extension = root / Path(extension_name).name
        extracted_extension.write_bytes(extension_data)
        dynamic = _run_readelf(toolchain.readelf, "-d", "-W", target=extracted_extension)
        symbols = _run_readelf(toolchain.readelf, "--dyn-syms", "-W", target=extracted_extension)
        needed = re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]", dynamic)
        dependency_symbols = _dependency_closure(
            readelf=toolchain.readelf,
            libpython=toolchain.libpython,
            lib_dir=toolchain.lib_dir,
            ndk_sysroot=toolchain.sysroot,
            api=api,
            initial_needed=needed,
        )
        try:
            report = audit_native_elf(
                elf_data=extension_data,
                dynamic=dynamic,
                dynamic_symbols=symbols,
                filename=Path(extension_name).name,
                expected_libpython=f"libpython{python_minor}.so",
                declared_android_api=api,
                dependency_symbol_tables=dependency_symbols,
                minimum_load_alignment=16384,
            )
        except (ValueError, ElfAuditError) as exc:
            raise NativeBuildError(str(exc)) from exc

        report.update({
            "package": "bcrypt",
            "version": BCRYPT_VERSION,
            "source_sha256": BCRYPT_SHA256,
            "source_language": "rust-pyo3",
            "build_backend": "setuptools.build_meta + setuptools-rust",
            "build_isolation": True,
            "python_abi": BCRYPT_ABI_TAG,
            "rust_target": "aarch64-linux-android",
            "wheel": wheel.name,
        })
        print("FROSTWORK_BCRYPT_ANDROID_WHEEL=" + json.dumps(report, sort_keys=True))
        destination = output_dir / wheel.name
        shutil.copy2(wheel, destination)

    print(f"FROSTWORK_BCRYPT_WHEEL_PATH={destination}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=29)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    build_bcrypt_android(
        prefix=args.prefix, ndk=args.ndk, python_minor=args.python_minor,
        api=args.api, source_archive=args.source_archive, output_dir=args.output_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
