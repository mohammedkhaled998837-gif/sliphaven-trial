"""A berth lent to a guest for a few nights, and the share the yard takes for it."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.sublet import cancel_sublet, charge_sublet_share, let_berth
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Sublet
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.sublets import SubletRepository


def register(root: click.Group) -> None:
    """Attach the sublet commands to the contract group the other module created."""
    group = root.commands.get("contract")
    if not isinstance(group, click.Group):
        raise RuntimeError("the contract group has to be registered before its sublets")
    group.add_command(sublet)
    invoices = root.commands.get("invoice")
    if not isinstance(invoices, click.Group):
        raise RuntimeError("the invoice group has to be registered before the sublet charge")
    invoices.add_command(charge_share)


@click.group("sublet")
def sublet() -> None:
    """Lend a berth to a guest for nights inside the holder's season."""


def _payload(record: Sublet) -> dict[str, object]:
    return {
        "id": record.id,
        "contract": record.contract_id,
        "guest": record.guest,
        "contact": record.contact,
        "from": record.period.start.isoformat(),
        "to": record.period.end.isoformat(),
        "nights": record.nights,
        "nightly_cents": record.nightly.cents,
        "worth_cents": record.worth.cents,
        "share_bps": record.share_bps,
        "share_cents": record.share.cents,
        "cancelled_on": None if record.cancelled_on is None else record.cancelled_on.isoformat(),
    }


@sublet.command("add")
@click.argument("contract")
@click.option("--guest", required=True, help="Who is on the berth.")
@click.option("--contact", default=None, help="How to reach them while the holder is away.")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--nightly", required=True, type=MoneyParam(), help="What the guest pays a night.")
@click.option(
    "--share",
    "share_bps",
    default=0,
    show_default=True,
    type=click.IntRange(0, 10000),
    help="The yard's cut in basis points, so 2500 is a quarter.",
)
@click.pass_obj
def add(
    context: AppContext,
    contract: str,
    guest: str,
    contact: str | None,
    start: date,
    end: date,
    nightly: object,
    share_bps: int,
) -> None:
    """Write down a berth lent to a guest, inside the season it belongs to."""
    from sliphaven.money import Money

    if not isinstance(nightly, Money):
        raise TypeError("the nightly rate has to be money")
    record = let_berth(
        context.connection,
        context.clock,
        ContractRepository(context.connection, context.clock).get(contract).id,
        guest=guest,
        contact=contact,
        period=DateRange(start, end),
        nightly=nightly,
        share_bps=share_bps,
        actor=context.require_actor(),
    )
    context.emit(
        {**_payload(record.sublet), "season": str(record.contract_period)},
        f"{record.sublet.guest} on the berth for {record.nights} night(s) at "
        f"{record.sublet.nightly} a night; the yard's share is {record.sublet.share}",
    )


@sublet.command("list")
@click.argument("contract")
@click.pass_obj
def listing(context: AppContext, contract: str) -> None:
    """Every sublet on one contract, earliest first."""
    found = SubletRepository(context.connection, context.clock).for_contract(
        ContractRepository(context.connection, context.clock).get(contract).id
    )
    body = (
        table(
            ["from", "to", "guest", "nights", "worth", "share"],
            [
                [
                    record.period.start.isoformat(),
                    record.period.end.isoformat(),
                    record.guest,
                    str(record.nights),
                    str(record.worth),
                    str(record.share) + (" (cancelled)" if not record.live else ""),
                ]
                for record in found
            ],
        )
        if found
        else "that contract has not lent its berth"
    )
    context.emit(
        {"contract": contract, "sublets": [_payload(record) for record in found]},
        body,
    )


@sublet.command("cancel")
@click.argument("sublet_id")
@click.option("--on", "cancelled_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def cancel(context: AppContext, sublet_id: str, cancelled_on: date | None) -> None:
    """Call a sublet off: the guest is not coming, and the nights are free again."""
    record = cancel_sublet(
        context.connection,
        context.clock,
        sublet_id,
        on=cancelled_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(_payload(record), f"{record.guest}'s sublet cancelled on {record.cancelled_on}")


@click.command("charge-sublet")
@click.argument("invoice")
@click.argument("sublet_id")
@click.option("--on", "charged_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def charge_share(
    context: AppContext, invoice: str, sublet_id: str, charged_on: date | None
) -> None:
    """Put the yard's share of a sublet on the holder's invoice.

    The share is the marina's money, and leaving it on the record is how it never gets billed: the
    guest has paid the holder, the holder has gone quiet, and the season closes with a figure nobody
    collected.
    """
    record = resolve.invoice(context.connection, context.clock, invoice)
    done = charge_sublet_share(
        context.connection,
        context.clock,
        record.id,
        sublet_id,
        on=charged_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        {
            "invoice": done.added.invoice.number,
            "sublet": done.sublet.id,
            "guest": done.sublet.guest,
            "share_cents": done.share.cents,
            "total_cents": done.added.invoice.total.cents,
            "outstanding_cents": done.added.invoice.outstanding.cents,
        },
        f"{done.share} of {done.sublet.guest}'s sublet onto {done.added.invoice.number}; "
        f"{done.added.invoice.outstanding} is now owed",
    )
