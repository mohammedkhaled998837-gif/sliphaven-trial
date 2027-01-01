"""What is owed and how late it is: arrears, overdue invoices and the fee they earn.

These are the reports the office works through when it chases money, and they are
the ones that have to agree with the charging command about what a late fee comes
to. They sit together so that agreement is visible in one file.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing, table
from sliphaven.cli.report_group import report
from sliphaven.domain.instalments import plan_for
from sliphaven.domain.invoicing.late_fee import fee_still_due
from sliphaven.domain.reports.earnings import arrears_by_owner
from sliphaven.domain.reports.overdue import OverdueInvoice, overdue_invoices
from sliphaven.money import Money
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.settings import GRACE_DAYS, LATE_FEE_BPS, SettingsRepository


@report.command("arrears")
@click.option("--as-of", "as_of", default=None, type=DateParam(), help="Defaults to today.")
@click.option(
    "--late-fee-bps",
    "late_fee_bps",
    default=None,
    type=int,
    help="Add the late fee each owner's overdue invoices have earned by today.",
)
@click.pass_obj
def arrears(context: AppContext, as_of: date | None, late_fee_bps: int | None) -> None:
    """Owners who still owe money, largest balance first."""
    rows = arrears_by_owner(context.connection, as_of=as_of)
    fees = _late_fees_by_owner(context, as_of=as_of, rate_bps=late_fee_bps)
    body = listing(
        ["owner", "invoices", "outstanding", "on a plan", "to chase"]
        + (["fee today"] if fees else []),
        [
            [
                row.owner_name,
                str(row.invoice_count),
                str(row.outstanding),
                str(row.on_plan),
                str(row.uncovered),
                *([str(fees.get(row.owner_name, Money.zero()))] if fees else []),
            ]
            for row in rows
        ],
        "nothing is owed",
    )
    context.emit(
        {
            "owners": [
                {
                    "owner_id": row.owner_id,
                    "owner": row.owner_name,
                    "invoices": row.invoice_count,
                    "outstanding_cents": row.outstanding.cents,
                    "on_plan_cents": row.on_plan.cents,
                    "uncovered_cents": row.uncovered.cents,
                    **(
                        {"late_fee_today_cents": fees.get(row.owner_name, Money.zero()).cents}
                        if fees
                        else {}
                    ),
                }
                for row in rows
            ],
            "total_cents": sum(row.outstanding.cents for row in rows),
            "on_plan_cents": sum(row.on_plan.cents for row in rows),
            "uncovered_cents": sum(row.uncovered.cents for row in rows),
            "late_fee_total_cents": sum(fee.cents for fee in fees.values()),
        },
        body,
    )


def late_fee_terms(
    context: AppContext, *, rate_bps: int | None = None, grace_days: int | None = None
) -> tuple[int, int]:
    """The rate and the grace period a fee command uses when it is not told.

    Every command that quotes or charges a fee reads its terms here, so a marina
    that changes `late_fee_bps` sees the same figure in the quote and the charge.
    """
    marina = MarinaRepository(context.connection, context.clock).require_first()
    settings = SettingsRepository(context.connection, context.clock)
    rate = rate_bps if rate_bps is not None else settings.get_int(marina.id, LATE_FEE_BPS)
    grace = grace_days if grace_days is not None else settings.get_int(marina.id, GRACE_DAYS)
    return rate, grace


def _late_fees_by_owner(
    context: AppContext, *, as_of: date | None, rate_bps: int | None
) -> dict[str, Money]:
    """What each owner's overdue invoices have earned by the day the report is for.

    Nothing is charged here: the figure answers "what would a sweep take today",
    with the same arithmetic `invoice late-fee` uses.
    """
    rate, grace = late_fee_terms(context, rate_bps=rate_bps)
    if rate <= 0:
        return {}
    today = as_of or context.clock.today()
    charged = LateFeeRepository(context.connection, context.clock).totals(as_of=today)
    totals: dict[str, Money] = {}
    for overdue in overdue_invoices(context.connection, today=today, grace_days=grace):
        fee = fee_still_due(
            overdue.principal + charged.get(overdue.invoice_id, Money.zero()),
            charged=charged.get(overdue.invoice_id, Money.zero()),
            days_late=overdue.days_late,
            later=overdue.later,
            rate_bps=rate,
        )
        totals[overdue.owner_name] = totals.get(overdue.owner_name, Money.zero()) + fee
    return totals


def _fees_for(
    context: AppContext, rows: list[OverdueInvoice], *, rate: int, on: date
) -> dict[str, Money]:
    """The fee each of these invoices would be charged if the sweep ran on ``on``."""
    if rate <= 0:
        return {}
    charged = LateFeeRepository(context.connection, context.clock).totals(as_of=on)
    return {
        row.invoice_id: fee_still_due(
            row.principal + charged.get(row.invoice_id, Money.zero()),
            charged=charged.get(row.invoice_id, Money.zero()),
            days_late=row.days_late,
            later=row.later,
            rate_bps=rate,
        )
        if not _kept_plan(context, row.invoice_id, on)
        # A kept plan holds the fee back, so quoting one here would promise the office
        # a charge the charging command then refuses.
        else Money.zero()
        for row in rows
    }


def _kept_plan(context: AppContext, invoice_id: str, on: date) -> bool:
    """True when a payment plan covers the invoice and the owner is keeping to it."""
    view = plan_for(context.connection, context.clock, invoice_id, on=on)
    return view is not None and view.on_track


@report.command("overdue")
@click.option(
    "--as-of",
    "as_of",
    default=None,
    type=DateParam(),
    help="The day to work the list out for; defaults to today.",
)
@click.option("--grace-days", default=None, type=int, help="Overrides the marina setting.")
@click.option(
    "--late-fee-bps",
    "late_fee_bps",
    default=None,
    type=int,
    help="Show the late fee each invoice has earned today at this annual rate.",
)
@click.pass_obj
def overdue(
    context: AppContext,
    as_of: date | None,
    grace_days: int | None,
    late_fee_bps: int | None,
) -> None:
    """Invoices past the day they were due, the latest debt first.

    With ``--late-fee-bps`` the same list carries the fee each invoice has earned by
    that day, worked out by the rule the charging command uses. Nothing is charged
    here: the number is what the office would charge if it charged then. ``--as-of``
    works the list out for a past date, and the fees it deducts are the ones charged
    by that date rather than the ones charged since.
    """
    on = as_of or context.clock.today()
    marina_record = MarinaRepository(context.connection, context.clock).require_first()
    settings = SettingsRepository(context.connection, context.clock)
    allowed = (
        grace_days if grace_days is not None else settings.get_int(marina_record.id, GRACE_DAYS)
    )
    rows = overdue_invoices(context.connection, today=on, grace_days=allowed)
    rate = (
        late_fee_bps
        if late_fee_bps is not None
        else settings.get_int(marina_record.id, LATE_FEE_BPS)
    )
    fees = _fees_for(context, rows, rate=rate, on=on)
    headers = ["invoice", "owner", "due", "days late", "outstanding"]
    if fees:
        headers.append(f"fee at {rate / 100:.2f}%")
    body = (
        table(
            headers,
            [
                [
                    row.number,
                    row.owner_name,
                    row.due_on.isoformat(),
                    str(row.days_late),
                    str(row.outstanding),
                    *([str(fees[row.invoice_id])] if fees else []),
                ]
                for row in rows
            ],
        )
        if rows
        else f"nothing is overdue with a {allowed}-day grace period"
    )
    context.emit(
        {
            "grace_days": allowed,
            "late_fee_bps": rate if fees else None,
            "invoices": [
                {
                    "invoice_id": row.invoice_id,
                    "number": row.number,
                    "owner": row.owner_name,
                    "due_on": row.due_on.isoformat(),
                    "days_late": row.days_late,
                    "outstanding_cents": row.outstanding.cents,
                    **({"late_fee_today_cents": fees[row.invoice_id].cents} if fees else {}),
                }
                for row in rows
            ],
            "total_cents": sum(row.outstanding.cents for row in rows),
            "late_fee_total_cents": sum(fee.cents for fee in fees.values()),
        },
        body,
    )
