import io
import struct
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.android_build.build_bzip2_android import (
    BZIP2_OBJECTS,
    Bzip2BuildError,
    build_bzip2_android,
)


def _make_ndk(root: Path, api: int = 29) -> Path:
    ndk = root / "ndk"
    toolchain = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    binary = toolchain / "bin"
    binary.mkdir(parents=True)
    (toolchain / "sysroot").mkdir()
    for name in (
        f"aarch64-linux-android{api}-clang",
        f"aarch64-linux-android{api}-clang++",
        "llvm-ar",
        "llvm-ranlib",
        "llvm-strip",
        "llvm-nm",
    ):
        (binary / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return ndk


def _make_source_archive(path: Path) -> Path:
    files = {
        "Makefile": b"all: libbz2.a\n",
        "bzlib.h": b"/* bzip2 public header */\n",
    }
    files.update({name: b"/* bzip2 source */\n" for name in (
        "blocksort.c", "huffman.c", "crctable.c", "randtable.c",
        "compress.c", "decompress.c", "bzlib.c",
    )})
    with tarfile.open(path, "w:gz") as archive:
        for name, payload in files.items():
            info = tarfile.TarInfo(f"bzip2-1.0.8/{name}")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return path


def _arm64_elf_object() -> bytes:
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    header[18:20] = struct.pack("<H", 183)
    return bytes(header)


def test_bzip2_builder_cross_compiles_and_installs_only_static_library(tmp_path, monkeypatch):
    ndk = _make_ndk(tmp_path)
    source_archive = _make_source_archive(tmp_path / "bzip2.tar.gz")
    prefix = tmp_path / "prefix"
    calls = []

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs))
        if command[0] == "/usr/bin/make":
            (kwargs["cwd"] / "libbz2.a").write_bytes(b"fake-ar-archive")
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(
                stdout="\n".join(BZIP2_OBJECTS) + "\n",
                stderr="",
                returncode=0,
            )
        if command[1:2] == ["p"]:
            return SimpleNamespace(stdout=_arm64_elf_object(), stderr=b"", returncode=0)
        raise AssertionError(f"unexpected command: {command!r}")

    monkeypatch.setattr(
        "tools.android_build.build_bzip2_android.shutil.which",
        lambda name: "/usr/bin/make" if name == "make" else None,
    )
    result = build_bzip2_android(
        source_archive=source_archive,
        ndk=ndk,
        prefix=prefix,
        api=29,
        runner=fake_runner,
    )

    assert result.archive.read_bytes() == b"fake-ar-archive"
    assert result.header.read_bytes() == b"/* bzip2 public header */\n"
    assert result.target == "aarch64-linux-android"
    assert result.api == 29
    make_command, make_kwargs = calls[0]
    assert make_command[1:3] == ["-f", "Makefile"]
    assert make_command[3] == "libbz2.a"
    assert any(item.endswith("aarch64-linux-android29-clang") for item in make_command)
    assert any(item.endswith("/llvm-ar") for item in make_command)
    assert "CFLAGS=-O2 -fPIC -D_FILE_OFFSET_BITS=64" in make_command
    assert make_kwargs["env"]["CMAKE_ANDROID_ARCH_ABI"] == "arm64-v8a"
    assert len([call for call in calls if call[0][1:2] == ["p"]]) == len(BZIP2_OBJECTS)
    assert not (prefix / "bin" / "bzip2").exists()


def test_bzip2_builder_rejects_incomplete_source_tree(tmp_path, monkeypatch):
    ndk = _make_ndk(tmp_path)
    archive = tmp_path / "incomplete.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("bzip2/Makefile")
        payload = b"all: libbz2.a\n"
        info.size = len(payload)
        bundle.addfile(info, io.BytesIO(payload))
    monkeypatch.setattr(
        "tools.android_build.build_bzip2_android.shutil.which",
        lambda name: "/usr/bin/make",
    )
    with pytest.raises(Bzip2BuildError, match="exactly one complete"):
        build_bzip2_android(
            source_archive=archive,
            ndk=ndk,
            prefix=tmp_path / "prefix",
        )


def test_bzip2_builder_rejects_non_arm64_archive_member(tmp_path, monkeypatch):
    ndk = _make_ndk(tmp_path)
    source_archive = _make_source_archive(tmp_path / "bzip2.tar.gz")

    def fake_runner(command, **kwargs):
        if command[0] == "/usr/bin/make":
            (kwargs["cwd"] / "libbz2.a").write_bytes(b"fake-ar-archive")
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(stdout="\n".join(BZIP2_OBJECTS), stderr="", returncode=0)
        if command[1:2] == ["p"]:
            invalid = bytearray(_arm64_elf_object())
            invalid[18:20] = struct.pack("<H", 62)
            return SimpleNamespace(stdout=bytes(invalid), stderr=b"", returncode=0)
        raise AssertionError(f"unexpected command: {command!r}")

    monkeypatch.setattr(
        "tools.android_build.build_bzip2_android.shutil.which",
        lambda name: "/usr/bin/make",
    )
    with pytest.raises(Bzip2BuildError, match="AArch64 object"):
        build_bzip2_android(
            source_archive=source_archive,
            ndk=ndk,
            prefix=tmp_path / "prefix",
            runner=fake_runner,
        )
