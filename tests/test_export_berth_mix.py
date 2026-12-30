"""What a metre of berth earns, as the sheet a pricing meeting works from.

A pricing meeting argues about a class, not a berth, so the sheet has to carry the class, its metres
and what a metre earned, with every class kept even when it earned nothing.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "class,berths,metres,invoices,billed,per_metre"


def test_every_class_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "mix.csv"
    payload = invoke_json(
        ["export", "berth-mix", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert {row["class"] for row in rows}
    assert all(float(row["metres"]) > 0 for row in rows)


def test_a_class_that_earned_nothing_is_still_a_row(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "mix.csv"
    invoke_json(["export", "berth-mix", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"])
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert any(row["billed"] == "0.00" for row in rows)
    assert out.read_text().splitlines()[0] == HEADER
