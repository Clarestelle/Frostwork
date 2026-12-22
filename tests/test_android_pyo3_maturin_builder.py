from pathlib import Path
import sys

import pytest

from tools.android_build.build_native_probe import NativeBuildError
from tools.android_build.build_pyo3_maturin_probe import build_pyo3_maturin_probe


def test_pyo3_builder_requires_matching_host_python(tmp_path):
    minor = "3.15" if sys.version_info.minor == 14 else "3.14"
    suffix = f".cpython-{minor.replace('.', '')}-aarch64-linux-android.so"
    with pytest.raises(NativeBuildError, match="host Python must match"):
        build_pyo3_maturin_probe(
            prefix=tmp_path, ndk=tmp_path, python_minor=minor, api=24,
            extension_suffix=suffix, project=tmp_path, output_dir=tmp_path / "dist",
        )


def test_pyo3_fixture_pins_isolated_maturin_and_pyo3_versions():
    project = Path("tests/fixtures/pyo3_maturin_probe")
    pyproject = (project / "pyproject.toml").read_text(encoding="utf-8")
    cargo = (project / "Cargo.toml").read_text(encoding="utf-8")
    source = (project / "src/lib.rs").read_text(encoding="utf-8")
    assert 'requires = ["maturin==1.15.0"]' in pyproject
    assert 'build-backend = "maturin"' in pyproject
    assert 'pyo3 = { version = "=0.30.1" }' in cargo
    assert 'crate-type = ["cdylib"]' in cargo
    assert "#[pymodule]" in source
    assert "wrap_pyfunction!(native_add, module)" in source


def test_pyo3_builder_appends_exact_extension_soname_and_keeps_page_size_flag():
    from tools.android_build.build_pyo3_maturin_probe import append_extension_soname_rustflag

    env = {
        "CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS":
            "-Lnative=/python/lib -C link-arg=-Wl,-z,max-page-size=16384"
    }
    filename = "frostwork_pyo3_probe.cpython-314-aarch64-linux-android.so"
    append_extension_soname_rustflag(env, filename)
    flags = env["CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"]
    assert "-Wl,-z,max-page-size=16384" in flags
    assert f"-Wl,-soname,{filename}" in flags
