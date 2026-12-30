"""Seasonal money against transient money, month by month.

A marina that lives on transients fills in the summer and one that lives on contracts does the
opposite, so the mix has to keep the two apart inside the same month and never invent a share from
nothing.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.moorage_mix import build_mix_report
from sliphaven.periods import DateRange, month_bounds
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    from sliphaven.spec.enums import RateUnit

    return factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )


def test_a_quiet_window_has_no_share(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_mix_report(connection, months=2, ending=MAY)
    assert [row.month for row in found.months] == ["2026-04", "2026-05"]
    assert found.seasonal.is_zero
    assert found.transient.is_zero
    assert found.transient_share == Decimal(0)


def test_a_seasonal_bill_lands_in_the_seasonal_side(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.invoicing.run import bill_contracts

    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    bill_contracts(connection, clock, period=MAY, actor="ops")
    found = build_mix_report(connection, months=1, ending=MAY)
    assert found.seasonal.cents > 0
    assert found.transient.is_zero
    assert found.transient_share == Decimal(0)


def test_a_transient_bill_lands_in_the_transient_side(
    connection: sqlite3.Connection, clock
) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.stay_close import close_stay
    from sliphaven.spec.enums import RateUnit, StayStatus
    from sliphaven.store.repositories.stays import StayRepository

    nightly = factories.make_yard(
        connection,
        clock,
        plan_code="MED-NIGHT",
        plan_unit=RateUnit.NIGHT,
        plan_amount="75.00",
    )
    stay = StayRepository(connection, clock).create(
        owner_id=nightly["owner"].id,  # type: ignore[attr-defined]
        vessel_id=nightly["vessel"].id,  # type: ignore[attr-defined]
        berth_id=nightly["berth"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        rate_plan_id=nightly["plan"].id,  # type: ignore[attr-defined]
        liveaboard=False,
        actor="ops",
    )
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    close_stay(
        connection,
        clock,
        marina_id=nightly["marina"].id,  # type: ignore[attr-defined]
        stay_id=stay.id,
        checked_out_on=date(2026, 5, 4),
        actor="ops",
    )
    found = build_mix_report(connection, months=1, ending=MAY)
    assert found.transient.cents > 0
    assert found.transient_share == Decimal("1.000")
    assert found.seasonal.is_zero


def test_the_command_reads_the_mix(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "moorage-mix", "--months", "2"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 2
    assert payload["seasonal_cents"] == sum(row["seasonal_cents"] for row in payload["months"])
    assert payload["transient_cents"] == sum(row["transient_cents"] for row in payload["months"])
