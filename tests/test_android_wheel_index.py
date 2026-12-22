import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from tools.android_build.build_android_wheel_index import (
    WheelIndexError,
    build_android_wheel_index,
)


SOURCE_COMMIT = "9477e4dc1b6fccada1ce2de8f37d0158c38c788a"


def _write_wheel(path: Path, *, package: str, version: str, tag: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    dist_info = f"{package.replace('-', '_')}-{version}.dist-info"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"{dist_info}/WHEEL",
            f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {tag}\n",
        )
        archive.writestr(
            f"{dist_info}/METADATA",
            f"Metadata-Version: 2.1\nName: {package}\nVersion: {version}\n\n",
        )
        archive.writestr(f"{dist_info}/RECORD", "")
        archive.writestr(f"{package.replace('-', '_')}/_native.so", b"ELF fixture")


def _write_wheelhouse(
    root: Path, *, python_minor: str = "3.14", package: str = "PyYAML",
    version: str = "6.0.4", tag: str | None = None,
    pure_package: str | None = None,
) -> Path:
    folder = root / f"Frostwork-Android-Wheels-cp{python_minor.replace('.', '')}-api24-arm64-v8a"
    folder.mkdir(parents=True, exist_ok=True)
    tag = tag or f"cp{python_minor.replace('.', '')}-cp{python_minor.replace('.', '')}-android_24_arm64_v8a"
    filename = f"{package.lower()}-{version}-{tag}.whl"
    wheel = folder / filename
    _write_wheel(wheel, package=package, version=version, tag=tag)
    wheel_records = [{
        "filename": filename,
        "name": package,
        "version": version,
        "origin": "frostwork-source-build",
        "size_bytes": wheel.stat().st_size,
        "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "tags": [tag],
        "native_extensions": [f"{package.lower()}/_native.so"],
    }]
    if pure_package:
        pure_version = "2026.10.19"
        pure_filename = f"{pure_package.lower()}-{pure_version}-py3-none-any.whl"
        pure_wheel = folder / pure_filename
        with zipfile.ZipFile(pure_wheel, "w") as archive:
            archive.writestr(
                f"{pure_package}-{pure_version}.dist-info/WHEEL",
                "Wheel-Version: 1.0\nRoot-is-Purelib: true\nTag: py3-none-any\n",
            )
            archive.writestr(
                f"{pure_package}-{pure_version}.dist-info/METADATA",
                f"Metadata-Version: 2.1\nName: {pure_package}\nVersion: {pure_version}\n\n",
            )
            archive.writestr(f"{pure_package}-{pure_version}.dist-info/RECORD", "")
            archive.writestr(f"{pure_package}/__init__.py", "__version__ = '2026.10.19'\n")
        wheel_records.append({
            "filename": pure_filename,
            "name": pure_package,
            "version": pure_version,
            "origin": "upstream-pypi-wheel",
            "size_bytes": pure_wheel.stat().st_size,
            "sha256": hashlib.sha256(pure_wheel.read_bytes()).hexdigest(),
            "tags": ["py3-none-any"],
            "native_extensions": [],
        })

    manifest = {
        "schema_version": 1,
        "source_commit": SOURCE_COMMIT,
        "target": {
            "platform": "android",
            "architecture": "aarch64",
            "android_abi": "arm64-v8a",
            "runtime_minimum_api": 24,
            "python_minor": python_minor,
            "cpython_version": python_minor + (".11" if python_minor == "3.14" else ".3"),
            "wheel_platform_tag": "android_24_arm64_v8a",
        },
        "runtime": {"archive": "python-android.tar.gz", "sha256": "a" * 64},
        "toolchain": {
            "ndk_release": "r30",
            "ndk_revision": "30.0.16248370",
            "compiler_family": "LLVM clang/clang++",
            "linker": "LLD",
        },
        "wheels": wheel_records,
    }
    manifest_path = folder / "wheelhouse-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


def test_builds_deterministic_index_for_both_python_targets(tmp_path):
    root = tmp_path / "android-native"
    _write_wheelhouse(root, python_minor="3.14", pure_package="certifi")
    _write_wheelhouse(root, python_minor="3.15", package="bcrypt", version="5.1.0",
                      tag="cp39-abi3-android_24_arm64_v8a")

    output = build_android_wheel_index(
        wheelhouse_root=root, output_path=root / "index.json", source_commit=SOURCE_COMMIT
    )
    first = output.read_bytes()
    second = build_android_wheel_index(
        wheelhouse_root=root, output_path=root / "index.json", source_commit=SOURCE_COMMIT
    ).read_bytes()
    assert first == second

    index = json.loads(first)
    assert index["source_commit"] == SOURCE_COMMIT
    assert [item["python_minor"] for item in index["wheelhouses"]] == ["3.14", "3.15"]
    assert sum(len(item["wheels"]) for item in index["wheelhouses"]) == 3
    certifi = next(wheel for wheel in index["wheelhouses"][0]["wheels"] if wheel["name"] == "certifi")
    assert certifi["tags"] == ["py3-none-any"]
    assert certifi["native_extensions"] == []
    assert index["wheelhouses"][1]["wheels"][0]["tags"] == [
        "cp39-abi3-android_24_arm64_v8a"
    ]


def test_rejects_wheel_hash_mismatch(tmp_path):
    root = tmp_path / "android-native"
    manifest = _write_wheelhouse(root)
    wheel = next(manifest.parent.glob("*.whl"))
    original = wheel.read_bytes()
    tampered = original[:-1] + bytes([original[-1] ^ 0x01])
    wheel.write_bytes(tampered)
    assert wheel.stat().st_size == len(original)

    with pytest.raises(WheelIndexError, match="SHA-256"):
        build_android_wheel_index(
            wheelhouse_root=root, output_path=root / "index.json", source_commit=SOURCE_COMMIT
        )


def test_rejects_wheelhouse_from_another_source_commit(tmp_path):
    root = tmp_path / "android-native"
    manifest = _write_wheelhouse(root)
    payload = json.loads(manifest.read_text())
    payload["source_commit"] = "0" * 40
    manifest.write_text(json.dumps(payload))

    with pytest.raises(WheelIndexError, match="source commit"):
        build_android_wheel_index(
            wheelhouse_root=root, output_path=root / "index.json", source_commit=SOURCE_COMMIT
        )


def test_rejects_non_android_or_wrong_python_abi_wheel(tmp_path):
    root = tmp_path / "android-native"
    _write_wheelhouse(root, tag="cp313-cp313-manylinux_2_28_aarch64")

    with pytest.raises(WheelIndexError, match="not Android ARM64"):
        build_android_wheel_index(
            wheelhouse_root=root, output_path=root / "index.json", source_commit=SOURCE_COMMIT
        )


def test_rejects_duplicate_python_target_wheelhouses(tmp_path):
    root = tmp_path / "android-native"
    _write_wheelhouse(root)
    second = root / "Frostwork-Android-Wheels-cp314-api24-arm64-v8a-copy"
    second.mkdir(parents=True)
    original = next(root.glob("Frostwork-Android-Wheels-*/wheelhouse-manifest.json"))
    payload = json.loads(original.read_text())
    payload["wheels"][0]["filename"] = "missing.whl"
    (second / "wheelhouse-manifest.json").write_text(json.dumps(payload))

    with pytest.raises(WheelIndexError, match="wheel file is missing"):
        build_android_wheel_index(
            wheelhouse_root=root, output_path=root / "index.json", source_commit=SOURCE_COMMIT
        )
