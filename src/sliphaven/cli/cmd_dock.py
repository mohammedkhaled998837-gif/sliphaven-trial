"""Docks: the walkways a marina's berths hang off."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.dock_view import build_dock_view
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.marinas import MarinaRepository


@click.group()
def dock() -> None:
    """Add and list docks."""


def register(root: click.Group) -> None:
    root.add_command(dock)


@dock.command("add")
@click.option("--code", required=True, help="Short code such as A or NORTH.")
@click.option("--name", required=True, help="Human readable name.")
@click.pass_obj
def add(context: AppContext, code: str, name: str) -> None:
    """Add a dock to the marina."""
    marina_record = MarinaRepository(context.connection, context.clock).require_first()
    record = DockRepository(context.connection, context.clock).create(
        marina_id=marina_record.id, code=code, name=name, actor=context.require_actor()
    )
    context.emit(
        {"id": record.id, "code": record.code, "name": record.name},
        f"dock {record.code} ({record.name}) added",
    )


@dock.command("list")
@click.pass_obj
def list_docks(context: AppContext) -> None:
    """List every dock."""
    records = DockRepository(context.connection, context.clock).list_all()
    body = table(["code", "name", "id"], [[r.code, r.name, r.id] for r in records])
    context.emit({"docks": [{"id": r.id, "code": r.code, "name": r.name} for r in records]}, body)


@dock.command("show")
@click.argument("code")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def show(context: AppContext, code: str, as_of: date | None) -> None:
    """One dock end to end: every berth on it, what is on each, and what the walkway is worth.

    The berth list answers what is in the yard. This answers the dockmaster's question while walking
    a walkway: which berths are mine, who is on them, which are empty and what the dock bills a
    month.
    """
    today = as_of or context.clock.today()
    view = build_dock_view(context.connection, code, on=today, clock=context.clock)
    body = table(
        ["berth", "class", "length", "status", "on it", "until"],
        [
            [
                row.berth.code,
                row.berth.berth_class.value,
                f"{row.berth.length_mm / 1000:.1f}m",
                row.berth.status.value,
                "-"
                if row.occupant is None
                else f"{row.occupant.vessel_name} ({row.occupant.owner_name})",
                "-" if row.occupant is None else row.occupant.until.isoformat(),
            ]
            for row in view.rows
        ],
    )
    summary = (
        f"{view.dock.code} ({view.dock.name}): {view.berths} berth(s), "
        f"{view.occupied} taken, {view.free} free, {view.out_of_service} out of service, "
        f"{view.moorage} a month on the books"
    )
    context.emit(
        {
            "id": view.dock.id,
            "code": view.dock.code,
            "name": view.dock.name,
            "on": view.on.isoformat(),
            "berths": view.berths,
            "occupied": view.occupied,
            "free": view.free,
            "out_of_service": view.out_of_service,
            "longest_mm": view.longest,
            "classes": view.classes(),
            "moorage": str(view.moorage),
            "rows": [
                {
                    "berth": row.berth.id,
                    "code": row.berth.code,
                    "class": row.berth.berth_class.value,
                    "length_mm": row.berth.length_mm,
                    "status": row.berth.status.value,
                    "occupant": None
                    if row.occupant is None
                    else {
                        "kind": row.occupant.kind,
                        "reference": row.occupant.reference,
                        "owner": row.occupant.owner_id,
                        "owner_name": row.occupant.owner_name,
                        "vessel": row.occupant.vessel_id,
                        "vessel_name": row.occupant.vessel_name,
                        "until": row.occupant.until.isoformat(),
                    },
                }
                for row in view.rows
            ],
        },
        f"{summary}\n{body}",
    )
