"""Report the ABI facts of the exact CPython runtime executing this module.

Run this module inside the target Android CPython process (for DroidPy, through
its JNI-hosted interpreter). A host-side run is diagnostic only and must not be
used to certify an Android wheel target.
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import sysconfig
from typing import Any


def _read_android_device_api_level() -> int | None:
    """Read the running Android OS API level, not CPython's compiler target API."""
    try:
        completed = subprocess.run(
            ["/system/bin/getprop", "ro.build.version.sdk"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    value = (completed.stdout or "").strip()
    return int(value) if completed.returncode == 0 and value.isdigit() else None


def collect_runtime_facts(
    *,
    sys_module: Any = sys,
    sysconfig_module: Any = sysconfig,
    platform_module: Any = platform,
    expected_python: str | None = None,
    android_device_api_level: int | None = None,
) -> dict[str, Any]:
    version_info = sys_module.version_info
    version = ".".join(str(part) for part in version_info[:3])
    machine = platform_module.machine().lower()
    normalized_machine = "aarch64" if machine in {"arm64", "aarch64"} else machine
    target_platform = str(sysconfig_module.get_platform())
    implementation = sys_module.implementation.name
    soabi = str(sysconfig_module.get_config_var("SOABI") or "")
    extension_suffix = sysconfig_module.get_config_var("EXT_SUFFIX")
    multiarch = str(sysconfig_module.get_config_var("MULTIARCH") or "")
    # Under x86_64 emulator ARM64 translation, machine() describes the
    # emulator process ABI, not the CPython build target. Derive target ABI
    # from CPython's own SOABI/MULTIARCH metadata and report execution mode
    # separately; never label translated execution as native ARM64 hardware.
    arm64_target = (
        "aarch64-linux-android" in multiarch
        and "aarch64-linux-android" in soabi
        and bool(extension_suffix)
        and "aarch64-linux-android" in str(extension_suffix)
    )
    execution_mode = (
        "native"
        if normalized_machine == "aarch64" and arm64_target
        else "translated_or_emulated"
        if normalized_machine == "x86_64" and arm64_target
        else "unknown"
    )
    ldlibrary = sysconfig_module.get_config_var("LDLIBRARY")
    runtime_minor = ".".join(version.split(".")[:2])
    expected = expected_python or runtime_minor
    device_api_level = (
        android_device_api_level
        if android_device_api_level is not None
        else _read_android_device_api_level()
    )

    checks = {
        "cpython": implementation == "cpython",
        "expected_python": version.startswith(expected + "."),
        "android_platform": "android" in target_platform.lower(),
        "arm64_target_abi": arm64_target,
        "soabi_present": bool(soabi),
        "shared_extension_suffix": bool(extension_suffix) and str(extension_suffix).endswith(".so"),
        "shared_libpython": bool(ldlibrary) and str(ldlibrary).startswith(f"libpython{runtime_minor}") and str(ldlibrary).endswith(".so"),
        "android_device_api_level": type(device_api_level) is int and device_api_level >= 16,
    }
    errors = [name for name, passed in checks.items() if not passed]

    return {
        "schema_version": 1,
        "runtime": {
            "implementation": implementation,
            "version": version,
            "cache_tag": sys_module.implementation.cache_tag,
            "sys_platform": sys_module.platform,
            "machine": machine,
            "normalized_machine": normalized_machine,
            "target_architecture": "aarch64" if arm64_target else "unknown",
            "execution_mode": execution_mode,
            "sysconfig_platform": target_platform,
            "soabi": soabi,
            "extension_suffix": extension_suffix,
            "multiarch": multiarch,
            "abiflags": getattr(sys_module, "abiflags", ""),
            "libpython": ldlibrary,
            "libdir": sysconfig_module.get_config_var("LIBDIR"),
            "py_enable_shared": sysconfig_module.get_config_var("Py_ENABLE_SHARED"),
            "cc": sysconfig_module.get_config_var("CC"),
            "cxx": sysconfig_module.get_config_var("CXX"),
            "ldshared": sysconfig_module.get_config_var("LDSHARED"),
            "cflags": sysconfig_module.get_config_var("CFLAGS"),
            "ldflags": sysconfig_module.get_config_var("LDFLAGS"),
            "android_api_level": (
                sysconfig_module.get_config_var("ANDROID_API_LEVEL")
                or sysconfig_module.get_config_var("ANDROID_API")
            ),
            "android_device_api_level": device_api_level,
        },
        "validation": {
            "expected_python": expected,
            "checks": checks,
            "passed": not errors,
            "errors": errors,
        },
        "certification": "runtime-facts-only; wheel-and-device-compatibility-not-implied",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-python", default=None)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return a non-zero exit status unless this is the expected Android ARM64 CPython runtime.",
    )
    args = parser.parse_args()
    result = collect_runtime_facts(expected_python=args.expected_python)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 1 if args.strict and not result["validation"]["passed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
