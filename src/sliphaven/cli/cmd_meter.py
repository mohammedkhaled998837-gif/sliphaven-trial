"""Meter readings, the only source of metered power."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.cli.reading_list import correction_note, history_lines, usage_table
from sliphaven.cli.render import reading_payload
from sliphaven.domain.reading_correction import correct_reading
from sliphaven.errors import ValidationError
from sliphaven.spec.entities import MeterReading
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.meters import MeterRepository


@click.group()
def meter() -> None:
    """Record and list electricity readings."""


def register(root: click.Group) -> None:
    root.add_command(meter)


@meter.command("record")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--contract", "contract_id", default=None)
@click.option("--stay", "stay_id", default=None)
@click.option("--on", "read_on", required=True, type=DateParam())
@click.option("--kwh", required=True, type=int, help="Consumption since the last reading.")
@click.pass_obj
def record(
    context: AppContext,
    berth_id: str,
    contract_id: str | None,
    stay_id: str | None,
    read_on: date,
    kwh: int,
) -> None:
    """Record consumption for a contract or a stay."""
    if (contract_id is None) == (stay_id is None):
        raise ValidationError("pass exactly one of --contract or --stay")
    reading = MeterRepository(context.connection, context.clock).record(
        berth_id=resolve.berth(context.connection, context.clock, berth_id).id,
        read_on=read_on,
        kwh_milli=kwh * 1000,
        contract_id=contract_id,
        stay_id=stay_id,
        actor=context.require_actor(),
    )
    context.emit(_payload(reading), f"recorded {kwh} kWh on {reading.read_on}")


@meter.command("correct")
@click.argument("reading_id")
@click.option("--kwh", required=True, type=int, help="The figure the meter actually showed.")
@click.option(
    "--reason", required=True, help="What was wrong: keyed a digit out, read the wrong dial."
)
@click.option("--on", "corrected_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option(
    "--rebill",
    is_flag=True,
    help="Move the invoice the month was billed on by the same consumption.",
)
@click.pass_obj
def correct(
    context: AppContext,
    reading_id: str,
    kwh: int,
    reason: str,
    corrected_on: date | None,
    rebill: bool,
) -> None:
    """Write the right figure on a reading that was keyed wrong.

    The row keeps its day and its agreement, so the interval it covers does not move. What it said
    before and why it changed stay beside it, and a month that is already billed is refused: the
    invoice is corrected first, so the bill and the meter cannot disagree.
    """
    correction = correct_reading(
        context.connection,
        context.clock,
        reading_id,
        kwh_milli=kwh * 1000,
        reason=reason,
        on=corrected_on or context.clock.today(),
        actor=context.require_actor(),
        rebill=rebill,
    )
    context.emit(
        {
            "reading": correction.reading.id,
            "read_on": correction.reading.read_on.isoformat(),
            "was_kwh": correction.was_kwh_milli // 1000,
            "now_kwh": correction.reading.kwh_milli // 1000,
            "difference_kwh": correction.difference_kwh_milli // 1000,
            "corrected_on": correction.reading.corrected_on.isoformat()
            if correction.reading.corrected_on
            else None,
            "reason": correction.reading.correct_reason,
            "invoice": correction.invoice,
            "rebilled_cents": correction.rebilled_cents,
        },
        f"reading {correction.reading.id} corrected from"
        f" {correction.was_kwh_milli // 1000} to {correction.reading.kwh_milli // 1000} kWh",
    )


@meter.command("history")
@click.argument("reading_id")
@click.pass_obj
def history(context: AppContext, reading_id: str) -> None:
    """Everything the office did to one reading, oldest first.

    A bill questioned in the autumn is answered by the row and the trail behind it: who read the
    meter, who changed the figure, and what the change moved.
    """
    from sliphaven.store.repositories.audit import AuditRepository

    reading = MeterRepository(context.connection, context.clock).get(reading_id)
    events = AuditRepository(context.connection, context.clock).for_entity(
        "meter_reading", reading.id
    )
    body = history_lines(events)
    context.emit(
        {
            "reading": reading.id,
            "read_on": reading.read_on.isoformat(),
            "kwh_milli": reading.kwh_milli,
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
        body,
    )


@meter.command("list")
@click.option("--contract", "contract_id", default=None)
@click.option("--stay", "stay_id", default=None)
@click.option(
    "--berth", "berth_id", default=None, help="Every reading on one berth, by code or id."
)
@click.pass_obj
def list_readings(
    context: AppContext,
    contract_id: str | None,
    stay_id: str | None,
    berth_id: str | None,
) -> None:
    """List readings for one agreement, or for one berth across its agreements."""
    chosen = [value for value in (contract_id, stay_id, berth_id) if value is not None]
    if len(chosen) != 1:
        raise ValidationError("pass exactly one of --contract, --stay or --berth")
    repository = MeterRepository(context.connection, context.clock)
    if berth_id is not None:
        readings = repository.list_for_berth(
            resolve.berth(context.connection, context.clock, berth_id).id
        )
    elif contract_id is not None:
        readings = repository.list_for_contract(contract_id)
    else:
        readings = repository.list_for_stay(stay_id or "")
    body, used, total = usage_table(
        [
            (reading.id, reading.read_on.isoformat(), reading.kwh_milli, correction_note(reading))
            for reading in readings
        ],
        unit="kWh",
        scale=1000,
        empty="no readings for that agreement",
    )
    context.emit(
        {
            "readings": [
                {**_payload(reading), "used_since_previous_milli": used[index]}
                for index, reading in enumerate(readings)
            ],
            "total_used_milli": total,
        },
        body,
    )


def _payload(reading: MeterReading) -> dict[str, object]:
    return reading_payload(reading, quantity="kwh_milli", amount=reading.kwh_milli)
