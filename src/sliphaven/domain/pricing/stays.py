"""Transient stays are billed by the night, with the plan's extras on top.

A stay that leaves after its booked departure pays a late-departure charge for
each day beyond the marina's grace period. The charge comes from the marina's
own setting, not from the tariff, because it is a penalty rather than a rate.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sliphaven.domain.pricing.power import PowerBill
from sliphaven.domain.pricing.water import bill_water
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Berth, RatePlan, Stay
from sliphaven.spec.enums import ChargeKind, RateUnit


def late_departure_days(stay: Stay, grace_days: int) -> int:
    if stay.checked_out_on is None:
        return 0
    if grace_days < 0:
        raise ValidationError("the grace period cannot be negative", given=grace_days)
    over = (stay.checked_out_on - stay.period.end).days
    return max(0, over - grace_days)


def bill_stay(
    stay: Stay,
    plan: RatePlan,
    berth: Berth,
    *,
    power: PowerBill | None = None,
    late_fee_per_day: Money | None = None,
    grace_days: int = 0,
    water_litres: int = 0,
) -> list[ChargeLine]:
    """The charges one stay owes when the boat leaves."""
    return quote_stay(
        plan,
        berth,
        stay.period,
        liveaboard=stay.liveaboard,
        power=power,
        late_fee_per_day=late_fee_per_day,
        late_days=late_departure_days(stay, grace_days),
        water_litres=water_litres,
    )


def quote_stay(
    plan: RatePlan,
    berth: Berth,
    period: DateRange,
    *,
    liveaboard: bool = False,
    power: PowerBill | None = None,
    late_fee_per_day: Money | None = None,
    late_days: int = 0,
    water_litres: int = 0,
) -> list[ChargeLine]:
    """Price a stay from its parts, before any record of it exists.

    The counter is asked what four nights would cost long before a guest decides,
    so the pricing has to be answerable without a stay row to hang it on.
    """
    if plan.unit is not RateUnit.NIGHT:
        raise ValidationError(
            "a transient stay needs a nightly rate plan",
            plan=plan.code,
            unit=plan.unit.value,
        )
    nights = period.nights
    if nights < 1:
        raise ValidationError("a stay has no nights to bill", period=str(period))
    lines = [_berth_line(plan, berth, nights)]
    liveaboard_line = _liveaboard_line(plan, nights) if liveaboard else None
    if liveaboard_line is not None:
        lines.append(liveaboard_line)
    water_line = _water_line(plan, water_litres) or _shore_water_line(plan, berth, nights)
    if water_line is not None:
        lines.append(water_line)
    if power is not None:
        lines.extend(_power_lines(power))
    late_line = _late_line(late_days, late_fee_per_day)
    if late_line is not None:
        lines.append(late_line)
    return lines


def _berth_line(plan: RatePlan, berth: Berth, nights: int) -> ChargeLine:
    """The berth itself, charged for at least the plan's minimum stay."""
    charged_nights = max(nights, plan.min_nights)
    return ChargeLine(
        kind=ChargeKind.BERTH,
        description=(
            f"Berth {berth.code}, {charged_nights} night"
            f"{'' if charged_nights == 1 else 's'}"
            + (f" (minimum stay {plan.min_nights})" if charged_nights > nights else "")
        ),
        quantity_milli=charged_nights * 1000,
        unit_amount=plan.amount,
    )


def _liveaboard_line(plan: RatePlan, nights: int) -> ChargeLine | None:
    """The liveaboard surcharge, when the tariff charges one."""
    if plan.liveaboard_per_night.is_zero:
        return None
    return ChargeLine(
        kind=ChargeKind.LIVEABOARD,
        description=f"Liveaboard surcharge, {nights} night{'' if nights == 1 else 's'}",
        quantity_milli=nights * 1000,
        unit_amount=plan.liveaboard_per_night,
    )


def _shore_water_line(plan: RatePlan, berth: Berth, nights: int) -> ChargeLine | None:
    """Water charged by the night, when the berth has a tap and the tariff prices it."""
    if not berth.has_water or plan.water_per_night.is_zero:
        return None
    return ChargeLine(
        kind=ChargeKind.WATER,
        description=f"Water and shore services, {nights} night{'' if nights == 1 else 's'}",
        quantity_milli=nights * 1000,
        unit_amount=plan.water_per_night,
    )


