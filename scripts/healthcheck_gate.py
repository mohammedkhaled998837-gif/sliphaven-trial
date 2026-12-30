#!/usr/bin/env python3
"""Seed a database through the installed entry point and ask the healthcheck.

CI runs this against a fresh runner; the release gate runs the same steps before
a tag is cut, so a package that cannot seed a database or report itself healthy
never gets a tag. The commands are run as the installed program would run them,
not by importing the functions, because the entry point is what an operator uses.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        database = Path(directory) / "gate.db"
        environment = {**os.environ, "SLIPHAVEN_DB": str(database), "SLIPHAVEN_ACTOR": "gate"}
        for command in (("demo", "seed"), ("healthcheck",), ("metrics",)):
            finished = subprocess.run(
                (sys.executable, "-m", "sliphaven", *command),
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )
            if finished.returncode != 0:
                sys.stderr.write(
                    f"{' '.join(command)} exited {finished.returncode}\n"
                    f"{finished.stdout[-800:]}\n{finished.stderr[-800:]}\n"
                )
                return finished.returncode or 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
