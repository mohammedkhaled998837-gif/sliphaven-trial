"""The one place a utilisation figure is calculated.

Occupancy rows, the occupancy report and the forecast all answer the same
question: of the berth-days the marina could sell, how many did it sell. Three
copies of the division is how one of them ends up rounding differently, so the
rule lives here and each report calls it.
"""

from __future__ import annotations

from decimal import Decimal

PLACES = Decimal("0.0001")


def utilisation(occupied_days: int, capacity_days: int) -> Decimal:
    """The share of the available days that were used, to four places.

    A marina with no capacity in the period has used none of it, rather than an
    undefined share, which is what the reports print.
    """
    if capacity_days == 0:
        return Decimal(0)
    return (Decimal(occupied_days) / Decimal(capacity_days)).quantize(PLACES)
