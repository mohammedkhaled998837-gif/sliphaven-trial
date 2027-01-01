"""Billing commands through the real entry point: the whole month in one run."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.cli_runner import (
    database_path,
    flags,
    invoke_json,
    invoke_ok,
    invoke_streams,
    ok,
    status_of,
)
from tests.cli_yard import build_yard, live_contract, sent_on_the_first, short_stay_args


@pytest.fixture()
def yard(tmp_path: Path) -> dict[str, object]:
    """A marina with a berth, an owner, a vessel and two tariffs."""
    return build_yard(tmp_path / "marina.db", large_berth=False)


def test_a_contract_is_drafted_activated_and_billed(yard: dict[str, object]) -> None:
    live_contract(database_path(yard), yard)
    contract = invoke_json(["contract", "list"], db=yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=yard)
    ok(
        flags(
            "meter record",
            berth=yard["berth"],
            contract=contract,
            on="2026-05-31",
            kwh="150",
        ),
        db=yard,
    )
    payload = invoke_ok(["invoice", "run", "--month", "2026-05"], db=yard)
    assert payload["total_cents"] == 128000
    assert payload["invoiced"][0]["number"] == "INV-2026-0001"
    again = invoke_ok(["invoice", "run", "--month", "2026-05"], db=yard)
    assert again["already_invoiced"][0]["number"] == "INV-2026-0001"
    assert again["new_cents"] == 0
    assert again["total_cents"] == 128000


def test_a_dry_run_reports_the_total_and_writes_nothing(yard: dict[str, object]) -> None:
    live_contract(database_path(yard), yard)
    contract = invoke_json(["contract", "list"], db=yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=yard)
    payload = invoke_ok(["invoice", "run", "--month", "2026-05", "--dry-run"], db=yard)
    assert payload["total_cents"] == 124000
    assert invoke_json(["invoice", "list"], db=yard)[1]["invoices"] == []


def test_a_stay_that_would_collide_is_refused_with_a_negative_answer(
    yard: dict[str, object],
) -> None:
    live_contract(database_path(yard), yard)
    contract = invoke_json(["contract", "list"], db=yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=yard)
    ok(flags("stay create", **short_stay_args(yard)), db=yard)
    stay = invoke_json(["stay", "list"], db=yard)[1]["stays"][0]["id"]
    status, payload = invoke_json(["stay", "checkin", stay], db=yard)
    assert status == 1
    assert payload["error"] == "rule.rejected"
    assert payload["details"]["berth"] == "A1"


def test_checking_out_invoices_the_stay(yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(yard)), db=yard)
    stay = invoke_json(["stay", "list"], db=yard)[1]["stays"][0]["id"]
    ok(["stay", "checkin", stay], db=yard)
    payload = invoke_ok(["stay", "checkout", stay, "--on", "2026-06-04"], db=yard)
    assert payload["invoice"]["total_cents"] == 23400  # 225.00 berth + 9.00 water
    assert payload["checked_out_on"] == "2026-06-04"
    assert status_of(["stay", "checkout", stay, "--on", "2026-06-04"], db=yard) == 1


def test_a_payment_above_the_balance_is_refused(yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(yard)), db=yard)
    stay = invoke_json(["stay", "list"], db=yard)[1]["stays"][0]["id"]
    ok(["stay", "checkin", stay], db=yard)
    invoice = invoke_json(["stay", "checkout", stay, "--on", "2026-06-04"], db=yard)[1]["invoice"][
        "id"
    ]
    sent_on_the_first(database_path(yard))
    status, payload = invoke_json(
        flags("payment record", invoice=invoice, amount="999.00", method="card", on="2026-06-05"),
        db=yard,
    )
    assert status == 1
    assert payload["error"] == "state.conflict"


def test_reports_answer_after_one_month(yard: dict[str, object]) -> None:
    live_contract(database_path(yard), yard)
    contract = invoke_json(["contract", "list"], db=yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=yard)
    ok(["invoice", "run", "--month", "2026-05"], db=yard)
    occupancy = invoke_ok(
        ["report", "occupancy", "--from", "2026-05-01", "--to", "2026-06-01"], db=yard
    )
    assert occupancy["utilisation"] == "1.0000"
    revenue = invoke_ok(["report", "revenue", "--month", "2026-05"], db=yard)
    assert revenue["total_cents"] == 124000
    ledger = invoke_ok(["report", "ledger"], db=yard)
    assert ledger["balanced"] is True
    summary = invoke_ok(["report", "summary", "--month", "2026-05"], db=yard)
    assert summary["active_contracts"] == 1


def test_a_month_must_be_written_as_year_and_month(yard: dict[str, object]) -> None:
    assert status_of(["invoice", "run", "--month", "May"], db=yard["db"]) == 2  # type: ignore[arg-type]


def test_a_credit_note_can_be_issued_from_the_command_line(yard: dict[str, object]) -> None:
    live_contract(database_path(yard), yard)
    contract = invoke_json(["contract", "list"], db=yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=yard)
    invoice = invoke_json(["invoice", "run", "--month", "2026-05"], db=yard)[1]["invoiced"][0][
        "invoice_id"
    ]
    sent_on_the_first(database_path(yard))
    status, payload = invoke_json(
        [
            "invoice",
            "credit",
            "--invoice",
            invoice,
            "--amount",
            "140.00",
            "--reason",
            "Pile works noise",
            "--on",
            "2026-05-20",
        ],
        db=yard,
    )
    assert payload["number"] == "CRN-2026-0001"
    status, shown = invoke_json(["invoice", "show", invoice], db=yard)
    assert shown["outstanding_cents"] == 110000
    assert shown["credit_notes"][0]["amount_cents"] == 14000
    status, payload = invoke_json(
        flags(
            "invoice credit",
            invoice=invoice,
            amount="9999.00",
            reason="Too much",
            on="2026-05-21",
        ),
        db=yard,
    )
    assert status == 1


def test_a_contract_can_be_renewed_from_the_command_line(yard: dict[str, object]) -> None:
    ok(
        flags(
            "plan add",
            code="MED-WINTER-MONTH",
            class_="medium",
            season="winter",
            unit="month",
            amount="900.00",
            effective_from="2026-01-01",
        ),
        db=yard,
    )
    live_contract(database_path(yard), yard)
    contract = invoke_json(["contract", "list"], db=yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=yard)
    payload = invoke_ok(["contract", "renew", contract], db=yard)
    assert payload["season"] == "winter"
    assert payload["status"] == "draft"
    assert payload["start"] == "2026-11-01"


def test_the_waiting_list_is_offered_a_freed_berth(yard: dict[str, object]) -> None:
    ok(
        flags(
            "waitlist add",
            vessel=yard["vessel"],
            owner=yard["owner"],
            class_="medium",
            from_="2026-05-01",
            priority="3",
        ),
        db=yard,
    )
    payload = invoke_ok(
        flags(
            "waitlist promote",
            berth=yard["berth"],
            from_="2026-06-01",
            to="2026-07-01",
        ),
        db=yard,
    )
    assert payload["offered"] is not None
    assert payload["candidates"][0]["eligible"] is True
    listing = invoke_ok(["waitlist", "list"], db=yard)
    assert listing["waiting"] == []


def test_a_stay_can_be_moved_to_another_berth(yard: dict[str, object]) -> None:
    ok(["dock", "add", "--code", "B", "--name", "South"], db=yard)
    ok(
        [
            "berth",
            "add",
            "--dock",
            "B",
            "--code",
            "B1",
            "--class",
            "medium",
            "--length",
            "14",
            "--beam",
            "4.5",
            "--depth",
            "3",
        ],
        db=yard,
    )
    berths = invoke_json(["berth", "list"], db=yard)[1]["berths"]
    spare = next(berth["id"] for berth in berths if berth["code"] == "B1")
    ok(flags("stay create", **short_stay_args(yard)), db=yard)
    stay = invoke_json(["stay", "list"], db=yard)[1]["stays"][0]["id"]
    payload = invoke_ok(["stay", "move", stay, "--berth", spare], db=yard)
    assert payload["berth_id"] == spare


def test_contract_create_accepts_names_and_codes(cli_yard: dict[str, object]) -> None:
    """An operator types the name and the code they know, not the ids."""
    contract = ok(
        flags(
            "contract create",
            owner="A. Fisher",
            vessel="US-1234",
            berth="A1",
            plan="MED-MONTH",
            start="2026-05-01",
            end="2026-11-01",
        ),
        db=cli_yard,
    )
    assert "drafted" in contract


@pytest.mark.parametrize(
    ("option", "value", "expected"),
    [
        ("owner", "own_NOPE", "no owner with that id or name"),
        ("vessel", "ZZ-9", "no vessel with that id or registration"),
        ("berth", "Z9", "no berth with that id or code"),
        ("plan", "NOPE", "no rate plan with that id or code"),
    ],
)
def test_an_unknown_reference_is_refused_with_a_clear_message(
    cli_yard: dict[str, object], option: str, value: str, expected: str
) -> None:
    """A foreign-key traceback names neither the record nor the field."""
    arguments = {
        "owner": "A. Fisher",
        "vessel": "US-1234",
        "berth": "A1",
        "plan": "MED-MONTH",
    }
    arguments[option] = value
    status, output, errors = invoke_streams(
        flags("contract create", start="2026-05-01", end="2026-11-01", **arguments), db=cli_yard
    )
    assert status == 2
    assert expected in errors + output
    assert "Traceback" not in errors + output
