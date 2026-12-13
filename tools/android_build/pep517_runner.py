"""Shared invocation boundary for isolated PEP 517 wheel builds."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence


class Pep517WheelBuildError(RuntimeError):
    """Raised when a PEP 517 project does not produce exactly one fresh wheel."""


def build_isolated_pep517_wheel(
    *,
    project: str | Path,
    wheelhouse: str | Path,
    environment: Mapping[str, str],
    pip_args: Sequence[str] = (),
) -> Path:
    """Run pip's isolated PEP 517 wheel build and return its single fresh artifact.

    Backend-specific cross-compilation configuration belongs in the supplied
    environment and pip arguments; ABI tagging and ELF auditing stay with each
    package adapter. A pre-existing wheel is rejected so stale artifacts can
    never be mistaken for output from the current build.
    """
    project = Path(project).resolve()
    wheelhouse = Path(wheelhouse).resolve()
    has_pyproject = (project / "pyproject.toml").is_file()
    has_setup_py = (project / "setup.py").is_file()
    if not project.is_dir() or not (has_pyproject or has_setup_py):
        raise Pep517WheelBuildError(
            "PEP 517 project must contain pyproject.toml or setup.py: "
            f"{project}"
        )

    wheelhouse.mkdir(parents=True, exist_ok=True)
    existing_wheels = sorted(wheelhouse.glob("*.whl"))
    if existing_wheels:
        raise Pep517WheelBuildError(
            "wheelhouse must not contain pre-existing wheels; "
            f"found {[wheel.name for wheel in existing_wheels]}"
        )

    command = [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        "--no-deps",
        "--wheel-dir",
        str(wheelhouse),
        *pip_args,
        str(project),
    ]
    subprocess.run(command, env=dict(environment), check=True, text=True)
    wheels = sorted(wheelhouse.glob("*.whl"))
    if len(wheels) != 1:
        raise Pep517WheelBuildError(
            "PEP 517 backend must produce exactly one wheel; "
            f"found {[wheel.name for wheel in wheels]}"
        )
    return wheels[0]
