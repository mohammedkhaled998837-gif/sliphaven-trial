"""Folding a duplicate owner record into the one that is really theirs."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.owner_merge import merge_owners, plan_merge


def register(root: click.Group) -> None:
    """Attach the merge command to the owner group."""
    group = root.commands.get("owner")
    if not isinstance(group, click.Group):
        raise RuntimeError("the owner group has to be registered before its merge")
    group.add_command(merge)


@click.command("merge")
@click.argument("source")
@click.option("--into", "target", required=True, help="The owner that keeps the record.")
@click.option("--on", "merged_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option(
    "--same-person",
    is_flag=True,
    help="Fold them even though the two records carry different contact details.",
)
@click.option("--dry-run", is_flag=True, help="Show what would move, write nothing.")
@click.pass_obj
def merge(
    context: AppContext,
    source: str,
    target: str,
    merged_on: date | None,
    same_person: bool,
    dry_run: bool,
) -> None:
    """Fold one owner record into another and move everything that pointed at it.

    The same person typed twice means two balances to chase for one owner, so the duplicate's boats,
    contracts, stays and waiting entries move onto the record that survives, and the duplicate stays
    on file pointing at it. Two records with different contact details are refused unless
    `--same-person` says outright that they are one person.
    """
    on = merged_on or context.clock.today()
    if dry_run:
        plan = plan_merge(context.connection, context.clock, source, target)
    else:
        plan = merge_owners(
            context.connection,
            context.clock,
            source,
            target,
            on=on,
            actor=context.require_actor(),
            same_person=same_person,
        )
    body = table(
        ["record", "rows"],
        [[table_name, str(count)] for table_name, count in plan.moved.items()],
    )
    verb = "would move" if dry_run else "moved"
    context.emit(
        {
            "source": plan.source.id,
            "source_name": plan.source.name,
            "target": plan.target.id,
            "target_name": plan.target.name,
            "dry_run": dry_run,
            "moved": plan.moved,
            "total": plan.total,
        },
        body + f"\n{verb} {plan.total} record(s) from {plan.source.name} to {plan.target.name}",
    )
