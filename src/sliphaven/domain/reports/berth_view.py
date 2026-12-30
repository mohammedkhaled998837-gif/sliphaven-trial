"""One berth on one screen.

The dock asks the same question about a berth all day: what is on it now, what
is coming, what has been done to it. The answer is assembled from the records
that own each part, so the screen and the commands that change them agree.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.current import afloat_stays, running_contracts
from sliphaven.spec.entities import Berth, Closure, Contract, Dock, Stay, WorkOrder
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository


@dataclass(frozen=True, slots=True)
class BerthView:
    berth: Berth
    dock: Dock | None
    contract: Contract | None
    stay: Stay | None
    next_arrival: Stay | None
    closures: tuple[Closure, ...]
    work: tuple[WorkOrder, ...]

    @property
    def occupied(self) -> bool:
        return self.contract is not None or self.stay is not None


def build_berth_view(
    connection: sqlite3.Connection, clock: Clock, berth_id: str, today: date
) -> BerthView:
    """What is on a berth today, what is next, and what has been done to it."""
    berth = BerthRepository(connection, clock).get(berth_id)
    dock = DockRepository(connection, clock).get(berth.dock_id)
    running = running_contracts(connection, clock, today, berth_id=berth_id)
    afloat = afloat_stays(connection, clock, today, berth_id=berth_id)
    planned = sorted(
        (
            stay
            for stay in StayRepository(connection, clock).list_all(
                status=StayStatus.PLANNED, berth_id=berth_id
            )
            # A booking that has not been checked in still holds the berth until
            # the day it was due to leave.
            if stay.period.end > today
        ),
        key=lambda stay: stay.period.start,
    )
    closures = tuple(
        closure
        for closure in ClosureRepository(connection, clock).list_all()
        if closure.berth_id == berth_id
    )
    work = tuple(
        order for order in WorkOrderRepository(connection, clock).list_all(berth_id=berth_id)
    )
    return BerthView(
        berth=berth,
        dock=dock,
        contract=running[0] if running else None,
        stay=afloat[0] if afloat else None,
        next_arrival=planned[0] if planned else None,
        closures=closures,
        work=work,
    )
