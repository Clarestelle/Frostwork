import io, struct, tarfile
from pathlib import Path
from types import SimpleNamespace
import pytest
from tools.android_build.build_sqlite_android import SqliteBuildError, build_sqlite_android

def make_ndk(root: Path, api: int = 29) -> Path:
    ndk = root / "ndk"
    tc = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    binary = tc / "bin"
    binary.mkdir(parents=True)
    (tc / "sysroot").mkdir()
    for name in (f"aarch64-linux-android{api}-clang", f"aarch64-linux-android{api}-clang++",
                 "llvm-ar", "llvm-ranlib", "llvm-strip", "llvm-nm"):
        (binary / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return ndk

def make_archive(path: Path, version: str = "3.50.4") -> Path:
    files = {"sqlite3.c": b"/* amalgamation */\n",
             "sqlite3.h": f'#define SQLITE_VERSION        "{version}"\n'.encode() + b"/* API */\n",
             "sqlite3ext.h": b"/* extension API */\n"}
    with tarfile.open(path, "w:gz") as archive:
        for name, payload in files.items():
            info = tarfile.TarInfo(f"sqlite-3.50.4/{name}")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return path

def arm64_elf() -> bytes:
    data = bytearray(64)
    data[:4] = b"\x7fELF"
    data[4:6] = bytes((2, 1))
    data[18:20] = struct.pack("<H", 183)
    return bytes(data)

def test_sqlite_builder_cross_compiles_and_installs_static_android_arm64(tmp_path):
    ndk, source, prefix = make_ndk(tmp_path), make_archive(tmp_path / "sqlite.tar.gz"), tmp_path / "prefix"
    calls = []
    def runner(command, **kwargs):
        calls.append((command, kwargs))
        if command[0].endswith("-clang"):
            Path(command[command.index("-o") + 1]).write_bytes(b"compiled object")
            assert "-DSQLITE_THREADSAFE=1" in command
            assert "-DSQLITE_ENABLE_FTS5" in command
            assert "-DSQLITE_ENABLE_RTREE" in command
            assert "-DSQLITE_ENABLE_SESSION" in command
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["rcs"]:
            Path(command[2]).write_bytes(b"fake archive")
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(stdout="sqlite3.o", stderr="", returncode=0)
        if command[1:2] == ["p"]:
            return SimpleNamespace(stdout=arm64_elf(), stderr=b"", returncode=0)
        if command[0].endswith("llvm-ranlib"):
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        raise AssertionError(command)
    result = build_sqlite_android(source_archive=source, ndk=ndk, prefix=prefix, runner=runner)
    assert result.archive.read_bytes() == b"fake archive"
    assert result.header.is_file() and result.extension_header.is_file()
    pc = result.pkg_config.read_text(encoding="utf-8")
    assert "Version: 3.50.4" in pc and "Libs: -L" in pc and "-lsqlite3" in pc
    assert result.target == "aarch64-linux-android" and result.api == 29
    assert result.object_count == 1
    assert len([c for c in calls if c[0][1:2] == ["p"]]) == 1
    assert not (prefix / "lib/libsqlite3.so").exists()

def test_sqlite_builder_rejects_non_arm64_archive_member(tmp_path):
    ndk, source = make_ndk(tmp_path), make_archive(tmp_path / "sqlite.tar.gz")
    def runner(command, **kwargs):
        if command[0].endswith("-clang"):
            Path(command[command.index("-o") + 1]).write_bytes(b"compiled")
        elif command[1:2] == ["rcs"]:
            Path(command[2]).write_bytes(b"archive")
        elif command[1:2] == ["t"]:
            return SimpleNamespace(stdout="sqlite3.o", stderr="", returncode=0)
        elif command[1:2] == ["p"]:
            invalid = bytearray(arm64_elf())
            invalid[18:20] = struct.pack("<H", 62)
            return SimpleNamespace(stdout=bytes(invalid), stderr=b"", returncode=0)
        elif command[0].endswith("llvm-ranlib"):
            pass
        else:
            raise AssertionError(command)
        return SimpleNamespace(stdout="", stderr="", returncode=0)
    with pytest.raises(SqliteBuildError, match="AArch64 object"):
        build_sqlite_android(source_archive=source, ndk=ndk, prefix=tmp_path / "prefix", runner=runner)

def test_sqlite_builder_rejects_wrong_amalgamation_version(tmp_path):
    with pytest.raises(SqliteBuildError, match="version mismatch"):
        build_sqlite_android(source_archive=make_archive(tmp_path / "wrong.tar.gz", "3.50.3"),
                             ndk=make_ndk(tmp_path), prefix=tmp_path / "prefix")

def test_sqlite_builder_rejects_incomplete_source_tree(tmp_path):
    archive = tmp_path / "incomplete.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("sqlite/README.md")
        info.size = 1
        bundle.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(SqliteBuildError, match="exactly one complete"):
        build_sqlite_android(source_archive=archive, ndk=make_ndk(tmp_path), prefix=tmp_path / "prefix")
