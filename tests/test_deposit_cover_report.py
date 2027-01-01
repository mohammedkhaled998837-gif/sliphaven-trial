"""Owners who are behind while the marina holds their deposit.

The deposit is the owner's money in the marina's account, and a contract behind on the rent is the
case it was taken for.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args, sent_on_the_first


def _contract_holding(cli_yard: dict[str, object], held: str = "500.00") -> tuple[str, str]:
    """A running contract with a deposit held and one month billed, and its invoice number."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit=held), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    sent_on_the_first(db)  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract, "--amount", held, "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    return contract, number


def test_an_account_behind_while_a_deposit_is_held_is_listed(cli_yard: dict[str, object]) -> None:
    _contract_holding(cli_yard)
    payload = invoke_json(["report", "deposit-cover"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    account = payload["accounts"][0]
    assert account["owner_name"] == "A. Fisher"
    assert account["held_cents"] == 50000
    assert account["owed_cents"] > 0
    assert account["covers_cents"] == min(50000, account["owed_cents"])


def test_a_contract_with_nothing_held_is_left_off(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    sent_on_the_first(db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "deposit-cover"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def test_the_shortfall_is_what_is_left_after_the_deposit(cli_yard: dict[str, object]) -> None:
    _contract_holding(cli_yard, held="500.00")
    payload = invoke_json(["report", "deposit-cover"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    account = payload["accounts"][0]
    assert account["shortfall_cents"] == account["owed_cents"] - account["covers_cents"]
    assert payload["covered_cents"] + payload["shortfall_cents"] == payload["owed_cents"]


def test_a_settled_invoice_leaves_nothing_to_cover(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _contract, number = _contract_holding(cli_yard)
    owed = invoke_json(["report", "deposit-cover"], db=db)[1]["accounts"][0]["owed_cents"]  # type: ignore[arg-type]
    ok(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            f"{owed / 100:.2f}",
            "--method",
            "transfer",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "deposit-cover"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
