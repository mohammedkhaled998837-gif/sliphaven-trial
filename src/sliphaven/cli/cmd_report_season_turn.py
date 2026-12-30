"""The week a season turns, on one screen."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, DateParam, field_table
from sliphaven.cli.report_group import report


@report.command("season-turn")
@click.option("--on", default=None, type=DateParam(), help="The day to read the turn from.")
@click.option(
    "--days",
    default=7,
    show_default=True,
    type=click.IntRange(1, 60),
    help="How far into the new season to count the agreements that start.",
)
@click.pass_obj
def season_turn(context: AppContext, on: object, days: int) -> None:
    """What the season turn settles: contracts ending, deposits to return, meters to read.

    Each of those is its own report. Read together on the week the season turns they are the
    week's work, in the order it has to be done.
    """
    from datetime import date

    from sliphaven.domain.reports.season_turn import build_season_turn

    day = on if isinstance(on, date) else context.clock.today()
    found = build_season_turn(context.connection, context.clock, on=day, days=days)
    body = field_table(
        [
            ("read on", found.on.isoformat()),
            ("season turns", found.turn_on.isoformat()),
            ("days to turn", str(found.days_to_turn)),
            ("contracts ending", str(found.contracts_ending)),
            ("renewals drafted", str(found.renewals_drafted)),
            ("renewals to draft", str(found.undrafted)),
            ("billed last season", str(found.billed_last_season)),
            ("deposits to return", str(found.deposits_to_return)),
            ("deposits held for", f"{found.deposits_held_for} contract(s)"),
            ("agreements starting", str(found.agreements_after)),
            ("meters unread", str(found.meters_unread)),
        ]
    )
    context.emit(
        {
            "on": found.on.isoformat(),
            "turn_on": found.turn_on.isoformat(),
            "days_to_turn": found.days_to_turn,
            "contracts_ending": found.contracts_ending,
            "renewals_drafted": found.renewals_drafted,
            "renewals_to_draft": found.undrafted,
            "billed_last_season_cents": found.billed_last_season.cents,
            "deposits_to_return_cents": found.deposits_to_return.cents,
            "deposits_held_for": found.deposits_held_for,
            "agreements_after": found.agreements_after,
            "meters_unread": found.meters_unread,
        },
        body,
    )
