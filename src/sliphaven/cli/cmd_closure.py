"""Closures: windows where a berth or a whole dock cannot be used."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.impact import preview_closure
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Closure
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.closures import ClosureRepository


@click.group()
def closure() -> None:
    """Record and remove closures."""


def register(root: click.Group) -> None:
    root.add_command(closure)


@closure.command("add")
@click.option("--berth", "berth_id", default=None)
@click.option("--dock", "dock_id", default=None)
@click.option("--start", required=True, type=DateParam())
@click.option("--end", required=True, type=DateParam())
@click.option("--reason", required=True)
@click.pass_obj
def add(
    context: AppContext,
    berth_id: str | None,
    dock_id: str | None,
    start: date,
    end: date,
    reason: str,
) -> None:
    """Close one berth or one dock for a window."""
    if (berth_id is None) == (dock_id is None):
        raise ValidationError("pass exactly one of --berth or --dock")
    berth_id, dock_id = resolve.place(context.connection, context.clock, berth_id, dock_id)
    record = ClosureRepository(context.connection, context.clock).create(
        berth_id=berth_id,
        dock_id=dock_id,
        period=DateRange(start, end),
        reason=reason,
        actor=context.require_actor(),
    )
    context.emit(_payload(record), f"closure {record.id} recorded for {record.period}")


@closure.command("impact")
@click.option("--berth", "berth_id", default=None)
@click.option("--dock", "dock_id", default=None)
@click.option("--start", required=True, type=DateParam())
@click.option("--end", required=True, type=DateParam())
@click.pass_obj
def impact(
    context: AppContext,
    berth_id: str | None,
    dock_id: str | None,
    start: date,
    end: date,
) -> None:
    """Show which contracts and stays a proposed closure would disturb."""
    if (berth_id is None) == (dock_id is None):
        raise ValidationError("pass exactly one of --berth or --dock")
    berth_id, dock_id = resolve.place(context.connection, context.clock, berth_id, dock_id)
    result = preview_closure(
        context.connection,
        context.clock,
        period=DateRange(start, end),
        berth_id=berth_id,
        dock_id=dock_id,
    )
    codes = resolve.place_codes(context.connection, context.clock)
    body = (
        table(
            ["kind", "reference", "berth", "from", "to", "status"],
            [
                [
                    claim.kind,
                    claim.reference,
                    codes.get(claim.berth_id, claim.berth_id),
                    claim.period.start.isoformat(),
                    claim.period.end.isoformat(),
                    claim.status,
                ]
                for claim in result.claims
            ],
        )
        if result.claims
        else "nothing would be disturbed"
    )
    context.emit(
        {
            "scope": result.scope,
            "period": str(result.period),
            "claims": [
                {
                    "kind": claim.kind,
                    "reference": claim.reference,
                    "berth_id": claim.berth_id,
                    "status": claim.status,
                    "afloat": claim.afloat,
                }
                for claim in result.claims
            ],
            "afloat": len(result.afloat),
        },
        body,
    )


@closure.command("list")
@click.pass_obj
def list_closures(context: AppContext) -> None:
    """List closures."""
    records = ClosureRepository(context.connection, context.clock).list_all()
    codes = resolve.place_codes(context.connection, context.clock)
    body = table(
        ["id", "berth", "dock", "from", "to", "reason"],
        [
            [
                r.id,
                codes.get(r.berth_id or "", "-"),
                codes.get(r.dock_id or "", "-"),
                r.period.start.isoformat(),
                r.period.end.isoformat(),
                r.reason,
            ]
            for r in records
        ],
    )
    context.emit({"closures": [_payload(record) for record in records]}, body)


@closure.command("remove")
@click.argument("closure_id")
@click.pass_obj
def remove(context: AppContext, closure_id: str) -> None:
    """Remove a closure that was recorded by mistake."""
    ClosureRepository(context.connection, context.clock).remove(
        closure_id, actor=context.require_actor()
    )
    context.emit({"id": closure_id, "removed": True}, f"closure {closure_id} removed")


def _payload(record: Closure) -> dict[str, object]:
    return {
        "id": record.id,
        "berth_id": record.berth_id,
        "dock_id": record.dock_id,
        "from": record.period.start.isoformat(),
        "to": record.period.end.isoformat(),
        "reason": record.reason,
    }


@closure.command("extend")
@click.argument("closure_id")
@click.option("--to", "new_end", default=None, type=DateParam(), help="The new last day.")
@click.option(
    "--days", default=None, type=click.IntRange(min=1), help="Or push it out by this many."
)
@click.pass_obj
def extend(context: AppContext, closure_id: str, new_end: date | None, days: int | None) -> None:
    """Push a closure's last day out because the work overran.

    A pontoon job that runs three days long is the normal case. Extending keeps the same closure
    with the same reason on the record, so the file reads as one job that took longer rather than
    two jobs nobody can reconcile. `--days 3` pushes it out from where it stands, which is what the
    contractor actually says; `--to` names the day.
    """
    if (new_end is None) == (days is None):
        raise click.UsageError("give either --to or --days, not both")
    repository = ClosureRepository(context.connection, context.clock)
    if new_end is None:
        current = repository.get(closure_id)
        new_end = date.fromordinal(current.period.end.toordinal() + int(days or 0))
    record = repository.extend(closure_id, new_end, actor=context.require_actor())
    codes = resolve.place_codes(context.connection, context.clock)
    where = codes.get(record.berth_id or record.dock_id or "", "?")
    context.emit(
        {
            "id": record.id,
            "berth": record.berth_id,
            "dock": record.dock_id,
            "from": record.period.start.isoformat(),
            "to": record.period.end.isoformat(),
            "reason": record.reason,
        },
        f"closure on {where} now runs to {record.period.end.isoformat()}",
    )
