"""Build and audit a CPython Android ARM64 C++17 extension with the pinned NDK."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from .audit_native_elf import ElfAuditError, audit_native_elf


class NativeBuildError(RuntimeError):
    """Raised when the Android native probe cannot be built or audited."""


def compiler_command(*, clang: Path, source: Path, output: Path,
                     include_dir: Path, lib_dir: Path,
                     python_minor: str, api: int) -> list[str]:
    major, minor = python_minor.split(".", 1)
    command = [
        str(clang), f"--target=aarch64-linux-android{api}", "-fPIC",
        "-fvisibility=hidden", "-shared", "-Wl,--no-undefined",
        "-Wl,-z,max-page-size=16384", f"-Wl,-soname,{output.name}",
        f"-I{include_dir}", f"-L{lib_dir}",
    ]
    if source.suffix.lower() in {".cc", ".cpp", ".cxx"}:
        command.extend(["-std=c++17", "-stdlib=libc++", "-static-libstdc++"])
    command.extend([str(source), f"-lpython{major}.{minor}", "-o", str(output)])
    return command


def _run_readelf(readelf: Path, *arguments: str, target: Path) -> str:
    return subprocess.run(
        [str(readelf), *arguments, str(target)],
        check=True, text=True, capture_output=True,
    ).stdout


def _dependency_closure(*, readelf: Path, libpython: Path, lib_dir: Path,
                        ndk_sysroot: Path, api: int,
                        initial_needed: list[str]) -> dict[str, str]:
    """Collect dynamic symbol tables from the exact direct/transitive DT_NEEDED closure."""
    api_lib = ndk_sysroot / "usr" / "lib" / "aarch64-linux-android" / str(api)
    generic_lib = ndk_sysroot / "usr" / "lib" / "aarch64-linux-android"
    search_dirs = (lib_dir, api_lib, generic_lib)
    by_name = {libpython.name: libpython}
    pending = list(initial_needed)
    inspected: dict[str, str] = {}
    while pending:
        soname = pending.pop(0)
        if soname in inspected:
            continue
        candidate = by_name.get(soname)
        if candidate is None:
            candidate = next((directory / soname for directory in search_dirs
                              if (directory / soname).is_file()), None)
        if candidate is None or not candidate.is_file():
            raise NativeBuildError(
                f"cannot locate Android ARM64 dependency {soname!r} in the "
                "CPython prefix or NDK API sysroot"
            )
        dynamic = _run_readelf(readelf, "-d", "-W", target=candidate)
        symbols = _run_readelf(readelf, "--dyn-syms", "-W", target=candidate)
        inspected[soname] = symbols
        pending.extend(re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]", dynamic))
    return inspected


def build_native_probe(*, prefix: str | Path, ndk: str | Path,
                       python_minor: str, api: int, extension_suffix: str,
                       source: str | Path, output_dir: str | Path) -> Path:
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise NativeBuildError(f"unsupported CPython minor: {python_minor}")
    if api != 24:
        raise NativeBuildError("the official CPython Android runtime wheel target is fixed at API 24")
    expected_suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    if extension_suffix != expected_suffix:
        raise NativeBuildError(f"extension suffix does not match the probed ARM64 ABI: {extension_suffix!r}")
    prefix, ndk = Path(prefix).resolve(), Path(ndk).resolve()
    source, output_dir = Path(source).resolve(), Path(output_dir).resolve()
    include_dir = prefix / "include" / f"python{python_minor}"
    lib_dir = prefix / "lib"
    libpython = lib_dir / f"libpython{python_minor}.so"
    prebuilt = ndk / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64"
    is_cpp = source.suffix.lower() in {".cc", ".cpp", ".cxx"}
    compiler = prebuilt / "bin" / ("clang++" if is_cpp else "clang")
    readelf = prebuilt / "bin" / "llvm-readelf"
    sysroot = prebuilt / "sysroot"
    for required in (include_dir / "Python.h", libpython, compiler, readelf, source, sysroot):
        if not required.exists():
            raise NativeBuildError(f"required build input is missing: {required}")
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f"frostwork_native_probe{extension_suffix}"
    subprocess.run(
        compiler_command(clang=compiler, source=source, output=output,
                         include_dir=include_dir, lib_dir=lib_dir,
                         python_minor=python_minor, api=api),
        check=True, text=True, capture_output=True,
    )
    dynamic = _run_readelf(readelf, "-d", "-W", target=output)
    dynamic_symbols = _run_readelf(readelf, "--dyn-syms", "-W", target=output)
    needed = re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]", dynamic)
    dependency_symbols = _dependency_closure(
        readelf=readelf, libpython=libpython, lib_dir=lib_dir,
        ndk_sysroot=sysroot, api=api, initial_needed=needed,
    )
    try:
        report = audit_native_elf(
            elf_data=output.read_bytes(), dynamic=dynamic,
            dynamic_symbols=dynamic_symbols, filename=output.name,
            expected_libpython=f"libpython{python_minor}.so",
            declared_android_api=api,
            dependency_symbol_tables=dependency_symbols,
            minimum_load_alignment=16384,
        )
    except (ValueError, ElfAuditError) as exc:
        raise NativeBuildError(str(exc)) from exc
    report["source_language"] = "c++17" if is_cpp else "c"
    print("FROSTWORK_ELF_AUDIT=" + json.dumps(report, sort_keys=True))
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True, help="prefix/ from the official CPython Android archive")
    parser.add_argument("--ndk", required=True, help="Installed Android NDK r30 directory")
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=24)
    parser.add_argument("--extension-suffix", required=True, help="Exact suffix observed by the Android runtime probe")
    parser.add_argument("--source", default="tools/android_build/native_probe.cpp")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    output = build_native_probe(
        prefix=args.prefix, ndk=args.ndk, python_minor=args.python_minor,
        api=args.api, extension_suffix=args.extension_suffix,
        source=args.source, output_dir=args.output_dir,
    )
    print(f"FROSTWORK_NATIVE_EXTENSION={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
