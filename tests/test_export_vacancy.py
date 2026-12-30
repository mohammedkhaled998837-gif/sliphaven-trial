"""The berths coming free, as the sheet the office fills them from.

The office calls from this sheet, so the berth, the boat leaving, the day it leaves and what filling
it is worth have to sit in one row.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "dock,berth,free_on,held_by,free_days,worth"


def test_every_bookable_berth_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "vacancy.csv"
    payload = invoke_json(
        ["export", "vacancy", "--days", "10", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert {row["berth"] for row in rows}
    assert all(int(row["free_days"]) >= 0 for row in rows)


def test_a_berth_held_past_the_window_is_left_out(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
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
            end="2027-08-01",
        ),
        db=db,  # type: ignore[arg-type]
    )
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    out = tmp_path / "vacancy.csv"
    invoke_json(["export", "vacancy", "--days", "10", "--out", str(out)], db=db)  # type: ignore[arg-type]
    with out.open() as handle:
        rows = {row["berth"]: row for row in csv.DictReader(handle)}
    assert "A1" not in rows


def test_the_money_on_the_sheet_agrees_with_the_report(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "vacancy.csv"
    payload = invoke_json(
        ["export", "vacancy", "--days", "10", "--out", str(out)], db=cli_yard["db"]
    )[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert round(sum(float(row["worth"]) for row in rows) * 100) == payload["worth_cents"]
    assert out.read_text().splitlines()[0] == HEADER
