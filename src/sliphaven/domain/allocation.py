"""Spreading one payment over the invoices an owner still owes.

An owner writes a single transfer for the season and expects it to clear what
they owe, oldest first. Recording that as one payment against one invoice would
leave the rest outstanding and the statement wrong, so the amount is walked down
the invoices in the order they were issued and the last one takes the remainder.

Nothing is left over: an amount larger than the owner owes is refused rather
than parked as credit, because the office can see the balance and should charge
what was actually paid.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.stays import StayRepository


@dataclass(frozen=True, slots=True)
class Allocation:
    invoice_id: str
    number: str
    amount: Money


@dataclass(frozen=True, slots=True)
class AllocationResult:
    owner_id: str
    owner_name: str
    amount: Money
    allocations: tuple[Allocation, ...]
    dry_run: bool = False

    @property
    def applied(self) -> Money:
        return Money.sum(allocation.amount for allocation in self.allocations)


def allocate_payment(
    connection: sqlite3.Connection,
    clock: Clock,
    owner_id: str,
    amount: Money,
    *,
    received_on: date,
    method: str,
    reference: str | None,
    actor: str,
    dry_run: bool = False,
) -> AllocationResult:
    """Apply one payment to an owner's outstanding invoices, oldest first."""
    if amount.cents <= 0:
        raise ValidationError("a payment must be positive", given=str(amount))
    with transaction(connection):
        owner = OwnerRepository(connection, clock).get(owner_id)
        invoices = _outstanding_for(connection, clock, owner_id)
        if not invoices:
            raise RuleViolation("that owner has nothing outstanding", owner=owner.name)
        owing = Money.sum(invoice.outstanding for invoice in invoices)
        if amount > owing:
            raise RuleViolation(
                "that is more than the owner owes",
                owner=owner.name,
                owes=str(owing),
                given=str(amount),
            )
        payments = PaymentRepository(connection, clock)
        if dry_run:
            connection.execute("SAVEPOINT allocation_dry_run")
        try:
            allocations = _apply(payments, invoices, amount, received_on, method, reference, actor)
        finally:
            if dry_run:
                connection.execute("ROLLBACK TO SAVEPOINT allocation_dry_run")
                connection.execute("RELEASE SAVEPOINT allocation_dry_run")
    return AllocationResult(
        owner_id=owner.id,
        owner_name=owner.name,
        amount=amount,
        allocations=tuple(allocations),
        dry_run=dry_run,
    )


def _outstanding_for(connection: sqlite3.Connection, clock: Clock, owner_id: str) -> list[Invoice]:
    subjects = {
        "contract": {
            contract.id
            for contract in ContractRepository(connection, clock).list_all(owner_id=owner_id)
        },
        "stay": {stay.id for stay in StayRepository(connection, clock).list_all(owner_id=owner_id)},
    }
    invoices = [
        invoice
        for invoice in InvoiceRepository(connection, clock).list_all(status=InvoiceStatus.ISSUED)
        if invoice.subject_id in subjects.get(invoice.subject_kind, set())
    ]
    owing = [invoice for invoice in invoices if not invoice.outstanding.is_zero]
    return sorted(owing, key=lambda invoice: (invoice.issued_on or date.min, invoice.number))


def _apply(
    payments: PaymentRepository,
    invoices: list[Invoice],
    amount: Money,
    received_on: date,
    method: str,
    reference: str | None,
    actor: str,
) -> list[Allocation]:
    remaining = amount
    allocations: list[Allocation] = []
    for invoice in invoices:
        if remaining.is_zero:
            break
        take = invoice.outstanding if invoice.outstanding < remaining else remaining
        payments.record(
            invoice_id=invoice.id,
            amount=take,
            method=method,
            received_on=received_on,
            reference=reference,
            actor=actor,
        )
        allocations.append(Allocation(invoice_id=invoice.id, number=invoice.number, amount=take))
        remaining = remaining - take
    return allocations
