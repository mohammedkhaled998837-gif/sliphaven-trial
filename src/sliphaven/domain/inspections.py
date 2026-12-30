"""Walking the dock, and what is left standing afterwards.

A walk is one afternoon and a list of things wrong: a loose cleat, a fender board worn through, a
power pillar that trips when two boats are on it. Recorded on a pad it is lost by Friday, and the
cleat is still loose in August when a boat pulls it out.

So a walk is one record with its findings, each against a berth and each with a severity that says
how soon somebody has to do something. A finding stands until it is closed, and closing it either
says what was done or points at the job that did it, because "we fixed it" with no job number is how
the same cleat gets fixed twice.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import read_rows
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Finding, Inspection, WorkOrder
from sliphaven.store.connection import transaction
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.inspections import FindingRepository, InspectionRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository


@dataclass(frozen=True, slots=True)
class FindingInput:
    """What the office writes on the pad: which berth, how bad, and what is wrong."""

    berth_ref: str
    severity: str
    summary: str


@dataclass(frozen=True, slots=True)
class DockWalk:
    """One walk and everything it found."""

    inspection: Inspection
    findings: tuple[Finding, ...]

    @property
    def count(self) -> int:
        return len(self.findings)

    @property
    def urgent(self) -> int:
        return sum(1 for finding in self.findings if finding.severity == "urgent")


def walk_dock(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date,
    walked_by: str,
    dock_ref: str | None,
    note: str,
    findings: list[FindingInput],
    actor: str,
) -> DockWalk:
    """Record one walk and its findings, in one go or not at all."""
    if on > clock.today():
        raise ValidationError("a walk cannot happen on a day that has not come", given=on)
    dock_id = None if dock_ref is None else _dock_id(connection, clock, dock_ref)
    with transaction(connection):
        inspection = InspectionRepository(connection, clock).create(
            walked_on=on, walked_by=walked_by, dock_id=dock_id, note=note, actor=actor
        )
        written: list[Finding] = []
        for entry in findings:
            berth = resolve.berth(connection, clock, entry.berth_ref)
            if dock_id is not None and berth.dock_id != dock_id:
                raise RuleViolation(
                    "that berth is not on the dock being walked",
                    berth=berth.code,
                    dock=dock_ref,
                )
            written.append(
                FindingRepository(connection, clock).raise_finding(
                    inspection_id=inspection.id,
                    berth_id=berth.id,
                    severity=entry.severity,
                    summary=entry.summary,
                    raised_on=on,
                    actor=actor,
                )
            )
    return DockWalk(inspection=inspection, findings=tuple(written))


def close_finding(
    connection: sqlite3.Connection,
    clock: Clock,
    finding_id: str,
    *,
    on: date,
    note: str,
    work_order_ref: str | None,
    actor: str,
) -> Finding:
    """Close a finding, saying what was done or which job fixed it."""
    work_order_id = None
    if work_order_ref is not None:
        work_order_id = WorkOrderRepository(connection, clock).get(work_order_ref).id
    with transaction(connection):
        return FindingRepository(connection, clock).close(
            finding_id, on=on, note=note, work_order_id=work_order_id, actor=actor
        )


def reopen_finding(
    connection: sqlite3.Connection,
    clock: Clock,
    finding_id: str,
    *,
    on: date,
    note: str,
    actor: str,
) -> Finding:
    """Put a closed finding back on the standing list, saying why it came back.

    A finding that comes back is the yard's own record that the first fix did not hold, so the
    closure note stays where it is and the count of times back goes up. Nothing about the first
    closure is rewritten: what the fix claimed to do is worth reading next to the fact that it did
    not hold.
    """
    if on > clock.today():
        raise ValidationError("a finding cannot come back on a day that has not come", given=on)
    with transaction(connection):
        return FindingRepository(connection, clock).reopen(
            finding_id, on=on, note=note, actor=actor
        )


def _dock_id(connection: sqlite3.Connection, clock: Clock, reference: str) -> str:
    """A dock by id or by the code painted on the end of it."""
    docks = DockRepository(connection, clock)
    for dock in docks.list_all():
        if reference in (dock.id, dock.code):
            return dock.id
    return docks.get(reference).id


@dataclass(frozen=True, slots=True)
class FindingJob:
    """A finding and the job raised to fix it."""

    finding: Finding
    work_order: WorkOrder


def raise_job_for_finding(
    connection: sqlite3.Connection,
    clock: Clock,
    finding_id: str,
    *,
    on: date,
    contractor: str | None,
    due_on: date | None,
    estimate: Money | None,
    actor: str,
) -> FindingJob:
    """Raise a work order for a finding and link it, so the cleat is not fixed twice.

    The job carries the finding's own words, the berth it was found on and how urgent it is,
    because the contractor reads the job and not the walk. The finding stays open until the job is
    done, so a work order raised is not the same as a cleat fixed.
    """
    findings = FindingRepository(connection, clock)
    finding = findings.get(finding_id)
    if not finding.open:
        raise RuleViolation("that finding is already closed", finding=finding_id)
    if finding.work_order_id is not None:
        raise RuleViolation(
            "that finding already has a job on it", finding=finding_id, work=finding.work_order_id
        )
    with transaction(connection):
        work_order = WorkOrderRepository(connection, clock).create(
            summary=f"{finding.summary} ({finding.severity})",
            opened_on=on,
            berth_id=finding.berth_id,
            contractor=contractor,
            due_on=due_on,
            estimate=estimate,
            actor=actor,
        )
        findings.attach_work_order(finding.id, work_order.id, actor=actor)
    return FindingJob(finding=findings.get(finding.id), work_order=work_order)


def walk_from_sheet(
    connection: sqlite3.Connection,
    clock: Clock,
    source: str,
    *,
    on: date,
    walked_by: str,
    dock_ref: str | None,
    note: str,
    actor: str,
) -> DockWalk:
    """Record a walk from the sheet somebody typed on the pontoon.

    The pad comes back as a spreadsheet: one row per finding with the berth, the severity and what
    is wrong. Keying it in one command at a time is how a walk of twenty findings becomes a walk of
    nine, so the whole sheet goes in as one walk or not at all.
    """
    findings: list[FindingInput] = []
    lines = 0
    for row in read_rows(Path(source), ("berth", "severity", "summary")):
        lines += 1
        written = {key: row.values.get(key, "") for key in ("berth", "severity", "summary")}
        if not written["severity"] and not written["summary"]:
            # A sheet exported by `export walk-sheet` carries a line per berth with the finding
            # left blank. A line nobody wrote on is a berth that was looked at and was fine.
            continue
        missing = [key for key, value in written.items() if not value]
        if missing:
            raise ValidationError(
                "a line on the sheet is half written", line=row.line, missing=missing
            )
        findings.append(
            FindingInput(
                berth_ref=written["berth"],
                severity=written["severity"],
                summary=written["summary"],
            )
        )
    if lines == 0:
        raise ValidationError("that sheet has no findings on it", path=source)
    return walk_dock(
        connection,
        clock,
        on=on,
        walked_by=walked_by,
        dock_ref=dock_ref,
        note=note,
        findings=findings,
        actor=actor,
    )
