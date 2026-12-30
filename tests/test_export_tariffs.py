"""The tariff record as a sheet the office can look back at.

The sheet is what the office opens when an owner asks why the season went up, so the price, the day
and the change from the plan before it all have to be in the row.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "class,season,unit,code,from,price,change,share"


def test_every_tariff_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "tariffs.csv"
    payload = invoke_json(["export", "tariffs", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    assert all(float(row["price"]) > 0 for row in rows)
    assert out.read_text().splitlines()[0] == HEADER


def test_a_rise_carries_its_change(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_runner import ok

    ok(
        [
            "plan",
            "add",
            "--code",
            "MED-NIGHT-2027",
            "--class",
            "medium",
            "--season",
            "summer",
            "--unit",
            "night",
            "--amount",
            "90.00",
            "--effective-from",
            "2027-05-01",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    out = tmp_path / "tariffs.csv"
    payload = invoke_json(["export", "tariffs", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rises"] == 1
    with out.open() as handle:
        rows = {row["code"]: row for row in csv.DictReader(handle)}
    assert float(rows["MED-NIGHT-2027"]["change"]) > 0
    assert float(rows["MED-NIGHT-2027"]["share"]) > 0
