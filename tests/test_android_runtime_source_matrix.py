import copy
from pathlib import Path

import pytest

from tools.android_build.source_matrix import (
    SourceMatrixError,
    load_source_matrix,
    validate_source_matrix,
)


def _matrix():
    root = Path(__file__).resolve().parents[1]
    return load_source_matrix(root / "toolchains" / "android-arm64-cpython-source-matrix.json")


def test_checked_in_source_matrix_pins_four_android_arm64_runtime_sources():
    matrix = _matrix()
    assert [item["version"] for item in matrix["runtimes"]] == [
        "3.10.22", "3.11.18", "3.12.16", "3.13.18"
    ]
    assert matrix["target"]["wheel_platform_tag"] == "android_29_arm64_v8a"
    assert matrix["build_readiness"].startswith("source-pinned")


def test_313_uses_official_cpython_android_build_entrypoint():
    runtime = next(item for item in _matrix()["runtimes"] if item["version"] == "3.13.18")
    assert runtime["builder"] == "cpython-official-android-build-script"
    assert runtime["upstream_build_reference"] == "CPython Android/android.py"


def test_legacy_versions_are_explicitly_not_yet_build_verified():
    for runtime in _matrix()["runtimes"][:3]:
        assert runtime["builder"] == "frostwork-legacy-ndk-cross-build"
        assert runtime["build_status"] == "source-pinned-build-not-implemented"


def test_matrix_rejects_missing_source_digest():
    broken = copy.deepcopy(_matrix())
    broken["runtimes"][0]["source_sha256"] = ""
    with pytest.raises(SourceMatrixError, match="must have a SHA-256"):
        validate_source_matrix(broken)


def test_matrix_rejects_missing_dependency_digest():
    broken = copy.deepcopy(_matrix())
    broken["source_dependencies"][1]["sha256"] = ""
    with pytest.raises(SourceMatrixError, match="dependency SHA-256"):
        validate_source_matrix(broken)


def test_matrix_rejects_inconsistent_android_wheel_tag():
    broken = copy.deepcopy(_matrix())
    broken["target"]["wheel_platform_tag"] = "android_24_arm64_v8a"
    with pytest.raises(SourceMatrixError, match="does not match minimum API"):
        validate_source_matrix(broken)
