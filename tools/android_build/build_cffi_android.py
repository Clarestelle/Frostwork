"""Build the pinned CFFI source distribution for Android ARM64 CPython."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import shlex
import tempfile
import zipfile
from pathlib import Path

from .audit_native_elf import ElfAuditError, audit_native_elf
from .build_native_probe import NativeBuildError, _dependency_closure, _run_readelf
from .pep517_android import AndroidPep517EnvironmentError, create_android_pep517_environment
from .pep517_runner import Pep517WheelBuildError, build_isolated_pep517_wheel
from .source_artifacts import safe_extract_source_tarball, verify_sha256

CFFI_VERSION = "2.1.1"
CFFI_SOURCE_URL = "https://files.pythonhosted.org/packages/source/c/cffi/cffi-2.1.1.tar.gz"
CFFI_SHA256 = "dd31f52ea1086513bb9df30f8fcee9b8918323ae067a3d5b78bc826a000712be"


class CffiBuildError(NativeBuildError):
    """Invalid or incomplete CFFI Android build."""


def _find_source(root: Path) -> Path:
    candidates = [
        path.parent for path in root.rglob("setup.py")
        if path.is_file() and (path.parent / "pyproject.toml").is_file()
        and (path.parent / "src/c/_cffi_backend.c").is_file()
    ]
    if len(candidates) != 1:
        raise CffiBuildError(
            "CFFI source archive must contain exactly one complete 2.1.1 tree; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def _patch_cffi_project(project: Path) -> None:
    """Add a pinned wheel build dependency and Android-specific setuptools commands."""
    pyproject = project / "pyproject.toml"
    pyproject_text = pyproject.read_text(encoding="utf-8")
    build_requires = (
        'requires = [\n'
        '    # Required for PEP 639 support\n'
        '    "setuptools >= 77.0.3"\n'
        ']'
    )
    target_requires = (
        'requires = [\n'
        '    # Required for PEP 639 support\n'
        '    "setuptools >= 77.0.3",\n'
        '    "wheel==0.45.1"\n'
        ']'
    )
    if build_requires in pyproject_text:
        pyproject.write_text(pyproject_text.replace(build_requires, target_requires, 1), encoding="utf-8")
    elif target_requires not in pyproject_text:
        raise CffiBuildError("CFFI pyproject.toml build-system anchor changed; refusing an unsafe patch")

    setup_py = project / "setup.py"
    setup_text = setup_py.read_text(encoding="utf-8")
    import_anchor = (
        "if __name__ == '__main__':\n"
        "    from setuptools import setup, Distribution, Extension\n"
    )
    android_commands = import_anchor + r'''
    import os
    import shlex
    from setuptools.command.build_ext import build_ext
    from wheel.bdist_wheel import bdist_wheel

    class AndroidBuildExt(build_ext):
        def finalize_options(self):
            super().finalize_options()
            self.include_dirs = []
            self.library_dirs = []
            self.rpath = []

        def build_extensions(self):
            cc = shlex.split(os.environ["FROSTWORK_ANDROID_CC"])
            linker = shlex.split(os.environ["FROSTWORK_ANDROID_LINKER"])
            target_includes = list(include_dirs) + [os.environ["FROSTWORK_ANDROID_INCLUDE"]]
            target_libraries = list(library_dirs) + [os.environ["FROSTWORK_ANDROID_LIBFFI_LIB"]]
            self.compiler.set_executable("compiler", cc)
            self.compiler.set_executable("compiler_so", cc + ["-fPIC"])
            self.compiler.set_executable("linker_so", linker)
            self.compiler.include_dirs = target_includes
            self.compiler.library_dirs = target_libraries
            self.compiler.runtime_library_dirs = []
            suffix = os.environ["FROSTWORK_ANDROID_EXTENSION_SUFFIX"]
            soname = "_cffi_backend" + suffix
            for extension in self.extensions:
                extension.include_dirs = target_includes
                extension.library_dirs = target_libraries
                extension.runtime_library_dirs = []
                extension.extra_compile_args = list(extension.extra_compile_args or []) + ["-O2", "-fPIC"]
                extension.extra_link_args = list(extension.extra_link_args or []) + [
                    "-Wl,-z,max-page-size=16384", "-Wl,-soname," + soname
                ]
            super().build_extensions()

        def get_ext_filename(self, fullname):
            if fullname != "_cffi_backend":
                raise RuntimeError("unexpected CFFI extension module: " + fullname)
            return fullname + os.environ["FROSTWORK_ANDROID_EXTENSION_SUFFIX"]

    class AndroidBdistWheel(bdist_wheel):
        def get_tag(self):
            cp_tag = "cp" + os.environ["FROSTWORK_ANDROID_PYTHON_MINOR"].replace(".", "")
            return cp_tag, cp_tag, os.environ["FROSTWORK_ANDROID_PLATFORM_TAG"]
'''
    if import_anchor in setup_text:
        setup_text = setup_text.replace(import_anchor, android_commands, 1)
    elif "class AndroidBuildExt(build_ext):" not in setup_text:
        raise CffiBuildError("CFFI setup.py import anchor changed; refusing an unsafe patch")

    setup_anchor = "        ext_modules=[Extension(\n"
    setup_replacement = (
        '        cmdclass={"build_ext": AndroidBuildExt, "bdist_wheel": AndroidBdistWheel},\n'
        + setup_anchor
    )
    if setup_anchor in setup_text:
        setup_text = setup_text.replace(setup_anchor, setup_replacement, 1)
    elif 'cmdclass={"build_ext": AndroidBuildExt, "bdist_wheel": AndroidBdistWheel}' not in setup_text:
        raise CffiBuildError("CFFI setup() extension anchor changed; refusing an unsafe patch")
    setup_py.write_text(setup_text, encoding="utf-8")


def _validate_wheel(wheel: Path, *, python_minor: str, api: int) -> str:
    cp_tag = "cp" + python_minor.replace(".", "")
    platform_tag = f"android_{api}_arm64_v8a"
    expected_name = f"cffi-{CFFI_VERSION}-{cp_tag}-{cp_tag}-{platform_tag}.whl"
    if wheel.name != expected_name:
        raise CffiBuildError(f"unexpected CFFI wheel filename: {wheel.name}; expected {expected_name}")
    suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    try:
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise CffiBuildError("CFFI wheel contains duplicate ZIP paths")
            extensions = [name for name in names if name.endswith(".so")]
            if extensions != ["_cffi_backend" + suffix]:
                raise CffiBuildError(f"CFFI wheel has unexpected native extensions: {extensions}")
            wheel_files = [name for name in names if name.endswith(".dist-info/WHEEL")]
            metadata_files = [name for name in names if name.endswith(".dist-info/METADATA")]
            if len(wheel_files) != 1 or len(metadata_files) != 1:
                raise CffiBuildError("CFFI wheel must contain exactly one WHEEL and METADATA file")
            wheel_metadata = archive.read(wheel_files[0]).decode("utf-8")
            package_metadata = archive.read(metadata_files[0]).decode("utf-8")
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        raise CffiBuildError(f"cannot inspect CFFI wheel: {exc}") from exc
    expected_tag = f"Tag: {cp_tag}-{cp_tag}-{platform_tag}"
    if wheel_metadata.count(expected_tag) != 1:
        raise CffiBuildError("CFFI wheel WHEEL metadata does not match its Android CPython tag")
    if not re.search(r"(?m)^Name: cffi$", package_metadata, re.IGNORECASE):
        raise CffiBuildError("CFFI wheel metadata has an unexpected package name")
    if not re.search(rf"(?m)^Version: {re.escape(CFFI_VERSION)}$", package_metadata):
        raise CffiBuildError("CFFI wheel metadata has an unexpected package version")
    return extensions[0]


def build_cffi_android(
    *, prefix: str | Path, libffi_prefix: str | Path, ndk: str | Path,
    python_minor: str, api: int, extension_suffix: str,
    source_archive: str | Path, output_dir: str | Path,
) -> Path:
    """Build CFFI against the pinned Android libffi archive and audit its ELF extension."""
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise CffiBuildError("only CPython 3.14/3.15 are enabled")
    if api != 29:
        raise CffiBuildError("initial Android target is API 29")
    source_archive = Path(source_archive).resolve()
    prefix, libffi_prefix, ndk = (
        Path(prefix).resolve(), Path(libffi_prefix).resolve(), Path(ndk).resolve()
    )
    if not source_archive.is_file():
        raise CffiBuildError(f"CFFI source archive does not exist: {source_archive}")
    try:
        verify_sha256(source_archive, CFFI_SHA256)
    except ValueError as exc:
        raise CffiBuildError(str(exc)) from exc

    libffi_archive = libffi_prefix / "lib/libffi.a"
    libffi_pc = libffi_prefix / "lib/pkgconfig/libffi.pc"
    libffi_header = libffi_prefix / "include/ffi.h"
    target_header = libffi_prefix / "include/ffitarget.h"
    missing = [str(path) for path in (libffi_archive, libffi_pc, libffi_header, target_header)
               if not path.is_file()]
    if missing:
        raise CffiBuildError("pinned Android libffi installation is incomplete: " + ", ".join(missing))
    if (libffi_prefix / "lib/libffi.so").exists():
        raise CffiBuildError("CFFI must link the pinned static libffi archive, not a shared host library")

    try:
        toolchain = create_android_pep517_environment(
            prefix=prefix, ndk=ndk, python_minor=python_minor,
            api=api, extension_suffix=extension_suffix,
        )
    except AndroidPep517EnvironmentError as exc:
        raise CffiBuildError(str(exc)) from exc

    target = f"--target=aarch64-linux-android{api}"
    linker = (
        f"{toolchain.clang} {target} -shared -Wl,--no-undefined "
        f"-Wl,-z,max-page-size=16384 -Wl,--no-as-needed "
        f"-L{toolchain.lib_dir} -lpython{python_minor}"
    )
    environment = dict(toolchain.environment)
    environment.update({
        "FROSTWORK_ANDROID_CC": f"{toolchain.clang} {target}",
        "FROSTWORK_ANDROID_LINKER": linker,
        "FROSTWORK_ANDROID_LIBFFI_LIB": str(libffi_prefix / "lib"),
        "PKG_CONFIG_PATH": str(libffi_prefix / "lib/pkgconfig"),
        "PKG_CONFIG_LIBDIR": str(libffi_prefix / "lib/pkgconfig"),
        "CPPFLAGS": f"-I{toolchain.include_dir} -I{libffi_prefix / 'include'}",
        "CFLAGS": "-O2 -fPIC",
        "LDSHARED": linker,
        "LDCXXSHARED": linker,
        "LDFLAGS": "",
        "LD_RUN_PATH": "",
        "PIP_NO_CACHE_DIR": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    })
    environment.pop("PKG_CONFIG_SYSROOT_DIR", None)
    environment.pop("PKG_CONFIG_SYSTEM_INCLUDE_PATH", None)
    environment.pop("PKG_CONFIG_SYSTEM_LIBRARY_PATH", None)

    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="frostwork-cffi-") as temporary:
        root = Path(temporary)
        extracted = root / "source"
        safe_extract_source_tarball(source_archive, extracted)
        project = _find_source(extracted)
        _patch_cffi_project(project)
        wheelhouse = root / "wheelhouse"
        try:
            wheel = build_isolated_pep517_wheel(
                project=project, wheelhouse=wheelhouse, environment=environment,
            )
        except Pep517WheelBuildError as exc:
            raise CffiBuildError(str(exc)) from exc
        extension = _validate_wheel(wheel, python_minor=python_minor, api=api)
        with zipfile.ZipFile(wheel) as archive:
            extension_data = archive.read(extension)
        elf = root / Path(extension).name
        elf.write_bytes(extension_data)
        dynamic = _run_readelf(toolchain.readelf, "-d", "-W", target=elf)
        symbols = _run_readelf(toolchain.readelf, "--dyn-syms", "-W", target=elf)
        needed = re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]", dynamic)
        dependencies = _dependency_closure(
            readelf=toolchain.readelf, libpython=toolchain.libpython,
            lib_dir=toolchain.lib_dir, ndk_sysroot=toolchain.sysroot, api=api,
            initial_needed=needed,
        )
        try:
            report = audit_native_elf(
                elf_data=extension_data, dynamic=dynamic, dynamic_symbols=symbols,
                filename=Path(extension).name,
                expected_libpython=f"libpython{python_minor}.so",
                declared_android_api=api,
                dependency_symbol_tables=dependencies,
                minimum_load_alignment=16384,
            )
        except (ValueError, ElfAuditError) as exc:
            raise CffiBuildError(str(exc)) from exc
        report.update({
            "package": "cffi",
            "version": CFFI_VERSION,
            "native_dependency": "libffi 3.4.4 static",
            "build_backend": "setuptools.build_meta (PEP 517 isolated)",
            "build_isolation": True,
            "wheel": wheel.name,
        })
        print("FROSTWORK_CFFI_ANDROID_WHEEL=" + json.dumps(report, sort_keys=True))
        destination = output_dir / wheel.name
        shutil.copy2(wheel, destination)
    print(f"FROSTWORK_CFFI_WHEEL_PATH={destination}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True, help="Official Android CPython prefix")
    parser.add_argument("--libffi-prefix", required=True, help="Pinned Android libffi install prefix")
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=29)
    parser.add_argument("--extension-suffix", required=True)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    build_cffi_android(
        prefix=args.prefix, libffi_prefix=args.libffi_prefix, ndk=args.ndk,
        python_minor=args.python_minor, api=args.api,
        extension_suffix=args.extension_suffix, source_archive=args.source_archive,
        output_dir=args.output_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
