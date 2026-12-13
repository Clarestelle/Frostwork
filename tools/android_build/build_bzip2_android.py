"""Cross-build the pinned bzip2 static library for Android ARM64."""
from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .ndk_environment import (
    AndroidNdkEnvironmentError,
    create_android_ndk_environment,
)
from .source_artifacts import safe_extract_source_tarball


BZIP2_VERSION = "1.0.8"
BZIP2_OBJECTS = (
    "blocksort.o",
    "huffman.o",
    "crctable.o",
    "randtable.o",
    "compress.o",
    "decompress.o",
    "bzlib.o",
)
BZIP2_SOURCES = tuple(name[:-2] + ".c" for name in BZIP2_OBJECTS)


class Bzip2BuildError(RuntimeError):
    """Raised when the pinned bzip2 Android build is invalid or incomplete."""


@dataclass(frozen=True)
class Bzip2BuildResult:
    """Installed target archive and public header."""

    archive: Path
    header: Path
    target: str
    api: int


def _find_bzip2_source(extracted: Path) -> Path:
    candidates = [
        path.parent
        for path in extracted.rglob("Makefile")
        if (path.parent / "bzlib.h").is_file()
        and all((path.parent / name).is_file() for name in BZIP2_SOURCES)
    ]
    if len(candidates) != 1:
        raise Bzip2BuildError(
            "bzip2 source archive must contain exactly one complete 1.0.8 source tree; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def _is_android_arm64_elf(data: bytes) -> bool:
    return (
        len(data) >= 20
        and data[:4] == b"\x7fELF"
        and data[4] == 2
        and data[5] == 1
        and struct.unpack("<H", data[18:20])[0] == 183
    )


def _run_checked(
    runner: Callable,
    command: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    capture_output: bool = False,
    text: bool = True,
):
    print("FROSTWORK_BZIP2_COMMAND=" + repr(command))
    try:
        return runner(
            command,
            cwd=cwd,
            env=env,
            check=True,
            capture_output=capture_output,
            text=text,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise Bzip2BuildError(f"bzip2 Android build command failed: {command[0]}") from exc


def _install_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def build_bzip2_android(
    *,
    source_archive: str | Path,
    ndk: str | Path,
    prefix: str | Path,
    api: int = 29,
    runner: Callable = subprocess.run,
) -> Bzip2BuildResult:
    """Build only libbz2.a; never execute a cross-compiled Android host utility."""
    source_archive = Path(source_archive).resolve()
    prefix = Path(prefix).resolve()
    if not source_archive.is_file():
        raise Bzip2BuildError(f"bzip2 source archive does not exist: {source_archive}")

    make = shutil.which("make")
    if not make:
        raise Bzip2BuildError("GNU make is required for the bzip2 source build")

    try:
        toolchain = create_android_ndk_environment(
            ndk=ndk,
            prefix=prefix,
            api=api,
        )
    except AndroidNdkEnvironmentError as exc:
        raise Bzip2BuildError(str(exc)) from exc

    with tempfile.TemporaryDirectory(prefix="frostwork-bzip2-") as temporary:
        extracted = Path(temporary) / "source"
        safe_extract_source_tarball(source_archive, extracted)
        source = _find_bzip2_source(extracted)
        archive = source / "libbz2.a"

        command = [
            make,
            "-f",
            "Makefile",
            "libbz2.a",
            f"CC={toolchain.environment['CC']}",
            f"AR={toolchain.environment['AR']}",
            f"RANLIB={toolchain.environment['RANLIB']}",
            "CFLAGS=-O2 -fPIC -D_FILE_OFFSET_BITS=64",
        ]
        _run_checked(
            runner,
            command,
            cwd=source,
            env=toolchain.environment,
        )
        if not archive.is_file() or archive.stat().st_size == 0:
            raise Bzip2BuildError("bzip2 build did not produce a non-empty libbz2.a")

        listed = _run_checked(
            runner,
            [toolchain.environment["AR"], "t", str(archive)],
            capture_output=True,
            text=True,
        )
        members = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        if len(members) != len(set(members)) or set(members) != set(BZIP2_OBJECTS):
            raise Bzip2BuildError(
                "libbz2.a contains an unexpected object set: " + repr(members)
            )

        for member in BZIP2_OBJECTS:
            extracted_object = _run_checked(
                runner,
                [toolchain.environment["AR"], "p", str(archive), member],
                capture_output=True,
                text=False,
            ).stdout
            if not _is_android_arm64_elf(extracted_object):
                raise Bzip2BuildError(
                    f"libbz2.a member is not an ELF64 little-endian AArch64 object: {member}"
                )

        installed_archive = prefix / "lib" / "libbz2.a"
        installed_header = prefix / "include" / "bzlib.h"
        _install_file(archive, installed_archive)
        _install_file(source / "bzlib.h", installed_header)

    print(
        "FROSTWORK_BZIP2_ANDROID_BUILD="
        f"version={BZIP2_VERSION};target={toolchain.target};api={toolchain.api};"
        f"archive={installed_archive};header={installed_header};objects={len(BZIP2_OBJECTS)}"
    )
    return Bzip2BuildResult(
        archive=installed_archive,
        header=installed_header,
        target=toolchain.target,
        api=toolchain.api,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--api", type=int, default=29)
    args = parser.parse_args()
    build_bzip2_android(
        source_archive=args.source_archive,
        ndk=args.ndk,
        prefix=args.prefix,
        api=args.api,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
