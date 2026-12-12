"""Configure Cargo, cc-rs, and PyO3 for Frostwork's Android ARM64 cross-builds.

The Rust target triple remains generic (aarch64-linux-android). The NDK
compiler and linker are API-qualified wrappers, so C/C++ build dependencies
never receive an unversioned Android Clang target.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Mapping


class RustAndroidToolchainError(ValueError):
    """Raised when the pinned Android Rust/C toolchain is incomplete."""


TARGET = "aarch64-linux-android"
CARGO_TARGET = "AARCH64_LINUX_ANDROID"


def rust_android_environment(
    *,
    ndk: str | Path,
    prefix: str | Path,
    python_minor: str,
    api: int,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return a copy of the environment required by Rust/PyO3 Android builds."""
    if python_minor not in {"3.14", "3.15"}:
        raise RustAndroidToolchainError(f"unsupported CPython minor: {python_minor}")
    if not isinstance(api, int) or api < 21:
        raise RustAndroidToolchainError("Android API must be an integer >= 21")

    ndk = Path(ndk).resolve()
    prefix = Path(prefix).resolve()
    toolchain = ndk / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64"
    bin_dir = toolchain / "bin"
    api_clang = bin_dir / f"{TARGET}{api}-clang"
    api_clangxx = bin_dir / f"{TARGET}{api}-clang++"
    llvm_ar = bin_dir / "llvm-ar"
    llvm_ranlib = bin_dir / "llvm-ranlib"
    libpython = prefix / "lib" / f"libpython{python_minor}.so"
    python_include = prefix / "include" / f"python{python_minor}"
    required = (api_clang, api_clangxx, llvm_ar, llvm_ranlib, toolchain / "sysroot",
                libpython, python_include / "Python.h")
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise RustAndroidToolchainError(
            "required Android Rust/PyO3 build input is missing: " + ", ".join(missing)
        )

    cc = str(api_clang)
    cxx = str(api_clangxx)
    ar = str(llvm_ar)
    ranlib = str(llvm_ranlib)
    cflags = "-O2 -fPIC"
    cxxflags = "-O2 -fPIC"
    linker = cc
    # Maturin derives PYO3_CROSS_LIB_DIR from the sysconfigdata directory
    # when preparing a cross build. That directory is prefix/lib/pythonX.Y,
    # while Android libpython is in prefix/lib. Keep an explicit native search
    # path so the final NDK link can always resolve the exact target libpython.
    rustflags = f"-Lnative={libpython.parent} -C link-arg=-Wl,-z,max-page-size=16384"
    env = dict(os.environ if base_env is None else base_env)
    env.update({
        "CC": cc,
        "CXX": cxx,
        "AR": ar,
        "RANLIB": ranlib,
        "CFLAGS": cflags,
        "CXXFLAGS": cxxflags,
        "CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER": linker,
        "CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS": rustflags,
        "PYO3_CROSS": "1",
        "PYO3_CROSS_PYTHON_VERSION": python_minor,
        "PYO3_CROSS_PYTHON_IMPLEMENTATION": "CPython",
        "PYO3_CROSS_LIB_DIR": str(prefix / "lib"),
        "PYO3_CROSS_INCLUDE_DIR": str(python_include),
        "FROSTWORK_ANDROID_API": str(api),
        "ANDROID_API_LEVEL": str(api),
        "FROSTWORK_ANDROID_RUST_TARGET": TARGET,
    })
    # cc-rs accepts both target spellings. Set both so crates using either
    # spelling cannot silently fall back to the host compiler.
    for suffix in (TARGET, TARGET.replace("-", "_")):
        env[f"CC_{suffix}"] = cc
        env[f"CXX_{suffix}"] = cxx
        env[f"AR_{suffix}"] = ar
        env[f"RANLIB_{suffix}"] = ranlib
        env[f"CFLAGS_{suffix}"] = cflags
        env[f"CXXFLAGS_{suffix}"] = cxxflags

    # Do not let host include or library search paths contaminate Android builds.
    for name in ("CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH"):
        env.pop(name, None)
    return env


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=29)
    parser.add_argument("--github-env", help="Append environment entries to a GitHub Actions env file")
    args = parser.parse_args()
    env = rust_android_environment(
        ndk=args.ndk, prefix=args.prefix, python_minor=args.python_minor, api=args.api
    )
    if args.github_env:
        destination = Path(args.github_env)
        with destination.open("a", encoding="utf-8") as stream:
            for key in sorted(env):
                value = env[key]
                if "\n" in value or "\r" in value:
                    raise RustAndroidToolchainError(f"multiline environment value is not supported: {key}")
                stream.write(f"{key}={value}\n")
    else:
        for key in sorted(env):
            if key.startswith(("CC_", "CXX_", "AR_", "RANLIB_", "CFLAGS_", "CXXFLAGS_")) or key in {
                "CC", "CXX", "AR", "RANLIB", "CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER",
                "CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS", "PYO3_CROSS",
                "PYO3_CROSS_PYTHON_VERSION", "PYO3_CROSS_PYTHON_IMPLEMENTATION",
                "PYO3_CROSS_LIB_DIR", "PYO3_CROSS_INCLUDE_DIR",
            }:
                print(f"{key}={env[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
