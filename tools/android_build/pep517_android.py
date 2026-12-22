"""Shared Android ARM64 toolchain setup for isolated PEP 517 builds."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


class AndroidPep517EnvironmentError(RuntimeError):
    """Raised when the Android PEP 517 cross-build environment is invalid."""


@dataclass(frozen=True)
class AndroidPep517Environment:
    """Resolved Android toolchain paths and a clean environment for a PEP 517 backend."""

    environment: dict[str, str]
    include_dir: Path
    lib_dir: Path
    libpython: Path
    clang: Path
    clangxx: Path
    readelf: Path
    sysroot: Path


_HOST_PATH_VARIABLES = ("CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH")


def create_android_pep517_environment(
    *,
    prefix: str | Path,
    ndk: str | Path,
    python_minor: str,
    api: int,
    extension_suffix: str,
    base_environment: dict[str, str] | None = None,
) -> AndroidPep517Environment:
    """Create the common target compiler environment without project-specific assumptions.

    The host interpreter must match the target CPython minor because pip's isolated
    PEP 517 backend executes on the host while producing a target-specific wheel.
    """
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise AndroidPep517EnvironmentError(f"unsupported CPython minor: {python_minor}")
    if api != 24:
        raise AndroidPep517EnvironmentError(
            "the official CPython Android runtime wheel target is fixed at API 24"
        )
    expected_suffix = (
        f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    )
    if extension_suffix != expected_suffix:
        raise AndroidPep517EnvironmentError(
            "extension suffix does not match the target Android CPython ABI"
        )
    host_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    if host_minor != python_minor:
        raise AndroidPep517EnvironmentError(
            "PEP 517 build host Python must match the target CPython minor"
        )

    prefix = Path(prefix).resolve()
    ndk = Path(ndk).resolve()
    include_dir = prefix / "include" / f"python{python_minor}"
    lib_dir = prefix / "lib"
    libpython = lib_dir / f"libpython{python_minor}.so"
    prebuilt = ndk / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64"
    bin_dir = prebuilt / "bin"
    clang = bin_dir / "clang"
    clangxx = bin_dir / "clang++"
    readelf = bin_dir / "llvm-readelf"
    sysroot = prebuilt / "sysroot"

    required = (
        include_dir / "Python.h",
        libpython,
        clang,
        clangxx,
        readelf,
        sysroot,
    )
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise AndroidPep517EnvironmentError(
            "required Android PEP 517 build input is missing: " + ", ".join(missing)
        )

    target = f"--target=aarch64-linux-android{api}"
    # Android's embedded CPython model requires each extension to carry an
    # explicit DT_NEEDED dependency on the matching libpython SONAME. Keep
    # --no-as-needed before -lpython so LLD retains that dependency even when
    # a particular extension's symbol references are optimized or indirect.
    linker = (
        f"{clangxx} {target} -shared -stdlib=libc++ -static-libstdc++ "
        "-Wl,--no-undefined -Wl,-z,max-page-size=16384 "
        f"-Wl,--no-as-needed -L{lib_dir} -lpython{python_minor}"
    )
    environment = dict(os.environ if base_environment is None else base_environment)
    environment.update(
        {
            "CC": f"{clang} {target}",
            "CXX": f"{clangxx} {target} -stdlib=libc++",
            "LDSHARED": linker,
            "LDCXXSHARED": linker,
            "FROSTWORK_ANDROID_CXX": f"{clangxx} {target} -stdlib=libc++",
            "FROSTWORK_ANDROID_LINKER": linker,
            "FROSTWORK_ANDROID_PYTHON_MINOR": python_minor,
            "FROSTWORK_ANDROID_API": str(api),
            "FROSTWORK_ANDROID_PLATFORM_TAG": f"android_{api}_arm64_v8a",
            "FROSTWORK_ANDROID_EXTENSION_SUFFIX": extension_suffix,
            "FROSTWORK_ANDROID_INCLUDE": str(include_dir),
            "FROSTWORK_ANDROID_LIB": str(lib_dir),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "LDFLAGS": "",
            "LD_RUN_PATH": "",
        }
    )
    for variable in _HOST_PATH_VARIABLES:
        environment.pop(variable, None)

    return AndroidPep517Environment(
        environment=environment,
        include_dir=include_dir,
        lib_dir=lib_dir,
        libpython=libpython,
        clang=clang,
        clangxx=clangxx,
        readelf=readelf,
        sysroot=sysroot,
    )
