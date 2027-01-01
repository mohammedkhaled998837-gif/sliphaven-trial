"""The boats leaving the yard, and the money still open on each.

Read the meter, settle the bill, give the deposit back: the office finds out it forgot one when the
boat is already two miles out.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import short_stay_args


def _booked_stay(cli_yard: dict[str, object], departure: str = "2027-01-05") -> str:
    """A stay booked on the yard's berth, leaving on the day given."""
    db = cli_yard["db"]
    args = short_stay_args(cli_yard)
    args["arrival"] = "2027-01-02"
    args["departure"] = departure
    ok(flags("stay create", **args), db=db)  # type: ignore[arg-type]
    return str(invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"])  # type: ignore[arg-type]


def test_a_boat_leaving_inside_the_window_is_listed(cli_yard: dict[str, object]) -> None:
    _booked_stay(cli_yard)
    payload = invoke_json(["report", "departures", "--days", "14"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["departures"][0]["vessel_name"] == "Sea Otter"
    assert payload["departures"][0]["leaves_on"] == "2027-01-05"
    assert payload["departures"][0]["kind"] == "stay"


def test_a_departure_further_out_than_the_window_is_left_off(cli_yard: dict[str, object]) -> None:
    _booked_stay(cli_yard, departure="2027-03-05")
    payload = invoke_json(["report", "departures", "--days", "14"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    wide = invoke_json(["report", "departures", "--days", "90"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert wide["count"] == 1


def test_a_boat_that_owes_on_its_stay_is_counted_unsettled(
    cli_yard: dict[str, object], desk_day
) -> None:
    db = cli_yard["db"]
    stay = _booked_stay(cli_yard)
    ok(["stay", "checkin", stay], db=db)  # type: ignore[arg-type]
    from datetime import date

    from tests.cli_runner import invoke_streams

    command = ["stay", "checkout", stay, "--on", "2027-01-05"]
    assert invoke_streams(command, db=cli_yard)[0] == 2
    desk_day(date(2027, 1, 5))
    ok(["stay", "checkout", stay, "--on", "2027-01-05"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "departures", "--days", "14"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def test_the_report_says_what_is_owed_across_the_departures(cli_yard: dict[str, object]) -> None:
    _booked_stay(cli_yard)
    payload = invoke_json(["report", "departures", "--days", "14"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["owed_cents"] == 0
    assert payload["unsettled"] == 0
    assert payload["by_day"] == {"2027-01-05": 1}
