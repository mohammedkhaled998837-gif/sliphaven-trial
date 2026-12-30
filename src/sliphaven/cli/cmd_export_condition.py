"""The condition sheet: what is standing on the yard, for the contractor and the season review."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.condition import build_condition_report
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.inspections import (
    FindingNoteRepository,
    FindingRepository,
    InspectionRepository,
)


@export.command("berth-condition")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def berth_condition_export(context: AppContext, destination: str) -> None:
    """Write everything the dock walks left standing, worst first.

    The sheet the yard hands the contractor: what is wrong, on which berth, how urgent and how long
    it has been standing. A job raised off this sheet carries the finding's own words.
    """
    found = build_condition_report(context.connection, context.clock)
    notes = FindingNoteRepository(context.connection, context.clock)
    rows = [
        [
            row.berth_code,
            row.dock_code,
            row.finding.severity,
            row.finding.summary,
            row.finding.raised_on.isoformat(),
            str(row.finding.days_open),
            row.finding.work_order_id or "",
            str(row.finding.times_back),
            str(len(notes.for_finding(row.finding.id))),
            row.finding.id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "berth",
            "dock",
            "severity",
            "finding",
            "raised_on",
            "days_open",
            "work_order",
            "times_back",
            "notes",
            "id",
        ],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "findings": len(rows),
            "urgent": found.urgent,
            "oldest_days": found.oldest,
        },
        f"{len(rows)} finding(s) written to {path}; {found.urgent} urgent",
    )


@export.command("inspection-walks")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def inspection_walks_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the walks of a window, each with what it found and what is still standing.

    The season's record of the pontoon being looked at: who went round, on which day, and what each
    walk left behind. It is what the office reaches for when an insurer asks whether the yard walks
    its docks, and the standing column is how much of it was never fixed.
    """
    walks = InspectionRepository(context.connection, context.clock).between(start, end)
    findings = FindingRepository(context.connection, context.clock)
    berths = BerthRepository(context.connection, context.clock)
    rows = []
    for walk in walks:
        found = findings.for_inspection(walk.id)
        codes = sorted({berths.get(record.berth_id).code for record in found})
        rows.append(
            [
                walk.walked_on.isoformat(),
                walk.walked_by,
                walk.dock_id or "",
                str(len(found)),
                str(sum(1 for record in found if record.severity == "urgent")),
                str(sum(1 for record in found if record.open)),
                " ".join(codes),
                walk.note or "",
                walk.id,
            ]
        )
    path = Path(destination)
    write_csv(
        path,
        ["walked_on", "by", "dock", "findings", "urgent", "standing", "berths", "note", "id"],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "walks": len(rows),
            "findings": sum(int(row[3]) for row in rows),
            "standing": sum(int(row[5]) for row in rows),
        },
        f"{len(rows)} walk(s) written to {path}",
    )
