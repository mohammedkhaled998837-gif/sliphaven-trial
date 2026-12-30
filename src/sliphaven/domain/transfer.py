"""Selling a boat that is already under contract.

When a vessel changes hands mid-season the berth stays where it is: the new
owner steps into the running contract rather than losing the slot and rejoining
the waitlist. What cannot move is debt. A seller with an unpaid invoice settles
first, so the office never has to chase a stranger for last season's bill.
"""

from __future__ import annotations

import sqlite3

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Contract
from sliphaven.spec.enums import ContractStatus, InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository


def transfer_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    owner_id: str,
    *,
    actor: str,
) -> Contract:
    """Move a running contract and its vessel to another owner."""
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        contract = contracts.get(contract_id)
        owners = OwnerRepository(connection, clock)
        owners.get(owner_id)
        if contract.owner_id == owner_id:
            raise ValidationError("that owner already holds this contract", contract=contract_id)
        if contract.status is not ContractStatus.ACTIVE:
            raise RuleViolation(
                "only a running contract can change hands",
                contract=contract_id,
                status=contract.status.value,
            )
        invoices = InvoiceRepository(connection, clock)
        unpaid = [
            invoice
            for invoice in invoices.list_for_subject("contract", contract_id)
            if invoice.status is InvoiceStatus.ISSUED and not invoice.outstanding.is_zero
        ]
        if unpaid:
            raise RuleViolation(
                "the seller has invoices outstanding on this contract",
                contract=contract_id,
                invoices=", ".join(invoice.number for invoice in unpaid),
                outstanding=str(sum((i.outstanding for i in unpaid), start=Money.zero())),
            )
        vessel = VesselRepository(connection, clock).get(contract.vessel_id)
        if vessel.owner_id != owner_id:
            VesselRepository(connection, clock).set_owner(vessel.id, owner_id, actor=actor)
        return contracts.reassign_owner(contract_id, owner_id, actor=actor)
