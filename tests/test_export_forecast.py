"""The months already on the books, as the sheet a sales meeting works from."""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "month,booked_days,capacity_days,free_days,worth"


def test_a_month_per_row(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "forecast.csv"
    payload = invoke_json(
        ["export", "capacity-forecast", "--months", "2", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 2
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    for row in rows:
        assert int(row["capacity_days"]) > 0
        assert int(row["free_days"]) == int(row["capacity_days"]) - int(row["booked_days"])


def test_the_free_days_and_their_worth_add_up(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "forecast.csv"
    payload = invoke_json(
        ["export", "capacity-forecast", "--months", "2", "--out", str(out)], db=cli_yard["db"]
    )[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert sum(int(row["free_days"]) for row in rows) == payload["free_days"]
    assert round(sum(float(row["worth"]) for row in rows) * 100) == payload["worth_cents"]
    assert out.read_text().splitlines()[0] == HEADER
