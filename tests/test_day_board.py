"""The day board: who arrives, who leaves, what is free, what is due."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.maintenance import open_work_order
from sliphaven.domain.reports.day_board import build_day_board
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.stays import StayRepository
from tests import factories

TODAY = date(2026, 7, 1)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(connection, clock)
    stays = StayRepository(connection, clock)
    arriving = stays.create(
        owner_id=stack["owner"].id,
        vessel_id=stack["vessel"].id,
        berth_id=stack["berth"].id,
        period=DateRange(TODAY, date(2026, 7, 4)),
        rate_plan_id=stack["plan"].id,
        liveaboard=False,
        actor="ops",
    )
    afloat = stays.create(
        owner_id=stack["owner"].id,
        vessel_id=stack["vessel"].id,
        berth_id=stack["berth"].id,
        period=DateRange(date(2026, 6, 28), date(2026, 7, 1)),
        rate_plan_id=stack["plan"].id,
        liveaboard=False,
        actor="ops",
    )
    stays.set_status(afloat.id, StayStatus.CHECKED_IN, actor="ops")
    return connection, clock, {**stack, "arriving": arriving, "afloat": afloat}


def test_the_board_names_the_boats_coming_and_going(yard):
    connection, clock, ids = yard
    board = build_day_board(connection, clock, TODAY, FitPolicy())
    assert [stay.id for stay in board.arriving] == [ids["arriving"].id]
    assert [stay.id for stay in board.leaving] == [ids["afloat"].id]
    assert board.in_house == ()


def test_a_boat_afloat_shows_until_the_day_it_leaves(yard):
    connection, clock, _ = yard
    board = build_day_board(connection, clock, date(2026, 6, 29), FitPolicy())
    assert len(board.in_house) == 1
    assert board.leaving == ()


def test_the_berth_holding_a_boat_tonight_is_not_offered(yard):
    connection, clock, ids = yard
    board = build_day_board(connection, clock, date(2026, 7, 2), FitPolicy())
    assert ids["berth"].code not in {berth.code for berth in board.free_tonight}


def test_a_job_past_its_due_date_is_on_the_board(yard):
    connection, clock, ids = yard
    order = open_work_order(
        connection,
        clock,
        summary="Replace the outer piling",
        opened_on=date(2026, 6, 1),
        actor="ops",
        berth_id=ids["berth"].id,
        due_on=date(2026, 6, 20),
    )
    board = build_day_board(connection, clock, TODAY, FitPolicy())
    assert [work.id for work in board.work_due] == [order.id]
    assert not board.quiet
