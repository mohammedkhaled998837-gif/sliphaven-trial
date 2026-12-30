"""A berth kept for a prospect, and the day the promise runs out.

The office tells somebody it will hold the berth while the survey is booked. Without something on
the yard the next person takes it, so the hold blocks allocation the way a contract does and lapses
on its own day.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, invoke_streams, ok


def _hold(cli_yard: dict[str, object], **extra: object) -> dict:
    """Keep the yard's berth for a prospect for a week."""
    return invoke_json(
        flags(
            "berth hold add",
            str(cli_yard["berth"]),
            for_="M. Halvorsen",
            contact="m@example.invalid",
            **extra,
        ),
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]


def test_a_held_berth_is_listed_with_the_day_it_runs_out(cli_yard: dict[str, object]) -> None:
    payload = _hold(cli_yard, days=7)
    assert payload["holder"] == "M. Halvorsen"
    listed = invoke_json(["berth", "hold", "list"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert listed["count"] == 1
    assert listed["holds"][0]["until"] == payload["until"]


def test_a_held_berth_is_not_offered_to_anybody_else(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _hold(cli_yard, days=7)
    payload = invoke_json(
        ["berth", "free", "--from", "2026-12-30", "--to", "2027-01-02"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert [row["berth"] for row in payload["berths"]] == ["A2"]


def test_two_holds_cannot_cover_the_same_days(cli_yard: dict[str, object]) -> None:
    _hold(cli_yard, days=7)
    code, out, err = invoke_streams(
        flags("berth hold add", str(cli_yard["berth"]), for_="R. Okafor", days=3),
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert code != 0
    assert "already spoken for" in out + err


def test_a_released_berth_comes_free_the_same_day(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    payload = invoke_json(["berth", "hold", "release", held["id"]], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["released_on"] is not None
    listed = invoke_json(["berth", "hold", "list"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert listed["count"] == 0


def test_a_hold_that_has_run_out_stops_blocking(cli_yard: dict[str, object]) -> None:
    _hold(cli_yard, days=2, on="2026-12-01")
    listed = invoke_json(["berth", "hold", "list"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert listed["count"] == 0
    payload = invoke_json(
        ["berth", "free", "--from", "2026-12-02", "--to", "2026-12-03"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["berths"]


def test_a_hold_can_be_kept_a_few_more_days(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    payload = invoke_json(
        ["berth", "hold", "extend", held["id"], "--to", "2027-01-20"], db=cli_yard["db"]
    )[1]  # type: ignore[arg-type]
    assert payload["until"] == "2027-01-20"
    assert payload["holder"] == "M. Halvorsen"


def test_an_extension_that_shortens_the_hold_is_refused(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    code, out, err = invoke_streams(
        ["berth", "hold", "extend", held["id"], "--to", "2026-12-29"], db=cli_yard["db"]
    )  # type: ignore[arg-type]
    assert code != 0
    assert "move the last day out" in out + err


def test_a_released_hold_cannot_be_extended(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    ok(["berth", "hold", "release", held["id"]], db=cli_yard["db"])  # type: ignore[arg-type]
    code, out, err = invoke_streams(
        ["berth", "hold", "extend", held["id"], "--to", "2027-01-20"], db=cli_yard["db"]
    )  # type: ignore[arg-type]
    assert code != 0
    assert "already been released" in out + err


def test_one_hold_says_how_many_days_are_left(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    payload = invoke_json(["berth", "hold", "show", held["id"]], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["holder"] == "M. Halvorsen"
    assert payload["days_left"] == 7
    assert payload["state"] == "7 day(s) left"


def test_a_released_hold_says_so(cli_yard: dict[str, object]) -> None:
    held = _hold(cli_yard, days=7)
    ok(["berth", "hold", "release", held["id"]], db=cli_yard["db"])  # type: ignore[arg-type]
    payload = invoke_json(["berth", "hold", "show", held["id"]], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["state"] == "released"
    assert payload["released_on"] is not None


def test_a_hold_becomes_the_booking_it_was_keeping(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    held = _hold(cli_yard, days=4)
    payload = invoke_json(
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
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["berth_code"] == "A1"
    assert payload["nights"] == 4
    assert payload["stay"]["arrival"] == held["from"]
    assert payload["stay"]["departure"] == held["until"]
    assert payload["hold"]["released_on"] is not None
    listed = invoke_json(["berth", "hold", "list"], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 0


def test_the_booked_days_are_no_longer_free(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    held = _hold(cli_yard, days=4)
    invoke_json(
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
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["stay", "list"], db=db)[1]  # type: ignore[arg-type]
    assert len(payload["stays"]) == 1
    assert payload["stays"][0]["status"] == "planned"


def test_a_hold_already_let_go_cannot_be_booked(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    held = _hold(cli_yard, days=4)
    ok(["berth", "hold", "release", str(held["id"])], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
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
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already let go" in error


def test_a_hold_that_ran_out_cannot_be_booked(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    held = _hold(cli_yard, days=2, on="2026-12-01")
    status, _, error = invoke_streams(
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
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "has run out" in error
