#!/usr/bin/env python3
"""Install the package from nothing and run the whole suite there.

A machine that has been installing packages for months holds versions a fresh one
does not, and an optional dependency with an open pin can remove an option between
one release and the next. This gate builds a virtual environment from scratch,
installs the package with every extra, and runs the tests: what a new user gets.

It needs the network to install, so it runs as its own phase (`scripts/release.py
--fresh-env`) and as its own CI job. A tag is refused until it has run and passed
for the commit being tagged.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = Path(tempfile.gettempdir()) / "sliphaven-fresh-venv"
PYPROJECT = ROOT / "pyproject.toml"


def declared_extras(path: Path = PYPROJECT) -> list[str]:
    """Every extra the package declares, so a new one is installed without a change here.

    Reading the names keeps this gate honest: an extra that only exists in the
    project file would otherwise be skipped, and a skipped extra is a dependency
    a new user installs but the gate never exercised.
    """
    names: list[str] = []
    inside = False
    for line in path.read_text().splitlines():
        if line.startswith("[") and line.strip() != "[":
            inside = line.strip() == "[project.optional-dependencies]"
            continue
        if inside and "=" in line and not line.startswith((" ", "\t")):
            names.append(line.split("=", 1)[0].strip())
    return names


def install_spec(path: Path = PYPROJECT) -> str:
    """The editable install this gate runs: the package plus every extra it declares."""
    return f".[{','.join(declared_extras(path))}]"


def run(command: list[str], *, cwd: Path = ROOT) -> int:
    print("+", " ".join(command), flush=True)
    return subprocess.run(command, cwd=cwd, check=False, env={**os.environ}).returncode


def main() -> int:
    shutil.rmtree(VENV, ignore_errors=True)
    if run([sys.executable, "-m", "venv", str(VENV)]) != 0:
        return 1
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if run([str(python), "-m", "pip", "install", "--quiet", "--upgrade", "pip"]) != 0:
        return 1
    if run([str(python), "-m", "pip", "install", "--quiet", "-e", install_spec()]) != 0:
        print("the package does not install from nothing", file=sys.stderr)
        return 1
    code = run([str(python), "-m", "pytest", "-q"], cwd=ROOT)
    if code != 0:
        print("the suite fails in a fresh environment", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
