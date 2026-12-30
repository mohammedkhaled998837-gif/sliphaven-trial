"""Owners on file who look like the same person twice."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.duplicates import duplicates_for_owner, find_duplicates
from sliphaven.store.repositories.owners import OwnerRepository


@report.command("duplicates")
@click.option("--owner", "owner_id", default=None, help="Only the pairs one owner appears in.")
@click.pass_obj
def duplicates(context: AppContext, owner_id: str | None) -> None:
    """Owner records that may be the same person twice, with the reason they were paired.

    A duplicate starts as a typing shortcut and ends as two balances and two sets of reminders, so
    the pairs are listed strongest evidence first: a shared phone or email first, a shared name
    after, because a shared name alone is common enough to be noise.
    """
    owners = OwnerRepository(context.connection, context.clock).list_all()
    found = (
        duplicates_for_owner(context.connection, owners, owner_id)
        if owner_id is not None
        else find_duplicates(context.connection, owners)
    )
    body = (
        table(
            ["first", "second", "why"],
            [[pair.first.name, pair.second.name, pair.reason] for pair in found],
        )
        if found
        else "no two owner records look like the same person"
    )
    context.emit(
        {
            "count": len(found),
            "pairs": [
                {
                    "first": pair.first.id,
                    "first_name": pair.first.name,
                    "second": pair.second.id,
                    "second_name": pair.second.name,
                    "reason": pair.reason,
                }
                for pair in found
            ],
        },
        body,
    )
