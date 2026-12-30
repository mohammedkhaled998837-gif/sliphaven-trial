"""Vessels and the dimensions the fit rules judge."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MetresParam, field_table, table
from sliphaven.domain.reports.vessel_view import build_vessel_view
from sliphaven.lengths import format_metres
from sliphaven.spec.entities import Vessel
from sliphaven.spec.enums import VesselType
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.vessel_documents import VesselDocumentRepository
from sliphaven.store.repositories.vessels import VesselRepository


@click.group()
def vessel() -> None:
    """Add, list and measure vessels."""


def register(root: click.Group) -> None:
    root.add_command(vessel)


@vessel.command("add")
@click.option("--owner", "owner_id", required=True, help="Owner id or name.")
@click.option("--name", required=True)
@click.option("--registration", required=True)
@click.option("--loa", required=True, type=MetresParam(), help="Length overall in metres.")
@click.option("--beam", required=True, type=MetresParam())
@click.option("--draft", required=True, type=MetresParam())
@click.option(
    "--type", "vessel_type", required=True, type=click.Choice([t.value for t in VesselType])
)
@click.pass_obj
def add(
    context: AppContext,
    owner_id: str,
    name: str,
    registration: str,
    loa: int,
    beam: int,
    draft: int,
    vessel_type: str,
) -> None:
    """Add a vessel to an owner."""
    owner = resolve.owner(context.connection, context.clock, owner_id)
    record = VesselRepository(context.connection, context.clock).create(
        owner_id=owner.id,
        name=name,
        registration=registration,
        loa_mm=loa,
        beam_mm=beam,
        draft_mm=draft,
        vessel_type=VesselType.parse(vessel_type),
        actor=context.require_actor(),
    )
    context.emit(_payload(record), f"vessel {record.name} added ({record.registration})")


@vessel.command("list")
@click.option("--owner", "owner_id", default=None)
@click.option("--search", default=None, help="Match name or registration.")
@click.pass_obj
def list_vessels(context: AppContext, owner_id: str | None, search: str | None) -> None:
    """List vessels."""
    records = VesselRepository(context.connection, context.clock).list_all(
        owner_id=owner_id, search=search
    )
    body = table(
        ["name", "registration", "loa", "beam", "draft", "type", "id"],
        [
            [
                r.name,
                r.registration,
                format_metres(r.loa_mm),
                format_metres(r.beam_mm),
                format_metres(r.draft_mm),
                r.vessel_type.value,
                r.id,
            ]
            for r in records
        ],
    )
    context.emit({"vessels": [_payload(record) for record in records]}, body)


@vessel.command("show")
@click.argument("vessel_id")
@click.option("--on", "on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def show(context: AppContext, vessel_id: str, on: date | None) -> None:
    """A boat, its owner, where it is and where it has been."""
    today = on or context.clock.today()
    view = build_vessel_view(context.connection, context.clock, vessel_id, today)
    where = (
        f"contract {view.contract.id}"
        if view.contract is not None
        else f"stay {view.stay.id}"
        if view.stay is not None
        else "not on a berth"
    )
    papers = VesselDocumentRepository(context.connection, context.clock).list_for_vessel(vessel_id)
    lapsed = sum(1 for paper in papers if paper.expires_on < today)
    body = field_table(
        [
            ("vessel", f"{view.vessel.name} ({view.vessel.registration})"),
            ("type", view.vessel.vessel_type.value),
            ("length", f"{view.vessel.loa_mm / 1000:.2f} m"),
            ("beam", f"{view.vessel.beam_mm / 1000:.2f} m"),
            ("draft", f"{view.vessel.draft_mm / 1000:.2f} m"),
            ("owner", view.owner.name),
            ("today", where),
            ("recent stays", str(len(view.recent_stays))),
            ("papers", f"{len(papers)} on file, {lapsed} expired"),
        ]
    )
    context.emit(
        {
            "id": view.vessel.id,
            "name": view.vessel.name,
            "registration": view.vessel.registration,
            "type": view.vessel.vessel_type.value,
            "loa_mm": view.vessel.loa_mm,
            "beam_mm": view.vessel.beam_mm,
            "draft_mm": view.vessel.draft_mm,
            "owner_id": view.owner.id,
            "owner": view.owner.name,
            "contract": view.contract.id if view.contract else None,
            "stay": view.stay.id if view.stay else None,
            "documents": [
                {
                    "kind": paper.kind.value,
                    "reference": paper.reference,
                    "expires_on": paper.expires_on.isoformat(),
                    "days_left": (paper.expires_on - today).days,
                }
                for paper in papers
            ],
            "recent_stays": [
                {
                    "id": stay.id,
                    "berth_id": stay.berth_id,
                    "arrival": stay.period.start.isoformat(),
                    "departure": stay.period.end.isoformat(),
                    "status": stay.status.value,
                }
                for stay in view.recent_stays
            ],
        },
        body,
    )


@vessel.command("transfer")
@click.argument("vessel_id")
@click.option("--to", "to_owner", required=True, help="The owner the boat is going to.")
@click.option("--on", "transferred_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--reason", default="", help="What happened: sold, inherited, re-registered.")
@click.pass_obj
def transfer(
    context: AppContext,
    vessel_id: str,
    to_owner: str,
    transferred_on: date | None,
    reason: str,
) -> None:
    """Move a boat to another owner, leaving its billing history where it is.

    A boat with an agreement still running is refused: the berth is contracted to the old owner and
    the next bill would go to somebody who never signed for it. Close or transfer the contract
    first, and the vessel follows.
    """
    from sliphaven.domain.vessel_transfer import transfer_vessel

    moved = transfer_vessel(
        context.connection,
        context.clock,
        vessel_id,
        to_owner=to_owner,
        on=transferred_on or context.clock.today(),
        actor=context.require_actor(),
        reason=reason,
    )
    context.emit(
        {
            "vessel": moved.vessel.id,
            "name": moved.vessel.name,
            "from_owner": moved.was.id,
            "from_name": moved.was.name,
            "to_owner": moved.now.id,
            "to_name": moved.now.name,
        },
        f"{moved.vessel.name} moved from {moved.was.name} to {moved.now.name}",
    )


@vessel.command("measure")
@click.argument("vessel_id")
@click.option("--loa", required=True, type=MetresParam())
@click.option("--beam", required=True, type=MetresParam())
@click.option("--draft", required=True, type=MetresParam())
@click.pass_obj
def measure(context: AppContext, vessel_id: str, loa: int, beam: int, draft: int) -> None:
    """Correct a vessel's dimensions."""
    record = VesselRepository(context.connection, context.clock).update_dimensions(
        vessel_id, loa_mm=loa, beam_mm=beam, draft_mm=draft, actor=context.require_actor()
    )
    context.emit(_payload(record), f"vessel {record.name} measured again")


def _payload(record: Vessel) -> dict[str, object]:
    return {
        "id": record.id,
        "owner_id": record.owner_id,
        "name": record.name,
        "registration": record.registration,
        "loa_mm": record.loa_mm,
        "beam_mm": record.beam_mm,
        "draft_mm": record.draft_mm,
        "type": record.vessel_type.value,
    }
