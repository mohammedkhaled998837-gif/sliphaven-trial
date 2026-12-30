"""Renewing a contract when the marina asks for the boat's papers first."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.renewal import renew_contract
from sliphaven.errors import RuleViolation
from sliphaven.periods import DateRange
from sliphaven.spec.enums import DocumentKind, RateUnit, Season
from sliphaven.store.repositories.settings import REQUIRE_INSURANCE_TO_RENEW, SettingsRepository
from sliphaven.store.repositories.vessel_documents import VesselDocumentRepository
from tests import factories


@pytest.fixture()
def contract(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(
        connection, clock, plan_code="MED-SUMMER-MONTH", plan_unit=RateUnit.MONTH
    )
    record = factories.make_yard_contract(
        connection, clock, stack, period=DateRange(date(2026, 5, 1), date(2026, 11, 1))
    )
    factories.make_plan(
        connection,
        clock,
        code="MED-WINTER-MONTH",
        season=Season.WINTER,
        unit=RateUnit.MONTH,
        amount="900.00",
        effective_from=date(2026, 1, 1),
    )
    return connection, clock, {**stack, "contract": record}


def turn_on(connection: sqlite3.Connection, clock: FixedClock, marina_id: str) -> None:
    SettingsRepository(connection, clock).set_int(
        marina_id, REQUIRE_INSURANCE_TO_RENEW, 1, actor="ops"
    )


def test_the_rule_is_off_until_the_marina_asks_for_it(contract):
    connection, clock, ids = contract
    renewed = renew_contract(connection, clock, ids["contract"].id, actor="ops")
    assert renewed.season.value == "winter"


def test_an_expired_insurance_stops_the_renewal(contract):
    connection, clock, ids = contract
    turn_on(connection, clock, ids["marina"].id)
    VesselDocumentRepository(connection, clock).record(
        vessel_id=ids["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2026, 9, 1),
        actor="ops",
    )
    with pytest.raises(RuleViolation) as caught:
        renew_contract(connection, clock, ids["contract"].id, actor="ops")
    assert caught.value.details["insurance"] == "2026-09-01"


def test_an_insurance_that_covers_the_next_season_lets_it_through(contract):
    connection, clock, ids = contract
    turn_on(connection, clock, ids["marina"].id)
    VesselDocumentRepository(connection, clock).record(
        vessel_id=ids["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2027, 11, 1),
        actor="ops",
    )
    renewed = renew_contract(connection, clock, ids["contract"].id, actor="ops")
    assert renewed.period.start >= ids["contract"].period.end


def test_the_office_can_still_take_the_boat_and_say_why(contract):
    connection, clock, ids = contract
    turn_on(connection, clock, ids["marina"].id)
    renewed = renew_contract(
        connection, clock, ids["contract"].id, actor="ops", force_reason="Owner sent the policy"
    )
    assert renewed.season.value == "winter"
    row = connection.execute(
        "SELECT detail FROM audit_events WHERE action = 'contract.renew_forced'"
    ).fetchone()
    assert "Owner sent the policy" in row["detail"]


def test_no_paper_at_all_is_the_same_refusal(contract):
    connection, clock, ids = contract
    turn_on(connection, clock, ids["marina"].id)
    with pytest.raises(RuleViolation) as caught:
        renew_contract(connection, clock, ids["contract"].id, actor="ops")
    assert caught.value.details["insurance"] == "none on file"


def test_the_marina_screen_shows_every_rule_and_its_value(tmp_path) -> None:
    from pathlib import Path

    from tests.cli_runner import invoke_ok, ok
    from tests.cli_yard import build_yard

    db = build_yard(Path(tmp_path) / "marina.db")["db"]
    shown = invoke_ok(["marina", "show"], db=db)
    assert shown["settings"][REQUIRE_INSURANCE_TO_RENEW] == "0"
    ok(["marina", "set", REQUIRE_INSURANCE_TO_RENEW, "1"], db=db)
    after = invoke_ok(["marina", "show"], db=db)
    assert after["settings"][REQUIRE_INSURANCE_TO_RENEW] == "1"
    assert after["settings"]["grace_days"] == "0"
