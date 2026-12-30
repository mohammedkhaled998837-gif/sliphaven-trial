"""The dock walk and what it found.

A finding stands until somebody closes it, and closing it says what was done or which job did it,
because "we fixed it" with no job number is how the same cleat gets fixed twice.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from sliphaven.clock import SystemClock
from tests.cli_runner import invoke_json, invoke_streams, ok


def test_a_walk_records_what_it_found(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    payload = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "A1:note:paint worn on the fender board",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert payload["urgent"] == 1
    assert payload["findings"][0]["berth_code"] == "A1"


def test_a_walk_on_another_dock_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--dock",
            "B",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not on the dock" in error


def test_a_finding_stands_until_it_is_closed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:watch:the power pillar trips",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding = str(walk["findings"][0]["id"])
    assert invoke_json(["berth", "finding", "list"], db=db)[1]["count"] == 1  # type: ignore[arg-type]
    ok(
        ["berth", "finding", "close", finding, "--note", "pillar replaced", "--on", "2026-12-22"],
        db=db,  # type: ignore[arg-type]
    )
    assert invoke_json(["berth", "finding", "list"], db=db)[1]["count"] == 0  # type: ignore[arg-type]
    every = invoke_json(["berth", "finding", "list", "--berth", "A1", "--all"], db=db)[1]  # type: ignore[arg-type]
    assert every["count"] == 1
    assert every["findings"][0]["closed_note"] == "pillar replaced"


def test_closing_a_finding_needs_to_say_what_was_done(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:note:loose",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    status, _, error = invoke_streams(
        ["berth", "finding", "close", str(walk["findings"][0]["id"])],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "what was done" in error


def test_the_walks_in_a_window_are_listed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:note:loose",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["berth", "inspection", "list", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["walks"][0]["by"] == "M. Hassan"


def test_the_condition_report_names_what_is_standing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "A1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "berth-condition"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 2
    assert payload["urgent"] == 1
    assert payload["berths"] == 1
    assert payload["findings"][0]["severity"] == "urgent"
    assert payload["findings"][0]["dock"] == "A"


def test_the_aging_report_says_how_fast_findings_close(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-01",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "A1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(
        [
            "berth",
            "finding",
            "close",
            str(walk["findings"][0]["id"]),
            "--note",
            "cleat replaced",
            "--on",
            "2026-12-06",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "finding-aging", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["closed"] == 1
    assert payload["open_now"] == 1
    urgent = next(row for row in payload["severities"] if row["severity"] == "urgent")
    assert urgent["average_days"] == 5


def test_a_finding_raises_a_job_and_stays_open(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding = str(walk["findings"][0]["id"])
    payload = invoke_json(
        [
            "berth",
            "finding",
            "work",
            finding,
            "--contractor",
            "Dock Services",
            "--estimate",
            "180.00",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["work_order"] is not None
    assert payload["contractor"] == "Dock Services"
    assert payload["open"] is True
    standing = invoke_json(["report", "berth-condition"], db=db)[1]  # type: ignore[arg-type]
    assert standing["count"] == 1
    assert standing["findings"][0]["id"] == finding


def test_a_finding_does_not_get_two_jobs(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:watch:trip",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding = str(walk["findings"][0]["id"])
    ok(["berth", "finding", "work", finding], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(["berth", "finding", "work", finding], db=db)  # type: ignore[arg-type]
    assert status == 1
    assert "already has a job" in error


def test_a_finding_is_closed_by_the_job_that_fixed_it(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:cleat",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding = str(walk["findings"][0]["id"])
    raised = invoke_json(["berth", "finding", "work", finding], db=db)[1]  # type: ignore[arg-type]
    payload = invoke_json(
        ["berth", "finding", "close", finding, "--work", str(raised["work_order"])],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["open"] is False
    assert payload["work_order"] == raised["work_order"]


def test_the_condition_sheet_carries_every_standing_finding(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    ok(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = str(tmp_path) + "/condition.csv"  # type: ignore[operator]
    payload = invoke_json(["export", "berth-condition", "--out", out], db=db)[1]  # type: ignore[arg-type]
    assert payload["findings"] == 1
    assert payload["urgent"] == 1
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0] == (
        "berth,dock,severity,finding,raised_on,days_open,work_order,times_back,notes,id"
    )
    assert "the aft cleat is loose" in written[1]


def test_a_walk_can_come_in_from_the_pad(cli_yard: dict[str, object], tmp_path: object) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    sheet = Path(str(tmp_path)) / "walk.csv"
    sheet.write_text(
        "berth,severity,summary\nA1,urgent,the aft cleat is loose\nA1,note,paint worn\n",
        encoding="utf-8",
    )
    payload = invoke_json(
        ["berth", "inspect-sheet", str(sheet), "--by", "M. Hassan", "--on", "2026-12-20"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert payload["urgent"] == 1
    assert invoke_json(["report", "berth-condition"], db=db)[1]["count"] == 2  # type: ignore[arg-type]


def test_a_sheet_with_nothing_on_it_is_refused(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    sheet = Path(str(tmp_path)) / "empty.csv"
    sheet.write_text("berth,severity,summary\n", encoding="utf-8")
    status, _, error = invoke_streams(
        ["berth", "inspect-sheet", str(sheet), "--by", "M. Hassan"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "no findings" in error


def test_the_coverage_report_starts_with_the_berths_nobody_walked(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    ok(
        ["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-20"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "walk-coverage"], db=db)[1]  # type: ignore[arg-type]
    assert payload["berths"] == 2
    assert payload["covered"] == 2
    assert payload["never"] == 0
    assert payload["walks"][0]["last_walked_on"] == "2026-12-20"


def test_a_berth_nobody_walked_comes_first(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db)  # type: ignore[arg-type]
    ok(
        [
            "berth",
            "add",
            "--dock",
            "B",
            "--code",
            "B1",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4.2",
            "--depth",
            "2.5",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        ["berth", "inspect", "--by", "M. Hassan", "--dock", "A", "--on", "2026-12-27"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "walk-coverage"], db=db)[1]  # type: ignore[arg-type]
    assert payload["never"] == 1
    assert payload["walks"][0]["berth"] == "B1"
    assert payload["walks"][0]["last_walked_on"] is None
    assert payload["walks"][0]["days_since"] is None


def test_a_walk_of_the_whole_yard_covers_every_dock(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db)  # type: ignore[arg-type]
    ok(
        [
            "berth",
            "add",
            "--dock",
            "B",
            "--code",
            "B1",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4.2",
            "--depth",
            "2.5",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        ["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-27"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "walk-coverage"], db=db)[1]  # type: ignore[arg-type]
    assert payload["never"] == 0
    assert {row["berth"] for row in payload["walks"]} == {"A1", "A2", "B1"}


def test_a_berth_past_the_interval_is_stale(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        ["berth", "inspect", "--by", "M. Hassan", "--on", "2026-11-01"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "walk-coverage", "--days", "14", "--stale-only"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["stale"] == 2
    assert payload["covered"] == 0
    assert payload["oldest_days"] > 14


def test_the_coverage_report_carries_what_is_standing(
    cli_yard: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The report counts from today, so the day is pinned: nine days after the walk.
    monkeypatch.setattr(
        SystemClock, "now", lambda self: datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
    )
    db = cli_yard["db"]
    ok(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "walk-coverage", "--days", "5"],
        db=db,  # type: ignore[arg-type]
    )[1]
    first = payload["walks"][0]
    assert first["berth"] == "A1"
    assert first["open_findings"] == 1
    assert first["days_since"] == 9


def test_a_finding_that_comes_back_is_standing_again(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-01",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding_id = walk["findings"][0]["id"]
    ok(
        [
            "berth",
            "finding",
            "close",
            finding_id,
            "--note",
            "cleat tightened",
            "--on",
            "2026-12-05",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        [
            "berth",
            "finding",
            "reopen",
            finding_id,
            "--note",
            "loose again after the June fix",
            "--on",
            "2026-12-12",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["open"] is True
    assert payload["times_back"] == 1
    assert payload["reopened_on"] == "2026-12-12"
    assert payload["closed_note"] == "cleat tightened"
    standing = invoke_json(["berth", "finding", "list"], db=db)[1]  # type: ignore[arg-type]
    assert [row["id"] for row in standing["findings"]] == [finding_id]


def test_a_finding_that_is_still_standing_cannot_come_back(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-01",
            "--finding",
            "A1:watch:paint worn on the fender board",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    status, _, error = invoke_streams(
        ["berth", "finding", "reopen", str(walk["findings"][0]["id"]), "--note", "still loose"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "still standing" in error


def test_a_reopen_needs_a_reason(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-01",
            "--finding",
            "A1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding_id = walk["findings"][0]["id"]
    ok(["berth", "finding", "close", finding_id, "--note", "painted"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["berth", "finding", "reopen", finding_id, "--note", " x "],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "say why it came back" in error


def test_the_condition_report_counts_what_came_back(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-01",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "A2:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    first = walk["findings"][0]["id"]
    ok(["berth", "finding", "close", first, "--note", "cleat tightened"], db=db)  # type: ignore[arg-type]
    ok(
        ["berth", "finding", "reopen", first, "--note", "loose again"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "berth-condition"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 2
    assert payload["came_back"] == 1
    back = next(row for row in payload["findings"] if row["id"] == first)
    assert back["times_back"] == 1


def test_the_walk_sheet_goes_out_and_comes_back(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    sheet = Path(str(tmp_path)) / "walk.csv"
    payload = invoke_json(
        ["export", "walk-sheet", "--out", str(sheet), "--days", "30"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["berths"] == 2
    assert payload["never_walked"] == 2
    assert sheet.read_text(encoding="utf-8").splitlines()[0] == "berth,severity,summary"
    written = sheet.read_text(encoding="utf-8").splitlines()
    assert written[1:] == ["A1,,", "A2,,"]
    walked = invoke_json(
        ["berth", "inspect-sheet", str(sheet), "--by", "M. Hassan", "--on", "2026-12-20"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert walked["count"] == 0
    assert invoke_json(["report", "walk-coverage"], db=db)[1]["never"] == 0  # type: ignore[arg-type]


def test_the_walk_sheet_leaves_out_the_berths_already_walked(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    ok(
        ["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-27"],
        db=db,  # type: ignore[arg-type]
    )
    sheet = Path(str(tmp_path)) / "walk.csv"
    payload = invoke_json(
        ["export", "walk-sheet", "--out", str(sheet), "--days", "30"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["berths"] == 0
    every = invoke_json(
        ["export", "walk-sheet", "--out", str(sheet), "--all"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert every["berths"] == 2


def test_a_half_written_line_on_the_sheet_is_refused(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    sheet = Path(str(tmp_path)) / "walk.csv"
    sheet.write_text(
        "berth,severity,summary\nA1,urgent,the aft cleat is loose\nA2,watch,\n",
        encoding="utf-8",
    )
    status, _, error = invoke_streams(
        ["berth", "inspect-sheet", str(sheet), "--by", "M. Hassan"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "half written" in error
    assert invoke_json(["report", "berth-condition"], db=db)[1]["count"] == 0  # type: ignore[arg-type]


def test_the_walk_load_counts_each_persons_walks(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-05",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-12"], db=db)  # type: ignore[arg-type]
    ok(["berth", "inspect", "--by", "S. Idris", "--on", "2026-12-19"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "walk-load", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["walks"] == 3
    assert payload["walkers"] == 2
    assert payload["findings"] == 1
    hassan = next(row for row in payload["people"] if row["who"] == "M. Hassan")
    assert hassan["walks"] == 2
    assert hassan["findings"] == 1
    assert hassan["urgent"] == 1
    assert payload["people"][0]["who"] == "M. Hassan"


def test_a_window_with_no_walks_says_so(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    status, out, _ = invoke_streams(
        ["report", "walk-load", "--from", "2026-11-01", "--to", "2026-11-30"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 0
    assert "nobody walked" in out


def test_the_coverage_report_takes_one_dock(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db)  # type: ignore[arg-type]
    ok(
        [
            "berth",
            "add",
            "--dock",
            "B",
            "--code",
            "B1",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4.2",
            "--depth",
            "2.5",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "walk-coverage", "--dock", "B"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["berths"] == 1
    assert payload["walks"][0]["berth"] == "B1"
    assert payload["walks"][0]["dock"] == "B"


def test_a_dock_nobody_knows_is_refused(cli_yard: dict[str, object]) -> None:
    status, _, error = invoke_streams(
        ["report", "walk-coverage", "--dock", "ZZ"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "no dock with that code" in error


def test_one_walk_can_be_read_in_full(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--note",
            "the winter round",
            "--finding",
            "A1:note:paint worn",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    payload = invoke_json(
        ["berth", "inspection", "show", str(walk["id"])],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert payload["urgent"] == 1
    assert payload["open"] == 2
    assert payload["note"] == "the winter round"
    assert payload["findings"][0]["severity"] == "urgent"
    assert payload["findings"][0]["berth_code"] == "A1"


def test_a_walk_nobody_wrote_a_finding_on_still_reads(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        ["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-20"],
        db=db,  # type: ignore[arg-type]
    )[1]
    status, out, _ = invoke_streams(
        ["berth", "inspection", "show", str(walk["id"])],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 0
    assert "found nothing" in out


def test_a_walk_that_does_not_exist_is_refused(cli_yard: dict[str, object]) -> None:
    status, _, error = invoke_streams(
        ["berth", "inspection", "show", "ins_nope"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "no walk with that id" in error


def test_the_walk_sheet_carries_the_seasons_record(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--note",
            "the winter round",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(
        ["berth", "finding", "close", str(walk["findings"][0]["id"]), "--note", "cleat replaced"],
        db=db,  # type: ignore[arg-type]
    )
    out = Path(str(tmp_path)) / "walks.csv"
    payload = invoke_json(
        [
            "export",
            "inspection-walks",
            "--from",
            "2026-12-01",
            "--to",
            "2027-01-01",
            "--out",
            str(out),
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["walks"] == 1
    assert payload["findings"] == 1
    assert payload["standing"] == 0
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "walked_on,by,dock,findings,urgent,standing,berths,note,id"
    assert written[1].startswith("2026-12-20,M. Hassan,,1,1,0,A1,the winter round,")


def test_the_standing_list_narrows_to_one_pontoon(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db)  # type: ignore[arg-type]
    ok(
        [
            "berth",
            "add",
            "--dock",
            "B",
            "--code",
            "B1",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4.2",
            "--depth",
            "2.5",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "B1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["berth", "finding", "list", "--dock", "B"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["findings"][0]["berth_code"] == "B1"
    every = invoke_json(["berth", "finding", "list"], db=db)[1]  # type: ignore[arg-type]
    assert every["count"] == 2


def test_the_trend_counts_what_was_raised_and_closed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-02",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "A1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(
        [
            "berth",
            "finding",
            "close",
            str(walk["findings"][0]["id"]),
            "--note",
            "cleat replaced",
            "--on",
            "2026-12-06",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "finding-trend", "--months", "2"], db=db)[1]  # type: ignore[arg-type]
    assert payload["raised"] == 2
    assert payload["closed"] == 1
    assert payload["behind"] is True
    december = next(row for row in payload["trend"] if row["month"] == "2026-12")
    assert december["raised"] == 2
    assert december["closed"] == 1
    assert december["net"] == 1
    assert december["average_days"] == 4
    assert payload["worst_month"] == "2026-12"


def test_a_month_with_nothing_on_it_reads_as_zero(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "finding-trend", "--months", "3"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["raised"] == 0
    assert payload["closed"] == 0
    assert payload["behind"] is False
    assert len(payload["trend"]) == 3


def test_a_finding_carries_what_came_back_about_it(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:urgent:the aft cleat is loose",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding_id = str(walk["findings"][0]["id"])
    ok(
        ["berth", "finding", "note", finding_id, "the cleat is ordered, Tuesday"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["berth", "finding", "show", finding_id], db=db)[1]  # type: ignore[arg-type]
    assert len(payload["notes"]) == 1
    assert payload["notes"][0]["body"] == "the cleat is ordered, Tuesday"
    assert payload["open"] is True


def test_a_note_does_not_close_the_finding(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    finding_id = str(walk["findings"][0]["id"])
    ok(["berth", "finding", "note", finding_id, "painter booked"], db=db)  # type: ignore[arg-type]
    standing = invoke_json(["report", "berth-condition"], db=db)[1]  # type: ignore[arg-type]
    assert standing["count"] == 1


def test_a_note_on_a_finding_nobody_knows_is_refused(cli_yard: dict[str, object]) -> None:
    status, _, error = invoke_streams(
        ["berth", "finding", "note", "fnd_nope", "the cleat is ordered"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "no finding with that id" in error


def test_an_empty_note_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-20",
            "--finding",
            "A1:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    status, _, error = invoke_streams(
        ["berth", "finding", "note", str(walk["findings"][0]["id"]), " x "],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "has to say something" in error


def test_the_walk_list_narrows_to_one_person(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-05"], db=db)  # type: ignore[arg-type]
    ok(["berth", "inspect", "--by", "S. Idris", "--on", "2026-12-12"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        [
            "berth",
            "inspection",
            "list",
            "--from",
            "2026-12-01",
            "--to",
            "2027-01-01",
            "--by",
            "s. idris",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["walks"][0]["by"] == "S. Idris"


def test_the_walk_list_narrows_to_one_pontoon(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db)  # type: ignore[arg-type]
    dock_b = str(invoke_json(["dock", "list"], db=db)[1]["docks"][1]["id"])
    ok(["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-05"], db=db)  # type: ignore[arg-type]
    ok(
        ["berth", "inspect", "--by", "M. Hassan", "--on", "2026-12-12", "--dock", dock_b],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        [
            "berth",
            "inspection",
            "list",
            "--from",
            "2026-12-01",
            "--to",
            "2027-01-01",
            "--dock",
            "B",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    narrow = invoke_json(
        [
            "berth",
            "inspection",
            "list",
            "--from",
            "2026-12-01",
            "--to",
            "2027-01-01",
            "--by",
            "S. Idris",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert narrow["count"] == 0


def test_the_chase_list_puts_the_untouched_first(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    walk = invoke_json(
        [
            "berth",
            "inspect",
            "--by",
            "M. Hassan",
            "--on",
            "2026-12-01",
            "--finding",
            "A1:urgent:the aft cleat is loose",
            "--finding",
            "A2:note:paint worn",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(
        ["berth", "finding", "note", str(walk["findings"][1]["id"]), "painter booked"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "finding-chase"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 2
    assert payload["unchased"] == 1
    assert payload["findings"][0]["last_note"] is None
    chased = next(row for row in payload["findings"] if row["last_note"] is not None)
    assert chased["last_note"] == "painter booked"
    assert chased["notes"] == 1


def test_a_yard_with_nothing_standing_says_so(cli_yard: dict[str, object]) -> None:
    status, out, _ = invoke_streams(["report", "finding-chase"], db=cli_yard["db"])  # type: ignore[arg-type]
    assert status == 0
    assert "nothing is standing" in out
