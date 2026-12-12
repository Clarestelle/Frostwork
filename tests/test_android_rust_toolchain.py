from pathlib import Path

import pytest

from tools.android_build.rust_android_env import (
    RustAndroidToolchainError,
    rust_android_environment,
)


def make_toolchain(root: Path, python_minor: str = "3.14", api: int = 29):
    ndk = root / "ndk"
    bin_dir = ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin"
    sysroot = ndk / "toolchains/llvm/prebuilt/linux-x86_64/sysroot"
    prefix = root / "cpython"
    include = prefix / "include" / f"python{python_minor}"
    lib = prefix / "lib"
    for path in (bin_dir, sysroot, include, lib):
        path.mkdir(parents=True, exist_ok=True)
    for name in (
        f"aarch64-linux-android{api}-clang",
        f"aarch64-linux-android{api}-clang++",
        "llvm-ar",
        "llvm-ranlib",
    ):
        (bin_dir / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (include / "Python.h").write_text("/* test header */\n", encoding="utf-8")
    (lib / f"libpython{python_minor}.so").write_bytes(b"test")
    return ndk, prefix


def test_rust_environment_uses_api_qualified_ndk_clang_for_all_cc_rs_spellings(tmp_path):
    ndk, prefix = make_toolchain(tmp_path)
    env = rust_android_environment(
        ndk=ndk, prefix=prefix, python_minor="3.14", api=29,
        base_env={"CPATH": "/host/include", "LIBRARY_PATH": "/host/lib", "KEEP": "yes"},
    )
    clang = str(ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang")
    clangxx = clang + "++"
    ar = str(ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-ar")
    assert env["CC"] == clang
    assert env["CC_aarch64-linux-android"] == clang
    assert env["CC_aarch64_linux_android"] == clang
    assert env["CXX_aarch64-linux-android"] == clangxx
    assert env["AR_aarch64_linux_android"] == ar
    assert env["CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER"] == clang
    assert f"-Lnative={prefix / 'lib'}" in env["CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"]
    assert "--max-page-size=16384" in env["CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"]
    assert env["ANDROID_API_LEVEL"] == "29"
    assert "--target=aarch64-linux-android29" not in env["CC"]
    assert env["PYO3_CROSS"] == "1"
    assert env["PYO3_CROSS_PYTHON_VERSION"] == "3.14"
    assert env["PYO3_CROSS_LIB_DIR"] == str(prefix / "lib")
    assert env["PYO3_CROSS_INCLUDE_DIR"] == str(prefix / "include/python3.14")
    assert "CPATH" not in env and "LIBRARY_PATH" not in env
    assert env["KEEP"] == "yes"


def test_rust_environment_rejects_missing_api_qualified_compiler(tmp_path):
    ndk, prefix = make_toolchain(tmp_path)
    (ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang").unlink()
    with pytest.raises(RustAndroidToolchainError, match="required Android"):
        rust_android_environment(ndk=ndk, prefix=prefix, python_minor="3.14", api=29)


def test_rust_environment_rejects_unsupported_python_and_api(tmp_path):
    ndk, prefix = make_toolchain(tmp_path)
    with pytest.raises(RustAndroidToolchainError, match="unsupported CPython"):
        rust_android_environment(ndk=ndk, prefix=prefix, python_minor="3.13", api=29)
    with pytest.raises(RustAndroidToolchainError, match="API"):
        rust_android_environment(ndk=ndk, prefix=prefix, python_minor="3.14", api=20)
