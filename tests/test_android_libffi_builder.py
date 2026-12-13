from __future__ import annotations

import io
import struct
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.android_build.build_libffi_android import LibffiBuildError, build_libffi_android


def make_ndk(root: Path) -> Path:
    ndk = root / "ndk"
    toolchain = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    binary = toolchain / "bin"
    binary.mkdir(parents=True)
    (toolchain / "sysroot").mkdir()
    for name in ("aarch64-linux-android29-clang", "aarch64-linux-android29-clang++",
                 "llvm-ar", "llvm-ranlib", "llvm-strip", "llvm-nm"):
        (binary / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return ndk


def make_archive(path: Path) -> Path:
    files = {
        "configure": b"#!/bin/sh\nexit 0\n",
        "configure.ac": b"AC_INIT([libffi],[3.4.4])\n",
        "configure.host": b"case host in aarch64*) TARGET=AARCH64;; esac\n",
        "Makefile.in": b"all: libffi.la\n",
        "install-sh": b"#!/bin/sh\nexit 0\n",
        "config.guess": b"#!/bin/sh\necho x86_64-pc-linux-gnu\n",
        "config.sub": b"#!/bin/sh\necho aarch64-linux-android\n",
        "include/ffi.h.in": b"/* public API */\n",
        "include/ffi_common.h": b"int ffi_tramp_is_present (void *closure) FFI_HIDDEN;\n",
        "src/tramp.c": b"#ifdef __linux__\n#define _GNU_SOURCE 1\n#endif\n",
        "src/aarch64/ffi.c": b"int ffi_aarch64(void) { return 1; }\n",
        "src/aarch64/sysv.S": b".text\n",
    }
    with tarfile.open(path, "w:gz") as archive:
        for name, payload in files.items():
            info = tarfile.TarInfo(f"libffi-3.4.4/{name}")
            info.mode = 0o755 if name in ("configure", "install-sh") else 0o644
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return path


def arm64_elf() -> bytes:
    data = bytearray(64)
    data[:4] = b"\x7fELF"
    data[4:6] = bytes((2, 1))
    data[18:20] = struct.pack("<H", 183)
    return bytes(data)


def install_fixture(prefix: Path) -> None:
    archive = prefix / "lib/libffi.a"
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(b"fake archive")
    include = prefix / "include"
    include.mkdir(parents=True)
    (include / "ffi.h").write_text("api")
    (include / "ffitarget.h").write_text("target")
    pc = prefix / "lib/pkgconfig/libffi.pc"
    pc.parent.mkdir(parents=True)
    pc.write_text("Name: libffi")


def test_libffi_builder_installs_static_arm64_library(tmp_path, monkeypatch):
    ndk, source, prefix = make_ndk(tmp_path), make_archive(tmp_path / "libffi.tar.gz"), tmp_path / "prefix"
    members = ["prep_cif.o", "types.o", "ffi.o", "sysv.o"]
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        if command[0] == "/bin/sh":
            cwd = kwargs["cwd"]
            assert (cwd / "install-sh").stat().st_mode & 0o111
            assert (cwd / "config.guess").stat().st_mode & 0o111
            assert "int open_temp_exec_file(void) FFI_HIDDEN;" in (cwd / "include/ffi_common.h").read_text()
            assert "#include <ffi.h>\n#include <ffi_common.h>" in (cwd / "src/tramp.c").read_text()
            timestamps = {p.stat().st_mtime_ns for p in cwd.rglob("*")}
            assert timestamps == {946684800000000000}
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[0] == "/usr/bin/make":
            if command[1:] == ["install"]:
                install_fixture(prefix)
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(stdout="\n".join(members), stderr="", returncode=0)
        if command[1:2] == ["p"]:
            return SimpleNamespace(stdout=arm64_elf(), stderr=b"", returncode=0)
        raise AssertionError(command)

    monkeypatch.setattr("tools.android_build.build_libffi_android.shutil.which",
                        lambda name: "/usr/bin/make")
    result = build_libffi_android(source_archive=source, ndk=ndk, prefix=prefix, runner=runner)
    assert result.archive.read_bytes() == b"fake archive"
    assert result.header.is_file() and result.target_header.is_file() and result.pkg_config.is_file()
    assert result.target == "aarch64-linux-android" and result.api == 29
    assert result.object_count == len(members)
    configure = calls[0][0]
    assert "--host=aarch64-linux-android" in configure
    assert "--build=x86_64-pc-linux-gnu" in configure
    assert "--disable-shared" in configure and "--enable-static" in configure
    assert "--disable-docs" in configure
    assert all(call[1]["capture_output"] is False for call in calls[:3])
    assert all(call[1]["text"] is False for call in calls if call[0][1:2] == ["p"])
    assert not (prefix / "lib/libffi.so").exists()


def test_libffi_builder_rejects_non_arm64_archive_member(tmp_path, monkeypatch):
    ndk, source, prefix = make_ndk(tmp_path), make_archive(tmp_path / "libffi.tar.gz"), tmp_path / "prefix"

    def runner(command, **kwargs):
        if command[0] == "/bin/sh" or command[1:] in (["-j2"], ["install"]):
            if command[1:] == ["install"]:
                install_fixture(prefix)
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(stdout="ffi.o\nsysv.o", stderr="", returncode=0)
        if command[1:2] == ["p"]:
            data = bytearray(arm64_elf())
            data[18:20] = struct.pack("<H", 62)
            return SimpleNamespace(stdout=bytes(data), stderr=b"", returncode=0)
        raise AssertionError(command)

    monkeypatch.setattr("tools.android_build.build_libffi_android.shutil.which",
                        lambda name: "/usr/bin/make")
    with pytest.raises(LibffiBuildError, match="AArch64 object"):
        build_libffi_android(source_archive=source, ndk=ndk, prefix=prefix, runner=runner)


def test_libffi_builder_requires_aarch64_assembly_member(tmp_path, monkeypatch):
    ndk, source, prefix = make_ndk(tmp_path), make_archive(tmp_path / "libffi.tar.gz"), tmp_path / "prefix"

    def runner(command, **kwargs):
        if command[0] == "/bin/sh" or command[1:] in (["-j2"], ["install"]):
            if command[1:] == ["install"]:
                install_fixture(prefix)
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(stdout="prep_cif.o\nffi.o", stderr="", returncode=0)
        raise AssertionError(command)

    monkeypatch.setattr("tools.android_build.build_libffi_android.shutil.which",
                        lambda name: "/usr/bin/make")
    with pytest.raises(LibffiBuildError, match="sysv.o"):
        build_libffi_android(source_archive=source, ndk=ndk, prefix=prefix, runner=runner)


def test_libffi_builder_rejects_incomplete_source_tree(tmp_path, monkeypatch):
    ndk = make_ndk(tmp_path)
    archive = tmp_path / "incomplete.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("libffi/configure")
        info.mode, info.size = 0o755, 1
        bundle.addfile(info, io.BytesIO(b"x"))
    monkeypatch.setattr("tools.android_build.build_libffi_android.shutil.which",
                        lambda name: "/usr/bin/make")
    with pytest.raises(LibffiBuildError, match="exactly one complete"):
        build_libffi_android(source_archive=archive, ndk=ndk, prefix=tmp_path / "prefix")
