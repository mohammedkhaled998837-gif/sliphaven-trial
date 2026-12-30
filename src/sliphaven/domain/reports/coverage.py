"""Which berths nobody has walked lately.

A dock walk is only worth the afternoon it costs if it goes round every berth on the pontoon. The
yard remembers the walks it did and forgets the berths it skipped, and the berth nobody has looked
at since the spring is exactly the one that fails in the first October gale.

So this asks the plain question: for every berth, when was the last walk that covered it, and which
berths have gone longer than the yard's own interval without one. A walk recorded against a dock
covers the berths on that dock; a walk recorded with no dock is the whole yard and covers all of
them, because that is what somebody meant when they wrote it down.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.inspections import FindingRepository, InspectionRepository

#: How long a berth may go unwalked before the report calls it stale.
DEFAULT_INTERVAL_DAYS = 30

#: The shortest interval worth asking about: a week is one full round of the yard's own rota.
MINIMUM_INTERVAL_DAYS = 1

#: What a berth nobody has walked sorts as: longer than any yard has been open.
NEVER = 10**9


@dataclass(frozen=True, slots=True)
class WalkRow:
    """One berth, the last walk that covered it, and what is still standing on it."""

    berth_code: str
    dock_code: str
    last_walked_on: date | None
    days_since: int | None
    open_findings: int

    @property
    def walked(self) -> bool:
        return self.last_walked_on is not None


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Every berth on the yard with how long since somebody last looked at it."""

    interval: int
    rows: tuple[WalkRow, ...]

    @property
    def berths(self) -> int:
        return len(self.rows)

    @property
    def never(self) -> int:
        return sum(1 for row in self.rows if not row.walked)

    @property
    def stale(self) -> int:
        """The berths nobody has walked within the interval, never-walked included."""
        return sum(
            1 for row in self.rows if row.days_since is None or row.days_since >= self.interval
        )

    @property
    def covered(self) -> int:
        return self.berths - self.stale

    @property
    def to_walk(self) -> tuple[WalkRow, ...]:
        """The berths the yard is behind on, which is what goes on the next sheet."""
        return tuple(
            row for row in self.rows if row.days_since is None or row.days_since >= self.interval
        )

    @property
    def oldest(self) -> int:
        """The longest a berth has gone unwalked; a berth never walked counts as the interval."""
        return max((row.days_since or self.interval for row in self.rows), default=0)


def _last_walks(connection: sqlite3.Connection, clock: Clock) -> dict[str | None, date]:
    return InspectionRepository(connection, clock).last_walked_by_dock()


def _covering(last_walks: dict[str | None, date], dock_id: str) -> date | None:
    """The later of the walk of this dock and the walk of the whole yard."""
    candidates = [day for day in (last_walks.get(dock_id), last_walks.get(None)) if day is not None]
    return max(candidates) if candidates else None


def build_coverage_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    interval: int = DEFAULT_INTERVAL_DAYS,
    dock_ref: str | None = None,
) -> CoverageReport:
    """Every berth, longest-unwalked first, with the findings still standing on it.

    ``dock_ref`` narrows the answer to one pontoon, by code or by id, which is what the person going
    round on Saturday morning wants: the berths on their own dock that need a look, not the yard.
    """
    if interval < MINIMUM_INTERVAL_DAYS:
        raise ValidationError("an interval under a day is not a walk round", given=interval)
    today = clock.today()
    last_walks = _last_walks(connection, clock)
    docks = {dock.id: dock.code for dock in DockRepository(connection, clock).list_all()}
    standing: dict[str, int] = {}
    for finding in FindingRepository(connection, clock).open_findings():
        standing[finding.berth_id] = standing.get(finding.berth_id, 0) + 1
    only = None
    if dock_ref is not None:
        only = DockRepository(connection, clock).resolve(dock_ref).id
    rows: list[WalkRow] = []
    for berth in BerthRepository(connection, clock).list_all(dock_id=only):
        walked = _covering(last_walks, berth.dock_id)
        rows.append(
            WalkRow(
                berth_code=berth.code,
                dock_code=docks.get(berth.dock_id, berth.dock_id),
                last_walked_on=walked,
                days_since=None if walked is None else (today - walked).days,
                open_findings=standing.get(berth.id, 0),
            )
        )
    # A berth nobody walked has gone longest of all, so it sorts above any number of days.
    rows.sort(key=lambda row: row.days_since if row.days_since is not None else NEVER, reverse=True)
    return CoverageReport(interval=interval, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class WalkerRow:
    """One person's walks in a window, and what their walks found."""

    walked_by: str
    walks: int
    findings: int
    urgent: int
    last_walked_on: date

    @property
    def per_walk(self) -> float:
        """How many findings an average walk of theirs turns up."""
        return self.findings / self.walks if self.walks else 0.0


@dataclass(frozen=True, slots=True)
class WalkLoad:
    """Who walks the yard, how often, and what they come back with."""

    start: date
    end: date
    rows: tuple[WalkerRow, ...]

    @property
    def walks(self) -> int:
        return sum(row.walks for row in self.rows)

    @property
    def findings(self) -> int:
        return sum(row.findings for row in self.rows)

    @property
    def walkers(self) -> int:
        return len(self.rows)

    @property
    def quietest(self) -> int:
        """The findings on the walk that turned up least, which is where a walk went past things."""
        return min((row.findings for row in self.rows), default=0)


def build_walk_load(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> WalkLoad:
    """Every walk in a window, counted by the person who did it.

    A walk that turns up nothing every time is either a yard with nothing wrong or somebody going
    round without looking, and the only way to tell them apart is to count what each person's walks
    find. It is not a league table: it is the question of whether the rota is being worked at all.
    """
    walks = InspectionRepository(connection, clock).between(start, end)
    findings = FindingRepository(connection, clock).between(start, end)
    by_walk = {walk.id: walk for walk in walks}
    found: dict[str, int] = {}
    urgent: dict[str, int] = {}
    for finding in findings:
        walk = by_walk.get(finding.inspection_id)
        if walk is None:
            continue
        found[walk.walked_by] = found.get(walk.walked_by, 0) + 1
        if finding.severity == "urgent":
            urgent[walk.walked_by] = urgent.get(walk.walked_by, 0) + 1
    rows: list[WalkerRow] = []
    for name in {walk.walked_by for walk in walks}:
        mine = [walk for walk in walks if walk.walked_by == name]
        rows.append(
            WalkerRow(
                walked_by=name,
                walks=len(mine),
                findings=found.get(name, 0),
                urgent=urgent.get(name, 0),
                last_walked_on=max(walk.walked_on for walk in mine),
            )
        )
    rows.sort(key=lambda row: (row.walks, row.walked_by), reverse=True)
    return WalkLoad(start=start, end=end, rows=tuple(rows))
