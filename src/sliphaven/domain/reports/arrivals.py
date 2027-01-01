"""Who is due in over the next few days, and whether the gate can let them in.

A boat arriving without insurance in date is a conversation at the gate with the owner already on
the pontoon. The office can see that coming from a week out, and this report is the week: the
arrivals in order, the berth each is booked on, and the day the boat's cover runs out against the
day it arrives.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError
from sliphaven.store.repositories.common import opt_text, text

#: A window longer than a season is the whole book, not a week's arrivals.
LONGEST_WINDOW = 120


@dataclass(frozen=True, slots=True)
class Arrival:
    """One boat due in, with the papers the gate will ask for."""

    kind: str
    reference: str
    arrives_on: date
    owner_id: str
    owner_name: str
    vessel_id: str
    vessel_name: str
    berth_code: str
    insured_until: date | None

    @property
    def has_cover(self) -> bool:
        """Whether the boat's insurance covers the day it arrives."""
        return self.insured_until is not None and self.insured_until >= self.arrives_on

    @property
    def uncovered(self) -> bool:
        return not self.has_cover


@dataclass(frozen=True, slots=True)
class ArrivalReport:
    on: date
    window_days: int
    rows: tuple[Arrival, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def uncovered(self) -> tuple[Arrival, ...]:
        return tuple(row for row in self.rows if row.uncovered)

    def on_day(self, day: date) -> tuple[Arrival, ...]:
        """The boats due in on one particular day."""
        return tuple(row for row in self.rows if row.arrives_on == day)

    def by_day(self) -> dict[str, int]:
        """How many arrive on each day, in date order."""
        totals: dict[str, int] = {}
        for row in self.rows:
            key = row.arrives_on.isoformat()
            totals[key] = totals.get(key, 0) + 1
        return dict(sorted(totals.items()))


def _cover(connection: sqlite3.Connection) -> dict[str, date]:
    """The day each boat's insurance runs out, for the boats that have a paper on file."""
    rows = connection.execute(
        """
        SELECT vessel_id, expires_on
          FROM vessel_documents
         WHERE kind = 'insurance'
        """
    ).fetchall()
    return {text(row, "vessel_id"): date.fromisoformat(text(row, "expires_on")) for row in rows}


def build_arrival_report(
    connection: sqlite3.Connection, *, on: date, window_days: int = 14
) -> ArrivalReport:
    """Every stay and contract due in inside the window, with the boat's cover beside it."""
    if window_days < 1 or window_days > LONGEST_WINDOW:
        raise ValidationError(
            "an arrival window runs from one day to a season",
            given=window_days,
            longest=LONGEST_WINDOW,
        )
    horizon = on + timedelta(days=window_days)
    rows = connection.execute(
        """
        SELECT 'stay' AS kind, s.id AS reference, s.arrival_date AS arrives_on,
               s.owner_id AS owner_id, o.name AS owner_name, s.vessel_id AS vessel_id,
               v.name AS vessel_name, b.code AS berth_code
          FROM stays s
          JOIN owners o ON o.id = s.owner_id
          JOIN vessels v ON v.id = s.vessel_id
          JOIN berths b ON b.id = s.berth_id
         WHERE s.id IN (SELECT id FROM occupied_stays)
           AND s.arrival_date > ? AND s.arrival_date <= ?
        UNION ALL
        SELECT 'contract', c.id, c.start_date, c.owner_id, o.name, c.vessel_id, v.name, b.code
          FROM contracts c
          JOIN owners o ON o.id = c.owner_id
          JOIN vessels v ON v.id = c.vessel_id
          JOIN berths b ON b.id = c.berth_id
         WHERE (c.status='draft' OR c.id IN (SELECT id FROM billable_contracts
             WHERE start_date<service_end))
           AND c.start_date > ? AND c.start_date <= ?
         ORDER BY arrives_on, vessel_name
        """,
        (
            on.isoformat(),
            horizon.isoformat(),
            on.isoformat(),
            horizon.isoformat(),
        ),
    ).fetchall()
    cover = _cover(connection)
    found = tuple(
        Arrival(
            kind=text(row, "kind"),
            reference=text(row, "reference"),
            arrives_on=date.fromisoformat(text(row, "arrives_on")),
            owner_id=text(row, "owner_id"),
            owner_name=text(row, "owner_name"),
            vessel_id=text(row, "vessel_id"),
            vessel_name=text(row, "vessel_name"),
            berth_code=text(row, "berth_code"),
            insured_until=cover.get(text(row, "vessel_id")),
        )
        for row in rows
    )
    return ArrivalReport(on=on, window_days=window_days, rows=found)


def paper_reference(connection: sqlite3.Connection, vessel_id: str) -> str | None:
    """The policy number on the boat's insurance paper, when the office needs to quote it."""
    row = connection.execute(
        "SELECT reference FROM vessel_documents WHERE vessel_id = ? AND kind = 'insurance'",
        (vessel_id,),
    ).fetchone()
    return None if row is None else opt_text(row, "reference")
