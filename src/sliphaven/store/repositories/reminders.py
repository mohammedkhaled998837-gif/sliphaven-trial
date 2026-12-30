"""The record of chasing an unpaid invoice."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Reminder
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    now_iso,
    require_actor,
    text,
)
from sliphaven.store.repositories.invoices import InvoiceRepository

_COLUMNS = "id, invoice_id, sent_on, channel, note, created_at, level"
CHANNELS = ("email", "post", "phone", "in_person")

#: The ladder the office climbs: a first note, a second, then a final notice.
LADDER = ("first", "second", "final")


def level_name(level: int) -> str:
    """What the office calls the reminder at that step."""
    if 1 <= level <= len(LADDER):
        return LADDER[level - 1]
    return f"step {level}"


def _to_reminder(row: sqlite3.Row) -> Reminder:
    return Reminder(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        sent_on=date.fromisoformat(text(row, "sent_on")),
        channel=text(row, "channel"),
        note=text(row, "note"),
        created_at=text(row, "created_at"),
        level=integer(row, "level"),
    )


class ReminderRepository(Audited):
    def record(
        self,
        *,
        invoice_id: str,
        sent_on: date,
        channel: str,
        note: str,
        actor: str,
    ) -> Reminder:
        """Record that the office wrote to an owner about an unpaid invoice."""
        actor = require_actor(actor)
        invoice = InvoiceRepository(self._connection, self._clock).get(invoice_id)
        if invoice.outstanding.is_zero:
            raise ConflictError("there is nothing to remind anybody about", invoice=invoice.number)
        if sent_on > self._clock.today():
            raise ValidationError(
                "a reminder cannot be dated after today", given=sent_on.isoformat()
            )
        if channel not in CHANNELS:
            raise ValidationError(
                "a reminder needs a known channel", given=channel, known=", ".join(CHANNELS)
            )
        sent = len(self.list_for_invoice(invoice_id))
        if sent >= len(LADDER):
            # A fourth letter is not a fourth warning, it is a decision nobody made:
            # the invoice is suspended, written off, or handed to somebody who can
            # settle it. Saying so here is kinder than sending it and hoping.
            raise ConflictError(
                "the ladder ends at a final notice; suspend the contract or write the invoice off",
                invoice=invoice.number,
                reminders=sent,
            )
        reminder = Reminder(
            id=new_id("rmd", now=self._clock.now()),
            invoice_id=invoice_id,
            sent_on=sent_on,
            channel=channel,
            note=note.strip(),
            created_at=now_iso(self._clock),
            level=sent + 1,
        )
        self._connection.execute(
            "INSERT INTO invoice_reminders (id, invoice_id, sent_on, channel, note, created_at,"
            " level) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                reminder.id,
                reminder.invoice_id,
                reminder.sent_on.isoformat(),
                reminder.channel,
                reminder.note,
                reminder.created_at,
                reminder.level,
            ),
        )
        self.audit(
            "invoice.remind",
            "invoice",
            invoice_id,
            {
                "number": invoice.number,
                "channel": channel,
                "sent_on": sent_on.isoformat(),
                "level": reminder.level,
            },
            actor=actor,
        )
        return reminder

    def list_for_invoice(self, invoice_id: str) -> list[Reminder]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM invoice_reminders WHERE invoice_id = ? ORDER BY sent_on",
            (invoice_id,),
        )
        return [_to_reminder(row) for row in rows]

    def all_reminders(self, *, since: date | None = None) -> list[tuple[Reminder, str]]:
        """Every reminder on file, newest first, with the invoice number it was written about."""
        rows = self._rows(
            "SELECT r.id AS id, r.invoice_id AS invoice_id, r.sent_on AS sent_on,"
            " r.channel AS channel, r.note AS note, r.created_at AS created_at,"
            " r.level AS level, i.number AS number"
            " FROM invoice_reminders r JOIN invoices i ON i.id = r.invoice_id"
            " WHERE (? IS NULL OR r.sent_on >= ?)"
            " ORDER BY r.sent_on DESC, r.created_at DESC",
            (
                None if since is None else since.isoformat(),
                None if since is None else since.isoformat(),
            ),
        )
        return [(_to_reminder(row), text(row, "number")) for row in rows]

    def last_level(self, invoice_id: str) -> int:
        """How far up the ladder the office has gone, 0 when it has not written yet."""
        return len(self.list_for_invoice(invoice_id))

    def last_sent(self, invoice_id: str) -> date | None:
        """The most recent day the office wrote about this invoice."""
        row = self._row(
            "SELECT max(sent_on) AS last FROM invoice_reminders WHERE invoice_id = ?",
            (invoice_id,),
        )
        if row is None:
            return None
        found = row["last"]
        return None if found is None else date.fromisoformat(str(found))
