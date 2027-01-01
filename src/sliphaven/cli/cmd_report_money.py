"""What the berths earned, what they cost and what is about to renew.

These are the four reports an owner reads before deciding on a tariff: earnings by
berth, maintenance spend, metered power, and the contracts coming up for renewal.
They sit apart from the reports that answer "what needs doing today", because they
are read monthly rather than in the morning.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import (
    AppContext,
    DateParam,
    listing,
    period_from_options,
    period_options,
    table,
)
from sliphaven.cli.report_group import report
from sliphaven.domain.invoicing.late_fee import accrual_preview
from sliphaven.domain.maintenance import contractor_spend, maintenance_spend
from sliphaven.domain.reports.berth_money import build_berth_money
from sliphaven.domain.reports.late_fees import LateFeeReport, build_late_fee_report
from sliphaven.domain.reports.power import build_power_report, power_series
from sliphaven.domain.reports.renewals import expiring_contracts, revenue_at_risk
from sliphaven.money import Money
from sliphaven.periods import month_bounds, parse_month


@report.command("berths")
@period_options
@click.option("--dock", default=None, help="Only berths on this dock.")
@click.option("--silent-only", is_flag=True, help="Only the berths that billed nothing.")
@click.pass_obj
def berths(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    dock: str | None,
    silent_only: bool,
) -> None:
    """What each berth billed, settled and still owes in a period.

    A berth that billed nothing is kept as a row: the marina had it and earned nothing on it, and
    that is the row a re-pricing starts from. `--silent-only` lists just those.
    """
    period = period_from_options(month, start, end)
    found = build_berth_money(context.connection, period, dock=dock)
    rows = found.silent if silent_only else found.rows
    body = listing(
        ["dock", "berth", "billed", "settled", "owed"],
        [
            [row.dock_code, row.berth_code, str(row.billed), str(row.settled), str(row.outstanding)]
            for row in rows
        ],
        "no berth billed nothing in that period" if silent_only else "no berth on that dock",
        footer=(
            f"{len(rows)} berth(s), {found.billed} billed, {found.settled} settled, "
            f"{found.outstanding} owed, {len(found.silent)} silent"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "billed_cents": found.billed.cents,
            "settled_cents": found.settled.cents,
            "outstanding_cents": found.outstanding.cents,
            "silent_count": len(found.silent),
            "berths": [
                {
                    "berth": row.berth_code,
                    "dock": row.dock_code,
                    "billed_cents": row.billed.cents,
                    "settled_cents": row.settled.cents,
                    "outstanding_cents": row.outstanding.cents,
                }
                for row in rows
            ],
        },
        body,
    )


@report.command("maintenance")
@period_options
@click.pass_obj
def maintenance(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """What the marina spent fixing berths and docks."""
    period = period_from_options(month, start, end)
    lines = maintenance_spend(context.connection, period)
    total = sum((line.cost for line in lines), start=Money.zero())
    body = listing(
        ["where", "jobs", "cost"],
        [[line.target, str(line.jobs), str(line.cost)] for line in lines],
        "nothing was finished in that period",
        footer=f"total {total}",
    )
    context.emit(
        {
            "period": str(period),
            "total_cents": total.cents,
            "lines": [
                {"where": line.target, "jobs": line.jobs, "cost_cents": line.cost.cents}
                for line in lines
            ],
        },
        body,
    )


@report.command("power")
@period_options
@click.pass_obj
def power(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Electricity: what the meters read and what was charged for it."""
    period = period_from_options(month, start, end)
    report = build_power_report(context.connection, period)
    rate = report.average_cents_per_kwh
    body = listing(
        ["berth", "metered kWh", "corrected kWh"],
        [
            [entry.berth_code, str(entry.kwh), f"{entry.corrected_kwh_milli / 1000:.3f}"]
            for entry in report.by_berth
        ],
        "no meter was read in that period",
        footer=(
            f"metered {report.metered_kwh} kWh, billed {report.billed_kwh} kWh, "
            f"revenue {report.revenue}" + (f" at {rate} cents a kWh" if rate is not None else "")
        )
        + (
            f"; {report.corrected_kwh_milli / 1000:.3f} kWh of it corrected on"
            f" {len(report.corrected_berths)} berth(s)"
            if report.corrected_berths
            else ""
        ),
    )
    from sliphaven.domain.dials import vacant_usage

    vacant = vacant_usage(context.connection, "meter", period.start, period.end)
    if vacant:
        body += f"\nUnoccupied usage {vacant / 1000:g} kWh, billed to nobody"
    context.emit(
        {
            "period": str(period),
            "vacant_kwh_milli": vacant,
            "metered_kwh_milli": report.metered_kwh_milli,
            "billed_kwh_milli": report.billed_kwh_milli,
            "included_kwh_milli": report.included_kwh_milli,
            "revenue_cents": report.revenue.cents,
            "average_cents_per_kwh": str(rate) if rate is not None else None,
            "corrected_kwh_milli": report.corrected_kwh_milli,
            "by_berth": [
                {
                    "berth": entry.berth_code,
                    "kwh_milli": entry.kwh_milli,
                    "corrected_kwh_milli": entry.corrected_kwh_milli,
                }
                for entry in report.by_berth
            ],
        },
        body,
    )


