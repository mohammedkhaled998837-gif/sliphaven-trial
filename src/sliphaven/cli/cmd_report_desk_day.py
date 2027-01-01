"""One day at the desk: what came in, what went back and what was given up on."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.desk_day import build_desk_day
from sliphaven.money import Money


@report.command("desk-day")
@click.option("--on", "day", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def desk_day(context: AppContext, day: date | None) -> None:
    """One day at the desk: what came in, what went back, what was given up on.

    The morning asks what happened yesterday. Each figure comes from the report that owns it, so
    the day sheet cannot disagree with the month it belongs to.
    """
    on = day or context.clock.today()
    found = build_desk_day(context.connection, context.clock, day=on)
    rows = [[method, str(amount)] for method, amount in sorted(found.taken.items())]
    if not rows:
        rows = [["nothing taken", str(Money.zero())]]
    body = table(["where it came from", "amount"], rows)
    lines = [
        body,
        f"taken {found.total_taken} over {found.payments} payment(s)",
        f"billed {found.billed}, voided {found.voided}, credited {found.credited}",
        f"payments reversed {found.reversed_payments}",
        f"deposits moved {found.deposits_moved}; refunded {found.given_back}",
        f"written off {found.given_up}; {found.disputes_raised} querie(s) raised",
        f"{found.deposits_still_held} held for owners",
    ]
    if found.quiet:
        lines.append("nothing moved at the desk on that day")
    context.emit(
        {
            "day": on.isoformat(),
            "taken_cents": found.total_taken.cents,
            "by_method_cents": {method: amount.cents for method, amount in found.taken.items()},
            "payments": found.payments,
            "billed_cents": found.billed.cents,
            "voided_cents": found.voided.cents,
            "credited_cents": found.credited.cents,
            "reversed_cents": found.reversed_payments.cents,
            "deposits_moved_cents": found.deposits_moved.cents,
            "refunded_cents": found.given_back.cents,
            "written_off_cents": found.given_up.cents,
            "disputes_raised": found.disputes_raised,
            "deposits_held_cents": found.deposits_still_held.cents,
            "quiet": found.quiet,
        },
        "\n".join(lines),
    )
