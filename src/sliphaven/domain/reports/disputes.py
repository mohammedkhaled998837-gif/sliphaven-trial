"""Invoices an owner has queried, and how the office answered.

A dispute stops the late fee and the reminders, so an invoice left under dispute is money the
marina has decided not to chase until somebody reads it. The report is that list: what is open,
what was opened and closed inside the window, how much money sat still, and how long it sat.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.domain.reports.series import month_windows
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class DisputedInvoice:
    """One queried invoice, with the money that waited while it was queried."""

    invoice_id: str
    invoice_number: str
    owner_name: str
    reason: str
    raised_on: date
    lifted_on: date | None
    outstanding: Money

    def days_open(self, on: date) -> int:
        """How long the query has stood: to the day it was lifted, or to the day asked about."""
        return max(0, ((self.lifted_on or on) - self.raised_on).days)


@dataclass(frozen=True, slots=True)
class DisputeReport:
    period: DateRange
    rows: tuple[DisputedInvoice, ...]

    @property
    def open_now(self) -> tuple[DisputedInvoice, ...]:
        return tuple(row for row in self.rows if row.lifted_on is None)

    @property
    def lifted(self) -> tuple[DisputedInvoice, ...]:
        return tuple(row for row in self.rows if row.lifted_on is not None)

    @property
    def money_waiting(self) -> Money:
        """What is sitting on invoices that are still under dispute."""
        return Money.sum(row.outstanding for row in self.open_now)


def build_dispute_report(connection: sqlite3.Connection, period: DateRange) -> DisputeReport:
    """Every invoice under dispute inside a window, oldest query first.

    The window catches an invoice if it was queried inside it or was still under dispute when
    it opened, which is what the office needs: what is waiting, not what was filed.
    """
    # A single-day enquiry is also accepted by the dispute desk.
    end = period.end if period.end != period.start else date.fromordinal(period.end.toordinal() + 1)
    rows = movements(
        connection,
        """
        SELECT i.id AS invoice_id, i.number AS invoice_number, i.disputed_on,
               i.dispute_reason,
               CASE WHEN i.dispute_lifted_on<? THEN i.dispute_lifted_on END dispute_lifted_on,
               coalesce(b.outstanding,0) AS outstanding,
               o.name AS owner_name
          FROM invoices i LEFT JOIN balances b ON b.id=i.id
          JOIN owners o ON o.id = json_extract(i.terms,'$.owner')
         WHERE i.disputed_on IS NOT NULL
           AND i.disputed_on < ?
           AND (i.dispute_lifted_on IS NULL OR i.dispute_lifted_on >= ?)
         ORDER BY i.disputed_on, i.number
        """,
        through=date.fromordinal(end.toordinal() - 1),
        params=(end.isoformat(), end.isoformat(), period.start.isoformat()),
    )
    return DisputeReport(
        period=period,
        rows=tuple(
            DisputedInvoice(
                invoice_id=text(row, "invoice_id"),
                invoice_number=text(row, "invoice_number"),
                owner_name=text(row, "owner_name") if row["owner_name"] else "unknown owner",
                reason=text(row, "dispute_reason"),
                raised_on=date.fromisoformat(text(row, "disputed_on")),
                lifted_on=None
                if opt_text(row, "dispute_lifted_on") is None
                else date.fromisoformat(opt_text(row, "dispute_lifted_on") or ""),
                outstanding=Money(integer(row, "outstanding")),
            )
            for row in rows
        ),
    )


def disputes_by_owner(report: DisputeReport) -> list[tuple[str, int, Money, int]]:
    """Who queries, how much of their money is waiting, and how long their queries stand.

    One owner who disputes every bill is a conversation; a marina where everybody does is a
    pricing problem. The rows say which, and the days say whether the office answers quickly.
    """
    grouped: dict[str, list[DisputedInvoice]] = {}
    for row in report.rows:
        grouped.setdefault(row.owner_name, []).append(row)
    found = [
        (
            name,
            len(rows),
            Money.sum(row.outstanding for row in rows if row.lifted_on is None),
            sum(row.days_open(report.period.end) for row in rows) // len(rows),
        )
        for name, rows in grouped.items()
    ]
    found.sort(key=lambda row: (-row[2].cents, -row[3], row[0]))
    return found


def dispute_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[tuple[str, int, int, Money]]:
    """Disputes raised and answered per month, and the money waiting at each month end.

    The series is what tells the office whether queries are getting answered or piling up, which
    a single month cannot show.
    """
    wanted = month_windows(months, ending=ending)
    series: list[tuple[str, int, int, Money]] = []
    for period in wanted:
        found = build_dispute_report(connection, period)
        raised = sum(1 for row in found.rows if period.start <= row.raised_on < period.end)
        answered = sum(
            1
            for row in found.rows
            if row.lifted_on is not None and period.start <= row.lifted_on < period.end
        )
        series.append((period.start.strftime("%Y-%m"), raised, answered, found.money_waiting))
    return series
