"""One owner's account, and the sheet that gives every owner a balance.

The account answers an owner who asks what they owe and why; the sheet answers the office at
the end of a month. They share a reader, so a row here and a line there cannot disagree.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.manual_charges import build_charge_log
from sliphaven.domain.reports.statement import (
    AccountFee,
    AccountNote,
    AccountStatement,
    DepositMovement,
    build_account_statement,
    owner_trend,
)
from sliphaven.periods import DateRange
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.credit_notes import CreditNoteRepository
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.refunds import RefundRepository


def read_account(
    context: AppContext, owner_reference: str, start: date, end: date
) -> AccountStatement:
    """Read one owner's account from the records, with the deposits that belong to it."""

    owner = resolve.owner(context.connection, context.clock, owner_reference)
    invoices = InvoiceRepository(context.connection, context.clock).list_for_owner(owner.id)
    ids = [invoice.id for invoice in invoices]
    deposits = DepositRepository(context.connection, context.clock)
    contracts = ContractRepository(context.connection, context.clock).list_all()
    movements = [
        DepositMovement(
            on=movement.moved_on,
            contract_id=contract.id,
            kind=movement.kind,
            amount=movement.amount,
        )
        for contract in contracts
        if contract.owner_id == owner.id
        for movement in deposits.movements(contract.id)
    ]
    numbers = {invoice.id: invoice.number for invoice in invoices}
    fees = [
        AccountFee(
            on=record.charged_on,
            invoice_number=numbers.get(record.invoice_id, record.invoice_id),
            days_late=record.days_late,
            rate_bps=record.rate_bps,
            amount=record.amount,
        )
        for record in LateFeeRepository(context.connection, context.clock).for_invoices(ids)
    ]
    notes = [
        *[
            AccountNote(
                on=row.at.date(),
                reference=row.invoice_number,
                description=f"charge typed on: {row.description} ({row.amount})",
            )
            for row in build_charge_log(context.connection, DateRange(start, end)).rows
            if row.invoice_number in set(numbers.values())
        ],
        *[
            AccountNote(
                on=record.waived_on,
                reference=numbers.get(record.invoice_id, record.invoice_id),
                description=f"late fee waived: {record.waive_reason} ({record.waived})",
            )
            for record in LateFeeRepository(context.connection, context.clock).for_invoices(ids)
            if record.waived_on is not None and not record.waived.is_zero
        ],
    ]
    return build_account_statement(
        owner_id=owner.id,
        owner_name=owner.name,
        invoices=invoices,
        payments=PaymentRepository(context.connection, context.clock).for_invoices(ids),
        refunds=list(RefundRepository(context.connection, context.clock).for_invoices(ids)),
        credits=CreditNoteRepository(context.connection, context.clock).for_invoices(ids),
        start=start,
        end=end,
        deposits=movements,
        fees=fees,
        notes=notes,
    )


@report.command("account")
@click.argument("owner_reference")
@click.option("--from", "start", required=True, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", required=True, type=DateParam(), help="Last day, inclusive.")
@click.pass_obj
def account(context: AppContext, owner_reference: str, start: date, end: date) -> None:
    """One owner's account: every charge, payment, refund, credit and deposit.

    The office prints this when an owner asks what they owe and why. It is dated by
    transaction rather than by billing period, and the running balance is the column that
    answers the question.
    """
    found = read_account(context, owner_reference, start, end)
    running = found.running_balances()
    body = (
        table(
            ["date", "reference", "what", "charge", "settled", "deposit", "balance"],
            [
                [
                    entry.on.isoformat(),
                    entry.reference,
                    entry.description,
                    str(entry.charge) if not entry.charge.is_zero else "",
                    str(entry.settled) if not entry.settled.is_zero else "",
                    str(entry.held) if not entry.held.is_zero else "",
                    str(balance),
                ]
                for entry, balance in zip(found.entries, running, strict=True)
            ],
        )
        if found.entries
        else "nothing moved on that account in that window"
    )
    footer = (
        f"{found.owner_name}: {found.opening} brought forward, {found.charged} charged, "
        f"{found.settled} settled, {found.written_off} written off, "
        f"{found.closing} owed; {found.deposit_held} on deposit"
    )
    context.emit(
        {
            "owner_id": found.owner_id,
            "owner": found.owner_name,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "entries": [
                {
                    "on": entry.on.isoformat(),
                    "reference": entry.reference,
                    "description": entry.description,
                    "charge_cents": entry.charge.cents,
                    "settled_cents": entry.settled.cents,
                    "held_cents": entry.held.cents,
                    "balance_cents": balance.cents,
                }
                for entry, balance in zip(found.entries, running, strict=True)
            ],
            "opening_cents": found.opening.cents,
            "charged_cents": found.charged.cents,
            "settled_cents": found.settled.cents,
            "written_off_cents": found.written_off.cents,
            "balance_cents": found.balance.cents,
            "closing_cents": found.closing.cents,
            "deposit_held_cents": found.deposit_held.cents,
        },
        body + "\n" + footer,
    )


@report.command("owner-trend")
@click.argument("owner_reference")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def owner_trend_report(context: AppContext, owner_reference: str, months: int) -> None:
    """One owner's balance at the end of each month, oldest first.

    An owner asking whether their account is getting better wants their own row repeated by month,
    read with the same arithmetic as the marina's sheet.
    """
    from sliphaven.periods import month_bounds

    owner = resolve.owner(context.connection, context.clock, owner_reference)
    today = context.clock.today()
    series = owner_trend(
        context.connection,
        context.clock,
        owner.id,
        months=months,
        ending=month_bounds(today.year, today.month),
    )
    body = (
        table(
            ["month", "brought forward", "charged", "settled", "owed", "deposit"],
            [
                [
                    label,
                    str(row.opening),
                    str(row.charged),
                    str(row.settled),
                    str(row.closing),
                    str(row.deposit_held),
                ]
                for label, row in series
            ],
        )
        if series
        else "nothing moved on that account in that window"
    )
    context.emit(
        {
            "owner": owner.name,
            "months": [
                {
                    "month": label,
                    "opening_cents": row.opening.cents,
                    "charged_cents": row.charged.cents,
                    "settled_cents": row.settled.cents,
                    "closing_cents": row.closing.cents,
                    "deposit_held_cents": row.deposit_held.cents,
                }
                for label, row in series
            ],
        },
        body,
    )
