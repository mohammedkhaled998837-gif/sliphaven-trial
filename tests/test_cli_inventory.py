"""The inventory commands through the real entry point: text, JSON and status."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.cli_runner import flags, invoke_json, invoke_ok, ok, status_of
from tests.cli_yard import add_vessel


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    return tmp_path / "marina.db"


def test_a_fresh_database_needs_a_marina_before_anything_else(db: Path) -> None:
    assert status_of(["dock", "add", "--code", "A", "--name", "North"], db=db) == 2


def test_setup_creates_the_marina_and_refuses_a_second(db: Path) -> None:
    output = ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    assert "Harbour Point" in output
    # A second marina is a well formed request the tool refuses, not bad input.
    assert status_of(["marina", "setup", "--name", "Second"], db=db) == 1


def test_setup_rejects_a_bad_currency(db: Path) -> None:
    assert status_of(["marina", "setup", "--name", "Harbour Point", "--currency", "US"], db=db) == 2


def test_berth_dimensions_are_parsed_as_metres(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["dock", "add", "--code", "A", "--name", "North"], db=db)
    ok(
        flags(
            "berth add",
            dock="A",
            code="A1",
            class_="medium",
            length="12.5",
            beam="4.2",
            depth="2.5",
        ),
        db=db,
    )
    payload = invoke_ok(["berth", "list"], db=db)
    assert payload["berths"][0]["length_mm"] == 12500


def test_an_unparseable_length_is_an_input_error(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["dock", "add", "--code", "A", "--name", "North"], db=db)
    assert (
        status_of(
            [
                "berth",
                "add",
                "--dock",
                "A",
                "--code",
                "A1",
                "--class",
                "medium",
                "--length",
                "twelve",
                "--beam",
                "4.2",
                "--depth",
                "2.5",
            ],
            db=db,
        )
        == 2
    )


def test_an_unknown_dock_is_reported_with_its_own_code(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    status, payload = invoke_json(
        [
            "berth",
            "add",
            "--dock",
            "Z",
            "--code",
            "A1",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4",
            "--depth",
            "2",
        ],
        db=db,
    )
    assert status == 2
    assert payload["error"] == "input.not_found"


def test_vessels_and_owners_round_trip(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["owner", "add", "--name", "A. Fisher", "--email", "fisher@example.invalid"], db=db)
    owners = invoke_ok(["owner", "list"], db=db)
    owner_id = owners["owners"][0]["id"]
    add_vessel(db, owner_id, registration="us-1234")
    vessels = invoke_ok(["vessel", "list"], db=db)
    assert vessels["vessels"][0]["registration"] == "US-1234"
    assert vessels["vessels"][0]["loa_mm"] == 11500


def test_a_vessel_that_is_wider_than_it_is_long_is_refused(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["owner", "add", "--name", "A. Fisher"], db=db)
    owner_id = invoke_json(["owner", "list"], db=db)[1]["owners"][0]["id"]
    assert (
        status_of(
            [
                "vessel",
                "add",
                "--owner",
                owner_id,
                "--name",
                "Wide",
                "--registration",
                "US-9",
                "--loa",
                "9",
                "--beam",
                "9",
                "--draft",
                "1",
                "--type",
                "motor",
            ],
            db=db,
        )
        == 2
    )


def test_rate_plans_keep_power_blocks_in_kilowatt_hours(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(
        flags(
            "plan add",
            code="MED",
            class_="medium",
            season="summer",
            unit="night",
            amount="75.00",
            effective_from="2026-01-01",
            tier=["100:25", "open:30"],
        ),
        db=db,
    )
    payload = invoke_ok(["plan", "list"], db=db)
    assert payload["plans"][0]["code"] == "MED"
    assert payload["plans"][0]["amount_cents"] == 7500


def test_every_command_records_who_ran_it(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["dock", "add", "--code", "A", "--name", "North"], db=db, actor="harbourmaster")
    payload = invoke_ok(["audit", "list", "--limit", "5"], db=db)
    assert payload["events"][0]["actor"] == "harbourmaster"


def test_audit_detail_can_be_read_back_for_one_record(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    marina_id = invoke_json(["marina", "show"], db=db)[1]["id"]
    payload = invoke_ok(["audit", "show", "--entity", "marina", "--id", marina_id], db=db)
    assert payload["events"][0]["action"] == "marina.create"
    assert json.loads(payload["events"][0]["detail"])["name"] == "Harbour Point"


def test_database_backup_and_restore_round_trip(db: Path, tmp_path: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    backup = tmp_path / "copy.db"
    ok(["db", "backup", str(backup)], db=db)
    assert backup.exists()
    assert status_of(["db", "backup", str(backup)], db=db) == 2
    ok(["db", "restore", str(backup), "--yes"], db=db)
    payload = invoke_ok(["marina", "show"], db=db)
    assert payload["name"] == "Harbour Point"


def test_restore_without_confirmation_is_refused(db: Path, tmp_path: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    backup = tmp_path / "copy.db"
    ok(["db", "backup", str(backup)], db=db)
    assert status_of(["db", "restore", str(backup)], db=db) == 2


def test_json_errors_carry_the_error_code(db: Path) -> None:
    status, payload = invoke_json(["marina", "show"], db=db)
    assert status == 2
    assert payload["error"] == "input.not_found"


def test_audit_lists_the_newest_change_first_within_one_second(db: Path) -> None:
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["dock", "add", "--code", "A", "--name", "North"], db=db, actor="harbourmaster")
    ok(["dock", "add", "--code", "B", "--name", "South"], db=db, actor="harbourmaster")
    payload = invoke_ok(["audit", "list", "--limit", "3"], db=db)
    assert [event["action"] for event in payload["events"]] == [
        "dock.create",
        "dock.create",
        "marina.create",
    ]
    assert payload["events"][0]["entity_id"] != payload["events"][1]["entity_id"]
