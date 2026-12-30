"""Writing CSV: one home for quoting, headers and the file mode.

Reports that go to an accountant are CSV because a spreadsheet opens them
without argument. Every export writes through here so the quoting rules and the
file permissions are the same for all of them.
"""

from __future__ import annotations

import csv
import os
from collections.abc import Iterable, Sequence
from pathlib import Path

from sliphaven.errors import StorageError

_FILE_MODE = 0o600


def write_csv(path: Path, headers: Sequence[str], rows: Iterable[Sequence[str]]) -> int:
    """Write ``rows`` under ``headers``; return the number of data rows written."""
    target = Path(path).expanduser()
    if not target.parent.exists():
        raise StorageError("the directory for that export does not exist", path=str(target.parent))
    written = 0
    try:
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(headers)
            for row in rows:
                writer.writerow(row)
                written += 1
    except OSError as exc:
        raise StorageError("cannot write that export", path=str(target), reason=str(exc)) from exc
    os.chmod(target, _FILE_MODE)
    return written
