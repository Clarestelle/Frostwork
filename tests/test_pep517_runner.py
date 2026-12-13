from pathlib import Path

import pytest

from tools.android_build import pep517_runner


def test_runner_invokes_isolated_pip_wheel_and_returns_single_artifact(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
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
    project = tmp_path / "project"
    project.mkdir()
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
