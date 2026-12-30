"""How the marina's own prices have moved.

A tariff changes every bill at once and the office usually makes that decision from memory. The
history has to keep the plans in the order they took effect, line each one up against the plan it
replaced, and never compare a monthly plan with a nightly one.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.tariffs import build_tariff_history
from sliphaven.money import Money
from sliphaven.spec.enums import RateUnit
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_a_single_plan_has_nothing_before_it(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_tariff_history(connection)
    assert len(found.rows) == 1
    row = found.rows[0]
    assert row.previous is None
    assert row.change.is_zero
    assert row.share == Decimal(0)
    assert found.rises == ()
    assert found.cuts == ()


def test_a_later_plan_is_measured_against_the_one_it_replaced(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import Season

    factories.make_plan(
        connection,
        clock,
        code="MED-NIGHT-2027",
        season=Season.SUMMER,
        unit=RateUnit.NIGHT,
        amount="90.00",
        effective_from=date(2027, 5, 1),
    )
    found = build_tariff_history(connection)
    later = next(row for row in found.rows if row.code == "MED-NIGHT-2027")
    assert later.previous == Money.parse("75.00")
    assert later.change == Money.parse("15.00")
    assert later.share == Decimal("0.200")
    assert later in found.rises


def test_a_cut_is_signed_and_kept_apart_from_a_rise(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import Season

    factories.make_plan(
        connection,
        clock,
        code="MED-NIGHT-CUT",
        season=Season.SUMMER,
        unit=RateUnit.NIGHT,
        amount="60.00",
        effective_from=date(2027, 5, 1),
    )
    found = build_tariff_history(connection)
    cut = next(row for row in found.rows if row.code == "MED-NIGHT-CUT")
    assert cut.change.cents < 0
    assert cut in found.cuts
    assert cut not in found.rises


def test_a_monthly_plan_is_never_compared_with_a_nightly_one(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import Season

    factories.make_plan(
        connection,
        clock,
        code="MED-SUMMER-MONTH",
        season=Season.SUMMER,
        unit=RateUnit.MONTH,
        amount="1240.00",
        effective_from=date(2026, 5, 1),
    )
    found = build_tariff_history(connection)
    monthly = next(row for row in found.rows if row.unit is RateUnit.MONTH)
    assert monthly.previous is None
    assert monthly.change.is_zero


def test_the_command_reads_the_history(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "tariffs"], db=cli_yard["db"])[1]
    assert payload["count"] == len(payload["tariffs"])
    for row in payload["tariffs"]:
        assert row["amount_cents"] > 0
        assert row["effective_from"]
