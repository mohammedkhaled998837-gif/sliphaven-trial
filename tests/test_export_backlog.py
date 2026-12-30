"""The open work orders as the sheet the yard works from.

The yard takes this list onto the dock, so the sheet has to carry the site, the contractor and the
money in the same row as the job, and a quiet week has to write a header rather than nothing.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json, ok

HEADER = "where,job,contractor,opened,due,days_open,days_late,estimate"


def _job(yard: dict[str, object], *, estimate: str = "120.00") -> str:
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
            "--due",
            "2027-01-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    return str(invoke_json(["work", "list", "--open"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]


def test_a_quiet_week_writes_a_header(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "backlog.csv"
    payload = invoke_json(["export", "backlog", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER


def test_an_open_job_lands_in_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    job = _job(cli_yard)
    assert job
    out = tmp_path / "backlog.csv"
    payload = invoke_json(["export", "backlog", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 1
    assert payload["committed_cents"] == 12000
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["job"] == "replace the cleat"
    assert row["contractor"] == "Dockside Marine"
    assert row["estimate"] == "120.00"
    assert row["where"] == "A1"


def test_a_job_without_an_estimate_is_written_as_nothing(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    ok(
        ["work", "add", "sand the pontoon", "--berth", str(cli_yard["berth"])],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    out = tmp_path / "backlog.csv"
    payload = invoke_json(["export", "backlog", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 1
    assert payload["committed_cents"] == 0
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["estimate"] == "0.00"
    assert row["due"] == ""


def test_a_finished_job_leaves_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    job = _job(cli_yard)
    ok(["work", "done", job, "--cost", "150.00"], db=cli_yard["db"])  # type: ignore[arg-type]
    out = tmp_path / "backlog.csv"
    payload = invoke_json(["export", "backlog", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER
