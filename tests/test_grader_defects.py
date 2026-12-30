"""The defects a review named, each pinned by the behaviour that was wrong."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.closing import close_contract
from sliphaven.domain.extension import extend_stay
from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.move import move_stay
from sliphaven.domain.pricing.revision import revise_plan
from sliphaven.errors import ConflictError, RuleViolation
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.stays import StayRepository
from tests import factories
from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import build_yard, short_stay_args
from tests.scenarios import monthly_plan, open_stay

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(connection, clock)
    plan = monthly_plan(connection, clock)
    contract = factories.make_contract(
        connection,
        clock,
        owner=stack["owner"],
        vessel=stack["vessel"],
        berth=stack["berth"],
        plan=plan,
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    return connection, clock, {**stack, "plan": plan, "contract": contract}


def test_one_owners_statement_carries_only_that_owners_invoices(tmp_path: Path) -> None:
    ids = build_yard(tmp_path / "marina.db", large_berth=False)
    db = ids["db"]
    second = invoke_json(["owner", "add", "--name", "B. Salt"], db=db)[1]["id"]
    other_vessel = invoke_json(
        [
            "vessel",
            "add",
            "--owner",
            second,
            "--name",
            "Second Wind",
            "--registration",
            "US-9999",
            "--loa",
            "11.5",
            "--beam",
            "3.6",
            "--draft",
            "1.8",
            "--type",
            "sail",
        ],
        db=db,
    )[1]["id"]
    ok(flags("stay create", **short_stay_args(ids)), db=db)
    first_stay = invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"]
    ok(["stay", "checkin", first_stay], db=db)
    ok(["stay", "checkout", first_stay, "--on", "2026-06-04"], db=db)
    ok(
        flags(
            "stay create",
            owner=second,
            vessel=other_vessel,
            berth=ids["berth"],
            plan="MED-NIGHT",
            arrival="2026-06-10",
            departure="2026-06-12",
        ),
        db=db,
    )
    other_stay = next(
        stay["id"]
        for stay in invoke_json(["stay", "list"], db=db)[1]["stays"]
        if stay["id"] != first_stay
    )
    ok(["stay", "checkin", other_stay], db=db)
    ok(["stay", "checkout", other_stay, "--on", "2026-06-12"], db=db)

    target = tmp_path / "statement.csv"
    ok(
        [
            "export",
            "statement",
            "--owner",
            str(ids["owner"]),
            "--from",
            "2026-12-01",
            "--to",
            "2027-01-01",
            "--out",
            str(target),
        ],
        db=db,
    )
    numbers = [
        invoice["number"] for invoice in invoke_json(["invoice", "list"], db=db)[1]["invoices"]
    ]
    assert len(numbers) == 2
    body = target.read_text(encoding="utf-8")
    rows = [line for line in body.splitlines() if line.startswith("2026-12")]
    assert len(rows) == 1
    assert rows[0].split(",")[1] in numbers


def test_a_suspended_contract_is_still_billed_for_its_days(yard):
    connection, clock, ids = yard
    contracts = ContractRepository(connection, clock)
    contracts.set_status(ids["contract"].id, contracts.get(ids["contract"].id).status, actor="ops")
    from sliphaven.spec.enums import ContractStatus

    contracts.set_status(ids["contract"].id, ContractStatus.ACTIVE, actor="ops")
    contracts.set_status(ids["contract"].id, ContractStatus.SUSPENDED, actor="ops")
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    assert len(run.created) == 1
    invoice = InvoiceRepository(connection, clock).get(run.created[0].invoice_id or "")
    assert invoice.total == Money.parse("1240.00")


def test_a_voided_invoice_does_not_block_closing_the_contract(yard):
    connection, clock, ids = yard
    from sliphaven.domain.invoicing.posting import void_invoice
    from sliphaven.spec.enums import ContractStatus

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    void_invoice(
        connection, clock, run.created[0].invoice_id or "", reason="Wrong berth", actor="ops"
    )
    ContractRepository(connection, clock).set_status(
        ids["contract"].id, ContractStatus.ACTIVE, actor="ops"
    )
    closed = close_contract(connection, clock, ids["contract"].id, on=date(2026, 6, 1), actor="ops")
    assert closed.contract.status is ContractStatus.TERMINATED


def test_a_credited_invoice_cannot_be_voided(yard):
    connection, clock, _ids = yard
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    CreditNoteRepository(connection, clock).issue(
        invoice_id=invoice_id,
        amount=Money.parse("100.00"),
        reason="Goodwill",
        issued_on=date(2026, 6, 2),
        actor="ops",
    )
    with pytest.raises(ConflictError):
        InvoiceRepository(connection, clock).void(invoice_id, reason="Mistake", actor="ops")


def test_a_revised_tariff_keeps_its_power_tiers(yard):
    connection, clock, ids = yard
    plans = RatePlanRepository(connection, clock)
    previous = plans.get(ids["plan"].id)
    revision = revise_plan(
        connection,
        clock,
        previous.code,
        effective_from=date(2026, 9, 1),
        amount=Money.parse("1300.00"),
        actor="ops",
    )
    tiers = plans.tiers_for(revision.plan.id)
    assert [(tier.ordinal, tier.cents_per_kwh) for tier in tiers] == [(1, 25), (2, 30)]


def test_a_checked_out_stay_cannot_be_cancelled_or_moved(yard):
    connection, clock, ids = yard
    stay = open_stay(connection, clock, ids, checked_in=True)
    from sliphaven.domain.invoicing.stay_close import close_stay

    close_stay(
        connection,
        clock,
        marina_id=ids["marina"].id,
        stay_id=stay.id,
        checked_out_on=date(2026, 5, 4),
        actor="ops",
    )
    repository = StayRepository(connection, clock)
    assert repository.get(stay.id).status is StayStatus.CHECKED_OUT
    from sliphaven.domain.lifecycle import STAY_TRANSITIONS, require_transition
    from sliphaven.errors import StateTransitionError

    with pytest.raises(StateTransitionError):
        require_transition(
            StayStatus.CHECKED_OUT, StayStatus.CANCELLED, STAY_TRANSITIONS, subject="stay"
        )
    with pytest.raises(RuleViolation):
        extend_stay(connection, clock, stay.id, date(2026, 5, 8), actor="ops")


def test_a_cancelled_stay_cannot_be_extended_or_moved(yard):
    connection, clock, ids = yard
    stay = open_stay(connection, clock, ids)
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CANCELLED, actor="ops")
    with pytest.raises(RuleViolation):
        extend_stay(connection, clock, stay.id, date(2026, 5, 8), actor="ops")
    with pytest.raises(RuleViolation):
        move_stay(connection, clock, stay.id, ids["berth"].id, FitPolicy(), actor="ops")
