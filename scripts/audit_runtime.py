#!/usr/bin/env python3
"""Audit the packages that are installed with Sliphaven, and only those.

The dev toolchain carries its own dependencies, and one of them can sit on a CVE
with no fixed release for the oldest Python the project supports. That is a fact
about a tool a maintainer installs, not about the package an operator runs, and a
build that stays red for it stops being a signal.

So the audit reads the runtime lock: the set `uv export` produces from the
project's own dependencies, with the dev extras left out. A finding there is a
finding in what users install, and it has to be fixed or recorded as a skip with
its reason next to it. Nothing is passed to `--ignore-vuln` here on purpose: an
exception belongs in SECURITY.md, where a reader can see it, not in a flag.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RUNTIME_LOCK = Path("requirements.lock")

#: Tools that only exist in a development environment. Seeing one of these in the
#: runtime lock means the lock was widened, and the audit would then measure the
#: wrong thing.
DEV_ONLY = frozenset(
    {
        "pytest",
        "pytest-cov",
        "ruff",
        "mypy",
        "hypothesis",
        "pip-audit",
        "filelock",
        "coverage",
        "typing-inspection",
    }
)


def packages(lock: Path) -> list[str]:
    """The package names pinned in one requirements file."""
    names: list[str] = []
    for line in lock.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        names.append(line.split("==", 1)[0].split(" ;", 1)[0].strip())
    return names


def main() -> int:
    if not RUNTIME_LOCK.is_file():
        sys.stderr.write(f"{RUNTIME_LOCK} is missing; the audit needs the runtime lock\n")
        return 2
    found = packages(RUNTIME_LOCK)
    widened = sorted(set(found) & DEV_ONLY)
    if widened:
        sys.stderr.write(
            "the runtime lock carries development tools, so auditing it would "
            f"measure the wrong thing: {widened}\n"
        )
        return 2
    print(f"auditing the {len(found)} package(s) installed with the package: {', '.join(found)}")
    return subprocess.run(
        ("pip-audit", "-r", str(RUNTIME_LOCK), "--strict"),
        check=False,
    ).returncode


if __name__ == "__main__":
    sys.exit(main())
