"""Cross-build the pinned XZ Utils liblzma static library for Android ARM64."""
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

XZ_VERSION = "5.2.5"


class XzBuildError(RuntimeError):
    """Raised when the pinned XZ Android build is invalid or incomplete."""


@dataclass(frozen=True)
class XzBuildResult:
    archive: Path
    header: Path
    pkg_config: Path
    target: str
    api: int
    object_count: int


def _find_xz_source(root: Path) -> Path:
    candidates = [
        p.parent for p in root.rglob("configure")
        if p.is_file() and (p.parent / "configure.ac").is_file()
        and (p.parent / "src/liblzma/Makefile.am").is_file()
    ]
    if len(candidates) != 1:
        raise XzBuildError(
            "XZ source archive must contain exactly one complete 5.2.5 source tree; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def _enable_install_helper(source: Path) -> None:
    """Restore the executable bit on the pinned source's install helper."""
    install_helper = source / "build-aux" / "install-sh"
    if not install_helper.is_file():
        raise XzBuildError("XZ source archive is missing build-aux/install-sh")
    os.chmod(install_helper, install_helper.stat().st_mode | 0o111)


def _normalize_source_timestamps(source: Path) -> None:
    """Prevent extraction order from triggering unavailable Autotools regeneration."""
    fixed_time = 946684800
    entries = sorted(source.rglob("*"), key=lambda path: len(path.parts), reverse=True)
    for path in entries:
        os.utime(path, (fixed_time, fixed_time), follow_symlinks=False)
    os.utime(source, (fixed_time, fixed_time), follow_symlinks=False)


def _run(
    runner: Callable, command: list[str], cwd: Path, env: dict[str, str],
    *, text: bool = True, capture_output: bool = True,
):
    print("FROSTWORK_XZ_COMMAND=" + repr(command))
    try:
        return runner(
            command, cwd=cwd, env=env, check=True,
            capture_output=capture_output, text=text,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise XzBuildError(f"XZ Android build command failed: {command[0]}") from exc


def _is_arm64_elf(data: bytes) -> bool:
    return (
        len(data) >= 20 and data[:4] == b"\x7fELF" and data[4] == 2
        and data[5] == 1 and struct.unpack("<H", data[18:20])[0] == 183
    )


def _audit_archive(archive: Path, ar: str, runner: Callable) -> int:
    result = _run(runner, [ar, "t", str(archive)], archive.parent, dict(os.environ))
    members = [x.strip() for x in result.stdout.splitlines() if x.strip()]
    if not members or len(members) != len(set(members)):
        raise XzBuildError("liblzma.a is empty or contains duplicate archive members")
    for member in members:
        item = _run(
            runner, [ar, "p", str(archive), member], archive.parent,
            dict(os.environ), text=False,
        )
        payload = item.stdout
        if not _is_arm64_elf(payload):
            raise XzBuildError("liblzma.a contains a non-ELF64 AArch64 object: " + member)
    return len(members)


def build_xz_android(
    *, source_archive: str | Path, ndk: str | Path, prefix: str | Path,
    api: int = 29, runner: Callable = subprocess.run,
) -> XzBuildResult:
    """Build and install only static liblzma; never execute target utilities."""
    source_archive = Path(source_archive).resolve()
    prefix = Path(prefix).resolve()
    if not source_archive.is_file():
        raise XzBuildError(f"XZ source archive does not exist: {source_archive}")
    make = shutil.which("make")
    if not make:
        raise XzBuildError("GNU make is required for the XZ source build")
    try:
        toolchain = create_android_ndk_environment(ndk=ndk, prefix=prefix, api=api)
    except AndroidNdkEnvironmentError as exc:
        raise XzBuildError(str(exc)) from exc

    with tempfile.TemporaryDirectory(prefix="frostwork-xz-") as temporary:
        extracted = Path(temporary) / "source"
        safe_extract_source_tarball(source_archive, extracted)
        source = _find_xz_source(extracted)
        _normalize_source_timestamps(source)
        _enable_install_helper(source)
        configure = source / "configure"
        # Safe source extraction intentionally does not restore executable bits.
        # Invoke the verified source script through the host shell instead.
        configure_args = [
            "/bin/sh", str(configure), "--build=x86_64-pc-linux-gnu",
            "--host=aarch64-linux-android", f"--prefix={prefix}",
            "--disable-shared", "--enable-static", "--disable-xz",
            "--disable-xzdec", "--disable-lzmadec", "--disable-lzmainfo",
            "--disable-lzma-links", "--disable-scripts", "--disable-doc",
            "--disable-nls", "--disable-symbol-versions",
            "--disable-dependency-tracking", "--enable-threads=posix",
        ]
        # Keep configure/make output in the CI log; these are target-build diagnostics.
        _run(runner, configure_args, source, toolchain.environment, capture_output=False)
        _run(runner, [make, "-j2"], source, toolchain.environment, capture_output=False)
        _run(runner, [make, "install"], source, toolchain.environment, capture_output=False)

    archive = prefix / "lib/liblzma.a"
    header = prefix / "include/lzma.h"
    pc = prefix / "lib/pkgconfig/liblzma.pc"
    missing = [str(p) for p in (archive, header, pc) if not p.is_file()]
    if missing:
        raise XzBuildError("XZ install is missing required development files: " + ", ".join(missing))
    if archive.stat().st_size == 0:
        raise XzBuildError("installed liblzma.a is empty")
    count = _audit_archive(archive, toolchain.environment["AR"], runner)
    if (prefix / "lib/liblzma.so").exists():
        raise XzBuildError("XZ build unexpectedly installed a shared liblzma")
    print(
        "FROSTWORK_XZ_ANDROID_BUILD="
        f"version={XZ_VERSION};target={toolchain.target};api={toolchain.api};"
        f"archive={archive};objects={count};static_only=true"
    )
    return XzBuildResult(archive, header, pc, toolchain.target, toolchain.api, count)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--api", type=int, default=29)
    args = parser.parse_args()
    build_xz_android(
        source_archive=args.source_archive, ndk=args.ndk,
        prefix=args.prefix, api=args.api,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
