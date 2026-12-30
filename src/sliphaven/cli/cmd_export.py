"""Exports for the accountant: invoices, occupancy, collections and statements."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam, period_from_options, period_options
from sliphaven.domain.reports.collections import (
    build_collection_series,
    build_collections,
    collections_by_owner,
)
from sliphaven.domain.reports.occupancy import build_occupancy
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.store.repositories.audit import AuditRepository
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


@click.group()
def export() -> None:
    """Write reports out as CSV."""


def register(root: click.Group) -> None:
    from sliphaven.cli import (  # noqa: F401  (add the export families)
        cmd_export_account,
        cmd_export_aged,
        cmd_export_audit,
        cmd_export_backlog,
        cmd_export_berth_history,
        cmd_export_berth_mix,
        cmd_export_berths,
        cmd_export_churn,
        cmd_export_closures,
        cmd_export_condition,
        cmd_export_contractors,
        cmd_export_contracts,
        cmd_export_cost,
        cmd_export_deposits,
        cmd_export_disputes,
        cmd_export_duplicates,
        cmd_export_exposure,
        cmd_export_forecast,
        cmd_export_fuel,
        cmd_export_gaps,
        cmd_export_holds,
        cmd_export_leakage,
        cmd_export_ledger,
        cmd_export_meter,
        cmd_export_mix,
        cmd_export_owner_notes,
        cmd_export_owners,
        cmd_export_payment_speed,
        cmd_export_payments,
        cmd_export_plan_schedule,
        cmd_export_reminders,
        cmd_export_renewals,
        cmd_export_revenue,
        cmd_export_season_close,
        cmd_export_stays,
        cmd_export_store,
        cmd_export_sublets,
        cmd_export_tariffs,
        cmd_export_trends,
        cmd_export_vacancy,
        cmd_export_vessels,
        cmd_export_waitlist,
        cmd_export_waitlist_funnel,
        cmd_export_walk,
        cmd_export_watchlist,
        cmd_export_work,
        cmd_export_work_orders,
    )

    root.add_command(export)


@export.command("invoices")
@period_options
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def invoices(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    destination: str,
) -> None:
    """Every invoice in a period, one row each."""
    period = period_from_options(month, start, end)
    records = InvoiceRepository(context.connection, context.clock).list_all(period=period)
    written = write_csv(
        Path(destination),
        [
            "number",
            "subject_kind",
            "subject_id",
            "period_start",
            "period_end",
            "status",
            "issued_on",
            "total",
            "paid",
            "outstanding",
        ],
        (
            [
                record.number,
                record.subject_kind,
                record.subject_id,
                record.period.start.isoformat(),
                record.period.end.isoformat(),
                record.status.value,
                record.issued_on.isoformat() if record.issued_on else "",
                str(record.total),
                str(record.paid),
                str(record.outstanding),
            ]
            for record in records
        ),
    )
    context.emit(
        {"path": destination, "rows": written}, f"{written} invoice(s) written to {destination}"
    )


@export.command("audit")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def audit_trail(context: AppContext, start: date, end: date, destination: str) -> None:
    """Every change recorded in a window, for an accountant or an insurer."""
    if end <= start:
        raise ValidationError("--to has to be after --from", start=str(start), end=str(end))
    events = AuditRepository(context.connection, context.clock).between(
        start.isoformat(), end.isoformat()
    )
    written = write_csv(
        Path(destination),
        ["at", "actor", "action", "entity", "entity_id", "detail"],
        (
            [event.at, event.actor, event.action, event.entity, event.entity_id, event.detail]
            for event in events
        ),
    )
    context.emit(
        {"path": destination, "rows": written},
        f"{written} audit event(s) written to {destination}",
    )


@export.command("occupancy")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def occupancy(context: AppContext, start: date, end: date, destination: str) -> None:
    """Occupied and capacity days per berth."""
    period = DateRange(start, end)
    berths = BerthRepository(context.connection, context.clock).list_all()
    windows = OccupancyRepository(context.connection, context.clock).windows(period)
    report = build_occupancy(berths, windows, period)
    written = write_csv(
        Path(destination),
        ["berth", "dock_id", "occupied_days", "capacity_days", "utilisation"],
        (
            [
                row.berth.code,
                row.berth.dock_id,
                str(row.occupied_days),
                str(row.capacity_days),
                str(row.utilisation),
            ]
            for row in report.rows
        ),
    )
    context.emit(
        {"path": destination, "rows": written}, f"{written} berth row(s) written to {destination}"
    )


@export.command("collections")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option(
    "--as-of",
    "as_of",
    default=None,
    type=DateParam(),
    help="Read the settlements up to this day, as the report can.",
)
@click.option(
    "--months",
    default=1,
    type=click.IntRange(1, 24),
    help="How many months to export, ending with that one.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def collections(
    context: AppContext, month: str | None, months: int, as_of: date | None, destination: str
) -> None:
    """One row per owner per month: billed, settled and still owed.

    The accountant reconciles the year from this: each row is a month's billing for
    one owner, and the columns add up the way ``report collections`` says they do.
    """
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    if as_of is not None and months != 1:
        raise ValidationError("--as-of reads one month; drop --months or set it to 1")
    series = (
        (build_collections(context.connection, ending, as_of=as_of),)
        if as_of is not None
        else build_collection_series(context.connection, ending=ending, months=months)
    )
    rows: list[list[str]] = []
    for found in series:
        for owner in collections_by_owner(context.connection, found.period, as_of=as_of):
            rows.append(
                [
                    found.period.start.strftime("%Y-%m"),
                    owner.owner_name,
                    str(owner.billed),
                    str(owner.late_fees),
                    str(owner.collected),
                    str(owner.credited),
                    str(owner.written_off),
                    str(owner.still_owed),
                ]
            )
    written = write_csv(
        Path(destination),
        [
            "month",
            "owner",
            "billed",
            "late_fees",
            "collected",
            "credited",
            "written_off",
            "still_owed",
        ],
        rows,
    )
    context.emit(
        {"path": str(Path(destination)), "months": months, "rows": written},
        f"{written} row(s) written to {Path(destination)}",
    )
