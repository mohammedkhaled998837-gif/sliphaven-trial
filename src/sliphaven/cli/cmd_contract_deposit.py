"""Deposit movements on a contract: what came in, what went back, what was kept."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import click

from sliphaven.cli.cmd_contract import contract
from sliphaven.cli.kit import AppContext, MoneyParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.deposits import (
    apply_deposit,
    forfeit_deposit,
    refund_deposit,
    restore_deposit,
    take_deposit,
    unapply_deposit,
)
from sliphaven.money import Money
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.deposits import DepositRepository


def _move_deposit(
    context: AppContext,
    contract_id: str,
    amount: Money,
    moved_on: date,
    move: Callable[..., Money],
) -> Money:
    """Take or refund a deposit; both commands call the same shape."""
    return move(
        context.connection,
        context.clock,
        contract_id,
        amount,
        moved_on=moved_on,
        actor=context.require_actor(),
    )


@contract.group("deposit")
def deposit() -> None:
    """Take a deposit in, or give it back."""


@deposit.command("take")
@click.argument("contract_id")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--on", "moved_on", required=True, type=EventDay())
@click.pass_obj
def deposit_take(context: AppContext, contract_id: str, amount: Money, moved_on: date) -> None:
    """Record a deposit received against a contract."""
    held = _move_deposit(context, contract_id, amount, moved_on, take_deposit)
    context.emit(
        {"contract_id": contract_id, "held_cents": held.cents},
        f"deposit received; {held} held on {contract_id}",
    )


@deposit.command("refund")
@click.argument("contract_id")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--on", "moved_on", required=True, type=EventDay())
@click.pass_obj
def deposit_refund(context: AppContext, contract_id: str, amount: Money, moved_on: date) -> None:
    """Give a deposit back to the owner."""
    held = _move_deposit(context, contract_id, amount, moved_on, refund_deposit)
    context.emit(
        {"contract_id": contract_id, "held_cents": held.cents},
        f"deposit refunded; {held} still held on {contract_id}",
    )


@deposit.command("forfeit")
@click.argument("contract_id")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--reason", required=True, help="What the money was kept for, in the owner's words.")
@click.option("--on", "moved_on", required=True, type=EventDay())
@click.pass_obj
def deposit_forfeit(
    context: AppContext, contract_id: str, amount: Money, reason: str, moved_on: date
) -> None:
    """Keep part of a deposit as revenue, with the reason on the record."""
    held = forfeit_deposit(
        context.connection,
        context.clock,
        contract_id,
        amount,
        reason=reason,
        moved_on=moved_on,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "contract_id": contract_id,
            "forfeited_cents": amount.cents,
            "reason": reason.strip(),
            "held_cents": held.cents,
        },
        f"deposit forfeited; {held} still held on {contract_id}",
    )


@deposit.command("restore")
@click.argument("contract_id")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--reason", required=True, help="Why the forfeit was wrong.")
@click.option("--on", "moved_on", required=True, type=EventDay())
@click.pass_obj
def deposit_restore(
    context: AppContext, contract_id: str, amount: Money, reason: str, moved_on: date
) -> None:
    """Give a kept deposit back to the liability because the forfeit was wrong."""
    held = restore_deposit(
        context.connection,
        context.clock,
        contract_id,
        amount,
        reason=reason,
        moved_on=moved_on,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "contract_id": contract_id,
            "restored_cents": amount.cents,
            "reason": reason.strip(),
            "held_cents": held.cents,
        },
        f"forfeit restored; {held} held again on {contract_id}",
    )


@deposit.command("transfer")
@click.argument("from_contract")
@click.option("--to", "to_contract", required=True, help="The contract that takes the deposit on.")
@click.option("--amount", default=None, type=MoneyParam(), help="Part of it; defaults to all.")
@click.option("--reason", required=True, help="Why the boat moved, in a line.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def deposit_transfer(
    context: AppContext,
    from_contract: str,
    to_contract: str,
    amount: Money | None,
    reason: str,
    moved_on: date | None,
) -> None:
    """Move held deposit from one contract to another without the money leaving the marina.

    An owner who changes berth keeps the same deposit: recording it as a refund and a fresh deposit
    would move cash twice through the bank and show them their money going out and coming back.
    """
    from sliphaven.domain.deposit_transfer import transfer_deposit

    moved = transfer_deposit(
        context.connection,
        context.clock,
        from_contract,
        to_contract,
        amount=amount,
        reason=reason,
        on=moved_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        {
            "from_contract": moved.from_contract,
            "to_contract": moved.to_contract,
            "amount_cents": moved.amount.cents,
            "from_held_cents": moved.from_held.cents,
            "to_held_cents": moved.to_held.cents,
        },
        f"{moved.amount} moved; {moved.from_contract} holds {moved.from_held},"
        f" {moved.to_contract} holds {moved.to_held}",
    )


@deposit.command("show")
@click.argument("contract_id")
@click.pass_obj
def deposit_show(context: AppContext, contract_id: str) -> None:
    """Show every deposit movement on a contract and what is still held."""
    movements = DepositRepository(context.connection, context.clock).movements(contract_id)
    held = DepositRepository(context.connection, context.clock).held(contract_id)
    body = table(
        ["on", "kind", "amount", "reason"],
        [
            [
                movement.moved_on.isoformat(),
                movement.kind,
                str(movement.signed),
                movement.reason or "",
            ]
            for movement in movements
        ],
    )
    context.emit(
        {
            "contract_id": contract_id,
            "held_cents": held.cents,
            "movements": [
                {
                    "kind": movement.kind,
                    "amount_cents": movement.amount.cents,
                    "signed_cents": movement.signed.cents,
                    "moved_on": movement.moved_on.isoformat(),
                    "reason": movement.reason,
                }
                for movement in movements
            ],
        },
        body + f"\nheld {held} on {contract_id}",
    )


@deposit.command("apply")
@click.argument("contract_id")
@click.argument("invoice")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--on", "moved_on", required=True, type=EventDay())
@click.pass_obj
def deposit_apply(
    context: AppContext, contract_id: str, invoice: str, amount: Money, moved_on: date
) -> None:
    """Put held deposit money against an invoice the contract still owes.

    The owner already paid this money. Applying it settles the berth without sending cash back and
    chasing the balance in the same week: the deposit liability falls, the receivable falls with it,
    and the owner's account comes down once instead of twice.
    """
    record = resolve.invoice(context.connection, context.clock, invoice)
    held, outstanding = apply_deposit(
        context.connection,
        context.clock,
        contract_id,
        record.id,
        amount,
        moved_on=moved_on,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "contract_id": contract_id,
            "invoice": record.number,
            "applied_cents": amount.cents,
            "held_cents": held.cents,
            "outstanding_cents": outstanding.cents,
        },
        f"{amount} of the deposit applied to {record.number}; {held} still held, "
        f"{outstanding} outstanding",
    )


@deposit.command("unapply")
@click.argument("contract_id")
@click.argument("invoice")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--on", "moved_on", required=True, type=EventDay())
@click.option("--reason", required=True, help="Why the application is being undone.")
@click.pass_obj
def deposit_unapply(
    context: AppContext,
    contract_id: str,
    invoice: str,
    amount: Money,
    moved_on: date,
    reason: str,
) -> None:
    """Put applied deposit money back on the deposit, because it went to the wrong invoice.

    The office applied it to the wrong month, or to an invoice the owner was already paying by
    transfer. The money goes back on the liability and the invoice goes back to owing what it owed,
    with the reason on the record beside both figures.
    """
    record = resolve.invoice(context.connection, context.clock, invoice)
    held, outstanding = unapply_deposit(
        context.connection,
        context.clock,
        contract_id,
        record.id,
        amount,
        reason=reason,
        moved_on=moved_on,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "contract_id": contract_id,
            "invoice": record.number,
            "undone_cents": amount.cents,
            "held_cents": held.cents,
            "outstanding_cents": outstanding.cents,
        },
        f"{amount} put back on the deposit; {held} held, {record.number} owes {outstanding} again",
    )
