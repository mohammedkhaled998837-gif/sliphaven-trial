"""Electricity: what the meters read and what the invoices charged.

The two numbers are kept apart on purpose. Metered consumption is what the
boats drew; billed consumption is what went onto an issued invoice. The gap
between them is what the marina gave away through the tariff's included
allowance, and it is the number that decides whether next season's allowance is
generous.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from sliphaven.domain.reports.series import labelled_months
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class BerthPower:
    berth_code: str
    kwh_milli: int
    corrected_kwh_milli: int = 0

    @property
    def corrected(self) -> bool:
        """True when a figure behind this berth was changed after it was taken."""
        return self.corrected_kwh_milli != 0

    @property
    def kwh(self) -> Decimal:
        return (Decimal(self.kwh_milli) / Decimal(1000)).quantize(Decimal("0.001"))


@dataclass(frozen=True, slots=True)
class PowerReport:
    period: DateRange
    metered_kwh_milli: int
    billed_kwh_milli: int
    revenue: Money
    by_berth: tuple[BerthPower, ...]

    @property
    def metered_kwh(self) -> Decimal:
        return (Decimal(self.metered_kwh_milli) / Decimal(1000)).quantize(Decimal("0.001"))

    @property
    def billed_kwh(self) -> Decimal:
        return (Decimal(self.billed_kwh_milli) / Decimal(1000)).quantize(Decimal("0.001"))

    @property
    def included_kwh_milli(self) -> int:
        """What the meters saw and no invoice charged for."""
        return max(0, self.metered_kwh_milli - self.billed_kwh_milli)

    @property
    def corrected_kwh_milli(self) -> int:
        """How much of the metered figure came from a reading somebody corrected."""
        return sum(entry.corrected_kwh_milli for entry in self.by_berth)

    @property
    def corrected_berths(self) -> tuple[BerthPower, ...]:
        """The berths whose figures moved after they were read."""
        return tuple(entry for entry in self.by_berth if entry.corrected)

    @property
    def average_cents_per_kwh(self) -> Decimal | None:
        if self.billed_kwh_milli <= 0:
            return None
        return (
            Decimal(self.revenue.cents) * Decimal(1000) / Decimal(self.billed_kwh_milli)
        ).quantize(Decimal("0.01"))


def build_power_report(connection: sqlite3.Connection, period: DateRange) -> PowerReport:
    """Metered and billed electricity for one period, per berth."""
    metered = connection.execute(
        "SELECT b.code AS berth, sum(m.kwh_milli) AS kwh "
        "FROM meter_readings m JOIN berths b ON b.id = m.berth_id "
        "WHERE m.read_on >= ? AND m.read_on < ? "
        "GROUP BY b.code ORDER BY kwh DESC, b.code",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    billed = connection.execute(
        "SELECT coalesce(sum(l.quantity_milli), 0) AS kwh, "
        "coalesce(sum(l.amount_cents), 0) AS amount "
        "FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id "
        "WHERE i.status = 'issued' AND l.kind = 'power' "
        "AND i.period_start >= ? AND i.period_start < ?",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchone()
    moved = connection.execute(
        "SELECT b.code AS berth, sum(m.kwh_milli - m.previous_kwh_milli) AS kwh "
        "FROM meter_readings m JOIN berths b ON b.id = m.berth_id "
        "WHERE m.read_on >= ? AND m.read_on < ? AND m.corrected_on IS NOT NULL"
        " GROUP BY b.code",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    corrected = {text(row, "berth"): integer(row, "kwh") for row in moved}
    by_berth = tuple(
        BerthPower(
            berth_code=text(row, "berth"),
            kwh_milli=integer(row, "kwh"),
            corrected_kwh_milli=corrected.get(text(row, "berth"), 0),
        )
        for row in metered
    )
    return PowerReport(
        period=period,
        metered_kwh_milli=sum(entry.kwh_milli for entry in by_berth),
        billed_kwh_milli=integer(billed, "kwh") if billed is not None else 0,
        revenue=Money(integer(billed, "amount") if billed is not None else 0),
        by_berth=by_berth,
    )


@dataclass(frozen=True, slots=True)
class PowerMonth:
    """One month of electricity: what the meters read, what was charged, and the gap."""

    month: str
    metered_kwh_milli: int
    billed_kwh_milli: int
    revenue: Money

    @property
    def given_away_kwh_milli(self) -> int:
        """Metered consumption the tariff's allowance left unbilled."""
        return max(0, self.metered_kwh_milli - self.billed_kwh_milli)


def power_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[PowerMonth]:
    """Electricity month by month, oldest first.

    One month says what the meters read. The series says whether the allowance is being eaten
    through month after month, which is the number that decides next season's tariff.
    """
    found: list[PowerMonth] = []
    for label, window in labelled_months(months, ending=ending):
        report = build_power_report(connection, window)
        found.append(
            PowerMonth(
                month=label,
                metered_kwh_milli=report.metered_kwh_milli,
                billed_kwh_milli=report.billed_kwh_milli,
                revenue=report.revenue,
            )
        )
    return found


@dataclass(frozen=True, slots=True)
class BerthAllowance:
    """One berth's draw against the allowance its tariff includes."""

    berth_code: str
    metered_kwh_milli: int
    included_kwh_milli: int

    @property
    def over_kwh_milli(self) -> int:
        """Consumption past the allowance, which is the part the tariff can charge for."""
        return max(0, self.metered_kwh_milli - self.included_kwh_milli)

    @property
    def within_allowance(self) -> bool:
        return self.over_kwh_milli == 0


_ALLOWANCE = (
    "SELECT b.code AS berth_code, coalesce(sum(m.kwh_milli), 0) AS kwh_milli, "
    "       coalesce(max(p.power_included_kwh_milli), 0) AS included "
    "FROM meter_readings m "
    "JOIN berths b ON b.id = m.berth_id "
    "LEFT JOIN contracts c ON c.id = m.contract_id "
    "LEFT JOIN rate_plans p ON p.id = c.rate_plan_id "
    "WHERE m.read_on >= ? AND m.read_on < ? "
    "GROUP BY b.code ORDER BY kwh_milli DESC, b.code"
)


def power_allowance(connection: sqlite3.Connection, period: DateRange) -> list[BerthAllowance]:
    """What each berth drew against the allowance its own tariff includes.

    A berth that stays inside its allowance all season is a berth whose tariff is generous, and a
    berth that never does is a berth whose allowance is decoration. The list is the same list for
    both, which is what makes the next season's tariff a decision rather than a guess.
    """
    return [
        BerthAllowance(
            berth_code=text(row, "berth_code"),
            metered_kwh_milli=integer(row, "kwh_milli"),
            included_kwh_milli=integer(row, "included"),
        )
        for row in connection.execute(
            _ALLOWANCE, (period.start.isoformat(), period.end.isoformat())
        ).fetchall()
    ]
