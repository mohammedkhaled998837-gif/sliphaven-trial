"""Transient stays: book, check in, extend and close."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table, yes_no
from sliphaven.cli.params import EventDay
from sliphaven.domain.invoicing.stay_close import close_stay
from sliphaven.domain.lifecycle import STAY_TRANSITIONS, require_transition
from sliphaven.domain.no_show import mark_no_show
from sliphaven.domain.placement import check_in_stay
from sliphaven.domain.pricing.stays import quote_stay
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Stay
from sliphaven.spec.enums import ChargeKind, StayStatus
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.stays import StayRepository


@click.group()
def stay() -> None:
    """Manage transient stays."""


def register(root: click.Group) -> None:
    root.add_command(stay)


@stay.command("create")
@click.option("--owner", "owner_id", required=True, help="Owner id or name.")
@click.option("--vessel", "vessel_id", required=True, help="Vessel id or registration.")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--plan", "plan_code", required=True, help="Rate plan code.")
@click.option("--arrival", required=True, type=DateParam())
@click.option("--departure", required=True, type=DateParam())
@click.option("--liveaboard/--no-liveaboard", default=False, show_default=True)
@click.pass_obj
def create(
    context: AppContext,
    owner_id: str,
    vessel_id: str,
    berth_id: str,
    plan_code: str,
    arrival: date,
    departure: date,
    liveaboard: bool,
) -> None:
    """Book a stay."""
    owner = resolve.owner(context.connection, context.clock, owner_id)
    vessel = resolve.vessel(context.connection, context.clock, vessel_id)
    berth = resolve.berth(context.connection, context.clock, berth_id)
    plan = resolve.rate_plan(context.connection, context.clock, plan_code)
    if vessel.owner_id != owner.id:
        raise ValidationError(
            "that vessel belongs to another owner", vessel=vessel.id, owner=owner.id
        )
    record = StayRepository(context.connection, context.clock).create(
        owner_id=owner.id,
        vessel_id=vessel.id,
        berth_id=berth.id,
        period=DateRange(arrival, departure),
        rate_plan_id=plan.id,
        liveaboard=liveaboard,
        actor=context.require_actor(),
    )
    context.emit(stay_payload(record), f"stay {record.id} booked for {record.period}")


@stay.command("quote")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--plan", "plan_code", required=True, help="Rate plan code.")
@click.option("--arrival", required=True, type=DateParam())
@click.option("--departure", required=True, type=DateParam())
@click.option("--liveaboard", is_flag=True, help="Price the liveaboard surcharge too.")
@click.pass_obj
def quote(
    context: AppContext,
    berth_id: str,
    plan_code: str,
    arrival: date,
    departure: date,
    liveaboard: bool,
) -> None:
    """Price a stay before it is booked."""
    berth = resolve.berth(context.connection, context.clock, berth_id)
    plan = resolve.rate_plan(context.connection, context.clock, plan_code)
    lines = quote_stay(plan, berth, DateRange(arrival, departure), liveaboard=liveaboard)
    total = sum((line.amount for line in lines), start=lines[0].amount.zero())
    body = table(
        ["charge", "description", "amount"],
        [[line.kind.value, line.description, str(line.amount)] for line in lines],
    )
    context.emit(
        {
            "berth": berth.code,
            "plan": plan.code,
            "nights": DateRange(arrival, departure).nights,
            "total_cents": total.cents,
            "lines": [
                {
                    "kind": line.kind.value,
                    "description": line.description,
                    "amount_cents": line.amount.cents,
                }
                for line in lines
            ],
        },
        body + f"\ntotal {total}",
    )


@stay.command("checkin")
@click.argument("stay_id")
@click.option("--tide", default=0, show_default=True, type=int)
@click.pass_obj
def checkin(context: AppContext, stay_id: str, tide: int) -> None:
    """Check a booked stay in once the berth is free."""
    record = check_in_stay(
        context.connection,
        context.clock,
        stay_id,
        context.fit_policy,
        tide_mm=tide,
        actor=context.require_actor(),
    )
    context.emit(stay_payload(record), f"stay {record.id} checked in")


@stay.command("checkout")
@click.argument("stay_id")
@click.option("--on", required=True, type=EventDay(), help="The day the boat left.")
@click.pass_obj
def checkout(context: AppContext, stay_id: str, on: date) -> None:
    """Close a stay, invoice it and record the departure."""
    marina_record = MarinaRepository(context.connection, context.clock).require_first()
    result = close_stay(
        context.connection,
        context.clock,
        marina_id=marina_record.id,
        stay_id=stay_id,
        checked_out_on=on,
        actor=context.require_actor(),
    )
    payload = stay_payload(result.stay)
    payload["invoice"] = {
        "id": result.invoice.id,
        "number": result.invoice.number,
        "total_cents": result.invoice.total.cents,
    }
    context.emit(
        payload,
        f"stay {result.stay.id} closed; invoice {result.invoice.number} for {result.invoice.total}"
        + _late_days_note(result.stay, [line.kind for line in result.lines]),
    )


def _late_days_note(record: Stay, billed: list[ChargeKind]) -> str:
    late = (record.checked_out_on - record.period.end).days if record.checked_out_on else 0
    if late <= 0 or ChargeKind.LATE_DEPARTURE in billed:
        return ""
    return (
        f"\n{late} day(s) past the booked departure were not charged; "
        "`marina set late_departure_cents_per_day` sets the charge"
    )


@stay.command("no-show")
@click.argument("stay_id")
@click.option("--on", "on", required=True, type=DateParam(), help="The day it was noticed.")
@click.pass_obj
def no_show(context: AppContext, stay_id: str, on: date) -> None:
    """Cancel a booking that never arrived and charge its first night."""
    record = mark_no_show(context.connection, context.clock, stay_id, on=on, actor=context.actor)
    context.emit(
        {
            "stay": record.stay.id,
            "status": record.stay.status.value,
            "invoice": record.invoice.number,
            "charged_cents": record.charged.cents,
        },
        f"stay {record.stay.id} marked no-show; invoice {record.invoice.number} "
        f"for {record.charged}",
    )


@stay.command("cancel")
@click.argument("stay_id")
@click.pass_obj
def cancel(context: AppContext, stay_id: str) -> None:
    """Cancel a stay that has not been checked in."""
    repository = StayRepository(context.connection, context.clock)
    current = repository.get(stay_id)
    require_transition(current.status, StayStatus.CANCELLED, STAY_TRANSITIONS, subject="stay")
    record = repository.set_status(stay_id, StayStatus.CANCELLED, actor=context.require_actor())
    context.emit(stay_payload(record), f"stay {record.id} cancelled")


@stay.command("list")
@click.option("--status", type=click.Choice([s.value for s in StayStatus]))
@click.pass_obj
def list_stays(context: AppContext, status: str | None) -> None:
    """List stays."""
    records = StayRepository(context.connection, context.clock).list_all(
        status=StayStatus.parse(status) if status else None
    )
    body = table(
        ["id", "arrival", "departure", "status", "liveaboard"],
        [
            [
                r.id,
                r.period.start.isoformat(),
                r.period.end.isoformat(),
                r.status.value,
                yes_no(r.liveaboard),
            ]
            for r in records
        ],
    )
    context.emit({"stays": [stay_payload(record) for record in records]}, body)


def stay_payload(record: Stay) -> dict[str, object]:
    return {
        "id": record.id,
        "owner_id": record.owner_id,
        "vessel_id": record.vessel_id,
        "berth_id": record.berth_id,
        "arrival": record.period.start.isoformat(),
        "departure": record.period.end.isoformat(),
        "status": record.status.value,
        "liveaboard": record.liveaboard,
        "checked_out_on": record.checked_out_on.isoformat() if record.checked_out_on else None,
    }
