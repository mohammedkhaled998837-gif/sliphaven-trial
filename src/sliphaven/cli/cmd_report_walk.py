"""How long since anybody walked each berth."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.coverage import (
    DEFAULT_INTERVAL_DAYS,
    build_coverage_report,
    build_walk_load,
)


@click.command("walk-coverage")
@click.option(
    "--days",
    "interval",
    default=DEFAULT_INTERVAL_DAYS,
    show_default=True,
    type=click.IntRange(min=1),
    help="How long a berth may go unwalked before it counts as stale.",
)
@click.option("--stale-only", is_flag=True, help="Only the berths past the interval.")
@click.option("--dock", "dock_ref", default=None, help="Only one pontoon, by code or id.")
@click.pass_obj
def walk_coverage(
    context: AppContext, interval: int, stale_only: bool, dock_ref: str | None
) -> None:
    """Every berth with the last walk that covered it, longest-unwalked first.

    The walks the yard did are on record; the berths they skipped are the ones that fail in the
    first October gale. A berth with no walk on it at all comes first, because it has gone longest
    and because nobody has ever looked at it.
    """
    found = build_coverage_report(
        context.connection, context.clock, interval=interval, dock_ref=dock_ref
    )
    rows = [
        row
        for row in found.rows
        if not stale_only or row.days_since is None or row.days_since >= interval
    ]
    body = (
        table(
            ["berth", "dock", "last walked", "days", "open"],
            [
                [
                    row.berth_code,
                    row.dock_code,
                    "never" if row.last_walked_on is None else row.last_walked_on.isoformat(),
                    "never" if row.days_since is None else str(row.days_since),
                    str(row.open_findings),
                ]
                for row in rows
            ],
        )
        + f"\n{found.stale} of {found.berths} berth(s) past {interval} day(s),"
        f" {found.never} never walked, the longest {found.oldest} day(s)"
        if rows
        else f"every berth has been walked within {interval} day(s)"
    )
    context.emit(
        {
            "interval_days": interval,
            "berths": found.berths,
            "stale": found.stale,
            "never": found.never,
            "covered": found.covered,
            "oldest_days": found.oldest,
            "walks": [
                {
                    "berth": row.berth_code,
                    "dock": row.dock_code,
                    "last_walked_on": None
                    if row.last_walked_on is None
                    else row.last_walked_on.isoformat(),
                    "days_since": row.days_since,
                    "open_findings": row.open_findings,
                }
                for row in rows
            ],
        },
        body,
    )


@click.command("walk-load")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def walk_load(context: AppContext, start: date, end: date) -> None:
    """Who walks the yard, how often, and what their walks come back with.

    A walk that turns up nothing every time is either a yard with nothing wrong or somebody going
    round without looking, and counting what each person's walks find is the only way to tell them
    apart. It is not a league table: it is the question of whether the rota is being worked at all.
    """
    found = build_walk_load(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["who", "walks", "findings", "urgent", "last walk"],
            [
                [
                    row.walked_by,
                    str(row.walks),
                    str(row.findings),
                    str(row.urgent),
                    row.last_walked_on.isoformat(),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.walks} walk(s) by {found.walkers} person(s), {found.findings} finding(s),"
        f" the quietest walk {found.quietest}"
        if found.rows
        else f"nobody walked the dock between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "walks": found.walks,
            "findings": found.findings,
            "walkers": found.walkers,
            "people": [
                {
                    "who": row.walked_by,
                    "walks": row.walks,
                    "findings": row.findings,
                    "urgent": row.urgent,
                    "per_walk": round(row.per_walk, 2),
                    "last_walked_on": row.last_walked_on.isoformat(),
                }
                for row in found.rows
            ],
        },
        body,
    )


def register(root: click.Group) -> None:
    """Attach the coverage report to the report group the other module created."""
    group = root.commands.get("report")
    if not isinstance(group, click.Group):
        raise RuntimeError("the report group has to be registered before the walk reports")
    group.add_command(walk_coverage)
    group.add_command(walk_load)
