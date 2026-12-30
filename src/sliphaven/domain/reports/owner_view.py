"""One owner on one screen.

The counter asks an owner for a name and needs the rest without another
question: which boats are on file, which contracts are running, what is still
owed and what deposit the marina is holding. Every figure here is read from the
report that already owns it, so the screen cannot disagree with the reports.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.reports.deposits import HeldDeposit, deposits_held
from sliphaven.domain.reports.earnings import arrears_by_owner
from sliphaven.money import Money
from sliphaven.spec.entities import Contract, Invoice, LateFeeRecord, Owner, OwnerNote, Vessel
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.owner_notes import OwnerNoteRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository


@dataclass(frozen=True, slots=True)
class OwnerView:
    owner: Owner
    vessels: tuple[Vessel, ...]
    contracts: tuple[Contract, ...]
    outstanding: Money
    open_invoices: int
    deposits: tuple[HeldDeposit, ...]
    late_fees: tuple[tuple[str, LateFeeRecord], ...] = ()
    follow_ups: tuple[OwnerNote, ...] = ()

    @property
    def deposit_held(self) -> Money:
        return Money.sum(entry.held for entry in self.deposits)

    @property
    def late_fees_charged(self) -> Money:
        return Money.sum(fee.amount for _number, fee in self.late_fees)


def build_owner_view(connection: sqlite3.Connection, clock: Clock, owner_id: str) -> OwnerView:
    """Everything the counter needs about one owner."""
    owner = OwnerRepository(connection, clock).get(owner_id)
    vessels = tuple(VesselRepository(connection, clock).list_all(owner_id=owner_id))
    contracts = tuple(ContractRepository(connection, clock).list_all(owner_id=owner_id))
    arrears = next((row for row in arrears_by_owner(connection) if row.owner_id == owner_id), None)
    held = tuple(entry for entry in deposits_held(connection) if entry.owner_id == owner_id)
    fees = tuple(
        (invoice.number, fee)
        for invoice in InvoiceRepository(connection, clock).list_all()
        if _owner_of(connection, invoice) == owner_id
        for fee in LateFeeRepository(connection, clock).for_invoice(invoice.id)
    )
    return OwnerView(
        owner=owner,
        vessels=vessels,
        contracts=contracts,
        outstanding=arrears.outstanding if arrears is not None else Money.zero(),
        open_invoices=arrears.invoice_count if arrears is not None else 0,
        deposits=held,
        late_fees=fees,
        follow_ups=tuple(
            note
            for note in OwnerNoteRepository(connection, clock).for_owner(owner_id)
            if note.follow_up_open
        ),
    )


def _owner_of(connection: sqlite3.Connection, invoice: Invoice) -> str | None:
    """The owner an invoice bills, through the contract or the stay it names.

    The two queries are written out rather than built from a table name: the name
    would come from a stored field, and a query assembled that way is the shape a
    reviewer has to stop and check. The value is bound in both.
    """
    if invoice.subject_kind == "contract":
        row = connection.execute(
            "SELECT owner_id FROM contracts WHERE id = ?", (invoice.subject_id,)
        ).fetchone()
    else:
        row = connection.execute(
            "SELECT owner_id FROM stays WHERE id = ?", (invoice.subject_id,)
        ).fetchone()
    return None if row is None else str(row["owner_id"])
