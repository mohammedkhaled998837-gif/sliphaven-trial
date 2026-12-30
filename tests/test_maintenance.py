"""Dockside work: it closes the berth while it runs and records what it cost."""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.domain.availability_query import free_berths
from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.maintenance import (
    close_work_order,
    maintenance_spend,
    open_work_order,
)
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import WorkOrderStatus
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository
from tests import factories

WORK = DateRange(date(2026, 9, 10), date(2026, 9, 14))


def test_a_job_on_a_berth_closes_it_for_the_days_it_runs(plain_yard):
    connection, clock, ids = plain_yard
    factories.open_job(connection, clock, berth_id=ids["berth"].id, closed_for=WORK)
    assert free_berths(connection, clock, WORK, FitPolicy()) == []
    closure = ClosureRepository(connection, clock).list_all()[0]
    assert "outer piling" in closure.reason


def test_finishing_a_job_records_the_cost_and_keeps_the_downtime(plain_yard):
    connection, clock, ids = plain_yard
    order = open_work_order(
        connection,
        clock,
        summary="Replace the outer piling",
        opened_on=date(2026, 9, 9),
        actor="ops",
        berth_id=ids["berth"].id,
        closed_for=WORK,
    )
    closed = close_work_order(
        connection,
        clock,
        order.id,
        actor="ops",
        status=WorkOrderStatus.DONE,
        completed_on=date(2026, 9, 13),
        cost=Money(145_000),
    )
    assert closed.cost.cents == 145_000
    assert closed.completed_on == date(2026, 9, 13)
    assert not closed.is_open
    # The berth really was shut, so the closure stays on file.
    assert len(ClosureRepository(connection, clock).list_all()) == 1
    lines = maintenance_spend(connection, DateRange(date(2026, 9, 1), date(2026, 10, 1)))
    assert [(line.target, line.jobs, line.cost.cents) for line in lines] == [("A1", 1, 145_000)]


def test_calling_a_job_off_lifts_the_closure(plain_yard):
    connection, clock, ids = plain_yard
    order = open_work_order(
        connection,
        clock,
        summary="Repaint the pontoon",
        opened_on=date(2026, 9, 9),
        actor="ops",
        berth_id=ids["berth"].id,
        closed_for=WORK,
    )
    close_work_order(connection, clock, order.id, actor="ops", status=WorkOrderStatus.CANCELLED)
    assert ClosureRepository(connection, clock).list_all() == []
    assert len(free_berths(connection, clock, WORK, FitPolicy())) == 1
    assert maintenance_spend(connection, DateRange(date(2026, 9, 1), date(2026, 10, 1))) == []


def test_work_between_berths_can_close_the_whole_dock(plain_yard):
    connection, clock, ids = plain_yard
    open_work_order(
        connection,
        clock,
        summary="Dredge the fairway",
        opened_on=date(2026, 9, 9),
        actor="ops",
        dock_id=ids["dock"].id,
        closed_for=WORK,
    )
    assert free_berths(connection, clock, WORK, FitPolicy()) == []


def test_a_job_cannot_be_closed_twice(plain_yard):
    connection, clock, ids = plain_yard
    order = open_work_order(
        connection,
        clock,
        summary="Replace the outer piling",
        opened_on=date(2026, 9, 9),
        actor="ops",
        berth_id=ids["berth"].id,
    )
    close_work_order(
        connection,
        clock,
        order.id,
        actor="ops",
        status=WorkOrderStatus.DONE,
        completed_on=date(2026, 9, 13),
    )
    with pytest.raises(ValidationError, match="already closed"):
        close_work_order(connection, clock, order.id, actor="ops", status=WorkOrderStatus.CANCELLED)


def test_work_with_no_berth_cannot_be_closed_for_days(plain_yard):
    connection, clock, _ = plain_yard
    with pytest.raises(RuleViolation, match="berth or a dock"):
        open_work_order(
            connection,
            clock,
            summary="Order new fenders",
            opened_on=date(2026, 9, 9),
            actor="ops",
            closed_for=WORK,
        )


def test_a_due_date_before_the_opening_is_refused(plain_yard):
    connection, clock, ids = plain_yard
    with pytest.raises(ValidationError, match="due before"):
        open_work_order(
            connection,
            clock,
            summary="Replace the outer piling",
            opened_on=date(2026, 9, 9),
            actor="ops",
            berth_id=ids["berth"].id,
            due_on=date(2026, 9, 1),
        )


def test_a_job_past_its_due_date_is_the_one_to_chase(plain_yard):
    connection, clock, ids = plain_yard
    late = open_work_order(
        connection,
        clock,
        summary="Replace the outer piling",
        opened_on=date(2026, 9, 1),
        actor="ops",
        berth_id=ids["berth"].id,
        due_on=date(2026, 9, 8),
    )
    open_work_order(
        connection,
        clock,
        summary="Order new fenders",
        opened_on=date(2026, 9, 1),
        actor="ops",
        due_on=date(2026, 12, 1),
    )
    orders = WorkOrderRepository(connection, clock).list_all()
    chased = [order.summary for order in orders if order.overdue_on(date(2026, 9, 20))]
    assert chased == [late.summary]
