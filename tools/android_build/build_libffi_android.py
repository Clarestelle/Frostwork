"""Cross-build pinned libffi 3.4.4 as an Android ARM64 static library."""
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

from .ndk_environment import AndroidNdkEnvironmentError, create_android_ndk_environment
from .source_artifacts import safe_extract_source_tarball

LIBFFI_VERSION = "3.4.4"


class LibffiBuildError(RuntimeError):
    """Invalid or incomplete libffi Android build."""


@dataclass(frozen=True)
class LibffiBuildResult:
    archive: Path
    header: Path
    target_header: Path
    pkg_config: Path
    target: str
    api: int
    object_count: int


def _find_source(root: Path) -> Path:
    candidates = [
        p.parent for p in root.rglob("configure")
        if p.is_file()
        and (p.parent / "configure.ac").is_file()
        and (p.parent / "configure.host").is_file()
        and (p.parent / "include/ffi.h.in").is_file()
        and (p.parent / "include/ffi_common.h").is_file()
        and (p.parent / "src/tramp.c").is_file()
        and (p.parent / "src/aarch64/ffi.c").is_file()
        and (p.parent / "src/aarch64/sysv.S").is_file()
    ]
    if len(candidates) != 1:
        raise LibffiBuildError(
            "libffi source archive must contain exactly one complete 3.4.4 AArch64 tree; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def _normalize_timestamps(source: Path) -> None:
    fixed = 946684800
    for path in sorted(source.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        os.utime(path, (fixed, fixed), follow_symlinks=False)
    os.utime(source, (fixed, fixed), follow_symlinks=False)


def _enable_helpers(source: Path) -> None:
    install = source / "install-sh"
    if not install.is_file():
        raise LibffiBuildError("libffi source archive is missing install-sh")
    for path in (install, source / "config.guess", source / "config.sub"):
        if path.is_file():
            os.chmod(path, path.stat().st_mode | 0o111)


def _apply_upstream_ffi_fix(source: Path) -> None:
    """Backport libffi upstream ce077e5: declare the shared temp-file helper."""
    common = source / "include/ffi_common.h"
    common_text = common.read_text(encoding="utf-8")
    common_anchor = "int ffi_tramp_is_present (void *closure) FFI_HIDDEN;\n"
    if common_text.count(common_anchor) != 1:
        raise LibffiBuildError("libffi ffi_common.h does not match the pinned 3.4.4 patch context")
    common.write_text(
        common_text.replace(
            common_anchor,
            common_anchor
            + "\n/* Return a file descriptor of a temporary zero-sized file in a\n"
            + "   writable and executable filesystem. */\n"
            + "int open_temp_exec_file(void) FFI_HIDDEN;\n",
            1,
        ),
        encoding="utf-8",
    )

    tramp = source / "src/tramp.c"
    tramp_text = tramp.read_text(encoding="utf-8")
    tramp_anchor = "#ifdef __linux__\n#define _GNU_SOURCE 1\n#endif\n"
    if tramp_text.count(tramp_anchor) != 1:
        raise LibffiBuildError("libffi tramp.c does not match the pinned 3.4.4 patch context")
    tramp.write_text(
        tramp_text.replace(
            tramp_anchor,
            tramp_anchor + "\n#include <ffi.h>\n#include <ffi_common.h>\n",
            1,
        ),
        encoding="utf-8",
    )
    print("FROSTWORK_LIBFFI_SOURCE_PATCH=upstream-ce077e5565366171aa1b4438749b0922fce887a4;applied=true")


def _run(runner: Callable, command: list[str], cwd: Path, env: dict[str, str],
         *, text: bool = True, capture_output: bool = True):
    print("FROSTWORK_LIBFFI_COMMAND=" + repr(command))
    try:
        return runner(command, cwd=cwd, env=env, check=True,
                      capture_output=capture_output, text=text)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LibffiBuildError(f"libffi Android build command failed: {command[0]}") from exc


def _is_arm64_elf(data: bytes) -> bool:
    return (len(data) >= 20 and data[:4] == b"\x7fELF" and data[4] == 2
            and data[5] == 1 and struct.unpack("<H", data[18:20])[0] == 183)


def _audit_archive(archive: Path, ar: str, runner: Callable) -> int:
    result = _run(runner, [ar, "t", str(archive)], archive.parent, dict(os.environ))
    members = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not members or len(members) != len(set(members)):
        raise LibffiBuildError("libffi.a is empty or contains duplicate archive members")
    missing = {"ffi.o", "sysv.o"}.difference(members)
    if missing:
        raise LibffiBuildError(
            "libffi.a is missing AArch64 implementation objects: " + ", ".join(sorted(missing))
        )
    for member in members:
        item = _run(runner, [ar, "p", str(archive), member], archive.parent,
                    dict(os.environ), text=False)
        if not _is_arm64_elf(item.stdout):
            raise LibffiBuildError("libffi.a contains a non-ELF64 AArch64 object: " + member)
    return len(members)


def build_libffi_android(*, source_archive: str | Path, ndk: str | Path,
                         prefix: str | Path, api: int = 29,
                         runner: Callable = subprocess.run) -> LibffiBuildResult:
    """Build and install static libffi without executing Android target binaries."""
    source_archive, prefix = Path(source_archive).resolve(), Path(prefix).resolve()
    if not source_archive.is_file():
        raise LibffiBuildError(f"libffi source archive does not exist: {source_archive}")
    make = shutil.which("make")
    if not make:
        raise LibffiBuildError("GNU make is required for the libffi source build")
    try:
        toolchain = create_android_ndk_environment(ndk=ndk, prefix=prefix, api=api)
    except AndroidNdkEnvironmentError as exc:
        raise LibffiBuildError(str(exc)) from exc

    with tempfile.TemporaryDirectory(prefix="frostwork-libffi-") as temporary:
        extracted = Path(temporary) / "source"
        safe_extract_source_tarball(source_archive, extracted)
        source = _find_source(extracted)
        _normalize_timestamps(source)
        _enable_helpers(source)
        _apply_upstream_ffi_fix(source)
        configure = [
            "/bin/sh", str(source / "configure"),
            "--build=x86_64-pc-linux-gnu",
            "--host=aarch64-linux-android",
            f"--prefix={prefix}",
            "--disable-shared", "--enable-static", "--disable-docs",
        ]
        _run(runner, configure, source, toolchain.environment, capture_output=False)
        _run(runner, [make, "-j2"], source, toolchain.environment, capture_output=False)
        _run(runner, [make, "install"], source, toolchain.environment, capture_output=False)

    archive = prefix / "lib/libffi.a"
    header = prefix / "include/ffi.h"
    target_header = prefix / "include/ffitarget.h"
    pkg_config = prefix / "lib/pkgconfig/libffi.pc"
    missing = [str(p) for p in (archive, header, target_header, pkg_config) if not p.is_file()]
    if missing:
        raise LibffiBuildError("libffi install is missing required development files: "
                               + ", ".join(missing))
    if archive.stat().st_size == 0:
        raise LibffiBuildError("installed libffi.a is empty")
    count = _audit_archive(archive, toolchain.environment["AR"], runner)
    if (prefix / "lib/libffi.so").exists():
        raise LibffiBuildError("libffi build unexpectedly installed a shared library")
    print("FROSTWORK_LIBFFI_ANDROID_BUILD="
          f"version={LIBFFI_VERSION};target={toolchain.target};api={toolchain.api};"
          f"archive={archive};objects={count};static_only=true")
    return LibffiBuildResult(archive, header, target_header, pkg_config,
                             toolchain.target, toolchain.api, count)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--api", type=int, default=29)
    args = parser.parse_args()
    build_libffi_android(source_archive=args.source_archive, ndk=args.ndk,
                         prefix=args.prefix, api=args.api)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
