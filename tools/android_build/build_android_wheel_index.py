"""Build a verified, machine-readable index for aggregated Android wheelhouses."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


class WheelIndexError(ValueError):
    """Raised when an Android wheelhouse cannot be safely indexed."""


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_ANDROID_TAG = re.compile(r"^android_(\d+)_arm64_v8a$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise WheelIndexError(f"manifest field {field} must be a non-empty string")
    return value.strip()


def _validate_wheel_tags(
    tags: Any, *, python_minor: str, minimum_api: int, filename: str
) -> list[str]:
    if not isinstance(tags, list) or not tags:
        raise WheelIndexError(f"wheel has no compatibility tags: {filename}")

    expected_python = "cp" + python_minor.replace(".", "")
    normalized: list[str] = []
    target_python = tuple(map(int, python_minor.split(".")))
    for tag in tags:
        tag = _required_text(tag, f"wheels[{filename}].tags")
        parts = tag.split("-")
        if len(parts) != 3:
            raise WheelIndexError(f"invalid wheel tag {tag!r}: {filename}")
        python_tag, abi_tag, platform_tag = parts
        if (python_tag, abi_tag, platform_tag) == ("py3", "none", "any"):
            normalized.append(tag)
            continue
        match = _ANDROID_TAG.fullmatch(platform_tag)
        if match is None:
            raise WheelIndexError(f"wheel is not Android ARM64: {filename} ({tag})")
        if int(match.group(1)) > minimum_api:
            raise WheelIndexError(f"wheel requires an Android API above target: {filename}")

        if abi_tag == "abi3":
            stable = re.fullmatch(r"cp(\d)(\d+)", python_tag)
            if stable is None:
                raise WheelIndexError(f"invalid stable-ABI tag {tag!r}: {filename}")
            minimum_python = (int(stable.group(1)), int(stable.group(2)))
            if minimum_python > target_python:
                raise WheelIndexError(f"stable-ABI wheel requires newer Python: {filename}")
        elif python_tag != expected_python or abi_tag != expected_python:
            raise WheelIndexError(f"wheel ABI does not match CPython {python_minor}: {filename}")
        normalized.append(tag)

    return sorted(set(normalized))


def _load_wheelhouse(
    manifest_path: Path,
    root: Path,
    *,
    expected_source_commit: str,
) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WheelIndexError(f"cannot read wheelhouse manifest {manifest_path}: {exc}") from exc

    if manifest.get("schema_version") != 1:
        raise WheelIndexError(f"unsupported wheelhouse manifest schema: {manifest_path}")
    source_commit = _required_text(manifest.get("source_commit"), "source_commit")
    if not _COMMIT.fullmatch(source_commit):
        raise WheelIndexError(f"invalid source commit in {manifest_path}")
    if source_commit != expected_source_commit:
        raise WheelIndexError(f"wheelhouse source commit does not match package commit: {manifest_path}")

    target = manifest.get("target")
    runtime = manifest.get("runtime")
    toolchain = manifest.get("toolchain")
    if not isinstance(target, dict) or not isinstance(runtime, dict) or not isinstance(toolchain, dict):
        raise WheelIndexError(f"wheelhouse manifest is missing target/runtime/toolchain: {manifest_path}")

    python_minor = _required_text(target.get("python_minor"), "target.python_minor")
    if not re.fullmatch(r"3\.\d+", python_minor):
        raise WheelIndexError(f"invalid CPython minor version: {python_minor}")
    if (
        target.get("platform") != "android"
        or target.get("architecture") != "aarch64"
        or target.get("android_abi") != "arm64-v8a"
    ):
        raise WheelIndexError(f"wheelhouse target is not Android ARM64: {manifest_path}")

    minimum_api = target.get("runtime_minimum_api")
    if not isinstance(minimum_api, int) or minimum_api < 1:
        raise WheelIndexError(f"invalid runtime minimum API: {manifest_path}")
    platform_tag = f"android_{minimum_api}_arm64_v8a"
    if target.get("wheel_platform_tag") != platform_tag:
        raise WheelIndexError(f"wheelhouse platform tag does not match target API: {manifest_path}")

    runtime_digest = _required_text(runtime.get("sha256"), "runtime.sha256")
    if not _SHA256.fullmatch(runtime_digest):
        raise WheelIndexError(f"invalid runtime archive SHA-256: {manifest_path}")
    runtime_archive = _required_text(runtime.get("archive"), "runtime.archive")
    cpython_version = _required_text(target.get("cpython_version"), "target.cpython_version")
    if not cpython_version.startswith(python_minor + "."):
        raise WheelIndexError(f"runtime version does not match Python minor: {manifest_path}")

    ndk_revision = _required_text(toolchain.get("ndk_revision"), "toolchain.ndk_revision")
    wheels = manifest.get("wheels")
    if not isinstance(wheels, list) or not wheels:
        raise WheelIndexError(f"wheelhouse contains no wheels: {manifest_path}")

    wheelhouse_dir = manifest_path.parent
    indexed_wheels: list[dict[str, Any]] = []
    seen_filenames: set[str] = set()
    seen_packages: set[str] = set()
    for item in wheels:
        if not isinstance(item, dict):
            raise WheelIndexError(f"invalid wheel record in {manifest_path}")
        filename = _required_text(item.get("filename"), "wheels[].filename")
        if Path(filename).name != filename or not filename.endswith(".whl"):
            raise WheelIndexError(f"unsafe wheel filename: {filename}")
        if filename in seen_filenames:
            raise WheelIndexError(f"duplicate wheel filename: {filename}")
        seen_filenames.add(filename)

        package_name = _required_text(item.get("name"), f"{filename}.name")
        version = _required_text(item.get("version"), f"{filename}.version")
        package_key = re.sub(r"[-_.]+", "-", package_name).lower()
        if package_key in seen_packages:
            raise WheelIndexError(f"duplicate package in one wheelhouse: {package_name}")
        seen_packages.add(package_key)

        wheel_path = wheelhouse_dir / filename
        try:
            wheel_path.resolve().relative_to(root.resolve())
        except ValueError as exc:
            raise WheelIndexError(f"wheel path escapes wheelhouse root: {filename}") from exc
        if not wheel_path.is_file():
            raise WheelIndexError(f"wheel file is missing: {wheel_path}")

        expected_size = item.get("size_bytes")
        if not isinstance(expected_size, int) or wheel_path.stat().st_size != expected_size:
            raise WheelIndexError(f"wheel size does not match manifest: {filename}")
        expected_digest = _required_text(item.get("sha256"), f"{filename}.sha256")
        if not _SHA256.fullmatch(expected_digest) or _sha256(wheel_path) != expected_digest:
            raise WheelIndexError(f"wheel SHA-256 does not match manifest: {filename}")

        tags = _validate_wheel_tags(
            item.get("tags"),
            python_minor=python_minor,
            minimum_api=minimum_api,
            filename=filename,
        )
        extensions = item.get("native_extensions")
        if not isinstance(extensions, list) or any(
            not isinstance(value, str) or not value.endswith(".so") for value in extensions
        ):
            raise WheelIndexError(f"wheel has invalid native extension paths: {filename}")
        pure_python = tags == ["py3-none-any"]
        if pure_python and extensions:
            raise WheelIndexError(f"universal wheel unexpectedly lists native extensions: {filename}")
        if not pure_python and not extensions:
            raise WheelIndexError(f"Android wheel has no audited native extension paths: {filename}")

        relative_path = wheel_path.relative_to(root).as_posix()
        indexed_wheels.append({
            "name": package_name,
            "normalized_name": package_key,
            "version": version,
            "filename": filename,
            "path": relative_path,
            "origin": _required_text(item.get("origin"), f"{filename}.origin"),
            "size_bytes": expected_size,
            "sha256": expected_digest,
            "tags": tags,
            "native_extensions": sorted(extensions),
        })

    indexed_wheels.sort(key=lambda item: (item["normalized_name"], item["version"], item["filename"]))
    folder = manifest_path.parent.relative_to(root).as_posix()
    return {
        "wheelhouse_id": folder,
        "manifest_path": manifest_path.relative_to(root).as_posix(),
        "python_minor": python_minor,
        "cpython_version": cpython_version,
        "platform": "android",
        "architecture": "aarch64",
        "android_abi": "arm64-v8a",
        "minimum_android_api": minimum_api,
        "wheel_platform_tag": platform_tag,
        "runtime": {
            "archive": runtime_archive,
            "sha256": runtime_digest,
        },
        "toolchain": {
            "ndk_release": _required_text(toolchain.get("ndk_release"), "toolchain.ndk_release"),
            "ndk_revision": ndk_revision,
            "compiler_family": _required_text(toolchain.get("compiler_family"), "toolchain.compiler_family"),
            "linker": _required_text(toolchain.get("linker"), "toolchain.linker"),
        },
        "wheels": indexed_wheels,
    }


def build_android_wheel_index(
    *, wheelhouse_root: str | Path, output_path: str | Path, source_commit: str
) -> Path:
    root = Path(wheelhouse_root).resolve()
    output = Path(output_path)
    if not _COMMIT.fullmatch(source_commit):
        raise WheelIndexError("source commit must be a full 40-character Git SHA")
    if not root.is_dir():
        raise WheelIndexError(f"wheelhouse root does not exist: {root}")

    manifests = sorted(root.glob("Frostwork-Android-Wheels-*/wheelhouse-manifest.json"))
    if not manifests:
        raise WheelIndexError(f"no Android wheelhouse manifests found under {root}")

    wheelhouses = [
        _load_wheelhouse(path, root, expected_source_commit=source_commit)
        for path in manifests
    ]
    minors = [item["python_minor"] for item in wheelhouses]
    if len(minors) != len(set(minors)):
        raise WheelIndexError("multiple wheelhouses target the same CPython minor version")

    wheelhouses.sort(key=lambda item: tuple(map(int, item["python_minor"].split("."))))
    index = {
        "schema_version": 1,
        "source_commit": source_commit,
        "target": {
            "platform": "android",
            "architecture": "aarch64",
            "android_abi": "arm64-v8a",
        },
        "wheelhouses": wheelhouses,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output)
    print(f"FROSTWORK_ANDROID_WHEEL_INDEX={output}")
    print(f"FROSTWORK_ANDROID_WHEELHOUSE_COUNT={len(wheelhouses)}")
    print(f"FROSTWORK_ANDROID_WHEEL_COUNT={sum(len(item['wheels']) for item in wheelhouses)}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    build_android_wheel_index(
        wheelhouse_root=args.wheelhouse_root,
        output_path=args.output,
        source_commit=args.source_commit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
