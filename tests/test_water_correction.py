"""A water reading that was keyed wrong, corrected the same way a power reading is.

Water is the same problem as power with a different meter: the figure is the only source of metered
water, a wrong one bills for water nobody used, and the correction keeps the row, its day and its
reason.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.errors import ConflictError
from sliphaven.store.repositories.water import WaterReadingRepository
from tests.cli_runner import invoke_json, invoke_streams, ok


def _stay_and_reading(cli_yard: dict[str, object], litres: int = 900) -> tuple[str, str]:
    """A short stay with one water reading on it; returns the stay and the reading id."""
    db = cli_yard["db"]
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
            "2026-06-01",
            "--departure",
            "2026-06-04",
        ],
        db=db,  # type: ignore[arg-type]
    )
    stay = str(invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"])  # type: ignore[arg-type]
    ok(
        [
            "water",
            "record",
            "--berth",
            str(cli_yard["berth"]),
            "--stay",
            stay,
            "--on",
            "2026-06-03",
            "--litres",
            str(litres),
        ],
        db=db,  # type: ignore[arg-type]
    )
    reading = str(
        invoke_json(["water", "list", "--stay", stay], db=db)[1]["readings"][0]["id"]  # type: ignore[arg-type]
    )
    return stay, reading


def test_a_keyed_wrong_water_reading_is_corrected_in_place(cli_yard: dict[str, object]) -> None:
    stay, reading = _stay_and_reading(cli_yard)
    payload = invoke_json(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["was_litres"] == 900
    assert payload["now_litres"] == 600
    assert payload["difference_litres"] == -300
    listed = invoke_json(["water", "list", "--stay", stay], db=cli_yard["db"])[1]
    assert listed["readings"][0]["litres"] == 600


def test_a_water_correction_needs_a_reason(cli_yard: dict[str, object]) -> None:
    _stay, reading = _stay_and_reading(cli_yard)
    status, _out, errors = invoke_streams(
        ["water", "correct", reading, "--litres", "600", "--reason", "no"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "reason" in errors


def test_water_can_be_corrected_twice(cli_yard: dict[str, object]) -> None:
    _stay, reading = _stay_and_reading(cli_yard)
    ok(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    status, payload = invoke_json(
        ["water", "correct", reading, "--litres", "500", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 0
    assert payload["was_litres"] == 600
    assert payload["now_litres"] == 500
    assert payload["difference_litres"] == -100


def test_a_correction_between_two_readings_has_to_keep_the_meter_counting_up(
    connection: sqlite3.Connection, clock: FixedClock, plain_yard
) -> None:
    from tests.factories import make_yard_contract

    _connection, _clock, yard = plain_yard
    contract = make_yard_contract(connection, clock, yard)
    readings = WaterReadingRepository(connection, clock)
    first = readings.record(
        berth_id=yard["berth"].id,
        read_on=date(2026, 5, 5),
        litres=500,
        contract_id=contract.id,
        actor="ops",
    )
    readings.record(
        berth_id=yard["berth"].id,
        read_on=date(2026, 5, 20),
        litres=800,
        contract_id=contract.id,
        actor="ops",
    )
    with pytest.raises(ConflictError):
        readings.correct(
            first.id,
            litres=900,
            reason="a digit was keyed out",
            on=clock.today(),
            actor="ops",
        )


def test_the_water_report_lists_a_correction_in_litres(cli_yard: dict[str, object]) -> None:
    _stay, reading = _stay_and_reading(cli_yard)
    ok(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "water-corrections", "--month", "2026-12"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    row = payload["readings"][0]
    assert row["was"] == 900
    assert row["now"] == 600
    assert row["difference"] == -300
    assert payload["unit"] == "litres"
    assert payload["moved"] == -300


def test_the_water_sheet_is_written_for_the_month(cli_yard: dict[str, object], tmp_path) -> None:
    _stay, reading = _stay_and_reading(cli_yard)
    ok(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    out = tmp_path / "water.csv"
    payload = invoke_json(
        ["export", "water-corrections", "--month", "2026-12", "--out", str(out)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == 1
    assert payload["moved_litres"] == -300
    assert "was_litres" in out.read_text().splitlines()[0]


def test_the_water_list_says_a_row_was_corrected(cli_yard: dict[str, object]) -> None:
    """A corrected figure is not what the meter showed, so the list says so on the row."""
    stay, reading = _stay_and_reading(cli_yard)
    ok(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    listed = invoke_json(["water", "list", "--stay", stay], db=cli_yard["db"])[1]
    row = listed["readings"][0]
    assert row["litres"] == 600
    assert row["corrected_on"]
    assert row["previous_litres"] == 900


def test_the_history_of_a_water_reading_shows_who_changed_it(cli_yard: dict[str, object]) -> None:
    _stay, reading = _stay_and_reading(cli_yard)
    ok(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(["water", "history", reading], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    actions = [event["action"] for event in payload["events"]]
    assert actions == ["water.record", "water.correct"]
    assert payload["litres"] == 600
    assert "keyed out" in payload["events"][1]["detail"]


def test_the_rate_says_how_often_readings_were_corrected(cli_yard: dict[str, object]) -> None:
    _stay, reading = _stay_and_reading(cli_yard)
    ok(
        ["water", "correct", reading, "--litres", "600", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "correction-rate", "--months", "2"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert len(payload["months"]) == 2
    this_month = payload["months"][-1]
    assert this_month["month"] == "2026-12"
    assert this_month["water"]["corrected"] == 1
    assert this_month["power"]["corrected"] == 0
