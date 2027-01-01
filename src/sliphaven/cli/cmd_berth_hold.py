"""Berths kept for somebody who has not signed yet."""

from __future__ import annotations

from datetime import date, timedelta

import click

from sliphaven.cli.cmd_stay import stay_payload
from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.availability import conflicts_with, with_notes
from sliphaven.domain.hold_booking import book_held_berth
from sliphaven.errors import RuleViolation
from sliphaven.periods import DateRange
from sliphaven.spec.entities import BerthHold
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.berth_holds import BerthHoldRepository
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


def register(root: click.Group) -> None:
    """Attach the hold commands to the berth group the other module created."""
    group = root.commands.get("berth")
    if not isinstance(group, click.Group):
        raise RuntimeError("the berth group has to be registered before its holds")
    group.add_command(hold)


def _payload(hold: BerthHold, berth_code: str) -> dict[str, object]:
    return {
        "id": hold.id,
        "berth": hold.berth_id,
        "berth_code": berth_code,
        "holder": hold.holder,
        "contact": hold.contact,
        "from": hold.period.start.isoformat(),
        "until": hold.period.end.isoformat(),
        "released_on": hold.released_on.isoformat() if hold.released_on else None,
    }


@click.group("hold")
def hold() -> None:
    """Keep a berth for a prospect for a few days, and let it go."""


@hold.command("add")
@click.argument("berth")
@click.option("--for", "holder", required=True, help="Who the berth is being kept for.")
@click.option("--contact", default=None, help="How to reach them.")
@click.option("--days", default=7, show_default=True, type=click.IntRange(1, 90))
@click.option("--on", "held_from", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def add(
    context: AppContext,
    berth: str,
    holder: str,
    contact: str | None,
    days: int,
    held_from: date | None,
) -> None:
    """Keep a berth for a prospect for a few days.

    A survey booked for Thursday, an owner deciding between two yards: the office says it will
    hold the berth, and without something on the yard the next person takes it. The hold blocks
    allocation the way a contract does, and it lapses on its own day, so a prospect who goes quiet
    does not hold a berth all season.
    """
    record = resolve.berth(context.connection, context.clock, berth)
    start = held_from or context.clock.today()
    period = DateRange(start, start + timedelta(days=days))
    berths = BerthRepository(context.connection, context.clock)
    windows = OccupancyRepository(context.connection, context.clock).windows(period)
    taken = conflicts_with(berths.get(record.id), period, windows)
    if taken:
        raise RuleViolation(
            with_notes("that berth is already spoken for over those days", taken),
            berth=record.code,
            from_date=period.start.isoformat(),
            to_date=period.end.isoformat(),
            what=taken[0].kind,
        )
    written = BerthHoldRepository(context.connection, context.clock).create(
        berth_id=record.id,
        holder=holder,
        contact=contact,
        period=period,
        actor=context.require_actor(),
    )
    context.emit(
        _payload(written, record.code),
        f"{record.code} held for {written.holder} until {written.period.end.isoformat()}",
    )


@hold.command("book")
@click.argument("hold_id")
@click.option("--vessel", "vessel_ref", required=True, help="Vessel id or registration.")
@click.option("--plan", "plan_ref", required=True, help="Rate plan code.")
@click.option("--liveaboard/--no-liveaboard", default=False, show_default=True)
@click.pass_obj
def book(
    context: AppContext,
    hold_id: str,
    vessel_ref: str,
    plan_ref: str,
    liveaboard: bool,
) -> None:
    """Book the days a hold was keeping, and let the hold go in the same breath.

    The survey went well and the boat wants the berth from the day it was held: the booking takes
    the hold's berth and the hold's days, so nobody types the dates a day out and nobody is left
    holding a berth that is now sold. The berth is checked against everything else on the yard
    first, the hold itself excepted, because a hold that has been double-sold is the thing this is
    for.
    """
    booked = book_held_berth(
        context.connection,
        context.clock,
        hold_id,
        vessel_ref=vessel_ref,
        plan_ref=plan_ref,
        liveaboard=liveaboard,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "hold": _payload(booked.hold, booked.berth_code),
            "stay": stay_payload(booked.stay),
            "berth_code": booked.berth_code,
            "nights": booked.nights,
        },
        f"{booked.berth_code}: stay {booked.stay.id} booked for {booked.nights} night(s),"
        f" hold {booked.hold.id} let go",
    )


@hold.command("list")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def list_holds(context: AppContext, as_of: date | None) -> None:
    """Every hold still standing, soonest to run out first."""
    today = as_of or context.clock.today()
    holds = BerthHoldRepository(context.connection, context.clock).live(on=today)
    berths = BerthRepository(context.connection, context.clock)
    codes = {berth.id: berth.code for berth in berths.list_all()}
    body = (
        table(
            ["berth", "held for", "contact", "until"],
            [
                [
                    codes.get(item.berth_id, "?"),
                    item.holder,
                    item.contact or "-",
                    item.period.end.isoformat(),
                ]
                for item in holds
            ],
        )
        if holds
        else "no berth is being held for anybody"
    )
    context.emit(
        {
            "on": today.isoformat(),
            "count": len(holds),
            "holds": [_payload(item, codes.get(item.berth_id, "?")) for item in holds],
        },
        body,
    )


@hold.command("release")
@click.argument("hold_id")
@click.option("--on", "released_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def release(context: AppContext, hold_id: str, released_on: date | None) -> None:
    """Give a held berth back before the hold runs out.

    The prospect said no, or signed and moved onto a contract: the berth comes free the same day
    rather than sitting held until the week is up.
    """
    record = BerthHoldRepository(context.connection, context.clock).release(
        hold_id, on=released_on or context.clock.today(), actor=context.require_actor()
    )
    berths = BerthRepository(context.connection, context.clock)
    context.emit(
        _payload(record, berths.get(record.berth_id).code),
        f"hold {record.id} released; {record.holder} no longer has that berth",
    )


@hold.command("extend")
@click.argument("hold_id")
@click.option(
    "--to", "until", required=True, type=DateParam(), help="The new last day of the hold."
)
@click.pass_obj
def extend(context: AppContext, hold_id: str, until: date) -> None:
    """Keep a held berth a few more days.

    A hold that runs out on Friday and a survey booked for Monday is the normal case. Extending
    keeps the same promise with the same name on it, so the berth stays spoken for instead of coming
    free over the weekend for whoever asks next.
    """
    record = BerthHoldRepository(context.connection, context.clock).extend(
        hold_id, until, actor=context.require_actor()
    )
    berths = BerthRepository(context.connection, context.clock)
    context.emit(
        _payload(record, berths.get(record.berth_id).code),
        f"{record.holder} keeps that berth until {record.period.end.isoformat()}",
    )


@hold.command("show")
@click.argument("hold_id")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Days left on this day.")
@click.pass_obj
def show(context: AppContext, hold_id: str, as_of: date | None) -> None:
    """One hold: who it is for, how to reach them, and how many days are left on it.

    The office answers "is that berth still held, and for whom" from this: the name, the number to
    ring, the day it runs out, and whether it has already been released.
    """
    today = as_of or context.clock.today()
    record = BerthHoldRepository(context.connection, context.clock).get(hold_id)
    berths = BerthRepository(context.connection, context.clock)
    left = (record.period.end - today).days
    state = "released" if record.released_on else ("lapsed" if left <= 0 else f"{left} day(s) left")
    context.emit(
        {
            **_payload(record, berths.get(record.berth_id).code),
            "days_left": max(left, 0),
            "state": state,
        },
        f"{record.holder} on that berth: {state}",
    )
