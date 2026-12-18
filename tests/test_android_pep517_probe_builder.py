from pathlib import Path
import sys

import pytest

from tools.android_build.build_pep517_probe import build_pep517_probe
from tools.android_build.build_native_probe import NativeBuildError
from tools.android_build.pep517_android import (
    AndroidPep517EnvironmentError,
    create_android_pep517_environment,
)


def _target_minor():
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def _make_android_inputs(tmp_path, minor):
    prefix = tmp_path / "prefix"
    include = prefix / "include" / f"python{minor}"
    lib = prefix / "lib"
    include.mkdir(parents=True)
    lib.mkdir(parents=True)
    (include / "Python.h").write_text("/* test header */")
    (lib / f"libpython{minor}.so").write_bytes(b"test")

    ndk = tmp_path / "ndk"
    prebuilt = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    bindir = prebuilt / "bin"
    bindir.mkdir(parents=True)
    for executable in ("clang", "clang++", "llvm-readelf"):
        (bindir / executable).write_text("#!/bin/sh\nexit 0\n")
    (prebuilt / "sysroot").mkdir()
    return prefix, ndk


@pytest.mark.skipif(
    sys.version_info[:2] not in {(3, 14), (3, 15)},
    reason="Android PEP 517 environment currently targets CPython 3.14 and 3.15",
)
def test_android_pep517_environment_sets_target_compilers_and_cleans_host_paths(tmp_path):
    minor = _target_minor()
    prefix, ndk = _make_android_inputs(tmp_path, minor)
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"
    host_env = {
        "PATH": "/usr/bin",
        "CPATH": "/host/include",
        "C_INCLUDE_PATH": "/host/c",
        "CPLUS_INCLUDE_PATH": "/host/cpp",
        "LIBRARY_PATH": "/host/lib",
        "KEEP_ME": "preserved",
    }

    result = create_android_pep517_environment(
        prefix=prefix,
        ndk=ndk,
        python_minor=minor,
        api=29,
        extension_suffix=suffix,
        base_environment=host_env,
    )

    env = result.environment
    assert env["CC"].endswith("clang --target=aarch64-linux-android29")
    assert env["CXX"].endswith("clang++ --target=aarch64-linux-android29 -stdlib=libc++")
    assert env["FROSTWORK_ANDROID_PLATFORM_TAG"] == "android_29_arm64_v8a"
    assert env["FROSTWORK_ANDROID_EXTENSION_SUFFIX"] == suffix
    assert env["FROSTWORK_ANDROID_INCLUDE"] == str(result.include_dir)
    assert env["FROSTWORK_ANDROID_LIB"] == str(result.lib_dir)
    assert env["KEEP_ME"] == "preserved"
    assert not {"CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH"} & env.keys()
    for linker_name in ("LDSHARED", "LDCXXSHARED", "FROSTWORK_ANDROID_LINKER"):
        linker = env[linker_name]
        assert "-Wl,-z,max-page-size=16384" in linker
        assert "-Wl,--no-undefined" in linker
        assert "-Wl,--no-as-needed" in linker
        assert f"-L{result.lib_dir}" in linker
        assert f"-lpython{minor}" in linker
        assert "-Wl,-rpath" not in linker


@pytest.mark.skipif(
    sys.version_info[:2] not in {(3, 14), (3, 15)},
    reason="Android PEP 517 environment currently targets CPython 3.14 and 3.15",
)
def test_android_pep517_environment_rejects_missing_target_inputs(tmp_path):
    minor = _target_minor()
    prefix, ndk = _make_android_inputs(tmp_path, minor)
    (prefix / "include" / f"python{minor}" / "Python.h").unlink()
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"

    with pytest.raises(AndroidPep517EnvironmentError, match="Python.h"):
        create_android_pep517_environment(
            prefix=prefix, ndk=ndk, python_minor=minor,
            api=29, extension_suffix=suffix,
        )


@pytest.mark.skipif(
    sys.version_info[:2] not in {(3, 14), (3, 15)},
    reason="Android PEP 517 environment currently targets CPython 3.14 and 3.15",
)
def test_android_pep517_environment_rejects_wrong_abi_and_api(tmp_path):
    minor = _target_minor()
    prefix, ndk = _make_android_inputs(tmp_path, minor)
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"

    with pytest.raises(AndroidPep517EnvironmentError, match="extension suffix"):
        create_android_pep517_environment(
            prefix=prefix, ndk=ndk, python_minor=minor,
            api=29, extension_suffix=".cpython-wrong.so",
        )
    with pytest.raises(AndroidPep517EnvironmentError, match="fixed at API 29"):
        create_android_pep517_environment(
            prefix=prefix, ndk=ndk, python_minor=minor,
            api=28, extension_suffix=suffix,
        )


def test_pep517_builder_requires_matching_host_python(tmp_path):
    minor = "3.15" if sys.version_info.minor == 14 else "3.14"
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\n'
        'build-backend = "setuptools.build_meta"\n'
    )
    (tmp_path / "setup.py").write_text("from setuptools import setup\nsetup()\n")
    with pytest.raises(NativeBuildError, match="host Python must match"):
        build_pep517_probe(
            prefix=tmp_path, ndk=tmp_path, python_minor=minor, api=29,
            extension_suffix=suffix, project=tmp_path,
            output_dir=tmp_path / "dist",
        )


def test_pep517_fixture_declares_pinned_isolated_backend():
    project = Path("tests/fixtures/pep517_cpp_probe")
    pyproject = (project / "pyproject.toml").read_text()
    setup = (project / "setup.py").read_text()
    assert 'requires = ["setuptools==80.9.0", "wheel==0.45.1"]' in pyproject
    assert 'build-backend = "setuptools.build_meta"' in pyproject
    assert "class AndroidBuildExt" in setup
    assert "class AndroidBdistWheel" in setup
    assert "self.library_dirs = []" in setup
    assert "self.rpath = []" in setup
    assert 'self.compiler.set_executable(' in setup
    assert '"linker_so"' in setup
    assert '"linker_so_cxx"' in setup
    assert "extension.runtime_library_dirs = []" in setup
    assert "extension.libraries = [f\"python{minor}\"]" not in setup
    assert "std=c++17" in setup
