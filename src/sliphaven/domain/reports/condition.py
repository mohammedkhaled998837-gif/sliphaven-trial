"""What is wrong with the yard, berth by berth.

The dock walk leaves findings standing, and the question the yard asks before a season is not how
many walks were done but what is still wrong and where. This puts the open findings on the berths
they belong to, worst first and oldest first within a severity, with the days each has stood.

A finding that has stood since spring is not a maintenance item any more: it is a decision somebody
has not made, and the days on the line are the argument for making it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.spec.entities import Finding
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.inspections import FindingRepository

#: The order the yard reads a list in: what will hurt first, then what has stood longest.
SEVERITY_ORDER = ("urgent", "watch", "note")


@dataclass(frozen=True, slots=True)
class ConditionRow:
    """One finding on the berth it was found on."""

    finding: Finding
    berth_code: str
    dock_code: str


@dataclass(frozen=True, slots=True)
class ConditionReport:
    """Everything still standing on the yard, worst first."""

    rows: tuple[ConditionRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def urgent(self) -> int:
        return sum(1 for row in self.rows if row.finding.severity == "urgent")

    @property
    def berths(self) -> int:
        return len({row.finding.berth_id for row in self.rows})

    @property
    def oldest(self) -> int:
        """The days the longest-standing finding has stood."""
        return max((row.finding.days_open for row in self.rows), default=0)

    @property
    def came_back(self) -> int:
        """How many of the standing findings have been fixed once already and failed again."""
        return sum(1 for row in self.rows if row.finding.came_back)


def build_condition_report(connection: sqlite3.Connection, clock: Clock) -> ConditionReport:
    """Every open finding, worst first, with the berth and dock it belongs to."""
    findings = FindingRepository(connection, clock).open_findings()
    berths = BerthRepository(connection, clock)
    docks = DockRepository(connection, clock)
    rows: list[ConditionRow] = []
    for finding in findings:
        berth = berths.get(finding.berth_id)
        rows.append(
            ConditionRow(
                finding=finding,
                berth_code=berth.code,
                dock_code=docks.get(berth.dock_id).code,
            )
        )
    return ConditionReport(rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class AgeRow:
    """How long findings of one severity take to close."""

    severity: str
    closed: int
    open_now: int
    average_days: float
    oldest_open: int


@dataclass(frozen=True, slots=True)
class AgeReport:
    """The yard's own record of how fast it fixes what it finds."""

    start: date
    end: date
    rows: tuple[AgeRow, ...]

    @property
    def closed(self) -> int:
        return sum(row.closed for row in self.rows)

    @property
    def open_now(self) -> int:
        return sum(row.open_now for row in self.rows)


def build_age_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> AgeReport:
    """How long findings raised in a window took to close, by severity."""
    findings = FindingRepository(connection, clock).between(start, end)
    rows: list[AgeRow] = []
    for severity in SEVERITY_ORDER:
        matching = [finding for finding in findings if finding.severity == severity]
        closed = [finding for finding in matching if not finding.open]
        still_open = [finding for finding in matching if finding.open]
        average = sum(finding.days_open for finding in closed) / len(closed) if closed else 0.0
        rows.append(
            AgeRow(
                severity=severity,
                closed=len(closed),
                open_now=len(still_open),
                average_days=round(average, 1),
                oldest_open=max((finding.days_open for finding in still_open), default=0),
            )
        )
    return AgeReport(start=start, end=end, rows=tuple(rows))
