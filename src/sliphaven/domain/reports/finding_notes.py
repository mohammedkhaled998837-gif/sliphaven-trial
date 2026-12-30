"""What has been said about the findings still standing, and what nobody has chased.

The office rings the contractor about the cleat twice a week and writes down what came back. The
note is the answer the owner gets at the gate, and a finding with no note on it is a finding nobody
has asked about since the walk.

So this reads the standing findings with the last thing said about each, oldest chase first. It is
not a to-do list: it is the answer to "what did they say" without opening twenty berth records.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.spec.entities import Finding, FindingNote
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.inspections import FindingNoteRepository, FindingRepository

#: What a finding nobody has ever chased sorts as: longer than any season.
NEVER = 10**9


@dataclass(frozen=True, slots=True)
class ChaseRow:
    """One standing finding, the berth it is on, and the last thing said about it."""

    finding: Finding
    berth_code: str
    notes: int
    last_note: FindingNote | None

    @property
    def chased(self) -> bool:
        return self.last_note is not None

    @property
    def days_since(self) -> int | None:
        """The days since the last note, or None when nobody has ever written one."""
        if self.last_note is None:
            return None
        return (date.today() - self.last_note.noted_on).days


@dataclass(frozen=True, slots=True)
class ChaseReport:
    """Every standing finding, the ones nobody has chased first."""

    rows: tuple[ChaseRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def unchased(self) -> int:
        return sum(1 for row in self.rows if not row.chased)

    @property
    def quietest(self) -> int:
        """The days the longest-untouched finding has gone without a word."""
        return max((row.days_since or 0 for row in self.rows), default=0)


def build_chase_report(connection: sqlite3.Connection, clock: Clock) -> ChaseReport:
    """The standing findings with the last thing said about each, never-chased first."""
    findings = FindingRepository(connection, clock).open_findings()
    notes = FindingNoteRepository(connection, clock)
    berths = BerthRepository(connection, clock)
    rows: list[ChaseRow] = []
    for finding in findings:
        written = notes.for_finding(finding.id)
        rows.append(
            ChaseRow(
                finding=finding,
                berth_code=berths.get(finding.berth_id).code,
                notes=len(written),
                last_note=written[-1] if written else None,
            )
        )
    # A finding nobody has ever chased has gone longest of all, so it sorts above any days.
    rows.sort(key=lambda row: row.days_since if row.days_since is not None else NEVER, reverse=True)
    return ChaseReport(rows=tuple(rows))
