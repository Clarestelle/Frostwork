"""Cross-build pinned OpenSSL as static Android ARM64 libraries."""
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

OPENSSL_VERSION = "3.5.9"


class OpenSSLBuildError(RuntimeError):
    """Raised when the pinned OpenSSL Android build is invalid or incomplete."""


@dataclass(frozen=True)
class OpenSSLBuildResult:
    crypto_archive: Path
    ssl_archive: Path
    include_dir: Path
    crypto_pkg_config: Path
    ssl_pkg_config: Path
    target: str
    api: int
    crypto_object_count: int
    ssl_object_count: int


def _find_openssl_source(root: Path) -> Path:
    candidates = [
        path.parent for path in root.rglob("Configure")
        if path.is_file()
        and (path.parent / "Configurations/15-android.conf").is_file()
        and (path.parent / "include/openssl/ssl.h.in").is_file()
        and (path.parent / "crypto").is_dir()
        and (path.parent / "VERSION.dat").is_file()
    ]
    if len(candidates) != 1:
        raise OpenSSLBuildError(
            "OpenSSL source archive must contain exactly one complete 3.5.9 Android-capable tree; "
            f"found {len(candidates)}"
        )
    return candidates[0]


def _run(
    runner: Callable,
    command: list[str],
    cwd: Path,
    env: dict[str, str],
    *,
    text: bool = True,
    capture_output: bool = False,
):
    print("FROSTWORK_OPENSSL_COMMAND=" + repr(command))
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
        raise OpenSSLBuildError(
            f"OpenSSL Android build command failed: {command[0]}"
        ) from exc


def _is_arm64_elf(data: bytes) -> bool:
    return (
        len(data) >= 20
        and data[:4] == b"\x7fELF"
        and data[4] == 2
        and data[5] == 1
        and struct.unpack("<H", data[18:20])[0] == 183
    )


def _audit_archive(archive: Path, ar: str, runner: Callable) -> int:
    listed = _run(
        runner, [ar, "t", str(archive)], archive.parent, dict(os.environ),
        capture_output=True,
    )
    members = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
    if not members or len(members) != len(set(members)):
        raise OpenSSLBuildError(
            f"{archive.name} is empty or contains duplicate archive members"
        )
    for member in members:
        result = _run(
            runner, [ar, "p", str(archive), member], archive.parent,
            dict(os.environ), text=False, capture_output=True,
        )
        if not _is_arm64_elf(result.stdout):
            raise OpenSSLBuildError(
                f"{archive.name} contains a non-ELF64 AArch64 object: {member}"
            )
    return len(members)


def build_openssl_android(
    *,
    source_archive: str | Path,
    ndk: str | Path,
    prefix: str | Path,
    api: int = 29,
    runner: Callable = subprocess.run,
) -> OpenSSLBuildResult:
    """Build static libcrypto/libssl for Android ARM64; never run target binaries."""
    source_archive = Path(source_archive).resolve()
    prefix = Path(prefix).resolve()
    if not source_archive.is_file():
        raise OpenSSLBuildError(
            f"OpenSSL source archive does not exist: {source_archive}"
        )
    perl = shutil.which("perl")
    make = shutil.which("make")
    if not perl:
        raise OpenSSLBuildError("Perl is required for the OpenSSL Configure script")
    if not make:
        raise OpenSSLBuildError("GNU make is required for the OpenSSL source build")

    try:
        toolchain = create_android_ndk_environment(
            ndk=ndk, prefix=prefix, api=api
        )
    except AndroidNdkEnvironmentError as exc:
        raise OpenSSLBuildError(str(exc)) from exc

    env = dict(toolchain.environment)
    env["ANDROID_API"] = str(api)
    env["PATH"] = str(toolchain.clang.parent) + os.pathsep + env.get("PATH", "")

    with tempfile.TemporaryDirectory(prefix="frostwork-openssl-") as temporary:
        extracted = Path(temporary) / "source"
        safe_extract_source_tarball(source_archive, extracted)
        source = _find_openssl_source(extracted)
        configure = [
            perl,
            "Configure",
            "android-arm64",
            f"--prefix={prefix}",
            f"--openssldir={prefix / 'ssl'}",
            "--libdir=lib",
            "no-shared",
            "no-tests",
            "no-apps",
            "no-docs",
        ]
        _run(runner, configure, source, env)
        _run(runner, [make, "-j2"], source, env)
        _run(runner, [make, "install_sw"], source, env)

    crypto = prefix / "lib/libcrypto.a"
    ssl = prefix / "lib/libssl.a"
    include_dir = prefix / "include/openssl"
    crypto_pc = prefix / "lib/pkgconfig/libcrypto.pc"
    ssl_pc = prefix / "lib/pkgconfig/libssl.pc"
    required = (
        crypto, ssl, include_dir / "ssl.h", include_dir / "crypto.h",
        include_dir / "opensslconf.h", crypto_pc, ssl_pc,
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise OpenSSLBuildError(
            "OpenSSL install is missing required static development files: "
            + ", ".join(missing)
        )
    for archive in (crypto, ssl):
        if archive.stat().st_size == 0:
            raise OpenSSLBuildError(f"installed {archive.name} is empty")

    crypto_count = _audit_archive(crypto, toolchain.environment["AR"], runner)
    ssl_count = _audit_archive(ssl, toolchain.environment["AR"], runner)
    unexpected_shared = [
        path.name for path in (prefix / "lib").glob("libcrypto.so*")
    ] + [path.name for path in (prefix / "lib").glob("libssl.so*")]
    if unexpected_shared:
        raise OpenSSLBuildError(
            "OpenSSL build unexpectedly installed shared libraries: "
            + ", ".join(unexpected_shared)
        )

    print(
        "FROSTWORK_OPENSSL_ANDROID_BUILD="
        f"version={OPENSSL_VERSION};target={toolchain.target};api={toolchain.api};"
        f"crypto_objects={crypto_count};ssl_objects={ssl_count};static_only=true"
    )
    return OpenSSLBuildResult(
        crypto, ssl, include_dir, crypto_pc, ssl_pc, toolchain.target,
        toolchain.api, crypto_count, ssl_count,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--api", type=int, default=29)
    args = parser.parse_args()
    build_openssl_android(
        source_archive=args.source_archive,
        ndk=args.ndk,
        prefix=args.prefix,
        api=args.api,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
