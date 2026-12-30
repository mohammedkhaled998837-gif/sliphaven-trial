"""Demand for berths as the sheet the office prices from.

A waiting list on its own says nothing: nine boats waiting means one thing with nine berths free
and another with none. The sheet has to carry the demand and the supply in the same row.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "class,waiting,offered,longest_wait_days,free_berths,pressure"


def test_the_sheet_carries_every_class_the_yard_has(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "waitlist.csv"
    payload = invoke_json(["export", "waitlist", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert {row["class"] for row in rows}
    for row in rows:
        assert int(row["free_berths"]) >= 0
        assert int(row["waiting"]) >= 0
        assert int(row["longest_wait_days"]) >= 0


def test_a_waiting_boat_is_counted_against_its_class(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_runner import ok

    db = cli_yard["db"]
    ok(
        [
            "waitlist",
            "add",
            "--owner",
            str(cli_yard["owner"]),
            "--vessel",
            str(cli_yard["vessel"]),
            "--class",
            "medium",
            "--from",
            "2026-05-01",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = tmp_path / "waitlist.csv"
    payload = invoke_json(["export", "waitlist", "--out", str(out)], db=db)[1]
    assert payload["waiting"] == 1
    with out.open() as handle:
        rows = {row["class"]: row for row in csv.DictReader(handle)}
    assert rows["medium"]["waiting"] == "1"


def test_pressure_is_blank_when_there_is_nothing_to_sell(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "waitlist.csv"
    invoke_json(["export", "waitlist", "--out", str(out)], db=cli_yard["db"])
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if row["free_berths"] == "0":
            assert row["pressure"] == ""
        else:
            assert row["pressure"] != ""


def test_the_header_is_written_for_a_yard_with_no_classes(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "waitlist.csv"
    invoke_json(["export", "waitlist", "--on", "2027-01-01", "--out", str(out)], db=cli_yard["db"])
    assert out.read_text().splitlines()[0] == HEADER
