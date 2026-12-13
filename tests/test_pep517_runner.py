from pathlib import Path

import pytest

from tools.android_build import pep517_runner


def _make_project(path: Path) -> Path:
    path.mkdir()
    (path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\n'
        'build-backend = "setuptools.build_meta"\n'
    )
    return path


def test_runner_invokes_isolated_pip_wheel_and_returns_single_artifact(tmp_path, monkeypatch):
    project = _make_project(tmp_path / "project")
    wheelhouse = tmp_path / "wheelhouse"
    captured = {}

    def fake_run(command, *, env, check, text):
        captured.update(command=command, env=env, check=check, text=text)
        output = Path(command[command.index("--wheel-dir") + 1])
        (output / "sample-1.0-py3-none-any.whl").write_bytes(b"wheel")

    monkeypatch.setattr(pep517_runner.subprocess, "run", fake_run)
    result = pep517_runner.build_isolated_pep517_wheel(
        project=project,
        wheelhouse=wheelhouse,
        environment={"CC": "android-clang"},
        pip_args=("--config-settings", "feature=true"),
    )

    assert result.name == "sample-1.0-py3-none-any.whl"
    assert captured["command"][3:6] == ["wheel", "--no-deps", "--wheel-dir"]
    assert captured["command"][-3:] == [
        "--config-settings", "feature=true", str(project.resolve())
    ]
    assert captured["env"] == {"CC": "android-clang"}
    assert captured["check"] is True
    assert captured["text"] is True


@pytest.mark.parametrize("artifacts", [(), ("first.whl", "second.whl")])
def test_runner_rejects_zero_or_multiple_wheels(tmp_path, monkeypatch, artifacts):
    project = _make_project(tmp_path / "project")
    wheelhouse = tmp_path / "wheelhouse"

    def fake_run(command, **kwargs):
        output = Path(command[command.index("--wheel-dir") + 1])
        for name in artifacts:
            (output / name).write_bytes(b"wheel")

    monkeypatch.setattr(pep517_runner.subprocess, "run", fake_run)
    with pytest.raises(pep517_runner.Pep517WheelBuildError, match="exactly one wheel"):
        pep517_runner.build_isolated_pep517_wheel(
            project=project,
            wheelhouse=wheelhouse,
            environment={},
        )


def test_runner_accepts_setup_py_only_project_with_pep517_fallback(tmp_path, monkeypatch):
    project = tmp_path / "legacy-project"
    project.mkdir()
    (project / "setup.py").write_text(
        "from setuptools import setup\\nsetup(name='legacy-sample', version='1.0')\\n"
    )
    wheelhouse = tmp_path / "wheelhouse"

    def fake_run(command, *, env, check, text):
        output = Path(command[command.index("--wheel-dir") + 1])
        (output / "legacy_sample-1.0-py3-none-any.whl").write_bytes(b"wheel")

    monkeypatch.setattr(pep517_runner.subprocess, "run", fake_run)
    result = pep517_runner.build_isolated_pep517_wheel(
        project=project,
        wheelhouse=wheelhouse,
        environment={"CC": "android-clang"},
    )

    assert result.name == "legacy_sample-1.0-py3-none-any.whl"
    assert not (project / "pyproject.toml").exists()


def test_runner_rejects_project_without_build_entrypoint_before_invoking_pip(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    invoked = False

    def fake_run(*args, **kwargs):
        nonlocal invoked
        invoked = True

    monkeypatch.setattr(pep517_runner.subprocess, "run", fake_run)
    with pytest.raises(
        pep517_runner.Pep517WheelBuildError,
        match="pyproject.toml or setup.py",
    ):
        pep517_runner.build_isolated_pep517_wheel(
            project=project,
            wheelhouse=tmp_path / "wheelhouse",
            environment={},
        )
    assert not invoked


def test_runner_rejects_stale_wheel_before_invoking_pip(tmp_path, monkeypatch):
    project = _make_project(tmp_path / "project")
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    stale = wheelhouse / "old-1.0-py3-none-any.whl"
    stale.write_bytes(b"stale")
    invoked = False

    def fake_run(*args, **kwargs):
        nonlocal invoked
        invoked = True

    monkeypatch.setattr(pep517_runner.subprocess, "run", fake_run)
    with pytest.raises(pep517_runner.Pep517WheelBuildError, match="pre-existing wheels"):
        pep517_runner.build_isolated_pep517_wheel(
            project=project,
            wheelhouse=wheelhouse,
            environment={},
        )
    assert not invoked
