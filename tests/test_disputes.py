"""An invoice the owner says is wrong.

A dispute is not a void and not a write-off: the bill stands and the office looks
into it. What these tests hold is the consequence — no fee accrues and nobody is
chased — because a marina that charges a penalty for not paying a bill it is
already checking is a marina the owner stops trusting.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.disputes import dispute_invoice, lift_dispute
from sliphaven.domain.invoicing.late_fee import charge_late_fee, charge_overdue_late_fees
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reminders import reminders_due
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.repositories.invoices import InvoiceRepository
from tests.cli_runner import invoke_json, invoke_streams, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    return connection, clock, billed_owner


def _billed(connection: sqlite3.Connection, clock: FixedClock) -> str:
    return bill_contracts(connection, clock, period=MAY, actor="ops").created[0].invoice_id or ""


def _late_day(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str) -> date:
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    return issued + timedelta(days=11)


def test_a_dispute_needs_a_reason_somebody_can_act_on(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    with pytest.raises(ValidationError, match="reason"):
        dispute_invoice(
            connection, clock, invoice_id, reason="  no ", on=date(2026, 6, 1), actor="ops"
        )


def test_a_dispute_stops_the_clock_on_the_fee(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    dispute_invoice(connection, clock, invoice_id, reason="water charged twice", on=on, actor="ops")
    with pytest.raises(ConflictError, match="disputed"):
        charge_late_fee(
            connection, clock, invoice_id, on=on, grace_days=10, rate_bps=1200, actor="ops"
        )
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.total == Money.parse("1240.00")


def test_the_sweep_names_a_disputed_invoice_instead_of_charging_it(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    dispute_invoice(
        connection, clock, invoice_id, reason="meter reading looks wrong", on=on, actor="ops"
    )
    batch = charge_overdue_late_fees(
        connection, clock, on=on, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert batch.charged == ()
    assert batch.disputed == (InvoiceRepository(connection, clock).get(invoice_id).number,)


def test_nobody_is_chased_about_a_disputed_invoice(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    assert len(reminders_due(connection, clock, on=on)) == 1
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner is querying the power charge",
        on=on,
        actor="ops",
    )
    assert reminders_due(connection, clock, on=on) == ()


def test_lifting_the_dispute_puts_the_invoice_back(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner is querying the power charge",
        on=on,
        actor="ops",
    )
    lifted = lift_dispute(connection, clock, invoice_id, actor="ops")
    assert not lifted.invoice.disputed
    assert lifted.reason == "owner is querying the power charge"
    fee = charge_late_fee(
        connection, clock, invoice_id, on=on, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert fee.amount.cents > 0
    assert len(reminders_due(connection, clock, on=on)) == 1


def test_a_dispute_cannot_be_raised_twice_or_lifted_twice(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    with pytest.raises(ConflictError, match="not disputed"):
        lift_dispute(connection, clock, invoice_id, actor="ops")
    dispute_invoice(connection, clock, invoice_id, reason="water charged twice", on=on, actor="ops")
    with pytest.raises(ConflictError, match="already disputed"):
        dispute_invoice(connection, clock, invoice_id, reason="and again", on=on, actor="ops")


def test_a_draft_is_corrected_rather_than_disputed(yard) -> None:
    connection, clock, _ids = yard
    draft = InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id=str(_ids["contract"].id),  # type: ignore[union-attr]
        period=MAY,
        lines=[
            ChargeLine(
                kind=ChargeKind.BERTH,
                description="Berth, May",
                quantity_milli=1000,
                unit_amount=Money.parse("1240.00"),
            )
        ],
        issue=False,
        actor="ops",
    )
    with pytest.raises(RuleViolation, match="draft"):
        dispute_invoice(
            connection, clock, draft.id, reason="wrong month", on=date(2026, 5, 2), actor="ops"
        )


def test_the_command_raises_and_lifts_a_dispute(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    from tests.cli_yard import billed_contract

    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    body = ok(["invoice", "dispute", reference, "--reason", "power charge looks wrong"], db=db)
    assert "under dispute" in body
    shown = invoke_json(["invoice", "show", reference], db=db)[1]
    assert shown["dispute"]["reason"] == "power charge looks wrong"
    lifted = ok(["invoice", "resolve", reference], db=db)
    assert "no longer disputed" in lifted
    status, _, errors = invoke_streams(["invoice", "resolve", reference], db=db)
    assert status == 1
    assert "state.conflict" in errors


def test_answering_a_dispute_keeps_the_day_and_the_words(yard) -> None:
    """Lifting a dispute used to erase it; the record now says when and how it was answered."""
    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner is querying the power charge",
        on=on,
        actor="ops",
    )
    lifted = lift_dispute(
        connection,
        clock,
        invoice_id,
        actor="ops",
        resolution="meter was read twice, credited",
        on=on,
    )
    assert not lifted.invoice.disputed
    assert lifted.invoice.dispute_lifted_on == on
    assert lifted.invoice.dispute_resolution == "meter was read twice, credited"


def test_the_dispute_report_counts_what_is_still_open(yard) -> None:
    from sliphaven.domain.reports.disputes import build_dispute_report
    from sliphaven.periods import DateRange

    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner is querying the power charge",
        on=on,
        actor="ops",
    )
    found = build_dispute_report(connection, DateRange(on, on))
    assert len(found.open_now) == 1
    assert found.lifted == ()
    assert found.money_waiting.cents > 0
    lift_dispute(
        connection, clock, invoice_id, actor="ops", resolution="checked, all correct", on=on
    )
    answered = build_dispute_report(connection, DateRange(on, on))
    assert answered.open_now == ()
    assert len(answered.lifted) == 1
    assert answered.money_waiting.is_zero


def test_the_queries_can_be_read_by_owner_and_by_month(yard) -> None:
    """Who queries, how much of their money waits, and whether queries are piling up."""
    from sliphaven.domain.reports.disputes import (
        build_dispute_report,
        dispute_series,
        disputes_by_owner,
    )
    from sliphaven.periods import DateRange, month_bounds

    connection, clock, _ids = yard
    invoice_id = _billed(connection, clock)
    on = _late_day(connection, clock, invoice_id)
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner is querying the power charge",
        on=on,
        actor="ops",
    )
    found = build_dispute_report(connection, DateRange(on, on))
    by_owner = disputes_by_owner(found)
    assert len(by_owner) == 1
    assert by_owner[0][1] == 1
    assert by_owner[0][2] == found.money_waiting
    series = dispute_series(connection, months=3, ending=month_bounds(on.year, on.month))
    assert [label for label, *_rest in series] == sorted(label for label, *_rest in series)
    assert series[-1][1] == 1
    assert series[-1][3] == found.money_waiting
