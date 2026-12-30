"""The waiting list: who wants a berth of a class, and since when."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import WaitlistEntry
from sliphaven.spec.enums import BerthClass, WaitlistStatus
from sliphaven.store.repositories.common import Audited, integer, require_actor, text

_COLUMNS = (
    "id, vessel_id, owner_id, berth_class, min_length_mm, requested_from, priority, "
    "status, created_at, offered_on"
)


def _to_entry(row: sqlite3.Row) -> WaitlistEntry:
    return WaitlistEntry(
        id=text(row, "id"),
        vessel_id=text(row, "vessel_id"),
        owner_id=text(row, "owner_id"),
        berth_class=BerthClass.parse(text(row, "berth_class")),
        min_length_mm=integer(row, "min_length_mm"),
        requested_from=date.fromisoformat(text(row, "requested_from")),
        priority=integer(row, "priority"),
        status=WaitlistStatus.parse(text(row, "status")),
        created_at=text(row, "created_at"),
        offered_on=_optional_date(row, "offered_on"),
    )


def _optional_date(row: sqlite3.Row, column: str) -> date | None:
    raw = row[column]
    return None if raw in (None, "") else date.fromisoformat(str(raw))


class WaitlistRepository(Audited):
    def add(
        self,
        *,
        vessel_id: str,
        owner_id: str,
        berth_class: BerthClass,
        min_length_mm: int,
        requested_from: date,
        priority: int,
        actor: str,
    ) -> WaitlistEntry:
        actor = require_actor(actor)
        if min_length_mm < 0:
            raise ValidationError("minimum length cannot be negative", given=min_length_mm)
        if priority < 0:
            raise ValidationError("priority cannot be negative", given=priority)
        entry = WaitlistEntry(
            id=new_id("wlt", now=self._clock.now()),
            vessel_id=vessel_id,
            owner_id=owner_id,
            berth_class=berth_class,
            min_length_mm=min_length_mm,
            requested_from=requested_from,
            priority=priority,
            status=WaitlistStatus.WAITING,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            f"INSERT INTO waitlist_entries ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry.id,
                entry.vessel_id,
                entry.owner_id,
                entry.berth_class.value,
                entry.min_length_mm,
                entry.requested_from.isoformat(),
                entry.priority,
                entry.status.value,
                entry.created_at,
                None,
            ),
        )
        self.audit(
            "waitlist.add",
            "waitlist_entry",
            entry.id,
            {"class": berth_class.value, "priority": priority},
            actor=actor,
        )
        return entry

    def get(self, entry_id: str) -> WaitlistEntry:
        row = self._row(f"SELECT {_COLUMNS} FROM waitlist_entries WHERE id = ?", (entry_id,))
        if row is None:
            raise NotFoundError("no waiting list entry with that id", entry_id=entry_id)
        return _to_entry(row)

    def list_waiting(self, berth_class: BerthClass | None = None) -> list[WaitlistEntry]:
        if berth_class is None:
            rows = self._rows(
                f"SELECT {_COLUMNS} FROM waitlist_entries WHERE status = 'waiting' "
                "ORDER BY priority DESC, requested_from, id"
            )
        else:
            rows = self._rows(
                f"SELECT {_COLUMNS} FROM waitlist_entries "
                "WHERE status = 'waiting' AND berth_class = ? "
                "ORDER BY priority DESC, requested_from, id",
                (berth_class.value,),
            )
        return [_to_entry(row) for row in rows]

    def lapsed_offers(self, on: date, *, days: int) -> list[WaitlistEntry]:
        """Entries whose offer was made more than ``days`` before ``on``."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM waitlist_entries "
            "WHERE status = ? AND offered_on IS NOT NULL AND offered_on <= ? "
            "ORDER BY offered_on, requested_from",
            (WaitlistStatus.OFFERED.value, (on - timedelta(days=days)).isoformat()),
        )
        return [_to_entry(row) for row in rows]

    def set_status(self, entry_id: str, status: WaitlistStatus, *, actor: str) -> WaitlistEntry:
        """Move the entry; an offer records the day it was made."""
        actor = require_actor(actor)
        entry = self.get(entry_id)
        if entry.status is status:
            return entry
        offered_on = self._clock.today().isoformat() if status is WaitlistStatus.OFFERED else None
        self._connection.execute(
            "UPDATE waitlist_entries SET status = ?, offered_on = ? WHERE id = ?",
            (status.value, offered_on, entry_id),
        )
        self.audit(
            "waitlist.status",
            "waitlist_entry",
            entry_id,
            {"from": entry.status.value, "to": status.value},
            actor=actor,
        )
        return self.get(entry_id)
