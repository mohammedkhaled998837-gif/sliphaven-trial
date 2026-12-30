"""The meters nobody read: billing that would go out without a reading."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.unread import build_unread_report
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.stays import StayRepository
from tests.scenarios import open_stay, yard_with_a_contract

JUNE = DateRange(date(2026, 6, 1), date(2026, 7, 1))


@pytest.fixture()
def occupied(connection: sqlite3.Connection, clock: FixedClock):
    """A yard with one boat booked onto its berth, ready for the screen."""
    return yard_with_a_contract(connection, clock)


def test_a_contract_with_no_reading_is_named(occupied):
    connection, _, ids = occupied
    report = build_unread_report(connection, JUNE)
    assert [row.subject_id for row in report.unread] == [ids["contract"].id]
    assert report.contracts == 1
    assert report.unread[0].berth_code == ids["berth"].code


def test_a_contract_with_a_reading_is_left_out(occupied):
    connection, clock, ids = occupied
    MeterRepository(connection, clock).record(
        berth_id=ids["berth"].id,
        contract_id=ids["contract"].id,
        read_on=date(2026, 6, 15),
        kwh_milli=10_000,
        actor="ops",
    )
    assert build_unread_report(connection, JUNE).count == 0


def test_a_reading_from_another_month_does_not_count(occupied):
    connection, clock, ids = occupied
    MeterRepository(connection, clock).record(
        berth_id=ids["berth"].id,
        contract_id=ids["contract"].id,
        read_on=date(2026, 5, 31),
        kwh_milli=10_000,
        actor="ops",
    )
    assert build_unread_report(connection, JUNE).count == 1


def test_a_stay_afloat_is_checked_too(occupied):
    connection, clock, ids = occupied
    stay = open_stay(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 6, 10), date(2026, 6, 14)),
        plan=ids["plan"],
    )
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    report = build_unread_report(connection, JUNE)
    assert report.stays == 1
    assert {row.subject_id for row in report.unread} == {ids["contract"].id, stay.id}


def test_a_terminated_contract_is_not_chased(occupied):
    connection, clock, ids = occupied
    from sliphaven.spec.enums import ContractStatus
    from sliphaven.store.repositories.contracts import ContractRepository

    ContractRepository(connection, clock).set_status(
        ids["contract"].id, ContractStatus.TERMINATED, actor="ops"
    )
    assert build_unread_report(connection, JUNE).count == 0
