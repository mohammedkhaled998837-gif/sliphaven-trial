"""How much of the month came from boats that stay and boats that pass through.

A marina that lives on transients fills in the summer and empties in the winter; one that lives on
seasonal contracts does the opposite. The mix says which one this is, month by month, which is the
question a tariff and a marketing budget both turn on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from sliphaven.domain.reports.series import labelled_months
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text

_MIX = (
    "SELECT substr(i.period_start, 1, 7) AS month, "
    "       sum(CASE WHEN i.subject_kind = 'contract' THEN l.amount_cents ELSE 0 END) AS seasonal, "
    "       sum(CASE WHEN i.subject_kind = 'stay' THEN l.amount_cents ELSE 0 END) AS transient "
    "FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id "
    "WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ? "
    "GROUP BY month ORDER BY month"
)


@dataclass(frozen=True, slots=True)
class MixMonth:
    """One month's money, split by the kind of boat it came from."""

    month: str
    seasonal: Money
    transient: Money

    @property
    def total(self) -> Money:
        return self.seasonal + self.transient

    @property
    def transient_share(self) -> Decimal:
        """How much of the month came from boats that were passing through."""
        if self.total.cents == 0:
            return Decimal(0)
        return (Decimal(self.transient.cents) / Decimal(self.total.cents)).quantize(
            Decimal("0.001")
        )


@dataclass(frozen=True, slots=True)
class MixReport:
    months: tuple[MixMonth, ...]

    @property
    def seasonal(self) -> Money:
        return Money.sum(row.seasonal for row in self.months)

    @property
    def transient(self) -> Money:
        return Money.sum(row.transient for row in self.months)

    @property
    def transient_share(self) -> Decimal:
        total = self.seasonal + self.transient
        if total.cents == 0:
            return Decimal(0)
        return (Decimal(self.transient.cents) / Decimal(total.cents)).quantize(Decimal("0.001"))


def build_mix_report(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> MixReport:
    """The seasonal and transient money for each month of the window, oldest first."""
    found = {
        text(row, "month"): (
            Money(integer(row, "seasonal")),
            Money(integer(row, "transient")),
        )
        for row in connection.execute(
            _MIX,
            (
                labelled_months(months, ending=ending)[0][1].start.isoformat(),
                labelled_months(months, ending=ending)[-1][1].end.isoformat(),
            ),
        ).fetchall()
    }
    return MixReport(
        months=tuple(
            MixMonth(
                month=label,
                seasonal=found.get(label, (Money.zero(), Money.zero()))[0],
                transient=found.get(label, (Money.zero(), Money.zero()))[1],
            )
            for label, _window in labelled_months(months, ending=ending)
        )
    )
