"""A deposit that follows the boat to another berth.

An owner who moves from one berth to another inside the marina keeps the same deposit: the marina
still holds the money, it is only the contract that changed. Recording it as a refund and a fresh
deposit would move cash twice through the bank and show an owner their money going out and coming
back, so the transfer writes both sides of the deposit book against the two contracts and posts the
liability from one to the other.

Two things are refused. A transfer larger than what the first contract actually holds, and a
transfer that would leave the second contract holding more than its own agreed deposit.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import Account
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.deposits import (
    KIND_RECEIVED,
    KIND_REFUNDED,
    DepositRepository,
)
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository


@dataclass(frozen=True, slots=True)
class TransferredDeposit:
    """What each contract holds once the money has moved."""

    from_contract: str
    to_contract: str
    amount: Money
    from_held: Money
    to_held: Money


def transfer_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    from_contract: str,
    to_contract: str,
    *,
    amount: Money | None = None,
    reason: str,
    on: date,
    actor: str,
) -> TransferredDeposit:
    """Move held deposit from one contract to another without the money leaving the marina."""
    clean = reason.strip()
    if len(clean) < 4:
        raise ValidationError("a transfer needs a reason somebody can act on", given=clean)
    if from_contract == to_contract:
        raise ValidationError("a deposit cannot move to the contract that holds it")
    if on > clock.today():
        raise ValidationError("a transfer cannot be dated after today", given=on.isoformat())
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        deposits = DepositRepository(connection, clock)
        source = contracts.get(from_contract)
        target = contracts.get(to_contract)
        held = deposits.held(source.id)
        moving = amount if amount is not None else held
        if moving.cents <= 0:
            raise ValidationError("there is nothing held to move", contract=source.id)
        if moving > held:
            raise RuleViolation(
                "that contract does not hold that much",
                contract=source.id,
                held=str(held),
                given=str(moving),
            )
        already = deposits.held(target.id)
        if already + moving > target.deposit:
            raise RuleViolation(
                "the receiving contract would hold more than its agreed deposit",
                contract=target.id,
                agreed=str(target.deposit),
                held=str(already),
                given=str(moving),
            )
        deposits.record(
            contract_id=source.id,
            kind=KIND_REFUNDED,
            amount=moving,
            moved_on=on,
            actor=actor,
            reason=f"transferred to {target.id}: {clean}",
        )
        deposits.record(
            contract_id=target.id,
            kind=KIND_RECEIVED,
            amount=moving,
            moved_on=on,
            actor=actor,
            reason=f"transferred from {source.id}: {clean}",
        )
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(Account.CUSTOMER_DEPOSITS, debit=moving),
                LedgerEntryInput(Account.CUSTOMER_DEPOSITS, credit=moving),
            ],
            on=on,
            memo=f"Deposit moved from {source.id} to {target.id}: {clean}",
        )
        return TransferredDeposit(
            from_contract=source.id,
            to_contract=target.id,
            amount=moving,
            from_held=deposits.held(source.id),
            to_held=deposits.held(target.id),
        )
