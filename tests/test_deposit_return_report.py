"""Deposits still held on contracts that have ended.

A deposit is the owner's money, and a contract whose season has ended is a deposit that should
have gone back. Nobody notices one left behind, and the marina carries a stranger's money on.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args


def _ended_with_deposit(cli_yard: dict[str, object]) -> str:
    """A contract whose season has ended and nobody has closed it, with the deposit still held."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit="500.00"), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    return contract


def test_a_deposit_left_behind_is_listed_with_how_long(cli_yard: dict[str, object]) -> None:
    contract = _ended_with_deposit(cli_yard)
    payload = invoke_json(["report", "deposit-return", "--on", "2027-06-01"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    row = payload["deposits"][0]
    assert row["contract"] == contract
    assert row["held_cents"] == 50000
    assert row["days_held"] > 180
    assert payload["over_a_season"] == 1


def test_a_returned_deposit_comes_off_the_list(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract = _ended_with_deposit(cli_yard)
    ok(
        ["contract", "deposit", "refund", contract, "--amount", "500.00", "--on", "2026-11-02"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "deposit-return", "--on", "2027-06-01"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["held_cents"] == 0


def test_a_running_contract_is_not_on_the_list(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit="500.00"), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "deposit-return", "--on", "2026-07-01"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
