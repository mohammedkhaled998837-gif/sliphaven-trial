"""Berths kept for somebody who has not signed yet."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import BerthHold
from sliphaven.store.repositories.common import (
    Audited,
    opt_text,
    require_actor,
    text,
    update_row,
)

_COLUMNS = "id, berth_id, holder, contact, held_from, held_until, released_on, created_at"

#: A hold longer than a season is a booking nobody wrote down.
LONGEST_HOLD_DAYS = 90


def _to_hold(row: sqlite3.Row) -> BerthHold:
    released = opt_text(row, "released_on")
    return BerthHold(
        id=text(row, "id"),
        berth_id=text(row, "berth_id"),
        holder=text(row, "holder"),
        contact=opt_text(row, "contact"),
        period=DateRange(
            date.fromisoformat(text(row, "held_from")),
            date.fromisoformat(text(row, "held_until")),
        ),
        released_on=date.fromisoformat(released) if released else None,
        created_at=text(row, "created_at"),
    )


class BerthHoldRepository(Audited):
    def create(
        self,
        *,
        berth_id: str,
        holder: str,
        contact: str | None,
        period: DateRange,
        actor: str,
    ) -> BerthHold:
        """Keep a berth for somebody until the day the hold runs out."""
        actor = require_actor(actor)
        clean = holder.strip()
        if len(clean) < 2:
            raise ValidationError("a hold needs the name of who it is for", given=clean)
        if period.days < 1:
            raise ValidationError("a hold has to cover at least one day", given=str(period))
        if period.days > LONGEST_HOLD_DAYS:
            raise ValidationError(
                "a hold that long is a contract somebody forgot to write",
                given=period.days,
                longest=LONGEST_HOLD_DAYS,
            )
        hold = BerthHold(
            id=new_id("hold", now=self._clock.now()),
            berth_id=berth_id,
            holder=clean,
            contact=(contact or "").strip() or None,
            period=period,
            released_on=None,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO berth_holds (id, berth_id, holder, contact, held_from, held_until,"
            " released_on, created_at) VALUES (?, ?, ?, ?, ?, ?, NULL, ?)",
            (
                hold.id,
                hold.berth_id,
                hold.holder,
                hold.contact,
                hold.period.start.isoformat(),
                hold.period.end.isoformat(),
                hold.created_at,
            ),
        )
        self.audit(
            "berth.hold",
            "berth",
            berth_id,
            {"holder": clean, "until": hold.period.end.isoformat()},
            actor=actor,
        )
        return hold

    def get(self, hold_id: str) -> BerthHold:
        row = self._row(f"SELECT {_COLUMNS} FROM berth_holds WHERE id = ?", (hold_id,))
        if row is None:
            raise NotFoundError("no hold with that id", hold=hold_id)
        return _to_hold(row)

    def live(self, *, on: date) -> list[BerthHold]:
        """Every hold still standing on a day, soonest to run out first."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM berth_holds"
            " WHERE released_on IS NULL AND held_until > ?"
            " ORDER BY held_until, holder",
            (on.isoformat(),),
        )
        return [_to_hold(row) for row in rows]

    def for_berth(self, berth_id: str, *, on: date) -> list[BerthHold]:
        """The holds on one berth that are still standing on a day."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM berth_holds"
            " WHERE berth_id = ? AND released_on IS NULL AND held_until > ?"
            " ORDER BY held_until",
            (berth_id, on.isoformat()),
        )
        return [_to_hold(row) for row in rows]

    def extend(self, hold_id: str, until: date, *, actor: str) -> BerthHold:
        """Keep the berth a few more days, because the survey moved or the owner asked for time.

        A hold that runs out on Friday and a survey booked for Monday is the normal case. Extending
        keeps the same promise with the same name on it, so the berth stays spoken for instead of
        coming free over the weekend for somebody who happened to ask.
        """
        actor = require_actor(actor)
        hold = self.get(hold_id)
        if hold.released_on is not None:
            raise ValidationError("that hold has already been released", hold=hold_id)
        if until <= hold.period.end:
            raise ValidationError(
                "an extension has to move the last day out",
                current=hold.period.end.isoformat(),
                given=until.isoformat(),
            )
        if (until - hold.period.start).days > LONGEST_HOLD_DAYS:
            raise ValidationError(
                "a hold that long is a contract somebody forgot to write",
                given=(until - hold.period.start).days,
                longest=LONGEST_HOLD_DAYS,
            )
        update_row(
            self._connection,
            "berth_holds",
            key={"id": hold_id},
            values={"held_until": until.isoformat()},
        )
        self.audit(
            "berth.hold.extend",
            "berth",
            hold.berth_id,
            {"holder": hold.holder, "was": hold.period.end.isoformat(), "now": until.isoformat()},
            actor=actor,
        )
        return self.get(hold_id)

    def release(self, hold_id: str, *, on: date, actor: str) -> BerthHold:
        """Give a held berth back before the hold runs out."""
        actor = require_actor(actor)
        hold = self.get(hold_id)
        if hold.released_on is not None:
            raise ValidationError("that hold has already been released", hold=hold_id)
        update_row(
            self._connection,
            "berth_holds",
            key={"id": hold_id},
            values={"released_on": on.isoformat()},
        )
        self.audit(
            "berth.hold.release",
            "berth",
            hold.berth_id,
            {"holder": hold.holder, "on": on.isoformat()},
            actor=actor,
        )
        return self.get(hold_id)
