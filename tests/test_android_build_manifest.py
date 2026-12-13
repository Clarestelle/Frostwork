import hashlib
import json
import tarfile
from io import BytesIO
from pathlib import Path

import pytest

from tools.android_build.verify_runtime import (
    VerificationError,
    load_lock,
    validate_lock,
    verify_runtime_archive,
)


def sample_lock(version="3.14.11"):
    minor = ".".join(version.split(".")[:2])
    archive = f"python-{version}-aarch64-linux-android.tar.gz"
    return {
        "schema_version": 1,
        "target": {
            "platform": "android", "architecture": "aarch64", "android_abi": "arm64-v8a",
            "minimum_api": 29, "wheel_platform_tag": "android_29_arm64_v8a",
            "autoconf_triplet": "aarch64-linux-android", "rust_target": "aarch64-linux-android",
            "libc": "bionic",
        },
        "cpython": {
            "distribution": "official-python.org-android-embeddable", "version": version,
            "archive": archive,
            "url": f"https://www.python.org/ftp/python/{version}/{archive}",
            "sha256": "0" * 64, "libpython": f"libpython{minor}.so",
            "soabi_policy": "probe-from-exact-official-android-runtime",
        },
        "android_ndk": {
            "release": "r30", "revision": "30.0.16248370", "channel": "LTS",
            "host": "linux-x86_64", "compiler_family": "LLVM clang/clang++", "linker": "LLD",
        },
        "rust": {"target": "aarch64-linux-android", "linker_driver": "Android NDK clang"},
        "verification": {"status": "pending"},
    }


def make_archive(path, libpython_header):
    with tarfile.open(path, "w:gz") as bundle:
        payload = libpython_header + b"\x00" * 64
        info = tarfile.TarInfo("lib/libpython" + path.stem.split("-")[1] + ".so")
        info.size = len(payload)
        bundle.addfile(info, BytesIO(payload))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def valid_elf_header(machine=183):
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    header[18:20] = machine.to_bytes(2, "little")
    return bytes(header)


@pytest.mark.parametrize("version", ["3.14.11", "3.15.3"])
def test_lock_accepts_supported_cpython_maintenance_versions(version):
    validate_lock(sample_lock(version))


def test_lock_rejects_mismatched_libpython_name():
    lock = sample_lock("3.15.3")
    lock["cpython"]["libpython"] = "libpython3.14.so"
    with pytest.raises(VerificationError, match="libpython name"):
        validate_lock(lock)


def test_lock_rejects_glibc_targets():
    lock = sample_lock()
    lock["target"]["libc"] = "glibc"
    with pytest.raises(VerificationError, match="Bionic"):
        validate_lock(lock)


def test_lock_rejects_non_official_archive_url():
    lock = sample_lock()
    lock["cpython"]["url"] = "https://example.com/runtime.tar.gz"
    with pytest.raises(VerificationError, match="official python.org"):
        validate_lock(lock)


def test_runtime_archive_verifies_hash_and_aarch64_elf(tmp_path):
    lock = sample_lock("3.15.3")
    archive = tmp_path / "python-3.15.3-aarch64-linux-android.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        payload = valid_elf_header() + b"\x00" * 64
        info = tarfile.TarInfo("lib/libpython3.15.so")
        info.size = len(payload)
        bundle.addfile(info, BytesIO(payload))
    lock["cpython"]["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    result = verify_runtime_archive(lock, archive)
    assert result["status"] == "verified"
    assert result["cpython_version"] == "3.15.3"
    assert result["libpython_member"] == "lib/libpython3.15.so"
    assert result["elf_machine"] == "AArch64"
    assert result["wheel_platform_tag"] == "android_29_arm64_v8a"


def test_runtime_archive_rejects_hash_mismatch(tmp_path):
    lock = sample_lock()
    archive = tmp_path / "runtime.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        payload = valid_elf_header() + b"\x00" * 64
        info = tarfile.TarInfo("lib/libpython3.14.so")
        info.size = len(payload)
        bundle.addfile(info, BytesIO(payload))
    with pytest.raises(VerificationError, match="SHA-256 mismatch"):
        verify_runtime_archive(lock, archive)


def test_runtime_archive_rejects_non_aarch64_libpython(tmp_path):
    lock = sample_lock("3.15.3")
    archive = tmp_path / "python-3.15.3-aarch64-linux-android.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        payload = valid_elf_header(machine=62) + b"\x00" * 64
        info = tarfile.TarInfo("lib/libpython3.15.so")
        info.size = len(payload)
        bundle.addfile(info, BytesIO(payload))
    lock["cpython"]["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    with pytest.raises(VerificationError, match="AArch64"):
        verify_runtime_archive(lock, archive)


def test_runtime_archive_rejects_path_traversal(tmp_path):
    lock = sample_lock()
    archive = tmp_path / "runtime.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        payload = valid_elf_header()
        info = tarfile.TarInfo("../libpython3.14.so")
        info.size = len(payload)
        bundle.addfile(info, BytesIO(payload))
    lock["cpython"]["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    with pytest.raises(VerificationError, match="unsafe path"):
        verify_runtime_archive(lock, archive)


def test_checked_in_runtime_locks_are_valid():
    root = Path(__file__).resolve().parents[1]
    for minor in ("3.14", "3.15"):
        lock = load_lock(root / "toolchains" / f"android-arm64-cpython-{minor}.json")
        assert lock["target"]["android_abi"] == "arm64-v8a"
