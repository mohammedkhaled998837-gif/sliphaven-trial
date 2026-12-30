"""One sitting at the desk, writing to the owners whose plans have slipped.

A plan is an agreement, and an agreement that is behind gets a letter that says which instalment
slipped and what is next, not the chase ladder's next step. Doing that one invoice at a time is how
half the plans get written to and the other half wait a fortnight. This works the whole set in one
go and leaves the owners keeping to the schedule alone, because chasing them teaches an owner to
stop answering.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reminders import remind_plan
from sliphaven.domain.reports.plans import build_plan_report
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.store.connection import transaction

#: A sitting that writes to more plans than this is a mail merge, not a desk.
LONGEST_RUN = 100


@dataclass(frozen=True, slots=True)
class PlanLetter:
    """One plan written to in a sitting, and what was behind on it."""

    invoice_id: str
    number: str
    slip: Money
    reminder_id: str | None


@dataclass(frozen=True, slots=True)
class PlanRun:
    """What a sitting wrote to the plans, and who it left alone."""

    sent_on: date
    channel: str
    written: tuple[PlanLetter, ...]
    on_track: int
    dry_run: bool

    @property
    def count(self) -> int:
        return len(self.written)

    @property
    def behind(self) -> Money:
        return Money.sum(item.slip for item in self.written)


def run_plan_chase(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date,
    channel: str,
    note: str,
    actor: str,
    dry_run: bool = False,
    limit: int = LONGEST_RUN,
) -> PlanRun:
    """Write to every plan that is behind, once, and leave the ones keeping to it alone."""
    clean_channel = channel.strip()
    if not clean_channel:
        raise ValidationError("a plan run needs a channel")
    if limit < 1 or limit > LONGEST_RUN:
        raise ValidationError("a sitting writes to between one and a hundred plans", given=limit)
    report = build_plan_report(connection, clock, on=on)
    behind = list(report.behind)[:limit]
    written: list[PlanLetter] = []
    with transaction(connection):
        for standing in behind:
            reminder_id = None
            if not dry_run:
                try:
                    made = remind_plan(
                        connection,
                        clock,
                        standing.view.invoice.id,
                        channel=clean_channel,
                        sent_on=on,
                        note=note,
                        actor=actor,
                    )
                except ConflictError:
                    # A plan that came back on track between the report and the letter is not a
                    # failure: there is simply nothing to write about any more.
                    continue
                reminder_id = made.reminder.id
            written.append(
                PlanLetter(
                    invoice_id=standing.view.invoice.id,
                    number=standing.view.invoice.number,
                    slip=standing.view.behind,
                    reminder_id=reminder_id,
                )
            )
    return PlanRun(
        sent_on=on,
        channel=clean_channel,
        written=tuple(written),
        on_track=len(report.rows) - len(report.behind),
        dry_run=dry_run,
    )
