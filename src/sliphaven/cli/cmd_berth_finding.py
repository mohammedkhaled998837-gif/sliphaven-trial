"""One finding read back in full, and what came back about it while it stood."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.cmd_berth_inspection import _payload
from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.inspections import FindingNoteRepository, FindingRepository


def attach(finding: click.Group) -> None:
    """Attach the notes and the reading to the finding group the other module created."""
    finding.add_command(finding_note)
    finding.add_command(finding_show)


@click.command("note")
@click.argument("finding_id")
@click.argument("body")
@click.option("--on", "noted_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def finding_note(context: AppContext, finding_id: str, body: str, noted_on: date | None) -> None:
    """Write down what came back about a finding, without closing it.

    A finding stands for weeks and the office rings the contractor twice a week about it: "the cleat
    is ordered, Tuesday" is the answer the owner asks for at the gate, and it lives in somebody's
    memory until it does not. The note is not the closure: a finding with six notes on it and no
    closure is a finding nobody has fixed, and the notes say why.
    """
    written = FindingNoteRepository(context.connection, context.clock).add(
        finding_id,
        on=noted_on or context.clock.today(),
        body=body,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "id": written.id,
            "finding": written.finding_id,
            "noted_on": written.noted_on.isoformat(),
            "author": written.author,
            "body": written.body,
        },
        f"note {written.id} written against finding {written.finding_id}",
    )


@click.command("show")
@click.argument("finding_id")
@click.pass_obj
def finding_show(context: AppContext, finding_id: str) -> None:
    """One finding in full: what it is, how long it has stood, and everything said about it."""
    record = FindingRepository(context.connection, context.clock).get(finding_id)
    berth = BerthRepository(context.connection, context.clock).get(record.berth_id)
    notes = FindingNoteRepository(context.connection, context.clock).for_finding(record.id)
    body = (
        f'{berth.code} {record.severity}: "{record.summary}" raised {record.raised_on.isoformat()}'
        + (
            "\n"
            + table(
                ["when", "who", "note"],
                [[note.noted_on.isoformat(), note.author, note.body] for note in notes],
            )
            if notes
            else "\nnothing has been said about it yet"
        )
    )
    context.emit(
        {
            **_payload(record, berth.code),
            "notes": [
                {
                    "id": note.id,
                    "noted_on": note.noted_on.isoformat(),
                    "author": note.author,
                    "body": note.body,
                }
                for note in notes
            ],
        },
        body,
    )
