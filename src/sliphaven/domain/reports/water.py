"""Water: what the readings recorded and what the invoices charged for it.

The power report's shape, for the other meter. Litres metered and litres billed are
kept apart for the same reason: the gap is water the marina gave away through the
tariff, and it is what decides whether next season's allowance stays.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.domain.reports.series import labelled_months
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class BerthWater:
    berth_code: str
    litres: int


@dataclass(frozen=True, slots=True)
class WaterReport:
    period: DateRange
    metered_litres: int
    billed_litres: int
    revenue: Money
    by_berth: tuple[BerthWater, ...]

    @property
    def included_litres(self) -> int:
        """Litres the readings recorded and no invoice charged for."""
        return max(0, self.metered_litres - self.billed_litres)

    @property
    def cents_per_cubic_metre(self) -> int | None:
        """What a cubic metre earned on the invoices that charged for one."""
        if self.billed_litres < 1000:
            return None
        return round(self.revenue.cents * 1000 / self.billed_litres)


def build_water_report(connection: sqlite3.Connection, period: DateRange) -> WaterReport:
    """Metered and billed water for one period, per berth."""
    metered = connection.execute(
        "SELECT b.code AS berth, sum(w.litres) AS litres "
        "FROM water_readings w JOIN berths b ON b.id = w.berth_id "
        "WHERE w.read_on >= ? AND w.read_on < ? "
        "GROUP BY b.code ORDER BY litres DESC, b.code",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    billed = connection.execute(
        "SELECT coalesce(sum(l.quantity_milli), 0) AS litres, "
        "coalesce(sum(l.amount_cents), 0) AS amount "
        "FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id "
        "WHERE i.status = 'issued' AND l.kind = 'water' "
        "AND i.period_start >= ? AND i.period_start < ?",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchone()
    by_berth = tuple(
        BerthWater(berth_code=text(row, "berth"), litres=integer(row, "litres")) for row in metered
    )
    return WaterReport(
        period=period,
        metered_litres=sum(entry.litres for entry in by_berth),
        billed_litres=(integer(billed, "litres") // 1000) if billed is not None else 0,
        revenue=Money(integer(billed, "amount") if billed is not None else 0),
        by_berth=by_berth,
    )


@dataclass(frozen=True, slots=True)
class WaterMonth:
    """One month of water: litres read, litres charged, and what it earned."""

    month: str
    metered_litres: int
    billed_litres: int
    revenue: Money

    @property
    def unbilled_litres(self) -> int:
        """Litres the readings recorded and no invoice charged for."""
        return max(0, self.metered_litres - self.billed_litres)


def water_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[WaterMonth]:
    """Water month by month, oldest first.

    A marina that reads the meters and never charges for the litres is losing money quietly. The
    series is what makes that visible before the season ends.
    """
    found: list[WaterMonth] = []
    for label, window in labelled_months(months, ending=ending):
        report = build_water_report(connection, window)
        found.append(
            WaterMonth(
                month=label,
                metered_litres=report.metered_litres,
                billed_litres=report.billed_litres,
                revenue=report.revenue,
            )
        )
    return found
