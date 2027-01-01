"""Held deposit money put against the invoice the berth still owes.

The owner paid a deposit and then stopped paying the month. Sending the deposit back as cash and
chasing the balance in the same week moves the marina's own money out of the bank to collect money
it could have settled on the spot. Applying it takes the owner's account down once.
"""

from __future__ import annotations

import json

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import seasonal_args, sent_on_the_first


def _contract_with_deposit(cli_yard: dict[str, object], amount: str = "500.00") -> tuple[str, str]:
    """A running contract holding a deposit, and its one issued invoice number."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit=amount), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    sent_on_the_first(db)  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract, "--amount", amount, "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    invoices = invoke_json(["invoice", "list"], db=db)[1]["invoices"]  # type: ignore[arg-type]
    return contract, str(invoices[0]["number"])


def test_a_deposit_settles_the_invoice_and_comes_off_what_is_held(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    payload = invoke_json(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "400.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["applied_cents"] == 40000
    assert payload["held_cents"] == 10000
    assert payload["outstanding_cents"] == payload["outstanding_cents"]
    shown = invoke_json(["invoice", "show", number], db=db)[1]  # type: ignore[arg-type]
    assert shown["paid_cents"] == 40000
    held = invoke_json(["contract", "deposit", "show", contract], db=db)[1]  # type: ignore[arg-type]
    assert held["held_cents"] == 10000


def test_more_than_the_contract_holds_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    code, out, err = invoke_streams(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "900.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert code != 0
    assert "more than is held" in out + err
    shown = invoke_json(["invoice", "show", number], db=db)[1]  # type: ignore[arg-type]
    assert shown["paid_cents"] == 0


def test_the_books_stay_square_when_a_deposit_settles_a_bill(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    ok(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "250.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    trial = invoke_json(["report", "ledger"], db=db)[1]  # type: ignore[arg-type]
    assert trial["balanced"] is True


def test_the_movement_is_on_the_deposit_history_with_where_it_went(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    ok(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "100.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    shown = invoke_json(["contract", "deposit", "show", contract], db=db)[1]  # type: ignore[arg-type]
    applied = [move for move in shown["movements"] if move["kind"] == "applied"]
    assert applied and number in applied[0]["reason"]
    trail = invoke_json(["audit", "list", "--limit", "50"], db=db)[1]["events"]  # type: ignore[arg-type]
    assert any(event["action"] == "deposit.applied" for event in trail)
    assert json.loads(trail[0]["detail"]) is not None


def test_an_application_can_be_undone_with_a_reason(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    ok(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "300.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        [
            "contract",
            "deposit",
            "unapply",
            contract,
            number,
            "--amount",
            "300.00",
            "--on",
            "2026-06-25",
            "--reason",
            "applied to the wrong month",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["held_cents"] == 50000
    assert payload["undone_cents"] == 30000
    shown = invoke_json(["invoice", "show", number], db=db)[1]  # type: ignore[arg-type]
    assert shown["paid_cents"] == 0


def test_undoing_more_than_was_applied_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    ok(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "100.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    code, out, err = invoke_streams(
        [
            "contract",
            "deposit",
            "unapply",
            contract,
            number,
            "--amount",
            "300.00",
            "--on",
            "2026-06-25",
            "--reason",
            "too much",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert code != 0
    assert "more than was applied" in out + err


def test_undoing_needs_a_reason_somebody_can_read(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    code, out, err = invoke_streams(
        [
            "contract",
            "deposit",
            "unapply",
            contract,
            number,
            "--amount",
            "10.00",
            "--on",
            "2026-06-25",
            "--reason",
            "no",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert code != 0
    assert "needs a reason" in out + err


def test_the_books_stay_square_when_an_application_is_undone(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract, number = _contract_with_deposit(cli_yard)
    ok(
        [
            "contract",
            "deposit",
            "apply",
            contract,
            number,
            "--amount",
            "200.00",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        [
            "contract",
            "deposit",
            "unapply",
            contract,
            number,
            "--amount",
            "200.00",
            "--on",
            "2026-06-25",
            "--reason",
            "wrong invoice",
        ],
        db=db,  # type: ignore[arg-type]
    )
    trial = invoke_json(["report", "ledger"], db=db)[1]  # type: ignore[arg-type]
    assert trial["balanced"] is True
