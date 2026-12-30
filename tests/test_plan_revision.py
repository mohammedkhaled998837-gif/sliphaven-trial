"""Raising a tariff: a new version that starts on a date, never an edit."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.pricing.revision import revise_plan
from sliphaven.errors import ConflictError, RuleViolation
from sliphaven.money import Money
from tests import factories


@pytest.fixture()
def tariff(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(connection, clock, plan_amount="180.00")
    return connection, clock, stack


def test_a_revision_is_a_new_plan_that_starts_later(tariff):
    connection, clock, ids = tariff
    record = revise_plan(
        connection,
        clock,
        ids["plan"].code,
        effective_from=date(2027, 1, 1),
        actor="ops",
        amount=Money(195_00),
    )
    assert record.plan.amount.cents == 195_00
    assert record.plan.effective_from == date(2027, 1, 1)
    assert record.plan.code == f"{ids['plan'].code}-2027"
    # The tariff it replaces is untouched, so past invoices still add up.
    assert record.previous.amount.cents == 180_00


def test_the_revision_keeps_the_parts_nobody_asked_to_change(tariff):
    connection, clock, ids = tariff
    record = revise_plan(
        connection,
        clock,
        ids["plan"].code,
        effective_from=date(2027, 1, 1),
        actor="ops",
        min_nights=3,
    )
    assert record.plan.amount.cents == ids["plan"].amount.cents
    assert record.plan.min_nights == 3
    assert record.plan.berth_class is ids["plan"].berth_class


def test_a_revision_says_how_many_contracts_stay_on_the_old_rate(tariff):
    connection, clock, ids = tariff
    factories.make_yard_contract(connection, clock, ids)
    record = revise_plan(
        connection, clock, ids["plan"].code, effective_from=date(2027, 1, 1), actor="ops"
    )
    assert record.still_on_the_old_rate == 1


def test_a_revision_cannot_start_before_the_tariff_it_replaces(tariff):
    connection, clock, ids = tariff
    with pytest.raises(RuleViolation, match="start after"):
        revise_plan(
            connection, clock, ids["plan"].code, effective_from=date(2026, 1, 1), actor="ops"
        )


def test_a_revision_needs_a_code_nobody_uses(tariff):
    connection, clock, ids = tariff
    with pytest.raises(ConflictError, match="already exists"):
        revise_plan(
            connection,
            clock,
            ids["plan"].code,
            effective_from=date(2027, 1, 1),
            actor="ops",
            new_code=ids["plan"].code,
        )
