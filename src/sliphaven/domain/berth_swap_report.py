"""Every trade of berths in a window, read back out of the trail.

A swap writes two moves in one transaction, and a trail of two moves says nothing about them
being one decision: the yard reads it as two boats that happened to move on the same afternoon. So
the swap records its own event with both contracts on it, and this reads those events back as the
trades they were, for the office that has to explain to an owner why the boat is not where they
left it.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.spec.entities import AuditEvent
from sliphaven.store.repositories.audit import AuditRepository

#: The event a trade writes, and the only one this report reads.
SWAP_ACTION = "berth.swap"

#: A window wider than this is a season of the yard, not a question about one move.
LONGEST_WINDOW_DAYS = 400


@dataclass(frozen=True, slots=True)
class TradeRow:
    """One trade: the day, who did it, and the two boats that changed places."""

    at: str
    actor: str
    first_vessel: str
    first_from: str
    first_to: str
    second_vessel: str
    second_from: str
    second_to: str

    @property
    def day(self) -> str:
        """The calendar day the trade happened on."""
        return self.at[:10]


@dataclass(frozen=True, slots=True)
class TradeReport:
    """Every trade in a window, oldest first."""

    start: date
    end: date
    rows: tuple[TradeRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def berths(self) -> int:
        """How many berths changed hands, counting each side of each trade once."""
        return len({code for row in self.rows for code in (row.first_from, row.second_from)})


def build_trade_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> TradeReport:
    """Read the trades recorded between two days out of the trail."""
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    if (end - start).days > LONGEST_WINDOW_DAYS:
        raise ValidationError(
            "that window is longer than a season of trades",
            given=(end - start).days,
            longest=LONGEST_WINDOW_DAYS,
        )
    events = AuditRepository(connection, clock).between(
        datetime.combine(start, time.min).isoformat(),
        datetime.combine(end, time.min).isoformat(),
    )
    rows = tuple(row for row in (_to_row(event) for event in events) if row is not None)
    return TradeReport(start=start, end=end, rows=rows)


def _to_row(event: AuditEvent) -> TradeRow | None:
    """One trade out of one event, or nothing when the event is something else."""
    if event.action != SWAP_ACTION:
        return None
    detail = json.loads(event.detail) if event.detail else {}
    return TradeRow(
        at=event.at,
        actor=event.actor,
        first_vessel=str(detail.get("first_vessel", "")),
        first_from=str(detail.get("first_from", "")),
        first_to=str(detail.get("first_to", "")),
        second_vessel=str(detail.get("second_vessel", "")),
        second_from=str(detail.get("second_from", "")),
        second_to=str(detail.get("second_to", "")),
    )
