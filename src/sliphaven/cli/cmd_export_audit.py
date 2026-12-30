"""The audit trail as a file the office can hand to an accountant."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("audit")
@period_options
@click.option("--who", "actor", default=None, help="Only this actor's events.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def audit_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    actor: str | None,
    destination: str,
) -> None:
    """Write every audit event of a period, oldest first, with what it changed.

    The trail is what an accountant asks for when a figure is questioned, so the file carries the
    day, the actor, the action, the record it touched and the detail the command wrote.
    """
    from sliphaven.store.repositories.audit import AuditRepository

    period = period_from_options(month, start, end)
    events = AuditRepository(context.connection, context.clock).between(
        f"{period.start.isoformat()}T00:00:00", f"{period.end.isoformat()}T00:00:00"
    )
    rows = [event for event in events if actor is None or event.actor == actor]
    written = write_csv(
        Path(destination),
        ["at", "actor", "action", "entity", "entity_id", "detail"],
        [
            [event.at, event.actor, event.action, event.entity, event.entity_id, event.detail]
            for event in rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "period": str(period),
            "actor": actor,
            "first": rows[0].at if rows else None,
            "last": rows[-1].at if rows else None,
        },
        f"{written} audit event(s) written to {destination}",
    )
