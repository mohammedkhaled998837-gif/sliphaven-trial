"""The dockside work that is still open.

`report maintenance` says what the work cost. The backlog says what is still owed and how late it
is, so a job promised for last month cannot sit quietly behind a closed job that cost more.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.backlog import build_backlog
from sliphaven.money import Money
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _work(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    summary: str,
    opened_on: date,
    due_on: date | None,
    cost: str = "0.00",
) -> object:
    from sliphaven.store.repositories.work_orders import WorkOrderRepository

    return WorkOrderRepository(connection, clock).create(
        summary=summary,
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        opened_on=opened_on,
        due_on=due_on,
        contractor="Dockside Marine",
        estimate=Money.parse(cost),
        actor="ops",
    )


def test_an_open_job_is_in_the_backlog_with_its_age(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _work(
        connection,
        clock,
        yard,
        summary="replace the cleat",
        opened_on=date(2026, 5, 1),
        due_on=date(2026, 5, 10),
        cost="120.00",
    )
    found = build_backlog(connection, on=date(2026, 5, 20))
    assert found.count == 1
    assert found.committed == Money.parse("120.00")
    assert found.unpriced == ()
    assert found.rows[0].age_days(date(2026, 5, 20)) == 19
    assert found.rows[0].late_days(date(2026, 5, 20)) == 10
    assert found.late == found.rows


def test_a_job_with_no_promised_date_is_never_late(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _work(
        connection,
        clock,
        yard,
        summary="paint the pontoon",
        opened_on=date(2026, 5, 1),
        due_on=None,
    )
    found = build_backlog(connection, on=date(2026, 6, 1))
    assert found.count == 1
    assert found.late == ()
    assert found.unpriced == found.rows
    assert found.rows[0].late_days(date(2026, 6, 1)) == 0


def test_a_completed_job_leaves_the_backlog(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    job = _work(
        connection,
        clock,
        yard,
        summary="fix the ladder",
        opened_on=date(2026, 5, 1),
        due_on=date(2026, 5, 4),
    )
    from sliphaven.domain.maintenance import close_work_order
    from sliphaven.spec.enums import WorkOrderStatus

    close_work_order(
        connection,
        clock,
        job.id,  # type: ignore[attr-defined]
        actor="ops",
        status=WorkOrderStatus.DONE,
        completed_on=date(2026, 5, 3),
        cost=Money.parse("80.00"),
    )
    found = build_backlog(connection, on=date(2026, 6, 1))
    assert found.count == 0
    assert found.committed.is_zero
    assert found.oldest_days == 0


def test_the_oldest_promise_comes_first(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _work(
        connection,
        clock,
        yard,
        summary="later job",
        opened_on=date(2026, 5, 1),
        due_on=date(2026, 6, 20),
    )
    _work(
        connection,
        clock,
        yard,
        summary="sooner job",
        opened_on=date(2026, 5, 2),
        due_on=date(2026, 5, 15),
    )
    found = build_backlog(connection, on=date(2026, 6, 1))
    assert [row.summary for row in found.rows] == ["sooner job", "later job"]
    assert found.oldest_days == 31


def test_the_command_reads_the_backlog(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "backlog"], db=cli_yard["db"])[1]
    assert payload["count"] == len(payload["jobs"])
    assert payload["late_count"] <= payload["count"]
    for job in payload["jobs"]:
        assert job["days_open"] >= 0
        assert job["days_late"] >= 0
    late_only = invoke_json(["report", "backlog", "--late-only"], db=cli_yard["db"])[1]
    assert late_only["count"] <= payload["count"]
    assert all(job["days_late"] > 0 for job in late_only["jobs"])
