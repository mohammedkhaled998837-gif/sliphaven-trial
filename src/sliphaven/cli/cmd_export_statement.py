"""One owner's statement, exported as a CSV an accountant can read.

A statement is the one export that has to agree with the ledger line for line: the
charges are the invoices that were issued, the payments are the receipts recorded
against them, and the late fees are named separately because an owner asking why a
balance grew wants to know how much of it is penalty.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.statement import DepositMovement, StatementFee, build_statement
from sliphaven.spec.entities import Invoice, Payment
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.stays import StayRepository


def register(root: click.Group) -> None:
    """Attach the statement export to the export group the other module made."""
    group = root.commands.get("export")
    if not isinstance(group, click.Group):
        raise RuntimeError("the export group has to be registered before the statement export")
    group.add_command(statement)
    group.add_command(statements)


@click.command("statement")
@click.option("--owner", "owner_id", required=True)
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def statement(context: AppContext, owner_id: str, start: date, end: date, destination: str) -> None:
    """One owner's charges and payments, with a running balance."""
    owner = OwnerRepository(context.connection, context.clock).get(owner_id)
    invoices, payments, movements = _statement_inputs(context, owner_id)
    result = build_statement(
        owner_id,
        invoices,
        payments,
        start=start,
        end=end,
        deposits=movements,
        fees=_statement_fees(context, invoices),
    )
    balances = result.running_balances()
    written = write_csv(
        Path(destination),
        ["date", "reference", "description", "charge", "payment", "deposit", "balance"],
        (
            [
                entry.on.isoformat(),
                entry.reference,
                entry.description,
                str(entry.charge),
                str(entry.payment),
                str(entry.deposit),
                str(balance),
            ]
            for entry, balance in zip(result.entries, balances, strict=True)
        ),
    )
    context.emit(
        {
            "path": destination,
            "rows": written,
            "owner": owner.name,
            "charged_cents": result.charged.cents,
            "late_fee_cents": result.late_fees.cents,
            "late_fees": [
                {
                    "charged_on": fee.on.isoformat(),
                    "invoice": fee.invoice_number,
                    "days_late": fee.days_late,
                    "rate_bps": fee.rate_bps,
                    "amount_cents": fee.amount.cents,
                }
                for fee in result.fees
            ],
            "paid_cents": result.paid.cents,
            "balance_cents": result.balance.cents,
            "deposit_held_cents": result.deposit_held.cents,
        },
        f"{owner.name}: charged {result.charged}, paid {result.paid}, "
        f"balance {result.balance}, deposit held {result.deposit_held} "
        f"({written} rows in {destination})",
    )


@click.command("statements")
@click.option("--month", default=None, help="The month to write, as YYYY-MM. Defaults to this one.")
@click.option("--out", "directory", required=True, type=click.Path(path_type=str))
@click.pass_obj
def statements(context: AppContext, month: str | None, directory: str) -> None:
    """Write every owner's statement for a month, one file each, into a directory.

    The office mails these at the end of a month, so the file name has to say whose statement it is
    and an owner with nothing to report has to be left out rather than sent a blank sheet.
    """
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    target = Path(directory).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    owners = OwnerRepository(context.connection, context.clock).list_all()
    written: list[dict[str, object]] = []
    for owner in owners:
        invoices, payments, movements = _statement_inputs(context, owner.id)
        result = build_statement(
            owner.id,
            invoices,
            payments,
            start=period.start,
            end=period.end,
            deposits=movements,
            fees=_statement_fees(context, invoices),
        )
        if not result.entries:
            continue
        path = target / f"{_slug(owner.name)}-{period.start.strftime('%Y-%m')}.csv"
        rows = write_csv(
            path,
            ["date", "reference", "description", "charge", "payment", "deposit", "balance"],
            (
                [
                    entry.on.isoformat(),
                    entry.reference,
                    entry.description,
                    str(entry.charge),
                    str(entry.payment),
                    str(entry.deposit),
                    str(balance),
                ]
                for entry, balance in zip(result.entries, result.running_balances(), strict=True)
            ),
        )
        written.append(
            {
                "owner": owner.name,
                "path": str(path),
                "rows": rows,
                "balance_cents": result.balance.cents,
            }
        )
    context.emit(
        {
            "directory": str(target),
            "month": period.start.strftime("%Y-%m"),
            "statements": len(written),
            "owners": written,
        },
        f"{len(written)} statement(s) written to {target}",
    )


def _slug(name: str) -> str:
    """A file name an office can read at a glance: letters, digits and single dashes."""
    cleaned = "".join(char.lower() if char.isalnum() else "-" for char in name)
    return "-".join(part for part in cleaned.split("-") if part) or "owner"


def _statement_inputs(
    context: AppContext, owner_id: str
) -> tuple[list[Invoice], list[Payment], list[DepositMovement]]:
    """The invoices, payments and deposit movements one owner's statement is built from.

    An invoice belongs to the owner through the contract or the stay it bills, so
    the contract and stay ids are collected first and the invoices matched against
    them, rather than the other way round.
    """
    contract_ids = [
        contract.id
        for contract in ContractRepository(context.connection, context.clock).list_all(
            owner_id=owner_id
        )
    ]
    stay_ids = {
        stay.id
        for stay in StayRepository(context.connection, context.clock).list_all(owner_id=owner_id)
    }
    subjects = {"contract": set(contract_ids), "stay": stay_ids}
    invoices = [
        invoice
        for invoice in InvoiceRepository(context.connection, context.clock).list_all(
            status=InvoiceStatus.ISSUED
        )
        if invoice.subject_id in subjects.get(invoice.subject_kind, set())
    ]
    payments_repository = PaymentRepository(context.connection, context.clock)
    payments = [
        payment
        for invoice in invoices
        for payment in payments_repository.list_for_invoice(invoice.id)
    ]
    repository = DepositRepository(context.connection, context.clock)
    movements = [
        DepositMovement(
            on=movement.moved_on,
            contract_id=contract_id,
            kind=movement.kind,
            amount=movement.amount,
        )
        for contract_id in contract_ids
        for movement in repository.movements(contract_id)
    ]
    return invoices, payments, movements


def _statement_fees(context: AppContext, invoices: list[Invoice]) -> list[StatementFee]:
    """The late fees charged on this owner's invoices, as the statement reports them."""
    repository = LateFeeRepository(context.connection, context.clock)
    numbers = {invoice.id: invoice.number for invoice in invoices}
    return [
        StatementFee(
            on=fee.charged_on,
            invoice_number=numbers[fee.invoice_id],
            days_late=fee.days_late,
            rate_bps=fee.rate_bps,
            amount=fee.amount,
        )
        for invoice in invoices
        for fee in repository.for_invoice(invoice.id)
    ]
