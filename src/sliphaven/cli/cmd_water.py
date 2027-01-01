"""Water readings, the source of metered water on a contract."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext
from sliphaven.cli.params import EventDay
from sliphaven.cli.reading_list import correction_note, history_lines, usage_table
from sliphaven.cli.render import reading_payload
from sliphaven.errors import ValidationError
from sliphaven.spec.entities import WaterReading
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.water import WaterReadingRepository


@click.group()
def water() -> None:
    """Record and list water readings."""


def register(root: click.Group) -> None:
    root.add_command(water)


@water.command("record")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--contract", "contract_id", default=None)
@click.option("--stay", "stay_id", default=None)
@click.option("--on", "read_on", required=True, type=EventDay())
@click.option("--litres", required=True, type=int, help="Dial figure in litres.")
@click.option("--opening", type=int, help="Dial at arrival, before this reading.")
@click.option("--vacant", is_flag=True, help="Log the dial while the berth is empty.")
@click.pass_obj
def record(
    context: AppContext,
    opening: int | None,
    vacant: bool,
    berth_id: str,
    contract_id: str | None,
    stay_id: str | None,
    read_on: date,
    litres: int,
) -> None:
    """Record a water reading for a contract or a stay."""
    from sliphaven.domain.dials import intervals, opening_mark
    from sliphaven.store.connection import transaction

    berth = resolve.berth(context.connection, context.clock, berth_id).id
    if vacant:
        if contract_id or stay_id or opening is not None:
            raise ValidationError("use --vacant alone without an agreement or opening")
        opening_mark(context.connection, "water", berth, read_on, litres, context.require_actor())
        context.emit({"vacant": True, "dial": litres}, f"vacant berth dial {litres}")
        return
    if (contract_id is None) == (stay_id is None):
        raise ValidationError("pass exactly one of --contract or --stay")
    with transaction(context.connection):
        if opening is not None:
            opening_mark(
                context.connection,
                "water",
                berth,
                read_on,
                opening,
                context.require_actor(),
                subject=contract_id or stay_id,
            )
        reading = WaterReadingRepository(context.connection, context.clock).record(
            berth_id=berth,
            read_on=read_on,
            litres=litres,
            contract_id=contract_id,
            stay_id=stay_id,
            actor=context.require_actor(),
        )
    interval = intervals(context.connection, "water", [reading.id])[reading.id]
    note = "No earlier dial, counting from zero." if interval["previous"] is None else ""
    context.emit(
        {**_payload(reading), "used": interval["used"], "note": note},
        f"recorded {litres} litres on {read_on}, used {interval['used']} litres. {note}".rstrip(),
    )


@water.command("correct")
@click.argument("reading_id")
@click.option("--litres", required=True, type=int, help="The figure the meter actually showed.")
@click.option("--reason", required=True, help="What was wrong: a digit out, the wrong dial.")
@click.option("--on", "corrected_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option(
    "--rebill",
    is_flag=True,
    help="Move the invoice the month was billed on by the same water.",
)
@click.option("--accept-legacy", is_flag=True, help="Reprice a bill made by summing dial figures.")
@click.pass_obj
def correct(
    context: AppContext,
    accept_legacy: bool,
    reading_id: str,
    litres: int,
    reason: str,
    corrected_on: date | None,
    rebill: bool,
) -> None:
    """Write the right figure on a water reading that was keyed wrong.

    Use --rebill after billing, even when paid. Each correction prices the whole interval
    at its original terms and posts only the difference. History keeps every earlier value.
    """
    from sliphaven.domain.water_correction import correct_water_reading

    correction = correct_water_reading(
        context.connection,
        context.clock,
        reading_id,
        litres=litres,
        reason=reason,
        on=corrected_on or context.clock.today(),
        actor=context.require_actor(),
        rebill=rebill,
        accept_legacy=accept_legacy,
    )
    from sliphaven.money import Money

    changes = "".join(
        f"\n{number} {Money(cents)}" for number, cents in correction.adjustments.items()
    )
    context.emit(
        {
            "reading": correction.reading.id,
            "read_on": correction.reading.read_on.isoformat(),
            "was_litres": correction.was_litres,
            "now_litres": correction.reading.litres,
            "difference_litres": correction.difference_litres,
            "corrected_on": correction.reading.corrected_on.isoformat()
            if correction.reading.corrected_on
            else None,
            "reason": correction.reading.correct_reason,
            "invoice": correction.invoice,
            "adjustments": correction.adjustments,
            "rebilled_cents": correction.rebilled_cents,
        },
        f"water reading {correction.reading.id} corrected from"
        f" {correction.was_litres} to {correction.reading.litres} litres{changes}",
    )


@water.command("history")
@click.argument("reading_id")
@click.pass_obj
def history(context: AppContext, reading_id: str) -> None:
    """Everything the office did to one water reading, oldest first.

    A bill questioned months later is answered by the row and the trail behind it: who read the
    meter, who changed the figure, and what the change moved.
    """
    from sliphaven.store.repositories.audit import AuditRepository

    reading = WaterReadingRepository(context.connection, context.clock).get(reading_id)
    events = AuditRepository(context.connection, context.clock).for_entity(
        "water_reading", reading.id
    )
    context.emit(
        {
            "reading": reading.id,
            "read_on": reading.read_on.isoformat(),
            "litres": reading.litres,
            "corrected_on": reading.corrected_on.isoformat() if reading.corrected_on else None,
            "rebill_cents": reading.rebill_cents,
            "events": [
                {
                    "at": event.at,
                    "actor": event.actor,
                    "action": event.action,
                    "detail": event.detail,
                }
                for event in events
            ],
        },
        history_lines(events),
    )


@water.command("list")
@click.option("--contract", "contract_id", default=None)
@click.option("--stay", "stay_id", default=None)
@click.pass_obj
def list_readings(context: AppContext, contract_id: str | None, stay_id: str | None) -> None:
    """List the water readings recorded against one agreement."""
    if (contract_id is None) == (stay_id is None):
        raise ValidationError("pass exactly one of --contract or --stay")
    repository = WaterReadingRepository(context.connection, context.clock)
    readings = (
        repository.list_for_contract(contract_id)
        if contract_id is not None
        else repository.list_for_stay(stay_id or "")
    )
    body, used, total = usage_table(
        [
            (
                reading.id,
                reading.read_on.isoformat(),
                reading.litres,
                correction_note(reading),
            )
            for reading in readings
        ],
        connection=context.connection,
        utility="water",
        unit="litres",
        scale=1,
        empty="no water readings for that contract",
    )
    context.emit(
        {
            "readings": [
                {
                    **_payload(reading),
                    "used_since_previous_litres": used[index],
                    "used_litres": used[index] if used[index] is not None else reading.litres,
                    "assumed_zero": used[index] is None,
                }
                for index, reading in enumerate(readings)
            ],
            "total_used_litres": total,
            "consumed_litres": sum(
                value if value is not None else reading.litres
                for value, reading in zip(used, readings, strict=True)
            ),
        },
        body,
    )


def _payload(reading: WaterReading) -> dict[str, object]:
    return reading_payload(reading, quantity="litres", amount=reading.litres)


@water.command("swap")
@click.argument("berth")
@click.option("--on", type=EventDay(), required=True)
@click.option("--old-serial", required=True)
@click.option("--new-serial", required=True)
@click.option("--closing", type=int, required=True)
@click.option("--opening", type=int, default=0)
@click.option("--reason", default="")
@click.pass_obj
def swap(
    context: AppContext,
    berth: str,
    on: date,
    old_serial: str,
    new_serial: str,
    closing: int,
    opening: int,
    reason: str,
) -> None:
    """Close a water dial and install another on the same berth."""
    from sliphaven.domain.meter_swap import swap_water

    key = resolve.berth(context.connection, context.clock, berth).id
    reading = swap_water(
        context.connection,
        context.clock,
        key,
        on,
        closing=closing,
        opening=opening,
        old_serial=old_serial,
        new_serial=new_serial,
        reason=reason,
        actor=context.require_actor(),
    )
    from sliphaven.domain.dials import neighbours

    prior, _ = neighbours(context.connection, "water", key, on)
    note = "No earlier dial, counting from zero." if prior is None else ""
    context.emit(
        {"reading": reading, "closing": closing, "opening": opening, "note": note},
        f"water dial closed at {closing} litres, replacement starts at {opening} litres {note}",
    )


@water.command("swaps")
@click.argument("berth")
@click.pass_obj
def swaps(context: AppContext, berth: str) -> None:
    """Read the water meter changes on a berth."""
    key = resolve.berth(context.connection, context.clock, berth).id
    rows = [
        dict(row)
        for row in context.connection.execute(
            "SELECT * FROM water_swaps WHERE berth_id=? ORDER BY swapped_on", (key,)
        )
    ]
    body = "\n".join(
        f"{row['swapped_on']} {row['old_serial']} {row['closing']} to "
        f"{row['new_serial']} {row['opening']}"
        for row in rows
    )
    context.emit({"swaps": rows}, body or "no water meter changes")
