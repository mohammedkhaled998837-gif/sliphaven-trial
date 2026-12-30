"""Ending a season early: the days given up are valued month by month."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.pricing.contracts import prorated_credit
from sliphaven.domain.termination import shorten_contract
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import ContractStatus
from sliphaven.store.repositories.contracts import ContractRepository
from tests import factories


@pytest.fixture()
def season(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(
        connection,
        clock,
        plan_code="SEASON",
        plan_unit=factories.RateUnit.MONTH,
        plan_amount="900.00",
    )
    owner, vessel, berth, plan = (
        stack["owner"],
        stack["vessel"],
        stack["berth"],
        stack["plan"],
    )
    contract = factories.make_contract(
        connection,
        clock,
        owner=owner,
        vessel=vessel,
        berth=berth,
        plan=plan,
        deposit=Money(250_00),
    )
    return connection, clock, {"contract": contract, "plan": plan}


def test_a_window_across_two_months_is_valued_in_each(season):
    _, _, ids = season
    # One day of July and one of August, each a 31-day month at 900.00 a month,
    # so each day is 90000/31 rounded down: 2903 twice.
    credit = prorated_credit(ids["plan"], DateRange(date(2026, 7, 31), date(2026, 8, 2)))
    assert credit.cents == 2903 + 2903


def test_shortening_moves_the_end_and_values_the_days(season):
    connection, clock, ids = season
    record = shorten_contract(connection, clock, ids["contract"].id, date(2026, 9, 1), actor="ops")
    assert record.contract.period.end == date(2026, 9, 1)
    assert record.removed == DateRange(date(2026, 9, 1), date(2026, 11, 1))
    # September and October at 900 a month, both full months.
    assert record.credit.cents == 180_000
    assert not record.needs_credit_note


def test_a_dry_run_values_without_moving_the_end(season):
    connection, clock, ids = season
    record = shorten_contract(
        connection, clock, ids["contract"].id, date(2026, 9, 1), actor="ops", dry_run=True
    )
    assert record.credit.cents == 180_000
    assert record.contract.period.end == date(2026, 11, 1)
    assert ContractRepository(connection, clock).get(ids["contract"].id).period.end == date(
        2026, 11, 1
    )


def test_a_later_end_is_not_a_shortening(season):
    connection, clock, ids = season
    with pytest.raises(ValidationError, match="bring the end forward"):
        shorten_contract(connection, clock, ids["contract"].id, date(2027, 1, 1), actor="ops")


def test_a_contract_cannot_be_shortened_away_to_nothing(season):
    connection, clock, ids = season
    with pytest.raises(ValidationError, match="at least one day"):
        shorten_contract(connection, clock, ids["contract"].id, date(2026, 5, 1), actor="ops")


def test_an_ended_contract_cannot_be_shortened(season):
    connection, clock, ids = season
    ContractRepository(connection, clock).set_status(
        ids["contract"].id, ContractStatus.TERMINATED, actor="ops"
    )
    with pytest.raises(RuleViolation, match="has ended"):
        shorten_contract(connection, clock, ids["contract"].id, date(2026, 9, 1), actor="ops")
