"""Bookings that never arrived.

A no-show is not a cancellation: the berth was held for a boat that did not come and the first
night was charged. The report reads the record the office wrote at the time, so a cancelled booking
must not appear in it.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.no_show import mark_no_show
from sliphaven.domain.reports.no_shows import build_no_show_report
from sliphaven.periods import DateRange
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _booking(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> object:
    from sliphaven.store.repositories.stays import StayRepository

    return StayRepository(connection, clock).create(
        owner_id=yard["owner"].id,  # type: ignore[attr-defined]
        vessel_id=yard["vessel"].id,  # type: ignore[attr-defined]
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 5, 10), date(2026, 5, 14)),
        rate_plan_id=yard["plan"].id,  # type: ignore[attr-defined]
        liveaboard=False,
        actor="ops",
    )


def test_a_missed_booking_is_reported_with_its_nights(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = _booking(connection, clock, yard)
    mark_no_show(connection, clock, stay.id, on=date(2026, 5, 10), actor="ops")  # type: ignore[attr-defined]
    found = build_no_show_report(connection, MAY)
    assert found.count == 1
    row = found.rows[0]
    assert row.stay_id == stay.id  # type: ignore[attr-defined]
    assert row.due == date(2026, 5, 10)
    assert row.nights_booked == 4
    assert row.nights_lost == 3
    assert row.charged.cents > 0
    assert row.invoice_number.startswith("INV-")


def test_the_report_totals_the_money_and_the_nights(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = _booking(connection, clock, yard)
    result = mark_no_show(connection, clock, stay.id, on=date(2026, 5, 10), actor="ops")  # type: ignore[attr-defined]
    found = build_no_show_report(connection, MAY)
    assert found.charged == result.charged
    assert found.nights_lost == 3


def test_a_booking_outside_the_window_is_not_counted(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = _booking(connection, clock, yard)
    mark_no_show(connection, clock, stay.id, on=date(2026, 5, 10), actor="ops")  # type: ignore[attr-defined]
    assert (
        build_no_show_report(connection, DateRange(date(2026, 7, 1), date(2026, 8, 1))).count == 0
    )


def test_a_cancelled_booking_is_not_a_no_show(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import StayStatus
    from sliphaven.store.repositories.stays import StayRepository

    stay = _booking(connection, clock, yard)
    StayRepository(connection, clock).set_status(
        stay.id,
        StayStatus.CANCELLED,
        actor="ops",  # type: ignore[attr-defined]
    )
    assert build_no_show_report(connection, MAY).rows == ()


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "no-shows", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["count"] == len(payload["no_shows"])
    assert payload["charged_cents"] == sum(row["charged_cents"] for row in payload["no_shows"])
    assert payload["nights_lost"] == sum(row["nights_lost"] for row in payload["no_shows"])
