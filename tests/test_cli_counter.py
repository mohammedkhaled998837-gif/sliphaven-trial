"""The counter's newer operations: quotes, extensions, no-shows and dock work."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.cli_runner import (
    database_path,
    flags,
    invoke_json,
    invoke_ok,
    invoke_streams,
    ok,
    status_of,
)
from tests.cli_yard import live_contract, short_stay_args


def test_a_stay_can_be_quoted_at_the_counter(cli_yard: dict[str, object], tmp_path: Path):
    tmp_path / "marina.db"
    payload = invoke_ok(
        flags(
            "stay quote",
            berth=cli_yard["berth"],
            plan="MED-NIGHT",
            arrival="2026-06-01",
            departure="2026-06-05",
        ),
        db=cli_yard,
    )
    assert payload["nights"] == 4
    assert payload["total_cents"] == 31200
    # A quote is not a booking: nothing was written.
    assert invoke_json(["stay", "list"], db=cli_yard)[1]["stays"] == []


def test_suspending_says_what_the_days_away_are_worth(cli_yard: dict[str, object], tmp_path: Path):
    tmp_path / "marina.db"
    contract = live_contract(database_path(cli_yard), cli_yard)
    payload = invoke_ok(
        flags(
            "contract suspend",
            contract,
            start="2026-07-01",
            end="2026-07-11",
            reason="Cruising",
        ),
        db=cli_yard,
    )
    # Ten days of a 31-day month at 1240.00.
    assert payload["credit_cents"] == 40000


def test_the_free_list_answers_the_phone_with_a_fit_verdict(
    cli_yard: dict[str, object], tmp_path: Path
):
    tmp_path / "marina.db"
    payload = invoke_ok(
        flags("berth free", from_="2027-06-01", to="2027-06-05", loa="11.5", beam="3.6"),
        db=cli_yard,
    )
    assert payload["free"] == 2
    assert payload["fitting"] == 2
    # A boat too long for the small berth gets a reason, not a silent skip.
    payload = invoke_ok(
        flags("berth free", from_="2027-06-01", to="2027-06-05", loa="14", beam="4.5"),
        db=cli_yard,
    )
    assert payload["fitting"] == 1
    assert "too_long" in next(row for row in payload["berths"] if not row["fits"])["reason"]


def test_extending_a_stay_quotes_the_extra_nights(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay_id = invoke_json(["stay", "list"], db=cli_yard)[1]["stays"][0]["id"]
    payload = invoke_ok(
        flags("stay extend", stay_id, departure="2026-06-06", dry_run=True), db=cli_yard
    )
    assert payload["dry_run"] is True
    assert payload["nights"] == 2
    assert payload["total_cents"] > 0
    # The dry run must leave the booking alone.
    assert invoke_json(["stay", "list"], db=cli_yard)[1]["stays"][0]["departure"] == "2026-06-04"


def test_a_work_order_closes_the_berth_and_books_its_cost(cli_yard: dict[str, object]) -> None:
    order = invoke_ok(
        flags(
            "work add",
            "Replace the outer piling",
            berth=cli_yard["berth"],
            contractor="Dock Works",
            close_from="2026-06-10",
            close_to="2026-06-14",
        ),
        db=cli_yard,
    )
    assert order["closure"]
    # The berth is shut for the work, which the free list proves.
    free = invoke_ok(flags("berth free", from_="2026-06-11", to="2026-06-13"), db=cli_yard)
    berths = invoke_json(["berth", "list"], db=cli_yard)[1]["berths"]
    closed_code = next(row["code"] for row in berths if row["id"] == cli_yard["berth"])
    assert closed_code not in {row["berth"] for row in free["berths"]}
    closed = invoke_ok(
        flags("work done", order["id"], on="2026-06-13", cost="1450.00"), db=cli_yard
    )
    assert closed["cost_cents"] == 145000
    report = invoke_ok(flags("report maintenance", month="2026-06"), db=cli_yard)
    assert report["total_cents"] == 145000


def test_shortening_a_season_values_the_days_given_up(cli_yard: dict[str, object]) -> None:
    contract = live_contract(database_path(cli_yard), cli_yard)
    record = invoke_ok(
        flags("contract shorten", contract, end="2026-09-01", dry_run=True), db=cli_yard
    )
    assert record["dry_run"] is True
    assert record["credit_cents"] > 0
    assert record["end"] == "2026-11-01"


def test_a_no_show_charges_one_night_and_frees_the_berth(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay = invoke_ok(["stay", "list"], db=cli_yard)["stays"][0]["id"]
    record = invoke_ok(flags("stay", "no-show", stay, on="2026-06-01"), db=cli_yard)
    assert record["status"] == "cancelled"
    assert record["charged_cents"] > 0
    # The berth is back on the market for the nights the boat never used.
    free = invoke_ok(flags("berth free", from_="2026-06-01", to="2026-06-04"), db=cli_yard)
    assert free["free"] > 0
    assert status_of(flags("stay", "no-show", stay, on="2026-06-01"), db=cli_yard) == 1


def test_a_tariff_revision_starts_on_its_own_date(cli_yard: dict[str, object]) -> None:
    revised = invoke_ok(
        flags("plan", "revise", "MED-NIGHT", from_="2027-01-01", amount="95.00"), db=cli_yard
    )
    assert revised["amount_cents"] == 9500
    assert revised["effective_from"] == "2027-01-01"
    assert revised["still_on_the_old_rate"] >= 0


def test_a_stay_is_booked_by_name_and_code(cli_yard: dict[str, object]) -> None:
    """The counter knows the owner's name and the berth's code, not the ids."""
    booked = ok(
        flags(
            "stay create",
            owner="A. Fisher",
            vessel="US-1234",
            berth="A1",
            plan="MED-NIGHT",
            arrival="2026-06-01",
            departure="2026-06-04",
        ),
        db=cli_yard,
    )
    assert "booked" in booked


@pytest.mark.parametrize(
    ("option", "value", "expected"),
    [
        ("owner", "own_NOPE", "no owner with that id or name"),
        ("vessel", "ZZ-9", "no vessel with that id or registration"),
        ("berth", "Z9", "no berth with that id or code"),
        ("plan", "NOPE", "no rate plan with that id or code"),
    ],
)
def test_booking_an_unknown_reference_is_refused_by_name(
    cli_yard: dict[str, object], option: str, value: str, expected: str
) -> None:
    arguments = {"owner": "A. Fisher", "vessel": "US-1234", "berth": "A1", "plan": "MED-NIGHT"}
    arguments[option] = value
    status, _, errors = invoke_streams(
        flags("stay create", arrival="2026-06-01", departure="2026-06-04", **arguments),
        db=cli_yard,
    )
    assert status == 2
    assert expected in errors
    assert "Traceback" not in errors


def test_a_reading_can_name_its_berth_by_code(cli_yard: dict[str, object]) -> None:
    booked = ok(
        flags(
            "stay create",
            owner="A. Fisher",
            vessel="US-1234",
            berth="A1",
            plan="MED-NIGHT",
            arrival="2026-06-01",
            departure="2026-06-04",
        ),
        db=cli_yard,
    )
    stay = invoke_json(["stay", "list"], db=cli_yard)[1]["stays"][0]["id"]
    recorded = ok(
        flags("meter record", berth="A1", stay=stay, on="2026-06-02", kwh="40"), db=cli_yard
    )
    assert "40 kWh" in recorded
    assert "booked" in booked
    status, _, errors = invoke_streams(
        flags("meter record", berth="Z9", stay=stay, on="2026-06-02", kwh="40"), db=cli_yard
    )
    assert status == 2
    assert "no berth with that id or code" in errors
