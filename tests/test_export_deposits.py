"""The deposit movements as a sheet: what came in, what went back, what was kept."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args


def _contract_with_deposit(cli_yard: dict[str, object]) -> str:
    """A contract holding a deposit, so the sheet has something to write."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit="500.00"), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    return contract


def test_the_sheet_carries_each_movement_with_its_owner(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    contract = _contract_with_deposit(cli_yard)
    destination = str(tmp_path / "deposits.csv")
    payload = invoke_json(
        ["export", "deposits", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["movements"] == 1
    assert payload["taken_cents"] == 50000
    written = Path(destination).read_text()
    assert "A. Fisher" in written
    assert contract in written
    assert "received" in written


def test_a_refund_is_on_the_sheet_beside_the_money_it_returns(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    contract = _contract_with_deposit(cli_yard)
    ok(
        ["contract", "deposit", "refund", contract, "--amount", "500.00", "--on", "2026-06-30"],
        db=db,  # type: ignore[arg-type]
    )
    destination = str(tmp_path / "deposits.csv")
    payload = invoke_json(["export", "deposits", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["movements"] == 2
    assert "refunded" in Path(destination).read_text()
