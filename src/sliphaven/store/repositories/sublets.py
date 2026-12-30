"""Berths lent to a guest for a few nights, and the marina's share of what they paid."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Sublet
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_text,
    require_actor,
    text,
    update_row,
)

_COLUMNS = (
    "id, contract_id, guest, contact, start_date, end_date, nightly_cents, share_bps,"
    " cancelled_on, created_at"
)

#: A sublet longer than this is a contract the holder should have signed themselves.
LONGEST_SUBLET_DAYS = 90


def _to_sublet(row: sqlite3.Row) -> Sublet:
    cancelled = opt_text(row, "cancelled_on")
    return Sublet(
        id=text(row, "id"),
        contract_id=text(row, "contract_id"),
        guest=text(row, "guest"),
        contact=opt_text(row, "contact"),
        period=DateRange(
            date.fromisoformat(text(row, "start_date")),
            date.fromisoformat(text(row, "end_date")),
        ),
        nightly=Money(integer(row, "nightly_cents")),
        share_bps=integer(row, "share_bps"),
        cancelled_on=date.fromisoformat(cancelled) if cancelled else None,
        created_at=text(row, "created_at"),
    )


class SubletRepository(Audited):
    def create(
        self,
        *,
        contract_id: str,
        guest: str,
        contact: str | None,
        period: DateRange,
        nightly: Money,
        share_bps: int,
        actor: str,
    ) -> Sublet:
        """Write down a berth lent to a guest, inside the season it belongs to."""
        actor = require_actor(actor)
        clean = guest.strip()
        if len(clean) < 2:
            raise ValidationError("a sublet needs the name of who is on the berth", given=clean)
        if period.days < 1:
            raise ValidationError("a sublet covers at least one night", given=str(period))
        if period.days > LONGEST_SUBLET_DAYS:
            raise ValidationError(
                "a sublet that long is a contract the holder should have signed",
                given=period.days,
                longest=LONGEST_SUBLET_DAYS,
            )
        if nightly.is_negative:
            raise ValidationError("a nightly rate cannot be negative", given=str(nightly))
        if not 0 <= share_bps <= 10_000:
            raise ValidationError("a share is between nothing and all of it", given=share_bps)
        if self.overlapping(contract_id, period) is not None:
            raise ConflictError(
                "the berth is already lent to somebody over those nights", contract=contract_id
            )
        sublet = Sublet(
            id=new_id("sbl", now=self._clock.now()),
            contract_id=contract_id,
            guest=clean,
            contact=(contact or "").strip() or None,
            period=period,
            nightly=nightly,
            share_bps=share_bps,
            cancelled_on=None,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO sublets (id, contract_id, guest, contact, start_date, end_date,"
            " nightly_cents, share_bps, cancelled_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
            (
                sublet.id,
                sublet.contract_id,
                sublet.guest,
                sublet.contact,
                sublet.period.start.isoformat(),
                sublet.period.end.isoformat(),
                sublet.nightly.cents,
                sublet.share_bps,
                sublet.created_at,
            ),
        )
        self.audit(
            "contract.sublet",
            "contract",
            contract_id,
            {"guest": clean, "from": sublet.period.start.isoformat(), "nights": sublet.nights},
            actor=actor,
        )
        return sublet

    def get(self, sublet_id: str) -> Sublet:
        row = self._row(f"SELECT {_COLUMNS} FROM sublets WHERE id = ?", (sublet_id,))
        if row is None:
            raise NotFoundError("no sublet with that id", sublet=sublet_id)
        return _to_sublet(row)

    def for_contract(self, contract_id: str) -> list[Sublet]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM sublets WHERE contract_id = ? ORDER BY start_date, created_at",
            (contract_id,),
        )
        return [_to_sublet(row) for row in rows]

    def between(self, start: date, end: date) -> list[Sublet]:
        """Every sublet that touches a window, earliest first."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM sublets WHERE end_date > ? AND start_date < ?"
            " ORDER BY start_date, created_at",
            (start.isoformat(), end.isoformat()),
        )
        return [_to_sublet(row) for row in rows]

    def overlapping(self, contract_id: str, period: DateRange) -> Sublet | None:
        """The live sublet on the same contract that shares a night with this one, if any."""
        row = self._row(
            f"SELECT {_COLUMNS} FROM sublets WHERE contract_id = ? AND cancelled_on IS NULL"
            " AND end_date > ? AND start_date < ? ORDER BY start_date LIMIT 1",
            (contract_id, period.start.isoformat(), period.end.isoformat()),
        )
        return _to_sublet(row) if row is not None else None

    def cancel(self, sublet_id: str, *, on: date, actor: str) -> Sublet:
        """Call a sublet off: the guest is not coming, and the nights are free again."""
        actor = require_actor(actor)
        sublet = self.get(sublet_id)
        if not sublet.live:
            raise ConflictError("that sublet is already cancelled", sublet=sublet_id)
        update_row(
            self._connection,
            "sublets",
            key={"id": sublet_id},
            values={"cancelled_on": on.isoformat()},
        )
        self.audit(
            "contract.sublet_cancel",
            "contract",
            sublet.contract_id,
            {"guest": sublet.guest, "on": on.isoformat()},
            actor=actor,
        )
        return self.get(sublet_id)
