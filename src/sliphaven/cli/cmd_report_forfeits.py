"""Deposits the marina kept, and the reason it gave for each one."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.forfeits import build_forfeits


@report.command("forfeits")
@period_options
@click.pass_obj
def forfeits(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """What was kept out of deposits, with the reason on each line.

    A forfeit is revenue with a story attached. The office wants the list before an owner
    argues about it, and the reasons grouped, because keeping deposits for the same reason
    month after month says something about the berths rather than about the owners.
    """
    period = period_from_options(month, start, end)
    found = build_forfeits(context.connection, period)
    body = (
        table(
            ["kept on", "owner", "berth", "amount", "reason"],
            [
                [
                    row.moved_on.isoformat(),
                    row.owner_name,
                    row.berth_code,
                    str(row.amount),
                    row.reason,
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no deposit was kept in that window"
    )
    lines = [body]
    for reason, amount in found.by_reason().items():
        lines.append(f"  {reason}: {amount}")
    lines.append(
        f"{period.start.isoformat()} to {period.end.isoformat()}: "
        f"{len(found.rows)} forfeit(s) over {found.owners} contract(s), {found.total} kept"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "forfeits": [
                {
                    "contract_id": row.contract_id,
                    "owner": row.owner_name,
                    "berth": row.berth_code,
                    "amount_cents": row.amount.cents,
                    "reason": row.reason,
                    "kept_on": row.moved_on.isoformat(),
                }
                for row in found.rows
            ],
            "by_reason_cents": {
                reason: amount.cents for reason, amount in found.by_reason().items()
            },
            "contracts": found.owners,
            "total_cents": found.total.cents,
        },
        "\n".join(lines),
    )
