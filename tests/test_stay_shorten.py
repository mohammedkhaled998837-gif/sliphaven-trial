"""A transient boat leaving sooner than it booked.

A guest who takes two nights instead of three should not be billed for the night they never used,
and the berth should be free from the morning they leave.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import short_stay_args


def _stay(cli_yard: dict[str, object], departure: str = "2026-06-04") -> str:
    """One booked stay on the yard's berth, leaving on the day given."""
    db = cli_yard["db"]
    args = short_stay_args(cli_yard)
    args["departure"] = departure
    ok(flags("stay create", **args), db=db)  # type: ignore[arg-type]
    return str(invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"])  # type: ignore[arg-type]


def test_a_stay_that_leaves_early_gives_a_night_back(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    stay = _stay(cli_yard)
    payload = invoke_json(["stay", "shorten", stay, "--to", "2026-06-03"], db=db)[1]  # type: ignore[arg-type]
    assert payload["nights"] == 1
    assert payload["credit_cents"] > 0
    assert payload["departure"] == "2026-06-03"
    assert payload["needs_credit_note"] is False


def test_a_dry_run_prices_the_night_without_moving_the_booking(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    stay = _stay(cli_yard)
    payload = invoke_json(
        ["stay", "shorten", stay, "--to", "2026-06-02", "--dry-run"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["nights"] == 2
    assert payload["dry_run"] is True
    listed = invoke_json(["stay", "list"], db=db)[1]["stays"][0]  # type: ignore[arg-type]
    assert listed["departure"] == "2026-06-04"


def test_a_stay_cannot_be_shortened_to_its_arrival_day(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    stay = _stay(cli_yard)
    code, out, err = invoke_streams(["stay", "shorten", stay, "--to", "2026-06-01"], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "at least one night" in out + err


def test_a_later_departure_is_not_a_shortening(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    stay = _stay(cli_yard)
    code, out, err = invoke_streams(["stay", "shorten", stay, "--to", "2026-06-08"], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "bring the departure forward" in out + err


def test_the_berth_is_free_again_from_the_morning_the_boat_leaves(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    stay = _stay(cli_yard)
    ok(["stay", "shorten", stay, "--to", "2026-06-02"], db=db)  # type: ignore[arg-type]
    view = invoke_json(
        ["berth", "show", str(cli_yard["berth"]), "--on", "2026-06-02"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert view["stay"] is None
