"""What the season's renewals are worth at the tariff in force.

`report renewals` says who to chase. This is the money behind the list: the same berths priced at
next season's tariff against what they billed, so a re-pricing decision is a number rather than an
opinion.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from sliphaven.domain.reports.renewals import renewal_value
from sliphaven.periods import DateRange
from sliphaven.spec.enums import RateUnit, Season
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    stack = factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )
    return {**stack, "summer": stack["plan"]}


def _ending_soon(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    days: int = 30,
) -> object:
    """A contract that ends inside the window the report looks at."""
    today = clock.today()
    return factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],
        plan=yard["summer"],  # type: ignore[arg-type]
        period=DateRange(today - timedelta(days=120), today + timedelta(days=days)),
    )


def test_a_contract_ending_soon_is_priced_at_next_seasons_tariff(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.invoicing.run import bill_contracts

    contract = _ending_soon(connection, clock, yard)
    today = clock.today()
    bill_contracts(
        connection,
        clock,
        period=DateRange(today - timedelta(days=120), today + timedelta(days=1)),
        actor="ops",
    )
    factories.make_plan(
        connection,
        clock,
        code="MED-WINTER-MONTH",
        season=Season.WINTER,
        unit=RateUnit.MONTH,
        amount="900.00",
        effective_from=date(today.year, 1, 1),
    )
    found = renewal_value(connection, clock, today=today, days=60)
    assert len(found.rows) == 1
    row = found.rows[0]
    assert row.contract_id == contract.id
    assert row.billed_last_season.cents > 0
    assert row.next_season.cents > 0
    assert row.difference == row.next_season - row.billed_last_season
    assert found.last_season == row.billed_last_season
    assert found.next_season == row.next_season


def test_a_contract_that_cannot_be_renewed_keeps_its_reasons(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _ending_soon(connection, clock, yard)
    found = renewal_value(connection, clock, today=clock.today(), days=60)
    assert len(found.rows) == 1
    assert found.rows[0].next_season.is_zero
    assert found.blocked == found.rows
    assert found.rows[0].blockers


def test_a_contract_outside_the_window_is_not_priced(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _ending_soon(connection, clock, yard, days=200)
    found = renewal_value(connection, clock, today=clock.today(), days=30)
    assert found.rows == ()
    assert found.last_season.is_zero


def test_the_command_prices_the_window(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "renewal-value", "--days", "365"], db=cli_yard["db"])[1]
    assert payload["days"] == 365
    assert payload["last_season_cents"] >= 0
    assert isinstance(payload["contracts"], list)
    for row in payload["contracts"]:
        assert row["difference_cents"] == row["next_season_cents"] - row["last_season_cents"]
