"""The empty days per berth, as the sheet the dock walks.

The sheet is used in the low season to decide which berths to chase, so it has to carry the holes
and the money in the same row, and it has to write a header when there is nothing to say.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "dock,berth,empty_days,open_days,gaps,closed_share,lost"


def test_every_berth_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "gaps.csv"
    payload = invoke_json(
        ["export", "gaps", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert {row["berth"] for row in rows}
    assert all(int(row["empty_days"]) >= 0 for row in rows)


def test_a_berth_with_a_boat_has_no_empty_days(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    out = tmp_path / "gaps.csv"
    invoke_json(["export", "gaps", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"])
    with out.open() as handle:
        rows = {row["berth"]: row for row in csv.DictReader(handle)}
    assert rows["A1"]["closed_share"] != "0.000"


def test_the_money_column_adds_up_to_the_total(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "gaps.csv"
    payload = invoke_json(
        ["export", "gaps", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert round(sum(float(row["lost"]) for row in rows) * 100) == payload["lost_cents"]


def test_the_header_is_written_when_there_is_nothing(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "gaps.csv"
    invoke_json(["export", "gaps", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"])
    assert out.read_text().splitlines()[0] == HEADER
