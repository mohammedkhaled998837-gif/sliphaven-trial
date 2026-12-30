"""Water readings, the source of metered water on a contract."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam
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
@click.option("--on", "read_on", required=True, type=DateParam())
@click.option(
    "--litres", required=True, type=int, help="Litres through the meter since the last reading."
)
@click.pass_obj
def record(
    context: AppContext,
    berth_id: str,
    contract_id: str | None,
    stay_id: str | None,
    read_on: date,
    litres: int,
) -> None:
    """Record a water reading for a contract or a stay."""
    if (contract_id is None) == (stay_id is None):
        raise ValidationError("pass exactly one of --contract or --stay")
    reading = WaterReadingRepository(context.connection, context.clock).record(
        berth_id=resolve.berth(context.connection, context.clock, berth_id).id,
        read_on=read_on,
        litres=litres,
        contract_id=contract_id,
        stay_id=stay_id,
        actor=context.require_actor(),
    )
    context.emit(_payload(reading), f"recorded {litres} litres on {reading.read_on}")


@water.command("correct")
@click.argument("reading_id")
@click.option("--litres", required=True, type=int, help="The figure the meter actually showed.")
@click.option("--reason", required=True, help="What was wrong: a digit out, the wrong dial.")
@click.option("--on", "corrected_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option(
    "--rebill",
    is_flag=True,
    help="Move the invoice the month was billed on by the same water.",
)
@click.pass_obj
def correct(
    context: AppContext,
    reading_id: str,
    litres: int,
    reason: str,
    corrected_on: date | None,
    rebill: bool,
) -> None:
    """Write the right figure on a water reading that was keyed wrong.

    The row keeps its day and its agreement, so the interval it covers does not move; what it said
    before and why it changed stay beside it. With `--rebill` the invoice that already went out
    moves by the same water at the rate it charged, as a charge or a credit note.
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
            "rebilled_cents": correction.rebilled_cents,
        },
        f"water reading {correction.reading.id} corrected from"
        f" {correction.was_litres} to {correction.reading.litres} litres",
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
        unit="litres",
        scale=1,
        empty="no water readings for that contract",
    )
    context.emit(
        {
            "readings": [
                {**_payload(reading), "used_since_previous_litres": used[index]}
                for index, reading in enumerate(readings)
            ],
            "total_used_litres": total,
        },
        body,
    )


def _payload(reading: WaterReading) -> dict[str, object]:
    return reading_payload(reading, quantity="litres", amount=reading.litres)
