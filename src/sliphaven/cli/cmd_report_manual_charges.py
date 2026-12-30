"""What the office put on bills by hand in a month, and what it said it was for."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.manual_charges import build_charge_log


@report.command("manual-charges")
@period_options
@click.pass_obj
def manual_charges(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Charges typed onto invoices by hand, with the words that were used.

    Tariff money is predictable; this is not. Reading it back shows a berth that costs its
    owner a repair every month, and a description that says nothing tells the auditor the
    office was in a hurry.
    """
    period = period_from_options(month, start, end)
    found = build_charge_log(context.connection, period)
    body = (
        table(
            ["at", "invoice", "owner", "kind", "amount", "description", "by"],
            [
                [
                    row.at.strftime("%Y-%m-%d %H:%M"),
                    row.invoice_number,
                    row.owner_name,
                    row.kind,
                    str(row.amount),
                    row.description,
                    row.actor,
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "nobody put a charge on a bill in that window"
    )
    lines = [body]
    for kind, amount in found.by_kind().items():
        lines.append(f"  {kind}: {amount}")
    lines.append(
        f"{period.start.isoformat()} to {period.end.isoformat()}: "
        f"{len(found.rows)} charge(s) on {found.invoices} invoice(s), {found.total} in total"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "charges": [
                {
                    "at": row.at.isoformat(),
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "kind": row.kind,
                    "description": row.description,
                    "amount_cents": row.amount.cents,
                    "actor": row.actor,
                }
                for row in found.rows
            ],
            "by_kind_cents": {kind: amount.cents for kind, amount in found.by_kind().items()},
            "by_actor": found.by_actor(),
            "invoices": found.invoices,
            "count": len(found.rows),
            "total_cents": found.total.cents,
        },
        "\n".join(lines),
    )
