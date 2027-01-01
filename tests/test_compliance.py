"""The papers on file for each boat: missing, expired, or about to run out."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.compliance import build_compliance_report
from sliphaven.errors import NotFoundError
from sliphaven.spec.enums import DocumentKind
from sliphaven.store.repositories.vessel_documents import VesselDocumentRepository
from tests import factories
from tests.cli_runner import invoke_json, invoke_ok, ok
from tests.cli_yard import build_yard

TODAY = date(2026, 7, 1)


@pytest.fixture()
def boat(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(connection, clock)
    return connection, clock, stack


def test_a_paper_that_lapses_is_named_before_the_claim(boat):
    connection, clock, stack = boat
    documents = VesselDocumentRepository(connection, clock)
    report = build_compliance_report(connection, TODAY)
    assert [row.state for row in report.rows] == ["missing", "missing"]
    assert report.compliant_vessels == 0

    documents.record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2026, 7, 15),
        actor="ops",
    )
    documents.record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.REGISTRATION,
        expires_on=date(2026, 6, 1),
        actor="ops",
    )
    after = build_compliance_report(connection, TODAY)
    states = {(row.kind.value, row.state) for row in after.rows}
    assert states == {("insurance", "expiring"), ("registration", "expired")}
    assert after.expired[0].days_left == -30


def test_renewing_a_paper_replaces_the_one_on_file(boat):
    connection, clock, stack = boat
    documents = VesselDocumentRepository(connection, clock)
    first = documents.record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2026, 7, 15),
        reference="POL-1",
        actor="ops",
    )
    renewed = documents.record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2027, 7, 15),
        reference="POL-2",
        actor="ops",
    )
    assert renewed.id == first.id
    assert renewed.reference == "POL-2"
    assert len(documents.list_for_vessel(stack["vessel"].id)) == 1
    report = build_compliance_report(connection, TODAY)
    assert [(row.kind.value, row.state) for row in report.rows] == [("registration", "missing")]
    assert report.compliant_vessels == 0


def test_a_renewed_boat_leaves_the_report_entirely(boat):
    connection, clock, stack = boat
    documents = VesselDocumentRepository(connection, clock)
    for kind, expires in (
        (DocumentKind.INSURANCE, date(2027, 1, 1)),
        (DocumentKind.REGISTRATION, date(2027, 3, 1)),
    ):
        documents.record(vessel_id=stack["vessel"].id, kind=kind, expires_on=expires, actor="ops")
    report = build_compliance_report(connection, TODAY)
    assert report.rows == ()
    assert report.compliant_vessels == 1


def test_a_document_on_a_boat_that_is_gone_is_refused(connection: sqlite3.Connection, clock):
    with pytest.raises(NotFoundError):
        VesselDocumentRepository(connection, clock).get("vdc_missing")


def test_the_papers_go_on_file_and_are_reported_through_the_command_line(tmp_path: Path) -> None:
    ids = build_yard(tmp_path / "marina.db")
    db = ids["db"]
    vessel = str(ids["vessel"])
    ok(
        [
            "vessel",
            "document",
            "record",
            vessel,
            "--kind",
            "insurance",
            "--expires",
            "2026-12-31",
            "--reference",
            "POL-9",
        ],
        db=db,
    )
    listed = invoke_ok(["vessel", "document", "list", vessel], db=db)
    assert [document["reference"] for document in listed["documents"]] == ["POL-9"]
    report = invoke_json(["report", "compliance", "--on", "2026-07-01"], db=db)[1]
    assert report["vessels_checked"] == 1
    assert {row["kind"] for row in report["rows"]} == {"registration"}
    assert report["rows"][0]["state"] == "missing"
    assert report["compliant_vessels"] == 0


def test_the_vessel_screen_carries_the_papers_and_how_long_they_last(
    tmp_path: Path,
) -> None:
    ids = build_yard(tmp_path / "marina.db")
    db = ids["db"]
    vessel = str(ids["vessel"])
    ok(
        [
            "vessel",
            "document",
            "record",
            vessel,
            "--kind",
            "insurance",
            "--expires",
            "2026-12-31",
        ],
        db=db,
    )
    shown = invoke_ok(["vessel", "show", vessel], db=db)
    assert [paper["kind"] for paper in shown["documents"]] == ["insurance"]
    assert shown["documents"][0]["expires_on"] == "2026-12-31"
    assert shown["documents"][0]["days_left"] > 0


def test_the_morning_board_names_a_paper_running_out_on_a_boat_that_is_here(boat):
    connection, clock, stack = boat
    from sliphaven.domain.fit import FitPolicy
    from sliphaven.domain.reports.day_board import build_day_board
    from tests.scenarios import open_stay

    open_stay(connection, clock, stack, checked_in=True)
    board = build_day_board(connection, clock, date(2026, 5, 2), FitPolicy())
    assert board.papers_due == ()

    VesselDocumentRepository(connection, clock).record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2026, 5, 10),
        actor="ops",
    )
    after = build_day_board(connection, clock, date(2026, 5, 2), FitPolicy())
    assert [(name, kind) for name, kind, _ in after.papers_due] == [
        (stack["vessel"].name, "insurance")
    ]
    assert after.papers_due[0][2] == date(2026, 5, 10)


def test_a_boat_afloat_with_lapsed_cover_shows_up_in_the_stale_list(boat):
    connection, clock, stack = boat
    from sliphaven.domain.reports.stale import build_stale_report
    from tests.scenarios import open_stay

    open_stay(connection, clock, stack, checked_in=True)
    assert build_stale_report(connection, date(2026, 7, 1)).of_kind("papers") == ()

    VesselDocumentRepository(connection, clock).record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2026, 6, 1),
        actor="ops",
    )
    items = build_stale_report(connection, date(2026, 7, 1)).of_kind("papers")
    assert [item.subject_id for item in items] == [stack["vessel"].id]
    assert "lapsed insurance" in items[0].detail
    assert items[0].since == date(2026, 6, 1)


def test_a_paper_can_be_taken_off_file_and_the_boat_shows_up_again(boat):
    connection, clock, stack = boat
    documents = VesselDocumentRepository(connection, clock)
    documents.record(
        vessel_id=stack["vessel"].id,
        kind=DocumentKind.INSURANCE,
        expires_on=date(2027, 1, 1),
        actor="ops",
    )
    assert build_compliance_report(connection, TODAY).count == 1
    removed = documents.remove(stack["vessel"].id, DocumentKind.INSURANCE, actor="ops")
    assert removed.kind is DocumentKind.INSURANCE
    report = build_compliance_report(connection, TODAY)
    assert {row.kind.value for row in report.rows} == {"insurance", "registration"}
    assert {row.state for row in report.rows} == {"missing"}
    row = connection.execute(
        "SELECT detail FROM audit_events WHERE action = 'vessel_document.remove'"
    ).fetchone()
    assert "insurance" in row["detail"]
    with pytest.raises(NotFoundError):
        documents.remove(stack["vessel"].id, DocumentKind.INSURANCE, actor="ops")


def test_an_overdue_boat_stays_on_the_water_until_it_is_checked_out(boat):
    """The booked days ended on 4 May; the boat is still in the berth in July."""
    from sliphaven.domain.reports.current import afloat_stays
    from sliphaven.spec.enums import StayStatus
    from sliphaven.store.repositories.stays import StayRepository
    from tests.scenarios import open_stay

    connection, clock, stack = boat
    stay = open_stay(connection, clock, stack, checked_in=True)
    july = date(2026, 7, 1)
    assert [item.id for item in afloat_stays(connection, clock, july)] == [stay.id]
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_OUT, actor="ops")
    connection.execute("UPDATE stays SET checked_out_on='2026-06-20' WHERE id=?", (stay.id,))
    assert afloat_stays(connection, clock, july) == []
    assert len(afloat_stays(connection, clock, date(2026, 6, 19))) == 1
