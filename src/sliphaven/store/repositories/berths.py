"""The berth inventory: the physical slots every other rule reasons about."""

from __future__ import annotations

import sqlite3

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Berth
from sliphaven.spec.enums import BerthClass, BerthStatus
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    flag,
    integer,
    require_actor,
    select_by_ids,
    text,
    update_row,
)

_COLUMNS = (
    "id, dock_id, code, berth_class, length_mm, beam_mm, depth_mm, power_amps, has_water, status"
)


def _to_berth(row: sqlite3.Row) -> Berth:
    return Berth(
        id=text(row, "id"),
        dock_id=text(row, "dock_id"),
        code=text(row, "code"),
        berth_class=BerthClass.parse(text(row, "berth_class")),
        length_mm=integer(row, "length_mm"),
        beam_mm=integer(row, "beam_mm"),
        depth_mm=integer(row, "depth_mm"),
        power_amps=integer(row, "power_amps"),
        has_water=flag(row, "has_water"),
        status=BerthStatus.parse(text(row, "status")),
    )


class BerthRepository(Audited):
    def create(
        self,
        *,
        dock_id: str,
        code: str,
        berth_class: BerthClass,
        length_mm: int,
        beam_mm: int,
        depth_mm: int,
        power_amps: int,
        has_water: bool,
        actor: str,
    ) -> Berth:
        actor = require_actor(actor)
        clean_code = code.strip()
        if not clean_code:
            raise ValidationError("a berth needs a code")
        if length_mm <= 0 or beam_mm <= 0:
            raise ValidationError("a berth needs a positive length and beam")
        if depth_mm < 0 or power_amps < 0:
            raise ValidationError("depth and power cannot be negative")
        if self._row("SELECT 1 FROM berths WHERE dock_id = ? AND code = ?", (dock_id, clean_code)):
            raise ConflictError(
                "a berth with that code already exists on this dock", code=clean_code
            )
        berth = Berth(
            id=new_id("brt", now=self._clock.now()),
            dock_id=dock_id,
            code=clean_code,
            berth_class=berth_class,
            length_mm=length_mm,
            beam_mm=beam_mm,
            depth_mm=depth_mm,
            power_amps=power_amps,
            has_water=has_water,
            status=BerthStatus.IN_SERVICE,
        )
        self._connection.execute(
            "INSERT INTO berths (id, dock_id, code, berth_class, length_mm, beam_mm, depth_mm, "
            "power_amps, has_water, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                berth.id,
                berth.dock_id,
                berth.code,
                berth.berth_class.value,
                berth.length_mm,
                berth.beam_mm,
                berth.depth_mm,
                berth.power_amps,
                1 if berth.has_water else 0,
                berth.status.value,
            ),
        )
        self.audit(
            "berth.create",
            "berth",
            berth.id,
            {"code": berth.code, "class": berth.berth_class.value, "length_mm": berth.length_mm},
            actor=actor,
        )
        return berth

    def get(self, berth_id: str) -> Berth:
        row = self._row(f"SELECT {_COLUMNS} FROM berths WHERE id = ?", (berth_id,))
        if row is None:
            raise NotFoundError("no berth with that id", berth_id=berth_id)
        return _to_berth(row)

    def find_by_code(self, dock_id: str, code: str) -> Berth | None:
        row = self._row(
            f"SELECT {_COLUMNS} FROM berths WHERE dock_id = ? AND code = ?", (dock_id, code)
        )
        return None if row is None else _to_berth(row)

    def list_all(
        self,
        *,
        berth_class: BerthClass | None = None,
        status: BerthStatus | None = None,
        dock_id: str | None = None,
    ) -> list[Berth]:
        where = (
            Where()
            .equals("berth_class", berth_class.value if berth_class else None)
            .equals("status", status.value if status else None)
            .equals("dock_id", dock_id)
        )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM berths{where.clause()} ORDER BY code", where.params
        )
        return [_to_berth(row) for row in rows]

    def list_by_ids(self, berth_ids: list[str]) -> list[Berth]:
        return select_by_ids(self, "berths", _COLUMNS, berth_ids, order_by="code", mapper=_to_berth)

    def remeasure(
        self,
        berth_id: str,
        *,
        berth_class: BerthClass | None,
        length_mm: int | None,
        beam_mm: int | None,
        depth_mm: int | None,
        actor: str,
    ) -> Berth:
        """Write the measurements the dock actually has, after a survey or a rebuild."""
        actor = require_actor(actor)
        berth = self.get(berth_id)
        changes: dict[str, object] = {}
        if berth_class is not None and berth_class is not berth.berth_class:
            changes["berth_class"] = berth_class.value
        for column, given in (
            ("length_mm", length_mm),
            ("beam_mm", beam_mm),
            ("depth_mm", depth_mm),
        ):
            if given is not None and given != getattr(berth, column):
                if given <= 0:
                    raise ValidationError(
                        "a berth measurement has to be positive", given=given, field=column
                    )
                changes[column] = given
        if not changes:
            return berth
        update_row(self._connection, "berths", key={"id": berth.id}, values=changes)
        self.audit("berth.remeasure", "berth", berth.id, changes, actor=actor)
        return self.get(berth.id)

    def set_status(self, berth_id: str, status: BerthStatus, *, actor: str) -> Berth:
        actor = require_actor(actor)
        berth = self.get(berth_id)
        if berth.status is status:
            return berth
        self._connection.execute(
            "UPDATE berths SET status = ? WHERE id = ?", (status.value, berth_id)
        )
        self.audit(
            "berth.status",
            "berth",
            berth_id,
            {"from": berth.status.value, "to": status.value},
            actor=actor,
        )
        return self.get(berth_id)
