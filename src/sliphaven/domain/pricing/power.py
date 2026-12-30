"""Metered power priced through the plan's blocks.

A block tariff is a cumulative ladder: the first block covers up to its
boundary, the next covers up to the following one, and the last block is open.
Readings are consumption for the interval ending on the reading date, in
thousandths of a kWh, so the arithmetic stays in integers until the money.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import PowerTier


@dataclass(frozen=True, slots=True)
class PowerSlice:
    ordinal: int
    kwh_milli: int
    cents_per_kwh: int
    amount: Money


@dataclass(frozen=True, slots=True)
class PowerBill:
    consumed_kwh_milli: int
    included_kwh_milli: int
    billable_kwh_milli: int
    slices: tuple[PowerSlice, ...]
    total: Money

    @property
    def is_empty(self) -> bool:
        return not self.slices


def bill_power(
    consumed_kwh_milli: int,
    tiers: Sequence[PowerTier],
    *,
    included_kwh_milli: int = 0,
) -> PowerBill:
    if consumed_kwh_milli < 0:
        raise ValidationError("consumption cannot be negative", given=consumed_kwh_milli)
    if included_kwh_milli < 0:
        raise ValidationError("included consumption cannot be negative", given=included_kwh_milli)
    billable = max(0, consumed_kwh_milli - included_kwh_milli)
    if billable == 0:
        return PowerBill(consumed_kwh_milli, included_kwh_milli, 0, (), Money.zero())
    ordered = _validated(tiers)
    slices: list[PowerSlice] = []
    previous_bound = 0
    remaining = billable
    for tier in ordered:
        if remaining == 0:
            break
        if tier.up_to_kwh_milli is None:
            take = remaining
        else:
            take = min(remaining, tier.up_to_kwh_milli - previous_bound)
            previous_bound = tier.up_to_kwh_milli
        if take <= 0:
            continue
        amount = Money(
            int(
                (Decimal(take) * Decimal(tier.cents_per_kwh) / Decimal(1000)).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
        )
        slices.append(
            PowerSlice(
                ordinal=tier.ordinal,
                kwh_milli=take,
                cents_per_kwh=tier.cents_per_kwh,
                amount=amount,
            )
        )
        remaining -= take
    return PowerBill(
        consumed_kwh_milli=consumed_kwh_milli,
        included_kwh_milli=included_kwh_milli,
        billable_kwh_milli=billable,
        slices=tuple(slices),
        total=Money.sum(slice_.amount for slice_ in slices),
    )


def _validated(tiers: Sequence[PowerTier]) -> list[PowerTier]:
    if not tiers:
        raise ValidationError(
            "metered power needs a block tariff on the rate plan; add the tiers first"
        )
    ordered = sorted(tiers, key=lambda tier: tier.ordinal)
    previous = 0
    for position, tier in enumerate(ordered):
        if tier.ordinal != position + 1:
            raise ValidationError(
                "power tiers must be numbered from one without gaps",
                found=[item.ordinal for item in ordered],
            )
        if tier.up_to_kwh_milli is None:
            if position != len(ordered) - 1:
                raise ValidationError("only the last power tier may be open ended")
            continue
        if tier.up_to_kwh_milli <= previous:
            raise ValidationError(
                "power tier boundaries must increase",
                ordinal=tier.ordinal,
                boundary=tier.up_to_kwh_milli,
            )
        previous = tier.up_to_kwh_milli
    return ordered
