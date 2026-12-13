from pathlib import Path
import sys, zipfile
import pytest
from tools.android_build.build_pyyaml_android import retag_wheel, build_pyyaml, NativeBuildError, _patch_pyyaml_setup_py
from tools.android_build import build_pyyaml_android as pyyaml_builder
from tools.android_build.pep517_android import AndroidPep517EnvironmentError

def test_retag_pyyaml_wheel_and_rebuild_record(tmp_path):
    old="yaml/_yaml.cpython-314-x86_64-linux-gnu.so"; dist="pyyaml-6.0.4.dist-info"
    files={old:b"ELF-placeholder",f"{dist}/METADATA":b"Metadata-Version: 2.1\nName: PyYAML\nVersion: 6.0.4\n\n",
        f"{dist}/WHEEL":b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: cp314-cp314-linux_x86_64\n\n",
        f"{dist}/RECORD":b""}
    source=tmp_path/"pyyaml-6.0.4-cp314-cp314-linux_x86_64.whl"
    with zipfile.ZipFile(source,"w") as z:
        for n,d in files.items(): z.writestr(n,d)
    target,ext=retag_wheel(source,"3.14",29)
    assert target.name=="pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl"
    assert ext=="yaml/_yaml.cpython-314-aarch64-linux-android.so"
    with zipfile.ZipFile(target) as z:
        assert ext in z.namelist() and old not in z.namelist()
        assert b"Tag: cp314-cp314-android_29_arm64_v8a" in z.read(f"{dist}/WHEEL")
        assert z.read(f"{dist}/RECORD")

def test_builder_rejects_mismatched_host_python(tmp_path):
    minor="3.15" if sys.version_info.minor==14 else "3.14"
    with pytest.raises(NativeBuildError,match="host Python must match"):
        build_pyyaml(prefix=tmp_path,ndk=tmp_path,python_minor=minor,api=29,
            pyyaml_archive=tmp_path/"p.tar.gz",libyaml_archive=tmp_path/"l.tar.gz",output_dir=tmp_path/"out")

def test_pyyaml_build_ext_patch_removes_host_sysconfig_paths(tmp_path):
    setup_py = tmp_path / "setup.py"
    setup_py.write_text(
        "    def build_extensions(self):\n"
        "        self.check_extensions_list(self.extensions)\n",
        encoding="utf-8",
    )
    _patch_pyyaml_setup_py(setup_py)
    patched = setup_py.read_text(encoding="utf-8")
    assert "self.compiler.library_dirs = list(target_libraries)" in patched
    assert "self.compiler.include_dirs = list(target_includes)" in patched
    assert "self.compiler.runtime_library_dirs = []" in patched
    assert "ext.library_dirs = list(target_libraries)" in patched
    assert "ext.include_dirs = list(target_includes)" in patched
    assert "ext.runtime_library_dirs = []" in patched


def test_pyyaml_build_ext_patch_fails_closed_when_upstream_changes(tmp_path):
    setup_py = tmp_path / "setup.py"
    setup_py.write_text("    def build_extensions(self):\n        pass\n", encoding="utf-8")
    with pytest.raises(NativeBuildError, match="patch anchor changed"):
        _patch_pyyaml_setup_py(setup_py)


def test_builder_delegates_common_toolchain_setup(tmp_path, monkeypatch):
    captured = {}

    def reject_from_shared_helper(**kwargs):
        captured.update(kwargs)
        raise AndroidPep517EnvironmentError("shared helper validation")

    monkeypatch.setattr(
        pyyaml_builder,
        "create_android_pep517_environment",
        reject_from_shared_helper,
    )
    with pytest.raises(NativeBuildError, match="shared helper validation"):
        build_pyyaml(
            prefix=tmp_path,
            ndk=tmp_path,
            python_minor="3.14",
            api=29,
            pyyaml_archive=tmp_path / "pyyaml.tar.gz",
            libyaml_archive=tmp_path / "libyaml.tar.gz",
            output_dir=tmp_path / "out",
        )

    assert captured["python_minor"] == "3.14"
    assert captured["api"] == 29
    assert captured["extension_suffix"] == ".cpython-314-aarch64-linux-android.so"
