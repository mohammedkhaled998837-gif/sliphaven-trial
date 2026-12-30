"""An offer of a berth lapses when nobody answers it."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.offers import expire_offers
from sliphaven.errors import ValidationError
from sliphaven.spec.enums import BerthClass, WaitlistStatus
from sliphaven.store.repositories.waitlist import WaitlistRepository
from tests import factories
from tests.cli_runner import invoke_json, ok
from tests.cli_yard import add_vessel


def make_entry(connection: sqlite3.Connection, clock: FixedClock) -> str:
    stack = factories.make_yard(connection, clock)
    owner, vessel = stack["owner"], stack["vessel"]
    entry = WaitlistRepository(connection, clock).add(
        vessel_id=vessel.id,
        owner_id=owner.id,
        berth_class=BerthClass.MEDIUM,
        min_length_mm=0,
        requested_from=date(2026, 4, 1),
        priority=0,
        actor="ops",
    )
    assert stack["dock"] is not None
    return entry.id


def test_an_offer_records_the_day_it_was_made(connection: sqlite3.Connection, clock: FixedClock):
    entry = make_entry(connection, clock)
    offered = WaitlistRepository(connection, clock).set_status(
        entry, WaitlistStatus.OFFERED, actor="ops"
    )
    assert offered.offered_on == clock.today()
    assert offered.has_open_offer


def test_an_offer_nobody_answered_goes_back_to_the_waiting_list(
    connection: sqlite3.Connection, clock: FixedClock
):
    entry = make_entry(connection, clock)
    repository = WaitlistRepository(connection, clock)
    repository.set_status(entry, WaitlistStatus.OFFERED, actor="ops")
    later = FixedClock(datetime(2026, 5, 9, 9, 0, tzinfo=timezone.utc))
    lapsed = expire_offers(connection, later, days=7, actor="ops")
    assert [record.id for record in lapsed] == [entry]
    back = repository.get(entry)
    assert (back.status, back.offered_on) == (WaitlistStatus.WAITING, None)


def test_an_offer_still_inside_its_window_is_left_alone(
    connection: sqlite3.Connection, clock: FixedClock
):
    entry = make_entry(connection, clock)
    WaitlistRepository(connection, clock).set_status(entry, WaitlistStatus.OFFERED, actor="ops")
    soon = FixedClock(clock.now() + timedelta(days=3))
    assert expire_offers(connection, soon, days=7, actor="ops") == ()


def test_a_window_shorter_than_a_day_is_refused(connection: sqlite3.Connection, clock: FixedClock):
    with pytest.raises(ValidationError):
        expire_offers(connection, clock, days=0, actor="ops")


def test_the_counter_command_reports_what_lapsed(tmp_path: Path):
    db = tmp_path / "marina.db"
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    ok(["dock", "add", "--code", "A", "--name", "North"], db=db)
    ok(["owner", "add", "--name", "A. Fisher"], db=db)
    owner = invoke_json(["owner", "list"], db=db)[1]["owners"][0]["id"]
    vessel = add_vessel(db, owner, registration="US-1")
    ok(
        [
            "waitlist",
            "add",
            "--vessel",
            vessel,
            "--owner",
            owner,
            "--class",
            "medium",
            "--from",
            "2026-04-01",
        ],
        db=db,
    )
    entry = invoke_json(["waitlist", "list"], db=db)[1]["waiting"][0]["id"]
    ok(["waitlist", "offer", entry], db=db)
    status, payload = invoke_json(["waitlist", "expire", "--days", "0"], db=db)
    assert status == 2
    status, payload = invoke_json(["waitlist", "expire"], db=db)
    assert status == 0
    assert payload["lapsed"] == 0
