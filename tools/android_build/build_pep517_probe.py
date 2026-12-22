"""Build a real setuptools PEP 517 C++ project for Android ARM64 and audit its wheel."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .audit_native_elf import ElfAuditError, audit_native_elf
from .build_native_probe import _dependency_closure, _run_readelf, NativeBuildError
from .build_native_probe_wheel import validate_native_probe_wheel
from .pep517_runner import Pep517WheelBuildError, build_isolated_pep517_wheel
from .pep517_android import (
    AndroidPep517EnvironmentError,
    create_android_pep517_environment,
)


def build_pep517_probe(*, prefix: str | Path, ndk: str | Path,
                       python_minor: str, api: int, extension_suffix: str,
                       project: str | Path, output_dir: str | Path) -> Path:
    prefix, ndk = Path(prefix).resolve(), Path(ndk).resolve()
    project, output_dir = Path(project).resolve(), Path(output_dir).resolve()
    for required in (project / "pyproject.toml", project / "setup.py"):
        if not required.is_file():
            raise NativeBuildError(f"required PEP 517 project input is missing: {required}")

    try:
        toolchain = create_android_pep517_environment(
            prefix=prefix,
            ndk=ndk,
            python_minor=python_minor,
            api=api,
            extension_suffix=extension_suffix,
        )
    except AndroidPep517EnvironmentError as exc:
        raise NativeBuildError(str(exc)) from exc

    include_dir = toolchain.include_dir
    lib_dir = toolchain.lib_dir
    libpython = toolchain.libpython
    readelf = toolchain.readelf
    sysroot = toolchain.sysroot

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="frostwork-pep517-") as temporary:
        wheelhouse = Path(temporary) / "wheelhouse"
        try:
            wheel = build_isolated_pep517_wheel(
                project=project,
                wheelhouse=wheelhouse,
                environment=toolchain.environment,
            )
        except Pep517WheelBuildError as exc:
            raise NativeBuildError(str(exc)) from exc
        expected_wheel = (
            f"frostwork_native_probe-0.1.0-cp{python_minor.replace('.', '')}-"
            f"cp{python_minor.replace('.', '')}-android_{api}_arm64_v8a.whl"
        )
        if wheel.name != expected_wheel:
            raise NativeBuildError(
                f"PEP 517 backend produced unexpected wheel: {wheel.name}"
            )
        validate_native_probe_wheel(
            wheel, python_minor=python_minor, platform_tag=f"android_{api}_arm64_v8a"
        )
        with zipfile.ZipFile(wheel) as archive:
            extensions = [
                name for name in archive.namelist()
                if name.startswith("frostwork_native_probe.") and name.endswith(".so")
            ]
            if len(extensions) != 1:
                raise NativeBuildError("PEP 517 wheel must contain exactly one native extension")
            extension_name = extensions[0]
            extension_data = archive.read(extension_name)

        extracted = Path(temporary) / extension_name
        extracted.write_bytes(extension_data)
        dynamic = _run_readelf(readelf, "-d", "-W", target=extracted)
        symbols = _run_readelf(readelf, "--dyn-syms", "-W", target=extracted)
        needed = re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]", dynamic)
        dependency_symbols = _dependency_closure(
            readelf=readelf, libpython=libpython, lib_dir=lib_dir,
            ndk_sysroot=sysroot, api=api, initial_needed=needed,
        )
        try:
            report = audit_native_elf(
                elf_data=extension_data, dynamic=dynamic, dynamic_symbols=symbols,
                filename=extension_name, expected_libpython=f"libpython{python_minor}.so",
                declared_android_api=api, dependency_symbol_tables=dependency_symbols,
                minimum_load_alignment=16384,
            )
        except (ValueError, ElfAuditError) as exc:
            raise NativeBuildError(str(exc)) from exc
        report["source_language"] = "c++17"
        report["build_backend"] = "setuptools.build_meta (PEP 517)"
        report["build_isolation"] = True
        report["wheel"] = wheel.name
        print("FROSTWORK_PEP517_ANDROID_WHEEL=" + json.dumps(report, sort_keys=True))
        destination = output_dir / wheel.name
        destination.write_bytes(wheel.read_bytes())
    print(f"FROSTWORK_PEP517_WHEEL_PATH={destination}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--ndk", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--api", type=int, default=24)
    parser.add_argument("--extension-suffix", required=True)
    parser.add_argument("--project", default="tests/fixtures/pep517_cpp_probe")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    output = build_pep517_probe(
        prefix=args.prefix, ndk=args.ndk, python_minor=args.python_minor,
        api=args.api, extension_suffix=args.extension_suffix,
        project=args.project, output_dir=args.output_dir,
    )
    print(f"FROSTWORK_PEP517_WHEEL={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
