"""How fast each month's invoices were paid, as the sheet the office chases from.

The office starts with the month whose average has climbed, so the sheet has to carry the average
and the money still out in the same row.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "month,invoices,settled,average_days,unpaid"


def test_the_sheet_covers_the_months_asked_for(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "speed.csv"
    payload = invoke_json(
        ["export", "payment-speed", "--months", "3", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 3
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3
    assert [row["month"] for row in rows] == sorted(row["month"] for row in rows)


def test_a_billed_month_carries_its_unpaid_money(
    cli_yard: dict[str, object], tmp_path: Path, desk_day
) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    desk_day(date(2026, 6, 10))
    out = tmp_path / "speed.csv"
    payload = invoke_json(
        ["export", "payment-speed", "--months", "2", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["unpaid_cents"] > 0
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert sum(float(row["unpaid"]) for row in rows) == payload["unpaid_cents"] / 100


def test_a_quiet_yard_still_writes_a_header_and_a_row_per_month(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "speed.csv"
    invoke_json(["export", "payment-speed", "--months", "2", "--out", str(out)], db=cli_yard["db"])
    lines = out.read_text().splitlines()
    assert lines[0] == HEADER
    assert len(lines) == 3
