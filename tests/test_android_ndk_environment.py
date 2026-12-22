from pathlib import Path

import pytest

from tools.android_build.ndk_environment import (
    AndroidNdkEnvironmentError,
    create_android_ndk_environment,
)


def make_ndk(root: Path, api: int = 24):
    ndk = root / "ndk"
    toolchain = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    bin_dir = toolchain / "bin"
    sysroot = toolchain / "sysroot"
    bin_dir.mkdir(parents=True)
    sysroot.mkdir()
    for name in (
        f"aarch64-linux-android{api}-clang",
        f"aarch64-linux-android{api}-clang++",
        "llvm-ar",
        "llvm-ranlib",
        "llvm-strip",
        "llvm-nm",
    ):
        (bin_dir / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return ndk


def test_ndk_environment_uses_api_qualified_arm64_tools_and_private_prefix(tmp_path):
    ndk = make_ndk(tmp_path)
    prefix = tmp_path / "prefix"
    env = create_android_ndk_environment(
        ndk=ndk,
        prefix=prefix,
        api=24,
        base_environment={
            "CPATH": "/host/include",
            "LIBRARY_PATH": "/host/lib",
            "PKG_CONFIG_PATH": "/host/pkgconfig",
            "KEEP": "yes",
        },
    )

    assert env.target == "aarch64-linux-android"
    assert env.api == 24
    assert env.clang.name == "aarch64-linux-android24-clang"
    assert env.clangxx.name == "aarch64-linux-android24-clang++"
    assert env.environment["CC"] == str(env.clang)
    assert env.environment["CXX"] == str(env.clangxx)
    assert env.environment["AR"].endswith("/llvm-ar")
    assert env.environment["RANLIB"].endswith("/llvm-ranlib")
    assert env.environment["STRIP"].endswith("/llvm-strip")
    assert env.environment["NM"].endswith("/llvm-nm")
    assert env.environment["CMAKE_ANDROID_ARCH_ABI"] == "arm64-v8a"
    assert env.environment["CMAKE_ANDROID_API"] == "24"
    assert env.environment["ANDROID_API_LEVEL"] == "24"
    assert "-Wl,-z,max-page-size=16384" in env.environment["LDFLAGS"]
    assert env.environment["PKG_CONFIG_LIBDIR"] == (
        f"{prefix.resolve() / 'lib/pkgconfig'}:"
        f"{prefix.resolve() / 'share/pkgconfig'}"
    )
    assert "CPATH" not in env.environment
    assert "LIBRARY_PATH" not in env.environment
    assert "PKG_CONFIG_PATH" not in env.environment
    assert env.environment["KEEP"] == "yes"


def test_ndk_environment_rejects_api_below_project_minimum(tmp_path):
    ndk = make_ndk(tmp_path)
    with pytest.raises(AndroidNdkEnvironmentError, match="API"):
        create_android_ndk_environment(ndk=ndk, prefix=tmp_path / "prefix", api=23)


def test_ndk_environment_rejects_unknown_host_tag(tmp_path):
    ndk = make_ndk(tmp_path)
    with pytest.raises(AndroidNdkEnvironmentError, match="host tag"):
        create_android_ndk_environment(
            ndk=ndk,
            prefix=tmp_path / "prefix",
            host_tag="darwin-arm64",
        )


def test_ndk_environment_fails_closed_when_tool_is_missing(tmp_path):
    ndk = make_ndk(tmp_path)
    tool = (
        ndk
        / "toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-ar"
    )
    tool.unlink()
    with pytest.raises(AndroidNdkEnvironmentError, match="required Android NDK"):
        create_android_ndk_environment(ndk=ndk, prefix=tmp_path / "prefix")