def _power_lines(power: PowerBill) -> list[ChargeLine]:
    """One line per metered block, so the owner can check the meter."""
    return [
        ChargeLine(
            kind=ChargeKind.POWER,
            description=(
                f"Metered power block {slice_.ordinal}: "
                f"{slice_.kwh_milli / 1000:.3f} kWh at "
                f"{Money(slice_.cents_per_kwh)} per kWh"
            ),
            quantity_milli=slice_.kwh_milli,
            unit_amount=Money(slice_.cents_per_kwh),
        )
        for slice_ in power.slices
    ]


def _late_line(late_days: int, late_fee_per_day: Money | None) -> ChargeLine | None:
    """The penalty for the days beyond the grace period, when there are any."""
    if late_days <= 0 or late_fee_per_day is None or late_fee_per_day.is_zero:
        return None
    return ChargeLine(
        kind=ChargeKind.LATE_DEPARTURE,
        description=f"Late departure, {late_days} day"
        f"{'' if late_days == 1 else 's'} beyond the grace period",
        quantity_milli=late_days * 1000,
        unit_amount=late_fee_per_day,
    )


def extension_nights(plan: RatePlan, stay: Stay, new_departure: date) -> int:
    """How many more nights an extension adds once the minimum stay is honoured.

    A guest who books the plan's minimum and then asks for one more night pays
    for one more night, not for the minimum again. A stay that already meets the
    minimum pays for every added night.
    """
    if plan.unit is not RateUnit.NIGHT:
        raise ValidationError(
            "a transient stay needs a nightly rate plan",
            plan=plan.code,
            unit=plan.unit.value,
        )
    total = (new_departure - stay.period.start).days
    if total <= stay.period.nights:
        raise ValidationError(
            "an extension has to move the departure later",
            current=stay.period.end.isoformat(),
            given=new_departure.isoformat(),
        )
    return max(total, plan.min_nights) - max(stay.period.nights, plan.min_nights)


def quote_extension(
    plan: RatePlan, berth: Berth, stay: Stay, new_departure: date
) -> list[ChargeLine]:
    """What the added nights cost, priced at the plan the stay was booked on."""
    nights = extension_nights(plan, stay, new_departure)
    if nights < 1:
        return []
    suffix = "more night" if nights == 1 else "more nights"
    lines = [
        ChargeLine(
            kind=ChargeKind.BERTH,
            description=f"Berth {berth.code}, {nights} {suffix}",
            quantity_milli=nights * 1000,
            unit_amount=plan.amount,
        )
    ]
    if stay.liveaboard and not plan.liveaboard_per_night.is_zero:
        lines.append(
            ChargeLine(
                kind=ChargeKind.LIVEABOARD,
                description=f"Liveaboard surcharge, {nights} {suffix}",
                quantity_milli=nights * 1000,
                unit_amount=plan.liveaboard_per_night,
            )
        )
    if berth.has_water and not plan.water_per_night.is_zero:
        lines.append(
            ChargeLine(
                kind=ChargeKind.WATER,
                description=f"Water and shore services, {nights} {suffix}",
                quantity_milli=nights * 1000,
                unit_amount=plan.water_per_night,
            )
        )
    return lines


def _water_line(plan: RatePlan, litres: int) -> ChargeLine | None:
    """Metered water for a stay, when the tariff prices it and the meter saw any.

    A marina that reads the meter bills what went through it instead of the
    nightly estimate, so the flat water line steps aside rather than doubling up.
    """
    if litres <= 0 or plan.water_cents_per_m3 <= 0:
        return None
    amount = bill_water(litres, plan.water_cents_per_m3)
    if amount.is_zero:
        return None
    cubic_metres = Decimal(litres) / Decimal(1000)
    return ChargeLine(
        kind=ChargeKind.WATER,
        description=(
            f"Metered water: {cubic_metres.normalize():f} m3 at "
            f"{Money(plan.water_cents_per_m3)} per m3"
        ),
        quantity_milli=litres,
        unit_amount=Money(plan.water_cents_per_m3),
    )
