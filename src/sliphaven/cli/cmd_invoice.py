"""Invoices: the monthly run, listing, issuing and voiding."""

from __future__ import annotations

import click

from sliphaven.cli.invoice_notes import dispute_note, late_fee_note
from sliphaven.cli.kit import AppContext, table
from sliphaven.domain.invoicing.posting import void_invoice
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.lifecycle import INVOICE_TRANSITIONS, require_transition
from sliphaven.money import Money
from sliphaven.periods import parse_month
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.credit_notes import CreditNoteRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.reminders import ReminderRepository


@click.group()
def invoice() -> None:
    """Bill contracts and work with the invoices that come out."""


def register(root: click.Group) -> None:
    root.add_command(invoice)


@invoice.command("run")
@click.option("--month", required=True, help="The month to bill, as YYYY-MM.")
@click.option("--dry-run", is_flag=True, help="Price everything, write nothing.")
@click.pass_obj
def run(context: AppContext, month: str, dry_run: bool) -> None:
    """Bill every active contract for a calendar month."""
    period = parse_month(month)
    if not dry_run and period.start > context.clock.today():
        raise click.UsageError("a billing month cannot start after today; use --dry-run to quote")
    result = bill_contracts(
        context.connection,
        context.clock,
        period=period,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    rows = [
        [
            outcome.invoice_number or "-",
            outcome.subject_id,
            str(outcome.line_count),
            str(outcome.total),
            outcome.skipped or "invoiced",
        ]
        for outcome in result.outcomes
    ]
    body = (
        table(["invoice", "contract", "lines", "total", "state"], rows)
        if rows
        else "nothing to bill"
    )
    context.emit(
        {
            "period": str(period),
            "dry_run": dry_run,
            "invoiced": [
                {
                    "invoice_id": outcome.invoice_id,
                    "number": outcome.invoice_number,
                    "contract_id": outcome.subject_id,
                    "total_cents": outcome.total.cents,
                }
                for outcome in result.created
            ],
            "priced": [
                {
                    "contract_id": outcome.subject_id,
                    "total_cents": outcome.total.cents,
                }
                for outcome in result.priced
            ],
            "already_invoiced": [
                {"contract_id": outcome.subject_id, "number": outcome.invoice_number}
                for outcome in result.already_invoiced
            ],
            "skipped": [
                {"contract_id": outcome.subject_id, "reason": outcome.skipped}
                for outcome in result.skipped
            ],
            "total_cents": result.total.cents,
            "new_cents": result.new_total.cents,
        },
        body,
    )


@invoice.command("list")
@click.option("--status", type=click.Choice([s.value for s in InvoiceStatus]))
@click.option("--month", default=None, help="Limit to one month, as YYYY-MM.")
@click.pass_obj
def list_invoices(context: AppContext, status: str | None, month: str | None) -> None:
    """List invoices."""
    repository = InvoiceRepository(context.connection, context.clock)
    state = InvoiceStatus.parse(status) if status else None
    period = parse_month(month) if month else None
    records = (
        repository.register(period, status=state) if period else repository.list_all(status=state)
    )
    fees = LateFeeRepository(context.connection, context.clock)
    charged = {
        record.id: [
            f for f in fees.for_invoice(record.id) if not period or f.charged_on < period.end
        ]
        for record in records
    }
    body = table(
        ["number", "subject", "period", "status", "total", "paid", "outstanding", "fees"],
        [
            [
                r.number,
                f"{r.subject_kind}:{r.subject_id}",
                f"{r.period.start.isoformat()}..{r.period.end.isoformat()}",
                r.status.value,
                str(r.total),
                str(r.paid),
                str(r.outstanding),
                str(Money.sum(fee.amount for fee in charged[r.id])),
            ]
            for r in records
        ],
    )
    context.emit(
        {
            "invoices": [
                {
                    **invoice_payload(record),
                    "late_fee_cents": Money.sum(fee.amount for fee in charged[record.id]).cents,
                }
                for record in records
            ]
        },
        body,
    )


@invoice.command("show")
@click.argument("invoice_id")
@click.pass_obj
def show(context: AppContext, invoice_id: str) -> None:
    """Show an invoice and its lines."""
    repository = InvoiceRepository(context.connection, context.clock)
    record = resolve.invoice(context.connection, context.clock, invoice_id)
    lines = repository.lines_for(record.id)
    body = table(
        ["line", "kind", "description", "qty", "unit", "amount"],
        [
            [
                str(line.ordinal),
                line.kind.value,
                line.description,
                f"{line.quantity_milli / 1000:.3f}",
                str(line.unit_amount),
                str(line.amount),
            ]
            for line in lines
        ],
    )
    notes = CreditNoteRepository(context.connection, context.clock).list_for_invoice(record.id)
    reminders = ReminderRepository(context.connection, context.clock).list_for_invoice(record.id)
    fees = LateFeeRepository(context.connection, context.clock).for_invoice(record.id)
    payload = invoice_payload(record)
    payload["reminders"] = [
        {
            "sent_on": reminder.sent_on.isoformat(),
            "channel": reminder.channel,
            "note": reminder.note,
        }
        for reminder in reminders
    ]
    payload["late_fees"] = [
        {
            "charged_on": fee.charged_on.isoformat(),
            "days_late": fee.days_late,
            "rate_bps": fee.rate_bps,
            "amount_cents": fee.amount.cents,
        }
        for fee in fees
    ]
    payload["dispute"] = (
        {"disputed_on": record.disputed_on.isoformat(), "reason": record.dispute_reason}
        if record.disputed and record.disputed_on is not None
        else None
    )
    payload["credit_notes"] = [
        {"number": note.number, "amount_cents": note.amount.cents, "reason": note.reason}
        for note in notes
    ]
    payload["lines"] = [
        {
            "ordinal": line.ordinal,
            "kind": line.kind.value,
            "description": line.description,
            "quantity_milli": line.quantity_milli,
            "unit_amount_cents": line.unit_amount.cents,
            "amount_cents": line.amount.cents,
        }
        for line in lines
    ]
    footer = (
        f"{record.number}  {record.status.value}  {record.total}\n{body}"
        + dispute_note(record)
        + late_fee_note(fees)
    )
    context.emit(payload, footer)


@invoice.command("issue")
@click.argument("invoice_id")
@click.pass_obj
def issue(context: AppContext, invoice_id: str) -> None:
    """Issue a draft invoice."""
    from sliphaven.domain.invoicing.reissue import issue_draft

    record = resolve.invoice(context.connection, context.clock, invoice_id)
    require_transition(record.status, InvoiceStatus.ISSUED, INVOICE_TRANSITIONS, subject="invoice")
    updated = issue_draft(context.connection, context.clock, record, context.require_actor())
    context.emit(invoice_payload(updated), f"{updated.number} issued")


@invoice.command("void")
@click.argument("invoice_id")
@click.option("--reason", required=True)
@click.pass_obj
def void(context: AppContext, invoice_id: str, reason: str) -> None:
    """Void an invoice that has taken no payment."""
    record = resolve.invoice(context.connection, context.clock, invoice_id)
    require_transition(record.status, InvoiceStatus.VOID, INVOICE_TRANSITIONS, subject="invoice")
    updated = void_invoice(
        context.connection, context.clock, record.id, reason=reason, actor=context.actor
    )
    context.emit(invoice_payload(updated), f"{updated.number} voided")


def invoice_payload(record: Invoice) -> dict[str, object]:
    return {
        "id": record.id,
        "number": record.number,
        "subject_kind": record.subject_kind,
        "subject_id": record.subject_id,
        "period_start": record.period.start.isoformat(),
        "period_end": record.period.end.isoformat(),
        "status": record.status.value,
        "issued_on": record.issued_on.isoformat() if record.issued_on else None,
        "total_cents": record.total.cents,
        "paid_cents": record.paid.cents,
        "credited_cents": record.credited.cents,
        "outstanding_cents": record.outstanding.cents,
        "written_off_cents": record.written_off.cents,
    }
