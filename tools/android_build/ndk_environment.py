"""Shared Android NDK environment for Frostwork-owned source builds."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class AndroidNdkEnvironmentError(ValueError):
    """Raised when the pinned Android NDK toolchain is incomplete or invalid."""


@dataclass(frozen=True)
class AndroidNdkEnvironment:
    """Resolved NDK tools and an isolated target environment."""

    environment: dict[str, str]
    target: str
    api: int
    sysroot: Path
    clang: Path
    clangxx: Path


def create_android_ndk_environment(
    *,
    ndk: str | Path,
    prefix: str | Path,
    api: int = 29,
    host_tag: str = "linux-x86_64",
    base_environment: Mapping[str, str] | None = None,
) -> AndroidNdkEnvironment:
    """Configure API-qualified NDK tools for Android ARM64 dependency builds.

    The prefix is the private installation root for target dependencies. Host
    include/library paths and host pkg-config search paths are deliberately
    excluded so configure scripts cannot accidentally link host artifacts.
    """
    if type(api) is not int or api < 29:
        raise AndroidNdkEnvironmentError("Android API must be an integer >= 29")
    if host_tag != "linux-x86_64":
        raise AndroidNdkEnvironmentError(
            f"unsupported NDK host tag: {host_tag}"
        )

    ndk = Path(ndk).resolve()
    prefix = Path(prefix).resolve()
    toolchain = ndk / "toolchains" / "llvm" / "prebuilt" / host_tag
    bin_dir = toolchain / "bin"
    target = "aarch64-linux-android"
    clang = bin_dir / f"{target}{api}-clang"
    clangxx = bin_dir / f"{target}{api}-clang++"
    tools = {
        "AR": bin_dir / "llvm-ar",
        "RANLIB": bin_dir / "llvm-ranlib",
        "STRIP": bin_dir / "llvm-strip",
        "NM": bin_dir / "llvm-nm",
    }
    sysroot = toolchain / "sysroot"
    required = (clang, clangxx, sysroot, *tools.values())
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise AndroidNdkEnvironmentError(
            "required Android NDK input is missing: " + ", ".join(missing)
        )

    cflags = "-O2 -fPIC"
    ldflags = "-Wl,-z,max-page-size=16384"
    pkg_config_dirs = (
        prefix / "lib" / "pkgconfig",
        prefix / "share" / "pkgconfig",
    )
    environment = dict(os.environ if base_environment is None else base_environment)
    environment.update(
        {
            "CC": str(clang),
            "CXX": str(clangxx),
            "CFLAGS": cflags,
            "CXXFLAGS": cflags,
            "CPPFLAGS": f"-I{prefix / 'include'}",
            "LDFLAGS": f"-L{prefix / 'lib'} {ldflags}",
            "PKG_CONFIG_LIBDIR": os.pathsep.join(str(path) for path in pkg_config_dirs),
            "PKG_CONFIG_SYSROOT_DIR": str(sysroot),
            "ANDROID_NDK_HOME": str(ndk),
            "ANDROID_NDK_ROOT": str(ndk),
            "ANDROID_API_LEVEL": str(api),
            "FROSTWORK_ANDROID_API": str(api),
            "FROSTWORK_ANDROID_TARGET": target,
            "FROSTWORK_ANDROID_PREFIX": str(prefix),
            "CMAKE_SYSTEM_NAME": "Android",
            "CMAKE_ANDROID_ARCH_ABI": "arm64-v8a",
            "CMAKE_ANDROID_API": str(api),
            "CMAKE_SYSROOT": str(sysroot),
            "CMAKE_C_COMPILER": str(clang),
            "CMAKE_CXX_COMPILER": str(clangxx),
            "CMAKE_AR": str(tools["AR"]),
            "CMAKE_RANLIB": str(tools["RANLIB"]),
            "CMAKE_STRIP": str(tools["STRIP"]),
        }
    )
    for name, path in tools.items():
        environment[name] = str(path)

    for name in (
        "CPATH",
        "C_INCLUDE_PATH",
        "CPLUS_INCLUDE_PATH",
        "LIBRARY_PATH",
        "PKG_CONFIG_PATH",
    ):
        environment.pop(name, None)

    return AndroidNdkEnvironment(
        environment=environment,
        target=target,
        api=api,
        sysroot=sysroot,
        clang=clang,
        clangxx=clangxx,
    )
