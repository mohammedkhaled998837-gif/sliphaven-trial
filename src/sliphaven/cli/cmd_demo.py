"""A demo marina, so the tool can be tried in one command."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.domain.demo import seed_demo


@click.group()
def demo() -> None:
    """Fill an empty database with a small marina to explore."""


def register(root: click.Group) -> None:
    root.add_command(demo)


@demo.command("seed")
@click.pass_obj
def seed(context: AppContext) -> None:
    """Create two docks, six berths, three owners and one of each agreement."""
    summary = seed_demo(context.connection, context.clock, actor=context.require_actor())
    body = table(
        ["item", "count"],
        [
            ["marina", summary.marina],
            ["docks", str(summary.docks)],
            ["berths", str(summary.berths)],
            ["owners", str(summary.owners)],
            ["vessels", str(summary.vessels)],
            ["contracts", str(summary.contracts)],
            ["stays", str(summary.stays)],
        ],
    )
    hint = f"try: sliphaven invoice run --month {summary.billable_month:%Y-%m}"
    context.emit(
        {
            "marina": summary.marina,
            "docks": summary.docks,
            "berths": summary.berths,
            "owners": summary.owners,
            "vessels": summary.vessels,
            "contracts": summary.contracts,
            "stays": summary.stays,
        },
        body + "\n" + hint,
    )
