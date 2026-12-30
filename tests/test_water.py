"""Metered water: litres in, money out, and the line it lands on."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.pricing.water import bill_water
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import Account, ChargeKind, ContractStatus, RateUnit, StayStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.water import WaterReadingRepository
from tests import factories
from tests.cli_runner import invoke_json, ok
from tests.cli_yard import build_yard, live_contract
from tests.scenarios import open_stay

MAY = month_bounds(2026, 5)


@pytest.mark.parametrize(
    ("litres", "cents", "expected"),
    [(0, 250, "0.00"), (1000, 250, "2.50"), (2000, 250, "5.00"), (333, 100, "0.33")],
)
def test_water_is_priced_by_the_cubic_metre(litres: int, cents: int, expected: str) -> None:
    assert bill_water(litres, cents) == Money.parse(expected)


def test_a_negative_reading_or_rate_is_refused() -> None:
    with pytest.raises(ValidationError):
        bill_water(-1, 250)
    with pytest.raises(ValidationError):
        bill_water(100, -250)


@pytest.fixture()
def metered(connection: sqlite3.Connection, clock: FixedClock):
    """A monthly contract whose tariff prices water at 2.50 a cubic metre."""
    stack = factories.make_yard(connection, clock)
    plan = factories.make_plan(
        connection,
        clock,
        code="MED-WATER-MONTH",
        unit=RateUnit.MONTH,
        amount="1240.00",
        water_cents_per_m3=250,
    )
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


def test_metered_water_lands_on_the_invoice_and_in_the_ledger(metered):
    connection, clock, ids = metered
    WaterReadingRepository(connection, clock).record(
        berth_id=ids["berth"].id,
        contract_id=ids["contract"].id,
        read_on=date(2026, 5, 31),
        litres=2000,
        actor="ops",
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice = InvoiceRepository(connection, clock).get(run.created[0].invoice_id or "")
    lines = InvoiceRepository(connection, clock).lines_for(invoice.id)
    water = [line for line in lines if line.kind is ChargeKind.WATER]
    assert len(water) == 1
    assert water[0].amount == Money.parse("5.00")
    assert water[0].quantity_milli == 2000
    assert invoice.total == Money.parse("1245.00")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.WATER_REVENUE) == Money.parse("-5.00")
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1245.00")
    assert sum(ledger.trial_balance().values()) == 0


def test_a_reading_that_was_already_taken_is_refused(metered):
    connection, clock, ids = metered
    repository = WaterReadingRepository(connection, clock)
    repository.record(
        berth_id=ids["berth"].id,
        contract_id=ids["contract"].id,
        read_on=date(2026, 5, 31),
        litres=10,
        actor="ops",
    )
    with pytest.raises(ConflictError):
        repository.record(
            berth_id=ids["berth"].id,
            contract_id=ids["contract"].id,
            read_on=date(2026, 5, 31),
            litres=20,
            actor="ops",
        )


def test_a_contract_with_no_water_reading_bills_no_water(metered):
    connection, clock, _ids = metered
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice = InvoiceRepository(connection, clock).get(run.created[0].invoice_id or "")
    kinds = {line.kind for line in InvoiceRepository(connection, clock).lines_for(invoice.id)}
    assert ChargeKind.WATER not in kinds
    assert invoice.total == Money.parse("1240.00")


def test_a_reading_reaches_the_parser(tmp_path) -> None:
    from pathlib import Path

    ids = build_yard(Path(tmp_path) / "marina.db")
    db = ids["db"]
    contract = live_contract(db, ids)
    ok(
        [
            "water",
            "record",
            "--berth",
            str(ids["berth"]),
            "--contract",
            contract,
            "--on",
            "2026-05-31",
            "--litres",
            "1500",
        ],
        db=db,
    )
    listed = invoke_json(["water", "list", "--contract", contract], db=db)[1]
    assert [reading["litres"] for reading in listed["readings"]] == [1500]


def test_a_stay_pays_for_what_its_meter_saw(connection: sqlite3.Connection, clock: FixedClock):
    from sliphaven.domain.invoicing.stay_close import close_stay
    from tests.scenarios import open_stay

    stack = factories.make_yard(connection, clock)
    plan = factories.make_plan(
        connection, clock, code="MED-WATER-NIGHT", water_cents_per_m3=250, amount="75.00"
    )
    stay = open_stay(
        connection,
        clock,
        {**stack, "plan": plan},
        period=DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        plan=plan,
        checked_in=True,
    )
    WaterReadingRepository(connection, clock).record(
        berth_id=stack["berth"].id,
        stay_id=stay.id,
        read_on=date(2026, 5, 3),
        litres=4000,
        actor="ops",
    )
    closed = close_stay(
        connection,
        clock,
        marina_id=stack["marina"].id,
        stay_id=stay.id,
        checked_out_on=date(2026, 5, 4),
        actor="ops",
    )
    lines = InvoiceRepository(connection, clock).lines_for(closed.invoice.id)
    water = [line for line in lines if line.kind is ChargeKind.WATER]
    assert len(water) == 1
    assert water[0].amount == Money.parse("10.00")
    assert "Metered water" in water[0].description
    assert closed.invoice.total == Money.parse("235.00")
    assert LedgerRepository(connection, clock).balance(Account.WATER_REVENUE) == Money.parse(
        "-10.00"
    )


def test_a_cancelled_stay_cannot_carry_a_reading(
    connection: sqlite3.Connection, clock: FixedClock, yard: dict[str, object]
) -> None:
    """A reading nobody can bill is money the office thinks it charged."""
    stay = open_stay(connection, clock, yard)
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CANCELLED, actor="ops")
    with pytest.raises(ValidationError, match="cancelled stay"):
        MeterRepository(connection, clock).record(
            berth_id=yard["berth"].id,  # type: ignore[attr-defined]
            read_on=date(2026, 6, 6),
            kwh_milli=10_000,
            stay_id=stay.id,
            actor="ops",
        )
    with pytest.raises(ValidationError, match="cancelled stay"):
        WaterReadingRepository(connection, clock).record(
            berth_id=yard["berth"].id,  # type: ignore[attr-defined]
            read_on=date(2026, 6, 6),
            litres=400,
            stay_id=stay.id,
            actor="ops",
        )


def test_a_draft_contract_cannot_carry_a_reading(
    connection: sqlite3.Connection, clock: FixedClock, yard: dict[str, object]
) -> None:
    contract = factories.make_yard_contract(connection, clock, yard, status=ContractStatus.DRAFT)
    with pytest.raises(ValidationError, match="draft contract"):
        MeterRepository(connection, clock).record(
            berth_id=contract.berth_id,
            read_on=date(2026, 6, 6),
            kwh_milli=10_000,
            contract_id=contract.id,
            actor="ops",
        )
