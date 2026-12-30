"""The maintenance log as a sheet: every job, what it cost and who did it."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.work_steps import build_open_steps
from sliphaven.money import Money
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository


@export.command("work-orders")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def work_orders_export(context: AppContext, destination: str) -> None:
    """Write every work order with the site, the contractor, the dates and what it cost.

    The maintenance log is what the yard argues with the contractor from, and what the office takes
    to the season review when somebody asks why the pontoon works cost what they did.
    """
    berths = {
        item.id: item.code for item in BerthRepository(context.connection, context.clock).list_all()
    }
    docks = {
        item.id: item.code for item in DockRepository(context.connection, context.clock).list_all()
    }
    orders = WorkOrderRepository(context.connection, context.clock).list_all()
    rows = [
        [
            order.opened_on.isoformat(),
            order.summary,
            berths.get(order.berth_id or "", "") or docks.get(order.dock_id or "", ""),
            order.contractor or "",
            order.status.value,
            order.due_on.isoformat() if order.due_on else "",
            order.completed_on.isoformat() if order.completed_on else "",
            str(order.cost),
            str(order.billed),
            order.id,
        ]
        for order in orders
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "opened_on",
            "summary",
            "site",
            "contractor",
            "status",
            "due_on",
            "completed_on",
            "cost",
            "billed",
            "id",
        ],
        rows,
    )
    spent = Money.sum(order.cost for order in orders)
    context.emit(
        {"path": str(path), "work_orders": len(rows), "cost_cents": spent.cents},
        f"{len(rows)} work order(s) written to {path}; {spent} spent",
    )


@export.command("open-steps")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def open_steps_export(context: AppContext, destination: str) -> None:
    """Write the steps nobody has ticked, one line each, for the contractor.

    The sheet that goes to whoever is doing the work: the job, the step, and how long the job has
    been open. A contractor who has the list rings about the painting; one who has a sentence does
    the sentence.
    """
    found = build_open_steps(context.connection, context.clock)
    rows = [
        [
            row.order.id,
            row.order.summary,
            row.order.contractor or "",
            str(step.ordinal),
            step.body,
            str(row.days_open),
        ]
        for row in found.rows
        for step in row.open_steps
    ]
    path = Path(destination)
    write_csv(path, ["job", "summary", "contractor", "step", "what", "days_open"], rows)
    context.emit(
        {
            "path": str(path),
            "jobs": found.count,
            "steps": len(rows),
        },
        f"{len(rows)} step(s) on {found.count} job(s) written to {path}",
    )
