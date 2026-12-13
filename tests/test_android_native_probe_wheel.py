from pathlib import Path
import zipfile

import pytest

from tools.android_build.build_native_probe_wheel import (
    WheelBuildError,
    build_native_probe_wheel,
    validate_native_probe_wheel,
)


@pytest.mark.parametrize(
    ("minor", "suffix", "tag"),
    [
        ("3.14", ".cpython-314-aarch64-linux-android.so", "android_29_arm64_v8a"),
        ("3.15", ".cpython-315-aarch64-linux-android.so", "android_29_arm64_v8a"),
    ],
)
def test_builds_and_validates_abi_tagged_android_wheel(tmp_path, minor, suffix, tag):
    extension = tmp_path / f"frostwork_native_probe{suffix}"
    extension.write_bytes(b"test-elf-placeholder")
    wheel = build_native_probe_wheel(
        extension=extension, python_minor=minor,
        platform_tag=tag, output_dir=tmp_path / "dist",
    )
    cp = "cp" + minor.replace(".", "")
    assert wheel.name == f"frostwork_native_probe-0.1.0-{cp}-{cp}-{tag}.whl"
    validate_native_probe_wheel(wheel, python_minor=minor, platform_tag=tag)
    with zipfile.ZipFile(wheel) as archive:
        assert f"frostwork_native_probe{suffix}" in archive.namelist()
        assert f"frostwork_native_probe-0.1.0.dist-info/WHEEL" in archive.namelist()


def test_rejects_extension_for_wrong_python_abi(tmp_path):
    extension = tmp_path / "frostwork_native_probe.cpython-315-aarch64-linux-android.so"
    extension.write_bytes(b"not important")
    with pytest.raises(WheelBuildError, match="does not match CPython"):
        build_native_probe_wheel(
            extension=extension, python_minor="3.14",
            platform_tag="android_29_arm64_v8a", output_dir=tmp_path / "dist",
        )


def test_rejects_record_tampering(tmp_path):
    extension = tmp_path / "frostwork_native_probe.cpython-314-aarch64-linux-android.so"
    extension.write_bytes(b"native-extension")
    wheel = build_native_probe_wheel(
        extension=extension, python_minor="3.14",
        platform_tag="android_29_arm64_v8a", output_dir=tmp_path / "dist",
    )
    tampered_dir = tmp_path / "tampered"
    tampered_dir.mkdir()
    replacement = tampered_dir / wheel.name
    with zipfile.ZipFile(wheel) as source, zipfile.ZipFile(replacement, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename.endswith(".so"):
                data += b"-tampered"
            target.writestr(item, data)
    with pytest.raises(WheelBuildError, match="RECORD hash or size mismatch"):
        validate_native_probe_wheel(
            replacement, python_minor="3.14",
            platform_tag="android_29_arm64_v8a",
        )


def test_rejects_unsafe_wheel_path(tmp_path):
    extension = tmp_path / "frostwork_native_probe.cpython-314-aarch64-linux-android.so"
    extension.write_bytes(b"native-extension")
    wheel = build_native_probe_wheel(
        extension=extension, python_minor="3.14",
        platform_tag="android_29_arm64_v8a", output_dir=tmp_path / "dist",
    )
    unsafe_dir = tmp_path / "unsafe"
    unsafe_dir.mkdir()
    replacement = unsafe_dir / wheel.name
    with zipfile.ZipFile(wheel) as source, zipfile.ZipFile(replacement, "w") as target:
        for item in source.infolist():
            target.writestr(item, source.read(item.filename))
        target.writestr("../escape", b"x")
    with pytest.raises(WheelBuildError, match="unsafe wheel path"):
        validate_native_probe_wheel(
            replacement, python_minor="3.14",
            platform_tag="android_29_arm64_v8a",
        )
