"""What a metre of berth earns, class by class.

The dock is priced by size, and the sizes are not priced in proportion to the water they take. This
report puts the money and the metres side by side, so a class that earns less per metre than the one
below it shows up as a number rather than as an argument.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from sliphaven.store.repositories.common import integer, text

_BY_CLASS = (
    "SELECT b.berth_class AS berth_class, count(DISTINCT b.id) AS berths, "
    "       coalesce(sum(b.length_mm), 0) AS length_mm, "
    "       coalesce(sum(CASE WHEN i.status = 'issued' THEN i.total_cents END), 0) AS billed, "
    "       count(DISTINCT CASE WHEN i.status = 'issued' THEN i.id END) AS invoices "
    "FROM berths b "
    "LEFT JOIN contracts c ON c.berth_id = b.id "
    "LEFT JOIN stays s ON s.berth_id = b.id "
    "LEFT JOIN invoices i ON i.period_start >= ? AND i.period_start < ? "
    "  AND ((i.subject_kind = 'contract' AND i.subject_id = c.id) "
    "    OR (i.subject_kind = 'stay' AND i.subject_id = s.id)) "
    "GROUP BY b.berth_class ORDER BY b.berth_class"
)


@dataclass(frozen=True, slots=True)
class BerthClassLine:
    """One size of berth, with what it earns per metre of water."""

    berth_class: BerthClass
    berths: int
    metres: Decimal
    billed: Money
    invoices: int

    @property
    def per_metre(self) -> Money:
        """What a metre of this class earned over the window, to the cent."""
        if self.metres <= 0:
            return Money.zero()
        return Money(int(Decimal(self.billed.cents) / self.metres))


@dataclass(frozen=True, slots=True)
class BerthMixReport:
    period: DateRange
    rows: tuple[BerthClassLine, ...]

    @property
    def billed(self) -> Money:
        return Money.sum(row.billed for row in self.rows)

    @property
    def metres(self) -> Decimal:
        return sum((row.metres for row in self.rows), start=Decimal(0))

    @property
    def per_metre(self) -> Money:
        if self.metres <= 0:
            return Money.zero()
        return Money(int(Decimal(self.billed.cents) / self.metres))


def build_berth_mix(connection: sqlite3.Connection, period: DateRange) -> BerthMixReport:
    """Revenue per class against the water it occupies, for invoices inside the window."""
    rows = connection.execute(
        _BY_CLASS, (period.start.isoformat(), period.end.isoformat())
    ).fetchall()
    return BerthMixReport(
        period=period,
        rows=tuple(
            BerthClassLine(
                berth_class=BerthClass.parse(text(row, "berth_class")),
                berths=integer(row, "berths"),
                metres=Decimal(integer(row, "length_mm")) / Decimal(1000),
                billed=Money(integer(row, "billed")),
                invoices=integer(row, "invoices"),
            )
            for row in rows
        ),
    )
