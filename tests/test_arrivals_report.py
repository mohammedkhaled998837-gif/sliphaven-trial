"""Who is due in over the next few days, and whether the gate can let them in.

A boat arriving without cover in date is a conversation at the gate with the owner already on the
pontoon, and the office can see it coming from a week out.
"""

from __future__ import annotations

from datetime import date, timedelta

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import short_stay_args


def _arriving(cli_yard: dict[str, object], arrival: str = "2027-01-03") -> str:
    """A stay booked on the yard's berth, arriving on the day given."""
    db = cli_yard["db"]
    args = short_stay_args(cli_yard)
    args["arrival"] = arrival
    args["departure"] = (date.fromisoformat(arrival) + timedelta(days=3)).isoformat()
    ok(flags("stay create", **args), db=db)  # type: ignore[arg-type]
    return str(invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"])  # type: ignore[arg-type]


def test_a_boat_due_in_is_listed_with_its_berth(cli_yard: dict[str, object]) -> None:
    _arriving(cli_yard)
    payload = invoke_json(["report", "arrivals", "--days", "14"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["arrivals"][0]["vessel_name"] == "Sea Otter"
    assert payload["arrivals"][0]["berth_code"] == "A1"


def test_a_boat_without_insurance_is_flagged_for_the_gate(cli_yard: dict[str, object]) -> None:
    _arriving(cli_yard)
    payload = invoke_json(["report", "arrivals"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["uncovered"] == 1
    assert payload["arrivals"][0]["insured_until"] is None
    assert payload["arrivals"][0]["has_cover"] is False


def test_a_paper_that_covers_the_arrival_day_clears_it(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _arriving(cli_yard)
    ok(
        [
            "vessel",
            "document",
            "record",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-06-30",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "arrivals"], db=db)[1]  # type: ignore[arg-type]
    assert payload["uncovered"] == 0
    assert payload["arrivals"][0]["has_cover"] is True


def test_cover_that_runs_out_before_the_arrival_does_not_clear_it(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _arriving(cli_yard, arrival="2027-02-10")
    ok(
        [
            "vessel",
            "document",
            "record",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-01-31",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "arrivals", "--days", "60"], db=db)[1]  # type: ignore[arg-type]
    assert payload["uncovered"] == 1
    assert payload["by_day"] == {"2027-02-10": 1}
