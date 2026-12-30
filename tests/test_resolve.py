"""What an operator types turned into the record it means.

An operator knows an owner by name and a berth by its code; the store keys both
by id. A wrong reference used to reach the database as a foreign-key failure,
which names neither the record nor the field, so each resolver answers with the
kind of record and what was asked for.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.errors import NotFoundError
from sliphaven.periods import DateRange
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.invoices import InvoiceRepository
from tests import factories


def test_an_owner_is_found_by_id_and_by_name(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    owner = factories.make_owner(connection, clock, name="A. Fisher")
    assert resolve.owner(connection, clock, owner.id) == owner
    assert resolve.owner(connection, clock, "A. Fisher") == owner
    assert resolve.owner(connection, clock, "a. fisher") == owner


def test_a_vessel_is_found_by_registration(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    owner = factories.make_owner(connection, clock)
    vessel = factories.make_vessel(connection, clock, owner, registration="US-1234")
    assert resolve.vessel(connection, clock, "US-1234") == vessel


def test_a_berth_is_found_by_code(connection: sqlite3.Connection, clock: FixedClock) -> None:
    dock = factories.make_dock(connection, clock, factories.make_marina(connection, clock))
    berth = factories.make_berth(connection, clock, dock, code="A1")
    assert resolve.berth(connection, clock, "A1") == berth


def test_a_tariff_is_found_by_code(connection: sqlite3.Connection, clock: FixedClock) -> None:
    plan = factories.make_plan(connection, clock, code="MED-MONTH")
    assert resolve.rate_plan(connection, clock, "MED-MONTH") == plan


def test_an_invoice_is_found_by_number(connection: sqlite3.Connection, clock: FixedClock) -> None:
    invoice = InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id="ctr_1",
        period=DateRange(date(2026, 5, 1), date(2026, 6, 1)),
        lines=[factories.charge_line()],
        issue=True,
        actor="ops",
    )
    assert resolve.invoice(connection, clock, invoice.number) == invoice
    assert resolve.invoice(connection, clock, invoice.id) == invoice


@pytest.mark.parametrize(
    ("resolver", "reference", "expected"),
    [
        (resolve.owner, "own_NOPE", "no owner with that id or name"),
        (resolve.vessel, "ZZ-9", "no vessel with that id or registration"),
        (resolve.berth, "Z9", "no berth with that id or code"),
        (resolve.rate_plan, "NOPE", "no rate plan with that id or code"),
        (resolve.invoice, "INV-9999", "no invoice with that id or number"),
    ],
)
def test_an_unknown_reference_names_the_kind_and_the_value(
    connection: sqlite3.Connection, clock: FixedClock, resolver, reference, expected
) -> None:
    with pytest.raises(NotFoundError, match=expected) as caught:
        resolver(connection, clock, reference)
    assert reference in str(caught.value.details.values())
