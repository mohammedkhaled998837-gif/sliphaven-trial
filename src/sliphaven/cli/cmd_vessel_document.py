"""The papers a boat carries: insurance, registration, survey, permit.

A marina cannot let a boat in without an insurance certificate that is still in
date, so the papers have their own little command group, with the date each one
expires and the reference printed on it. They sit apart from the commands that
add and measure a boat because they are read on a different day, by a different
person, at the gate.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing
from sliphaven.spec.enums import DocumentKind
from sliphaven.store.repositories.vessel_documents import VesselDocumentRepository
from sliphaven.store.repositories.vessels import VesselRepository


def register(root: click.Group) -> None:
    """Attach the document group to the vessel group."""
    group = root.commands.get("vessel")
    if not isinstance(group, click.Group):
        raise RuntimeError("the vessel group has to be registered before its documents")
    group.add_command(document)


@click.group("document")
def document() -> None:
    """The papers on file for a boat: insurance, registration, survey, permit."""


@document.command("record")
@click.argument("vessel_id")
@click.option("--kind", required=True, type=click.Choice([kind.value for kind in DocumentKind]))
@click.option("--expires", "expires_on", required=True, type=DateParam())
@click.option("--reference", default=None, help="The certificate's own number.")
@click.pass_obj
def record_document(
    context: AppContext,
    vessel_id: str,
    kind: str,
    expires_on: date,
    reference: str | None,
) -> None:
    """Put a paper on file, replacing the one it renews."""
    VesselRepository(context.connection, context.clock).get(vessel_id)
    saved = VesselDocumentRepository(context.connection, context.clock).record(
        vessel_id=vessel_id,
        kind=DocumentKind.parse(kind),
        expires_on=expires_on,
        reference=reference,
        actor=context.require_actor(),
    )
    context.emit(
        _document_payload(saved),
        f"{saved.kind} for {vessel_id} on file until {saved.expires_on}",
    )


@document.command("renew")
@click.argument("vessel_id")
@click.option("--kind", required=True, type=click.Choice([kind.value for kind in DocumentKind]))
@click.option("--expires", "expires_on", required=True, type=DateParam())
@click.option(
    "--reference", default=None, help="A new certificate number, if the insurer sent one."
)
@click.pass_obj
def renew_document(
    context: AppContext,
    vessel_id: str,
    kind: str,
    expires_on: date,
    reference: str | None,
) -> None:
    """Put a new date on a paper the boat already has.

    The policy number stays unless a new one is given, and a renewal that would shorten the cover is
    refused: that is a correction, and it should be recorded as one rather than passed off as a
    renewal.
    """
    VesselRepository(context.connection, context.clock).get(vessel_id)
    saved = VesselDocumentRepository(context.connection, context.clock).renew(
        vessel_id=vessel_id,
        kind=DocumentKind.parse(kind),
        expires_on=expires_on,
        reference=reference,
        actor=context.require_actor(),
    )
    context.emit(
        _document_payload(saved),
        f"{saved.kind} renewed on {vessel_id} until {saved.expires_on}",
    )


@document.command("list")
@click.argument("vessel_id")
@click.pass_obj
def list_documents(context: AppContext, vessel_id: str) -> None:
    """Every paper on file for one boat."""
    records = VesselDocumentRepository(context.connection, context.clock).list_for_vessel(vessel_id)
    body = listing(
        ["kind", "reference", "expires"],
        [
            [record.kind.value, record.reference or "-", record.expires_on.isoformat()]
            for record in records
        ],
        "nothing is on file for that boat",
    )
    context.emit(
        {"vessel_id": vessel_id, "documents": [_document_payload(r) for r in records]}, body
    )


@document.command("remove")
@click.argument("vessel_id")
@click.option("--kind", required=True, type=click.Choice([kind.value for kind in DocumentKind]))
@click.pass_obj
def remove_document(context: AppContext, vessel_id: str, kind: str) -> None:
    """Take a paper off file: withdrawn, or filed against the wrong boat."""
    removed = VesselDocumentRepository(context.connection, context.clock).remove(
        vessel_id, DocumentKind.parse(kind), actor=context.require_actor()
    )
    context.emit(
        _document_payload(removed),
        f"{removed.kind} removed from {vessel_id}",
    )


def _document_payload(record: object) -> dict[str, object]:
    return {
        "id": record.id,  # type: ignore[attr-defined]
        "vessel_id": record.vessel_id,  # type: ignore[attr-defined]
        "kind": record.kind.value,  # type: ignore[attr-defined]
        "reference": record.reference,  # type: ignore[attr-defined]
        "expires_on": record.expires_on.isoformat(),  # type: ignore[attr-defined]
    }
