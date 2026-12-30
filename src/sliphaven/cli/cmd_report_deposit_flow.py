"""The deposits that moved in a month, and the balance they moved from and to."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.deposit_flow import KIND_ORDER, build_deposit_flow


@report.command("deposit-flow")
@period_options
@click.pass_obj
def deposit_flow(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """What deposits came in, went back and were kept, and what is held at the end.

    The office is asked what it took in and what it holds. Both come from the movements
    themselves, so the closing figure is the opening one plus what moved rather than a
    second count of the same money.
    """
    period = period_from_options(month, start, end)
    found = build_deposit_flow(context.connection, period)
    body = table(
        ["movement", "count", "amount"],
        [[kind, str(found.count_by_kind[kind]), str(found.by_kind[kind])] for kind in KIND_ORDER],
    )
    lines = [
        body,
        f"opening {found.opening}",
        f"net {found.net}",
        f"closing {found.closing}",
        "the figures reconcile"
        if found.reconciles()
        else "the figures do not reconcile: check the deposit records",
    ]
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "by_kind_cents": {kind: found.by_kind[kind].cents for kind in KIND_ORDER},
            "count_by_kind": {kind: found.count_by_kind[kind] for kind in KIND_ORDER},
            "count": found.count,
            "opening_cents": found.opening.cents,
            "net_cents": found.net.cents,
            "closing_cents": found.closing.cents,
            "reconciles": found.reconciles(),
        },
        "\n".join(lines),
    )
