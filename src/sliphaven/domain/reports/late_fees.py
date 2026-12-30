"""The late fees the marina charged in a period.

Late-fee income is not berthing income and it is not a penalty the office keeps
quietly: an owner who asks why a balance grew needs the line that says how many
days late the invoice was and what rate was applied. This report is that list,
with the total, for whatever period the office asks about.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from sliphaven.domain.reports.series import labelled_months, month_windows
from sliphaven.money import Money
from sliphaven.periods import DateRange


@dataclass(frozen=True, slots=True)
class LateFeeLine:
    charged_on: date
    invoice_number: str
    owner_name: str
    days_late: int
    rate_bps: int
    amount: Money
    waived: Money = field(default_factory=Money.zero)

    @property
    def standing(self) -> Money:
        """What the marina still keeps of this fee after any waiver."""
        return self.amount - self.waived


@dataclass(frozen=True, slots=True)
class LateFeeReport:
    period: DateRange
    fees: tuple[LateFeeLine, ...]

    @property
    def total(self) -> Money:
        return Money.sum(line.amount for line in self.fees)

    @property
    def waived(self) -> Money:
        return Money.sum(line.waived for line in self.fees)

    @property
    def standing(self) -> Money:
        """What the marina actually kept: fees charged less the ones it gave back."""
        return Money.sum(line.standing for line in self.fees)


def build_late_fee_report(connection: sqlite3.Connection, period: DateRange) -> LateFeeReport:
    """Every fee charged on a day inside ``period``, oldest first."""
    rows = connection.execute(
        """
        SELECT f.charged_on, f.days_late, f.rate_bps, f.amount_cents,
               coalesce(f.waived_cents, 0) AS waived_cents,
               i.number AS invoice_number, o.name AS owner_name
          FROM invoice_late_fees f
          JOIN invoices i ON i.id = f.invoice_id
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          JOIN owners o ON o.id = COALESCE(c.owner_id, s.owner_id)
         WHERE f.charged_on >= ? AND f.charged_on < ?
         ORDER BY f.charged_on, i.number
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    fees = tuple(
        LateFeeLine(
            charged_on=date.fromisoformat(str(row["charged_on"])),
            invoice_number=str(row["invoice_number"]),
            owner_name=str(row["owner_name"] or "unknown"),
            days_late=int(row["days_late"]),
            rate_bps=int(row["rate_bps"]),
            amount=Money(int(row["amount_cents"])),
            waived=Money(int(row["waived_cents"])),
        )
        for row in rows
    )
    return LateFeeReport(period=period, fees=fees)


@dataclass(frozen=True, slots=True)
class WaiverLine:
    """One fee the office decided not to keep, and what it said at the time."""

    waived_on: date
    invoice_number: str
    owner_name: str
    amount: Money
    reason: str


@dataclass(frozen=True, slots=True)
class WaiverReport:
    period: DateRange
    rows: tuple[WaiverLine, ...]

    @property
    def total(self) -> Money:
        return Money.sum(row.amount for row in self.rows)

    def by_reason(self) -> dict[str, Money]:
        """What each reason cost, largest first, so a pattern shows up."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.reason] = totals.get(row.reason, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda pair: (-pair[1].cents, pair[0])))


def build_waiver_report(connection: sqlite3.Connection, period: DateRange) -> WaiverReport:
    """Every fee waived inside a window, oldest first, with the reason on the record."""
    rows = connection.execute(
        """
        SELECT f.waived_on, f.waived_cents, f.waive_reason,
               i.number AS invoice_number, o.name AS owner_name
          FROM invoice_late_fees f
          JOIN invoices i ON i.id = f.invoice_id
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          JOIN owners o ON o.id = COALESCE(c.owner_id, s.owner_id)
         WHERE coalesce(f.waived_cents, 0) > 0
           AND f.waived_on >= ? AND f.waived_on < ?
         ORDER BY f.waived_on, i.number
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return WaiverReport(
        period=period,
        rows=tuple(
            WaiverLine(
                waived_on=date.fromisoformat(str(row["waived_on"])),
                invoice_number=str(row["invoice_number"]),
                owner_name=str(row["owner_name"] or "unknown"),
                amount=Money(int(row["waived_cents"])),
                reason=str(row["waive_reason"] or "no reason recorded"),
            )
            for row in rows
        ),
    )


def waiver_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[tuple[str, WaiverReport]]:
    """Fee waivers repeated backwards from a month, oldest first.

    A season of the same waiver says something about the berths; a season of it growing says
    something about the office. The series is what makes that visible.
    """
    wanted = month_windows(months, ending=ending)
    return [
        (period.start.strftime("%Y-%m"), build_waiver_report(connection, period))
        for period in wanted
    ]


@dataclass(frozen=True, slots=True)
class FeeMonth:
    """One month of late fees: what was charged, what was given back, what the marina kept."""

    month: str
    charged: Money
    waived: Money
    invoices: int

    @property
    def standing(self) -> Money:
        return self.charged - self.waived


def fee_series(connection: sqlite3.Connection, *, months: int, ending: DateRange) -> list[FeeMonth]:
    """Late fees month by month, oldest first.

    Charging a fee and waiving it are two different decisions by two different people, and the
    series is what shows whether the second is quietly undoing the first.
    """
    found: list[FeeMonth] = []
    for label, window in labelled_months(months, ending=ending):
        report = build_late_fee_report(connection, window)
        found.append(
            FeeMonth(
                month=label,
                charged=report.total,
                waived=report.waived,
                invoices=len(report.fees),
            )
        )
    return found
