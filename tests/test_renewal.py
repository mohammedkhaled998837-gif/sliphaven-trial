"""Renewing a contract into the next season."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.renewal import next_season, renew_contract
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.enums import ContractStatus, RateUnit, Season
from sliphaven.store.repositories.contracts import ContractRepository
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


def summer_contract(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> object:
    """An active summer contract on the fixture's berth."""
    return factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],
        plan=yard["summer"],  # type: ignore[arg-type]
    )


def test_the_season_after_a_summer_contract_is_the_winter(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = summer_contract(connection, clock, yard)
    season, window = next_season(contract.period)
    assert season is Season.WINTER
    assert window == DateRange(date(2026, 11, 1), date(2027, 5, 1))


def test_a_renewal_needs_a_tariff_for_the_next_season(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = summer_contract(connection, clock, yard)
    with pytest.raises(ValidationError):
        renew_contract(connection, clock, contract.id, actor="ops")


def test_a_renewal_creates_a_draft_for_the_next_season(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = summer_contract(connection, clock, yard)
    factories.make_plan(
        connection,
        clock,
        code="MED-WINTER-MONTH",
        season=Season.WINTER,
        unit=RateUnit.MONTH,
        amount="900.00",
        effective_from=date(2026, 1, 1),
    )
    renewed = renew_contract(connection, clock, contract.id, actor="ops")
    assert renewed.status is ContractStatus.DRAFT
    assert renewed.season is Season.WINTER
    assert renewed.period == DateRange(date(2026, 11, 1), date(2027, 5, 1))
    assert renewed.berth_id == contract.berth_id
    assert renewed.owner_id == contract.owner_id
    assert ContractRepository(connection, clock).list_all(status=ContractStatus.DRAFT) == [renewed]


def test_a_second_renewal_for_the_same_season_is_refused(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = summer_contract(connection, clock, yard)
    factories.make_plan(
        connection,
        clock,
        code="MED-WINTER-MONTH",
        season=Season.WINTER,
        unit=RateUnit.MONTH,
        amount="900.00",
        effective_from=date(2026, 1, 1),
    )
    renew_contract(connection, clock, contract.id, actor="ops")
    with pytest.raises(ConflictError):
        renew_contract(connection, clock, contract.id, actor="ops")


def test_a_draft_has_nothing_to_renew(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],
        plan=yard["summer"],  # type: ignore[arg-type]
        status=ContractStatus.DRAFT,
    )
    with pytest.raises(RuleViolation):
        renew_contract(connection, clock, contract.id, actor="ops")


def test_a_quote_says_what_the_season_would_cost(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.renewal import months_in, quote_renewal
    from sliphaven.money import Money

    contract = summer_contract(connection, clock, yard)
    factories.make_plan(
        connection,
        clock,
        code="MED-WINTER-MONTH",
        season=Season.WINTER,
        unit=RateUnit.MONTH,
        amount="900.00",
        effective_from=date(2026, 1, 1),
    )
    quote = quote_renewal(connection, clock, contract.id)
    assert quote.season is Season.WINTER
    assert quote.months == 6
    assert months_in(quote.window) == 6
    assert quote.monthly == Money.parse("900.00")
    assert quote.total == Money.parse("5400.00")
    assert quote.deposit == contract.deposit
    assert quote.clear


def test_a_quote_names_what_would_stop_the_renewal(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.renewal import quote_renewal

    contract = summer_contract(connection, clock, yard)
    quote = quote_renewal(connection, clock, contract.id)
    assert not quote.clear
    assert quote.plan is None
    assert quote.total.is_zero
    assert any("no monthly tariff" in reason for reason in quote.blockers)


def test_a_quote_writes_nothing(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.renewal import quote_renewal

    contract = summer_contract(connection, clock, yard)
    factories.make_plan(
        connection,
        clock,
        code="MED-WINTER-MONTH",
        season=Season.WINTER,
        unit=RateUnit.MONTH,
        amount="900.00",
        effective_from=date(2026, 1, 1),
    )
    quote_renewal(connection, clock, contract.id)
    repository = ContractRepository(connection, clock)
    assert repository.list_all(status=ContractStatus.DRAFT) == []
    assert repository.get(contract.id).status is ContractStatus.ACTIVE


def test_the_renew_command_quotes_and_drafts_nothing(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    contract = invoke_json(["contract", "list"], db=db)[1]["contracts"][0]
    payload = invoke_json(["contract", "renew", str(contract["id"]), "--quote"], db=db)[1]
    assert payload["contract"] == contract["id"]
    assert payload["months"] >= 1
    assert isinstance(payload["blockers"], list)
    assert payload["total_cents"] >= 0
    drafts = invoke_json(["contract", "list", "--status", "draft"], db=db)[1]["contracts"]
    assert drafts == []
