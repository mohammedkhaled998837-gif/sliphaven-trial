"""What the office did, read back as counts rather than a list.

Every command that changes something writes an audit event. Read one by one they are a trail; read
as counts they answer the question an owner or an accountant asks: who was working, what did they
do most of, and on which day did the most happen.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.periods import DateRange
from sliphaven.store.repositories.audit import AuditRepository


@dataclass(frozen=True, slots=True)
class ActorWork:
    """One actor and what they did in the window."""

    actor: str
    events: int
    actions: tuple[tuple[str, int], ...]

    @property
    def busiest(self) -> str:
        return self.actions[0][0] if self.actions else "-"


@dataclass(frozen=True, slots=True)
class AuditSummary:
    period: DateRange
    rows: tuple[ActorWork, ...]
    by_day: tuple[tuple[str, int], ...]

    @property
    def events(self) -> int:
        return sum(row.events for row in self.rows)

    @property
    def actors(self) -> tuple[str, ...]:
        return tuple(row.actor for row in self.rows)

    @property
    def busiest_day(self) -> tuple[str, int] | None:
        return max(self.by_day, key=lambda pair: pair[1]) if self.by_day else None


def build_audit_summary(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> AuditSummary:
    """Who did what in the window, and how the work fell across the days."""
    events = AuditRepository(connection, clock).between(
        f"{period.start.isoformat()}T00:00:00", f"{period.end.isoformat()}T00:00:00"
    )
    per_actor: dict[str, Counter[str]] = {}
    per_day: Counter[str] = Counter()
    for event in events:
        per_actor.setdefault(event.actor, Counter())[event.action] += 1
        per_day[event.at[:10]] += 1
    rows = [
        ActorWork(
            actor=actor,
            events=sum(actions.values()),
            actions=tuple(actions.most_common()),
        )
        for actor, actions in per_actor.items()
    ]
    rows.sort(key=lambda row: (-row.events, row.actor))
    return AuditSummary(period=period, rows=tuple(rows), by_day=tuple(sorted(per_day.items())))
