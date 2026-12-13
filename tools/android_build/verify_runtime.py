"""Verify a pinned official CPython Android runtime archive without extracting it."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any


class VerificationError(ValueError):
    """Raised when a runtime archive does not match the pinned Android target."""


def load_lock(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        lock = json.load(stream)
    validate_lock(lock)
    return lock


def validate_lock(lock: dict[str, Any]) -> None:
    if lock.get("schema_version") != 1:
        raise VerificationError("unsupported lock schema")
    target = lock.get("target", {})
    api = target.get("minimum_api")
    if target.get("platform") != "android":
        raise VerificationError("target platform must be android")
    if target.get("architecture") != "aarch64" or target.get("android_abi") != "arm64-v8a":
        raise VerificationError("only Android ARM64 is supported by this baseline")
    if not isinstance(api, int) or api < 1:
        raise VerificationError("minimum_api must be a positive integer")
    expected_tag = f"android_{api}_arm64_v8a"
    if target.get("wheel_platform_tag") != expected_tag:
        raise VerificationError(f"wheel_platform_tag must be {expected_tag}")
    if target.get("autoconf_triplet") != "aarch64-linux-android":
        raise VerificationError("unexpected Android autoconf triplet")
    if target.get("rust_target") != "aarch64-linux-android":
        raise VerificationError("unexpected Rust target")
    if target.get("libc") != "bionic":
        raise VerificationError("Android native builds must target Bionic")

    cpython = lock.get("cpython", {})
    version = cpython.get("version", "")
    match = re.fullmatch(r"(3\.\d+)\.\d+", version)
    if not match:
        raise VerificationError("CPython version must be a pinned 3.x maintenance release")
    minor = match.group(1)
    if cpython.get("distribution") != "official-python.org-android-embeddable":
        raise VerificationError("only the official python.org Android runtime is accepted")
    if cpython.get("archive") != f"python-{version}-aarch64-linux-android.tar.gz":
        raise VerificationError("archive name must match the pinned CPython version")
    if cpython.get("url") != f"https://www.python.org/ftp/python/{version}/{cpython.get('archive')}":
        raise VerificationError("archive URL must match the pinned official python.org release")
    if not re.fullmatch(r"[0-9a-f]{64}", cpython.get("sha256", "")):
        raise VerificationError("CPython archive must have a pinned SHA-256")
    if cpython.get("libpython") != f"libpython{minor}.so":
        raise VerificationError("libpython name must match the pinned CPython minor version")
    if "probe-from-exact-official-android-runtime" not in cpython.get("soabi_policy", ""):
        raise VerificationError("SOABI must be probed from the exact Android runtime")

    ndk = lock.get("android_ndk", {})
    if ndk.get("revision") != "30.0.16248370" or ndk.get("release") != "r30":
        raise VerificationError("the initial baseline must pin Android NDK r30")
    if ndk.get("host") != "linux-x86_64" or ndk.get("linker") != "LLD":
        raise VerificationError("unexpected NDK host or linker configuration")
    rust = lock.get("rust", {})
    if rust.get("target") != target["rust_target"]:
        raise VerificationError("Rust and Android targets must match")
    if rust.get("linker_driver") != "Android NDK clang":
        raise VerificationError("Rust native linking must use the Android NDK clang driver")


def _elf_architecture(header: bytes, member_name: str) -> None:
    if len(header) < 20 or header[:4] != b"\x7fELF":
        raise VerificationError(f"{member_name} is not an ELF shared library")
    if header[4] != 2:
        raise VerificationError(f"{member_name} is not ELF64")
    if header[5] != 1:
        raise VerificationError(f"{member_name} is not little-endian ELF")
    machine = int.from_bytes(header[18:20], "little")
    if machine != 183:
        raise VerificationError(f"{member_name} is not AArch64 (ELF e_machine={machine})")


def verify_runtime_archive(lock: dict[str, Any], archive_path: str | Path) -> dict[str, Any]:
    validate_lock(lock)
    archive_path = Path(archive_path)
    digest = hashlib.sha256()
    with archive_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    actual_sha256 = digest.hexdigest()
    expected_sha256 = lock["cpython"]["sha256"]
    if actual_sha256 != expected_sha256:
        raise VerificationError(
            f"CPython archive SHA-256 mismatch: expected {expected_sha256}, got {actual_sha256}"
        )

    expected_libpython = lock["cpython"]["libpython"]
    libpython_members: list[tarfile.TarInfo] = []
    with tarfile.open(archive_path, mode="r:gz") as bundle:
        for member in bundle.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise VerificationError(f"unsafe path in CPython archive: {member.name}")
            if member.isfile() and path.name == expected_libpython:
                libpython_members.append(member)
        if len(libpython_members) != 1:
            raise VerificationError(
                f"expected exactly one {expected_libpython}, found {len(libpython_members)}"
            )
        member = libpython_members[0]
        stream = bundle.extractfile(member)
        if stream is None:
            raise VerificationError(f"cannot read {member.name}")
        with stream:
            header = stream.read(64)
        _elf_architecture(header, member.name)

    return {
        "status": "verified",
        "cpython_version": lock["cpython"]["version"],
        "target": lock["target"]["android_abi"],
        "minimum_api": lock["target"]["minimum_api"],
        "wheel_platform_tag": lock["target"]["wheel_platform_tag"],
        "archive_sha256": actual_sha256,
        "libpython_member": member.name,
        "libpython_size": member.size,
        "elf_class": "ELF64",
        "elf_machine": "AArch64",
        "soabi": "not-probed-by-static-archive-check",
        "device_verification": "pending"
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True, help="Path to the pinned Android runtime JSON lock")
    parser.add_argument("--archive", required=True, help="Downloaded official CPython Android tar.gz")
    args = parser.parse_args()
    result = verify_runtime_archive(load_lock(args.lock), args.archive)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
