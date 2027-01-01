"""The operational commands a marina office uses day to day."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from tests.cli_runner import database_path, flags, invoke_json, invoke_ok, ok, status_of
from tests.cli_yard import (
    billed_contract,
    live_contract,
    seasonal_args,
    sent_on_the_first,
    short_stay_args,
)


def test_marina_settings_and_show(cli_yard: dict[str, object]) -> None:
    ok(["marina", "set", "grace_days", "2"], db=cli_yard)
    payload = invoke_ok(["marina", "show"], db=cli_yard)
    assert payload["settings"]["grace_days"] == "2"
    assert payload["currency"] == "USD"


def test_berth_status_takes_a_berth_out_of_service(cli_yard: dict[str, object]) -> None:
    ok(["berth", "status", "A1", "out_of_service", "--dock", "A"], db=cli_yard)
    payload = invoke_ok(["berth", "list", "--status", "out_of_service"], db=cli_yard)
    assert [berth["code"] for berth in payload["berths"]] == ["A1"]
    assert status_of(["berth", "status", "Z9", "in_service", "--dock", "A"], db=cli_yard) == 2


def test_owner_contact_and_vessel_measure(cli_yard: dict[str, object]) -> None:
    ok(["owner", "contact", cli_yard["owner"], "--phone", "+201000000000"], db=cli_yard)  # type: ignore[arg-type]
    _, owners = invoke_json(["owner", "list"], db=cli_yard)
    assert owners["owners"][0]["phone"] == "+201000000000"
    ok(
        ["vessel", "measure", cli_yard["vessel"], "--loa", "12", "--beam", "3.6", "--draft", "1.9"],
        db=cli_yard,
    )  # type: ignore[arg-type]
    _, vessels = invoke_json(["vessel", "list"], db=cli_yard)
    assert vessels["vessels"][0]["loa_mm"] == 12000


def test_closure_add_list_impact_and_remove(cli_yard: dict[str, object]) -> None:
    ok(
        flags(
            "closure add",
            berth=cli_yard["berth"],
            start="2026-06-01",
            end="2026-06-05",
            reason="Pile inspection",
        ),
        db=cli_yard,
    )
    listing = invoke_ok(["closure", "list"], db=cli_yard)
    assert listing["closures"][0]["reason"] == "Pile inspection"
    status, impact = invoke_json(
        flags("closure impact", berth=cli_yard["berth"], start="2026-06-02", to="2026-06-03"),
        db=cli_yard,
    )
    assert status == 2  # --to is not an option here
    status, impact = invoke_json(
        flags("closure impact", berth=cli_yard["berth"], start="2026-06-02", end="2026-06-03"),
        db=cli_yard,
    )  # type: ignore[arg-type]
    assert impact["claims"] == []
    closure_id = listing["closures"][0]["id"]
    ok(["closure", "remove", closure_id], db=cli_yard)
    assert invoke_json(["closure", "list"], db=cli_yard)[1]["closures"] == []


def test_meter_readings_for_a_stay(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay = invoke_json(["stay", "list"], db=cli_yard)[1]["stays"][0]["id"]
    ok(
        flags("meter record", berth=cli_yard["berth"], stay=stay, on="2026-06-03", kwh="40"),
        db=cli_yard,
    )
    readings = invoke_ok(["meter", "list", "--stay", stay], db=cli_yard)
    assert readings["readings"][0]["kwh_milli"] == 40000
    assert status_of(["meter", "list"], db=cli_yard) == 2


def test_waitlist_states_move_in_order(cli_yard: dict[str, object]) -> None:
    ok(
        flags(
            "waitlist add",
            vessel=cli_yard["vessel"],
            owner=cli_yard["owner"],
            class_="medium",
            from_="2026-05-01",
        ),
        db=cli_yard,
    )
    entry = invoke_json(["waitlist", "list"], db=cli_yard)[1]["waiting"][0]["id"]
    ok(["waitlist", "offer", entry], db=cli_yard)
    ok(["waitlist", "place", entry], db=cli_yard)
    assert status_of(["waitlist", "withdraw", entry], db=cli_yard) == 2
    assert invoke_json(["waitlist", "list"], db=cli_yard)[1]["waiting"] == []


def test_contract_suspend_resume_extend_and_terminate(cli_yard: dict[str, object]) -> None:
    ok(flags("contract create", **seasonal_args(cli_yard)), db=cli_yard)
    contract = invoke_json(["contract", "list"], db=cli_yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=cli_yard)
    ok(
        flags(
            "contract suspend",
            contract,
            start="2026-07-01",
            end="2026-08-01",
            reason="Cruising",
        ),
        db=cli_yard,
    )
    _, shown = invoke_json(["contract", "show", contract], db=cli_yard)
    assert shown["status"] == "suspended"
    assert shown["suspensions"][0]["reason"] == "Cruising"
    ok(["contract", "resume", contract], db=cli_yard)
    ok(["contract", "extend", contract, "--end", "2026-11-15"], db=cli_yard)
    ok(["contract", "terminate", contract], db=cli_yard)
    assert status_of(["contract", "resume", contract], db=cli_yard) == 2


def test_invoice_issue_and_void(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay = invoke_json(["stay", "list"], db=cli_yard)[1]["stays"][0]["id"]
    ok(["stay", "checkin", stay], db=cli_yard)
    invoice = invoke_json(["stay", "checkout", stay, "--on", "2026-06-04"], db=cli_yard)[1][
        "invoice"
    ]["id"]
    sent_on_the_first(database_path(cli_yard))
    ok(
        flags("payment record", invoice=invoice, amount="100.00", method="card", on="2026-06-05"),
        db=cli_yard,
    )
    payments = invoke_ok(["payment", "list", "--invoice", invoice], db=cli_yard)
    assert payments["payments"][0]["amount_cents"] == 10000
    assert status_of(["invoice", "void", invoice, "--reason", "Mistake"], db=cli_yard) == 1


def test_audit_show_reads_one_record_back(cli_yard: dict[str, object]) -> None:
    payload = invoke_ok(
        ["audit", "show", "--entity", "owner", "--id", cli_yard["owner"]], db=cli_yard
    )  # type: ignore[arg-type]
    assert payload["events"][0]["action"] == "owner.create"


def test_demo_seed_gives_a_working_marina_in_one_command(
    tmp_path: Path, desk_day: Callable[[date], None]
):
    desk_day(date(2026, 6, 10))
    db = tmp_path / "fresh.db"
    payload = invoke_ok(["demo", "seed"], db=db)
    assert payload["berths"] == 6
    assert payload["marina"] == "Harbour Point"
    summary = invoke_ok(["report", "summary", "--month", "2026-06"], db=db)
    assert summary["berths"] == 6
    assert summary["active_contracts"] == 1
    assert summary["stays_afloat"] == 1


def test_demo_seed_stops_a_second_run_on_the_same_database(tmp_path: Path):
    db = tmp_path / "fresh.db"
    ok(["demo", "seed"], db=db)
    assert status_of(["demo", "seed"], db=db) == 1


def test_a_contract_can_change_hands_at_the_counter(cli_yard: dict[str, object], tmp_path: Path):
    tmp_path / "marina.db"
    contract = live_contract(database_path(cli_yard), cli_yard)
    ok(["owner", "add", "--name", "D. Whitlock"], db=cli_yard)
    buyer = invoke_json(["owner", "list"], db=cli_yard)[1]["owners"][-1]["id"]
    payload = invoke_ok(["contract", "transfer", contract, "--owner", buyer], db=cli_yard)
    assert payload["owner_id"] == buyer
    assert invoke_json(["vessel", "list"], db=cli_yard)[1]["vessels"][0]["owner_id"] == buyer


def test_a_deposit_is_taken_in_and_given_back_at_the_counter(
    cli_yard: dict[str, object], tmp_path: Path
):
    tmp_path / "marina.db"
    ok(flags("contract create", **seasonal_args(cli_yard), deposit="500.00"), db=cli_yard)
    contract = invoke_json(["contract", "list"], db=cli_yard)[1]["contracts"][0]["id"]
    status, taken = invoke_json(
        ["contract", "deposit", "take", contract, "--amount", "500.00", "--on", "2026-05-01"],
        db=cli_yard,
    )
    assert (status, taken["held_cents"]) == (0, 50000)
    assert (
        status_of(
            ["contract", "deposit", "refund", contract, "--amount", "900.00", "--on", "2026-11-01"],
            db=cli_yard,
        )
        == 1
    )
    status, refunded = invoke_json(
        ["contract", "deposit", "refund", contract, "--amount", "500.00", "--on", "2026-11-01"],
        db=cli_yard,
    )
    assert (status, refunded["held_cents"]) == (0, 0)


def test_terminating_a_contract_that_holds_a_deposit_is_refused(
    cli_yard: dict[str, object], tmp_path: Path
):
    tmp_path / "marina.db"
    contract = live_contract(database_path(cli_yard), cli_yard, deposit="300.00")
    ok(flags("contract deposit take", contract, amount="300.00", on="2026-05-01"), db=cli_yard)
    assert status_of(["contract", "terminate", contract], db=cli_yard) == 1
    ok(flags("contract deposit refund", contract, amount="300.00", on="2026-11-01"), db=cli_yard)
    assert status_of(["contract", "terminate", contract], db=cli_yard) == 0


def test_one_payment_can_clear_several_invoices(cli_yard: dict[str, object], tmp_path: Path):
    tmp_path / "marina.db"
    billed_contract(database_path(cli_yard), cli_yard, "2026-05", "2026-06")
    payload = invoke_ok(
        flags(
            "payment allocate",
            owner=cli_yard["owner"],
            amount="1300.00",
            on="2026-06-15",
        ),
        db=cli_yard,
    )
    assert [item["amount_cents"] for item in payload["allocations"]] == [124000, 6000]
    assert (
        status_of(
            flags("payment allocate", owner=cli_yard["owner"], amount="99999.00", on="2026-06-15"),
            db=cli_yard,
        )
        == 1
    )


def test_closing_a_contract_refunds_the_deposit_in_one_command(
    cli_yard: dict[str, object], tmp_path: Path
):
    tmp_path / "marina.db"
    contract = live_contract(database_path(cli_yard), cli_yard, deposit="400.00")
    ok(
        flags("contract deposit take", contract, amount="400.00", on="2026-05-01"),
        db=cli_yard,
    )
    status, payload = invoke_json(
        ["contract", "close", contract, "--on", "2026-11-01"], db=cli_yard
    )
    assert (status, payload["refunded_cents"]) == (0, 40000)
    assert status_of(["contract", "close", contract, "--on", "2026-11-01"], db=cli_yard) == 1
    assert invoke_json(["report", "deposits"], db=cli_yard)[1]["deposits"] == []
