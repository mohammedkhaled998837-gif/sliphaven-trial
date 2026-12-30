"""Berths that are about to come free.

The renewals list looks at contracts. This looks at the berth: which one is free today, which frees
up inside the window, and what filling it is worth.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.vacancy import build_vacancy_report
from sliphaven.money import Money
from sliphaven.periods import DateRange
from tests import factories

RATE = Money.parse("30.00")


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_an_empty_yard_is_all_free_today(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_vacancy_report(connection, clock, on=date(2026, 5, 1), days=30, daily_rate=RATE)
    assert found.count >= 1
    assert found.free_today == found.rows
    assert all(row.free_days == 30 for row in found.rows)
    assert found.worth == Money(RATE.cents * 30 * found.count)


def test_a_berth_coming_free_inside_the_window_is_dated(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 5, 11)),
    )
    found = build_vacancy_report(connection, clock, on=date(2026, 5, 1), days=30, daily_rate=RATE)
    row = next(found_row for found_row in found.rows if found_row.berth_code == yard["berth"].code)  # type: ignore[attr-defined]
    assert row.free_on == date(2026, 5, 11)
    assert row.held_by == yard["owner"].name  # type: ignore[attr-defined]
    assert row.free_days == 20
    assert row.worth == Money(RATE.cents * 20)


def test_a_berth_held_past_the_window_is_not_listed(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    found = build_vacancy_report(connection, clock, on=date(2026, 5, 1), days=30, daily_rate=RATE)
    assert yard["berth"].code not in {row.berth_code for row in found.rows}  # type: ignore[attr-defined]


def test_a_berth_out_of_service_is_not_offered(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import BerthStatus
    from sliphaven.store.repositories.berths import BerthRepository

    BerthRepository(connection, clock).set_status(
        yard["berth"].id,
        BerthStatus.OUT_OF_SERVICE,
        actor="ops",  # type: ignore[attr-defined]
    )
    found = build_vacancy_report(connection, clock, on=date(2026, 5, 1), days=30, daily_rate=RATE)
    assert yard["berth"].code not in {row.berth_code for row in found.rows}  # type: ignore[attr-defined]


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "vacancy", "--days", "10"], db=cli_yard["db"])[1]
    assert payload["days"] == 10
    assert payload["count"] == len(payload["berths"])
    assert payload["worth_cents"] == sum(row["worth_cents"] for row in payload["berths"])
