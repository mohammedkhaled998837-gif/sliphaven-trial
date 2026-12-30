"""What each contractor was paid, against what the jobs were estimated at.

The dock report says where the repair money went. This says who did the work and whether the job
came in at the estimate it was opened with, which is the conversation before the next job.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.maintenance import close_work_order, contractor_spend, open_work_order
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import WorkOrderStatus
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _finished(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    summary: str,
    contractor: str | None,
    estimate: str,
    cost: str,
    completed_on: date = date(2026, 5, 12),
) -> object:
    order = open_work_order(
        connection,
        clock,
        summary=summary,
        opened_on=date(2026, 5, 1),
        actor="ops",
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contractor=contractor,
        estimate=Money.parse(estimate),
    )
    return close_work_order(
        connection,
        clock,
        order.id,
        actor="ops",
        status=WorkOrderStatus.DONE,
        completed_on=completed_on,
        cost=Money.parse(cost),
    )


def test_a_contractor_carries_the_cost_and_the_estimate(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _finished(
        connection,
        clock,
        yard,
        summary="replace the cleat",
        contractor="Dockside Marine",
        estimate="100.00",
        cost="140.00",
    )
    lines = contractor_spend(connection, MAY)
    assert len(lines) == 1
    assert lines[0].contractor == "Dockside Marine"
    assert lines[0].jobs == 1
    assert lines[0].cost == Money.parse("140.00")
    assert lines[0].estimate == Money.parse("100.00")
    assert lines[0].over == Money.parse("40.00")


def test_a_job_with_no_contractor_is_the_yards_own_work(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _finished(
        connection,
        clock,
        yard,
        summary="tighten the mooring",
        contractor=None,
        estimate="0.00",
        cost="25.00",
    )
    lines = contractor_spend(connection, MAY)
    assert [line.contractor for line in lines] == ["the yard"]
    assert lines[0].over == Money.parse("25.00")


def test_two_contractors_are_kept_apart_and_ranked_by_cost(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _finished(
        connection,
        clock,
        yard,
        summary="small job",
        contractor="Dockside Marine",
        estimate="50.00",
        cost="50.00",
    )
    _finished(
        connection,
        clock,
        yard,
        summary="big job",
        contractor="North Yard",
        estimate="900.00",
        cost="1200.00",
    )
    lines = contractor_spend(connection, MAY)
    assert [line.contractor for line in lines] == ["North Yard", "Dockside Marine"]
    assert lines[0].cost == Money.parse("1200.00")


def test_a_job_finished_outside_the_period_is_not_counted(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _finished(
        connection,
        clock,
        yard,
        summary="last month's job",
        contractor="North Yard",
        estimate="100.00",
        cost="100.00",
        completed_on=date(2026, 4, 20),
    )
    assert contractor_spend(connection, MAY) == []


def test_an_open_job_has_not_been_paid_for_yet(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    open_work_order(
        connection,
        clock,
        summary="still running",
        opened_on=date(2026, 5, 1),
        actor="ops",
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contractor="North Yard",
        estimate=Money.parse("400.00"),
    )
    assert contractor_spend(connection, MAY) == []


def test_the_command_reads_the_contractor_sheet(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "contractors", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["total_cents"] == sum(row["cost_cents"] for row in payload["contractors"])
    for row in payload["contractors"]:
        assert row["over_cents"] == row["cost_cents"] - row["estimate_cents"]
