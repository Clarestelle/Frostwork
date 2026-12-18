from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.android_build.build_cffi_android import (
    CFFI_VERSION,
    CffiBuildError,
    _patch_cffi_project,
    _validate_wheel,
    build_cffi_android,
)


def _make_inputs(tmp_path: Path, minor: str):
    prefix = tmp_path / "cpython-prefix"
    include = prefix / "include" / f"python{minor}"
    lib = prefix / "lib"
    include.mkdir(parents=True)
    lib.mkdir(parents=True)
    (include / "Python.h").write_text("/* target header */", encoding="utf-8")
    (lib / f"libpython{minor}.so").write_bytes(b"libpython")
    libffi_prefix = tmp_path / "libffi-prefix"
    (libffi_prefix / "include").mkdir(parents=True)
    (libffi_prefix / "lib/pkgconfig").mkdir(parents=True)
    (libffi_prefix / "include/ffi.h").write_text("/* ffi */", encoding="utf-8")
    (libffi_prefix / "include/ffitarget.h").write_text("/* target */", encoding="utf-8")
    (libffi_prefix / "lib/libffi.a").write_bytes(b"static libffi")
    (libffi_prefix / "lib/pkgconfig/libffi.pc").write_text(
        f"prefix={libffi_prefix}\nlibdir=\${prefix}/lib\nincludedir=\${prefix}/include\n"
        "Name: libffi\nLibs: -L\${libdir} -lffi\nCflags: -I\${includedir}\n",
        encoding="utf-8",
    )
    ndk = tmp_path / "ndk"
    prebuilt = ndk / "toolchains/llvm/prebuilt/linux-x86_64"
    bindir = prebuilt / "bin"
    bindir.mkdir(parents=True)
    for name in ("clang", "clang++", "llvm-readelf"):
        (bindir / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (prebuilt / "sysroot").mkdir()
    archive = tmp_path / "cffi-2.1.1.tar.gz"
    archive.write_bytes(b"pinned CFFI source archive")
    return prefix, libffi_prefix, ndk, archive


def _make_fake_wheel(path: Path, minor: str) -> Path:
    cp = "cp" + minor.replace(".", "")
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"cffi-{CFFI_VERSION}.dist-info/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: false\n"
            f"Tag: {cp}-{cp}-android_29_arm64_v8a\n",
        )
        archive.writestr(
            f"cffi-{CFFI_VERSION}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: cffi\nVersion: {CFFI_VERSION}\nRequires-Dist: pycparser\n",
        )
        archive.writestr(f"cffi-{CFFI_VERSION}.dist-info/RECORD", "")
        archive.writestr("_cffi_backend" + suffix, b"ELF test payload")
        archive.writestr("cffi/__init__.py", "# package")
    return path


def _fake_project(destination: Path):
    project = destination / "cffi-2.1.1"
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[build-system]\nrequires = [\n    # Required for PEP 639 support\n'
        '    "setuptools >= 77.0.3"\n]\nbuild-backend = "setuptools.build_meta"\n',
        encoding="utf-8",
    )
    (project / "setup.py").write_text(
        "if __name__ == '__main__':\n"
        "    from setuptools import setup, Distribution, Extension\n"
        "    setup(\n        ext_modules=[Extension(\n",
        encoding="utf-8",
    )
    (project / "src/c").mkdir(parents=True)
    (project / "src/c/_cffi_backend.c").write_text("/* source */", encoding="utf-8")
    return project


def test_cffi_setup_patch_adds_android_extension_suffix_and_wheel_tags(tmp_path):
    project = _fake_project(tmp_path)
    _patch_cffi_project(project)
    pyproject = (project / "pyproject.toml").read_text(encoding="utf-8")
    setup = (project / "setup.py").read_text(encoding="utf-8")
    assert '"wheel==0.45.1"' in pyproject
    assert "class AndroidBuildExt(build_ext)" in setup
    assert "FROSTWORK_ANDROID_EXTENSION_SUFFIX" in setup
    assert "class AndroidBdistWheel(bdist_wheel)" in setup
    assert 'cmdclass={"build_ext": AndroidBuildExt, "bdist_wheel": AndroidBdistWheel}' in setup


def test_cffi_setup_patch_rejects_unexpected_upstream_layout(tmp_path):
    project = tmp_path / "cffi"
    project.mkdir()
    (project / "pyproject.toml").write_text("[build-system]\nrequires = []\n")
    (project / "setup.py").write_text("print('changed upstream')\n")
    with pytest.raises(CffiBuildError, match="anchor changed"):
        _patch_cffi_project(project)


@pytest.mark.parametrize("minor", ["3.14", "3.15"])
def test_cffi_wheel_validation_requires_exact_android_abi(tmp_path, minor):
    wheel = _make_fake_wheel(
        tmp_path / f"cffi-2.1.1-cp{minor.replace('.', '')}-cp{minor.replace('.', '')}-android_29_arm64_v8a.whl",
        minor,
    )
    extension = _validate_wheel(wheel, python_minor=minor, api=29)
    assert extension.endswith(f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so")
    with pytest.raises(CffiBuildError, match="unexpected CFFI wheel filename"):
        _validate_wheel(wheel, python_minor="3.15" if minor == "3.14" else "3.14", api=29)


@pytest.mark.skipif(
    sys.version_info[:2] not in {(3, 14), (3, 15)},
    reason="Android PEP 517 environment currently targets CPython 3.14 and 3.15",
)
def test_build_cffi_uses_only_pinned_android_libffi_and_audits_wheel(tmp_path, monkeypatch):
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    prefix, libffi_prefix, ndk, archive = _make_inputs(tmp_path, minor)
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"
    toolchain = SimpleNamespace(
        environment={"CC": "host-cc"},
        include_dir=prefix / "include" / f"python{minor}",
        lib_dir=prefix / "lib",
        libpython=prefix / "lib" / f"libpython{minor}.so",
        clang=ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/clang",
        readelf=ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf",
        sysroot=ndk / "toolchains/llvm/prebuilt/linux-x86_64/sysroot",
    )
    monkeypatch.setattr(
        "tools.android_build.build_cffi_android.create_android_pep517_environment",
        lambda **kwargs: toolchain,
    )
    monkeypatch.setattr(
        "tools.android_build.build_cffi_android.verify_sha256",
        lambda path, digest: digest,
    )
    monkeypatch.setattr(
        "tools.android_build.build_cffi_android.safe_extract_source_tarball",
        lambda source, destination: (_fake_project(Path(destination).mkdir(parents=True) or Path(destination))
                                      and destination),
    )
    captured = {}

    def build(*, project, wheelhouse, environment):
        captured["environment"] = dict(environment)
        captured["setup"] = (Path(project) / "setup.py").read_text(encoding="utf-8")
        captured["pyproject"] = (Path(project) / "pyproject.toml").read_text(encoding="utf-8")
        wheelhouse = Path(wheelhouse)
        wheelhouse.mkdir(parents=True, exist_ok=True)
        return _make_fake_wheel(
            wheelhouse / f"cffi-2.1.1-cp{minor.replace('.', '')}-cp{minor.replace('.', '')}-android_29_arm64_v8a.whl",
            minor,
        )

    monkeypatch.setattr(
        "tools.android_build.build_cffi_android.build_isolated_pep517_wheel", build,
    )
    monkeypatch.setattr(
        "tools.android_build.build_cffi_android._run_readelf",
        lambda *args, **kwargs: (
            "(SONAME) Library soname: [_cffi_backend" + suffix + "]\n"
            "(NEEDED) Shared library: [libpython" + minor + ".so]\n"
            if args[1] == "-d" else "dynamic symbol table"
        ),
    )
    monkeypatch.setattr(
        "tools.android_build.build_cffi_android._dependency_closure",
        lambda **kwargs: {"libpython" + minor + ".so": "symbols"},
    )
    audited = []
    monkeypatch.setattr(
        "tools.android_build.build_cffi_android.audit_native_elf",
        lambda **kwargs: audited.append(kwargs) or {"status": "passed"},
    )

    result = build_cffi_android(
        prefix=prefix, libffi_prefix=libffi_prefix, ndk=ndk,
        python_minor=minor, api=29, extension_suffix=suffix,
        source_archive=archive, output_dir=tmp_path / "dist",
    )

    assert result.is_file()
    assert result.name.endswith("-android_29_arm64_v8a.whl")
    assert captured["environment"]["PKG_CONFIG_LIBDIR"] == str(libffi_prefix / "lib/pkgconfig")
    assert captured["environment"]["PKG_CONFIG_PATH"] == str(libffi_prefix / "lib/pkgconfig")
    assert captured["environment"]["FROSTWORK_ANDROID_LIBFFI_LIB"] == str(libffi_prefix / "lib")
    assert "-lpython" + minor in captured["environment"]["LDSHARED"]
    assert "class AndroidBuildExt(build_ext)" in captured["setup"]
    assert '"wheel==0.45.1"' in captured["pyproject"]
    assert len(audited) == 1
    assert audited[0]["expected_libpython"] == f"libpython{minor}.so"
