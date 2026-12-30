"""A charge before it becomes an invoice line.

Both the pricing rules and the invoice repository speak this type, so neither
has to know about the other. ``stated_amount`` exists for proration: when a
monthly tariff is split across part of a month the exact amount is computed on
the total, because rounding the daily rate first and multiplying after would
drift by a cent or two over a season.
"""

from __future__ import annotations

from dataclasses import dataclass

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import ChargeKind


@dataclass(frozen=True, slots=True)
class ChargeLine:
    kind: ChargeKind
    description: str
    quantity_milli: int
    unit_amount: Money
    stated_amount: Money | None = None

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise ValidationError("a charge needs a description")
        if self.quantity_milli < 0:
            raise ValidationError("a charge quantity cannot be negative", given=self.quantity_milli)
        if self.stated_amount is not None and self.stated_amount.is_negative:
            raise ValidationError("a charge cannot be negative", given=str(self.stated_amount))

    @property
    def amount(self) -> Money:
        if self.stated_amount is not None:
            return self.stated_amount
        return self.unit_amount.times_milli(self.quantity_milli)
