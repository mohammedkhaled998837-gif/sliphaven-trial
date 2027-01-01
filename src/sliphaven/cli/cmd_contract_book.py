"""The contract counter: renewals, sales, closing and the one-screen view."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli import cmd_contract_deposit  # noqa: F401  (registers the deposit commands)
from sliphaven.cli.cmd_contract import contract, contract_payload
from sliphaven.cli.kit import AppContext, DateParam, field_table, table
from sliphaven.domain.closing import close_contract
from sliphaven.domain.renewal import quote_renewal, renew_contract
from sliphaven.domain.transfer import transfer_contract
from sliphaven.spec.enums import ContractStatus
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.suspensions import SuspensionRepository


@contract.command("renew")
@click.argument("contract_id")
@click.option("--plan", "plan_code", default=None, help="Tariff for the new season.")
@click.option(
    "--force",
    "force_reason",
    default=None,
    help="Renew even though the boat's insurance does not cover the season, and say why.",
)
@click.option(
    "--quote",
    "quote_only",
    is_flag=True,
    help="Say what next season would cost and what would stop it, and draft nothing.",
)
@click.pass_obj
def renew(
    context: AppContext,
    contract_id: str,
    plan_code: str | None,
    force_reason: str | None,
    quote_only: bool,
) -> None:
    """Draft next season's contract for the same berth and vessel."""
    if quote_only:
        _quote(context, contract_id, plan_code)
        return
    record = renew_contract(
        context.connection,
        context.clock,
        contract_id,
        actor=context.require_actor(),
        plan_code=plan_code,
        force_reason=force_reason,
    )
    context.emit(
        contract_payload(record),
        f"contract {record.id} drafted for {record.season} {record.period}",
    )


def _quote(context: AppContext, contract_id: str, plan_code: str | None) -> None:
    """Print the renewal quote, and say plainly when something would stop it."""
    quote = quote_renewal(context.connection, context.clock, contract_id, plan_code=plan_code)
    body = field_table(
        [
            ("season", quote.season.value),
            ("covers", str(quote.window)),
            ("tariff", quote.plan.code if quote.plan is not None else "none in force"),
            ("monthly", str(quote.monthly)),
            ("months", str(quote.months)),
            ("season total", str(quote.total)),
            ("deposit carried", str(quote.deposit)),
            (
                "insurance",
                quote.insurance_expires_on.isoformat()
                if quote.insurance_expires_on is not None
                else "none on file",
            ),
            ("would be refused", "; ".join(quote.blockers) if quote.blockers else "no"),
        ]
    )
    context.emit(
        {
            "contract": quote.contract_id,
            "season": quote.season.value,
            "window": [quote.window.start.isoformat(), quote.window.end.isoformat()],
            "plan": quote.plan.code if quote.plan is not None else None,
            "monthly_cents": quote.monthly.cents,
            "months": quote.months,
            "total_cents": quote.total.cents,
            "deposit_cents": quote.deposit.cents,
            "insurance_expires_on": (
                quote.insurance_expires_on.isoformat()
                if quote.insurance_expires_on is not None
                else None
            ),
            "blockers": list(quote.blockers),
            "clear": quote.clear,
        },
        body,
    )


@contract.command("transfer")
@click.argument("contract_id")
@click.option("--owner", "owner_id", required=True, help="The owner taking the boat over.")
@click.pass_obj
def transfer(context: AppContext, contract_id: str, owner_id: str) -> None:
    """Hand a running contract and its vessel to a new owner."""
    record = transfer_contract(
        context.connection,
        context.clock,
        contract_id,
        owner_id,
        actor=context.require_actor(),
    )
    context.emit(contract_payload(record), f"contract {record.id} now belongs to {record.owner_id}")


@contract.command("close")
@click.argument("contract_id")
@click.option("--on", "on", required=True, type=DateParam())
@click.option(
    "--dry-run",
    "dry_run",
    is_flag=True,
    help="Say what closing would do without doing it.",
)
@click.pass_obj
def close(context: AppContext, contract_id: str, on: date, dry_run: bool) -> None:
    """Settle a contract: refund the deposit and end it in one step.

    The answer says what the berth's account came to, because the office is about to hand
    money back and should see the arithmetic it is signing off. ``--dry-run`` runs the same
    checks and reports the same figures without writing anything.
    """
    if not dry_run and on > context.clock.today():
        from sliphaven.errors import ValidationError

        raise ValidationError(
            "a contract cannot be settled after today. Use contract close with --dry-run"
        )
    closed = close_contract(
        context.connection,
        context.clock,
        contract_id,
        on=on,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    verb = "would close" if dry_run else "closed"
    context.emit(
        {
            "contract_id": closed.contract.id,
            "status": closed.contract.status.value,
            "dry_run": dry_run,
            "invoices": closed.invoices,
            "billed_cents": closed.billed.cents,
            "settled_cents": closed.settled.cents,
            "credited_cents": closed.credited.cents,
            "written_off_cents": closed.written_off.cents,
            "final_balance_cents": closed.final_balance.cents,
            "refunded_cents": closed.refunded.cents,
        },
        f"contract {closed.contract.id} {verb}; {closed.refunded} refunded, "
        f"{closed.billed} billed and {closed.final_balance} left owing",
    )


@contract.command("list")
@click.option("--status", type=click.Choice([s.value for s in ContractStatus]))
@click.pass_obj
def list_contracts(context: AppContext, status: str | None) -> None:
    """List contracts."""
    records = ContractRepository(context.connection, context.clock).list_all(
        status=ContractStatus.parse(status) if status else None
    )
    body = table(
        ["id", "season", "from", "to", "status", "deposit"],
        [
            [
                r.id,
                r.season.value,
                r.period.start.isoformat(),
                r.period.end.isoformat(),
                r.status.value,
                str(r.deposit),
            ]
            for r in records
        ],
    )
    context.emit({"contracts": [contract_payload(record) for record in records]}, body)


@contract.command("show")
@click.argument("contract_id")
@click.pass_obj
def show(context: AppContext, contract_id: str) -> None:
    """Show one contract with its suspension windows."""
    record = ContractRepository(context.connection, context.clock).get(contract_id)
    windows = SuspensionRepository(context.connection, context.clock).list_for_contract(contract_id)
    body = field_table(
        [
            ("id", record.id),
            ("status", record.status.value),
            ("season", record.season.value),
            ("from", record.period.start.isoformat()),
            ("to", record.period.end.isoformat()),
            ("deposit", str(record.deposit)),
        ]
        + [("suspended", f"{window.period} ({window.reason})") for window in windows]
    )
    payload = contract_payload(record)
    payload["suspensions"] = [
        {"period": str(window.period), "reason": window.reason} for window in windows
    ]
    context.emit(payload, body)
