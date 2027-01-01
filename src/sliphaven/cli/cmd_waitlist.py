"""The waiting list for a berth class."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.lifecycle import WAITLIST_TRANSITIONS, require_transition
from sliphaven.domain.offers import DEFAULT_OFFER_DAYS, expire_offers
from sliphaven.domain.promotion import promote as promote_entry
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import WaitlistEntry
from sliphaven.spec.enums import BerthClass, WaitlistStatus
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.waitlist import WaitlistRepository


@click.group()
def waitlist() -> None:
    """Keep and read the waiting list."""


def register(root: click.Group) -> None:
    root.add_command(waitlist)


@waitlist.command("add")
@click.option("--vessel", "vessel_id", required=True)
@click.option("--owner", "owner_id", required=True)
@click.option(
    "--class", "berth_class", required=True, type=click.Choice([c.value for c in BerthClass])
)
@click.option(
    "--min-length",
    default=0,
    show_default=True,
    type=int,
    help="Shortest berth the boat would accept, in mm.",
)
@click.option("--from", "requested_from", required=True, type=DateParam())
@click.option("--priority", default=0, show_default=True, type=int)
@click.pass_obj
def add(
    context: AppContext,
    vessel_id: str,
    owner_id: str,
    berth_class: str,
    min_length: int,
    requested_from: date,
    priority: int,
) -> None:
    """Add a vessel to the waiting list."""
    owner = resolve.owner(context.connection, context.clock, owner_id)
    vessel = resolve.vessel(context.connection, context.clock, vessel_id)
    if vessel.owner_id != owner.id:
        raise ValidationError(
            "that vessel belongs to another owner", vessel=vessel.id, owner=owner.id
        )
    record = WaitlistRepository(context.connection, context.clock).add(
        vessel_id=vessel.id,
        owner_id=owner.id,
        berth_class=BerthClass.parse(berth_class),
        min_length_mm=min_length,
        requested_from=requested_from,
        priority=priority,
        actor=context.require_actor(),
    )
    context.emit(_payload(record), f"{record.id} added to the {record.berth_class} list")


@waitlist.command("list")
@click.option("--class", "berth_class", type=click.Choice([c.value for c in BerthClass]))
@click.pass_obj
def list_entries(context: AppContext, berth_class: str | None) -> None:
    """List waiting entries in the order they should be offered."""
    records = WaitlistRepository(context.connection, context.clock).list_waiting(
        BerthClass.parse(berth_class) if berth_class else None
    )
    body = table(
        ["id", "class", "since", "priority", "status"],
        [
            [
                r.id,
                r.berth_class.value,
                r.requested_from.isoformat(),
                str(r.priority),
                r.status.value,
            ]
            for r in records
        ],
    )
    context.emit({"waiting": [_payload(record) for record in records]}, body)


@waitlist.command("expire")
@click.option(
    "--days",
    default=DEFAULT_OFFER_DAYS,
    show_default=True,
    type=int,
    help="How long an offer stands before it lapses.",
)
@click.pass_obj
def expire(context: AppContext, days: int) -> None:
    """Return offers nobody answered to the waiting list."""
    lapsed = expire_offers(
        context.connection, context.clock, days=days, actor=context.require_actor()
    )
    if not lapsed:
        context.emit({"lapsed": 0}, f"no offer has stood for more than {days} day(s)")
        return
    body = table(
        ["entry", "vessel", "offered", "status"],
        [
            [
                entry.id,
                entry.vessel_id,
                entry.offered_on.isoformat() if entry.offered_on else "",
                entry.status.value,
            ]
            for entry in lapsed
        ],
    )
    context.emit(
        {"lapsed": len(lapsed), "entries": [_payload(entry) for entry in lapsed]},
        body + f"\n{len(lapsed)} offer(s) returned to the waiting list",
    )


@waitlist.command("promote")
@click.option("--berth", "berth_id", required=True)
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--tide", default=0, show_default=True, type=int)
@click.option("--dry-run", is_flag=True, help="Rank the list without offering.")
@click.pass_obj
def promote(
    context: AppContext,
    berth_id: str,
    start: date,
    end: date,
    tide: int,
    dry_run: bool,
) -> None:
    """Offer a freed berth to the best waiting entry that fits."""
    result = promote_entry(
        context.connection,
        context.clock,
        berth_id=resolve.berth(context.connection, context.clock, berth_id).id,
        period=DateRange(start, end),
        policy=context.fit_policy,
        actor=context.require_actor(),
        tide_mm=tide,
        offer=not dry_run,
    )
    rows = [
        [
            candidate.entry.id,
            candidate.vessel_name,
            str(candidate.entry.priority),
            "yes" if candidate.eligible else "no",
            candidate.reason,
        ]
        for candidate in result.candidates
    ]
    body = (
        table(["entry", "vessel", "priority", "eligible", "reason"], rows)
        if rows
        else ("nobody is waiting for that class")
    )
    context.emit(
        {
            "berth": result.berth.code,
            "period": str(result.period),
            "offered": result.offered.id if result.offered else None,
            "candidates": [
                {
                    "entry_id": candidate.entry.id,
                    "vessel": candidate.vessel_name,
                    "eligible": candidate.eligible,
                    "reason": candidate.reason,
                }
                for candidate in result.candidates
            ],
        },
        body,
    )


@waitlist.command("offer")
@click.argument("entry_id")
@click.pass_obj
def offer(context: AppContext, entry_id: str) -> None:
    """Mark an entry as offered a berth."""
    _move(context, entry_id, WaitlistStatus.OFFERED)


@waitlist.command("place")
@click.argument("entry_id")
@click.pass_obj
def place(context: AppContext, entry_id: str) -> None:
    """Mark an entry as placed on a berth."""
    _move(context, entry_id, WaitlistStatus.PLACED)


@waitlist.command("withdraw")
@click.argument("entry_id")
@click.pass_obj
def withdraw(context: AppContext, entry_id: str) -> None:
    """Withdraw an entry."""
    _move(context, entry_id, WaitlistStatus.WITHDRAWN)


def _move(context: AppContext, entry_id: str, status: WaitlistStatus) -> None:
    repository = WaitlistRepository(context.connection, context.clock)
    record = repository.get(entry_id)
    require_transition(record.status, status, WAITLIST_TRANSITIONS, subject="waiting entry")
    updated = repository.set_status(entry_id, status, actor=context.require_actor())
    context.emit(_payload(updated), f"{updated.id} is now {updated.status}")


def _payload(record: WaitlistEntry) -> dict[str, object]:
    return {
        "id": record.id,
        "vessel_id": record.vessel_id,
        "owner_id": record.owner_id,
        "class": record.berth_class.value,
        "requested_from": record.requested_from.isoformat(),
        "priority": record.priority,
        "status": record.status.value,
    }
