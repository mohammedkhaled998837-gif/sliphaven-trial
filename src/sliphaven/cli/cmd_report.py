"""Money reports: revenue, what is owed and what is held."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import (
    AppContext,
    DateParam,
    listing,
    money,
    period_from_options,
    period_options,
    table,
)
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.aging import build_aging
from sliphaven.domain.reports.deposits import deposits_held
from sliphaven.domain.reports.revenue import revenue_by_month, revenue_for_period
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories.invoices import InvoiceRepository


@report.command("revenue")
@period_options
@click.pass_obj
def revenue(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Revenue recognised from issued invoices."""
    period = period_from_options(month, start, end)
    result = revenue_for_period(context.connection, period)
    months = revenue_by_month(context.connection, period)
    body = listing(
        ["kind", "amount"],
        [
            [kind.value, str(amount)]
            for kind, amount in sorted(result.by_kind.items(), key=lambda pair: pair[0].value)
        ],
        "nothing was invoiced in that period",
        footer=f"total {money(result.total)}",
    )
    context.emit(
        {
            "period": str(period),
            "by_kind": {kind.value: amount.cents for kind, amount in result.by_kind.items()},
            "by_month": {name: amount.cents for name, amount in months.items()},
            "total_cents": result.total.cents,
        },
        body,
    )


@report.command("aging")
@click.option("--as-of", "as_of", required=True, type=DateParam())
@click.pass_obj
def aging(context: AppContext, as_of: date) -> None:
    """Receivables by how long they have been outstanding."""
    repository = InvoiceRepository(context.connection, context.clock)
    invoices = repository.list_all(status=InvoiceStatus.ISSUED)
    result = build_aging(invoices, as_of, settled=repository.settled_as_of(as_of))
    body = listing(
        ["bucket", "amount"],
        [[name, str(result.buckets[name])] for name in result.buckets],
        "nothing is outstanding",
        footer=f"outstanding {money(result.total)} across {len(result.rows)} invoice(s)",
    )
    context.emit(
        {
            "as_of": str(as_of),
            "buckets": {name: amount.cents for name, amount in result.buckets.items()},
            "total_cents": result.total.cents,
            "invoices": [
                {
                    "number": row.invoice.number,
                    "days_overdue": row.days_overdue,
                    "outstanding_cents": row.owed.cents,
                }
                for row in result.rows
            ],
        },
        body,
    )


@report.command("deposits")
@click.pass_obj
def deposits(context: AppContext) -> None:
    """Money the marina is holding for owners, largest first."""
    rows = deposits_held(context.connection)
    body = (
        table(
            ["owner", "berth", "agreed", "held"],
            [[row.owner_name, row.berth_code, str(row.agreed), str(row.held)] for row in rows],
        )
        if rows
        else "no deposit is being held"
    )
    context.emit(
        {
            "deposits": [
                {
                    "contract_id": row.contract_id,
                    "owner_id": row.owner_id,
                    "owner": row.owner_name,
                    "berth": row.berth_code,
                    "agreed_cents": row.agreed.cents,
                    "held_cents": row.held.cents,
                }
                for row in rows
            ],
            "total_held_cents": sum(row.held.cents for row in rows),
        },
        body,
    )


def register(root: click.Group) -> None:
    """Attach the report group, and with it every report module that fills it."""
    from sliphaven.cli import (  # noqa: F401  (fill the group)
        cmd_plan_schedule,
        cmd_report_account,
        cmd_report_ahead,
        cmd_report_arrivals,
        cmd_report_audit,
        cmd_report_backlog,
        cmd_report_balance,
        cmd_report_berth,
        cmd_report_berth_history,
        cmd_report_berth_mix,
        cmd_report_books,
        cmd_report_capacity,
        cmd_report_churn,
        cmd_report_closures,
        cmd_report_collections,
        cmd_report_compare,
        cmd_report_corrections,
        cmd_report_cost,
        cmd_report_credit_notes,
        cmd_report_debt,
        cmd_report_departures,
        cmd_report_deposit_cover,
        cmd_report_deposit_flow,
        cmd_report_deposit_return,
        cmd_report_deposits_due,
        cmd_report_desk_day,
        cmd_report_disputes,
        cmd_report_documents,
        cmd_report_duplicates,
        cmd_report_exposure,
        cmd_report_fleet,
        cmd_report_forecast_capacity,
        cmd_report_forfeits,
        cmd_report_gaps,
        cmd_report_holds,
        cmd_report_leakage,
        cmd_report_manual_charges,
        cmd_report_meter_gap,
        cmd_report_money,
        cmd_report_moorage_mix,
        cmd_report_no_shows,
        cmd_report_ops,
        cmd_report_owner_notes,
        cmd_report_payment_speed,
        cmd_report_plan_cash,
        cmd_report_plans,
        cmd_report_position,
        cmd_report_power_allowance,
        cmd_report_power_spikes,
        cmd_report_refunds,
        cmd_report_renewal_value,
        cmd_report_revenue,
        cmd_report_reversals,
        cmd_report_season_close,
        cmd_report_season_turn,
        cmd_report_takings,
        cmd_report_tariffs,
        cmd_report_unbilled_work,
        cmd_report_vacancy,
        cmd_report_waitlist_funnel,
        cmd_report_waivers,
        cmd_report_watchlist,
        cmd_report_water,
        cmd_report_work_margin,
        cmd_report_work_steps,
        cmd_report_work_variance,
    )

    root.add_command(report)
