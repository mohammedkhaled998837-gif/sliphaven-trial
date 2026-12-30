"""Which contracts end soon, and which have no renewal drafted yet."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.renewal import renew_contract
from sliphaven.domain.reports.renewals import expiring_contracts
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import RateUnit, Season
from tests import factories

TODAY = date(2026, 8, 1)


@pytest.fixture()
def ending_soon(connection: sqlite3.Connection, clock: FixedClock):
    """A contract that ends inside the next thirty days."""
    stack = factories.make_monthly_yard(connection, clock)
    summer = stack["plan"]
    winter = factories.make_plan(
        connection,
        clock,
        code="MED-WINTER",
        unit=RateUnit.MONTH,
        amount="900.00",
        season=Season.WINTER,
    )
    contract = factories.make_contract(
        connection,
        clock,
        owner=stack["owner"],
        vessel=stack["vessel"],
        berth=stack["berth"],
        plan=summer,
        period=DateRange(date(2026, 5, 1), date(2026, 8, 20)),
    )
    return connection, clock, contract, winter


def test_a_contract_ending_inside_the_window_is_listed(ending_soon):
    connection, _, contract, _ = ending_soon
    rows = expiring_contracts(connection, today=TODAY, days=30)
    assert [row.contract_id for row in rows] == [contract.id]
    assert rows[0].days_left == 19
    assert rows[0].renewal_drafted is False


def test_a_contract_ending_later_is_left_out(ending_soon):
    connection, _, _, _ = ending_soon
    assert expiring_contracts(connection, today=TODAY, days=5) == []


def test_the_row_reports_the_deposit_and_what_is_owed(ending_soon):
    connection, clock, _, _ = ending_soon
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    rows = expiring_contracts(connection, today=TODAY, days=30)
    assert rows[0].outstanding == Money.parse("1240.00")
    assert rows[0].deposit_held.is_zero


def test_a_drafted_renewal_shows_on_the_row(ending_soon):
    connection, clock, contract, winter = ending_soon
    renew_contract(connection, clock, contract.id, actor="ops", plan_code=winter.code)
    rows = expiring_contracts(connection, today=TODAY, days=30)
    assert rows[0].renewal_drafted is True


def test_the_renewals_list_says_what_renewal_is_worth(ending_soon) -> None:
    """A berth that billed last season is what the phone calls are defending."""
    from sliphaven.domain.reports.renewals import revenue_at_risk

    connection, clock, contract, _winter = ending_soon
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 6, 1), date(2026, 7, 1)), actor="ops"
    )
    rows = expiring_contracts(connection, today=TODAY, days=60)
    assert rows
    assert rows[0].billed_last_season.cents > 0
    assert revenue_at_risk(rows) == Money.sum(row.billed_last_season for row in rows)
    assert contract
