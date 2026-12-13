from types import SimpleNamespace

import pytest

from tools.android_build.probe_runtime import collect_runtime_facts


def fake_runtime(*, version=(3, 14, 11), machine="aarch64", target="android-29-arm64_v8a", soabi=None):
    minor = f"{version[0]}.{version[1]}"
    sys_module = SimpleNamespace(
        version_info=version,
        implementation=SimpleNamespace(name="cpython", cache_tag=f"cpython-{version[0]}{version[1]}"),
        platform="linux",
        abiflags="",
    )
    values = {
        "SOABI": (
            f"cpython-{version[0]}{version[1]}-aarch64-linux-android"
            if soabi is None
            else soabi
        ),
        "EXT_SUFFIX": f".cpython-{version[0]}{version[1]}-aarch64-linux-android.so",
        "LDLIBRARY": f"libpython{minor}.so",
        "MULTIARCH": "aarch64-linux-android",
        "LIBDIR": "/lib",
        "Py_ENABLE_SHARED": 1,
        "CC": "aarch64-linux-android29-clang",
        "CXX": "aarch64-linux-android29-clang++",
        "LDSHARED": "clang -shared",
        "CFLAGS": "-fPIC",
        "LDFLAGS": "",
        "ANDROID_API_LEVEL": 29,
        "ANDROID_API": None,
    }
    sysconfig_module = SimpleNamespace(
        get_platform=lambda: target,
        get_config_var=lambda key: values.get(key),
    )
    platform_module = SimpleNamespace(machine=lambda: machine)
    return sys_module, sysconfig_module, platform_module


@pytest.mark.parametrize("version", [(3, 14, 11), (3, 15, 3)])
def test_runtime_probe_reports_exact_android_cpython_abi_for_supported_versions(version):
    modules = fake_runtime(version=version)
    result = collect_runtime_facts(
        sys_module=modules[0],
        sysconfig_module=modules[1],
        platform_module=modules[2],
        android_device_api_level=35,
    )

    assert result["runtime"]["version"] == ".".join(map(str, version))
    assert result["runtime"]["soabi"] == f"cpython-{version[0]}{version[1]}-aarch64-linux-android"
    assert result["runtime"]["android_api_level"] == 29
    assert result["runtime"]["android_device_api_level"] == 35
    assert result["validation"]["checks"]["android_device_api_level"] is True
    assert result["validation"]["passed"] is True
    assert result["validation"]["errors"] == []


def test_runtime_probe_does_not_certify_missing_soabi():
    modules = fake_runtime(soabi="")
    result = collect_runtime_facts(
        sys_module=modules[0],
        sysconfig_module=modules[1],
        platform_module=modules[2],
        android_device_api_level=35,
    )
    assert result["validation"]["passed"] is False
    assert "soabi_present" in result["validation"]["errors"]


def test_runtime_probe_accepts_arm64_target_under_x86_64_translation():
    modules = fake_runtime(machine="x86_64", target="android-24-x86_64")
    result = collect_runtime_facts(
        sys_module=modules[0],
        sysconfig_module=modules[1],
        platform_module=modules[2],
        android_device_api_level=35,
    )
    assert result["validation"]["passed"] is True
    assert result["runtime"]["machine"] == "x86_64"
    assert result["runtime"]["target_architecture"] == "aarch64"
    assert result["runtime"]["execution_mode"] == "translated_or_emulated"


def test_runtime_probe_rejects_host_platform_and_wrong_target_architecture():
    modules = fake_runtime(machine="x86_64", target="linux-x86_64")
    values = {
        "SOABI": "cpython-314-x86_64-linux-gnu",
        "EXT_SUFFIX": ".cpython-314-x86_64-linux-gnu.so",
        "MULTIARCH": "x86_64-linux-gnu",
    }
    original = modules[1].get_config_var
    modules[1].get_config_var = lambda key: values.get(key, original(key))
    result = collect_runtime_facts(
        sys_module=modules[0],
        sysconfig_module=modules[1],
        platform_module=modules[2],
        android_device_api_level=35,
    )
    assert result["validation"]["passed"] is False
    assert "android_platform" in result["validation"]["errors"]
    assert "arm64_target_abi" in result["validation"]["errors"]


def test_runtime_probe_requires_the_actual_android_device_api_level():
    modules = fake_runtime()
    result = collect_runtime_facts(
        sys_module=modules[0],
        sysconfig_module=modules[1],
        platform_module=modules[2],
        android_device_api_level=None,
    )
    assert result["runtime"]["android_api_level"] == 29
    assert result["runtime"]["android_device_api_level"] is None
    assert result["validation"]["passed"] is False
    assert "android_device_api_level" in result["validation"]["errors"]
