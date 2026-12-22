"""Collect verified Android ARM64 wheels into a provenance-bearing wheelhouse."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Sequence


class WheelhouseError(ValueError):
    """Raised when a wheel or its Android compatibility metadata is invalid."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _wheel_metadata(path: Path, *, python_minor: str, api: int) -> dict[str, object]:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise WheelhouseError(f"wheel contains duplicate ZIP paths: {path.name}")
            wheel_paths = [name for name in names if name.endswith(".dist-info/WHEEL")]
            metadata_paths = [name for name in names if name.endswith(".dist-info/METADATA")]
            record_paths = [name for name in names if name.endswith(".dist-info/RECORD")]
            if len(wheel_paths) != 1 or len(metadata_paths) != 1 or len(record_paths) != 1:
                raise WheelhouseError(
                    f"wheel must contain exactly one WHEEL, METADATA and RECORD: {path.name}"
                )
            wheel_text = archive.read(wheel_paths[0]).decode("utf-8")
            package_metadata = archive.read(metadata_paths[0]).decode("utf-8")
            native_extensions = sorted(
                name for name in names if name.endswith(".so") and not name.startswith("/")
            )
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        raise WheelhouseError(f"cannot inspect wheel {path.name}: {exc}") from exc

    tags = sorted({
        line.partition(":")[2].strip()
        for line in wheel_text.splitlines()
        if line.startswith("Tag:")
    })
    if not tags:
        raise WheelhouseError(f"wheel has no compatibility tags: {path.name}")
    pure_python = tags == ["py3-none-any"]
    if pure_python and native_extensions:
        raise WheelhouseError(f"universal wheel unexpectedly contains native extensions: {path.name}")
    if not pure_python and not native_extensions:
        raise WheelhouseError(f"wheel has no native extension: {path.name}")

    expected_python = "cp" + python_minor.replace(".", "")
    parsed_tags: set[str] = set()
    for tag in tags:
        parts = tag.split("-")
        if len(parts) != 3:
            raise WheelhouseError(f"invalid wheel tag {tag!r} in {path.name}")
        python_tag, abi_tag, platform_tag = parts
        if pure_python:
            if (python_tag, abi_tag, platform_tag) != ("py3", "none", "any"):
                raise WheelhouseError(f"invalid universal Python wheel tag {tag!r} in {path.name}")
            parsed_tags.add(tag)
            continue
        platform_match = re.fullmatch(r"android_(\d+)_arm64_v8a", platform_tag)
        if not platform_match:
            raise WheelhouseError(
                f"wheel is not an Android ARM64 wheel: {path.name} ({platform_tag})"
            )
        wheel_api = int(platform_match.group(1))
        if wheel_api > api:
            raise WheelhouseError(
                f"wheel requires Android API {wheel_api}, above target API {api}: {path.name}"
            )

        if abi_tag == "abi3":
            stable_match = re.fullmatch(r"cp(\d)(\d+)", python_tag)
            if not stable_match:
                raise WheelhouseError(f"invalid stable-ABI tag {tag!r} in {path.name}")
            minimum_python = (int(stable_match.group(1)), int(stable_match.group(2)))
            target_python = tuple(map(int, python_minor.split(".")))
            if minimum_python > target_python:
                raise WheelhouseError(
                    f"stable-ABI wheel requires newer Python than {python_minor}: {path.name}"
                )
        elif python_tag != expected_python or abi_tag != expected_python:
            raise WheelhouseError(
                f"wheel ABI does not match CPython {python_minor}: {path.name} ({tag})"
            )
        parsed_tags.add(tag)

    filename_parts = path.name[:-4].rsplit("-", 3)
    if len(filename_parts) != 4:
        raise WheelhouseError(f"invalid wheel filename: {path.name}")
    filename_tags = {
        f"{python_tag}-{abi_tag}-{platform_tag}"
        for python_tag in filename_parts[-3].split(".")
        for abi_tag in filename_parts[-2].split(".")
        for platform_tag in filename_parts[-1].split(".")
    }
    if filename_tags != parsed_tags:
        raise WheelhouseError(
            f"wheel filename tags do not match WHEEL metadata: {path.name}"
        )

    fields: dict[str, str] = {}
    for line in package_metadata.splitlines():
        key, separator, value = line.partition(":")
        if separator and key in {"Name", "Version"}:
            fields[key.lower()] = value.strip()
    if not fields.get("name") or not fields.get("version"):
        raise WheelhouseError(f"wheel METADATA lacks Name or Version: {path.name}")

    return {
        "name": fields["name"],
        "version": fields["version"],
        "tags": tags,
        "native_extensions": native_extensions,
    }


