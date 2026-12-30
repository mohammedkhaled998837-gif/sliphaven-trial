"""Seasonal contract billing: proration, suspensions and power on top."""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.domain.pricing.contracts import bill_contract_month, billable_days
from sliphaven.domain.pricing.power import bill_power
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import ChargeKind, RateUnit
from tests import builders, factories

MAY = month_bounds(2026, 5)


def monthly_plan(**kwargs: object):
    defaults = {"unit": RateUnit.MONTH, "amount": "1240.00"}
    defaults.update(kwargs)
    return builders.plan(**defaults)  # type: ignore[arg-type]


def test_a_full_month_bills_the_monthly_tariff_once() -> None:
    lines = bill_contract_month(builders.contract(), monthly_plan(), builders.berth(), MAY)
    assert len(lines) == 1
    assert lines[0].kind is ChargeKind.BERTH
    assert lines[0].amount == Money.parse("1240.00")
    assert "31 of 31 days" in lines[0].description


def test_a_contract_starting_mid_month_is_prorated_on_the_amount() -> None:
    contract = builders.contract(period=DateRange(date(2026, 5, 16), date(2026, 11, 1)))
    lines = bill_contract_month(contract, monthly_plan(), builders.berth(), MAY)
    assert lines[0].amount == Money.parse("640.00")  # 16 of 31 days of 1240.00
    assert "16 of 31 days" in lines[0].description


def test_proration_does_not_drift_over_a_season() -> None:
    contract = builders.contract(period=DateRange(date(2026, 5, 16), date(2026, 11, 1)))
    plan = monthly_plan()
    billed = Money.sum(
        bill_contract_month(contract, plan, builders.berth(), month_bounds(2026, month))[0].amount
        for month in range(5, 11)
    )
    # 16 of 31 days of May, then five full months: 640.00 + 5 x 1240.00.
    assert billed == Money.parse("6840.00")


def test_suspended_days_are_not_billed() -> None:
    lines = bill_contract_month(
        builders.contract(), monthly_plan(), builders.berth(), MAY, suspended_days=10
    )
    assert lines[0].amount == Money.parse("840.00")  # 21 of 31 days
    assert billable_days(builders.contract(), MAY, 31) == 0


def test_a_month_outside_the_contract_bills_nothing() -> None:
    contract = builders.contract(period=DateRange(date(2026, 5, 1), date(2026, 6, 1)))
    assert (
        bill_contract_month(contract, monthly_plan(), builders.berth(), month_bounds(2026, 7)) == []
    )


def test_metered_power_is_added_as_one_line_per_block() -> None:
    power = bill_power(150_000, builders.tiers((100_000, 25), (None, 30)))
    lines = bill_contract_month(
        builders.contract(), monthly_plan(), builders.berth(), MAY, power=power
    )
    assert [line.kind for line in lines] == [ChargeKind.BERTH, ChargeKind.POWER, ChargeKind.POWER]
    assert Money.sum(line.amount for line in lines[1:]) == Money(2500 + 1500)


def test_a_nightly_plan_cannot_bill_a_seasonal_contract() -> None:
    with pytest.raises(ValidationError):
        bill_contract_month(builders.contract(), builders.plan(), builders.berth(), MAY)


def test_negative_suspended_days_are_refused() -> None:
    with pytest.raises(ValidationError):
        billable_days(builders.contract(), MAY, -1)


def test_suspended_days_are_worth_a_share_of_the_month(connection, clock, yard):
    """Ten days away out of thirty-one at 1240.00 is the credit an owner is owed."""
    from sliphaven.domain.pricing.contracts import suspension_credit
    from sliphaven.periods import month_bounds

    contract = factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],
        berth=yard["berth"],
        plan=yard["monthly"],
    )
    july = month_bounds(2026, 7)
    assert suspension_credit(contract, yard["monthly"], july, 10) == Money.parse("400.00")
    assert suspension_credit(contract, yard["monthly"], july, 0).is_zero


def test_a_month_the_contract_does_not_cover_owes_no_credit(connection, clock, yard):
    from sliphaven.domain.pricing.contracts import suspension_credit
    from sliphaven.periods import month_bounds

    contract = factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],
        berth=yard["berth"],
        plan=yard["monthly"],
        period=DateRange(date(2026, 5, 1), date(2026, 6, 1)),
    )
    assert suspension_credit(contract, yard["monthly"], month_bounds(2026, 9), 5).is_zero
