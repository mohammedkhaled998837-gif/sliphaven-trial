"""What a month's billing came to, and how much of it was settled.

The report follows the invoices raised for a period's own dates, which is why it
lives beside the cash and aging reports rather than inside either: money that
arrives in June for an April invoice belongs to April here and to June in the cash
report, and both answers are right for their question.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing, percent, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.collections import (
    Collections,
    CollectionTotals,
    OwnerCollection,
    build_collection_series,
    build_collections,
    collections_by_owner,
)
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds, parse_month


def _owner_row(owner: OwnerCollection) -> list[str]:
    return [
        owner.owner_name,
        str(owner.billed),
        str(owner.late_fees),
        str(owner.collected),
        str(owner.credited),
        str(owner.written_off),
        str(owner.still_owed),
    ]


def _print_by_owner(context: AppContext, period: DateRange, months: int) -> None:
    """One month's billing split by owner, with the total it has to add up to."""
    if months != 1:
        raise click.UsageError("--by-owner splits one month; drop --months or set it to 1")
    owners = collections_by_owner(context.connection, period)
    body = listing(
        ["owner", *COLLECTION_COLUMNS],
        [_owner_row(owner) for owner in owners],
        "no invoice was raised for that month",
    )
    owed = Money.sum(owner.still_owed for owner in owners)
    out_of_balance = [owner.owner_name for owner in owners if not owner.balances]
    footer = f"{period.start.strftime('%Y-%m')}: {len(owners)} owner(s), {owed} still owed"
    if out_of_balance:
        footer += "\nnot balanced for: " + ", ".join(out_of_balance)
    context.emit(
        {
            "month": period.start.strftime("%Y-%m"),
            "owners": [
                {
                    "owner": owner.owner_name,
                    "billed_cents": owner.billed.cents,
                    "late_fee_cents": owner.late_fees.cents,
                    "collected_cents": owner.collected.cents,
                    "credited_cents": owner.credited.cents,
                    "written_off_cents": owner.written_off.cents,
                    "still_owed_cents": owner.still_owed.cents,
                    "balances": owner.balances,
                }
                for owner in owners
            ],
            "still_owed_cents": owed.cents,
            "balances": not out_of_balance,
        },
        body + "\n" + footer,
    )


COLLECTION_COLUMNS = [
    "billed",
    "late fees",
    "collected",
    "credited",
    "written off",
    "still owed",
]


def _collection_row(found: Collections) -> list[str]:
    return [
        found.period.start.strftime("%Y-%m"),
        str(found.billed),
        str(found.late_fees),
        str(found.collected),
        str(found.credited),
        str(found.written_off),
        str(found.still_owed),
    ]


def _collection_payload(found: Collections) -> dict[str, object]:
    return {
        "month": found.period.start.strftime("%Y-%m"),
        "billed_cents": found.billed.cents,
        "late_fee_cents": found.late_fees.cents,
        "collected_cents": found.collected.cents,
        "credited_cents": found.credited.cents,
        "written_off_cents": found.written_off.cents,
        "still_owed_cents": found.still_owed.cents,
        "collected_share": float(round(found.collected_share, 4)),
        "balances": found.balances,
    }


@report.command("collections")
@click.option("--month", default=None, help="Month to follow, as YYYY-MM. Defaults to this one.")
@click.option(
    "--months",
    default=1,
    type=click.IntRange(1, 24),
    help="How many months to follow, ending with that one.",
)
@click.option(
    "--as-of",
    "as_of",
    default=None,
    type=DateParam(),
    help="Read the settlements up to this day instead of everything recorded since.",
)
@click.option(
    "--by-owner",
    "by_owner",
    is_flag=True,
    help="Split the month by owner instead of printing one row.",
)
@click.option(
    "--by-dock",
    "by_dock",
    is_flag=True,
    help="Split the month by dock instead of printing one row.",
)
@click.pass_obj
def collections(
    context: AppContext,
    month: str | None,
    months: int,
    as_of: date | None,
    by_owner: bool,
    by_dock: bool,
) -> None:
    """What a month's billing came to, and how much of it was settled.

    The rows follow the invoices raised for that month's periods, so a payment that
    arrives later still counts against the month it settles. Money that came in for
    an older invoice is in ``report cash``, not here. ``--months`` repeats the
    report backwards from that month, which is how a season's collection reads.
    ``--by-owner`` splits one month by owner, largest debt first: it is the list the
    office works from when it chases the money.
    """
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    if as_of is not None and months != 1:
        raise click.UsageError("--as-of reads one month; drop --months or set it to 1")
    if by_owner and by_dock:
        raise click.UsageError("split by owner or by dock, not both")
    if by_dock:
        from sliphaven.cli.cmd_report_docks import print_by_dock

        print_by_dock(context, period, months)
        return
    if by_owner:
        _print_by_owner(context, period, months)
        return
    series = (
        (build_collections(context.connection, period, as_of=as_of),)
        if as_of is not None
        else build_collection_series(context.connection, ending=period, months=months)
    )
    totals = CollectionTotals(months=series)
    rows = [_collection_row(found) for found in series]
    if months > 1:
        rows.append(
            [
                "total",
                str(totals.billed),
                str(totals.late_fees),
                str(totals.collected),
                str(totals.credited),
                str(totals.written_off),
                str(totals.still_owed),
            ]
        )
    body = table(["month", *COLLECTION_COLUMNS], rows)
    charged = totals.billed + totals.late_fees
    footer = (
        f"{series[0].period.start.isoformat()} to {series[-1].period.end.isoformat()}: "
        f"{charged} charged, {totals.collected} collected "
        f"({percent(totals.collected_share)}), {totals.still_owed} still owed"
    )
    if not totals.balances:
        # A report that does not add up is a defect, and it says so out loud.
        footer += "\nthe figures do not balance: charged and settled differ"
    payload = (
        _collection_payload(series[0])
        if months == 1
        else {
            "months": [_collection_payload(found) for found in series],
            "totals": {
                "billed_cents": totals.billed.cents,
                "late_fee_cents": totals.late_fees.cents,
                "collected_cents": totals.collected.cents,
                "credited_cents": totals.credited.cents,
                "written_off_cents": totals.written_off.cents,
                "still_owed_cents": totals.still_owed.cents,
                "collected_share": float(round(totals.collected_share, 4)),
            },
            "balances": totals.balances,
        }
    )
    context.emit(payload, body + "\n" + footer)
