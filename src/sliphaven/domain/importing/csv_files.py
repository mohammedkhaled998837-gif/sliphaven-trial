"""Reading a CSV file strictly.

The reader refuses a file with the wrong header rather than guessing which
column is which, and it reports a row's line number so an operator can open the
spreadsheet and find it. Blank lines are ignored; a blank required cell is not.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sliphaven.errors import StorageError, ValidationError

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y")


@dataclass(frozen=True, slots=True)
class Row:
    line: int
    values: dict[str, str]


def read_sheet(path: Path) -> str:
    """The text of a spreadsheet file, without the mark Excel puts at the start of one."""
    target = Path(path).expanduser()
    if not target.exists():
        raise StorageError("that file does not exist", path=str(target))
    try:
        return target.read_bytes().decode("utf-8-sig")
    except OSError as exc:
        raise StorageError("cannot read that file", path=str(target), reason=str(exc)) from exc
    except UnicodeDecodeError as exc:
        raise ValidationError(
            "that file is not UTF-8. In Excel, save it as CSV UTF-8", path=str(target)
        ) from exc


def read_rows(path: Path, required: Sequence[str]) -> Iterator[Row]:
    """Yield the rows of ``path`` with the header checked against ``required``."""
    target = Path(path).expanduser()
    with io.StringIO(read_sheet(target), newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValidationError("that file has no header row", path=str(target))
        header = [name.strip().lower() for name in reader.fieldnames]
        missing = [name for name in required if name not in header]
        if missing:
            raise ValidationError(
                "that file is missing required columns",
                missing=missing,
                found=header,
            )
        for offset, raw in enumerate(reader, start=2):
            values = {
                (key or "").strip().lower(): (value or "").strip()
                for key, value in raw.items()
                if key is not None
            }
            if not any(values.values()):
                continue
            yield Row(line=offset, values=values)


def parse_day(raw: str) -> date:
    """Read a date the way an office exports it, in one of three orders."""
    text = raw.strip()
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ValidationError("that date is not readable", given=text)