@report.command("power-trend")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with that month.",
)
@click.pass_obj
def power_trend(context: AppContext, month: str | None, months: int) -> None:
    """Electricity month by month: metered, billed, and what the allowance gave away."""
    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    series = power_series(context.connection, months=months, ending=ending)
    body = listing(
        ["month", "metered kWh", "billed kWh", "given away kWh", "revenue"],
        [
            [
                row.month,
                f"{row.metered_kwh_milli / 1000:.3f}",
                f"{row.billed_kwh_milli / 1000:.3f}",
                f"{row.given_away_kwh_milli / 1000:.3f}",
                str(row.revenue),
            ]
            for row in series
        ],
        "no meter was read in that window",
        footer=f"{len(series)} month(s), "
        f"{sum(row.revenue.cents for row in series) / 100:.2f} earned",
    )
    context.emit(
        {
            "months": [
                {
                    "month": row.month,
                    "metered_kwh_milli": row.metered_kwh_milli,
                    "billed_kwh_milli": row.billed_kwh_milli,
                    "given_away_kwh_milli": row.given_away_kwh_milli,
                    "revenue_cents": row.revenue.cents,
                }
                for row in series
            ]
        },
        body,
    )


@report.command("renewals")
@click.option("--days", default=60, show_default=True, type=int, help="How far ahead to look.")
@click.pass_obj
def renewals(context: AppContext, days: int) -> None:
    """Contracts ending soon, and whether next season is drafted."""
    rows = expiring_contracts(context.connection, today=context.clock.today(), days=days)
    body = listing(
        ["owner", "berth", "ends", "days left", "deposit", "owing", "billed", "renewed"],
        [
            [
                row.owner_name,
                row.berth_code,
                row.ends_on.isoformat(),
                str(row.days_left),
                str(row.deposit_held),
                str(row.outstanding),
                str(row.billed_last_season),
                "yes" if row.renewal_drafted else "no",
            ]
            for row in rows
        ],
        f"no contract ends in the next {days} days",
        footer=(
            f"{len(rows)} contract(s) ending, {sum(1 for row in rows if not row.renewal_drafted)}"
            f" without a renewal, {revenue_at_risk(rows)} billed last season"
        )
        if rows
        else None,
    )
    context.emit(
        {
            "days": days,
            "contracts": [
                {
                    "contract_id": row.contract_id,
                    "owner": row.owner_name,
                    "berth": row.berth_code,
                    "ends_on": row.ends_on.isoformat(),
                    "days_left": row.days_left,
                    "deposit_held_cents": row.deposit_held.cents,
                    "outstanding_cents": row.outstanding.cents,
                    "renewal_drafted": row.renewal_drafted,
                    "billed_last_season_cents": row.billed_last_season.cents,
                }
                for row in rows
            ],
            "without_renewal": sum(1 for row in rows if not row.renewal_drafted),
            "at_risk_cents": revenue_at_risk(rows).cents,
        },
        body,
    )


@report.command("late-fees")
@period_options
@click.option(
    "--by-owner",
    "by_owner",
    is_flag=True,
    help="Group the fees by owner instead of listing each one.",
)
@click.pass_obj
def late_fees(
    context: AppContext, month: str | None, start: date | None, end: date | None, by_owner: bool
) -> None:
    """Late fees charged in a period, and what they came to."""
    period = period_from_options(month, start, end)
    report_of_fees = build_late_fee_report(context.connection, period)
    if by_owner:
        _emit_by_owner(context, report_of_fees)
        return
    body = listing(
        ["charged", "invoice", "owner", "days late", "rate", "amount", "waived"],
        [
            [
                line.charged_on.isoformat(),
                line.invoice_number,
                line.owner_name,
                str(line.days_late),
                f"{line.rate_bps / 100:.2f}%",
                str(line.amount),
                str(line.waived) if not line.waived.is_zero else "",
            ]
            for line in report_of_fees.fees
        ],
        "no late fee was charged in that period",
    )
    context.emit(
        {
            "period": str(period),
            "fees": [
                {
                    "charged_on": line.charged_on.isoformat(),
                    "invoice": line.invoice_number,
                    "owner": line.owner_name,
                    "days_late": line.days_late,
                    "rate_bps": line.rate_bps,
                    "amount_cents": line.amount.cents,
                    "waived_cents": line.waived.cents,
                }
                for line in report_of_fees.fees
            ],
            "total_cents": report_of_fees.total.cents,
            "waived_cents": report_of_fees.waived.cents,
            "standing_cents": report_of_fees.standing.cents,
        },
        body + f"\n{len(report_of_fees.fees)} fee(s), {report_of_fees.total} in total",
    )


