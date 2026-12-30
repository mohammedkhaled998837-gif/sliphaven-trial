"""Owners: the billing party behind every vessel."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, field_table, table
from sliphaven.domain.reports.owner_view import build_owner_view
from sliphaven.store.repositories.owners import OwnerRepository


@click.group()
def owner() -> None:
    """Add and inspect owners."""


def register(root: click.Group) -> None:
    root.add_command(owner)
    from sliphaven.cli import cmd_owner_merge

    cmd_owner_merge.register(root)
    from sliphaven.cli import cmd_owner_note

    cmd_owner_note.register(root)


@owner.command("add")
@click.option("--name", required=True)
@click.option("--email", default=None)
@click.option("--phone", default=None)
@click.option("--tax-id", default=None)
@click.option("--address", default=None)
@click.pass_obj
def add(
    context: AppContext,
    name: str,
    email: str | None,
    phone: str | None,
    tax_id: str | None,
    address: str | None,
) -> None:
    """Add an owner."""
    record = OwnerRepository(context.connection, context.clock).create(
        name=name,
        email=email,
        phone=phone,
        tax_id=tax_id,
        billing_address=address,
        actor=context.require_actor(),
    )
    context.emit(
        {"id": record.id, "name": record.name, "email": record.email},
        f"owner {record.name} added ({record.id})",
    )


@owner.command("list")
@click.pass_obj
def list_owners(context: AppContext) -> None:
    """List owners."""
    records = OwnerRepository(context.connection, context.clock).list_all()
    body = table(
        ["name", "email", "phone", "id"],
        [[r.name, r.email or "-", r.phone or "-", r.id] for r in records],
    )
    context.emit(
        {
            "owners": [
                {"id": r.id, "name": r.name, "email": r.email, "phone": r.phone} for r in records
            ]
        },
        body,
    )


@owner.command("show")
@click.argument("owner_id")
@click.pass_obj
def show(context: AppContext, owner_id: str) -> None:
    """Everything the counter needs about one owner."""
    view = build_owner_view(context.connection, context.clock, owner_id)
    body = field_table(
        [
            ("owner", view.owner.name),
            ("email", view.owner.email or "-"),
            ("phone", view.owner.phone or "-"),
            ("vessels", str(len(view.vessels))),
            ("contracts", str(len(view.contracts))),
            ("open invoices", str(view.open_invoices)),
            ("outstanding", str(view.outstanding)),
            ("deposit held", str(view.deposit_held)),
            ("late fees charged", str(view.late_fees_charged)),
            (
                "next follow-up",
                "none"
                if not view.follow_ups
                else min(
                    note.due_on for note in view.follow_ups if note.due_on is not None
                ).isoformat(),
            ),
        ]
    )
    context.emit(
        {
            "id": view.owner.id,
            "name": view.owner.name,
            "email": view.owner.email,
            "phone": view.owner.phone,
            "vessels": [
                {"id": vessel.id, "name": vessel.name, "registration": vessel.registration}
                for vessel in view.vessels
            ],
            "contracts": [
                {
                    "id": contract.id,
                    "berth_id": contract.berth_id,
                    "status": contract.status.value,
                    "start": contract.period.start.isoformat(),
                    "end": contract.period.end.isoformat(),
                }
                for contract in view.contracts
            ],
            "open_invoices": view.open_invoices,
            "outstanding_cents": view.outstanding.cents,
            "deposit_held_cents": view.deposit_held.cents,
            "late_fees_charged_cents": view.late_fees_charged.cents,
            "follow_ups": [
                {
                    "id": note.id,
                    "due_on": None if note.due_on is None else note.due_on.isoformat(),
                    "body": note.body,
                }
                for note in view.follow_ups
            ],
            "late_fees": [
                {
                    "invoice": number,
                    "invoice_id": fee.invoice_id,
                    "charged_on": fee.charged_on.isoformat(),
                    "amount_cents": fee.amount.cents,
                }
                for number, fee in view.late_fees
            ],
        },
        body,
    )


@owner.command("contact")
@click.argument("owner_id")
@click.option("--email", default=None)
@click.option("--phone", default=None)
@click.option("--address", default=None)
@click.pass_obj
def contact(
    context: AppContext,
    owner_id: str,
    email: str | None,
    phone: str | None,
    address: str | None,
) -> None:
    """Replace an owner's contact details."""
    record = OwnerRepository(context.connection, context.clock).update_contact(
        owner_id,
        email=email,
        phone=phone,
        billing_address=address,
        actor=context.require_actor(),
    )
    context.emit(
        {"id": record.id, "email": record.email, "phone": record.phone},
        f"contact details for {record.name} updated",
    )
