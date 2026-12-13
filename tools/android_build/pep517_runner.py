"""Shared invocation boundary for isolated PEP 517 wheel builds."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence


class Pep517WheelBuildError(RuntimeError):
    """Raised when a PEP 517 project does not produce exactly one wheel."""


def build_isolated_pep517_wheel(
    *,
    project: str | Path,
    wheelhouse: str | Path,
    environment: Mapping[str, str],
    pip_args: Sequence[str] = (),
) -> Path:
    """Run pip's isolated PEP 517 wheel build and return its single wheel artifact.

    Backend-specific cross-compilation configuration belongs in the supplied
    environment and pip arguments; ABI tagging and ELF auditing stay with each
    package adapter.
    """
    project = Path(project).resolve()
    wheelhouse = Path(wheelhouse).resolve()
    wheelhouse.mkdir(parents=True, exist_ok=True)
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
