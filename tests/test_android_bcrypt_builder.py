import os
import subprocess
import sys

import pytest

from tools.android_build.build_native_probe import NativeBuildError
from tools.android_build.build_bcrypt_android import (
    BCRYPT_ABI_TAG,
    BCRYPT_SHA256,
    BCRYPT_SOURCE_URL,
    BCRYPT_VERSION,
    append_bcrypt_soname_rustflag,
    prefer_portable_abi3_suffix,
    normalize_bcrypt_abi3_extension,
    build_bcrypt_android,
    expected_bcrypt_wheel_name,
)


def test_bcrypt_source_is_pinned_to_the_upstream_pypi_sdist():
    assert BCRYPT_VERSION == "5.1.0"
    assert BCRYPT_SHA256 == (
        "2af663381d5f8846b05b05b375ec6f86f6d483990f4b902e95cf287ed86a8e77"
    )
    assert BCRYPT_SOURCE_URL.endswith("/bcrypt-5.1.0.tar.gz")
    assert "files.pythonhosted.org" in BCRYPT_SOURCE_URL


def test_bcrypt_wheel_uses_stable_abi_and_android_platform_tag():
    assert BCRYPT_ABI_TAG == "cp39-abi3"
    assert expected_bcrypt_wheel_name(29) == (
        "bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl"
    )


def test_bcrypt_soname_flag_preserves_android_page_alignment():
    env = {
        "CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS":
            "-Lnative=/python/lib -C link-arg=-Wl,-z,max-page-size=16384"
    }
    append_bcrypt_soname_rustflag(env)
    flags = env["CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"]
    assert "-Wl,-z,max-page-size=16384" in flags
    assert "-Wl,-soname,_bcrypt.abi3.so" in flags


def test_bcrypt_soname_flag_rejects_missing_target_rustflags():
    with pytest.raises(NativeBuildError, match="Rust linker flags are missing"):
        append_bcrypt_soname_rustflag({})


def test_cpython_315_build_prefers_portable_abi3_suffix(tmp_path):
    environment = os.environ.copy()
    original_pythonpath = environment.get("PYTHONPATH", "")
    shim_dir = tmp_path / "python-startup"
    prefer_portable_abi3_suffix(environment, shim_dir)

    pythonpath_entries = environment["PYTHONPATH"].split(os.pathsep)
    assert pythonpath_entries[0] == str(shim_dir)
    if original_pythonpath:
        assert pythonpath_entries[1] == original_pythonpath

    sitecustomize_path = shim_dir / "sitecustomize.py"
    sitecustomize = sitecustomize_path.read_text(encoding="utf-8")
    compile(sitecustomize, str(sitecustomize_path), "exec")

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import importlib.machinery, sysconfig; "
            "print(repr(sysconfig.get_config_var('SOABI_PLATFORM'))); "
            "print(importlib.machinery.EXTENSION_SUFFIXES[0])",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    assert result.stdout.splitlines() == ["''", ".abi3.so"]


def test_bcrypt_wheel_normalizes_host_qualified_abi3_member_and_record(tmp_path):
    import base64
    import csv
    import hashlib
    import io
    import zipfile

    wheel = tmp_path / "bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl"
    extension_name = "bcrypt/_bcrypt.abi3-x86_64-linux-gnu.so"
    extension_data = b"fake-elf-extension"
    record_name = "bcrypt-5.1.0.dist-info/RECORD"
    rows = [
        [extension_name, "", ""],
        [record_name, "", ""],
    ]
    record_buffer = io.StringIO(newline="")
    csv.writer(record_buffer, lineterminator="\n").writerows(rows)
    extension_info = zipfile.ZipInfo(extension_name)
    extension_info.create_system = 3
    extension_info.external_attr = 0o100755 << 16
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(extension_info, extension_data)
        archive.writestr(record_name, record_buffer.getvalue())

    normalize_bcrypt_abi3_extension(wheel)

    with zipfile.ZipFile(wheel) as archive:
        assert "bcrypt/_bcrypt.abi3.so" in archive.namelist()
        assert extension_name not in archive.namelist()
        assert archive.read("bcrypt/_bcrypt.abi3.so") == extension_data
        normalized_info = archive.getinfo("bcrypt/_bcrypt.abi3.so")
        assert normalized_info.create_system == 3
        assert normalized_info.external_attr == 0o100755 << 16
        record_data = archive.read(record_name)
        assert record_data.endswith(b"\\n")
        assert b"\\\\n" not in record_data
        updated_rows = list(csv.reader(io.StringIO(record_data.decode())))
    extension_row = next(row for row in updated_rows if row[0] == "bcrypt/_bcrypt.abi3.so")
    expected_digest = base64.urlsafe_b64encode(
        hashlib.sha256(extension_data).digest()
    ).rstrip(b"=").decode("ascii")
    assert extension_row[1] == f"sha256={expected_digest}"
    assert extension_row[2] == str(len(extension_data))


def test_bcrypt_builder_rejects_unsupported_python_minor(tmp_path):
    with pytest.raises(NativeBuildError, match="unsupported CPython minor"):
        build_bcrypt_android(
            prefix=tmp_path, ndk=tmp_path, python_minor="3.13", api=29,
            source_archive=tmp_path / "bcrypt.tar.gz", output_dir=tmp_path / "dist",
        )


def test_bcrypt_builder_requires_matching_host_python(tmp_path):
    minor = "3.15" if sys.version_info.minor == 14 else "3.14"
    source_archive = tmp_path / "bcrypt.tar.gz"
    source_archive.write_bytes(b"placeholder")
    with pytest.raises(NativeBuildError, match="host Python must match"):
        build_bcrypt_android(
            prefix=tmp_path, ndk=tmp_path, python_minor=minor, api=29,
            source_archive=source_archive, output_dir=tmp_path / "dist",
        )
