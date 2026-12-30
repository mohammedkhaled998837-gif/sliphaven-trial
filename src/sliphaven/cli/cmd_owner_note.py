"""What the office was told about an owner, kept where the next person will see it."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.owner_notes import OwnerNoteRepository


def register(root: click.Group) -> None:
    """Attach the note commands to the owner group."""
    group = root.commands.get("owner")
    if not isinstance(group, click.Group):
        raise RuntimeError("the owner group has to be registered before its notes")
    group.add_command(note)


@click.group("note")
def note() -> None:
    """Notes against an owner: what was said, and when."""


@note.command("add")
@click.argument("owner")
@click.argument("body")
@click.option("--on", "noted_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option(
    "--follow-up",
    "due_on",
    default=None,
    type=DateParam(),
    help="The day somebody has to come back to this note.",
)
@click.pass_obj
def add(
    context: AppContext, owner: str, body: str, noted_on: date | None, due_on: date | None
) -> None:
    """Write a note against an owner, with the day somebody has to come back to it.

    A promise to pay on Friday, a complaint about the shower block, a change of address that has
    not reached the post: the note is what the next person to open the account needs to know. A
    note with `--follow-up` is also work: it comes back on `owner note due` on that day, so "ring
    him back in March" is a call somebody makes rather than a sentence nobody reads again.
    """
    record = resolve.owner(context.connection, context.clock, owner)
    written = OwnerNoteRepository(context.connection, context.clock).add(
        owner_id=record.id,
        noted_on=noted_on or context.clock.today(),
        body=body,
        actor=context.require_actor(),
        due_on=due_on,
    )
    context.emit(
        {
            "id": written.id,
            "owner": record.id,
            "owner_name": record.name,
            "noted_on": written.noted_on.isoformat(),
            "author": written.author,
            "body": written.body,
            "due_on": None if written.due_on is None else written.due_on.isoformat(),
        },
        f"note {written.id} written against {record.name}"
        + ("" if written.due_on is None else f", follow up on {written.due_on.isoformat()}"),
    )


@note.command("list")
@click.argument("owner")
@click.pass_obj
def list_notes(context: AppContext, owner: str) -> None:
    """Every note against one owner, newest first."""
    record = resolve.owner(context.connection, context.clock, owner)
    notes = OwnerNoteRepository(context.connection, context.clock).for_owner(record.id)
    body = (
        table(
            ["when", "who", "note", "follow up"],
            [
                [
                    item.noted_on.isoformat(),
                    item.author,
                    item.body,
                    "none"
                    if item.due_on is None
                    else item.due_on.isoformat() + (" (done)" if item.done_on else ""),
                ]
                for item in notes
            ],
        )
        if notes
        else f"nothing was written about {record.name}"
    )
    context.emit(
        {
            "owner": record.id,
            "owner_name": record.name,
            "count": len(notes),
            "notes": [
                {
                    "id": item.id,
                    "noted_on": item.noted_on.isoformat(),
                    "author": item.author,
                    "body": item.body,
                    "pinned": item.pinned,
                    "due_on": None if item.due_on is None else item.due_on.isoformat(),
                    "done_on": None if item.done_on is None else item.done_on.isoformat(),
                }
                for item in notes
            ],
        },
        body,
    )


@note.command("due")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--within",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Include the follow-ups coming in the next few days.",
)
@click.option("--owner", "owner_ref", default=None, help="Only this account's promises.")
@click.pass_obj
def due(context: AppContext, as_of: date | None, within: int, owner_ref: str | None) -> None:
    """The follow-ups that have come, oldest first, whoever they belong to.

    "Ring him back in March" written in a note is lost by April. This is the list of what the
    office said it would come back to, with the account it belongs to, so the calls are a list on
    the desk rather than a thing somebody has to remember. `--owner` answers the other question:
    what does the office owe this one account.
    """
    today = as_of or context.clock.today()
    found = OwnerNoteRepository(context.connection, context.clock).due(on=today, within=within)
    if owner_ref is not None:
        wanted = resolve.owner(context.connection, context.clock, owner_ref).id
        found = [(note, name) for note, name in found if note.owner_id == wanted]
    body = (
        table(
            ["due", "owner", "note", "id"],
            [
                [
                    item.due_on.isoformat() if item.due_on else "-",
                    name,
                    item.body,
                    item.id,
                ]
                for item, name in found
            ],
        )
        + f"\n{len(found)} follow-up(s) due by {date.fromordinal(today.toordinal() + within)}"
        if found
        else "nothing is waiting to be followed up"
    )
    context.emit(
        {
            "on": today.isoformat(),
            "within_days": within,
            "count": len(found),
            "follow_ups": [
                {
                    "id": item.id,
                    "owner": item.owner_id,
                    "owner_name": name,
                    "due_on": None if item.due_on is None else item.due_on.isoformat(),
                    "noted_on": item.noted_on.isoformat(),
                    "body": item.body,
                }
                for item, name in found
            ],
        },
        body,
    )


@note.command("done")
@click.argument("note_id")
@click.option("--on", "done_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def done(context: AppContext, note_id: str, done_on: date | None) -> None:
    """Mark a note's follow-up as done, on the day it was actually done.

    The note stays on the account: what the office promised and when it came back to it are the same
    record, and the day it was done is what says whether the yard keeps its promises.
    """
    finished = OwnerNoteRepository(context.connection, context.clock).finish(
        note_id, on=done_on or context.clock.today(), actor=context.require_actor()
    )
    context.emit(
        {
            "id": finished.id,
            "owner": finished.owner_id,
            "due_on": None if finished.due_on is None else finished.due_on.isoformat(),
            "done_on": None if finished.done_on is None else finished.done_on.isoformat(),
        },
        f"follow-up on note {finished.id} done on {finished.done_on}",
    )


@note.command("amend")
@click.argument("note_id")
@click.argument("body")
@click.pass_obj
def amend(context: AppContext, note_id: str, body: str) -> None:
    """Rewrite what a note says, with the old wording kept in the audit trail.

    A note written in a hurry, a figure that turned out to be the deposit rather than the balance:
    the note stays where it is on the account and only its wording changes.
    """
    written = OwnerNoteRepository(context.connection, context.clock).amend(
        note_id=note_id, body=body, actor=context.require_actor()
    )
    context.emit(
        {
            "id": written.id,
            "owner": written.owner_id,
            "noted_on": written.noted_on.isoformat(),
            "author": written.author,
            "body": written.body,
        },
        f"note {written.id} now reads: {written.body}",
    )


@note.command("remove")
@click.argument("note_id")
@click.pass_obj
def remove(context: AppContext, note_id: str) -> None:
    """Take a note off the account.

    Wrong owner, written twice, or settled long ago: the note goes and the audit trail keeps the
    fact that it was written and taken back, so nothing disappears without a trace.
    """
    gone = OwnerNoteRepository(context.connection, context.clock).remove(
        note_id=note_id, actor=context.require_actor()
    )
    context.emit(
        {"id": gone.id, "owner": gone.owner_id, "removed": True},
        f"note {gone.id} taken off the account",
    )


@note.command("find")
@click.argument("needle")
@click.option("--limit", default=20, show_default=True, type=click.IntRange(1, 200))
@click.pass_obj
def find(context: AppContext, needle: str, limit: int) -> None:
    """Every note that mentions a word, whichever account it was written against.

    "What did we promise about the shower block" is a question the office asks with no idea which
    owner it was about. The search reads every note on file and answers with the owner beside each
    line, newest first.
    """
    found = OwnerNoteRepository(context.connection, context.clock).search(needle, limit=limit)
    body = (
        table(
            ["when", "owner", "who", "note"],
            [[item.noted_on.isoformat(), name, item.author, item.body] for item, name in found],
        )
        if found
        else f"nothing on file mentions {needle}"
    )
    context.emit(
        {
            "needle": needle,
            "count": len(found),
            "notes": [
                {
                    "id": item.id,
                    "owner": item.owner_id,
                    "owner_name": name,
                    "noted_on": item.noted_on.isoformat(),
                    "author": item.author,
                    "body": item.body,
                    "pinned": item.pinned,
                    "due_on": None if item.due_on is None else item.due_on.isoformat(),
                    "done_on": None if item.done_on is None else item.done_on.isoformat(),
                }
                for item, name in found
            ],
        },
        body,
    )


@note.command("pin")
@click.argument("note_id")
@click.pass_obj
def pin(context: AppContext, note_id: str) -> None:
    """Lift a note to the top of the account.

    Some notes are for whoever answers the phone rather than for the next reader of the history: do
    not take a cheque, the berth is sublet, the owner asked not to be rung on Fridays. A pin lifts
    one without changing the day it was written, so the history stays the history.
    """
    written = OwnerNoteRepository(context.connection, context.clock).pin(
        note_id, pinned=True, actor=context.require_actor()
    )
    context.emit(
        {"id": written.id, "owner": written.owner_id, "pinned": written.pinned},
        f"note {written.id} pinned to the top of the account",
    )


@note.command("unpin")
@click.argument("note_id")
@click.pass_obj
def unpin(context: AppContext, note_id: str) -> None:
    """Put a pinned note back where its date puts it."""
    written = OwnerNoteRepository(context.connection, context.clock).pin(
        note_id, pinned=False, actor=context.require_actor()
    )
    context.emit(
        {"id": written.id, "owner": written.owner_id, "pinned": written.pinned},
        f"note {written.id} back in date order",
    )