def _emit_by_owner(context: AppContext, report_of_fees: LateFeeReport) -> None:
    """The same fees added up per owner, which is what a statement is written from."""
    totals: dict[str, Money] = {}
    counts: dict[str, int] = {}
    for line in report_of_fees.fees:
        totals[line.owner_name] = totals.get(line.owner_name, Money.zero()) + line.amount
        counts[line.owner_name] = counts.get(line.owner_name, 0) + 1
    ordered = sorted(totals.items(), key=lambda pair: (-pair[1].cents, pair[0]))
    body = listing(
        ["owner", "fees", "total"],
        [[name, str(counts[name]), str(total)] for name, total in ordered],
        "no late fee was charged in that period",
    )
    context.emit(
        {
            "period": str(report_of_fees.period),
            "owners": [
                {"owner": name, "fees": counts[name], "total_cents": total.cents}
                for name, total in ordered
            ],
            "total_cents": report_of_fees.total.cents,
            "waived_cents": report_of_fees.waived.cents,
            "standing_cents": report_of_fees.standing.cents,
        },
        body + f"\n{len(report_of_fees.fees)} fee(s), {report_of_fees.total} in total",
    )


@report.command("fee-accrual")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--rate-bps", "rate_bps", default=None, type=int, help="Defaults to the marina's.")
@click.option(
    "--grace-days", "grace_days", default=None, type=int, help="Defaults to the marina's."
)
@click.option(
    "--stop-after-days",
    "stop_after_days",
    default=None,
    type=click.IntRange(1, 3650),
    help="Skip invoices later than this, as the charging command can.",
)
@click.pass_obj
def fee_accrual(
    context: AppContext,
    on_day: date | None,
    rate_bps: int | None,
    grace_days: int | None,
    stop_after_days: int | None,
) -> None:
    """What a late-fee sweep would charge today, invoice by invoice, without charging it.

    A fee charged is a conversation with an owner and a fee not charged is nothing at all, so the
    office reads this first. An invoice the sweep would skip says why, so nobody wonders whether
    the command missed it.
    """
    on = on_day or context.clock.today()
    from sliphaven.cli.cmd_report_debt import late_fee_terms

    rate, grace = late_fee_terms(context, rate_bps=rate_bps, grace_days=grace_days)
    lines = accrual_preview(
        context.connection,
        context.clock,
        on=on,
        rate_bps=rate,
        grace_days=grace,
        stop_after_days=stop_after_days,
    )
    body = (
        table(
            ["invoice", "owner", "days late", "fee", "sweep"],
            [
                [
                    line.invoice_number,
                    line.owner_name,
                    str(line.days_late),
                    str(line.fee),
                    "would charge" if line.chargeable else line.blocked_by,
                ]
                for line in lines
            ],
        )
        if lines
        else "nothing is overdue, so a sweep would charge nothing"
    )
    chargeable = Money.sum(line.fee for line in lines if line.chargeable)
    charging = sum(1 for line in lines if line.chargeable)
    context.emit(
        {
            "on": on.isoformat(),
            "rate_bps": rate,
            "grace_days": grace,
            "lines": [
                {
                    "invoice": line.invoice_number,
                    "owner": line.owner_name,
                    "days_late": line.days_late,
                    "fee_cents": line.fee.cents,
                    "blocked_by": line.blocked_by,
                }
                for line in lines
            ],
            "chargeable_cents": chargeable.cents,
        },
        body + f"\n{chargeable} would be charged on {charging} invoice(s)",
    )


@report.command("contractors")
@period_options
@click.pass_obj
def contractors(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """What each contractor was paid, against what the jobs were estimated at."""
    period = period_from_options(month, start, end)
    lines = contractor_spend(context.connection, period)
    total = sum((line.cost for line in lines), start=Money.zero())
    quoted = sum((line.estimate for line in lines), start=Money.zero())
    body = listing(
        ["contractor", "jobs", "estimate", "cost", "over"],
        [
            [line.contractor, str(line.jobs), str(line.estimate), str(line.cost), str(line.over)]
            for line in lines
        ],
        "no job was finished in that period",
        footer=f"{len(lines)} contractor(s), {total} paid against {quoted} estimated",
    )
    context.emit(
        {
            "period": str(period),
            "total_cents": total.cents,
            "estimate_cents": quoted.cents,
            "contractors": [
                {
                    "contractor": line.contractor,
                    "jobs": line.jobs,
                    "estimate_cents": line.estimate.cents,
                    "cost_cents": line.cost.cents,
                    "over_cents": line.over.cents,
                }
                for line in lines
            ],
        },
        body,
    )
