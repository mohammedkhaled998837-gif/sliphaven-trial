"""A deposit that follows the boat to another berth.

The marina still holds the money; only the contract changed. Recording it as a refund and a fresh
deposit would move cash twice through the bank and show the owner their money going out and back.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok


def _two_contracts(cli_yard: dict[str, object]) -> tuple[str, str]:
    """Two contracts for the same owner, the first holding part of its deposit."""
    db = cli_yard["db"]
    for start_day, end_day in (("2026-05-01", "2026-10-31"), ("2026-11-01", "2026-12-31")):
        ok(
            [
                "contract",
                "create",
                "--owner",
                str(cli_yard["owner"]),
                "--vessel",
                str(cli_yard["vessel"]),
                "--berth",
                str(cli_yard["berth"]),
                "--plan",
                "MED-NIGHT",
                "--start",
                start_day,
                "--end",
                end_day,
                "--deposit",
                "500.00",
            ],
            db=db,  # type: ignore[arg-type]
        )
    contracts = invoke_json(["contract", "list"], db=db)[1]["contracts"]  # type: ignore[arg-type]
    first = str(contracts[0]["id"])
    second = str(contracts[-1]["id"])
    ok(
        ["contract", "deposit", "take", first, "--amount", "400.00", "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    return first, second


def test_a_deposit_moves_between_two_contracts(cli_yard: dict[str, object]) -> None:
    first, second = _two_contracts(cli_yard)
    payload = invoke_json(
        [
            "contract",
            "deposit",
            "transfer",
            first,
            "--to",
            second,
            "--reason",
            "boat moved berth",
            "--on",
            "2026-05-20",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["from_held_cents"] == 0
    assert payload["to_held_cents"] == 40_000
    assert payload["amount_cents"] == 40_000


def test_more_than_the_first_contract_holds_is_refused(cli_yard: dict[str, object]) -> None:
    first, second = _two_contracts(cli_yard)
    status, _out, errors = invoke_streams(
        [
            "contract",
            "deposit",
            "transfer",
            first,
            "--to",
            second,
            "--amount",
            "900.00",
            "--reason",
            "boat moved berth",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "does not hold that much" in errors


def test_a_transfer_past_the_receiving_agreement_is_refused(cli_yard: dict[str, object]) -> None:
    first, second = _two_contracts(cli_yard)
    ok(
        ["contract", "deposit", "take", second, "--amount", "300.00", "--on", "2026-05-03"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        [
            "contract",
            "deposit",
            "transfer",
            first,
            "--to",
            second,
            "--reason",
            "boat moved berth",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "agreed deposit" in errors


def test_a_transfer_to_the_same_contract_is_refused(cli_yard: dict[str, object]) -> None:
    first, _second = _two_contracts(cli_yard)
    status, _out, errors = invoke_streams(
        ["contract", "deposit", "transfer", first, "--to", first, "--reason", "boat moved berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "contract that holds it" in errors
