"""The drawer as a file: one row per payment received."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.payment_book import read_book
from sliphaven.domain.reports.late_fees import build_waiver_report
from sliphaven.domain.reports.refunds import build_refunds
from sliphaven.domain.reports.reversals import build_reversal_report
from sliphaven.periods import month_bounds, parse_month
from sliphaven.store.repositories.common import text
from sliphaven.store.repositories.invoices import InvoiceRepository


@export.command("payments")
@click.option("--from", "start", required=True, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", required=True, type=DateParam(), help="Last day, inclusive.")
@click.option("--method", default=None, help="Only this method, e.g. cash.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def payments(
    context: AppContext, start: date, end: date, method: str | None, destination: str
) -> None:
    """One row per payment received: the drawer, as the accountant wants it.

    The bank statement is reconciled against this file, so a row carries the day, the
    invoice number, the owner, the amount and the reference, and the totals line up with
    ``payment book`` for the same window.
    """
    book = read_book(context.connection, context.clock, start=start, end=end, method=method)
    numbers = {
        invoice.id: invoice.number
        for invoice in InvoiceRepository(context.connection, context.clock).list_all()
    }
    owners = _owners_by_invoice(context.connection, numbers)
    rows = [
        [
            payment.received_on.isoformat(),
            numbers.get(payment.invoice_id, payment.invoice_id),
            owners.get(payment.invoice_id, ""),
            str(payment.amount),
            payment.method,
            payment.reference or "",
        ]
        for payment in book.payments
    ]
    written = write_csv(
        Path(destination),
        ["received", "invoice", "owner", "amount", "method", "reference"],
        rows,
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "count": len(book.payments),
            "total_cents": book.total.cents,
            "by_method_cents": {name: amount.cents for name, amount in book.by_method.items()},
        },
        f"{written} payment(s), {book.total} in total, written to {destination}",
    )


def _owners_by_invoice(connection: sqlite3.Connection, numbers: dict[str, str]) -> dict[str, str]:
    """The owner behind each invoice, so a row names a person and not an identifier."""
    rows = connection.execute(
        """
        SELECT i.id AS invoice_id, o.name AS owner_name
          FROM invoices i
          LEFT JOIN contracts c
                 ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s
                 ON i.subject_kind = 'stay' AND s.id = i.subject_id
          LEFT JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id)
        """
    ).fetchall()
    return {
        text(row, "invoice_id"): text(row, "owner_name") if row["owner_name"] else ""
        for row in rows
        if text(row, "invoice_id") in numbers
    }


@export.command("refunds")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def refunds_export(context: AppContext, month: str | None, destination: str) -> None:
    """Money handed back in a month, one row per refund, for the accountant."""
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_refunds(context.connection, period)
    written = write_csv(
        Path(destination),
        ["refunded", "invoice", "owner", "amount", "method", "reason"],
        [
            [
                row.refunded_on.isoformat(),
                row.invoice_number,
                row.owner_name,
                str(row.amount),
                row.method,
                row.reason,
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "month": period.start.strftime("%Y-%m"),
            "total_cents": found.total.cents,
        },
        f"{written} refund(s), {found.total} back, written to {destination}",
    )


@export.command("reversals")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def reversals_export(context: AppContext, month: str | None, destination: str) -> None:
    """Payments taken back in a month, one row per reversal, for the accountant.

    The sheet carries the day the money arrived as well as the day it went back, because the
    question an accountant asks about a reversal is how long the marina carried money it never had.
    """
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_reversal_report(context.connection, period)
    written = write_csv(
        Path(destination),
        ["reversed", "received", "invoice", "owner", "amount", "method", "held_days", "reason"],
        [
            [
                row.reversed_on.isoformat(),
                row.received_on.isoformat(),
                row.invoice_number,
                row.owner_name,
                str(row.amount),
                row.method,
                str(row.days_held),
                row.reason,
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "month": period.start.strftime("%Y-%m"),
            "total_cents": found.total.cents,
            "reopened_cents": found.reopened_money.cents,
        },
        f"{written} reversal(s), {found.total} taken back, written to {destination}",
    )


@export.command("fee-waivers")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def waivers_export(context: AppContext, month: str | None, destination: str) -> None:
    """Late fees given back in a month, one row per waiver."""
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_waiver_report(context.connection, period)
    written = write_csv(
        Path(destination),
        ["waived", "invoice", "owner", "amount", "reason"],
        [
            [
                row.waived_on.isoformat(),
                row.invoice_number,
                row.owner_name,
                str(row.amount),
                row.reason,
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "month": period.start.strftime("%Y-%m"),
            "total_cents": found.total.cents,
        },
        f"{written} waiver(s), {found.total} given back, written to {destination}",
    )
