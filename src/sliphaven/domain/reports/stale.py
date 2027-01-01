"""The work that fell through the cracks.

Three things go quiet in a marina office: a contract that was drafted and never
activated, a booking whose arrival date passed without anyone checking the boat
in, and an offer nobody answered. None of them shows up on a report about money
or berths, and all three block a berth or a decision, so they are gathered here.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class StaleItem:
    kind: str
    subject_id: str
    since: date
    detail: str

    def days_since(self, day: date) -> int:
        return max(0, (day - self.since).days)


@dataclass(frozen=True, slots=True)
class StaleReport:
    day: date
    items: tuple[StaleItem, ...]

    @property
    def count(self) -> int:
        return len(self.items)

    def of_kind(self, kind: str) -> tuple[StaleItem, ...]:
        return tuple(item for item in self.items if item.kind == kind)

    @property
    def oldest(self) -> StaleItem | None:
        return min(self.items, key=lambda item: item.since, default=None)


def build_stale_report(
    connection: sqlite3.Connection, day: date, *, offer_days: int = 7
) -> StaleReport:
    """Draft contracts, un-checked-in bookings, unanswered offers and lapsed cover."""
    if offer_days < 1:
        raise ValidationError("an offer window needs at least one day")
    items: list[StaleItem] = []
    for row in connection.execute(
        "SELECT c.id AS id, c.start_date AS since, b.code AS berth "
        "FROM contracts c JOIN berths b ON b.id = c.berth_id "
        "WHERE c.status = 'draft' AND c.start_date < ?",
        (day.isoformat(),),
    ).fetchall():
        items.append(
            StaleItem(
                kind="contract",
                subject_id=text(row, "id"),
                since=date.fromisoformat(text(row, "since")),
                detail=f"draft for berth {text(row, 'berth')} was never activated",
            )
        )
    for row in connection.execute(
        "SELECT s.id AS id, s.arrival_date AS since, b.code AS berth "
        "FROM stays s JOIN berths b ON b.id = s.berth_id "
        "WHERE s.status = 'planned' AND s.arrival_date < ?",
        (day.isoformat(),),
    ).fetchall():
        items.append(
            StaleItem(
                kind="stay",
                subject_id=text(row, "id"),
                since=date.fromisoformat(text(row, "since")),
                detail=f"berth {text(row, 'berth')} never checked in",
            )
        )
    cutoff = (day - timedelta(days=offer_days)).isoformat()
    for row in connection.execute(
        "SELECT w.id AS id, w.offered_on AS since, o.name AS owner "
        "FROM waitlist_entries w JOIN owners o ON o.id = w.owner_id "
        "WHERE w.status = 'offered' AND w.offered_on IS NOT NULL AND w.offered_on <= ?",
        (cutoff,),
    ).fetchall():
        items.append(
            StaleItem(
                kind="offer",
                subject_id=text(row, "id"),
                since=date.fromisoformat(text(row, "since")),
                detail=f"offer to {text(row, 'owner')} went unanswered",
            )
        )
    for row in connection.execute(
        "SELECT v.id AS id, v.name AS vessel, d.kind AS kind, d.expires_on AS since "
        "FROM vessel_documents d JOIN vessels v ON v.id = d.vessel_id "
        "WHERE d.kind = 'insurance' AND d.expires_on < ? "
        "  AND (v.id IN (SELECT vessel_id FROM occupied_stays WHERE status<>'planned' "
        "          AND arrival_date<=? AND service_end>?) "
        "    OR v.id IN (SELECT vessel_id FROM billable_contracts WHERE start_date<=? "
        "          AND service_end>?)) ",
        (day.isoformat(),) + (day.isoformat(),) * 4,
    ).fetchall():
        items.append(
            StaleItem(
                kind="papers",
                subject_id=text(row, "id"),
                since=date.fromisoformat(text(row, "since")),
                detail=f"{text(row, 'vessel')} is on the water with lapsed insurance",
            )
        )
    items.sort(key=lambda item: (item.since, item.kind))
    return StaleReport(day=day, items=tuple(items))
