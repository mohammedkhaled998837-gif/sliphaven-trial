"""Who is leaving the yard in the next few days, and what is still open on each of them.

A departure is a list of things to do before the boat goes: read the meter, settle the bill, give
the deposit back, hand over the papers. The office finds out it forgot one when the boat is already
two miles out. This report is the week's departures with the balance still open on each, so the work
is done while there is still somebody on the pontoon to talk to.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.store.repositories.common import text

#: A window longer than a season is not a week's work, it is the whole yard.
LONGEST_WINDOW = 120


@dataclass(frozen=True, slots=True)
class Departure:
    """One boat on its way out, with what is still open on the account."""

    kind: str
    reference: str
    leaves_on: date
    owner_id: str
    owner_name: str
    vessel_name: str
    berth_code: str
    owed: Money
    invoiced: Money

    @property
    def is_settled(self) -> bool:
        return self.owed.is_zero


@dataclass(frozen=True, slots=True)
class DepartureReport:
    on: date
    window_days: int
    rows: tuple[Departure, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def unsettled(self) -> tuple[Departure, ...]:
        return tuple(row for row in self.rows if not row.is_settled)

    @property
    def owed(self) -> Money:
        return Money.sum(row.owed for row in self.rows)

    def on_day(self, day: date) -> tuple[Departure, ...]:
        """The boats leaving on one particular day."""
        return tuple(row for row in self.rows if row.leaves_on == day)

    def by_day(self) -> dict[str, int]:
        """How many leave on each day, in date order."""
        totals: dict[str, int] = {}
        for row in self.rows:
            key = row.leaves_on.isoformat()
            totals[key] = totals.get(key, 0) + 1
        return dict(sorted(totals.items()))


def build_departure_report(
    connection: sqlite3.Connection, *, on: date, window_days: int = 14
) -> DepartureReport:
    """Every stay and contract leaving inside the window, with the balance still open."""
    if window_days < 1 or window_days > LONGEST_WINDOW:
        raise ValidationError(
            "a departure window runs from one day to a season",
            given=window_days,
            longest=LONGEST_WINDOW,
        )
    horizon = on + timedelta(days=window_days)
    rows = connection.execute(
        """
        SELECT 'stay' AS kind, s.id AS reference, s.departure_date AS leaves_on,
               s.owner_id AS owner_id, o.name AS owner_name, v.name AS vessel_name,
               b.code AS berth_code
          FROM stays s
          JOIN owners o ON o.id = s.owner_id
          JOIN vessels v ON v.id = s.vessel_id
          JOIN berths b ON b.id = s.berth_id
         WHERE s.status IN ('planned', 'checked_in')
           AND s.departure_date > ? AND s.departure_date <= ?
        UNION ALL
        SELECT 'contract', c.id, c.end_date, c.owner_id, o.name, v.name, b.code
          FROM contracts c
          JOIN owners o ON o.id = c.owner_id
          JOIN vessels v ON v.id = c.vessel_id
          JOIN berths b ON b.id = c.berth_id
         WHERE c.status IN ('active', 'suspended')
           AND c.end_date > ? AND c.end_date <= ?
         ORDER BY leaves_on, vessel_name
        """,
        (
            on.isoformat(),
            horizon.isoformat(),
            on.isoformat(),
            horizon.isoformat(),
        ),
    ).fetchall()
    return DepartureReport(
        on=on,
        window_days=window_days,
        rows=tuple(_row_with_balance(connection, row) for row in rows),
    )


def _row_with_balance(connection: sqlite3.Connection, row: sqlite3.Row) -> Departure:
    """One departure with the money still open on the record it is leaving from."""
    found = connection.execute(
        """
        SELECT COALESCE(SUM(i.total_cents - i.paid_cents), 0) AS owed,
               COALESCE(SUM(i.total_cents), 0) AS invoiced
          FROM invoices i
         WHERE i.subject_kind = ? AND i.subject_id = ? AND i.status = 'issued'
        """,
        (text(row, "kind"), text(row, "reference")),
    ).fetchone()
    owed = int(found["owed"]) if found is not None else 0
    invoiced = int(found["invoiced"]) if found is not None else 0
    return Departure(
        kind=text(row, "kind"),
        reference=text(row, "reference"),
        leaves_on=date.fromisoformat(text(row, "leaves_on")),
        owner_id=text(row, "owner_id"),
        owner_name=text(row, "owner_name"),
        vessel_name=text(row, "vessel_name"),
        berth_code=text(row, "berth_code"),
        owed=Money(max(owed, 0)),
        invoiced=Money(invoiced),
    )
