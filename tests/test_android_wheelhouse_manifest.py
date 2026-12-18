import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from tools.android_build.collect_android_wheelhouse import (
    WheelhouseError,
    collect_android_wheelhouse,
)


def _make_wheel(path: Path, *, name: str, version: str, tag: str) -> Path:
    dist_info = f"{name.replace('-', '_')}-{version}.dist-info"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"{dist_info}/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: false\n"
            f"Tag: {tag}\n",
        )
        archive.writestr(
            f"{dist_info}/METADATA",
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\n",
        )
        archive.writestr(f"{dist_info}/RECORD", "")
        archive.writestr(f"{name.replace('-', '_')}/_native.so", b"ELF test payload")
    return path


def _inputs(tmp_path: Path, python_minor: str = "3.14"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    runtime = tmp_path / f"python-{python_minor}-android.tar.gz"
    runtime.write_bytes(b"pinned official runtime")
    digest = hashlib.sha256(runtime.read_bytes()).hexdigest()
    version = python_minor + (".11" if python_minor == "3.14" else ".3")
    lock = tmp_path / f"android-arm64-cpython-{python_minor}.json"
    lock.write_text(json.dumps({
        "target": {
            "platform": "android",
            "architecture": "aarch64",
            "android_abi": "arm64-v8a",
            "minimum_api": 29,
            "wheel_platform_tag": "android_29_arm64_v8a",
        },
        "cpython": {
            "version": version,
            "archive": runtime.name,
            "sha256": digest,
            "distribution": "official-python.org-android-embeddable",
        },
        "android_ndk": {
            "release": "r30",
            "revision": "30.0.16248370",
            "compiler_family": "LLVM clang/clang++",
            "linker": "LLD",
        },
    }), encoding="utf-8")
    return runtime, lock


def test_collects_android_wheels_and_writes_hash_and_abi_provenance(tmp_path):
    runtime, lock = _inputs(tmp_path)
    built = _make_wheel(
        tmp_path / "pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl",
        name="PyYAML", version="6.0.4", tag="cp314-cp314-android_29_arm64_v8a",
    )
    upstream = _make_wheel(
        tmp_path / "markupsafe-3.0.4-cp314-cp314-android_24_arm64_v8a.whl",
        name="MarkupSafe", version="3.0.4", tag="cp314-cp314-android_24_arm64_v8a",
    )
    output = tmp_path / "wheelhouse"

    manifest_path = collect_android_wheelhouse(
        built_wheels=[built],
        upstream_wheels=[upstream],
        output_dir=output,
        python_minor="3.14",
        api=29,
        runtime_lock=lock,
        runtime_archive=runtime,
        ndk_revision="30.0.16248370",
        source_commit="abc123",
    )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["source_commit"] == "abc123"
    assert manifest["target"]["wheel_platform_tag"] == "android_29_arm64_v8a"
    assert manifest["runtime"]["sha256"] == hashlib.sha256(runtime.read_bytes()).hexdigest()
    assert manifest["toolchain"]["ndk_revision"] == "30.0.16248370"
    assert [item["origin"] for item in manifest["wheels"]] == [
        "upstream-pypi-wheel", "frostwork-source-build"
    ]
    for item in manifest["wheels"]:
        copied = output / item["filename"]
        assert copied.is_file()
        assert hashlib.sha256(copied.read_bytes()).hexdigest() == item["sha256"]
        assert item["native_extensions"]


@pytest.mark.parametrize(
    ("tag", "message"),
    [
        ("cp314-cp314-manylinux_2_28_aarch64", "not an Android ARM64 wheel"),
        ("cp314-cp314-android_30_arm64_v8a", "above target API"),
        ("cp315-cp315-android_29_arm64_v8a", "does not match CPython 3.14"),
    ],
)
def test_rejects_incompatible_wheel_tags(tmp_path, tag, message):
    runtime, lock = _inputs(tmp_path)
    wheel = _make_wheel(
        tmp_path / f"sample-1.0-{tag}.whl",
        name="sample", version="1.0", tag=tag,
    )
    with pytest.raises(WheelhouseError, match=message):
        collect_android_wheelhouse(
            built_wheels=[wheel], upstream_wheels=[],
            output_dir=tmp_path / "wheelhouse", python_minor="3.14",
            api=29, runtime_lock=lock, runtime_archive=runtime,
            ndk_revision="30.0.16248370",
        )


def test_collects_pinned_universal_python_wheel_without_native_extensions(tmp_path):
    runtime, lock = _inputs(tmp_path)
    pure = tmp_path / "certifi-2026.10.19-py3-none-any.whl"
    with zipfile.ZipFile(pure, "w") as archive:
        archive.writestr(
            "certifi-2026.10.19.dist-info/WHEEL",
            "Wheel-Version: 1.0\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n",
        )
        archive.writestr(
            "certifi-2026.10.19.dist-info/METADATA",
            "Metadata-Version: 2.1\\nName: certifi\\nVersion: 2026.10.19\\n\\n",
        )
        archive.writestr("certifi-2026.10.19.dist-info/RECORD", "")
        archive.writestr("certifi/__init__.py", "__version__ = '2026.10.19'\\n")

    manifest_path = collect_android_wheelhouse(
        built_wheels=[], upstream_wheels=[pure],
        output_dir=tmp_path / "wheelhouse", python_minor="3.14",
        api=29, runtime_lock=lock, runtime_archive=runtime,
        ndk_revision="30.0.16248370",
    )
    wheel = json.loads(manifest_path.read_text(encoding="utf-8"))["wheels"][0]
    assert wheel["name"] == "certifi"
    assert wheel["version"] == "2026.10.19"
    assert wheel["tags"] == ["py3-none-any"]
    assert wheel["native_extensions"] == []


def test_rejects_universal_wheel_that_contains_native_extensions(tmp_path):
    runtime, lock = _inputs(tmp_path)
    pure = tmp_path / "certifi-2026.10.19-py3-none-any.whl"
    with zipfile.ZipFile(pure, "w") as archive:
        archive.writestr(
            "certifi-2026.10.19.dist-info/WHEEL",
            "Wheel-Version: 1.0\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n",
        )
        archive.writestr(
            "certifi-2026.10.19.dist-info/METADATA",
            "Metadata-Version: 2.1\\nName: certifi\\nVersion: 2026.10.19\\n\\n",
        )
        archive.writestr("certifi-2026.10.19.dist-info/RECORD", "")
        archive.writestr("certifi/_native.so", b"not allowed")
    with pytest.raises(WheelhouseError, match="unexpectedly contains native extensions"):
        collect_android_wheelhouse(
            built_wheels=[], upstream_wheels=[pure],
            output_dir=tmp_path / "wheelhouse", python_minor="3.14",
            api=29, runtime_lock=lock, runtime_archive=runtime,
            ndk_revision="30.0.16248370",
        )


def test_accepts_abi3_wheel_for_older_python_and_api(tmp_path):
    runtime, lock = _inputs(tmp_path, "3.15")
    wheel = _make_wheel(
        tmp_path / "bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl",
        name="bcrypt", version="5.1.0", tag="cp39-abi3-android_29_arm64_v8a",
    )
    manifest = collect_android_wheelhouse(
        built_wheels=[wheel], upstream_wheels=[],
        output_dir=tmp_path / "wheelhouse", python_minor="3.15",
        api=29, runtime_lock=lock, runtime_archive=runtime,
        ndk_revision="30.0.16248370",
    )
    assert json.loads(manifest.read_text())["wheels"][0]["tags"] == [
        "cp39-abi3-android_29_arm64_v8a"
    ]


def test_rejects_runtime_archive_digest_mismatch_and_nonempty_output(tmp_path):
    runtime, lock = _inputs(tmp_path)
    runtime.write_bytes(b"modified runtime")
    wheel = _make_wheel(
        tmp_path / "sample-1.0-cp314-cp314-android_29_arm64_v8a.whl",
        name="sample", version="1.0", tag="cp314-cp314-android_29_arm64_v8a",
    )
    with pytest.raises(WheelhouseError, match="SHA-256"):
        collect_android_wheelhouse(
            built_wheels=[wheel], upstream_wheels=[],
            output_dir=tmp_path / "wheelhouse", python_minor="3.14",
            api=29, runtime_lock=lock, runtime_archive=runtime,
            ndk_revision="30.0.16248370",
        )

    runtime, lock = _inputs(tmp_path / "fresh")
    output = tmp_path / "nonempty"
    output.mkdir()
    (output / "stale.whl").write_bytes(b"stale")
    with pytest.raises(WheelhouseError, match="not empty"):
        collect_android_wheelhouse(
            built_wheels=[wheel], upstream_wheels=[],
            output_dir=output, python_minor="3.14",
            api=29, runtime_lock=lock, runtime_archive=runtime,
            ndk_revision="30.0.16248370",
        )
