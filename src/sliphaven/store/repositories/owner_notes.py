"""What the office was told, kept against the owner it was told about."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import OwnerNote
from sliphaven.store.repositories.common import (
    Audited,
    now_iso,
    opt_text,
    require_actor,
    text,
    update_row,
)

_COLUMNS = "id, owner_id, noted_on, author, body, created_at, pinned, due_on, done_on"


def like_pattern(needle: str) -> str:
    """A LIKE pattern that treats the percent and underscore in the search as plain characters."""
    escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


#: A note that says nothing is worse than no note: it takes the space and answers nothing.
SHORTEST = 4


def _to_note(row: sqlite3.Row) -> OwnerNote:
    return OwnerNote(
        id=text(row, "id"),
        owner_id=text(row, "owner_id"),
        noted_on=date.fromisoformat(text(row, "noted_on")),
        author=text(row, "author"),
        body=text(row, "body"),
        created_at=text(row, "created_at"),
        pinned=bool(row["pinned"]),
        due_on=_opt_day(row, "due_on"),
        done_on=_opt_day(row, "done_on"),
    )


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


class OwnerNoteRepository(Audited):
    def add(
        self,
        *,
        owner_id: str,
        noted_on: date,
        body: str,
        actor: str,
        due_on: date | None = None,
    ) -> OwnerNote:
        """Write one note against an owner, with the day somebody has to come back to it."""
        actor = require_actor(actor)
        clean = body.strip()
        if len(clean) < SHORTEST:
            raise ValidationError("a note has to say something", given=clean, shortest=SHORTEST)
        if due_on is not None and due_on < noted_on:
            raise ValidationError(
                "a follow-up cannot come before the note was written",
                noted_on=noted_on.isoformat(),
                due_on=due_on.isoformat(),
            )
        note = OwnerNote(
            id=new_id("note", now=self._clock.now()),
            owner_id=owner_id,
            noted_on=noted_on,
            author=actor,
            body=clean,
            created_at=now_iso(self._clock),
            due_on=due_on,
        )
        self._connection.execute(
            "INSERT INTO owner_notes (id, owner_id, noted_on, author, body, created_at, pinned,"
            " due_on) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
            (
                note.id,
                note.owner_id,
                note.noted_on.isoformat(),
                note.author,
                note.body,
                note.created_at,
                None if due_on is None else due_on.isoformat(),
            ),
        )
        self.audit(
            "owner.note",
            "owner",
            owner_id,
            {
                "noted_on": noted_on.isoformat(),
                "due_on": None if due_on is None else due_on.isoformat(),
            },
            actor=actor,
        )
        return note

    def for_owner(self, owner_id: str) -> list[OwnerNote]:
        """Every note against one owner, newest first."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM owner_notes WHERE owner_id = ?"
            " ORDER BY pinned DESC, noted_on DESC, created_at DESC",
            (owner_id,),
        )
        return [_to_note(row) for row in rows]

    def amend(self, *, note_id: str, body: str, actor: str) -> OwnerNote:
        """Rewrite what a note says, keeping the audit row that says it changed."""
        actor = require_actor(actor)
        note = self.get(note_id)
        clean = body.strip()
        if len(clean) < SHORTEST:
            raise ValidationError("a note has to say something", given=clean, shortest=SHORTEST)
        if clean == note.body:
            raise ValidationError("the note already says that", note_id=note_id)
        self._connection.execute("UPDATE owner_notes SET body = ? WHERE id = ?", (clean, note_id))
        self.audit(
            "owner.note.amend",
            "owner",
            note.owner_id,
            {"note": note_id, "was": note.body, "now": clean},
            actor=actor,
        )
        return self.get(note_id)

    def remove(self, *, note_id: str, actor: str) -> OwnerNote:
        """Take a note off the account; the audit row keeps the fact that it was there."""
        actor = require_actor(actor)
        note = self.get(note_id)
        self._connection.execute("DELETE FROM owner_notes WHERE id = ?", (note_id,))
        self.audit(
            "owner.note.remove",
            "owner",
            note.owner_id,
            {"note": note_id, "noted_on": note.noted_on.isoformat(), "body": note.body},
            actor=actor,
        )
        return note

    def search(self, needle: str, *, limit: int = 50) -> list[tuple[OwnerNote, str]]:
        """Every note that mentions a word, newest first, with the owner it belongs to."""
        clean = needle.strip()
        if len(clean) < 2:
            raise ValidationError("a search needs at least two characters", given=clean)
        rows = self._rows(
            "SELECT n.id AS id, n.owner_id AS owner_id, n.noted_on AS noted_on,"
            " n.author AS author, n.body AS body, n.created_at AS created_at,"
            " n.pinned AS pinned, n.due_on AS due_on, n.done_on AS done_on,"
            " o.name AS owner_name"
            " FROM owner_notes n JOIN owners o ON o.id = n.owner_id"
            " WHERE n.body LIKE ? ESCAPE '\\'"
            " ORDER BY n.pinned DESC, n.noted_on DESC, n.created_at DESC LIMIT ?",
            (like_pattern(clean), limit),
        )
        return [(_to_note(row), text(row, "owner_name")) for row in rows]

    def all_notes(self, *, since: date | None = None) -> list[tuple[OwnerNote, str]]:
        """Every note on file, newest first, with the owner it belongs to."""
        rows = self._rows(
            "SELECT n.id AS id, n.owner_id AS owner_id, n.noted_on AS noted_on,"
            " n.author AS author, n.body AS body, n.created_at AS created_at,"
            " n.pinned AS pinned, n.due_on AS due_on, n.done_on AS done_on,"
            " o.name AS owner_name"
            " FROM owner_notes n JOIN owners o ON o.id = n.owner_id"
            " WHERE (? IS NULL OR n.noted_on >= ?)"
            " ORDER BY n.pinned DESC, n.noted_on DESC, n.created_at DESC",
            (
                None if since is None else since.isoformat(),
                None if since is None else since.isoformat(),
            ),
        )
        return [(_to_note(row), text(row, "owner_name")) for row in rows]

    def due(self, *, on: date, within: int = 0) -> list[tuple[OwnerNote, str]]:
        """Follow-ups that have come, or are about to, with the owner each belongs to."""
        horizon = date.fromordinal(on.toordinal() + within)
        rows = self._rows(
            f"SELECT n.{_COLUMNS.replace(', ', ', n.')}, o.name AS owner_name"
            " FROM owner_notes n JOIN owners o ON o.id = n.owner_id"
            " WHERE n.done_on IS NULL AND n.due_on IS NOT NULL AND n.due_on <= ?"
            " ORDER BY n.due_on, o.name",
            (horizon.isoformat(),),
        )
        return [(_to_note(row), text(row, "owner_name")) for row in rows]

    def finish(self, note_id: str, *, on: date, actor: str) -> OwnerNote:
        """Mark the follow-up on a note as done, on the day it was actually done."""
        actor = require_actor(actor)
        note = self.get(note_id)
        if not note.has_follow_up:
            raise ValidationError("that note has no follow-up on it", note=note_id)
        if note.done_on is not None:
            raise ValidationError(
                "that follow-up was already done", note=note_id, on=note.done_on.isoformat()
            )
        if note.due_on is not None and on < note.due_on:
            raise ValidationError(
                "a follow-up cannot be done before the day it was set for",
                note=note_id,
                due_on=note.due_on.isoformat(),
            )
        update_row(
            self._connection, "owner_notes", key={"id": note_id}, values={"done_on": on.isoformat()}
        )
        self.audit(
            "owner.note_done",
            "owner",
            note.owner_id,
            {"note": note_id, "on": on.isoformat()},
            actor=actor,
        )
        return self.get(note_id)

    def pin(self, note_id: str, *, pinned: bool, actor: str) -> OwnerNote:
        """Lift a note to the top of the account, or put it back where its date puts it.

        Some notes are for whoever answers the phone rather than for the next reader of the history:
        do not take a cheque, the berth is sublet, the owner asked not to be rung on Fridays. A pin
        lifts one without changing the day it was written.
        """
        actor = require_actor(actor)
        note = self.get(note_id)
        if note.pinned == pinned:
            raise ValidationError(
                "that note is already pinned" if pinned else "that note is not pinned",
                note=note_id,
            )
        update_row(
            self._connection,
            "owner_notes",
            key={"id": note_id},
            values={"pinned": 1 if pinned else 0},
        )
        self.audit(
            "owner.note.pin" if pinned else "owner.note.unpin",
            "owner",
            note.owner_id,
            {"note": note_id},
            actor=actor,
        )
        return self.get(note_id)

    def get(self, note_id: str) -> OwnerNote:
        row = self._row(f"SELECT {_COLUMNS} FROM owner_notes WHERE id = ?", (note_id,))
        if row is None:
            raise NotFoundError("no note with that id", note_id=note_id)
        return _to_note(row)
