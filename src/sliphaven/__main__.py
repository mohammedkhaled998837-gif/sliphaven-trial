"""``python -m sliphaven`` runs the same entry point the console script does.

The installed script and this module both call :func:`sliphaven.cli.main.main`,
so a test that runs the module exercises argument parsing, the error handling
and the exit code a shell would see, without importing the package into the
test process.
"""

from __future__ import annotations

import sys

from sliphaven.cli.main import main

if __name__ == "__main__":  # pragma: no cover - exercised by a subprocess test
    sys.exit(main())
