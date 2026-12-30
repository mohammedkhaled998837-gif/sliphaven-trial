"""What the office was told lately, across every account.

A note is written for the person who opens the account next, but the notes also add up to a
briefing: what owners asked for this week, who was promised what, and which complaint came up twice.
The report reads them newest first with the owner's name beside each.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class NotedItem:
    """One note with the account it belongs to."""

    note_id: str
    owner_id: str
    owner_name: str
    noted_on: date
    author: str
    body: str
    pinned: bool


@dataclass(frozen=True, slots=True)
class NotesBriefing:
    since: date
    rows: tuple[NotedItem, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    def by_owner(self) -> dict[str, int]:
        """How many notes each account carries, most first."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.owner_name] = totals.get(row.owner_name, 0) + 1
        return dict(sorted(totals.items(), key=lambda pair: -pair[1]))


def build_notes_briefing(
    connection: sqlite3.Connection, *, on: date, days: int = 14
) -> NotesBriefing:
    """Every note written in the last few days, newest first."""
    if days < 1:
        raise ValidationError("a briefing needs at least one day", given=days)
    since = on - timedelta(days=days)
    rows = connection.execute(
        """
        SELECT n.id AS id, n.owner_id AS owner_id, o.name AS owner_name,
               n.noted_on AS noted_on, n.author AS author, n.body AS body,
               n.pinned AS pinned
          FROM owner_notes n
          JOIN owners o ON o.id = n.owner_id
         WHERE n.noted_on >= ? AND n.noted_on <= ?
         ORDER BY n.pinned DESC, n.noted_on DESC, n.created_at DESC
        """,
        (since.isoformat(), on.isoformat()),
    ).fetchall()
    return NotesBriefing(
        since=since,
        rows=tuple(
            NotedItem(
                note_id=text(row, "id"),
                owner_id=text(row, "owner_id"),
                owner_name=text(row, "owner_name"),
                noted_on=date.fromisoformat(text(row, "noted_on")),
                author=text(row, "author"),
                body=text(row, "body"),
                pinned=bool(row["pinned"]),
            )
            for row in rows
        ),
    )


@dataclass(frozen=True, slots=True)
class FollowUpRow:
    """One promise the office made itself, and how late it is."""

    note_id: str
    owner_id: str
    owner_name: str
    body: str
    due_on: date
    days_late: int

    @property
    def late(self) -> bool:
        return self.days_late > 0


@dataclass(frozen=True, slots=True)
class FollowUpReport:
    """Everything the office said it would come back to, oldest first."""

    on: date
    within: int
    rows: tuple[FollowUpRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def late(self) -> int:
        """How many of the promises are already past their day."""
        return sum(1 for row in self.rows if row.late)

    @property
    def worst(self) -> int:
        """The days the longest-standing promise has been waiting."""
        return max((row.days_late for row in self.rows), default=0)

    @property
    def owners(self) -> int:
        return len({row.owner_id for row in self.rows})


def build_follow_ups(
    connection: sqlite3.Connection,
    *,
    on: date,
    within: int = 0,
) -> FollowUpReport:
    """Every follow-up that has come or is about to, oldest first, with how late it is.

    A note with a day on it is a promise the office made itself, and a promise nobody counts is one
    nobody keeps. The lateness is the useful column: a yard with two follow-ups a day late is a yard
    that is busy, and one with eleven a month late is a yard where notes go to be forgotten.
    """
    if within < 0:
        raise ValidationError("a window cannot run backwards", given=within)
    horizon = date.fromordinal(on.toordinal() + within)
    rows = connection.execute(
        """
        SELECT n.id AS note_id, n.owner_id AS owner_id, o.name AS owner_name,
               n.body AS body, n.due_on AS due_on
          FROM owner_notes n
          JOIN owners o ON o.id = n.owner_id
         WHERE n.done_on IS NULL AND n.due_on IS NOT NULL AND n.due_on <= ?
         ORDER BY n.due_on, o.name
        """,
        (horizon.isoformat(),),
    ).fetchall()
    found = []
    for row in rows:
        due_on = date.fromisoformat(text(row, "due_on"))
        found.append(
            FollowUpRow(
                note_id=text(row, "note_id"),
                owner_id=text(row, "owner_id"),
                owner_name=text(row, "owner_name"),
                body=text(row, "body"),
                due_on=due_on,
                days_late=(on - due_on).days,
            )
        )
    return FollowUpReport(on=on, within=within, rows=tuple(found))
