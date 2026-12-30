"""Extending a stay: the berth has to stay free and the extra nights get priced."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.extension import extend_stay
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from sliphaven.store.repositories.stays import StayRepository
from tests import factories


@pytest.fixture()
def booked(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(
        connection,
        clock,
        berth_class=BerthClass.SMALL,
        loa_mm=9000,
        beam_mm=3500,
        plan_code="NIGHT",
        plan_amount="90.00",
        min_nights=2,
    )
    berth, owner, vessel, plan = stack["berth"], stack["owner"], stack["vessel"], stack["plan"]
    stay = StayRepository(connection, clock).create(
        owner_id=owner.id,
        vessel_id=vessel.id,
        berth_id=berth.id,
        period=DateRange(date(2026, 7, 1), date(2026, 7, 3)),
        rate_plan_id=plan.id,
        liveaboard=False,
        actor="ops",
    )
    return (
        connection,
        clock,
        {"stay": stay, "berth": berth, "owner": owner, "vessel": vessel, "plan": plan},
    )


def test_extra_nights_are_priced_at_the_booked_plan(booked):
    connection, clock, yard = booked
    record = extend_stay(connection, clock, yard["stay"].id, date(2026, 7, 6), actor="ops")
    assert record.nights == 3
    assert record.stay.period.end == date(2026, 7, 6)
    # Three nights at 90.00 plus the plan's 3.00 a night for water and shore services.
    assert record.total.cents == 3 * 9000 + 3 * 300
    assert record.extension == DateRange(date(2026, 7, 3), date(2026, 7, 6))


def test_the_minimum_stay_is_not_charged_twice(booked):
    connection, clock, yard = booked
    # Two nights booked against a two-night minimum: the third night is one night.
    record = extend_stay(connection, clock, yard["stay"].id, date(2026, 7, 4), actor="ops")
    assert record.nights == 1
    assert record.total.cents == 9000 + 300


def test_a_dry_run_quotes_without_moving_the_departure(booked):
    connection, clock, yard = booked
    record = extend_stay(
        connection, clock, yard["stay"].id, date(2026, 7, 5), actor="ops", dry_run=True
    )
    assert record.nights == 2
    assert record.stay.period.end == date(2026, 7, 3)
    assert StayRepository(connection, clock).get(yard["stay"].id).period.end == date(2026, 7, 3)


def test_a_berth_taken_for_the_extra_nights_refuses_the_extension(booked):
    connection, clock, yard = booked
    other = factories.make_owner(connection, clock, name="Second Owner")
    other_vessel = factories.make_vessel(
        connection, clock, other, registration="US-9999", loa_mm=8000, beam_mm=3000
    )
    StayRepository(connection, clock).create(
        owner_id=other.id,
        vessel_id=other_vessel.id,
        berth_id=yard["berth"].id,
        period=DateRange(date(2026, 7, 4), date(2026, 7, 8)),
        rate_plan_id=yard["plan"].id,
        liveaboard=False,
        actor="ops",
    )
    with pytest.raises(RuleViolation, match="taken"):
        extend_stay(connection, clock, yard["stay"].id, date(2026, 7, 6), actor="ops")


def test_an_earlier_departure_is_not_an_extension(booked):
    connection, clock, yard = booked
    with pytest.raises(ValidationError, match="later"):
        extend_stay(connection, clock, yard["stay"].id, date(2026, 7, 2), actor="ops")
