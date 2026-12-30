"""The dock walk: what somebody found on the pontoons, and what is still standing."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, table
from sliphaven.domain.inspections import (
    FindingInput,
    close_finding,
    raise_job_for_finding,
    reopen_finding,
    walk_dock,
    walk_from_sheet,
)
from sliphaven.money import Money
from sliphaven.spec.entities import Finding
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.inspections import (
    FindingRepository,
    InspectionRepository,
)


def register(root: click.Group) -> None:
    """Attach the walk and the findings to the berth group the other module created."""
    group = root.commands.get("berth")
    if not isinstance(group, click.Group):
        raise RuntimeError("the berth group has to be registered before its inspections")
    group.add_command(inspect)
    group.add_command(inspect_sheet)
    group.add_command(inspection)
    group.add_command(finding)
    from sliphaven.cli import cmd_berth_finding

    findings = group.commands.get("finding")
    if not isinstance(findings, click.Group):
        raise RuntimeError("the finding group has to be registered before its notes")
    cmd_berth_finding.attach(findings)


def _payload(record: Finding, berth_code: str) -> dict[str, object]:
    return {
        "id": record.id,
        "berth": record.berth_id,
        "berth_code": berth_code,
        "severity": record.severity,
        "summary": record.summary,
        "raised_on": record.raised_on.isoformat(),
        "closed_on": None if record.closed_on is None else record.closed_on.isoformat(),
        "work_order": record.work_order_id,
        "closed_note": record.closed_note or None,
        "days_open": record.days_open,
        "open": record.open,
        "times_back": record.times_back,
        "reopened_on": None if record.reopened_on is None else record.reopened_on.isoformat(),
        "reopen_note": record.reopen_note or None,
    }


@click.command("inspect")
@click.option("--by", "walked_by", required=True, help="Who walked the dock.")
@click.option("--dock", "dock_ref", default=None, help="Only this dock.")
@click.option("--on", "walked_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--note", default="", help="What the walk was for, in a line.")
@click.option(
    "--finding",
    "findings",
    multiple=True,
    help="BERTH:SEVERITY:SUMMARY, repeatable. Severity is note, watch or urgent.",
)
@click.pass_obj
def inspect(
    context: AppContext,
    walked_by: str,
    dock_ref: str | None,
    walked_on: date | None,
    note: str,
    findings: tuple[str, ...],
) -> None:
    """Record a walk round the pontoons and everything it found.

    A finding stands until somebody closes it: recorded on a pad it is lost by Friday, and the cleat
    is still loose in August when a boat pulls it out.
    """
    walk = walk_dock(
        context.connection,
        context.clock,
        on=walked_on or context.clock.today(),
        walked_by=walked_by,
        dock_ref=dock_ref,
        note=note,
        findings=[_finding_input(raw) for raw in findings],
        actor=context.require_actor(),
    )
    berths = BerthRepository(context.connection, context.clock)
    body = (
        table(
            ["berth", "severity", "finding"],
            [
                [berths.get(found.berth_id).code, found.severity, found.summary]
                for found in walk.findings
            ],
        )
        + f"\nwalk {walk.inspection.id} by {walk.inspection.walked_by} on "
        f"{walk.inspection.walked_on}: {walk.count} finding(s), {walk.urgent} urgent"
        if walk.findings
        else f"walk {walk.inspection.id}: nothing found on {walk.inspection.walked_on}"
    )
    context.emit(
        {
            "inspection": walk.inspection.id,
            "id": walk.inspection.id,
            "walked_on": walk.inspection.walked_on.isoformat(),
            "walked_by": walk.inspection.walked_by,
            "count": walk.count,
            "urgent": walk.urgent,
            "findings": [
                _payload(found, berths.get(found.berth_id).code) for found in walk.findings
            ],
        },
        body,
    )


@click.command("inspect-sheet")
@click.argument("source", type=click.Path(exists=True, path_type=str))
@click.option("--by", "walked_by", required=True, help="Who walked the dock.")
@click.option("--dock", "dock_ref", default=None, help="Only this dock.")
@click.option("--on", "walked_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--note", default="", help="What the walk was for, in a line.")
@click.pass_obj
def inspect_sheet(
    context: AppContext,
    source: str,
    walked_by: str,
    dock_ref: str | None,
    walked_on: date | None,
    note: str,
) -> None:
    """Record a walk from the sheet somebody typed on the pontoon.

    The sheet needs `berth`, `severity` and `summary` columns, one row per finding. The whole sheet
    goes in as one walk or not at all: a walk of twenty findings keyed in one at a time is how nine
    of them end up on the record.
    """
    walk = walk_from_sheet(
        context.connection,
        context.clock,
        source,
        on=walked_on or context.clock.today(),
        walked_by=walked_by,
        dock_ref=dock_ref,
        note=note,
        actor=context.require_actor(),
    )
    berths = BerthRepository(context.connection, context.clock)
    context.emit(
        {
            "inspection": walk.inspection.id,
            "id": walk.inspection.id,
            "walked_on": walk.inspection.walked_on.isoformat(),
            "count": walk.count,
            "urgent": walk.urgent,
            "findings": [
                _payload(found, berths.get(found.berth_id).code) for found in walk.findings
            ],
        },
        f"walk {walk.inspection.id}: {walk.count} finding(s) from {source}, {walk.urgent} urgent",
    )


@click.group("inspection")
def inspection() -> None:
    """The walks that have been done."""


@inspection.command("show")
@click.argument("inspection_id")
@click.pass_obj
def inspection_show(context: AppContext, inspection_id: str) -> None:
    """One walk in full: who went round, on which day, and everything it found.

    The record the office reads when a boat is damaged and somebody asks when the pontoon was last
    looked at, and the one the contractor reads before quoting: the findings come back worst first
    with their ids, so a job raised off the walk carries the finding's own words.
    """
    walk = InspectionRepository(context.connection, context.clock).get(inspection_id)
    found = FindingRepository(context.connection, context.clock).for_inspection(walk.id)
    berths = BerthRepository(context.connection, context.clock)
    codes = {record.berth_id: berths.get(record.berth_id).code for record in found}
    body = (
        table(
            ["berth", "severity", "raised", "closed", "finding"],
            [
                [
                    codes.get(record.berth_id, "?"),
                    record.severity,
                    record.raised_on.isoformat(),
                    "open" if record.open else record.closed_on.isoformat(),  # type: ignore[union-attr]
                    record.summary,
                ]
                for record in found
            ],
        )
        + f"\nwalk {walk.id} by {walk.walked_by} on {walk.walked_on.isoformat()}:"
        f" {len(found)} finding(s)"
        if found
        else f"walk {walk.id} by {walk.walked_by} on {walk.walked_on.isoformat()} found nothing"
    )
    context.emit(
        {
            "id": walk.id,
            "on": walk.walked_on.isoformat(),
            "by": walk.walked_by,
            "dock": walk.dock_id,
            "note": walk.note or None,
            "count": len(found),
            "urgent": sum(1 for record in found if record.severity == "urgent"),
            "open": sum(1 for record in found if record.open),
            "findings": [_payload(record, codes.get(record.berth_id, "?")) for record in found],
        },
        body,
    )


@inspection.command("list")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--by", "walker", default=None, help="Only the walks one person did.")
@click.option("--dock", "dock_ref", default=None, help="Only the walks of one pontoon.")
@click.pass_obj
def inspection_list(
    context: AppContext, start: date, end: date, walker: str | None, dock_ref: str | None
) -> None:
    """Every walk in a window, with what each one found.

    `--by` narrows it to one person's walks, which is what answers "what did the Saturday man
    find"; `--dock` narrows it to one pontoon. A walk of the whole yard covers every dock, so it
    stays in the list whichever dock is asked for.
    """
    walks = InspectionRepository(context.connection, context.clock).between(start, end)
    if walker is not None:
        walks = [walk for walk in walks if walk.walked_by.lower() == walker.strip().lower()]
    if dock_ref is not None:
        on_dock = DockRepository(context.connection, context.clock).resolve(dock_ref).id
        walks = [walk for walk in walks if walk.dock_id in (None, on_dock)]
    findings = FindingRepository(context.connection, context.clock)
    counted = [
        (
            walk,
            [
                found
                for found in findings.between(
                    walk.walked_on, date.fromordinal(walk.walked_on.toordinal() + 1)
                )
                if found.inspection_id == walk.id
            ],
        )
        for walk in walks
    ]
    body = (
        table(
            ["on", "by", "findings", "urgent"],
            [
                [
                    walk.walked_on.isoformat(),
                    walk.walked_by,
                    str(len(found)),
                    str(sum(1 for record in found if record.severity == "urgent")),
                ]
                for walk, found in counted
            ],
        )
        if walks
        else f"nobody walked the dock between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": len(walks),
            "walks": [
                {
                    "id": walk.id,
                    "on": walk.walked_on.isoformat(),
                    "by": walk.walked_by,
                    "dock": walk.dock_id,
                    "note": walk.note or None,
                }
                for walk in walks
            ],
        },
        body,
    )


@click.group("finding")
def finding() -> None:
    """What a walk found, and what is still standing."""


@finding.command("list")
@click.option("--berth", "berth_ref", default=None, help="Only one berth.")
@click.option("--dock", "dock_ref", default=None, help="Only the berths on one pontoon.")
@click.option("--all", "every", is_flag=True, help="Include the ones already closed.")
@click.pass_obj
def finding_list(
    context: AppContext, berth_ref: str | None, dock_ref: str | None, every: bool
) -> None:
    """Everything still standing, worst first, or every finding on one berth or pontoon."""
    repository = FindingRepository(context.connection, context.clock)
    if berth_ref is None:
        found = repository.open_findings()
    else:
        found = repository.for_berth(resolve.berth(context.connection, context.clock, berth_ref).id)
        if not every:
            found = [record for record in found if record.open]
    if dock_ref is not None:
        # A contractor sent to one pontoon reads the list of that pontoon, not the yard.
        on_dock = {
            berth.id
            for berth in BerthRepository(context.connection, context.clock).list_all(
                dock_id=DockRepository(context.connection, context.clock).resolve(dock_ref).id
            )
        }
        found = [record for record in found if record.berth_id in on_dock]
    berths = BerthRepository(context.connection, context.clock)
    body = (
        table(
            ["berth", "severity", "raised", "days", "finding"],
            [
                [
                    berths.get(record.berth_id).code,
                    record.severity,
                    record.raised_on.isoformat(),
                    str(record.days_open),
                    record.summary
                    + (f" (back {record.times_back}x)" if record.came_back else "")
                    + ("" if record.open else " (closed)"),
                ]
                for record in found
            ],
        )
        if found
        else "nothing is standing"
    )
    context.emit(
        {
            "count": len(found),
            "findings": [_payload(record, berths.get(record.berth_id).code) for record in found],
        },
        body,
    )


@finding.command("close")
@click.argument("finding_id")
@click.option("--note", default="", help="What was done.")
@click.option("--work", "work_order_ref", default=None, help="The job that fixed it.")
@click.option("--on", "closed_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def finding_close(
    context: AppContext,
    finding_id: str,
    note: str,
    work_order_ref: str | None,
    closed_on: date | None,
) -> None:
    """Close a finding, saying what was done or which job fixed it."""
    closed = close_finding(
        context.connection,
        context.clock,
        finding_id,
        on=closed_on or context.clock.today(),
        note=note,
        work_order_ref=work_order_ref,
        actor=context.require_actor(),
    )
    berth = BerthRepository(context.connection, context.clock).get(closed.berth_id)
    context.emit(
        _payload(closed, berth.code),
        f"{berth.code} closed on {closed.closed_on}: {closed.closed_note or 'fixed'}",
    )


@finding.command("reopen")
@click.argument("finding_id")
@click.option("--note", "note", required=True, help="Why it is back.")
@click.option("--on", "reopened_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def finding_reopen(
    context: AppContext,
    finding_id: str,
    note: str,
    reopened_on: date | None,
) -> None:
    """Put a closed finding back on the standing list, saying why it came back.

    The cleat tightened in June is loose again by August, and closing it a second time with no trace
    of the first is how a bad repair looks like two unrelated pieces of bad luck. The count of times
    back is the argument for replacing the thing instead of tightening it again.
    """
    back = reopen_finding(
        context.connection,
        context.clock,
        finding_id,
        on=reopened_on or context.clock.today(),
        note=note,
        actor=context.require_actor(),
    )
    berth = BerthRepository(context.connection, context.clock).get(back.berth_id)
    context.emit(
        _payload(back, berth.code),
        f'{berth.code}: "{back.summary}" is back for the {back.times_back} time(s):'
        f" {back.reopen_note}",
    )


def _finding_input(raw: str) -> FindingInput:
    """Read one BERTH:SEVERITY:SUMMARY argument."""
    parts = raw.split(":", 2)
    if len(parts) != 3 or not all(part.strip() for part in parts):
        raise click.BadParameter("a finding reads BERTH:SEVERITY:SUMMARY")
    return FindingInput(
        berth_ref=parts[0].strip(), severity=parts[1].strip(), summary=parts[2].strip()
    )


@finding.command("work")
@click.argument("finding_id")
@click.option("--contractor", default=None, help="Who is doing it.")
@click.option("--due", "due_on", default=None, type=DateParam(), help="When it has to be done by.")
@click.option("--estimate", default=None, type=MoneyParam(), help="What it is expected to cost.")
@click.option("--on", "opened_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def finding_work(
    context: AppContext,
    finding_id: str,
    contractor: str | None,
    due_on: date | None,
    estimate: Money | None,
    opened_on: date | None,
) -> None:
    """Raise a work order for a finding and link it, so the cleat is not fixed twice.

    The job carries the finding's own words, the berth it was found on and how urgent it is. The
    finding stays open until the job is done: a work order raised is not the same as a cleat fixed.
    """
    raised = raise_job_for_finding(
        context.connection,
        context.clock,
        finding_id,
        on=opened_on or context.clock.today(),
        contractor=contractor,
        due_on=due_on,
        estimate=estimate,
        actor=context.require_actor(),
    )
    berth = BerthRepository(context.connection, context.clock).get(raised.finding.berth_id)
    context.emit(
        {
            **_payload(raised.finding, berth.code),
            "work_order": raised.work_order.id,
            "contractor": raised.work_order.contractor,
            "due_on": None
            if raised.work_order.due_on is None
            else raised.work_order.due_on.isoformat(),
        },
        f'{berth.code}: job {raised.work_order.id} raised for "{raised.finding.summary}"',
    )
