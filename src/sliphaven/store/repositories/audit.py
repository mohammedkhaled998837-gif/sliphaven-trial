"""Reading the audit trail back: who changed what, and when."""

from __future__ import annotations

import sqlite3

from sliphaven.errors import ValidationError
from sliphaven.spec.entities import AuditEvent
from sliphaven.store.repositories.common import Audited, text

_COLUMNS = "id, at, actor, action, entity, entity_id, detail"


def _to_event(row: sqlite3.Row) -> AuditEvent:
    return AuditEvent(
        id=text(row, "id"),
        at=text(row, "at"),
        actor=text(row, "actor"),
        action=text(row, "action"),
        entity=text(row, "entity"),
        entity_id=text(row, "entity_id"),
        detail=text(row, "detail"),
    )


class AuditRepository(Audited):
    def recent(self, limit: int = 50) -> list[AuditEvent]:
        if limit < 1:
            raise ValidationError("a limit must be positive", given=limit)
        rows = self._rows(
            # rowid is the insertion order: two events in the same microsecond
            # still come back newest first.
            f"SELECT {_COLUMNS} FROM audit_events ORDER BY at DESC, rowid DESC LIMIT ?",
            (limit,),
        )
        return [_to_event(row) for row in rows]

    def for_entity(self, entity: str, entity_id: str) -> list[AuditEvent]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM audit_events WHERE entity = ? AND entity_id = ? "
            "ORDER BY at, rowid",
            (entity, entity_id),
        )
        return [_to_event(row) for row in rows]

    def between(self, start: str, end: str) -> list[AuditEvent]:
        """Every event recorded in a window, oldest first, for an export."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM audit_events WHERE at >= ? AND at < ? ORDER BY at, rowid",
            (start, end),
        )
        return [_to_event(row) for row in rows]
