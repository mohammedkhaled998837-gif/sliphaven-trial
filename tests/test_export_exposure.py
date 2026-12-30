"""The deposits and the debts as the sheet the office chases from.

The office works this list before it hands a deposit back, so the net and whether the debt is
covered have to be in the same row as the owner.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "owner,held,owed,net,exposed"


def test_every_owner_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "exposure.csv"
    payload = invoke_json(["export", "exposure", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    assert all(row["exposed"] in {"yes", "no"} for row in rows)


def test_a_debt_bigger_than_the_deposit_is_marked(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    out = tmp_path / "exposure.csv"
    payload = invoke_json(["export", "exposure", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["uncovered_cents"] > 0
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert any(row["exposed"] == "yes" for row in rows)


def test_the_totals_on_the_sheet_agree_with_the_report(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "exposure.csv"
    payload = invoke_json(["export", "exposure", "--out", str(out)], db=cli_yard["db"])[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert round(sum(float(row["owed"]) for row in rows) * 100) == payload["owed_cents"]
    assert out.read_text().splitlines()[0] == HEADER
