"""Transient stay billing: minimum nights, extras, power and late departure."""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.domain.pricing.power import bill_power
from sliphaven.domain.pricing.stays import bill_stay, late_departure_days
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import ChargeKind, RateUnit
from tests import builders

THREE_NIGHTS = DateRange(date(2026, 5, 1), date(2026, 5, 4))


def test_three_nights_at_the_nightly_rate_plus_water() -> None:
    lines = bill_stay(builders.stay(period=THREE_NIGHTS), builders.plan(), builders.berth())
    assert [line.kind for line in lines] == [ChargeKind.BERTH, ChargeKind.WATER]
    assert lines[0].amount == Money.parse("225.00")
    assert lines[1].amount == Money.parse("9.00")


def test_a_minimum_stay_is_charged_even_when_the_boat_leaves_early() -> None:
    plan = builders.plan(min_nights=3)
    stay = builders.stay(period=DateRange(date(2026, 5, 1), date(2026, 5, 2)))
    lines = bill_stay(stay, plan, builders.berth())
    assert lines[0].amount == Money.parse("225.00")
    assert "minimum stay 3" in lines[0].description


def test_liveaboard_adds_a_nightly_surcharge() -> None:
    lines = bill_stay(
        builders.stay(period=THREE_NIGHTS, liveaboard=True), builders.plan(), builders.berth()
    )
    liveaboard = [line for line in lines if line.kind is ChargeKind.LIVEABOARD]
    assert liveaboard[0].amount == Money.parse("30.00")


def test_no_water_charge_when_the_berth_has_no_water() -> None:
    lines = bill_stay(
        builders.stay(period=THREE_NIGHTS), builders.plan(), builders.berth(has_water=False)
    )
    assert [line.kind for line in lines] == [ChargeKind.BERTH]


def test_metered_power_is_charged_per_block() -> None:
    power = bill_power(120_000, builders.tiers((100_000, 25), (None, 30)))
    lines = bill_stay(
        builders.stay(period=THREE_NIGHTS), builders.plan(), builders.berth(), power=power
    )
    power_lines = [line for line in lines if line.kind is ChargeKind.POWER]
    assert [line.quantity_milli for line in power_lines] == [100_000, 20_000]
    assert Money.sum(line.amount for line in power_lines) == Money(2500 + 600)


def test_late_departure_inside_the_grace_period_is_free() -> None:
    stay = builders.stay(period=THREE_NIGHTS, checked_out_on=date(2026, 5, 5))
    assert late_departure_days(stay, grace_days=1) == 0
    lines = bill_stay(
        stay,
        builders.plan(),
        builders.berth(),
        late_fee_per_day=Money.parse("50.00"),
        grace_days=1,
    )
    assert ChargeKind.LATE_DEPARTURE not in {line.kind for line in lines}


def test_late_departure_beyond_the_grace_period_is_charged_per_day() -> None:
    stay = builders.stay(period=THREE_NIGHTS, checked_out_on=date(2026, 5, 7))
    lines = bill_stay(
        stay,
        builders.plan(),
        builders.berth(),
        late_fee_per_day=Money.parse("50.00"),
        grace_days=1,
    )
    late = [line for line in lines if line.kind is ChargeKind.LATE_DEPARTURE]
    assert late[0].quantity_milli == 2000
    assert late[0].amount == Money.parse("100.00")


def test_a_monthly_plan_cannot_bill_a_stay() -> None:
    with pytest.raises(ValidationError):
        bill_stay(builders.stay(), builders.plan(unit=RateUnit.MONTH), builders.berth())


def test_a_stay_with_no_nights_is_refused() -> None:
    with pytest.raises(ValidationError):
        bill_stay(
            builders.stay(period=DateRange(date(2026, 5, 1), date(2026, 5, 1))),
            builders.plan(),
            builders.berth(),
        )


def test_a_stay_can_be_priced_before_it_is_booked(connection, clock, yard):
    """The counter quotes four nights without a stay row to hang the price on."""
    from sliphaven.domain.pricing.stays import quote_stay
    from sliphaven.store.repositories.berths import BerthRepository

    berth = BerthRepository(connection, clock).get(yard["berth"].id)
    lines = quote_stay(
        yard["nightly"],
        berth,
        DateRange(date(2026, 6, 1), date(2026, 6, 5)),
        liveaboard=True,
    )
    assert [line.kind for line in lines] == [
        ChargeKind.BERTH,
        ChargeKind.LIVEABOARD,
        ChargeKind.WATER,
    ]
    # 4 x 75.00 berth + 4 x 10.00 liveaboard + 4 x 3.00 water
    assert Money.sum(line.amount for line in lines) == Money.parse("352.00")
