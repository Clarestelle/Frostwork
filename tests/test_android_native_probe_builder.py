from pathlib import Path

import pytest

from tools.android_build.build_native_probe import (
    NativeBuildError,
    build_native_probe,
    compiler_command,
)


def test_c_compiler_command_targets_android_and_links_libpython(tmp_path):
    command = compiler_command(
        clang=Path("/ndk/bin/clang"),
        source=Path("/src/native_probe.c"),
        output=Path("/out/frostwork_native_probe.cpython-314-aarch64-linux-android.so"),
        include_dir=Path("/prefix/include/python3.14"),
        lib_dir=Path("/prefix/lib"),
        python_minor="3.14",
        api=29,
    )
    assert "--target=aarch64-linux-android29" in command
    assert "-lpython3.14" in command
    assert "-Wl,--no-undefined" in command
    assert "-Wl,-z,max-page-size=16384" in command
    assert "-Wl,-soname,frostwork_native_probe.cpython-314-aarch64-linux-android.so" in command
    assert "-std=c++17" not in command


def test_cpp_compiler_command_uses_clangxx_and_cpp17(tmp_path):
    command = compiler_command(
        clang=Path("/ndk/bin/clang++"),
        source=Path("/src/native_probe.cpp"),
        output=Path("/out/frostwork_native_probe.cpython-315-aarch64-linux-android.so"),
        include_dir=Path("/prefix/include/python3.15"),
        lib_dir=Path("/prefix/lib"),
        python_minor="3.15",
        api=29,
    )
    assert command[0] == "/ndk/bin/clang++"
    assert "--target=aarch64-linux-android29" in command
    assert "-std=c++17" in command
    assert "-stdlib=libc++" in command
    assert "-static-libstdc++" in command
    assert "-lpython3.15" in command


@pytest.mark.parametrize(
    ("minor", "suffix"),
    [
        ("3.14", ".cpython-315-aarch64-linux-android.so"),
        ("3.15", ".cpython-314-aarch64-linux-android.so"),
        ("3.13", ".cpython-313-aarch64-linux-android.so"),
    ],
)
def test_builder_rejects_unprobed_or_mismatched_abi(tmp_path, minor, suffix):
    with pytest.raises(NativeBuildError, match="unsupported CPython minor|extension suffix"):
        build_native_probe(
            prefix=tmp_path / "prefix",
            ndk=tmp_path / "ndk",
            python_minor=minor,
            api=29,
            extension_suffix=suffix,
            source=tmp_path / "native_probe.cpp",
            output_dir=tmp_path / "out",
        )


def test_builder_rejects_api_target_drift(tmp_path):
    with pytest.raises(NativeBuildError, match="fixed at API 29"):
        build_native_probe(
            prefix=tmp_path / "prefix",
            ndk=tmp_path / "ndk",
            python_minor="3.14",
            api=24,
            extension_suffix=".cpython-314-aarch64-linux-android.so",
            source=tmp_path / "native_probe.cpp",
            output_dir=tmp_path / "out",
        )
