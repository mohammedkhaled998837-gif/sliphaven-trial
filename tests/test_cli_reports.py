"""The reports and the one-screen views, driven through the real command line."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import database_path, flags, invoke_json, invoke_ok, invoke_streams, ok
from tests.cli_yard import billed_contract, live_contract, sent_on_the_first, short_stay_args


def test_the_owner_statement_carries_the_deposit(cli_yard: dict[str, object], tmp_path: Path):
    tmp_path / "marina.db"
    ok(
        flags(
            "contract create",
            owner=cli_yard["owner"],
            vessel=cli_yard["vessel"],
            berth=cli_yard["berth"],
            plan="MED-MONTH",
            start="2026-05-01",
            end="2026-11-01",
            deposit="400.00",
        ),
        db=cli_yard,
    )
    contract = invoke_json(["contract", "list"], db=cli_yard)[1]["contracts"][0]["id"]
    ok(["contract", "activate", contract], db=cli_yard)
    ok(
        ["contract", "deposit", "take", contract, "--amount", "400.00", "--on", "2026-05-01"],
        db=cli_yard,
    )
    target = tmp_path / "statement.csv"
    payload = invoke_ok(
        [
            "export",
            "statement",
            "--owner",
            str(cli_yard["owner"]),
            "--from",
            "2026-01-01",
            "--to",
            "2027-01-01",
            "--out",
            str(target),
        ],
        db=cli_yard,
    )
    assert payload["deposit_held_cents"] == 40000
    assert "Deposit received" in target.read_text(encoding="utf-8")


def test_the_overdue_report_uses_the_marina_grace_period(
    cli_yard: dict[str, object], tmp_path: Path
):
    tmp_path / "marina.db"
    billed_contract(database_path(cli_yard), cli_yard, "2026-05")
    payload = invoke_ok(["report", "overdue"], db=cli_yard)
    assert payload["grace_days"] == 0
    payload = invoke_ok(["report", "overdue", "--grace-days", "400"], db=cli_yard)
    assert payload["invoices"] == []


def test_the_renewals_report_names_the_contracts_without_one(
    cli_yard: dict[str, object], tmp_path: Path
):
    tmp_path / "marina.db"
    billed_contract(database_path(cli_yard), cli_yard, "2026-05")
    payload = invoke_ok(["report", "renewals", "--days", "3650"], db=cli_yard)
    assert payload["days"] == 3650
    assert payload["without_renewal"] == sum(
        1 for row in payload["contracts"] if not row["renewal_drafted"]
    )


def test_the_day_board_lists_the_arrival_and_the_free_berths(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    board = invoke_ok(flags("report", "day", on="2026-06-01"), db=cli_yard)
    assert [row["arrival"] for row in board["arriving"]] == ["2026-06-01"]
    assert board["free_tonight"]


def test_owner_show_reports_what_is_still_owed(cli_yard: dict[str, object]) -> None:
    live_contract(database_path(cli_yard), cli_yard)
    ok(flags("invoice run", month="2026-05"), db=cli_yard)
    view = invoke_ok(["owner", "show", str(cli_yard["owner"])], db=cli_yard)
    assert view["open_invoices"] == 1
    assert view["outstanding_cents"] > 0
    assert view["contracts"][0]["status"] == "active"


def test_berth_show_names_the_booking_that_holds_it(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    view = invoke_ok(flags("berth", "show", str(cli_yard["berth"]), on="2026-06-02"), db=cli_yard)
    assert view["next_arrival"] == "2026-06-01"
    assert view["stay"] is None


def test_vessel_show_carries_the_owner_and_the_size(cli_yard: dict[str, object]) -> None:
    view = invoke_ok(flags("vessel", "show", str(cli_yard["vessel"])), db=cli_yard)
    assert view["owner_id"] == cli_yard["owner"]
    assert view["loa_mm"] > 0
    assert view["stay"] is None


def test_the_forecast_reads_the_weeks_ahead(cli_yard: dict[str, object]) -> None:
    contract = live_contract(database_path(cli_yard), cli_yard)
    ok(["contract", "extend", contract, "--end", "2026-08-01"], db=cli_yard)
    forecast = invoke_ok(flags("report", "forecast", from_="2026-06-01", weeks="4"), db=cli_yard)
    assert len(forecast["weeks"]) == 4
    assert forecast["weeks"][0]["occupied_days"] == 7
    assert forecast["busiest_week"] == "2026-06-01"
    assert forecast["by_class"]["medium"]["capacity_days"] > 0


def test_the_power_report_reads_the_meters(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay = invoke_ok(["stay", "list"], db=cli_yard)["stays"][0]["id"]
    ok(
        flags("meter record", berth=cli_yard["berth"], stay=stay, on="2026-06-02", kwh="42"),
        db=cli_yard,
    )
    report = invoke_ok(flags("report", "power", month="2026-06"), db=cli_yard)
    assert report["metered_kwh_milli"] == 42_000
    assert report["billed_kwh_milli"] == 0
    assert report["by_berth"][0]["kwh_milli"] == 42_000


def test_reports_cover_berths_and_arrears(cli_yard: dict[str, object]) -> None:
    billed_contract(database_path(cli_yard), cli_yard, "2026-05")
    berths = invoke_ok(["report", "berths", "--month", "2026-05"], db=cli_yard)
    assert berths["billed_cents"] == 124000
    assert berths["berths"][0]["billed_cents"] == 124000
    arrears = invoke_ok(["report", "arrears"], db=cli_yard)
    assert arrears["total_cents"] == 124000


def test_occupancy_export_and_database_versions(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    target = tmp_path / "occupancy.csv"
    payload = invoke_ok(
        ["export", "occupancy", "--from", "2026-06-01", "--to", "2026-07-01", "--out", str(target)],
        db=cli_yard,
    )
    assert payload["rows"] == 2
    _, versions = invoke_json(["db", "versions"], db=cli_yard)
    assert versions["versions"][0]["version"] == 1


def test_the_waitlist_report_pairs_the_queue_with_what_is_free(cli_yard: dict[str, object]) -> None:
    ok(
        flags(
            "waitlist add",
            owner=cli_yard["owner"],
            vessel=cli_yard["vessel"],
            **{"class": "medium"},
            from_="2026-05-01",
        ),
        db=cli_yard,
    )
    report = invoke_ok(flags("report", "waitlist", on="2026-06-01"), db=cli_yard)
    assert report["waiting"] == 1
    medium = next(row for row in report["by_class"] if row["class"] == "medium")
    assert medium["longest_wait_days"] == 31
    assert medium["free_berths"] >= 1


def test_the_lost_report_counts_what_came_off_the_market(cli_yard: dict[str, object]) -> None:
    ok(
        flags(
            "closure",
            "add",
            berth=cli_yard["berth"],
            start="2026-06-10",
            end="2026-06-14",
            reason="dredging",
        ),
        db=cli_yard,
    )
    report = invoke_ok(flags("report", "lost", month="2026-06"), db=cli_yard)
    assert report["closed_days"] == 4
    assert report["lost_days"] == 4
    assert report["sellable_days"] < report["capacity_days"]


def test_the_unread_report_names_the_agreement_before_billing(cli_yard: dict[str, object]) -> None:
    contract = live_contract(database_path(cli_yard), cli_yard)
    report = invoke_ok(flags("report", "unread", month="2026-06"), db=cli_yard)
    assert report["count"] == 1
    assert report["unread"][0]["id"] == contract
    ok(
        flags(
            "meter record", berth=cli_yard["berth"], contract=contract, on="2026-06-15", kwh="12"
        ),
        db=cli_yard,
    )
    assert invoke_ok(flags("report", "unread", month="2026-06"), db=cli_yard)["count"] == 0


def test_the_turnover_report_compares_booked_and_used_nights(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay = invoke_ok(["stay", "list"], db=cli_yard)["stays"][0]["id"]
    ok(["stay", "checkin", stay], db=cli_yard)
    ok(flags("stay", "checkout", stay, on="2026-06-03"), db=cli_yard)
    report = invoke_ok(flags("report", "turnover", month="2026-06"), db=cli_yard)
    assert report["stays"] == 1
    assert report["booked_nights"] == 3
    assert report["used_nights"] == 2
    assert report["left_early"] == 1


def test_the_stale_report_names_the_booking_nobody_checked_in(cli_yard: dict[str, object]) -> None:
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    report = invoke_ok(flags("report", "stale", on="2026-06-05"), db=cli_yard)
    assert report["unchecked_in"] == 1
    assert report["items"][0]["kind"] == "stay"
    assert report["items"][0]["days"] == 4


def test_the_unbilled_report_clears_once_the_invoice_is_issued(cli_yard: dict[str, object]) -> None:
    contract = live_contract(database_path(cli_yard), cli_yard)
    before = invoke_ok(flags("report", "unbilled", month="2026-06"), db=cli_yard)
    assert before["count"] == 1
    assert before["unbilled"][0]["id"] == contract
    ok(flags("invoice run", month="2026-06"), db=cli_yard)
    after = invoke_ok(flags("report", "unbilled", month="2026-06"), db=cli_yard)
    assert after["count"] == 0


def test_an_invoice_is_named_by_its_number(cli_yard: dict[str, object]) -> None:
    """The office reads the number on the paper, not the row id."""
    contract = live_contract(database_path(cli_yard), cli_yard)
    ok(["invoice", "run", "--month", "2026-05"], db=cli_yard)
    number = invoke_json(["invoice", "list"], db=cli_yard)[1]["invoices"][0]["number"]
    sent_on_the_first(database_path(cli_yard))
    shown = invoke_json(["invoice", "show", number], db=cli_yard)[1]
    assert shown["number"] == number
    ok(
        flags(
            "payment record", invoice=number, amount="100.00", method="transfer", on="2026-06-10"
        ),
        db=cli_yard,
    )
    status, _, errors = invoke_streams(["invoice", "show", "INV-9999"], db=cli_yard)
    assert status == 2
    assert "no invoice with that id or number" in errors
    assert contract


def test_a_reminder_is_recorded_and_then_the_invoice_is_no_longer_due(
    cli_yard: dict[str, object],
) -> None:
    """The office chases an invoice, and the report stops asking for it."""
    live_contract(database_path(cli_yard), cli_yard)
    ok(["invoice", "run", "--month", "2026-05"], db=cli_yard)
    number = invoke_json(["invoice", "list"], db=cli_yard)[1]["invoices"][0]["number"]
    due = invoke_json(["report", "reminders", "--on", "2026-05-02"], db=cli_yard)[1]
    assert [item["number"] for item in due["invoices"]] == [number]
    recorded = invoke_ok(
        flags("remind invoice", number, channel="email", on="2026-05-02", note="First chase"),
        db=cli_yard,
    )
    assert recorded["number"] == number and recorded["channel"] == "email"
    again = invoke_json(["report", "reminders", "--on", "2026-05-03"], db=cli_yard)[1]
    assert again["invoices"] == []
    status, _, errors = invoke_streams(
        flags("remind invoice", number, channel="email", on="2027-06-01"), db=cli_yard
    )
    assert status == 2
    assert "after today" in errors
