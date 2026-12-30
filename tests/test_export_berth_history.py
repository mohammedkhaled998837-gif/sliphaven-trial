"""One berth's seasons as a sheet.

The sheet is what the office opens when a berth is argued about, so it has to carry who had it, what
they were charged, what came in and what is still owed.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "season,owner,vessel,from,to,billed,settled,owed,collected"


def test_a_berth_with_no_seasons_writes_a_header(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "history.csv"
    payload = invoke_json(
        ["export", "berth-history", str(cli_yard["berth"]), "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER


def test_a_berth_that_was_let_carries_its_money(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    out = tmp_path / "history.csv"
    payload = invoke_json(
        ["export", "berth-history", str(cli_yard["berth"]), "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert payload["rows"] == 1
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["season"] == "summer"
    assert float(row["billed"]) > 0
    assert row["owner"]
