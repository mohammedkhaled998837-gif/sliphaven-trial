"""Exact money arithmetic.

Amounts are integer USD cents everywhere in the store and the domain; the
``Money`` value object exists so that arithmetic on them is explicit rather
than a convention. Nothing in Sliphaven ever holds money in a float, and a
value with a fraction of a cent is refused instead of rounded away.

Scaling a balance by a fraction (proration, tax, a tariff multiplier) is the
one place rounding is unavoidable. Those calls go through :meth:`Money.scale`,
which rounds half away from zero and says so in its name: ``scaled`` amounts are
rounded, plain arithmetic never is.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sliphaven.errors import ValidationError

_CENTS_PATTERN = re.compile(r"^(?P<sign>-)?(?P<whole>[0-9]{1,15})(?:\.(?P<frac>[0-9]{1,2}))?$")
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


def _check_cents(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("money must be an integer number of cents", given=repr(value))
    return value


@dataclass(frozen=True, order=True, slots=True)
class Money:
    """An exact amount of money, stored as integer cents."""

    cents: int

    def __post_init__(self) -> None:
        _check_cents(self.cents)

    # -- construction ---------------------------------------------------
    @classmethod
    def zero(cls) -> Money:
        return cls(0)

    @classmethod
    def from_cents(cls, cents: int) -> Money:
        return cls(_check_cents(cents))

    @classmethod
    def parse(cls, text: str) -> Money:
        """Parse ``"12.34"``, ``"12.3"``, ``"12"`` or ``"-0.05"`` exactly."""
        if not isinstance(text, str):
            raise ValidationError("money must be given as text", given=repr(text))
        raw = text.strip()
        match = _CENTS_PATTERN.match(raw)
        if match is None:
            raise ValidationError(
                "money must look like 1234.56 with at most two decimal places", given=text
            )
        whole = int(match.group("whole"))
        frac = match.group("frac") or "0"
        cents = whole * 100 + int(frac.ljust(2, "0"))
        if match.group("sign"):
            cents = -cents
        return cls(cents)

    # -- arithmetic -----------------------------------------------------
    def __add__(self, other: Money) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        return Money(self.cents + other.cents)

    def __sub__(self, other: Money) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        return Money(self.cents - other.cents)

    def __neg__(self) -> Money:
        return Money(-self.cents)

    def __abs__(self) -> Money:
        return Money(abs(self.cents))

    def times(self, count: int) -> Money:
        """Multiply by a whole count (nights, units, months)."""
        if isinstance(count, bool) or not isinstance(count, int):
            raise ValidationError("a money multiplier must be a whole number", given=repr(count))
        return Money(self.cents * count)

    def scale(self, factor: Decimal) -> Money:
        """Multiply by a fraction, rounding half away from zero to whole cents."""
        if not isinstance(factor, Decimal):
            raise ValidationError("a money factor must be a Decimal", given=repr(factor))
        if factor.is_nan() or factor.is_infinite():
            raise ValidationError("a money factor must be finite", given=str(factor))
        product = Decimal(self.cents) * factor
        try:
            rounded = product.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        except InvalidOperation as exc:  # pragma: no cover - defensive
            raise ValidationError("money factor out of range", given=str(factor)) from exc
        return Money(int(rounded))

    def times_milli(self, quantity_milli: int) -> Money:
        """Multiply by a quantity held in thousandths (3.5 nights is 3500).

        Quantities carry three decimals so half days, part hours and meter
        deltas have an exact home; the product is rounded to whole cents.
        """
        if isinstance(quantity_milli, bool) or not isinstance(quantity_milli, int):
            raise ValidationError(
                "a quantity must be a whole number of thousandths", given=repr(quantity_milli)
            )
        if quantity_milli < 0:
            raise ValidationError("a quantity cannot be negative", given=quantity_milli)
        return self.scale(Decimal(quantity_milli) / Decimal(1000))

    def allocate(self, weights: Sequence[int]) -> list[Money]:
        """Split this amount across weights, losing nothing to rounding.

        The remainder cents go to the largest fractional parts, ties to the
        earlier weight. The parts always sum back to ``self``.
        """
        if not weights:
            raise ValidationError("cannot allocate money across an empty weight list")
        for weight in weights:
            if isinstance(weight, bool) or not isinstance(weight, int) or weight < 0:
                raise ValidationError(
                    "allocation weights must be non-negative integers", given=repr(weight)
                )
        total_weight = sum(weights)
        if total_weight == 0:
            raise ValidationError("allocation weights must not all be zero")
        sign = -1 if self.cents < 0 else 1
        magnitude = abs(self.cents)
        shares: list[int] = []
        remainders: list[tuple[int, int]] = []
        for index, weight in enumerate(weights):
            share, remainder = divmod(magnitude * weight, total_weight)
            shares.append(share)
            remainders.append((remainder, index))
        # A cent left over by the floor division belongs to the weight with the
        # largest fractional part, ties going to the earlier weight. There are
        # always fewer leftover cents than weights, so each recipient gets one.
        leftover = magnitude - sum(shares)
        order = sorted(remainders, key=lambda pair: (-pair[0], pair[1]))
        for _, index in order[:leftover]:
            shares[index] += 1
        return [Money(sign * share) for share in shares]

    @classmethod
    def sum(cls, amounts: Iterable[Money]) -> Money:
        total = 0
        for amount in amounts:
            if not isinstance(amount, Money):
                raise ValidationError("only Money values can be summed", given=repr(amount))
            total += amount.cents
        return Money(total)

    # -- presentation ---------------------------------------------------
    def __str__(self) -> str:
        sign = "-" if self.cents < 0 else ""
        whole, frac = divmod(abs(self.cents), 100)
        return f"{sign}{whole}.{frac:02d}"

    def format(self, currency: str = "") -> str:
        if currency and _CURRENCY_PATTERN.match(currency) is None:
            raise ValidationError("currency must be a three letter code", given=currency)
        return f"{self}{' ' + currency if currency else ''}"

    @property
    def is_zero(self) -> bool:
        return self.cents == 0

    @property
    def is_negative(self) -> bool:
        return self.cents < 0
