"""What became of the waiting list, as the sheet the office reviews it from."""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "measure,count"


def test_the_four_measures_are_always_there(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "funnel.csv"
    payload = invoke_json(
        ["export", "waitlist-funnel", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] >= 4
    with out.open() as handle:
        rows = {row["measure"]: row["count"] for row in csv.DictReader(handle)}
    assert {"offered", "placed", "withdrawn", "still waiting"} <= set(rows)
    assert out.read_text().splitlines()[0] == HEADER


def test_a_class_with_boats_waiting_gets_its_own_row(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_runner import ok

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
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    out = tmp_path / "funnel.csv"
    payload = invoke_json(
        [
            "export",
            "waitlist-funnel",
            "--from",
            "2020-01-01",
            "--to",
            "2030-01-01",
            "--out",
            str(out),
        ],
        db=cli_yard["db"],
    )[1]
    assert payload["waiting"] == 1
    with out.open() as handle:
        rows = {row["measure"]: row["count"] for row in csv.DictReader(handle)}
    assert rows["waiting for medium"] == "1"
