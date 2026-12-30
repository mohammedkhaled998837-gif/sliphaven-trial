"""One sitting at the desk, working the whole chase list.

The office does not chase one invoice at a time: it opens the list once a week and writes to
everybody on it. Recording that as twenty separate commands is twenty chances to stop halfway and
leave the list out of step with what actually went out. This runs the list in one go, at the step
each invoice has reached, and refuses the ones whose ladder is finished rather than sending a
fourth letter.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reminders import InvoiceToChase, reminders_due
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Reminder
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.reminders import LADDER, ReminderRepository

#: A sitting that writes to more invoices than this is a mail merge, not a desk.
LONGEST_RUN = 200


@dataclass(frozen=True, slots=True)
class Chased:
    """One invoice written about in a sitting, and the step it reached."""

    invoice_id: str
    number: str
    owner_owed: Money
    step: str
    reminder: Reminder | None


@dataclass(frozen=True, slots=True)
class ChaseRun:
    """What a sitting wrote, what it left alone, and what has run out of letters."""

    sent_on: date
    channel: str
    written: tuple[Chased, ...]
    exhausted: tuple[InvoiceToChase, ...]
    dry_run: bool

    @property
    def count(self) -> int:
        return len(self.written)

    @property
    def owed(self) -> Money:
        return Money.sum(item.owner_owed for item in self.written)

    def by_step(self) -> dict[str, int]:
        """How many letters of each step the sitting wrote."""
        totals: dict[str, int] = {}
        for item in self.written:
            totals[item.step] = totals.get(item.step, 0) + 1
        return dict(sorted(totals.items()))


def run_chase(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date,
    channel: str,
    note: str,
    quiet_days: int,
    actor: str,
    dry_run: bool = False,
    limit: int = LONGEST_RUN,
) -> ChaseRun:
    """Write to every invoice due a reminder, at the step each one has reached."""
    clean_channel = channel.strip()
    if not clean_channel:
        raise ValidationError("a chase run needs a channel")
    if limit < 1 or limit > LONGEST_RUN:
        raise ValidationError(
            "a sitting writes to between one and two hundred invoices", given=limit
        )
    due = reminders_due(connection, clock, on=on, quiet_days=quiet_days)
    exhausted = tuple(item for item in due if item.reminders_sent >= len(LADDER))
    open_due = [item for item in due if item.reminders_sent < len(LADDER)][:limit]
    written: list[Chased] = []
    with transaction(connection):
        repository = ReminderRepository(connection, clock)
        for item in open_due:
            step = LADDER[item.reminders_sent]
            reminder = None
            if not dry_run:
                reminder = repository.record(
                    invoice_id=item.invoice.id,
                    sent_on=on,
                    channel=clean_channel,
                    note=note,
                    actor=actor,
                )
            written.append(
                Chased(
                    invoice_id=item.invoice.id,
                    number=item.invoice.number,
                    owner_owed=item.invoice.outstanding,
                    step=step,
                    reminder=reminder,
                )
            )
    return ChaseRun(
        sent_on=on,
        channel=clean_channel,
        written=tuple(written),
        exhausted=exhausted,
        dry_run=dry_run,
    )
