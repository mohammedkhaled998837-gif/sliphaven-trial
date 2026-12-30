"""One owner on one screen: boats, contracts, what is owed and what is held."""

from __future__ import annotations

import sqlite3

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.owner_view import build_owner_view
from tests import factories
from tests.scenarios import yard_with_a_contract


@pytest.fixture()
def owner_with_contract(connection: sqlite3.Connection, clock: FixedClock):
    """A yard with one boat booked onto its berth, ready for the screen."""
    return yard_with_a_contract(connection, clock)


def test_the_screen_names_the_boat_and_the_running_contract(owner_with_contract):
    connection, clock, ids = owner_with_contract
    view = build_owner_view(connection, clock, ids["owner"].id)
    assert [vessel.registration for vessel in view.vessels] == [ids["vessel"].registration]
    assert [contract.id for contract in view.contracts] == [ids["contract"].id]


def test_nothing_is_owed_until_an_invoice_goes_out(owner_with_contract):
    connection, clock, ids = owner_with_contract
    view = build_owner_view(connection, clock, ids["owner"].id)
    assert view.outstanding.is_zero
    assert view.open_invoices == 0
    assert view.deposit_held.is_zero


def test_an_owner_with_no_contract_still_has_a_screen(connection, clock):
    stack = factories.make_yard(connection, clock)
    view = build_owner_view(connection, clock, stack["owner"].id)
    assert view.contracts == ()
    assert view.outstanding.is_zero
