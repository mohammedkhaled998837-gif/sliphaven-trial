"""The owners who left, as the sheet the office works through.

A boat that left is worth one phone call before the next season's tariff goes out, so the sheet has
to name the owner, the berth, the day it ended and what the berth billed.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "owner,berth,ended_on,billed"


def test_a_yard_with_nothing_ending_writes_a_header(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "churn.csv"
    payload = invoke_json(
        ["export", "churn", "--from", "2027-01-01", "--to", "2027-02-01", "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER


def test_a_contract_that_ended_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    out = tmp_path / "churn.csv"
    payload = invoke_json(
        ["export", "churn", "--from", "2026-01-01", "--to", "2027-01-01", "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert payload["rows"] == 1
    assert payload["ended"] == 1
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["berth"] == "A1"
    assert row["ended_on"] == "2026-11-01"
    assert float(row["billed"]) > 0


def test_the_churn_rate_travels_with_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    out = tmp_path / "churn.csv"
    payload = invoke_json(
        ["export", "churn", "--from", "2026-01-01", "--to", "2027-01-01", "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert 0 <= float(payload["churn"]) <= 1
    assert payload["left_cents"] > 0
