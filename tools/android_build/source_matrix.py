"""Pinned source-build matrix for Android ARM64 CPython runtimes."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


class SourceMatrixError(ValueError):
    """Raised when the Android CPython source-build plan is inconsistent."""


def load_source_matrix(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        matrix = json.load(stream)
    validate_source_matrix(matrix)
    return matrix


def validate_source_matrix(matrix: dict[str, Any]) -> None:
    if matrix.get("schema_version") != 1:
        raise SourceMatrixError("unsupported source-matrix schema")
    target = matrix.get("target", {})
    if target.get("platform") != "android" or target.get("architecture") != "aarch64":
        raise SourceMatrixError("source matrix must target Android AArch64")
    if target.get("android_abi") != "arm64-v8a" or target.get("libc") != "bionic":
        raise SourceMatrixError("source matrix must target the Android ARM64 Bionic ABI")
    api = target.get("minimum_api")
    if not isinstance(api, int) or api < 1:
        raise SourceMatrixError("minimum_api must be a positive integer")
    if target.get("wheel_platform_tag") != f"android_{api}_arm64_v8a":
        raise SourceMatrixError("wheel platform tag does not match minimum API")
    if target.get("autoconf_triplet") != "aarch64-linux-android":
        raise SourceMatrixError("unexpected Android autoconf triplet")

    ndk = matrix.get("android_ndk", {})
    if ndk.get("release") != "r30" or ndk.get("revision") != "30.0.16248370":
        raise SourceMatrixError("source matrix must pin Android NDK r30 LTS")
    if ndk.get("host") != "linux-x86_64" or ndk.get("linker") != "LLD":
        raise SourceMatrixError("unexpected NDK host or linker")

    runtimes = matrix.get("runtimes")
    if not isinstance(runtimes, list):
        raise SourceMatrixError("runtimes must be a list")
    versions = [item.get("version") for item in runtimes]
    if versions != ["3.10.22", "3.11.18", "3.12.16", "3.13.18"]:
        raise SourceMatrixError("source matrix must cover the pinned 3.10–3.13 maintenance releases")
    for item in runtimes:
        version = item["version"]
        if item.get("source_archive") != f"Python-{version}.tgz":
            raise SourceMatrixError(f"source archive does not match CPython {version}")
        expected_url = f"https://www.python.org/ftp/python/{version}/{item['source_archive']}"
        if item.get("source_url") != expected_url:
            raise SourceMatrixError(f"CPython {version} must use the official python.org source URL")
        if not re.fullmatch(r"[0-9a-f]{64}", item.get("source_sha256", "")):
            raise SourceMatrixError(f"CPython {version} source archive must have a SHA-256 digest")
        minor = ".".join(version.split(".")[:2])
        expected_builder = (
            "cpython-official-android-build-script"
            if minor == "3.13"
            else "frostwork-legacy-ndk-cross-build"
        )
        if item.get("builder") != expected_builder:
            raise SourceMatrixError(f"unexpected Android build strategy for CPython {version}")
        if item.get("build_status") != "source-pinned-build-not-implemented":
            raise SourceMatrixError(f"CPython {version} cannot be marked built before runtime CI passes")

    dependencies = matrix.get("source_dependencies")
    if not isinstance(dependencies, list) or {item.get("name") for item in dependencies} != {
        "bzip2", "libffi", "openssl", "sqlite", "xz"
    }:
        raise SourceMatrixError("the Android runtime dependency set is incomplete")
    for item in dependencies:
        if not item.get("url", "").startswith(
            "https://github.com/python/cpython-source-deps/archive/refs/tags/"
        ):
            raise SourceMatrixError(f"unexpected source dependency URL: {item.get('name')}")
        if item.get("archive") not in item["url"]:
            raise SourceMatrixError(f"dependency archive URL does not match: {item.get('name')}")
        if not re.fullmatch(r"[0-9a-f]{64}", item.get("sha256") or ""):
            raise SourceMatrixError(f"dependency SHA-256 is missing or invalid: {item.get('name')}")
    if matrix.get("dependency_source_reference") != "CPython v3.13.18 Misc/externals.spdx.json":
        raise SourceMatrixError("dependency source hashes must identify their authoritative CPython SPDX manifest")
