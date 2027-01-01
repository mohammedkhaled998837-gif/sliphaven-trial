"""The books: the trial balance, the cash position and the marina at a glance."""

from __future__ import annotations

from datetime import date, timedelta

import click

from sliphaven.cli.kit import (
    AppContext,
    field_table,
    listing,
    percent,
    period_from_options,
    period_options,
    table,
)
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.cash import build_cash_report
from sliphaven.domain.reports.occupancy import build_occupancy
from sliphaven.domain.reports.writeoffs import build_write_off_report, write_off_series
from sliphaven.money import Money
from sliphaven.periods import month_bounds, parse_month
from sliphaven.spec.enums import Account
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


@report.command("ledger")
@click.pass_obj
def ledger(context: AppContext) -> None:
    """The trial balance: debit minus credit per account."""
    balances = LedgerRepository(context.connection, context.clock).trial_balance()
    body = table(
        ["account", "net"],
        [[account, str(Money(value))] for account, value in balances.items()],
    )
    context.emit(
        {"trial_balance": balances, "balanced": sum(balances.values()) == 0},
        body,
    )


@report.command("summary")
@click.option("--month", default=None, help="Month for occupancy, as YYYY-MM.")
@click.pass_obj
def summary(context: AppContext, month: str | None) -> None:
    """One screen of the marina's state."""
    marina_record = MarinaRepository(context.connection, context.clock).require_first()
    period = (
        parse_month(month)
        if month
        else month_bounds(context.clock.today().year, context.clock.today().month)
    )
    berths = BerthRepository(context.connection, context.clock).list_all()
    contracts = ContractRepository(context.connection, context.clock).for_billing(period)
    open_stays = context.connection.execute(
        "SELECT id FROM occupied_stays WHERE status<>'planned' AND arrival_date<? "
        "AND service_end>=?",
        (period.end.isoformat(), period.end.isoformat()),
    ).fetchall()
    windows = OccupancyRepository(context.connection, context.clock).windows(period)
    occupancy_report = build_occupancy(berths, windows, period)
    through = period.end - timedelta(days=1)
    outstanding = Money(
        sum(
            row["outstanding"]
            for row in movements(
                context.connection, "SELECT outstanding FROM balances", through=through
            )
        )
    )
    balances = LedgerRepository(context.connection, context.clock).trial_balance(as_of=through)
    body = field_table(
        [
            ("marina", marina_record.name),
            ("berths", str(len(berths))),
            ("active contracts", str(len(contracts))),
            ("stays afloat", str(len(open_stays))),
            ("occupancy", percent(occupancy_report.utilisation)),
            ("outstanding", str(outstanding)),
            ("receivable", str(Money(balances.get(Account.RECEIVABLE.value, 0)))),
            ("deposits held", str(Money(-balances.get(Account.CUSTOMER_DEPOSITS.value, 0)))),
            ("late fees charged", str(Money(-balances.get(Account.LATE_FEE_REVENUE.value, 0)))),
        ]
    )
    context.emit(
        {
            "marina": marina_record.name,
            "berths": len(berths),
            "active_contracts": len(contracts),
            "stays_afloat": len(open_stays),
            "occupancy": str(occupancy_report.utilisation),
            "outstanding_cents": outstanding.cents,
            "deposits_held_cents": -balances.get(Account.CUSTOMER_DEPOSITS.value, 0),
            "late_fees_charged_cents": -balances.get(Account.LATE_FEE_REVENUE.value, 0),
            "trial_balance": balances,
        },
        body,
    )


@report.command("cash")
@period_options
@click.pass_obj
def cash(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """What moved through the bank, and where the money started."""
    period = period_from_options(month, start, end)
    report = build_cash_report(context.connection, period)
    body = field_table(
        [
            ("opening", str(report.opening)),
            ("taken", str(report.taken)),
            ("spent", str(report.spent)),
            ("movement", str(report.movement)),
            ("closing", str(report.closing)),
            ("held for owners", str(report.held_for_owners)),
            ("the marina's own", str(report.own_money)),
            ("still owed to us", str(report.receivable)),
        ]
    )
    context.emit(
        {
            "period": str(period),
            "opening_cents": report.opening.cents,
            "taken_cents": report.taken.cents,
            "spent_cents": report.spent.cents,
            "movement_cents": report.movement.cents,
            "closing_cents": report.closing.cents,
            "held_for_owners_cents": report.held_for_owners.cents,
            "own_money_cents": report.own_money.cents,
            "receivable_cents": report.receivable.cents,
        },
        body,
    )


@report.command("write-offs")
@period_options
@click.pass_obj
def write_offs(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Money the marina gave up on, with the reason behind each decision."""
    period = period_from_options(month, start, end)
    report = build_write_off_report(context.connection, period)
    body = listing(
        ["written", "invoice", "owner", "amount", "reason", "still given up"],
        [
            [
                row.written_on.isoformat(),
                row.invoice_number,
                row.owner_name,
                str(row.amount),
                row.reason,
                "reversed" if row.reversed_on else str(row.amount),
            ]
            for row in report.rows
        ],
        "nothing was written off in that period",
        footer=(
            f"{report.count} write-off(s), {report.total} given up, "
            f"{report.standing} still given up, {len(report.reversed)} taken back"
        ),
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "count": report.count,
            "total_cents": report.total.cents,
            "standing_cents": report.standing.cents,
            "reversed_count": len(report.reversed),
            "by_owner": {name: amount.cents for name, amount in report.by_owner().items()},
            "write_offs": [
                {
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "amount_cents": row.amount.cents,
                    "reason": row.reason,
                    "written_on": row.written_on.isoformat(),
                    "reversed_on": row.reversed_on.isoformat() if row.reversed_on else None,
                    "reverse_reason": row.reverse_reason,
                }
                for row in report.rows
            ],
        },
        body,
    )


@report.command("write-off-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def write_off_trend(context: AppContext, months: int) -> None:
    """Bad debt given up each month, and what was still given up at each month end."""
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = write_off_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    body = table(
        ["month", "given up", "still given up"],
        [[label, str(given), str(standing)] for label, given, standing in series],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "given_up_cents": given.cents,
                    "standing_cents": standing.cents,
                }
                for label, given, standing in series
            ]
        },
        body,
    )
