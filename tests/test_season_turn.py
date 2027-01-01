"""The week a season turns, counted rather than listed.

Two seasons meet on one day. The turn sheet exists so the office sees the contracts ending, the
money that goes back with them, the agreements that start and the meters that have not been read
before it plans the week, instead of opening four reports in the order it remembers.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from sliphaven.domain.reports.season_turn import build_season_turn, turn_window
from sliphaven.periods import DateRange
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    from sliphaven.spec.enums import RateUnit

    return factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )


def _contract_ending(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    ends: date,
    deposit: str = "250.00",
) -> object:
    from sliphaven.money import Money

    return factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(ends - timedelta(days=180), ends),
        deposit=Money.parse(deposit),
    )


def test_the_turn_is_the_start_of_the_next_season(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_season_turn(connection, clock, on=date(2026, 10, 15))
    assert found.turn_on == date(2026, 11, 1)
    assert found.days_to_turn == 17
    assert turn_window(date(2026, 10, 15)).start == date(2026, 11, 1)


def test_a_contract_ending_before_the_turn_is_counted(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _contract_ending(connection, clock, yard, ends=date(2026, 10, 25))
    found = build_season_turn(connection, clock, on=date(2026, 10, 15))
    assert found.contracts_ending == 1
    assert found.undrafted == 1
    assert found.renewals_drafted == 0


def test_a_contract_running_past_the_turn_is_not_ending(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _contract_ending(connection, clock, yard, ends=date(2027, 5, 1))
    found = build_season_turn(connection, clock, on=date(2026, 10, 15))
    assert found.contracts_ending == 0


def test_a_deposit_held_for_an_ended_contract_is_coming_back(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.deposits import take_deposit
    from sliphaven.money import Money

    contract = _contract_ending(connection, clock, yard, ends=date(2026, 10, 25))
    take_deposit(
        connection,
        clock,
        contract.id,  # type: ignore[attr-defined]
        Money.parse("250.00"),
        moved_on=date(2026, 5, 1),
        actor="ops",
    )
    found = build_season_turn(connection, clock, on=date(2026, 10, 15))
    assert found.deposits_to_return == Money.parse("250.00")
    assert found.deposits_held_for == 1


def test_a_contract_with_no_reading_is_flagged_only_after_it_starts(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _contract_ending(connection, clock, yard, ends=date(2027, 5, 1))
    found = build_season_turn(connection, clock, on=date(2026, 10, 15))
    # The 180-day contract starts on November 2, after the October desk day.
    assert found.meters_unread == 0
    assert build_season_turn(connection, clock, on=date(2026, 11, 3)).meters_unread == 1


def test_the_command_reads_the_turn_sheet(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "season-turn"], db=cli_yard["db"])[1]
    assert payload["turn_on"] > payload["on"]
    assert (
        payload["days_to_turn"]
        == (date.fromisoformat(payload["turn_on"]) - date.fromisoformat(payload["on"])).days
    )
    assert payload["renewals_to_draft"] == (
        payload["contracts_ending"] - payload["renewals_drafted"]
    )
