"""Seasonal contracts: create, activate, suspend, extend and terminate."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam
from sliphaven.domain.lifecycle import CONTRACT_TRANSITIONS, require_transition
from sliphaven.domain.placement import activate_contract
from sliphaven.domain.pricing.contracts import suspension_credit
from sliphaven.domain.termination import terminate_contract
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds, season_bounds
from sliphaven.spec.entities import Contract, RatePlan
from sliphaven.spec.enums import ContractStatus, RateUnit, Season
from sliphaven.store.connection import transaction
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.suspensions import SuspensionRepository


@click.group()
def contract() -> None:
    """Manage seasonal contracts."""


def register(root: click.Group) -> None:
    """Attach the contract group and the counter commands that fill it."""
    from sliphaven.cli import cmd_contract_book  # noqa: F401  (attaches its commands)

    root.add_command(contract)


@contract.command("create")
@click.option("--owner", "owner_id", required=True, help="Owner id or name.")
@click.option("--vessel", "vessel_id", required=True, help="Vessel id or registration.")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--plan", "plan_code", required=True, help="Rate plan code.")
@click.option("--start", required=True, type=DateParam())
@click.option("--end", required=True, type=DateParam())
@click.option("--deposit", default="0.00", show_default=True, type=MoneyParam())
@click.pass_obj
def create(
    context: AppContext,
    owner_id: str,
    vessel_id: str,
    berth_id: str,
    plan_code: str,
    start: date,
    end: date,
    deposit: Money,
) -> None:
    """Create a draft contract."""
    owner_record = resolve.owner(context.connection, context.clock, owner_id)
    vessel_record = resolve.vessel(context.connection, context.clock, vessel_id)
    berth_record = resolve.berth(context.connection, context.clock, berth_id)
    plan = resolve.rate_plan(context.connection, context.clock, plan_code)
    if vessel_record.owner_id != owner_record.id:
        raise ValidationError(
            "that vessel belongs to another owner",
            vessel=vessel_record.id,
            owner=owner_record.id,
        )
    season_name, _ = season_bounds(start)
    record = ContractRepository(context.connection, context.clock).create(
        owner_id=owner_record.id,
        vessel_id=vessel_record.id,
        berth_id=berth_record.id,
        season=Season.parse(season_name),
        period=DateRange(start, end),
        rate_plan_id=plan.id,
        deposit=deposit,
        actor=context.require_actor(),
    )
    context.emit(
        contract_payload(record),
        f"contract {record.id} drafted for {record.period} ({record.season})"
        + _newer_plan_note(context, plan, start),
    )


def _newer_plan_note(context: AppContext, plan: RatePlan, start: date) -> str:
    """A season signed on last year's tariff by habit is a quiet loss."""
    newest = RatePlanRepository(context.connection, context.clock).resolve(
        berth_class=plan.berth_class, season=plan.season, unit=plan.unit, on=start
    )
    if newest is None or newest.effective_from <= plan.effective_from:
        return ""
    return (
        f"\n{plan.code} is {plan.amount}; {newest.code} replaces it from "
        f"{newest.effective_from} at {newest.amount}"
    )


@contract.command("activate")
@click.argument("contract_id")
@click.option("--tide", default=0, show_default=True, type=int, help="Tide height in mm.")
@click.pass_obj
def activate(context: AppContext, contract_id: str, tide: int) -> None:
    """Activate a draft contract once the berth is proven usable."""
    record = activate_contract(
        context.connection,
        context.clock,
        contract_id,
        context.fit_policy,
        tide_mm=tide,
        actor=context.require_actor(),
    )
    context.emit(contract_payload(record), f"contract {record.id} is now {record.status}")


@contract.command("suspend")
@click.argument("contract_id")
@click.option("--start", required=True, type=DateParam())
@click.option("--end", required=True, type=DateParam())
@click.option("--reason", required=True)
@click.pass_obj
def suspend(context: AppContext, contract_id: str, start: date, end: date, reason: str) -> None:
    """Suspend billing for a window without ending the contract."""
    repository = ContractRepository(context.connection, context.clock)
    record = repository.get(contract_id)
    require_transition(
        record.status, ContractStatus.SUSPENDED, CONTRACT_TRANSITIONS, subject="contract"
    )
    with transaction(context.connection):
        SuspensionRepository(context.connection, context.clock).add(
            contract_id=contract_id,
            period=DateRange(start, end),
            reason=reason,
            actor=context.require_actor(),
        )
        updated = repository.set_status(
            contract_id, ContractStatus.SUSPENDED, actor=context.require_actor()
        )
    credit = _suspension_credit(context, updated, start, end)
    payload = contract_payload(updated)
    payload["credit_cents"] = credit.cents
    context.emit(
        payload,
        f"contract {updated.id} suspended from {start} to {end}; "
        f"the {DateRange(start, end).days} day(s) away are worth {credit} "
        "as a credit note if that month is already invoiced",
    )


def _suspension_credit(context: AppContext, contract: Contract, start: date, end: date) -> Money:
    """What the suspended days are worth at the contract's own tariff."""
    plan = RatePlanRepository(context.connection, context.clock).get(contract.rate_plan_id)
    if plan.unit is not RateUnit.MONTH:
        return Money.zero()
    month = month_bounds(start.year, start.month)
    return suspension_credit(contract, plan, month, DateRange(start, end).days)


@contract.command("resume")
@click.argument("contract_id")
@click.pass_obj
def resume(context: AppContext, contract_id: str) -> None:
    """Return a suspended contract to active."""
    repository = ContractRepository(context.connection, context.clock)
    record = repository.get(contract_id)
    require_transition(
        record.status, ContractStatus.ACTIVE, CONTRACT_TRANSITIONS, subject="contract"
    )
    updated = repository.set_status(
        contract_id, ContractStatus.ACTIVE, actor=context.require_actor()
    )
    context.emit(contract_payload(updated), f"contract {updated.id} resumed")


@contract.command("terminate")
@click.argument("contract_id")
@click.pass_obj
def terminate(context: AppContext, contract_id: str) -> None:
    """End a contract, including today as the last day at the berth."""
    updated = terminate_contract(
        context.connection, context.clock, contract_id, actor=context.require_actor()
    )
    context.emit(contract_payload(updated), f"contract {updated.id} terminated")


@contract.command("extend")
@click.argument("contract_id")
@click.option("--end", required=True, type=DateParam())
@click.pass_obj
def extend(context: AppContext, contract_id: str, end: date) -> None:
    """Move a contract's end date."""
    record = ContractRepository(context.connection, context.clock).extend(
        contract_id,
        end,
        actor=context.require_actor(),
    )
    context.emit(contract_payload(record), f"contract {record.id} now ends {record.period.end}")


def contract_payload(record: Contract) -> dict[str, object]:
    return {
        "id": record.id,
        "owner_id": record.owner_id,
        "vessel_id": record.vessel_id,
        "berth_id": record.berth_id,
        "season": record.season.value,
        "start": record.period.start.isoformat(),
        "end": record.period.end.isoformat(),
        "status": record.status.value,
        "deposit_cents": record.deposit.cents,
    }
