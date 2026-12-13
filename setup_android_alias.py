"""Build a private local wheel alias for w3lib's frostwork dependency.

The public PyPI distribution named frostwork belongs to the upstream
Rust/PyO3 project. This script builds a local-only wheel from this repository's
pure-Python sources so DroidPy can satisfy w3lib's dependency without pulling
in the upstream native package. Never publish the resulting wheel to PyPI.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import re

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "src" / "frostwork" / "__init__.py"
source_text = SOURCE.read_text(encoding="utf-8")
version = re.search(r'^__version__ = "([^"]+)"$', source_text, re.MULTILINE).group(1)

build_root = ROOT / "build" / "android-frostwork-alias"
if build_root.exists():
    shutil.rmtree(build_root)
package_root = build_root / "src" / "frostwork"
package_root.parent.mkdir(parents=True, exist_ok=True)
shutil.copytree(ROOT / "src" / "frostwork", package_root)

pyproject = f"""[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "frostwork"
version = "{version}"
description = "DroidPy local pure-Python Frostwork compatibility provider"
requires-python = ">=3.11"

[tool.setuptools]
package-dir = {{"" = "src"}}

[tool.setuptools.packages.find]
where = ["src"]
"""
(build_root / "pyproject.toml").write_text(pyproject, encoding="utf-8")

wheel_dir = ROOT / "dist" / "android-alias"
wheel_dir.mkdir(parents=True, exist_ok=True)
subprocess.run(
    [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        "--no-deps",
        "--wheel-dir",
        str(wheel_dir),
        str(build_root),
    ],
    check=True,
)
print(f"Built local-only frostwork alias wheel in {wheel_dir}")
