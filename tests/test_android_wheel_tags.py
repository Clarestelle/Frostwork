import pytest
from packaging.tags import Tag

from tools.android_build.android_wheel_tags import (
    AndroidWheelTagError,
    android_supported_tags,
    wheel_is_compatible,
)


def test_android_api_accepts_same_and_lower_minimum_api_wheels():
    tags = android_supported_tags(
        python_version=(3, 14), api_level=29, abi="arm64_v8a"
    )
    assert Tag("cp314", "cp314", "android_29_arm64_v8a") in tags
    assert Tag("cp314", "cp314", "android_24_arm64_v8a") in tags
    assert Tag("cp314", "cp314", "android_30_arm64_v8a") not in tags


def test_android_tags_support_abi3_and_pure_python_wheels():
    tags = android_supported_tags(
        python_version=(3, 14), api_level=29, abi="arm64_v8a"
    )
    assert wheel_is_compatible(
        "sample-1.0-cp314-abi3-android_24_arm64_v8a.whl", tags
    )
    assert wheel_is_compatible("sample-1.0-py3-none-any.whl", tags)


def test_rejects_other_android_abi_and_newer_api_wheel():
    tags = android_supported_tags(
        python_version=(3, 14), api_level=29, abi="arm64_v8a"
    )
    assert not wheel_is_compatible(
        "sample-1.0-cp314-cp314-android_29_x86_64.whl", tags
    )
    assert not wheel_is_compatible(
        "sample-1.0-cp314-cp314-android_30_arm64_v8a.whl", tags
    )


def test_does_not_treat_manylinux_as_android_compatible():
    tags = android_supported_tags(
        python_version=(3, 14), api_level=29, abi="arm64_v8a"
    )
    assert not wheel_is_compatible(
        "sample-1.0-cp314-cp314-manylinux_2_28_aarch64.whl", tags
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"python_version": (3, 14, 1), "api_level": 29, "abi": "arm64_v8a"},
        {"python_version": (3, 14), "api_level": 15, "abi": "arm64_v8a"},
        {"python_version": (3, 14), "api_level": 29, "abi": "armeabi_v7a"},
    ],
)
def test_rejects_invalid_android_targets(kwargs):
    with pytest.raises(AndroidWheelTagError):
        android_supported_tags(**kwargs)


def test_rejects_invalid_wheel_filename():
    tags = android_supported_tags(
        python_version=(3, 14), api_level=29, abi="arm64_v8a"
    )
    with pytest.raises(AndroidWheelTagError, match="invalid wheel filename"):
        wheel_is_compatible("not-a-wheel.zip", tags)
