"""A payment the marina never really had: a bounced cheque, a chargeback, a figure keyed twice.

The correction is not a deletion. The payment stays with the day and the reason beside it, the
invoice owes the money again and the cash book loses it in the same write, so the desk can answer
both what was banked and why it moved.
"""

from __future__ import annotations

import pytest

from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import billed_contract


def _paid(cli_yard: dict[str, object]) -> tuple[str, str, str]:
    """One billed month, paid in full; returns the invoice number, its payment id and the amount."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]  # type: ignore[arg-type]
    number = str(invoice["number"])
    owed = int(invoice["outstanding_cents"])
    ok(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            f"{owed / 100:.2f}",
            "--method",
            "cheque",
            "--on",
            "2026-05-04",
            "--reference",
            "CHQ-118",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payment = invoke_json(["payment", "list", "--invoice", number], db=db)[1]["payments"][0]  # type: ignore[arg-type]
    return number, str(payment["id"]), f"{owed / 100:.2f}"


def test_a_reversed_payment_puts_the_money_back_on_the_invoice(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    number, payment_id, amount = _paid(cli_yard)
    payload = invoke_json(
        [
            "payment",
            "reverse",
            payment_id,
            "--reason",
            "the cheque bounced",
            "--on",
            "2026-05-09",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["invoice"] == number
    assert payload["amount_cents"] == round(float(amount) * 100)
    assert payload["reopened"] is True
    assert payload["outstanding_cents"] > 0
    after = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]  # type: ignore[arg-type]
    assert after["outstanding_cents"] == payload["outstanding_cents"]


def test_the_payment_row_keeps_its_day_and_reason(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _number, payment_id, _amount = _paid(cli_yard)
    ok(
        ["payment", "reverse", payment_id, "--reason", "keyed twice", "--on", "2026-05-09"],
        db=db,  # type: ignore[arg-type]
    )
    payment = invoke_json(["payment", "list", "--invoice", _number], db=db)[1]["payments"][0]
    assert payment["reversed_on"] == "2026-05-09"
    assert payment["reverse_reason"] == "keyed twice"


def test_a_reversal_needs_a_reason_a_person_can_act_on(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _number, payment_id, _amount = _paid(cli_yard)
    status, _out, errors = invoke_streams(
        ["payment", "reverse", payment_id, "--reason", "no"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "reason" in errors


def test_the_same_payment_cannot_be_taken_back_twice(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _number, payment_id, _amount = _paid(cli_yard)
    ok(
        ["payment", "reverse", payment_id, "--reason", "the cheque bounced"],
        db=db,  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        ["payment", "reverse", payment_id, "--reason", "the cheque bounced"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "state.conflict" in errors
    assert "already been reversed" in errors


def test_money_already_handed_back_blocks_a_reversal(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    number, payment_id, amount = _paid(cli_yard)
    ok(
        [
            "payment",
            "refund",
            "--invoice",
            number,
            "--amount",
            amount,
            "--method",
            "transfer",
            "--reason",
            "owner overpaid",
        ],
        db=db,  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        ["payment", "reverse", payment_id, "--reason", "the cheque bounced"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "rule.rejected" in errors
    assert "already went back" in errors


def test_a_reversal_cannot_be_dated_in_the_future(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _number, payment_id, _amount = _paid(cli_yard)
    status, _out, errors = invoke_streams(
        ["payment", "reverse", payment_id, "--reason", "the cheque bounced", "--on", "2030-01-01"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "after today" in errors


@pytest.mark.parametrize("actor", ["", "  "])
def test_a_reversal_names_who_made_it(cli_yard: dict[str, object], actor: str) -> None:
    db = cli_yard["db"]
    _number, payment_id, _amount = _paid(cli_yard)
    status, _out, errors = invoke_streams(
        ["payment", "reverse", payment_id, "--reason", "the cheque bounced"],
        db=db,  # type: ignore[arg-type]
        actor=actor,
    )
    assert status == 2
    assert "actor" in errors


def test_a_returned_batch_takes_back_every_payment_on_the_reference(
    cli_yard: dict[str, object],
) -> None:
    """A bank hands back a whole deposit slip, so the office reverses it as one event."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]  # type: ignore[arg-type]
    number = str(invoice["number"])
    half = f"{int(invoice['outstanding_cents']) / 200:.2f}"
    for day in ("2026-05-04", "2026-05-05"):
        ok(
            [
                "payment",
                "record",
                "--invoice",
                number,
                "--amount",
                half,
                "--method",
                "cheque",
                "--on",
                day,
                "--reference",
                "BATCH-77",
            ],
            db=db,  # type: ignore[arg-type]
        )
    payload = invoke_json(
        [
            "payment",
            "reverse-batch",
            "--reference",
            "BATCH-77",
            "--reason",
            "the bank returned the slip",
            "--on",
            "2026-05-10",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert payload["invoices"] == [number, number]
    assert payload["total_cents"] == 2 * round(float(half) * 100)
    again = invoke_streams(
        [
            "payment",
            "reverse-batch",
            "--reference",
            "BATCH-77",
            "--reason",
            "the bank returned the slip",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert again[0] == 1
    assert "no payment still stands" in again[2]
