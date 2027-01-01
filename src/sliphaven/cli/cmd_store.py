"""The yard's shelf: what is in stock, what went onto a boat, and what to buy again."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, MoneyParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.store import (
    UNIT_STEP,
    count_stock,
    issue_sheet,
    issue_stock,
    merge_items,
    receive_stock,
    write_off_stock,
)
from sliphaven.money import Money
from sliphaven.spec.entities import StoreItem, StoreMovement
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.store_items import (
    StoreItemRepository,
    StoreMovementRepository,
    SubstituteRepository,
)


@click.group()
def store() -> None:
    """Fenders, lines, shackles: what is on the shelf and what went onto a boat."""


def register(root: click.Group) -> None:
    root.add_command(store)
    invoices = root.commands.get("invoice")
    if not isinstance(invoices, click.Group):
        raise RuntimeError("the invoice group has to be registered before the store charges")
    from sliphaven.cli import cmd_store_charge

    cmd_store_charge.attach(invoices)


def _item_payload(item: StoreItem) -> dict[str, object]:
    return {
        "id": item.id,
        "code": item.code,
        "name": item.name,
        "unit": item.unit,
        "on_hand": item.on_hand_milli / UNIT_STEP,
        "reorder_at": item.reorder_milli / UNIT_STEP,
        "unit_cost_cents": item.unit_cost.cents,
        "worth_cents": item.unit_cost.cents * item.on_hand_milli // UNIT_STEP,
        "below_reorder": item.on_hand_milli <= item.reorder_milli,
        "retired_on": None if item.retired_on is None else item.retired_on.isoformat(),
        "retire_reason": item.retire_reason or None,
    }


def _movement_payload(movement: StoreMovement) -> dict[str, object]:
    return {
        "id": movement.id,
        "item": movement.item_id,
        "on": movement.moved_on.isoformat(),
        "kind": movement.kind,
        "quantity": movement.quantity_milli / UNIT_STEP,
        "contract": movement.contract_id,
        "berth": movement.berth_id,
        "unit_cost_cents": movement.unit_cost.cents,
        "note": movement.note or None,
    }


@store.group("item")
def item() -> None:
    """The lines on the shelf."""


@item.command("add")
@click.option("--code", required=True, help="The code written on the shelf label.")
@click.option("--name", required=True)
@click.option("--unit", default="each", show_default=True, help="Each, metre, litre, pair.")
@click.option(
    "--reorder-at", default=0, show_default=True, type=float, help="Buy again at or below."
)
@click.option("--cost", "unit_cost", default="0", type=MoneyParam(), help="What one costs.")
@click.pass_obj
def item_add(
    context: AppContext, code: str, name: str, unit: str, reorder_at: float, unit_cost: Money
) -> None:
    """Put a new line on the shelf with nothing in stock yet."""
    added = StoreItemRepository(context.connection, context.clock).create(
        code=code,
        name=name,
        unit=unit,
        reorder_milli=round(reorder_at * UNIT_STEP),
        unit_cost=unit_cost,
        actor=context.require_actor(),
    )
    context.emit(
        _item_payload(added),
        f"{added.code} {added.name} on the shelf at {added.unit_cost} a {added.unit}",
    )


@item.command("list")
@click.option("--low", is_flag=True, help="Only the lines at or below their reorder level.")
@click.option(
    "--retired", "with_retired", is_flag=True, help="Include the lines no longer stocked."
)
@click.pass_obj
def item_list(context: AppContext, low: bool, with_retired: bool) -> None:
    """Every line on the shelf, or only the ones to buy again."""
    found = StoreItemRepository(context.connection, context.clock)
    items = found.below_reorder() if low else found.list_all(include_retired=with_retired)
    body = (
        table(
            ["code", "name", "on hand", "reorder", "cost"],
            [
                [
                    line.code,
                    line.name,
                    f"{line.on_hand_milli / UNIT_STEP:g} {line.unit}",
                    f"{line.reorder_milli / UNIT_STEP:g}",
                    str(line.unit_cost),
                ]
                for line in items
            ],
        )
        if items
        else ("nothing is below its reorder level" if low else "the shelf is empty")
    )
    context.emit({"items": [_item_payload(line) for line in items], "count": len(items)}, body)


@item.command("price")
@click.argument("item_ref")
@click.option("--cost", "unit_cost", required=True, type=MoneyParam(), help="What one costs now.")
@click.pass_obj
def item_price(context: AppContext, item_ref: str, unit_cost: Money) -> None:
    """Re-price a line when the supplier moves, without touching what is on the shelf.

    The shelf is worth the price the line carries, so a re-price that is not written down is stock
    valued at last season's money. What is already on the shelf keeps its count and takes the new
    price, which is the only honest way to say what it would cost to replace.
    """
    repository = StoreItemRepository(context.connection, context.clock)
    line = repository.resolve(item_ref)
    before = line.unit_cost
    changed = repository.set_price(line.id, unit_cost, actor=context.require_actor())
    context.emit(
        {**_item_payload(changed), "was_cents": before.cents},
        f"{changed.code} {before} -> {changed.unit_cost} a {changed.unit}",
    )


@store.command("receive")
@click.argument("item_ref")
@click.option("--quantity", required=True, type=float, help="How much came in.")
@click.option("--cost", "unit_cost", default=None, type=MoneyParam(), help="What it cost each now.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="The delivery note, in a line.")
@click.pass_obj
def receive(
    context: AppContext,
    item_ref: str,
    quantity: float,
    unit_cost: Money | None,
    moved_on: date | None,
    note: str,
) -> None:
    """Put stock on the shelf, at a new price when the supplier moved."""
    line = StoreItemRepository(context.connection, context.clock).resolve(item_ref)
    change = receive_stock(
        context.connection,
        context.clock,
        line.id,
        on=moved_on or context.clock.today(),
        quantity_milli=round(quantity * UNIT_STEP),
        unit_cost=unit_cost,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_item_payload(change.item),
            "movement": _movement_payload(change.movement),
            "was_on_hand": change.was_milli / UNIT_STEP,
            "worth_cents": change.worth.cents,
        },
        f"{quantity:g} {line.unit} of {line.code} in; "
        f"{change.now_milli / UNIT_STEP:g} on the shelf",
    )


@store.command("issue")
@click.argument("item_ref")
@click.option("--quantity", required=True, type=float)
@click.option("--contract", "contract_ref", default=None)
@click.option("--berth", "berth_ref", default=None)
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="What it was for.")
@click.pass_obj
def issue(
    context: AppContext,
    item_ref: str,
    quantity: float,
    contract_ref: str | None,
    berth_ref: str | None,
    moved_on: date | None,
    note: str,
) -> None:
    """Take stock off the shelf for a boat, refusing to go below what is there."""
    line = StoreItemRepository(context.connection, context.clock).resolve(item_ref)
    contract_id = (
        None
        if contract_ref is None
        else ContractRepository(context.connection, context.clock).get(contract_ref).id
    )
    berth_id = (
        None
        if berth_ref is None
        else resolve.berth(context.connection, context.clock, berth_ref).id
    )
    change = issue_stock(
        context.connection,
        context.clock,
        line.id,
        on=moved_on or context.clock.today(),
        quantity_milli=round(quantity * UNIT_STEP),
        contract_id=contract_id,
        berth_id=berth_id,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_item_payload(change.item),
            "movement": _movement_payload(change.movement),
            "worth_cents": change.worth.cents,
        },
        f"{quantity:g} {line.unit} of {line.code} issued, worth {change.worth}; "
        f"{change.now_milli / UNIT_STEP:g} left",
    )


@item.command("merge")
@click.argument("keep")
@click.argument("gone")
@click.option("--reason", required=True, help="Why the two codes were the same thing.")
@click.option("--on", "merged_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def item_merge(
    context: AppContext, keep: str, gone: str, reason: str, merged_on: date | None
) -> None:
    """Fold one line into another: the same thing entered twice, and now two counts of it.

    The shelf keeps one line, the other's movements move across so the history still adds up, and
    what it held is added to the count that stays.
    """
    repository = StoreItemRepository(context.connection, context.clock)
    merged = merge_items(
        context.connection,
        context.clock,
        repository.resolve(keep).id,
        repository.resolve(gone).id,
        on=merged_on or context.clock.today(),
        reason=reason,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "kept": _item_payload(merged.kept),
            "gone": _item_payload(merged.gone),
            "movements_moved": merged.moved_movements,
        },
        f"{merged.gone.code} folded into {merged.kept.code}: "
        f"{merged.kept.on_hand_milli / UNIT_STEP:g} on the shelf, "
        f"{merged.moved_movements} movement(s) moved",
    )


@store.command("issue-sheet")
@click.argument("source", type=click.Path(exists=True, path_type=str))
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--dry-run", is_flag=True, help="Check the sheet and price it, issue nothing.")
@click.pass_obj
def issue_from_sheet(
    context: AppContext, source: str, moved_on: date | None, dry_run: bool
) -> None:
    """Issue a contractor's list in one sitting, or none of it.

    The sheet needs `code` and `quantity` columns and a `contract` or `berth` on each line, because
    stock that went onto a boat with nothing to charge it to is stock the yard gave away.
    """
    done = issue_sheet(
        context.connection,
        context.clock,
        source,
        on=moved_on or context.clock.today(),
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    body = (
        table(
            ["line", "code", "quantity", "worth"],
            [
                [str(line.line), line.code, f"{line.quantity:g}", str(line.worth)]
                for line in done.lines
            ],
        )
        + f"\n{done.count} line(s), {done.worth} of stock"
        + (" (dry run)" if dry_run else " issued")
    )
    context.emit(
        {
            "path": source,
            "count": done.count,
            "worth_cents": done.worth.cents,
            "dry_run": dry_run,
            "lines": [
                {
                    "line": line.line,
                    "code": line.code,
                    "quantity": line.quantity,
                    "worth_cents": line.worth.cents,
                }
                for line in done.lines
            ],
        },
        body,
    )


@store.command("write-off")
@click.argument("item_ref")
@click.option("--quantity", required=True, type=float)
@click.option("--reason", required=True, help="What happened to it.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def write_off(
    context: AppContext, item_ref: str, quantity: float, reason: str, moved_on: date | None
) -> None:
    """Take damaged stock off the shelf, with the reason on the movement."""
    line = StoreItemRepository(context.connection, context.clock).resolve(item_ref)
    change = write_off_stock(
        context.connection,
        context.clock,
        line.id,
        on=moved_on or context.clock.today(),
        quantity_milli=round(quantity * UNIT_STEP),
        note=reason,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_item_payload(change.item),
            "movement": _movement_payload(change.movement),
            "worth_cents": change.worth.cents,
        },
        f"{quantity:g} {line.unit} of {line.code} written off, {change.worth} of stock gone",
    )


@store.command("count")
@click.argument("item_ref")
@click.option("--counted", required=True, type=float, help="What the shelf really holds.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="Who counted it, and when.")
@click.pass_obj
def count(
    context: AppContext, item_ref: str, counted: float, moved_on: date | None, note: str
) -> None:
    """Write what the shelf really holds, and record the difference the count found."""
    line = StoreItemRepository(context.connection, context.clock).resolve(item_ref)
    change = count_stock(
        context.connection,
        context.clock,
        line.id,
        on=moved_on or context.clock.today(),
        counted_milli=round(counted * UNIT_STEP),
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_item_payload(change.item),
            "movement": _movement_payload(change.movement),
            "difference": change.difference_milli / UNIT_STEP,
            "worth_cents": change.worth.cents,
        },
        f"{line.code} counted at {counted:g} {line.unit}: "
        f"{change.difference_milli / UNIT_STEP:+g} against the shelf",
    )


@item.command("retire")
@click.argument("item_ref")
@click.option("--reason", required=True, help="Why the yard stopped stocking it.")
@click.option("--on", "retired_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option(
    "--with",
    "with_ref",
    default=None,
    help="The line that replaces it, which then stands in for it on the shelf.",
)
@click.pass_obj
def item_retire(
    context: AppContext, item_ref: str, reason: str, retired_on: date | None, with_ref: str | None
) -> None:
    """Stop stocking a line, keeping its movements readable.

    A line that is deleted takes its movements with it, and those movements are why last season's
    bill says what it says. So it is retired: off the shelf and off the shopping list, still
    readable. A line with stock still on it is refused, because retiring it would lose the count.

    `--with FEN-40` records the line that replaces it as its substitute in the same step, because a
    line retired without one is a line the counter keeps asking about for a season.
    """
    repository = StoreItemRepository(context.connection, context.clock)
    line = repository.resolve(item_ref)
    replacement = None
    if with_ref is not None:
        replacement = repository.resolve(with_ref)
    gone = repository.retire(
        line.id,
        on=retired_on or context.clock.today(),
        reason=reason,
        actor=context.require_actor(),
    )
    if replacement is not None:
        SubstituteRepository(context.connection, context.clock).add(
            item_id=gone.id,
            substitute_id=replacement.id,
            note=f"replaces {gone.code} from {gone.retired_on}",
            actor=context.require_actor(),
        )
    context.emit(
        {**_item_payload(gone), "replaced_by": None if replacement is None else replacement.code},
        f"{gone.code} retired on {gone.retired_on}: {gone.retire_reason}"
        + ("" if replacement is None else f", replaced by {replacement.code}"),
    )


@store.command("history")
@click.argument("item_ref")
@click.pass_obj
def history(context: AppContext, item_ref: str) -> None:
    """Every movement on one line, oldest first."""
    line = StoreItemRepository(context.connection, context.clock).resolve(item_ref)
    found = StoreMovementRepository(context.connection, context.clock).for_item(line.id)
    body = (
        table(
            ["on", "kind", "quantity", "note"],
            [
                [
                    movement.moved_on.isoformat(),
                    movement.kind,
                    f"{movement.quantity_milli / UNIT_STEP:g} {line.unit}",
                    movement.note or "-",
                ]
                for movement in found
            ],
        )
        if found
        else f"nothing has moved on {line.code}"
    )
    context.emit(
        {"item": line.id, "code": line.code, "movements": [_movement_payload(m) for m in found]},
        body,
    )
