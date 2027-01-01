"""The board the office works from each morning.

One day, four questions: which boats arrive, which leave, which are on the
water tonight, and what still needs doing on the docks. Each answer comes from
the records that own it, so the board cannot disagree with the commands that
change them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.availability_query import free_berths
from sliphaven.domain.fit import FitPolicy
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Berth, Stay, WorkOrder
from sliphaven.spec.enums import StayStatus, WorkOrderStatus
from sliphaven.store.repositories.berth_days import berth_moves, berths_on
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository


@dataclass(frozen=True, slots=True)
class DayBoard:
    day: date
    arriving: tuple[Stay, ...]
    leaving: tuple[Stay, ...]
    in_house: tuple[Stay, ...]
    free_tonight: tuple[Berth, ...]
    work_due: tuple[WorkOrder, ...]
    papers_due: tuple[tuple[str, str, date], ...] = ()

    @property
    def quiet(self) -> bool:
        """True when nothing is expected and nothing is late."""
        return not (self.arriving or self.leaving or self.work_due or self.papers_due)


def build_day_board(
    connection: sqlite3.Connection, clock: Clock, day: date, policy: FitPolicy
) -> DayBoard:
    """Everything the office has to act on for one day."""
    stays = StayRepository(connection, clock)
    moves = berth_moves(connection)
    planned = stays.list_all(status=StayStatus.PLANNED)
    afloat = [
        replace(stay, berth_id=berths_on(moves.get(stay.id, []), stay.berth_id, day)[0])
        for stay in stays.list_all()
        if stay.status in (StayStatus.CHECKED_IN, StayStatus.CHECKED_OUT)
        and (stay.checked_out_on is None or stay.checked_out_on > day)
    ]
    arriving = tuple(stay for stay in planned if stay.period.start == day)
    leaving = tuple(stay for stay in afloat if stay.period.end <= day)
    in_house = tuple(stay for stay in afloat if stay.period.start <= day and stay.period.end != day)
    tonight = DateRange(day, date.fromordinal(day.toordinal() + 1))
    free = tuple(row.berth for row in free_berths(connection, clock, tonight, policy))
    due = tuple(
        order
        for order in WorkOrderRepository(connection, clock).list_all(status=WorkOrderStatus.OPEN)
        if order.due_on is not None and order.due_on <= day
    )
    papers = _papers_running_out(connection, day)
    return DayBoard(
        day=day,
        arriving=arriving,
        leaving=leaving,
        in_house=in_house,
        free_tonight=free,
        work_due=due,
        papers_due=papers,
    )


def _papers_running_out(
    connection: sqlite3.Connection, day: date, notice_days: int = 30
) -> tuple[tuple[str, str, date], ...]:
    """The papers on the boats that are here now, if one runs out soon.

    A boat on the water whose insurance lapses is the case the office cannot
    discover late, so the morning board names it with the boat it belongs to.
    """
    horizon = date.fromordinal(day.toordinal() + notice_days).isoformat()
    rows = connection.execute(
        "SELECT v.name AS vessel, d.kind AS kind, d.expires_on AS expires_on "
        "FROM vessel_documents d JOIN vessels v ON v.id = d.vessel_id "
        "WHERE d.expires_on <= ? "
        "  AND (v.id IN (SELECT vessel_id FROM occupied_stays WHERE status<>'planned' "
        "          AND arrival_date<=? AND here_until>?) "
        "    OR v.id IN (SELECT vessel_id FROM billable_contracts WHERE start_date<=? "
        "          AND service_end>?)) ORDER BY d.expires_on",
        (horizon,) + (day.isoformat(),) * 4,
    ).fetchall()
    return tuple(
        (str(row["vessel"]), str(row["kind"]), date.fromisoformat(str(row["expires_on"])))
        for row in rows
    )
