"""Berths promised to somebody who has not signed, and what the promise is worth.

A hold costs money: the berth cannot be let while it is held, so every day on it is a day the marina
could have earned.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, invoke_streams, ok


def _hold(cli_yard: dict[str, object], **extra: object) -> dict:
    """Keep the yard's berth for a prospect."""
    return invoke_json(
        flags("berth hold add", str(cli_yard["berth"]), for_="M. Halvorsen", **extra),
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]


def test_a_hold_is_worth_the_days_it_takes_off_the_berth(cli_yard: dict[str, object]) -> None:
    _hold(cli_yard, days=7)
    payload = invoke_json(["report", "holds"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    row = payload["holds"][0]
    assert row["days"] == 7
    assert row["daily_rate_cents"] > 0
    assert row["worth_cents"] == row["daily_rate_cents"] * 7


def test_a_hold_running_out_this_week_is_marked(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=3)
    payload = invoke_json(["report", "holds"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["expiring"] == [held["id"]]


def test_a_released_hold_is_not_on_the_list(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    invoke_json(["berth", "hold", "release", held["id"]], db=cli_yard["db"])  # type: ignore[arg-type]
    payload = invoke_json(["report", "holds"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["worth_cents"] == 0


def test_a_hold_that_became_a_booking_is_counted(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=4)
    ok(
        [
            "berth",
            "hold",
            "book",
            str(held["id"]),
            "--vessel",
            str(cli_yard["vessel"]),
            "--plan",
            "MED-NIGHT",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "hold-outcomes", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["ended"] == 1
    assert payload["booked"] == 1
    assert payload["let_go"] == 1
    assert payload["rate"] == 100.0
    assert payload["holds"][0]["booked_on"] == held["from"]


def test_a_hold_that_ran_out_is_counted_as_lost(cli_yard: dict[str, object]) -> None:
    _hold(cli_yard, days=3, on="2026-12-01")
    payload = invoke_json(
        ["report", "hold-outcomes", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["ended"] == 1
    assert payload["booked"] == 0
    assert payload["rate"] == 0.0
    assert payload["holds"][0]["released"] is False


def test_a_window_with_no_holds_ended_says_so(cli_yard: dict[str, object]) -> None:
    status, out, _ = invoke_streams(
        ["report", "hold-outcomes", "--from", "2026-11-01", "--to", "2026-11-30"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 0
    assert "no hold ended" in out


def test_the_outcome_sheet_carries_what_happened(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    held = _hold(cli_yard, days=3, on="2026-12-01")
    ok(["berth", "hold", "release", str(held["id"])], db=cli_yard["db"])  # type: ignore[arg-type]
    out = Path(str(tmp_path)) / "holds.csv"
    payload = invoke_json(
        [
            "export",
            "hold-outcomes",
            "--from",
            "2026-12-01",
            "--to",
            "2027-01-01",
            "--out",
            str(out),
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["ended"] == 1
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "berth,held_for,ended_on,how,booked_on,id"
    assert written[1].startswith("A1,M. Halvorsen,")
    assert ",let go," in written[1]
