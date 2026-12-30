"""Water by the cubic metre.

A marina that meters water bills what went through the meter, not a nightly
guess: a liveaboard fills a tank every few days, a boat that came for a weekend
fills one. The plan carries the price per cubic metre, the reading carries the
litres, and the money is the product rounded to the cent once.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from sliphaven.errors import ValidationError
from sliphaven.money import Money

LITRES_PER_M3 = Decimal(1000)


def bill_water(litres: int, cents_per_m3: int) -> Money:
    """What the litres cost at a price per cubic metre, rounded to the cent."""
    if litres < 0:
        raise ValidationError("water consumption cannot be negative", given=litres)
    if cents_per_m3 < 0:
        raise ValidationError("a water rate cannot be negative", given=cents_per_m3)
    if litres == 0 or cents_per_m3 == 0:
        return Money.zero()
    amount = Decimal(litres) / LITRES_PER_M3 * Decimal(cents_per_m3)
    return Money(int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP)))
