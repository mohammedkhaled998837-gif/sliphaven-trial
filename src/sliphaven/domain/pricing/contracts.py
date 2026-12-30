"""Seasonal contracts are billed monthly, prorated for the days they cover.

Proration is computed on the amount, not on a daily rate: dividing the monthly
tariff by the days in the month and multiplying back drifts by cents, and over
a season those cents turn into a statement that does not add up.
"""

from __future__ import annotations

from decimal import Decimal

from sliphaven.domain.pricing.power import PowerBill
from sliphaven.domain.pricing.water import bill_water
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Berth, Contract, RatePlan
from sliphaven.spec.enums import ChargeKind, RateUnit


def billable_days(contract: Contract, month: DateRange, suspended_days: int) -> int:
    overlap = contract.period.intersection(month)
    if overlap is None:
        return 0
    if suspended_days < 0:
        raise ValidationError("suspended days cannot be negative", given=suspended_days)
    return max(0, overlap.days - suspended_days)


def suspension_credit(
    contract: Contract, plan: RatePlan, month: DateRange, suspended_days: int
) -> Money:
    """What the days a boat was away are worth at the month's rate.

    A suspension that lands before the month is billed needs nothing: the invoice
    is raised for the days the boat was there. One that lands after the invoice
    was issued is money the owner is owed back, and this is what the credit note
    should be for.
    """
    if plan.unit is not RateUnit.MONTH:
        raise ValidationError(
            "a seasonal contract needs a monthly rate plan",
            plan=plan.code,
            unit=plan.unit.value,
        )
    overlap = contract.period.intersection(month)
    if overlap is None:
        return Money.zero()
    away = min(suspended_days, overlap.days)
    if away <= 0:
        return Money.zero()
    return plan.amount.scale(Decimal(away) / Decimal(month.days))


def berth_amount(monthly: Money, days: int, month: DateRange) -> Money:
    """Prorate the monthly amount once, including when correcting an issued bill."""
    return monthly.scale(Decimal(days) / Decimal(month.days))


def bill_contract_month(
    contract: Contract,
    plan: RatePlan,
    berth: Berth,
    month: DateRange,
    *,
    suspended_days: int = 0,
    power: PowerBill | None = None,
    water_litres: int = 0,
) -> list[ChargeLine]:
    """The charges one contract owes for one calendar month."""
    if plan.unit is not RateUnit.MONTH:
        raise ValidationError(
            "a seasonal contract needs a monthly rate plan",
            plan=plan.code,
            unit=plan.unit.value,
        )
    days = billable_days(contract, month, suspended_days)
    if days == 0:
        return []
    amount = berth_amount(plan.amount, days, month)
    if amount.is_zero:
        return []
    lines = [
        ChargeLine(
            kind=ChargeKind.BERTH,
            description=(
                f"Seasonal berth {berth.code}, {month.start:%B %Y}: {days} of {month.days} days"
            ),
            quantity_milli=days * 1000,
            unit_amount=plan.amount,
            stated_amount=amount,
        )
    ]
    lines.extend(_power_lines(power))
    lines.extend(_water_lines(plan, water_litres))
    return lines


def _water_lines(plan: RatePlan, litres: int) -> list[ChargeLine]:
    """Metered water, when the plan prices it and the meter saw any."""
    if litres <= 0 or plan.water_cents_per_m3 <= 0:
        return []
    amount = bill_water(litres, plan.water_cents_per_m3)
    if amount.is_zero:
        return []
    cubic_metres = Decimal(litres) / Decimal(1000)
    return [
        ChargeLine(
            kind=ChargeKind.WATER,
            description=(
                f"Metered water: {cubic_metres.normalize():f} m3 "
                f"at {Money(plan.water_cents_per_m3)} per m3"
            ),
            quantity_milli=litres,
            unit_amount=Money(plan.water_cents_per_m3),
        )
    ]


def _power_lines(power: PowerBill | None) -> list[ChargeLine]:
    if power is None or power.is_empty:
        return []
    lines = []
    for slice_ in power.slices:
        kwh = Decimal(slice_.kwh_milli) / Decimal(1000)
        lines.append(
            ChargeLine(
                kind=ChargeKind.POWER,
                description=(
                    f"Metered power block {slice_.ordinal}: {kwh.normalize():f} kWh "
                    f"at {Money(slice_.cents_per_kwh)} per kWh"
                ),
                quantity_milli=slice_.kwh_milli,
                unit_amount=Money(slice_.cents_per_kwh),
            )
        )
    return lines


def prorated_credit(plan: RatePlan, window: DateRange) -> Money:
    """What a run of days is worth at the month's rate, month by month.

    A season is billed one calendar month at a time, so days that fall away are
    valued against the month they fall in: two days of a 30-day month are worth
    two thirtieths of that month's rate, not two 365ths of the season.
    """
    if plan.unit is not RateUnit.MONTH:
        raise ValidationError(
            "a seasonal contract needs a monthly rate plan",
            plan=plan.code,
            unit=plan.unit.value,
        )
    if window.days < 1:
        return Money.zero()
    total = Money.zero()
    cursor = window.start
    while cursor < window.end:
        month = month_bounds(cursor.year, cursor.month)
        overlap = window.intersection(month)
        if overlap is not None and overlap.days > 0:
            total = total + plan.amount.scale(Decimal(overlap.days) / Decimal(month.days))
        cursor = month.end
    return total
