"""One dock, end to end: its berths, what is on each of them, and what the walkway is worth.

The berth list answers "what is in the yard". This answers the question the dockmaster asks while
walking a walkway: which berths are mine, who is on them, which are empty and what each empty one
would earn. It is the same data read from the dock down instead of from the boat up.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import NotFoundError
from sliphaven.money import Money
from sliphaven.spec.entities import Berth, Dock
from sliphaven.spec.enums import BerthStatus
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import text
from sliphaven.store.repositories.docks import DockRepository


@dataclass(frozen=True, slots=True)
class BerthOccupant:
    """Who is on a berth today, from the contract or the stay that covers it."""

    kind: str
    reference: str
    owner_id: str
    owner_name: str
    vessel_id: str
    vessel_name: str
    until: date


@dataclass(frozen=True, slots=True)
class DockBerth:
    berth: Berth
    occupant: BerthOccupant | None

    @property
    def free(self) -> bool:
        return self.occupant is None and self.berth.status is BerthStatus.IN_SERVICE


@dataclass(frozen=True, slots=True)
class DockView:
    dock: Dock
    on: date
    rows: tuple[DockBerth, ...]
    moorage: Money = field(default_factory=Money.zero)

    @property
    def berths(self) -> int:
        return len(self.rows)

    @property
    def occupied(self) -> int:
        return sum(1 for row in self.rows if row.occupant is not None)

    @property
    def free(self) -> int:
        return sum(1 for row in self.rows if row.free)

    @property
    def out_of_service(self) -> int:
        return sum(
            1
            for row in self.rows
            if row.berth.status is not BerthStatus.IN_SERVICE and row.occupant is None
        )

    @property
    def longest(self) -> int:
        """The longest boat the dock can take, in millimetres."""
        return max((row.berth.length_mm for row in self.rows), default=0)

    def classes(self) -> dict[str, int]:
        """How many berths of each class the dock holds."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.berth.berth_class.value] = totals.get(row.berth.berth_class.value, 0) + 1
        return dict(sorted(totals.items()))


def _occupant(connection: sqlite3.Connection, berth_id: str, on: date) -> BerthOccupant | None:
    """The contract covering the day, or failing that the stay checked in on it."""
    row = connection.execute(
        """
        SELECT 'contract' AS kind, c.id AS reference, c.owner_id AS owner_id,
               o.name AS owner_name, c.vessel_id AS vessel_id, v.name AS vessel_name,
               c.service_end AS until
          FROM billable_contracts c
          JOIN owners o ON o.id = c.owner_id
          JOIN vessels v ON v.id = c.vessel_id
         WHERE c.berth_id = ?
           AND c.start_date <= ? AND c.service_end > ?
         ORDER BY c.start_date DESC
         LIMIT 1
        """,
        (berth_id, on.isoformat(), on.isoformat()),
    ).fetchone()
    if row is None:
        row = connection.execute(
            """
            SELECT 'stay' AS kind, s.id AS reference, s.owner_id AS owner_id,
                   o.name AS owner_name, s.vessel_id AS vessel_id, v.name AS vessel_name,
                   s.service_end AS until
              FROM occupied_stays s
              JOIN owners o ON o.id = s.owner_id
              JOIN vessels v ON v.id = s.vessel_id
             WHERE s.berth_id = ? AND s.status <> 'planned'
               AND s.arrival_date <= ? AND s.service_end > ?
             ORDER BY s.arrival_date DESC
             LIMIT 1
            """,
            (berth_id, on.isoformat(), on.isoformat()),
        ).fetchone()
    if row is None:
        return None
    return BerthOccupant(
        kind=text(row, "kind"),
        reference=text(row, "reference"),
        owner_id=text(row, "owner_id"),
        owner_name=text(row, "owner_name"),
        vessel_id=text(row, "vessel_id"),
        vessel_name=text(row, "vessel_name"),
        until=date.fromisoformat(text(row, "until")),
    )


def _moorage(connection: sqlite3.Connection, dock_id: str, on: date) -> Money:
    """What the active contracts on one dock's berths bill for one month, added up."""
    from sliphaven.periods import month_bounds
    from sliphaven.store.money_days import movements

    row = movements(
        connection,
        """
        SELECT coalesce(sum(i.total_cents-i.credited_cents),0) AS cents
        FROM balances i JOIN billable_contracts c ON c.id=i.subject_id
        JOIN berths b ON b.id=i.berth_id
        WHERE i.subject_kind='contract' AND c.start_date<=? AND c.service_end>? AND b.dock_id=?
        """,
        month_bounds(on.year, on.month),
        through=on,
        params=(on.isoformat(), on.isoformat(), dock_id),
    )[0]
    return Money(row["cents"])


def build_dock_view(
    connection: sqlite3.Connection, dock_code: str, *, on: date, clock: Clock
) -> DockView:
    """Every berth on one dock with what is on it today."""
    docks = DockRepository(connection, clock).list_all()
    found = next((item for item in docks if item.code.upper() == dock_code.upper()), None)
    if found is None:
        raise NotFoundError("no dock with that code", dock=dock_code)
    berths = [
        berth
        for berth in BerthRepository(connection, clock).list_all()
        if berth.dock_id == found.id
    ]
    rows = tuple(
        DockBerth(berth=berth, occupant=_occupant(connection, berth.id, on)) for berth in berths
    )
    return DockView(
        dock=found,
        on=on,
        rows=rows,
        moorage=_moorage(connection, found.id, on),
    )
