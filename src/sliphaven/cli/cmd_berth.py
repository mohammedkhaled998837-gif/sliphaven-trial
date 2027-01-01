"""The berth inventory and its service status."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MetresParam, table, yes_no
from sliphaven.domain.reports.berth_view import build_berth_view
from sliphaven.errors import NotFoundError
from sliphaven.lengths import format_metres, parse_metres
from sliphaven.spec.entities import Berth, Dock
from sliphaven.spec.enums import BerthClass, BerthStatus
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository


@click.group()
def berth() -> None:
    """Add, list and inspect berths."""


def register(root: click.Group) -> None:
    root.add_command(berth)


@berth.command("add")
@click.option("--dock", "dock_code", required=True, help="Dock code the berth belongs to.")
@click.option("--code", required=True, help="Berth code, unique on its dock.")
@click.option(
    "--class", "berth_class", required=True, type=click.Choice([c.value for c in BerthClass])
)
@click.option("--length", required=True, help="Berth length in metres.")
@click.option("--beam", required=True, help="Clear width between fenders, in metres.")
@click.option("--depth", required=True, help="Charted depth at datum, in metres.")
@click.option("--power", default=0, show_default=True, type=int, help="Shore power amps.")
@click.option("--water/--no-water", default=True, show_default=True)
@click.pass_obj
def add(
    context: AppContext,
    dock_code: str,
    code: str,
    berth_class: str,
    length: str,
    beam: str,
    depth: str,
    power: int,
    water: bool,
) -> None:
    """Add a berth to a dock."""
    docks = {
        record.code: record
        for record in DockRepository(context.connection, context.clock).list_all()
    }
    if dock_code not in docks:
        raise NotFoundError("no dock with that code", code=dock_code)
    record = BerthRepository(context.connection, context.clock).create(
        dock_id=docks[dock_code].id,
        code=code,
        berth_class=BerthClass.parse(berth_class),
        length_mm=parse_metres(length),
        beam_mm=parse_metres(beam),
        depth_mm=parse_metres(depth),
        power_amps=power,
        has_water=water,
        actor=context.require_actor(),
    )
    context.emit(_berth_payload(record), _berth_line(record))


@berth.command("show")
@click.argument("berth_id")
@click.option("--on", "on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def show(context: AppContext, berth_id: str, on: date | None) -> None:
    """What is on a berth, what is next, and what has been done to it."""
    today = on or context.clock.today()
    berth_id = resolve.berth(context.connection, context.clock, berth_id).id
    view = build_berth_view(context.connection, context.clock, berth_id, today)
    occupied = (
        f"contract {view.contract.id}"
        if view.contract is not None
        else f"stay {view.stay.id}"
        if view.stay is not None
        else "free"
    )
    booked = view.next_arrival.period.start.isoformat() if view.next_arrival else "none booked"
    lines = [
        f"berth {view.berth.code} ({view.berth.berth_class.value}) on dock "
        f"{view.dock.code if view.dock else '?'}: {occupied}",
        f"booked from: {booked}",
        f"closures on file: {len(view.closures)}, work orders: {len(view.work)}",
    ]
    context.emit(
        {
            "berth": view.berth.code,
            "class": view.berth.berth_class.value,
            "status": view.berth.status.value,
            "dock": view.dock.code if view.dock else None,
            "contract": view.contract.id if view.contract else None,
            "stay": view.stay.id if view.stay else None,
            "next_arrival": view.next_arrival.period.start.isoformat()
            if view.next_arrival
            else None,
            "closures": [
                {
                    "start": closure.period.start.isoformat(),
                    "end": closure.period.end.isoformat(),
                    "reason": closure.reason,
                }
                for closure in view.closures
            ],
            "work": [
                {"id": order.id, "summary": order.summary, "status": order.status.value}
                for order in view.work
            ],
        },
        "\n".join(lines),
    )


@berth.command("remeasure")
@click.argument("berth_id")
@click.option(
    "--class", "berth_class", default=None, type=click.Choice([c.value for c in BerthClass])
)
@click.option("--length", default=None, type=MetresParam(), help="Length overall in metres.")
@click.option("--beam", default=None, type=MetresParam(), help="Clear width in metres.")
@click.option("--depth", default=None, type=MetresParam(), help="Charted depth in metres.")
@click.pass_obj
def remeasure(
    context: AppContext,
    berth_id: str,
    berth_class: str | None,
    length: int | None,
    beam: int | None,
    depth: int | None,
) -> None:
    """Write the measurements a berth really has, after a survey or a rebuild.

    A change that would leave a boat already on the berth outside it is refused: the contract was
    signed against a berth the vessel fitted, and shrinking one under a boat is a conversation with
    the owner rather than an edit.
    """
    from sliphaven.domain.berth_remeasure import remeasure_berth

    berth_id = resolve.berth(context.connection, context.clock, berth_id).id
    measured = remeasure_berth(
        context.connection,
        context.clock,
        berth_id,
        policy=context.fit_policy,
        berth_class=BerthClass.parse(berth_class) if berth_class else None,
        length_mm=length,
        beam_mm=beam,
        depth_mm=depth,
        actor=context.require_actor(),
    )
    after = measured.berth
    context.emit(
        {
            "berth": after.code,
            "class": after.berth_class.value,
            "length_mm": after.length_mm,
            "beam_mm": after.beam_mm,
            "depth_mm": after.depth_mm,
            "was_length_mm": measured.was_length_mm,
            "was_beam_mm": measured.was_beam_mm,
            "was_depth_mm": measured.was_depth_mm,
            "shrank": measured.shrank,
        },
        f"berth {after.code} measured {after.length_mm} x {after.beam_mm} mm,"
        f" {after.depth_mm} mm deep",
    )


@berth.command("list")
@click.option("--class", "berth_class", type=click.Choice([c.value for c in BerthClass]))
@click.option("--status", type=click.Choice([s.value for s in BerthStatus]))
@click.pass_obj
def list_berths(context: AppContext, berth_class: str | None, status: str | None) -> None:
    """List berths, optionally filtered."""
    records = BerthRepository(context.connection, context.clock).list_all(
        berth_class=BerthClass.parse(berth_class) if berth_class else None,
        status=BerthStatus.parse(status) if status else None,
    )
    docks = {
        dock.id: dock.code for dock in DockRepository(context.connection, context.clock).list_all()
    }
    body = table(
        ["berth", "dock", "class", "length", "beam", "depth", "power", "water", "status"],
        [
            [
                record.code,
                docks.get(record.dock_id, "?"),
                record.berth_class.value,
                format_metres(record.length_mm),
                format_metres(record.beam_mm),
                format_metres(record.depth_mm),
                f"{record.power_amps}A",
                yes_no(record.has_water),
                record.status.value,
            ]
            for record in records
        ],
    )
    context.emit({"berths": [_berth_payload(record) for record in records]}, body)


@berth.command("status")
@click.argument("code")
@click.argument("status", type=click.Choice([s.value for s in BerthStatus]))
@click.option("--dock", "dock_code", required=True, help="Dock code the berth is on.")
@click.pass_obj
def set_status(context: AppContext, code: str, status: str, dock_code: str) -> None:
    """Take a berth out of service, or put it back."""
    dock_record = _dock_by_code(context, dock_code)
    repository = BerthRepository(context.connection, context.clock)
    found = repository.find_by_code(dock_record.id, code)
    if found is None:
        raise NotFoundError("no berth with that code on that dock", code=code)
    record = repository.set_status(
        found.id, BerthStatus.parse(status), actor=context.require_actor()
    )
    context.emit(_berth_payload(record), f"berth {record.code} is now {record.status}")


def _dock_by_code(context: AppContext, code: str) -> Dock:
    docks = {
        record.code: record
        for record in DockRepository(context.connection, context.clock).list_all()
    }
    if code not in docks:
        raise NotFoundError("no dock with that code", code=code)
    return docks[code]


def _berth_payload(record: Berth) -> dict[str, object]:
    return {
        "id": record.id,
        "dock_id": record.dock_id,
        "code": record.code,
        "class": record.berth_class.value,
        "length_mm": record.length_mm,
        "beam_mm": record.beam_mm,
        "depth_mm": record.depth_mm,
        "power_amps": record.power_amps,
        "has_water": record.has_water,
        "status": record.status.value,
    }


def _berth_line(record: Berth) -> str:
    return (
        f"berth {record.code} added: {format_metres(record.length_mm)} m by "
        f"{format_metres(record.beam_mm)} m, {record.berth_class.value}"
    )
