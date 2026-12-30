"""Which line the yard hands out when the one asked for is not on the shelf."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.domain.store import UNIT_STEP
from sliphaven.store.repositories.store_items import StoreItemRepository, SubstituteRepository


def attach(items: click.Group) -> None:
    """Attach the substitute family to the item group the other module created."""
    items.add_command(substitute)


@click.group("substitute")
def substitute() -> None:
    """Which line the yard hands out when the one asked for is not on the shelf."""


@substitute.command("add")
@click.argument("item_ref")
@click.option("--with", "with_ref", required=True, help="The line that stands in for it.")
@click.option("--note", default="", help="Which way round it is safe to hand over.")
@click.pass_obj
def substitute_add(context: AppContext, item_ref: str, with_ref: str, note: str) -> None:
    """Say that one line stands in for another, with which way round it is safe.

    When the shelf runs out of 30cm fenders the yard hands out 40cm ones and says so on the bill.
    What nobody writes down is which line stands in for which, so the person at the counter either
    knows it or rings somebody who does. A substitute is not a replacement: both stay on the shelf,
    and the note is where the yard says whether the swap is fine in one direction only.
    """
    items = StoreItemRepository(context.connection, context.clock)
    line = items.resolve(item_ref)
    other = items.resolve(with_ref)
    SubstituteRepository(context.connection, context.clock).add(
        item_id=line.id, substitute_id=other.id, note=note, actor=context.require_actor()
    )
    context.emit(
        {
            "item": line.code,
            "substitute": other.code,
            "on_hand": other.on_hand_milli / UNIT_STEP,
            "note": note or None,
        },
        f"{other.code} stands in for {line.code}",
    )


@substitute.command("list")
@click.argument("item_ref")
@click.pass_obj
def substitute_list(context: AppContext, item_ref: str) -> None:
    """Every line that stands in for this one, with what is actually on the shelf marked."""
    items = StoreItemRepository(context.connection, context.clock)
    line = items.resolve(item_ref)
    found = SubstituteRepository(context.connection, context.clock).for_item(line.id)
    body = (
        table(
            ["code", "name", "on hand", "cost", "note"],
            [
                [
                    other.code,
                    other.name,
                    f"{other.on_hand_milli / UNIT_STEP:g} {other.unit}",
                    str(other.unit_cost),
                    note or "-",
                ]
                for other, note in found
            ],
        )
        + f"\n{len(found)} line(s) stand in for {line.code}"
        if found
        else f"nothing stands in for {line.code}"
    )
    context.emit(
        {
            "item": line.code,
            "count": len(found),
            "substitutes": [
                {
                    "code": other.code,
                    "name": other.name,
                    "on_hand": other.on_hand_milli / UNIT_STEP,
                    "in_stock": other.on_hand_milli > 0 and not other.retired,
                    "note": note or None,
                }
                for other, note in found
            ],
        },
        body,
    )


@substitute.command("remove")
@click.argument("item_ref")
@click.option("--with", "with_ref", required=True, help="The line that no longer stands in.")
@click.pass_obj
def substitute_remove(context: AppContext, item_ref: str, with_ref: str) -> None:
    """Take a substitute off a line, because the yard stopped handing that one over."""
    items = StoreItemRepository(context.connection, context.clock)
    line = items.resolve(item_ref)
    other = items.resolve(with_ref)
    SubstituteRepository(context.connection, context.clock).remove(
        item_id=line.id, substitute_id=other.id, actor=context.require_actor()
    )
    context.emit(
        {"item": line.code, "substitute": other.code, "removed": True},
        f"{other.code} no longer stands in for {line.code}",
    )
