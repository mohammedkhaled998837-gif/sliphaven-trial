"""The dock walk and what was found on it."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Finding, FindingNote, Inspection
from sliphaven.store.repositories.common import (
    Audited,
    opt_text,
    require_actor,
    text,
    update_row,
)

_INSPECTION_COLUMNS = "id, walked_on, walked_by, dock_id, note, created_at"

_FINDING_COLUMNS = (
    "id, inspection_id, berth_id, severity, summary, raised_on, closed_on,"
    " work_order_id, closed_note, created_at, times_back, reopened_on, reopen_note"
)

#: The three things a walk can record, and nothing in between.
SEVERITIES = ("note", "watch", "urgent")


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


def _to_inspection(row: sqlite3.Row) -> Inspection:
    return Inspection(
        id=text(row, "id"),
        walked_on=date.fromisoformat(text(row, "walked_on")),
        walked_by=text(row, "walked_by"),
        dock_id=opt_text(row, "dock_id"),
        note=opt_text(row, "note") or "",
        created_at=text(row, "created_at"),
    )


def _to_finding(row: sqlite3.Row) -> Finding:
    return Finding(
        id=text(row, "id"),
        inspection_id=text(row, "inspection_id"),
        berth_id=text(row, "berth_id"),
        severity=text(row, "severity"),
        summary=text(row, "summary"),
        raised_on=date.fromisoformat(text(row, "raised_on")),
        closed_on=_opt_day(row, "closed_on"),
        work_order_id=opt_text(row, "work_order_id"),
        closed_note=opt_text(row, "closed_note") or "",
        created_at=text(row, "created_at"),
        times_back=int(row["times_back"]),
        reopened_on=_opt_day(row, "reopened_on"),
        reopen_note=opt_text(row, "reopen_note") or "",
    )


class InspectionRepository(Audited):
    def create(
        self,
        *,
        walked_on: date,
        walked_by: str,
        dock_id: str | None,
        note: str,
        actor: str,
    ) -> Inspection:
        """Record a walk round the pontoons."""
        actor = require_actor(actor)
        clean = walked_by.strip()
        if len(clean) < 2:
            raise ValidationError("a walk needs the name of who did it", given=clean)
        inspection = Inspection(
            id=new_id("ins", now=self._clock.now()),
            walked_on=walked_on,
            walked_by=clean,
            dock_id=dock_id,
            note=note.strip(),
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO inspections (id, walked_on, walked_by, dock_id, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                inspection.id,
                inspection.walked_on.isoformat(),
                inspection.walked_by,
                inspection.dock_id,
                inspection.note or None,
                inspection.created_at,
            ),
        )
        self.audit("berth.inspection", "inspection", inspection.id, {"by": clean}, actor=actor)
        return inspection

    def get(self, inspection_id: str) -> Inspection:
        row = self._row(
            f"SELECT {_INSPECTION_COLUMNS} FROM inspections WHERE id = ?", (inspection_id,)
        )
        if row is None:
            raise NotFoundError("no walk with that id", inspection=inspection_id)
        return _to_inspection(row)

    def between(self, start: date, end: date) -> list[Inspection]:
        rows = self._rows(
            f"SELECT {_INSPECTION_COLUMNS} FROM inspections"
            " WHERE walked_on >= ? AND walked_on < ? ORDER BY walked_on, created_at",
            (start.isoformat(), end.isoformat()),
        )
        return [_to_inspection(row) for row in rows]

    def last_walked_by_dock(self) -> dict[str | None, date]:
        """The last walk of each dock, with ``None`` holding the walks of the whole yard."""
        rows = self._rows(
            "SELECT dock_id, MAX(walked_on) AS walked_on FROM inspections GROUP BY dock_id"
        )
        return {row["dock_id"]: date.fromisoformat(text(row, "walked_on")) for row in rows}


class FindingRepository(Audited):
    def raise_finding(
        self,
        *,
        inspection_id: str,
        berth_id: str,
        severity: str,
        summary: str,
        raised_on: date,
        actor: str,
    ) -> Finding:
        """Write down one thing wrong on a berth."""
        actor = require_actor(actor)
        if severity not in SEVERITIES:
            raise ValidationError("that is not a severity a walk records", given=severity)
        clean = summary.strip()
        if len(clean) < 3:
            raise ValidationError("a finding needs to say what is wrong", given=clean)
        finding = Finding(
            id=new_id("fnd", now=self._clock.now()),
            inspection_id=inspection_id,
            berth_id=berth_id,
            severity=severity,
            summary=clean,
            raised_on=raised_on,
            closed_on=None,
            work_order_id=None,
            closed_note="",
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO findings (id, inspection_id, berth_id, severity, summary, raised_on,"
            " closed_on, work_order_id, closed_note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?)",
            (
                finding.id,
                finding.inspection_id,
                finding.berth_id,
                finding.severity,
                finding.summary,
                finding.raised_on.isoformat(),
                finding.created_at,
            ),
        )
        self.audit(
            "berth.finding",
            "berth",
            berth_id,
            {"severity": severity, "summary": clean},
            actor=actor,
        )
        return finding

    def get(self, finding_id: str) -> Finding:
        row = self._row(f"SELECT {_FINDING_COLUMNS} FROM findings WHERE id = ?", (finding_id,))
        if row is None:
            raise NotFoundError("no finding with that id", finding=finding_id)
        return _to_finding(row)

    def for_berth(self, berth_id: str) -> list[Finding]:
        rows = self._rows(
            f"SELECT {_FINDING_COLUMNS} FROM findings WHERE berth_id = ?"
            " ORDER BY raised_on, created_at",
            (berth_id,),
        )
        return [_to_finding(row) for row in rows]

    def for_inspection(self, inspection_id: str) -> list[Finding]:
        """Everything one walk found, worst first."""
        rows = self._rows(
            f"SELECT {_FINDING_COLUMNS} FROM findings WHERE inspection_id = ?"
            " ORDER BY CASE severity WHEN 'urgent' THEN 0 WHEN 'watch' THEN 1 ELSE 2 END,"
            " raised_on",
            (inspection_id,),
        )
        return [_to_finding(row) for row in rows]

    def open_findings(self) -> list[Finding]:
        """Everything still standing, the worst first and the oldest first within a severity."""
        rows = self._rows(
            f"SELECT {_FINDING_COLUMNS} FROM findings WHERE closed_on IS NULL"
            " ORDER BY CASE severity WHEN 'urgent' THEN 0 WHEN 'watch' THEN 1 ELSE 2 END, raised_on"
        )
        return [_to_finding(row) for row in rows]

    def between(self, start: date, end: date) -> list[Finding]:
        rows = self._rows(
            f"SELECT {_FINDING_COLUMNS} FROM findings WHERE raised_on >= ? AND raised_on < ?"
            " ORDER BY raised_on, created_at",
            (start.isoformat(), end.isoformat()),
        )
        return [_to_finding(row) for row in rows]

    def attach_work_order(self, finding_id: str, work_order_id: str, *, actor: str) -> Finding:
        """Point a finding at the job raised to fix it."""
        actor = require_actor(actor)
        finding = self.get(finding_id)
        if finding.work_order_id is not None:
            raise ConflictError("that finding already has a job on it", finding=finding_id)
        update_row(
            self._connection,
            "findings",
            key={"id": finding_id},
            values={"work_order_id": work_order_id},
        )
        self.audit(
            "berth.finding_job",
            "berth",
            finding.berth_id,
            {"work_order": work_order_id},
            actor=actor,
        )
        return self.get(finding_id)

    def close(
        self,
        finding_id: str,
        *,
        on: date,
        note: str,
        work_order_id: str | None,
        actor: str,
    ) -> Finding:
        """Close a finding, saying what was done or which job fixed it."""
        actor = require_actor(actor)
        finding = self.get(finding_id)
        if not finding.open:
            raise ConflictError("that finding is already closed", finding=finding_id)
        clean = note.strip()
        if not clean and work_order_id is None:
            raise ValidationError(
                "closing a finding needs what was done, or the job that did it", finding=finding_id
            )
        update_row(
            self._connection,
            "findings",
            key={"id": finding_id},
            values={
                "closed_on": on.isoformat(),
                "closed_note": clean or None,
                "work_order_id": work_order_id,
            },
        )
        self.audit(
            "berth.finding_closed",
            "berth",
            finding.berth_id,
            {"on": on.isoformat(), "work_order": work_order_id},
            actor=actor,
        )
        return self.get(finding_id)

    def reopen(self, finding_id: str, *, on: date, note: str, actor: str) -> Finding:
        """Put a closed finding back on the standing list, saying why it came back."""
        actor = require_actor(actor)
        finding = self.get(finding_id)
        if finding.open:
            raise ConflictError("that finding is still standing", finding=finding_id)
        if finding.reopened_on is not None and on < finding.reopened_on:
            raise ValidationError(
                "a finding cannot come back before the last time it came back",
                finding=finding_id,
            )
        clean = note.strip()
        if len(clean) < 3:
            raise ValidationError("say why it came back", given=clean)
        update_row(
            self._connection,
            "findings",
            key={"id": finding_id},
            values={
                "closed_on": None,
                "times_back": finding.times_back + 1,
                "reopened_on": on.isoformat(),
                "reopen_note": clean,
            },
        )
        self.audit(
            "berth.finding_reopened",
            "berth",
            finding.berth_id,
            {"on": on.isoformat(), "why": clean, "times_back": finding.times_back + 1},
            actor=actor,
        )
        return self.get(finding_id)


_NOTE_COLUMNS = "id, finding_id, noted_on, author, body, created_at"


def _to_note(row: sqlite3.Row) -> FindingNote:
    return FindingNote(
        id=text(row, "id"),
        finding_id=text(row, "finding_id"),
        noted_on=date.fromisoformat(text(row, "noted_on")),
        author=text(row, "author"),
        body=text(row, "body"),
        created_at=text(row, "created_at"),
    )


class FindingNoteRepository(Audited):
    """What was said about a finding while it stood."""

    def add(self, finding_id: str, *, on: date, body: str, actor: str) -> FindingNote:
        """Write down what came back about a finding, without closing it."""
        actor = require_actor(actor)
        clean = body.strip()
        if len(clean) < 3:
            raise ValidationError("a note has to say something", given=clean)
        FindingRepository(self._connection, self._clock).get(finding_id)
        note = FindingNote(
            id=new_id("fnt", now=self._clock.now()),
            finding_id=finding_id,
            noted_on=on,
            author=actor,
            body=clean,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO finding_notes (id, finding_id, noted_on, author, body, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                note.id,
                finding_id,
                on.isoformat(),
                actor,
                clean,
                note.created_at,
            ),
        )
        self.audit("berth.finding_note", "finding", finding_id, {"on": on.isoformat()}, actor=actor)
        return note

    def for_finding(self, finding_id: str) -> list[FindingNote]:
        """Every note on one finding, oldest first, because that is how the story reads."""
        rows = self._rows(
            f"SELECT {_NOTE_COLUMNS} FROM finding_notes WHERE finding_id = ?"
            " ORDER BY noted_on, created_at",
            (finding_id,),
        )
        return [_to_note(row) for row in rows]
