"""Meter readings, the only source of metered power."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext
from sliphaven.cli.params import EventDay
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
@click.option("--on", "read_on", required=True, type=EventDay())
@click.option("--kwh", required=True, type=int, help="Dial figure in kWh.")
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
    kwh: int,
) -> None:
    """Record the electricity dial."""
    from sliphaven.domain.dials import intervals, opening_mark
    from sliphaven.store.connection import transaction

    berth = resolve.berth(context.connection, context.clock, berth_id).id
    if vacant:
        if contract_id or stay_id or opening is not None:
            raise ValidationError("use --vacant alone without an agreement or opening")
        opening_mark(
            context.connection, "meter", berth, read_on, kwh * 1000, context.require_actor()
        )
        context.emit({"vacant": True, "dial": kwh}, f"vacant berth dial {kwh}")
        return
    if (contract_id is None) == (stay_id is None):
        raise ValidationError("pass exactly one of --contract or --stay")
    with transaction(context.connection):
        if opening is not None:
            opening_mark(
                context.connection,
                "meter",
                berth,
                read_on,
                opening * 1000,
                context.require_actor(),
                subject=contract_id or stay_id,
            )
        reading = MeterRepository(context.connection, context.clock).record(
            berth_id=berth,
            read_on=read_on,
            kwh_milli=kwh * 1000,
            contract_id=contract_id,
            stay_id=stay_id,
            actor=context.require_actor(),
        )
    interval = intervals(context.connection, "meter", [reading.id])[reading.id]
    note = "No earlier dial, counting from zero." if interval["previous"] is None else ""
    context.emit(
        {**_payload(reading), "used": interval["used"] / 1000, "note": note},
        f"recorded {kwh} kWh on {read_on}, used {interval['used'] / 1000:.3f} kWh. {note}".rstrip(),
    )


@meter.command("correct")
@click.argument("reading_id")
@click.option("--kwh", required=True, type=int, help="The figure the meter actually showed.")
@click.option(
    "--reason", required=True, help="What was wrong: keyed a digit out, read the wrong dial."
)
@click.option("--on", "corrected_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option(
    "--rebill",
    is_flag=True,
    help="Move the invoice the month was billed on by the same consumption.",
)
@click.option("--accept-legacy", is_flag=True, help="Reprice a bill made by summing dial figures.")
@click.pass_obj
def correct(
    context: AppContext,
    accept_legacy: bool,
    reading_id: str,
    kwh: int,
    reason: str,
    corrected_on: date | None,
    rebill: bool,
) -> None:
    """Write the right figure on a reading that was keyed wrong.

    Use --rebill after billing, even when paid. Each correction prices the whole interval
    at its original terms and posts only the difference. History keeps every earlier value.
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
            "was_kwh": correction.was_kwh_milli // 1000,
            "now_kwh": correction.reading.kwh_milli // 1000,
            "difference_kwh": correction.difference_kwh_milli // 1000,
            "corrected_on": correction.reading.corrected_on.isoformat()
            if correction.reading.corrected_on
            else None,
            "reason": correction.reading.correct_reason,
            "invoice": correction.invoice,
            "adjustments": correction.adjustments,
            "rebilled_cents": correction.rebilled_cents,
        },
        f"reading {correction.reading.id} corrected from"
        f" {correction.was_kwh_milli // 1000} to {correction.reading.kwh_milli // 1000} kWh"
        f"{changes}",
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
        connection=context.connection,
        utility="meter",
        unit="kWh",
        scale=1000,
        empty="no readings for that agreement",
    )
    context.emit(
        {
            "readings": [
                {
                    **_payload(reading),
                    "used_since_previous_milli": used[index],
                    "used_milli": used[index] if used[index] is not None else reading.kwh_milli,
                    "assumed_zero": used[index] is None,
                }
                for index, reading in enumerate(readings)
            ],
            "total_used_milli": total,
            "consumed_milli": sum(
                value if value is not None else reading.kwh_milli
                for value, reading in zip(used, readings, strict=True)
            ),
        },
        body,
    )


def _payload(reading: MeterReading) -> dict[str, object]:
    return reading_payload(reading, quantity="kwh_milli", amount=reading.kwh_milli)
