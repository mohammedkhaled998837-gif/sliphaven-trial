"""The days a berth's meter changed, and the readings on both sides of the change."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import MeterSwap
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_text,
    require_actor,
    text,
)

_COLUMNS = (
    "id, berth_id, swapped_on, old_serial, new_serial,"
    " closing_kwh_milli, opening_kwh_milli, reason, created_at"
)


def _to_swap(row: sqlite3.Row) -> MeterSwap:
    return MeterSwap(
        id=text(row, "id"),
        berth_id=text(row, "berth_id"),
        swapped_on=date.fromisoformat(text(row, "swapped_on")),
        old_serial=text(row, "old_serial"),
        new_serial=text(row, "new_serial"),
        closing_kwh_milli=integer(row, "closing_kwh_milli"),
        opening_kwh_milli=integer(row, "opening_kwh_milli"),
        reason=opt_text(row, "reason") or "",
        created_at=text(row, "created_at"),
    )


class MeterSwapRepository(Audited):
    def create(
        self,
        *,
        berth_id: str,
        swapped_on: date,
        old_serial: str,
        new_serial: str,
        closing_kwh_milli: int,
        opening_kwh_milli: int,
        reason: str,
        actor: str,
    ) -> MeterSwap:
        """Write the day a berth changed meter, with the reading on each side of it."""
        actor = require_actor(actor)
        old = old_serial.strip()
        new = new_serial.strip()
        if len(old) < 2 or len(new) < 2:
            raise ValidationError("a meter swap names both serials", given=f"{old!r}/{new!r}")
        if old.casefold() == new.casefold():
            raise ValidationError("the new meter needs a serial of its own", given=new)
        if closing_kwh_milli < 0 or opening_kwh_milli < 0:
            raise ValidationError("a meter reading cannot be negative")
        swap = MeterSwap(
            id=new_id("msw", now=self._clock.now()),
            berth_id=berth_id,
            swapped_on=swapped_on,
            old_serial=old,
            new_serial=new,
            closing_kwh_milli=closing_kwh_milli,
            opening_kwh_milli=opening_kwh_milli,
            reason=reason.strip(),
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO meter_swaps (id, berth_id, swapped_on, old_serial, new_serial,"
            " closing_kwh_milli, opening_kwh_milli, reason, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                swap.id,
                swap.berth_id,
                swap.swapped_on.isoformat(),
                swap.old_serial,
                swap.new_serial,
                swap.closing_kwh_milli,
                swap.opening_kwh_milli,
                swap.reason or None,
                swap.created_at,
            ),
        )
        self.audit(
            "meter.swap",
            "berth",
            berth_id,
            {"on": swapped_on.isoformat(), "from": old, "to": new},
            actor=actor,
        )
        return swap

    def get(self, swap_id: str) -> MeterSwap:
        row = self._row(f"SELECT {_COLUMNS} FROM meter_swaps WHERE id = ?", (swap_id,))
        if row is None:
            raise NotFoundError("no meter swap with that id", swap=swap_id)
        return _to_swap(row)

    def for_berth(self, berth_id: str) -> list[MeterSwap]:
        """Every meter change on one berth, oldest first, so the serial history reads."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM meter_swaps WHERE berth_id = ?"
            " ORDER BY swapped_on, created_at",
            (berth_id,),
        )
        return [_to_swap(row) for row in rows]

    def between(self, start: date, end: date, *, berth_id: str | None = None) -> list[MeterSwap]:
        """The changes recorded in a window, oldest first, for one berth or the whole yard."""
        if berth_id is None:
            rows = self._rows(
                f"SELECT {_COLUMNS} FROM meter_swaps WHERE swapped_on >= ? AND swapped_on < ?"
                " ORDER BY swapped_on, created_at",
                (start.isoformat(), end.isoformat()),
            )
        else:
            rows = self._rows(
                f"SELECT {_COLUMNS} FROM meter_swaps WHERE swapped_on >= ? AND swapped_on < ?"
                " AND berth_id = ? ORDER BY swapped_on, created_at",
                (start.isoformat(), end.isoformat(), berth_id),
            )
        return [_to_swap(row) for row in rows]

    def on_day(self, berth_id: str, on: date) -> MeterSwap | None:
        """The change already written for a berth on a day, if there is one."""
        row = self._row(
            f"SELECT {_COLUMNS} FROM meter_swaps WHERE berth_id = ? AND swapped_on = ?",
            (berth_id, on.isoformat()),
        )
        return _to_swap(row) if row is not None else None
