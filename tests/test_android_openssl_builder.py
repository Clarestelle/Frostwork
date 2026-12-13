import io
import struct
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.android_build.build_openssl_android import (
    OpenSSLBuildError,
    build_openssl_android,
)


def make_ndk(root: Path, api: int = 29) -> Path:
    ndk = root / "ndk"
    toolchain = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    binary = toolchain / "bin"
    binary.mkdir(parents=True)
    (toolchain / "sysroot").mkdir()
    for name in (
        f"aarch64-linux-android{api}-clang",
        f"aarch64-linux-android{api}-clang++",
        "llvm-ar", "llvm-ranlib", "llvm-strip", "llvm-nm",
    ):
        (binary / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return ndk


def make_archive(path: Path) -> Path:
    files = {
        "Configure": b"#!/usr/bin/perl\nexit 0;\n",
        "Configurations/15-android.conf": b"# Android targets\n",
        "include/openssl/ssl.h.in": b"/* ssl */\n",
        "include/openssl/crypto.h.in": b"/* crypto */\n",
        "crypto/README": b"crypto sources\n",
        "VERSION.dat": b"MAJOR=3\nMINOR=5\nPATCH=9\n",
    }
    with tarfile.open(path, "w:gz") as archive:
        for name, payload in files.items():
            info = tarfile.TarInfo(f"openssl-3.5.9/{name}")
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
    lib = prefix / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "libcrypto.a").write_bytes(b"crypto archive")
    (lib / "libssl.a").write_bytes(b"ssl archive")
    include = prefix / "include/openssl"
    include.mkdir(parents=True)
    for name in ("ssl.h", "crypto.h", "opensslconf.h"):
        (include / name).write_text("/* generated header */\n", encoding="utf-8")
    pc = lib / "pkgconfig"
    pc.mkdir()
    (pc / "libcrypto.pc").write_text("Name: libcrypto\n", encoding="utf-8")
    (pc / "libssl.pc").write_text("Name: libssl\n", encoding="utf-8")


def test_openssl_builder_installs_and_audits_static_android_arm64_libraries(
    tmp_path, monkeypatch
):
    ndk = make_ndk(tmp_path)
    source = make_archive(tmp_path / "openssl.tar.gz")
    prefix = tmp_path / "prefix"
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        if command[0] == "/usr/bin/perl":
            assert command[1:3] == ["Configure", "android-arm64"]
            assert kwargs["env"]["ANDROID_API"] == "29"
            assert kwargs["env"]["ANDROID_NDK_ROOT"].endswith("/ndk")
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[0] == "/usr/bin/make" and command[1:] == ["-j2"]:
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[0] == "/usr/bin/make" and command[1:] == ["install_sw"]:
            install_fixture(prefix)
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            members = ["crypto.o"] if command[-1].endswith("libcrypto.a") else ["ssl.o"]
            return SimpleNamespace(stdout="\n".join(members), stderr="", returncode=0)
        if command[1:2] == ["p"]:
            return SimpleNamespace(stdout=arm64_elf(), stderr=b"", returncode=0)
        raise AssertionError(command)

    monkeypatch.setattr(
        "tools.android_build.build_openssl_android.shutil.which",
        lambda name: {
            "perl": "/usr/bin/perl",
            "make": "/usr/bin/make",
        }.get(name),
    )
    result = build_openssl_android(
        source_archive=source, ndk=ndk, prefix=prefix, runner=runner
    )

    assert result.crypto_archive.read_bytes() == b"crypto archive"
    assert result.ssl_archive.read_bytes() == b"ssl archive"
    assert result.crypto_pkg_config.is_file() and result.ssl_pkg_config.is_file()
    assert result.target == "aarch64-linux-android" and result.api == 29
    assert result.crypto_object_count == result.ssl_object_count == 1
    configure = calls[0][0]
    assert "android-arm64" in configure
    assert "--libdir=lib" in configure
    assert "no-shared" in configure and "no-tests" in configure
    assert "no-apps" in configure and "no-docs" in configure
    assert all(call[1]["capture_output"] is False for call in calls[:3])
    assert not (prefix / "lib/libcrypto.so").exists()
    assert not (prefix / "lib/libssl.so").exists()


def test_openssl_builder_rejects_non_arm64_archive_member(tmp_path, monkeypatch):
    ndk = make_ndk(tmp_path)
    source = make_archive(tmp_path / "openssl.tar.gz")
    prefix = tmp_path / "prefix"

    def runner(command, **kwargs):
        if command[0] in ("/usr/bin/perl", "/usr/bin/make"):
            if command[1:] == ["install_sw"]:
                install_fixture(prefix)
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if command[1:2] == ["t"]:
            return SimpleNamespace(stdout="crypto.o", stderr="", returncode=0)
        if command[1:2] == ["p"]:
            invalid = bytearray(arm64_elf())
            invalid[18:20] = struct.pack("<H", 62)
            return SimpleNamespace(stdout=bytes(invalid), stderr=b"", returncode=0)
        raise AssertionError(command)

    monkeypatch.setattr(
        "tools.android_build.build_openssl_android.shutil.which",
        lambda name: "/usr/bin/perl" if name == "perl" else "/usr/bin/make",
    )
    with pytest.raises(OpenSSLBuildError, match="AArch64 object"):
        build_openssl_android(
            source_archive=source, ndk=ndk, prefix=prefix, runner=runner
        )


def test_openssl_builder_rejects_incomplete_source_tree(tmp_path, monkeypatch):
    ndk = make_ndk(tmp_path)
    archive = tmp_path / "incomplete.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("openssl/Configure")
        info.size = 1
        bundle.addfile(info, io.BytesIO(b"x"))
    monkeypatch.setattr(
        "tools.android_build.build_openssl_android.shutil.which",
        lambda name: "/usr/bin/perl" if name == "perl" else "/usr/bin/make",
    )
    with pytest.raises(OpenSSLBuildError, match="exactly one complete"):
        build_openssl_android(
            source_archive=archive, ndk=ndk, prefix=tmp_path / "prefix"
        )
