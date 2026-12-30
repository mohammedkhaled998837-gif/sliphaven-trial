"""What the office did, read back as counts.

Every command that changes something writes an audit event. Read one at a time they are a trail;
read as counts they answer who was working and what they did most of.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.audit import build_audit_summary
from sliphaven.periods import DateRange, month_bounds
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_the_setup_work_shows_up_against_its_actor(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_audit_summary(connection, clock, DateRange(date(2020, 1, 1), date(2030, 1, 1)))
    assert found.events > 0
    assert found.actors
    assert all(row.events > 0 for row in found.rows)


def test_a_quiet_window_has_no_events(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_audit_summary(connection, clock, DateRange(date(2019, 1, 1), date(2019, 2, 1)))
    assert found.events == 0
    assert found.rows == ()
    assert found.by_day == ()
    assert found.busiest_day is None


def test_the_actions_of_an_actor_add_up_to_their_events(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_audit_summary(connection, clock, DateRange(date(2020, 1, 1), date(2030, 1, 1)))
    for row in found.rows:
        assert sum(count for _action, count in row.actions) == row.events
        assert row.busiest == row.actions[0][0]


def test_the_days_add_up_to_the_events(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_audit_summary(connection, clock, DateRange(date(2020, 1, 1), date(2030, 1, 1)))
    assert sum(count for _day, count in found.by_day) == found.events
    assert found.busiest_day is not None


def test_the_command_reads_the_summary(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(
        ["report", "audit-summary", "--from", "2020-01-01", "--to", "2030-01-01"],
        db=cli_yard["db"],
    )[1]
    assert payload["events"] == sum(row["events"] for row in payload["actors"])
    assert sum(payload["by_day"].values()) == payload["events"]
