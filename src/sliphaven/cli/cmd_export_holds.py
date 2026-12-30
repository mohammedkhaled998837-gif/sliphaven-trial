"""The holds sheet: every berth promised to somebody, and what the promise is worth."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.holds import build_holds_report, build_outcome_report


@export.command("holds")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def holds_export(context: AppContext, as_of: date | None, destination: str) -> None:
    """Write every hold still standing with what its days would have earned.

    The list the office rings through before it promises another berth: who is holding what, until
    when, and what the promise is costing the yard.
    """
    today = as_of or context.clock.today()
    found = build_holds_report(context.connection, on=today)
    rows = [
        [
            row.berth_code,
            row.berth_class,
            row.holder,
            row.contact or "",
            row.from_date.isoformat(),
            row.until.isoformat(),
            str(row.days),
            str(row.days_left),
            str(row.worth),
            row.hold_id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "berth",
            "class",
            "held_for",
            "contact",
            "from",
            "until",
            "days",
            "days_left",
            "worth",
            "id",
        ],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "holds": len(rows),
            "worth_cents": found.worth.cents,
            "expiring": len(found.expiring),
        },
        f"{len(rows)} hold(s) written to {path}; {found.worth} of berth-days promised",
    )


@export.command("hold-outcomes")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def hold_outcomes_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the holds that ended in a window and what became of each.

    The sheet for the conversation about how the yard's promises go: which prospects came back,
    which went quiet, and how many of the berths held off the market turned into money. It is the
    only record of the answer, because the hold is gone by the time anybody asks.
    """
    found = build_outcome_report(context.connection, start=start, end=end)
    rows = [
        [
            row.berth_code,
            row.holder,
            row.ended_on.isoformat(),
            "let go" if row.released else "ran out",
            "" if row.booked_on is None else row.booked_on.isoformat(),
            row.hold_id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(path, ["berth", "held_for", "ended_on", "how", "booked_on", "id"], rows)
    context.emit(
        {
            "path": str(path),
            "ended": found.ended,
            "booked": found.booked,
            "rate": found.rate,
        },
        f"{found.ended} hold(s) written to {path}; {found.booked} became a booking",
    )
