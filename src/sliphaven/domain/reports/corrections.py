"""Readings somebody said were keyed wrong, and how far the figure moved.

A correction is a small event with a long tail: the number on the row changes, and every bill raised
after it carries the difference. The report is the list for a period, with the berth, the agreement,
what the row said before, what it says now and the reason, because a season of corrections is a
question about how readings are taken rather than about one meter.

Power and water are reported by the same code: the figures are in each meter's own unit, which the
report carries beside them, so nobody adds litres to kilowatt hours by accident.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sliphaven.domain.correction_core import POWER, WATER, ReadingSpec
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_integer, opt_text, text


@dataclass(frozen=True, slots=True)
class CorrectedReading:
    """One reading that was corrected, with both figures, the unit and the reason."""

    reading_id: str
    berth_code: str
    agreement: str
    read_on: date
    corrected_on: date
    was: int
    now: int
    unit: str
    actor: str
    reason: str
    rebilled: Money = field(default_factory=Money.zero)

    @property
    def difference(self) -> int:
        """What the correction moved, in the meter's own unit, positive when it went up."""
        return self.now - self.was

    @property
    def reached_a_bill(self) -> bool:
        """True when the month was already billed and the invoice moved by this correction."""
        return self.rebilled.cents != 0

    @property
    def overstated(self) -> bool:
        """True when the row was keyed too high, which is the case that bills an owner twice."""
        return self.was > self.now


@dataclass(frozen=True, slots=True)
class CorrectionReport:
    period: DateRange
    rows: tuple[CorrectedReading, ...]
    unit: str = POWER.unit

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def moved(self) -> int:
        """What the corrections moved, in the meter's own unit, negative when they took away."""
        return sum(row.difference for row in self.rows)

    @property
    def overstated(self) -> tuple[CorrectedReading, ...]:
        return tuple(row for row in self.rows if row.overstated)

    @property
    def rebilled(self) -> Money:
        """What the corrections moved on bills that had already gone out."""
        return Money.sum(row.rebilled for row in self.rows)

    @property
    def rebilled_count(self) -> int:
        """How many of the corrections reached an invoice."""
        return sum(1 for row in self.rows if row.reached_a_bill)

    @property
    def biggest(self) -> CorrectedReading | None:
        """The correction that moved the most, whichever way it went."""
        return max(self.rows, key=lambda row: abs(row.difference), default=None)

    def by_berth(self) -> dict[str, int]:
        """Corrected consumption per berth, largest movement first."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.berth_code] = totals.get(row.berth_code, 0) + row.difference
        return dict(sorted(totals.items(), key=lambda pair: -abs(pair[1])))


def build_correction_report(
    connection: sqlite3.Connection, period: DateRange, spec: ReadingSpec = POWER
) -> CorrectionReport:
    """Every reading of one meter corrected in the period, oldest correction first."""
    rows = connection.execute(
        spec.report_sql,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return CorrectionReport(
        period=period,
        unit=spec.unit,
        rows=tuple(
            CorrectedReading(
                reading_id=text(row, "id"),
                berth_code=text(row, "berth_code"),
                agreement=opt_text(row, "contract_season")
                or opt_text(row, "vessel_name")
                or "an agreement",
                read_on=date.fromisoformat(text(row, "read_on")),
                corrected_on=date.fromisoformat(text(row, "corrected_on")),
                was=opt_integer(row, "was") or 0,
                now=integer(row, "now"),
                unit=spec.unit,
                actor=text(row, "actor"),
                reason=opt_text(row, "correct_reason") or "",
                rebilled=Money(integer(row, "rebill_cents")),
            )
            for row in rows
        ),
    )


def water_corrections(connection: sqlite3.Connection, period: DateRange) -> CorrectionReport:
    """The same report over the water meter."""
    return build_correction_report(connection, period, WATER)


@dataclass(frozen=True, slots=True)
class CorrectionMonth:
    """One month of the rate: readings taken, readings corrected, and the share that was wrong."""

    label: str
    taken: int
    corrected: int

    @property
    def share(self) -> Decimal:
        """Corrected readings as a share of the readings taken, or nothing when none were."""
        if self.taken <= 0:
            return Decimal("0")
        return Decimal(self.corrected) / Decimal(self.taken)


def correction_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange, spec: ReadingSpec = POWER
) -> list[CorrectionMonth]:
    """How often readings of one meter had to be corrected, month by month, oldest first.

    One corrected reading is an accident; a share that stays high says the readings are taken in a
    hurry or the meters are hard to read, which is a question about the round rather than a person.
    """
    from sliphaven.domain.reports.series import labelled_months
    from sliphaven.errors import ValidationError

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    series: list[CorrectionMonth] = []
    for label, window in labelled_months(months, ending=ending):
        taken = connection.execute(
            spec.taken_sql, (window.start.isoformat(), window.end.isoformat())
        ).fetchone()
        corrected = connection.execute(
            spec.corrected_sql, (window.start.isoformat(), window.end.isoformat())
        ).fetchone()
        series.append(
            CorrectionMonth(
                label=label,
                taken=int(taken[0]) if taken is not None else 0,
                corrected=int(corrected[0]) if corrected is not None else 0,
            )
        )
    return series
