"""A berth lent to a guest, inside the season it belongs to.

A holder going away for a fortnight and lending the berth is normal, and the office allows it for
a share of the nightly rate. What goes wrong without a record is everything after: the guest's boat
is on the mooring and the yard cannot say who it is, two guests are booked over the same nights, or
the holder comes back to a boat that will not leave.

So the window has to sit inside the contract, the nights cannot overlap another sublet, and the
share is written on the record rather than worked out from memory at the end of the season.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.charges import AddedCharge, add_charge
from sliphaven.errors import RuleViolation
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Invoice, Sublet
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.sublets import SubletRepository


@dataclass(frozen=True, slots=True)
class SubletRecord:
    """A sublet, and the season it sits inside."""

    sublet: Sublet
    contract_period: DateRange
    owner_name: str

    @property
    def nights(self) -> int:
        return self.sublet.nights


def let_berth(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    *,
    guest: str,
    contact: str | None,
    period: DateRange,
    nightly: Money,
    share_bps: int,
    actor: str,
) -> SubletRecord:
    """Lend a berth to a guest for nights that sit inside the holder's season."""
    contracts = ContractRepository(connection, clock)
    contract = contracts.get(contract_id)
    if period.start < contract.period.start or period.end > contract.period.end:
        raise RuleViolation(
            "the nights have to sit inside the season the holder signed for",
            from_date=period.start.isoformat(),
            to_date=period.end.isoformat(),
            season_start=contract.period.start.isoformat(),
            season_end=contract.period.end.isoformat(),
        )
    with transaction(connection):
        sublet = SubletRepository(connection, clock).create(
            contract_id=contract.id,
            guest=guest,
            contact=contact,
            period=period,
            nightly=nightly,
            share_bps=share_bps,
            actor=actor,
        )
    return SubletRecord(
        sublet=sublet, contract_period=contract.period, owner_name=contract.owner_id
    )


def cancel_sublet(
    connection: sqlite3.Connection,
    clock: Clock,
    sublet_id: str,
    *,
    on: date,
    actor: str,
) -> Sublet:
    """Call a sublet off before the guest arrives."""
    return SubletRepository(connection, clock).cancel(sublet_id, on=on, actor=actor)


@dataclass(frozen=True, slots=True)
class SubletCharge:
    """The share of a sublet, put on the holder's bill."""

    sublet: Sublet
    added: AddedCharge

    @property
    def share(self) -> Money:
        return self.sublet.share


def charge_sublet_share(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    sublet_id: str,
    *,
    on: date,
    actor: str,
) -> SubletCharge:
    """Put the yard's share of a sublet on the holder's invoice.

    The share is the marina's money, and leaving it on the record is how it never gets billed: the
    guest has paid the holder, the holder has gone quiet, and the season closes with a figure nobody
    collected. A cancelled sublet earns nothing and is refused.
    """
    invoices = InvoiceRepository(connection, clock)
    invoice: Invoice = invoices.get(invoice_id)
    sublet = SubletRepository(connection, clock).get(sublet_id)
    if not sublet.live:
        raise RuleViolation("a cancelled sublet earned nothing to charge", sublet=sublet_id)
    if invoice.subject_kind != "contract" or invoice.subject_id != sublet.contract_id:
        raise RuleViolation(
            "that invoice does not bill the contract the berth was lent on",
            invoice=invoice.number,
            contract=sublet.contract_id,
        )
    if sublet.share.is_zero:
        raise RuleViolation("the yard's share of that sublet is nothing", sublet=sublet_id)
    with transaction(connection):
        added = add_charge(
            connection,
            clock,
            invoice.id,
            kind=ChargeKind.ADJUSTMENT,
            description=f"sublet to {sublet.guest}, {sublet.nights} night(s)",
            amount=sublet.share,
            on=on,
            actor=actor,
        )
    return SubletCharge(sublet=sublet, added=added)
