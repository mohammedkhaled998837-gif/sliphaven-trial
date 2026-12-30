"""Every owner's statement for a month, one file each.

The office mails these at the end of a month, so the file name has to say whose statement it is, an
owner with nothing to report has to be left out, and the file has to carry the same columns the
single-owner export does.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

COLUMNS = ["date", "reference", "description", "charge", "payment", "deposit", "balance"]


def _billed(cli_yard: dict[str, object], month: str = "2026-12") -> None:
    """A running contract that covers December, billed for it."""
    from tests.cli_runner import flags, ok

    db = cli_yard["db"]
    ok(
        flags(
            "contract create",
            owner=cli_yard["owner"],
            vessel=cli_yard["vessel"],
            berth=cli_yard["berth"],
            plan="MED-MONTH",
            start="2026-06-01",
            end="2027-01-15",
        ),
        db=db,  # type: ignore[arg-type]
    )
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", month], db=db)  # type: ignore[arg-type]


def test_a_month_with_no_activity_writes_no_files(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "statements"
    payload = invoke_json(
        ["export", "statements", "--month", "2026-12", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["statements"] == 0
    assert list(out.glob("*.csv")) == []


def test_an_owner_with_a_bill_gets_one_file(cli_yard: dict[str, object], tmp_path: Path) -> None:
    _billed(cli_yard)
    out = tmp_path / "statements"
    payload = invoke_json(
        ["export", "statements", "--month", "2026-12", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["statements"] == 1
    files = sorted(out.glob("*.csv"))
    assert len(files) == 1
    assert files[0].name.endswith("2026-12.csv")
    with files[0].open() as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0].keys()) == COLUMNS
    assert rows


def test_the_file_name_says_whose_statement_it_is(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    _billed(cli_yard)
    out = tmp_path / "statements"
    payload = invoke_json(
        ["export", "statements", "--month", "2026-12", "--out", str(out)], db=cli_yard["db"]
    )[1]
    owner = payload["owners"][0]["owner"]
    slug = "-".join(
        part
        for part in "".join(char.lower() if char.isalnum() else "-" for char in str(owner)).split(
            "-"
        )
        if part
    )
    assert Path(str(payload["owners"][0]["path"])).name == f"{slug}-2026-12.csv"


def test_the_directory_is_made_when_it_is_missing(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "not" / "there" / "yet"
    invoke_json(
        ["export", "statements", "--month", "2026-12", "--out", str(out)], db=cli_yard["db"]
    )
    assert out.is_dir()
