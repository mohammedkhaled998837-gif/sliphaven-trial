"""The audit trail as a file the office can hand to an accountant.

The trail is what an accountant asks for when a figure is questioned, so the file has to carry the
day, the actor, the action, the record it touched and the detail the command wrote, oldest first.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "at,actor,action,entity,entity_id,detail"


def test_a_window_of_work_is_written_oldest_first(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "audit.csv"
    payload = invoke_json(
        ["export", "audit", "--from", "2020-01-01", "--to", "2030-01-01", "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert [row["at"] for row in rows] == sorted(row["at"] for row in rows)
    assert all(row["action"] for row in rows)


def test_the_file_carries_the_detail_the_command_wrote(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "audit.csv"
    invoke_json(
        ["export", "audit", "--from", "2020-01-01", "--to", "2030-01-01", "--out", str(out)],
        db=cli_yard["db"],
    )
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert any(row["detail"].startswith("{") for row in rows)


def test_one_actor_can_be_taken_out_on_its_own(cli_yard: dict[str, object], tmp_path: Path) -> None:
    everything = tmp_path / "all.csv"
    invoke_json(
        ["export", "audit", "--from", "2020-01-01", "--to", "2030-01-01", "--out", str(everything)],
        db=cli_yard["db"],
    )
    with everything.open() as handle:
        actor = next(iter(csv.DictReader(handle)))["actor"]
    out = tmp_path / "one.csv"
    payload = invoke_json(
        [
            "export",
            "audit",
            "--from",
            "2020-01-01",
            "--to",
            "2030-01-01",
            "--who",
            actor,
            "--out",
            str(out),
        ],
        db=cli_yard["db"],
    )[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert {row["actor"] for row in rows} == {actor}
    assert payload["rows"] == len(rows)


def test_a_quiet_window_writes_a_header(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "audit.csv"
    payload = invoke_json(
        ["export", "audit", "--from", "2019-01-01", "--to", "2019-02-01", "--out", str(out)],
        db=cli_yard["db"],
    )[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER
