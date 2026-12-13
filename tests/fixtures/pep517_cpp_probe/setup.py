"""Minimal third-party-style setuptools PEP 517 project used to prove Android cross-builds."""
from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext
from wheel.bdist_wheel import bdist_wheel


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Frostwork Android build environment is missing {name}")
    return value


minor = required("FROSTWORK_ANDROID_PYTHON_MINOR")
api = required("FROSTWORK_ANDROID_API")
platform = required("FROSTWORK_ANDROID_PLATFORM_TAG")
suffix = required("FROSTWORK_ANDROID_EXTENSION_SUFFIX")
include_dir = required("FROSTWORK_ANDROID_INCLUDE")
lib_dir = required("FROSTWORK_ANDROID_LIB")
soname = "frostwork_native_probe" + suffix

if api != "29" or platform != f"android_{api}_arm64_v8a":
    raise RuntimeError("the fixture only supports the pinned Android API 29 ARM64 wheel tag")
if suffix != f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so":
    raise RuntimeError("target extension suffix does not match the Android CPython ABI")
if minor != f"{sys.version_info.major}.{sys.version_info.minor}":
    raise RuntimeError("PEP 517 host interpreter must match the target CPython minor")


class AndroidBuildExt(build_ext):
    def finalize_options(self):
        super().finalize_options()
        # Never leak host Python headers, libraries, or runtime paths into the Android cross-build.
        self.include_dirs = []
        self.library_dirs = []
        self.rpath = []

    def build_extensions(self):
        # Replace setuptools' host-configured compiler commands explicitly.
        # Environment variables alone can leave the host interpreter's RUNPATH
        # embedded by its sysconfig linker flags.
        self.compiler.set_executable(
            "compiler_so", shlex.split(required("FROSTWORK_ANDROID_CXX")) + ["-fPIC"]
        )
        self.compiler.set_executable(
            "compiler_cxx", shlex.split(required("FROSTWORK_ANDROID_CXX")) + ["-fPIC"]
        )
        target_linker = shlex.split(required("FROSTWORK_ANDROID_LINKER"))
        self.compiler.set_executable("linker_so", target_linker)
        self.compiler.set_executable("linker_so_cxx", target_linker)
        print("FROSTWORK_PEP517_LINKER=" + repr(target_linker))
        for extension in self.extensions:
            extension.include_dirs = [include_dir]
            extension.library_dirs = [lib_dir]
            extension.runtime_library_dirs = []
            extension.libraries = [f"python{minor}"]
            extension.extra_compile_args = ["-std=c++17", "-stdlib=libc++"]
            extension.extra_link_args = [
                "-stdlib=libc++",
                "-static-libstdc++",
                "-Wl,-z,max-page-size=16384",
                f"-Wl,-soname,{soname}",
            ]
        super().build_extensions()

    def get_ext_filename(self, fullname):
        return fullname + suffix


class AndroidBdistWheel(bdist_wheel):
    def get_tag(self):
        cp_tag = "cp" + minor.replace(".", "")
        return cp_tag, cp_tag, platform


root = Path(__file__).resolve().parents[3]
source = root / "tools" / "android_build" / "native_probe.cpp"
if not source.is_file():
    raise RuntimeError(f"native probe source is missing: {source}")

setup(
    name="frostwork-native-probe",
    version="0.1.0",
    description="Frostwork Android ARM64 PEP 517 C++17 build proof",
    ext_modules=[
        Extension(
            "frostwork_native_probe",
            sources=[str(source)],
            language="c++",
        )
    ],
    cmdclass={"build_ext": AndroidBuildExt, "bdist_wheel": AndroidBdistWheel},
    zip_safe=False,
)
