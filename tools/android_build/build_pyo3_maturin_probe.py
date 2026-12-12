"""Build and audit a PyO3 extension through Maturin's isolated PEP 517 backend."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .audit_native_elf import ElfAuditError, audit_native_elf
from .build_native_probe import _dependency_closure, _run_readelf, NativeBuildError
from .rust_android_env import rust_android_environment


def append_extension_soname_rustflag(env: dict[str, str], extension_filename: str) -> None:
    """Set a deterministic DT_SONAME matching the importable extension filename."""
    if "/" in extension_filename or "\\" in extension_filename or not extension_filename.endswith(".so"):
        raise NativeBuildError("extension SONAME must be a plain .so filename")
    key = "CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"
    existing = env.get(key, "").strip()
    if not existing:
        raise NativeBuildError("Android Rust linker flags are missing")
    env[key] = f"{existing} -C link-arg=-Wl,-soname,{extension_filename}"


def build_pyo3_maturin_probe(*, prefix: str | Path, ndk: str | Path,
                             python_minor: str, api: int, extension_suffix: str,
                             project: str | Path, output_dir: str | Path) -> Path:
    """Cross-build the PyO3 fixture using an isolated Maturin PEP 517 build."""
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise NativeBuildError(f"unsupported CPython minor: {python_minor}")
    if api != 29:
        raise NativeBuildError("the initial Frostwork Android wheel target is fixed at API 29")
    expected_suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    if extension_suffix != expected_suffix:
        raise NativeBuildError("extension suffix does not match the target Android CPython ABI")
    if f"{sys.version_info.major}.{sys.version_info.minor}" != python_minor:
        raise NativeBuildError("PEP 517 build host Python must match the target CPython minor")

    prefix, ndk = Path(prefix).resolve(), Path(ndk).resolve()
    project, output_dir = Path(project).resolve(), Path(output_dir).resolve()
    include_dir = prefix / "include" / f"python{python_minor}"
    lib_dir = prefix / "lib"
    libpython = lib_dir / f"libpython{python_minor}.so"
    prebuilt = ndk / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64"
    readelf = prebuilt / "bin" / "llvm-readelf"
    required = (include_dir / "Python.h", libpython, prebuilt / "sysroot", readelf,
                project / "pyproject.toml", project / "Cargo.toml", project / "src" / "lib.rs")
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise NativeBuildError("required PyO3/Maturin build input is missing: " + ", ".join(missing))

    try:
        env = rust_android_environment(ndk=ndk, prefix=prefix,
                                       python_minor=python_minor, api=api)
    except ValueError as exc:
        raise NativeBuildError(str(exc)) from exc
    env.update({
        "CARGO_BUILD_TARGET": "aarch64-linux-android",
        "ANDROID_NDK_HOME": str(ndk),
        "ANDROID_NDK_ROOT": str(ndk),
        "PYO3_PYTHON": sys.executable,
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "MATURIN_NO_INSTALL_RUST": "1",
    })

    append_extension_soname_rustflag(
        env, f"frostwork_pyo3_probe{extension_suffix}"
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="frostwork-pyo3-maturin-") as temporary:
        wheelhouse = Path(temporary) / "wheelhouse"
        wheelhouse.mkdir()
        command = [sys.executable, "-m", "pip", "wheel", "--no-deps",
                   "--wheel-dir", str(wheelhouse), str(project)]
        subprocess.run(command, env=env, check=True, text=True)
        wheels = list(wheelhouse.glob("*.whl"))
        abi = python_minor.replace(".", "")
        expected_wheel = (f"frostwork_pyo3_probe-0.1.0-cp{abi}-cp{abi}-"
                          f"android_{api}_arm64_v8a.whl")
        if len(wheels) != 1 or wheels[0].name != expected_wheel:
            raise NativeBuildError(
                f"Maturin produced unexpected wheel(s); expected {expected_wheel}, "
                f"got {[path.name for path in wheels]}"
            )

        wheel = wheels[0]
        with zipfile.ZipFile(wheel) as archive:
            metadata_files = [name for name in archive.namelist()
                              if name.endswith(".dist-info/WHEEL")]
            extensions = [name for name in archive.namelist()
                          if name.endswith(extension_suffix)]
            if len(metadata_files) != 1 or len(extensions) != 1:
                raise NativeBuildError("Maturin wheel must contain one WHEEL file and one ABI-matched extension")
            metadata = archive.read(metadata_files[0]).decode("utf-8")
            expected_tag = f"Tag: cp{abi}-cp{abi}-android_{api}_arm64_v8a"
            if expected_tag not in metadata:
                raise NativeBuildError(f"Maturin WHEEL metadata is missing {expected_tag}")
            extension_name = extensions[0]
            extension_data = archive.read(extension_name)

        extracted = Path(temporary) / Path(extension_name).name
        extracted.write_bytes(extension_data)
        dynamic = _run_readelf(readelf, "-d", "-W", target=extracted)
        symbols = _run_readelf(readelf, "--dyn-syms", "-W", target=extracted)
        needed = re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]", dynamic)
        dependency_symbols = _dependency_closure(
            readelf=readelf, libpython=libpython, lib_dir=lib_dir,
            ndk_sysroot=prebuilt / "sysroot", api=api, initial_needed=needed)
        try:
            report = audit_native_elf(
                elf_data=extension_data, dynamic=dynamic, dynamic_symbols=symbols,
                filename=Path(extension_name).name,
                expected_libpython=f"libpython{python_minor}.so",
                declared_android_api=api, dependency_symbol_tables=dependency_symbols,
                minimum_load_alignment=16384)
        except (ValueError, ElfAuditError) as exc:
            raise NativeBuildError(str(exc)) from exc
        report.update({"source_language": "rust-pyo3",
                       "build_backend": "maturin==1.15.0 (PEP 517)",
                       "build_isolation": True, "wheel": wheel.name,
                       "rust_target": "aarch64-linux-android"})
        print("FROSTWORK_PYO3_MATURIN_ANDROID_WHEEL=" + json.dumps(report, sort_keys=True))
        destination = output_dir / wheel.name
        destination.write_bytes(wheel.read_bytes())
    print(f"FROSTWORK_PYO3_MATURIN_WHEEL_PATH={destination}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=29)
    parser.add_argument("--extension-suffix", required=True)
    parser.add_argument("--project", default="tests/fixtures/pyo3_maturin_probe")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    build_pyo3_maturin_probe(prefix=args.prefix, ndk=args.ndk,
                             python_minor=args.python_minor, api=args.api,
                             extension_suffix=args.extension_suffix,
                             project=args.project, output_dir=args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
