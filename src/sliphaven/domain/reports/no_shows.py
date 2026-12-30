"""Bookings that never arrived, read back from the record the office wrote at the time.

A no-show is not a cancellation: the boat held a berth for a night nobody used and the marina
charged for it. The list is what tells the office whether the deposit and the first-night charge
are doing their job, or whether the bookings are being taken too easily.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class NoShow:
    """One booking that never arrived."""

    stay_id: str
    on: date
    due: date | None
    nights_booked: int
    charged: Money
    invoice_number: str
    actor: str

    @property
    def nights_lost(self) -> int:
        """Nights that were held and not slept in, the first one being the one that was charged."""
        return max(0, self.nights_booked - 1)


@dataclass(frozen=True, slots=True)
class NoShowReport:
    period: DateRange
    rows: tuple[NoShow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def charged(self) -> Money:
        return Money.sum(row.charged for row in self.rows)

    @property
    def nights_lost(self) -> int:
        return sum(row.nights_lost for row in self.rows)


_EVENTS = (
    "SELECT at, entity_id, actor, detail FROM audit_events "
    "WHERE action = 'stay.no_show' AND at >= ? AND at < ? ORDER BY at"
)


def build_no_show_report(connection: sqlite3.Connection, period: DateRange) -> NoShowReport:
    """Every no-show recorded inside the window, oldest first."""
    rows = connection.execute(
        _EVENTS, (f"{period.start.isoformat()}T00:00:00", f"{period.end.isoformat()}T00:00:00")
    ).fetchall()
    found: list[NoShow] = []
    for row in rows:
        detail = json.loads(text(row, "detail") or "{}")
        due = detail.get("due")
        found.append(
            NoShow(
                stay_id=text(row, "entity_id"),
                on=date.fromisoformat(text(row, "at")[:10]),
                due=date.fromisoformat(due) if isinstance(due, str) else None,
                nights_booked=int(detail.get("nights_booked", 0)),
                charged=Money(int(detail.get("charged_cents", 0))),
                invoice_number=str(detail.get("invoice", "")),
                actor=text(row, "actor"),
            )
        )
    return NoShowReport(period=period, rows=tuple(found))
