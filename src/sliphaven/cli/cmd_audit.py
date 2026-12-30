"""Reading the audit trail."""

from __future__ import annotations

import json

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.spec.entities import AuditEvent
from sliphaven.store.repositories.audit import AuditRepository


@click.group()
def audit() -> None:
    """See who changed what."""


def register(root: click.Group) -> None:
    root.add_command(audit)


@audit.command("list")
@click.option("--limit", default=20, show_default=True, type=int)
@click.pass_obj
def list_events(context: AppContext, limit: int) -> None:
    """The most recent changes."""
    records = AuditRepository(context.connection, context.clock).recent(limit)
    body = table(
        ["when", "actor", "action", "entity", "id"],
        [[r.at, r.actor, r.action, r.entity, r.entity_id] for r in records],
    )
    context.emit({"events": [_payload(record) for record in records]}, body)


@audit.command("show")
@click.option("--entity", required=True)
@click.option("--id", "entity_id", required=True)
@click.pass_obj
def show(context: AppContext, entity: str, entity_id: str) -> None:
    """Every change to one record."""
    records = AuditRepository(context.connection, context.clock).for_entity(entity, entity_id)
    body = table(
        ["when", "actor", "action", "detail"],
        [[r.at, r.actor, r.action, _compact(r.detail)] for r in records],
    )
    context.emit({"events": [_payload(record) for record in records]}, body)


def _compact(detail: str) -> str:
    try:
        parsed = json.loads(detail)
    except json.JSONDecodeError:
        return detail
    return ", ".join(f"{key}={value}" for key, value in parsed.items()) or "-"


def _payload(record: AuditEvent) -> dict[str, object]:
    return {
        "id": record.id,
        "at": record.at,
        "actor": record.actor,
        "action": record.action,
        "entity": record.entity,
        "entity_id": record.entity_id,
        "detail": record.detail,
    }
