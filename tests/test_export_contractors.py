"""What each contractor was paid, as the sheet the office checks invoices against.

The office opens this file with a contractor's invoice in hand, so the estimate has to sit beside
the cost and a month with no finished work has to write a header rather than nothing.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json, ok

HEADER = "contractor,jobs,estimate,cost,over"


def _finished(yard: dict[str, object], *, estimate: str, cost: str) -> None:
    db = yard["db"]
    ok(
        [
            "work",
            "add",
            "replace the cleat",
            "--berth",
            str(yard["berth"]),
            "--contractor",
            "Dockside Marine",
            "--estimate",
            estimate,
        ],
        db=db,  # type: ignore[arg-type]
    )
    job = str(invoke_json(["work", "list", "--open"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "done", job, "--cost", cost], db=db)  # type: ignore[arg-type]


def test_a_month_with_no_finished_work_writes_a_header(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "contractors.csv"
    payload = invoke_json(
        ["export", "contractors", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER


def test_a_finished_job_carries_its_estimate_beside_its_cost(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    _finished(cli_yard, estimate="100.00", cost="140.00")
    out = tmp_path / "contractors.csv"
    payload = invoke_json(["export", "contractors", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 1
    assert payload["cost_cents"] == 14000
    assert payload["estimate_cents"] == 10000
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["contractor"] == "Dockside Marine"
    assert row["jobs"] == "1"
    assert row["estimate"] == "100.00"
    assert row["cost"] == "140.00"
    assert row["over"] == "40.00"


def test_an_open_job_is_not_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    ok(
        [
            "work",
            "add",
            "sand the pontoon",
            "--berth",
            str(cli_yard["berth"]),
            "--contractor",
            "North Yard",
            "--estimate",
            "300.00",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    out = tmp_path / "contractors.csv"
    payload = invoke_json(["export", "contractors", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 0
    assert payload["cost_cents"] == 0
