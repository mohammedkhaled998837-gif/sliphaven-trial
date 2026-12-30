"""Seasonal against transient money, as the sheet the office prices from."""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "month,seasonal,transient,total,transient_share"


def test_a_month_per_row_with_a_share(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "mix.csv"
    payload = invoke_json(
        ["export", "moorage-mix", "--months", "2", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 2
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert [row["month"] for row in rows] == sorted(row["month"] for row in rows)
    assert all(0 <= float(row["transient_share"]) <= 1 for row in rows)


def test_the_totals_agree_with_the_report(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "mix.csv"
    payload = invoke_json(
        ["export", "moorage-mix", "--months", "2", "--out", str(out)], db=cli_yard["db"]
    )[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert round(sum(float(row["seasonal"]) for row in rows) * 100) == payload["seasonal_cents"]
    assert round(sum(float(row["transient"]) for row in rows) * 100) == payload["transient_cents"]
    assert out.read_text().splitlines()[0] == HEADER
