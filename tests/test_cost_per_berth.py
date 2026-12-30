"""What each berth earned against what it cost to keep.

Revenue says which berth is worth having; repair money says which one is eating the season. The
report has to keep a berth that billed nothing but cost money, because that is the one the question
is about.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.cost_per_berth import build_cost_report
from sliphaven.money import Money
from sliphaven.periods import DateRange
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _job(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    cost: str,
    completed_on: date = date(2026, 5, 12),
) -> None:
    from sliphaven.domain.maintenance import close_work_order, open_work_order
    from sliphaven.spec.enums import WorkOrderStatus

    order = open_work_order(
        connection,
        clock,
        summary="replace the cleat",
        opened_on=date(2026, 5, 1),
        actor="ops",
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
    )
    close_work_order(
        connection,
        clock,
        order.id,
        actor="ops",
        status=WorkOrderStatus.DONE,
        completed_on=completed_on,
        cost=Money.parse(cost),
    )


def test_a_berth_that_cost_money_and_billed_nothing_is_losing(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _job(connection, clock, yard, cost="150.00")
    found = build_cost_report(connection, MAY)
    berth = next(row for row in found.rows if row.berth_code == yard["berth"].code)  # type: ignore[attr-defined]
    assert berth.cost == Money.parse("150.00")
    assert berth.billed.is_zero
    assert berth.net.cents < 0
    assert berth.jobs == 1
    assert berth in found.losing


def test_the_work_and_the_money_add_up(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _job(connection, clock, yard, cost="150.00")
    found = build_cost_report(connection, MAY)
    assert found.cost == Money.sum(row.cost for row in found.rows)
    assert found.billed == Money.sum(row.billed for row in found.rows)
    assert found.net == found.billed - found.cost


def test_a_job_finished_outside_the_window_is_not_counted(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _job(connection, clock, yard, cost="150.00", completed_on=date(2026, 4, 20))
    found = build_cost_report(connection, MAY)
    assert found.cost.is_zero
    assert found.losing == ()


def test_the_cost_share_is_zero_when_the_berth_billed_nothing(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _job(connection, clock, yard, cost="150.00")
    found = build_cost_report(connection, MAY)
    berth = next(row for row in found.rows if row.berth_code == yard["berth"].code)  # type: ignore[attr-defined]
    assert berth.cost_share == Decimal(0)


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "cost-per-berth", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["cost_cents"] == sum(row["cost_cents"] for row in payload["berths"])
    assert payload["net_cents"] == payload["billed_cents"] - payload["cost_cents"]
    losing = invoke_json(
        ["report", "cost-per-berth", "--month", "2026-05", "--losing-only"], db=cli_yard["db"]
    )[1]
    assert all(row["cost_cents"] > row["billed_cents"] for row in losing["berths"])
