"""Deposits held past the season they were taken for.

A deposit is the owner's money. Holding it past the berth's end is how an office ends up
owing money it has already spent, so the report has one job: name the ones that have been
held too long, and how long.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.deposits import refund_deposit, take_deposit
from sliphaven.domain.reports.deposits import deposits_held, deposits_kept_too_long
from sliphaven.money import Money
from sliphaven.periods import DateRange
from tests import factories
from tests.cli_runner import invoke_json, ok


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        deposit=Money.parse("500.00"),
    )
    take_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("500.00"),
        moved_on=date(2026, 5, 1),
        actor="ops",
    )
    return connection, clock, contract


def test_a_held_deposit_carries_the_day_the_berth_ended(yard) -> None:
    connection, _clock, _contract = yard
    rows = deposits_held(connection)
    assert len(rows) == 1
    assert rows[0].ended_on == date(2026, 11, 1)
    assert rows[0].held == Money.parse("500.00")


def test_inside_the_grace_period_it_is_not_a_problem_yet(yard) -> None:
    connection, _clock, _contract = yard
    assert deposits_kept_too_long(connection, on=date(2026, 11, 15), grace_days=30) == []


def test_past_the_grace_period_it_is_named(yard) -> None:
    connection, _clock, _contract = yard
    rows = deposits_kept_too_long(connection, on=date(2027, 1, 15), grace_days=30)
    assert len(rows) == 1
    assert rows[0].days_held_past_the_end(date(2027, 1, 15)) == 75


def test_a_refunded_deposit_drops_off_the_list(yard) -> None:
    connection, clock, contract = yard
    refund_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("500.00"),
        moved_on=date(2026, 11, 2),
        actor="ops",
    )
    assert deposits_kept_too_long(connection, on=date(2027, 1, 15), grace_days=30) == []


def test_the_command_names_what_is_held_and_for_how_long(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "deposits-due", "--on", "2030-01-01"], db=db)[1]
    assert payload["grace_days"] == 30
    assert isinstance(payload["deposits"], list)
    assert payload["total_held_cents"] == sum(row["held_cents"] for row in payload["deposits"])
    body = ok(["report", "deposits-due", "--on", "2030-01-01"], db=db)
    assert "deposit(s)" in body
