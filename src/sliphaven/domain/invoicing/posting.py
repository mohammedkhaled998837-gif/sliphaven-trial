"""The accounting side of issuing an invoice.

Every issued invoice debits receivables and credits the revenue account that
matches each line, in one balanced group. Voiding does not delete the posting:
a correction posts the opposite group, so the ledger always tells the history.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Invoice, InvoiceLine
from sliphaven.spec.enums import Account, ChargeKind, InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

REVENUE_BY_KIND: dict[ChargeKind, Account] = {
    ChargeKind.BERTH: Account.BERTH_REVENUE,
    ChargeKind.POWER: Account.POWER_REVENUE,
    ChargeKind.WATER: Account.WATER_REVENUE,
    ChargeKind.LIVEABOARD: Account.OTHER_REVENUE,
    ChargeKind.LATE_DEPARTURE: Account.OTHER_REVENUE,
    ChargeKind.ADJUSTMENT: Account.OTHER_REVENUE,
    ChargeKind.DISCOUNT: Account.OTHER_REVENUE,
    ChargeKind.LATE_FEE: Account.LATE_FEE_REVENUE,
}


def post_invoice(
    ledger: LedgerRepository,
    *,
    invoice_number: str,
    lines: Sequence[ChargeLine],
) -> str:
    """Post one balanced group for an invoice; return the ledger group id."""
    if not lines:
        raise ValidationError("an invoice with no lines cannot be posted")
    by_account: dict[Account, Money] = {}
    for line in lines:
        account = REVENUE_BY_KIND[line.kind]
        by_account[account] = by_account.get(account, Money.zero()) + line.amount
    total = Money.sum(amount for amount in by_account.values())
    if total.is_zero:
        raise ValidationError(
            "an invoice totalling zero is not worth posting", invoice=invoice_number
        )
    entries = [LedgerEntryInput(Account.RECEIVABLE, debit=total)]
    for account, amount in sorted(by_account.items(), key=lambda pair: pair[0].value):
        if amount.is_zero:
            continue
        entries.append(LedgerEntryInput(account, credit=amount))
    return ledger.post(
        entries, memo=f"Invoice {invoice_number} issued", on=ledger.billing_day(invoice_number)
    )


def void_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    reason: str,
    actor: str,
) -> Invoice:
    """Void an issued invoice and take its postings back out of the ledger.

    Voiding used to change the document and leave the receivable posted, so the
    trial balance kept claiming money for an invoice nobody owed. A draft was
    never posted, so only an issued invoice gets a reversing group.
    """
    invoices = InvoiceRepository(connection, clock)
    record = invoices.get(invoice_id)
    was_issued = record.status is InvoiceStatus.ISSUED
    with transaction(connection):
        voided = invoices.void(invoice_id, reason=reason, actor=actor)
        if not was_issued:
            return voided
        lines = invoices.lines_for(invoice_id)
        by_account: dict[Account, Money] = {}
        for line in lines:
            account = REVENUE_BY_KIND[line.kind]
            by_account[account] = by_account.get(account, Money.zero()) + line.amount
        total = Money.sum(amount for amount in by_account.values())
        if total.is_zero:
            return voided
        entries = [LedgerEntryInput(Account.RECEIVABLE, credit=total)]
        for account, amount in sorted(by_account.items(), key=lambda pair: pair[0].value):
            if not amount.is_zero:
                entries.append(LedgerEntryInput(account, debit=amount))
        if not record.written_off.is_zero:
            # A write-off moved part of this invoice to bad debt. Voiding the
            # invoice says it should never have been raised, so the decision
            # comes back with it; leaving it behind leaves the customer holding a
            # credit for an invoice nobody owes.
            entries.append(LedgerEntryInput(Account.RECEIVABLE, debit=record.written_off))
            entries.append(LedgerEntryInput(Account.BAD_DEBT, credit=record.written_off))
        LedgerRepository(connection, clock).post(entries, memo=f"Invoice {voided.number} voided")
        if not record.written_off.is_zero:
            connection.execute(
                "UPDATE write_offs SET reversed_on=?,reverse_reason=? WHERE invoice_id=? "
                "AND reversed_on IS NULL",
                (clock.today().isoformat(), reason, invoice_id),
            )
            voided = invoices.clear_written_off(invoice_id, actor=actor)
    return voided


def reversal_entries(lines: Sequence[InvoiceLine], amount: Money) -> list[LedgerEntryInput]:
    """The postings that take ``amount`` back off what the invoice charged.

    A credit note posted against other revenue whatever the invoice charged, so
    a credit on a berth invoice left berth revenue overstated and other revenue
    negative. The credit is spread over the invoice's own kinds in proportion to
    what each charged, and the last kind absorbs the rounding.
    """
    charged = sum(line.amount.cents for line in lines)
    if charged <= 0:
        raise ValidationError("an invoice with no charge cannot be credited")
    totals: dict[Account, int] = {}
    for line in lines:
        account = REVENUE_BY_KIND[line.kind]
        totals[account] = totals.get(account, 0) + line.amount.cents
    ordered = sorted(totals.items(), key=lambda pair: pair[0].value)
    parts: list[tuple[Account, int]] = []
    left = amount.cents
    for account, cents in ordered[:-1]:
        share = cents * amount.cents // charged
        parts.append((account, share))
        left -= share
    parts.append((ordered[-1][0], left))
    entries = [LedgerEntryInput(Account.RECEIVABLE, credit=amount)]
    entries.extend(
        LedgerEntryInput(account, debit=Money(share)) for account, share in parts if share
    )
    return entries
