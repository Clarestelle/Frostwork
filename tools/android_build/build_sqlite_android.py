"""Cross-build the pinned SQLite amalgamation as a static Android ARM64 library."""
from __future__ import annotations
import argparse, os, re, shutil, struct, subprocess, tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from .ndk_environment import AndroidNdkEnvironmentError, create_android_ndk_environment
from .source_artifacts import safe_extract_source_tarball
SQLITE_VERSION = "3.50.4"
class SqliteBuildError(RuntimeError):
    """Raised when the pinned SQLite Android build is invalid or incomplete."""
@dataclass(frozen=True)
class SqliteBuildResult:
    archive: Path
    header: Path
    extension_header: Path
    pkg_config: Path
    target: str
    api: int
    object_count: int
def _find_sqlite_source(root: Path) -> Path:
    candidates = [p.parent for p in root.rglob("sqlite3.c") if p.is_file()
                  and (p.parent / "sqlite3.h").is_file()
                  and (p.parent / "sqlite3ext.h").is_file()]
    if len(candidates) != 1:
        raise SqliteBuildError("SQLite source archive must contain exactly one complete 3.50.4 amalgamation; "
                               f"found {len(candidates)}")
    source = candidates[0]
    header = (source / "sqlite3.h").read_text(encoding="utf-8", errors="replace")
    match = re.search(r'^#define\s+SQLITE_VERSION\s+"([^"]+)"', header, re.MULTILINE)
    if not match or match.group(1) != SQLITE_VERSION:
        actual = match.group(1) if match else "unknown"
        raise SqliteBuildError(f"SQLite amalgamation version mismatch: expected {SQLITE_VERSION}, got {actual}")
    return source
def _run(runner: Callable, command: list[str], cwd: Path, env: dict[str, str],
         *, text: bool = True, capture_output: bool = False):
    print("FROSTWORK_SQLITE_COMMAND=" + repr(command))
    try:
        return runner(command, cwd=cwd, env=env, check=True,
                      capture_output=capture_output, text=text)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SqliteBuildError(f"SQLite Android build command failed: {command[0]}") from exc
def _is_arm64_elf(data: bytes) -> bool:
    return (len(data) >= 20 and data[:4] == b"\x7fELF" and data[4] == 2
            and data[5] == 1 and struct.unpack("<H", data[18:20])[0] == 183)
def _audit_archive(archive: Path, ar: str, runner: Callable) -> int:
    listed = _run(runner, [ar, "t", str(archive)], archive.parent, dict(os.environ), capture_output=True)
    members = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
    if not members or len(members) != len(set(members)):
        raise SqliteBuildError(f"{archive.name} is empty or contains duplicate archive members")
    for member in members:
        result = _run(runner, [ar, "p", str(archive), member], archive.parent,
                      dict(os.environ), text=False, capture_output=True)
        if not _is_arm64_elf(result.stdout):
            raise SqliteBuildError(f"{archive.name} contains a non-ELF64 AArch64 object: {member}")
    return len(members)
def _install_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
def build_sqlite_android(*, source_archive: str | Path, ndk: str | Path,
                         prefix: str | Path, api: int = 29,
                         runner: Callable = subprocess.run) -> SqliteBuildResult:
    """Compile the pinned SQLite amalgamation for Android; never run target binaries."""
    source_archive, prefix = Path(source_archive).resolve(), Path(prefix).resolve()
    if not source_archive.is_file():
        raise SqliteBuildError(f"SQLite source archive does not exist: {source_archive}")
    try:
        toolchain = create_android_ndk_environment(ndk=ndk, prefix=prefix, api=api)
    except AndroidNdkEnvironmentError as exc:
        raise SqliteBuildError(str(exc)) from exc
    env = dict(toolchain.environment)
    cc, ar, ranlib = env["CC"], env["AR"], env["RANLIB"]
    cflags = ["-O2", "-fPIC", "-D_FILE_OFFSET_BITS=64", "-DSQLITE_THREADSAFE=1",
              "-DSQLITE_ENABLE_FTS5", "-DSQLITE_ENABLE_RTREE", "-DSQLITE_ENABLE_SESSION",
              "-DSQLITE_ENABLE_PREUPDATE_HOOK", "-DSQLITE_ENABLE_COLUMN_METADATA"]
    with tempfile.TemporaryDirectory(prefix="frostwork-sqlite-") as temporary:
        extracted = Path(temporary) / "source"
        safe_extract_source_tarball(source_archive, extracted)
        source = _find_sqlite_source(extracted)
        obj, archive = Path(temporary) / "sqlite3.o", Path(temporary) / "libsqlite3.a"
        _run(runner, [cc, *cflags, "-c", str(source / "sqlite3.c"), "-o", str(obj)], source, env)
        if not obj.is_file() or obj.stat().st_size == 0:
            raise SqliteBuildError("SQLite cross-compile did not produce sqlite3.o")
        _run(runner, [ar, "rcs", str(archive), str(obj)], source, env)
        _run(runner, [ranlib, str(archive)], source, env)
        if not archive.is_file() or archive.stat().st_size == 0:
            raise SqliteBuildError("SQLite archive step did not produce libsqlite3.a")
        count = _audit_archive(archive, ar, runner)
        installed_archive = prefix / "lib/libsqlite3.a"
        installed_header = prefix / "include/sqlite3.h"
        installed_ext = prefix / "include/sqlite3ext.h"
        pc = prefix / "lib/pkgconfig/sqlite3.pc"
        _install_file(archive, installed_archive)
        _install_file(source / "sqlite3.h", installed_header)
        _install_file(source / "sqlite3ext.h", installed_ext)
        pc.parent.mkdir(parents=True, exist_ok=True)
        pc.write_text(
            f"prefix={prefix}\n"
            "exec_prefix=${prefix}\n"
            "libdir=${exec_prefix}/lib\n"
            "includedir=${prefix}/include\n\n"
            "Name: SQLite\nDescription: SQL database engine\n"
            f"Version: {SQLITE_VERSION}\n"
            "Libs: -L${libdir} -lsqlite3\n"
            "Libs.private: -ldl -lm\n"
            "Cflags: -I${includedir}\n", encoding="utf-8")
    if installed_archive.stat().st_size == 0:
        raise SqliteBuildError("installed libsqlite3.a is empty")
    if list((prefix / "lib").glob("libsqlite3.so*")):
        raise SqliteBuildError("SQLite build unexpectedly installed a shared library")
    print("FROSTWORK_SQLITE_ANDROID_BUILD="
          f"version={SQLITE_VERSION};target={toolchain.target};api={toolchain.api};"
          f"objects={count};static_only=true;threadsafe=true")
    return SqliteBuildResult(installed_archive, installed_header, installed_ext,
                             pc, toolchain.target, toolchain.api, count)
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--api", type=int, default=29)
    args = parser.parse_args()
    build_sqlite_android(source_archive=args.source_archive, ndk=args.ndk, prefix=args.prefix, api=args.api)
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
