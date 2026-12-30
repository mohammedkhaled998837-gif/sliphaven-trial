"""Raising a voided invoice again, with the lines it carried.

The office voids a month because the rate was wrong, then raises it again: the replacement keeps the
original's subject, period and lines at the amounts it charged, so nothing is quietly dropped and no
newer tariff creeps in.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import seasonal_args


def _issued_invoice(yard: dict[str, object], *, month: str = "2026-06") -> str:
    """One issued invoice for the season, and the number printed on it."""
    db = yard["db"]
    ok(flags("contract create", **seasonal_args(yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", month], db=db)  # type: ignore[arg-type]
    return str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]


def test_a_void_invoice_is_raised_again_with_the_same_lines(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    number = _issued_invoice(cli_yard)
    before = invoke_json(["invoice", "show", number], db=db)[1]  # type: ignore[arg-type]
    ok(["invoice", "void", number, "--reason", "the wrong boat was billed"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["invoice", "reissue", number, "--reason", "raised again on the right boat"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["replaces"] == number
    assert payload["lines"] == len(before["lines"])
    assert payload["difference_cents"] == 0
    assert payload["issued"] is True


def test_the_replacement_can_stay_a_draft_for_the_office_to_check(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    number = _issued_invoice(cli_yard)
    ok(["invoice", "void", number, "--reason", "wrong period"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["invoice", "reissue", number, "--reason", "wrong period", "--draft"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["status"] == "draft"
    assert payload["issued"] is False


def test_a_live_invoice_is_not_raised_again(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    number = _issued_invoice(cli_yard)
    status, _, error = invoke_streams(
        ["invoice", "reissue", number, "--reason", "trying it on"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "only a void invoice" in error


def test_a_reissue_needs_the_reason_the_first_one_went(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    number = _issued_invoice(cli_yard)
    ok(["invoice", "void", number, "--reason", "wrong period"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["invoice", "reissue", number, "--reason", "   "],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "reason" in error
