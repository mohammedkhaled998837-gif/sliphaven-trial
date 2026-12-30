"""Closures take a berth, or a whole dock, out of service for a window."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Closure
from sliphaven.store.repositories.common import (
    Audited,
    opt_text,
    require_actor,
    text,
    update_row,
)

_COLUMNS = "id, berth_id, dock_id, start_date, end_date, reason, created_at"


def _to_closure(row: sqlite3.Row) -> Closure:
    return Closure(
        id=text(row, "id"),
        berth_id=opt_text(row, "berth_id"),
        dock_id=opt_text(row, "dock_id"),
        period=DateRange(
            date.fromisoformat(text(row, "start_date")),
            date.fromisoformat(text(row, "end_date")),
        ),
        reason=text(row, "reason"),
        created_at=text(row, "created_at"),
    )


class ClosureRepository(Audited):
    def create(
        self,
        *,
        period: DateRange,
        reason: str,
        berth_id: str | None = None,
        dock_id: str | None = None,
        actor: str,
    ) -> Closure:
        actor = require_actor(actor)
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("a closure needs a reason")
        if (berth_id is None) == (dock_id is None):
            raise ValidationError("a closure covers exactly one berth or one dock")
        if period.days < 1:
            raise ValidationError("a closure must cover at least one day", given=str(period))
        closure = Closure(
            id=new_id("cls", now=self._clock.now()),
            berth_id=berth_id,
            dock_id=dock_id,
            period=period,
            reason=clean_reason,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            f"INSERT INTO closures ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                closure.id,
                closure.berth_id,
                closure.dock_id,
                closure.period.start.isoformat(),
                closure.period.end.isoformat(),
                closure.reason,
                closure.created_at,
            ),
        )
        self.audit(
            "closure.create",
            "closure",
            closure.id,
            {
                "berth_id": berth_id,
                "dock_id": dock_id,
                "period": str(period),
                "reason": clean_reason,
            },
            actor=actor,
        )
        return closure

    def get(self, closure_id: str) -> Closure:
        row = self._row(f"SELECT {_COLUMNS} FROM closures WHERE id = ?", (closure_id,))
        if row is None:
            raise NotFoundError("no closure with that id", closure_id=closure_id)
        return _to_closure(row)

    def list_all(self) -> list[Closure]:
        rows = self._rows(f"SELECT {_COLUMNS} FROM closures ORDER BY start_date, id")
        return [_to_closure(row) for row in rows]

    def extend(self, closure_id: str, new_end: date, *, actor: str) -> Closure:
        """Push a closure's last day out, because the work overran.

        A pontoon job that runs three days long is the normal case, not the exception. Extending
        keeps the same closure with the same reason on the record rather than removing it and
        writing a second one, so the file still reads as one job that took longer.
        """
        actor = require_actor(actor)
        closure = self.get(closure_id)
        if new_end <= closure.period.end:
            raise ValidationError(
                "an extension has to move the last day out",
                current=closure.period.end.isoformat(),
                given=new_end.isoformat(),
            )
        update_row(
            self._connection,
            "closures",
            key={"id": closure_id},
            values={"end_date": new_end.isoformat()},
        )
        self.audit(
            "closure.extend",
            "closure",
            closure_id,
            {"was": closure.period.end.isoformat(), "now": new_end.isoformat()},
            actor=actor,
        )
        return self.get(closure_id)

    def remove(self, closure_id: str, *, actor: str) -> None:
        actor = require_actor(actor)
        closure = self.get(closure_id)
        self._connection.execute("DELETE FROM closures WHERE id = ?", (closure_id,))
        self.audit(
            "closure.remove",
            "closure",
            closure_id,
            {
                "berth_id": closure.berth_id,
                "dock_id": closure.dock_id,
                "period": str(closure.period),
            },
            actor=actor,
        )
