"""Where the marina stands: what it holds, what it is owed and what it owes back."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.cash import cash_position, position_series


@report.command("position-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def position_trend(context: AppContext, months: int) -> None:
    """Where the marina stood at the end of each month, side by side.

    One position says where it stands; the series says whether it is getting better, which is the
    question a season asks. Every point is read from the same ledger as of its own month end.
    """
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    ending = month_bounds(today.year, today.month)
    series = position_series(context.connection, context.clock, months=months, ending=ending)
    body = table(
        ["month", "cash", "owed to us", "held for owners", "earned"],
        [
            [
                label,
                str(found.cash),
                str(found.receivable),
                str(found.deposits_held),
                str(found.revenue),
            ]
            for label, found in series
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "cash_cents": found.cash.cents,
                    "receivable_cents": found.receivable.cents,
                    "deposits_held_cents": found.deposits_held.cents,
                    "revenue_cents": found.revenue.cents,
                    "reconciles": found.reconciles,
                }
                for label, found in series
            ]
        },
        body,
    )


@report.command("position")
@click.option(
    "--as-of",
    "as_of",
    default=None,
    type=DateParam(),
    help="Read the position as it stood at the end of that day.",
)
@click.pass_obj
def position(context: AppContext, as_of: date | None) -> None:
    """The ledger said the way an owner asks it: cash, owed to us, held for others, earned.

    The trial balance is a bookkeeping document. This is the same figures at the end of a season:
    what is in the bank, what is still owed to the marina, what it is holding for owners, and
    what it earned.
    """
    found = cash_position(context.connection, context.clock, as_of=as_of)
    rows = [
        ["cash in hand", str(found.cash)],
        ["owed to the marina", str(found.receivable)],
        ["held for owners", str(found.deposits_held)],
        ["earned so far", str(found.revenue)],
    ]
    body = table(["where it stands", "amount"], rows)
    footer = (
        "the books balance"
        if found.reconciles
        else "the books do not balance: check the ledger before reporting this"
    )
    context.emit(
        {
            "as_of": (as_of or context.clock.today()).isoformat(),
            "cash_cents": found.cash.cents,
            "receivable_cents": found.receivable.cents,
            "deposits_held_cents": found.deposits_held.cents,
            "revenue_cents": found.revenue.cents,
            "balances_cents": dict(found.balances),
            "reconciles": found.reconciles,
        },
        body + "\n" + footer,
    )
