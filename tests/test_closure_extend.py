"""A pontoon job that runs longer than the closure said it would.

Extending keeps the same closure with the same reason on the record, so the file reads as one job
that took longer rather than two jobs nobody can reconcile.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok


def _closure(cli_yard: dict[str, object], end: str = "2027-01-10") -> str:
    """A closure on the yard's berth."""
    ok(
        [
            "closure",
            "add",
            "--berth",
            str(cli_yard["berth"]),
            "--start",
            "2027-01-05",
            "--end",
            end,
            "--reason",
            "replace the pontoon cleat",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    return str(invoke_json(["closure", "list"], db=cli_yard["db"])[1]["closures"][0]["id"])  # type: ignore[arg-type]


def test_a_closure_takes_the_longer_window(cli_yard: dict[str, object]) -> None:
    closure = _closure(cli_yard)
    payload = invoke_json(["closure", "extend", closure, "--to", "2027-01-17"], db=cli_yard["db"])[
        1
    ]  # type: ignore[arg-type]
    assert payload["to"] == "2027-01-17"
    assert payload["from"] == "2027-01-05"
    assert payload["reason"] == "replace the pontoon cleat"


def test_the_longer_closure_keeps_the_berth_out_of_the_free_list(
    cli_yard: dict[str, object],
) -> None:
    closure = _closure(cli_yard)
    ok(["closure", "extend", closure, "--to", "2027-01-17"], db=cli_yard["db"])  # type: ignore[arg-type]
    payload = invoke_json(
        ["berth", "free", "--from", "2027-01-14", "--to", "2027-01-16"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert [row["berth"] for row in payload["berths"]] == ["A2"]


def test_a_shorter_window_is_not_an_extension(cli_yard: dict[str, object]) -> None:
    closure = _closure(cli_yard)
    code, out, err = invoke_streams(
        ["closure", "extend", closure, "--to", "2027-01-08"], db=cli_yard["db"]
    )  # type: ignore[arg-type]
    assert code != 0
    assert "move the last day out" in out + err


def test_a_closure_ahead_says_which_boats_it_disturbs(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _closure(cli_yard)
    ok(
        [
            "stay",
            "create",
            "--owner",
            str(cli_yard["owner"]),
            "--vessel",
            str(cli_yard["vessel"]),
            "--berth",
            str(cli_yard["berth"]),
            "--plan",
            "MED-NIGHT",
            "--arrival",
            "2027-01-06",
            "--departure",
            "2027-01-09",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "closures-ahead", "--from", "2027-01-01", "--to", "2027-02-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["booked"] == 1
    row = payload["closures"][0]
    assert row["where"] == "berth A1"
    assert row["days"] == 5
    assert row["berths"] == 1
    assert row["berth_days"] == 5


def test_a_closure_outside_the_window_is_not_listed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _closure(cli_yard)
    status, out, _ = invoke_streams(
        ["report", "closures-ahead", "--from", "2026-12-01", "--to", "2027-01-02"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 0
    assert "nothing is closed" in out


def test_a_dock_closure_counts_every_berth_on_it(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "closure",
            "add",
            "--dock",
            str(invoke_json(["dock", "list"], db=db)[1]["docks"][0]["id"]),
            "--start",
            "2027-01-05",
            "--end",
            "2027-01-08",
            "--reason",
            "new power pillars",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "closures-ahead", "--from", "2027-01-01", "--to", "2027-02-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    row = payload["closures"][0]
    assert row["where"] == "dock A"
    assert row["berths"] == 2
    assert row["berth_days"] == 6


def test_a_closure_can_be_pushed_out_by_days(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    closure = _closure(cli_yard, end="2027-01-10")
    payload = invoke_json(["closure", "extend", closure, "--days", "3"], db=db)[1]  # type: ignore[arg-type]
    assert payload["to"] == "2027-01-13"


def test_extending_needs_one_of_the_two(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    closure = _closure(cli_yard)
    status, _, error = invoke_streams(["closure", "extend", closure], db=db)  # type: ignore[arg-type]
    assert status == 2
    assert "either --to or --days" in error


def test_both_ways_at_once_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    closure = _closure(cli_yard)
    status, _, error = invoke_streams(
        ["closure", "extend", closure, "--to", "2027-01-20", "--days", "2"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "either --to or --days" in error