def collect_android_wheelhouse(
    *,
    built_wheels: Sequence[str | Path],
    upstream_wheels: Sequence[str | Path],
    output_dir: str | Path,
    python_minor: str,
    api: int,
    runtime_lock: str | Path,
    runtime_archive: str | Path,
    ndk_revision: str,
    source_commit: str = "",
) -> Path:
    if python_minor not in {"3.14", "3.15"}:
        raise WheelhouseError(f"unsupported CPython minor: {python_minor}")
    if api != 24:
        raise WheelhouseError("the official Android CPython runtime exposes API 24 wheel compatibility")
    if not built_wheels and not upstream_wheels:
        raise WheelhouseError("at least one built or upstream wheel is required")

    lock_path = Path(runtime_lock)
    archive_path = Path(runtime_archive)
    output = Path(output_dir)
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WheelhouseError(f"cannot read CPython runtime lock: {exc}") from exc

    target = lock.get("target", {})
    cpython = lock.get("cpython", {})
    ndk = lock.get("android_ndk", {})
    if (
        target.get("platform") != "android"
        or target.get("architecture") != "aarch64"
        or target.get("android_abi") != "arm64-v8a"
        or target.get("minimum_api") != api
        or target.get("wheel_platform_tag") != f"android_{api}_arm64_v8a"
    ):
        raise WheelhouseError("runtime lock does not describe the requested Android ARM64 target")
    if not cpython.get("version", "").startswith(python_minor + "."):
        raise WheelhouseError("runtime lock CPython version does not match the wheelhouse")
    if ndk.get("revision") != ndk_revision:
        raise WheelhouseError("NDK revision does not match the runtime lock")
    if not archive_path.is_file():
        raise WheelhouseError(f"official CPython runtime archive is missing: {archive_path}")
    runtime_digest = _sha256(archive_path)
    if runtime_digest != cpython.get("sha256"):
        raise WheelhouseError("official CPython runtime archive SHA-256 does not match its lock")

    if output.exists() and any(output.iterdir()):
        raise WheelhouseError(f"wheelhouse output directory is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)

    wheel_records: list[dict[str, object]] = []
    seen_names: set[str] = set()
    inputs = [(Path(path), "frostwork-source-build") for path in built_wheels]
    inputs.extend((Path(path), "upstream-pypi-wheel") for path in upstream_wheels)
    for source, origin in inputs:
        if not source.is_file() or source.suffix != ".whl":
            raise WheelhouseError(f"wheel input is missing or invalid: {source}")
        if source.name in seen_names:
            raise WheelhouseError(f"duplicate wheel filename: {source.name}")
        seen_names.add(source.name)
        metadata = _wheel_metadata(source, python_minor=python_minor, api=api)
        destination = output / source.name
        shutil.copy2(source, destination)
        wheel_records.append({
            "filename": destination.name,
            "origin": origin,
            "size_bytes": destination.stat().st_size,
            "sha256": _sha256(destination),
            **metadata,
        })

    manifest = {
        "schema_version": 1,
        "source_commit": source_commit,
        "target": {
            "platform": "android",
            "architecture": "aarch64",
            "android_abi": "arm64-v8a",
            "runtime_minimum_api": api,
            "wheel_build_api": api,
            "python_minor": python_minor,
            "cpython_version": cpython["version"],
            "wheel_platform_tag": f"android_{api}_arm64_v8a",
        },
        "runtime": {
            "distribution": cpython.get("distribution", ""),
            "archive": cpython.get("archive", archive_path.name),
            "sha256": runtime_digest,
        },
        "toolchain": {
            "ndk_release": ndk.get("release", ""),
            "ndk_revision": ndk_revision,
            "compiler_family": ndk.get("compiler_family", ""),
            "linker": ndk.get("linker", ""),
        },
        "wheels": sorted(wheel_records, key=lambda item: str(item["filename"]).lower()),
    }
    manifest_path = output / "wheelhouse-manifest.json"
    temporary = manifest_path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(manifest_path)
    print(f"FROSTWORK_ANDROID_WHEELHOUSE_MANIFEST={manifest_path}")
    print(f"FROSTWORK_ANDROID_WHEELHOUSE_COUNT={len(wheel_records)}")
    return manifest_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--built-wheel", action="append", default=[])
    parser.add_argument("--upstream-wheel", action="append", default=[])
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=24)
    parser.add_argument("--runtime-lock", required=True)
    parser.add_argument("--runtime-archive", required=True)
    parser.add_argument("--ndk-revision", required=True)
    parser.add_argument("--source-commit", default="")
    args = parser.parse_args()
    collect_android_wheelhouse(
        built_wheels=args.built_wheel,
        upstream_wheels=args.upstream_wheel,
        output_dir=args.output_dir,
        python_minor=args.python_minor,
        api=args.api,
        runtime_lock=args.runtime_lock,
        runtime_archive=args.runtime_archive,
        ndk_revision=args.ndk_revision,
        source_commit=args.source_commit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
