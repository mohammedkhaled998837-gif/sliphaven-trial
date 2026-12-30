"""Vessels carry the dimensions the fit rules judge a berth against."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Vessel
from sliphaven.spec.enums import VesselType
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    escape_like,
    integer,
    now_iso,
    require_actor,
    select_by_ids,
    text,
    update_row,
)

_COLUMNS = (
    "id, owner_id, name, registration, loa_mm, beam_mm, draft_mm, vessel_type, "
    "created_at, updated_at"
)


def _to_vessel(row: sqlite3.Row) -> Vessel:
    return Vessel(
        id=text(row, "id"),
        owner_id=text(row, "owner_id"),
        name=text(row, "name"),
        registration=text(row, "registration"),
        loa_mm=integer(row, "loa_mm"),
        beam_mm=integer(row, "beam_mm"),
        draft_mm=integer(row, "draft_mm"),
        vessel_type=VesselType.parse(text(row, "vessel_type")),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
    )


class VesselRepository(Audited):
    def create(
        self,
        *,
        owner_id: str,
        name: str,
        registration: str,
        loa_mm: int,
        beam_mm: int,
        draft_mm: int,
        vessel_type: VesselType,
        actor: str,
    ) -> Vessel:
        actor = require_actor(actor)
        clean_name = name.strip()
        clean_registration = registration.strip().upper()
        if not clean_name:
            raise ValidationError("a vessel needs a name")
        if not clean_registration:
            raise ValidationError("a vessel needs a registration")
        if loa_mm <= 0 or beam_mm <= 0:
            raise ValidationError("a vessel needs a positive length and beam")
        if draft_mm < 0:
            raise ValidationError("draft cannot be negative")
        if beam_mm >= loa_mm:
            raise ValidationError(
                "a vessel's beam cannot be as large as its length",
                loa_mm=loa_mm,
                beam_mm=beam_mm,
            )
        if self._row("SELECT 1 FROM vessels WHERE registration = ?", (clean_registration,)):
            raise ConflictError(
                "a vessel with that registration is already on file",
                registration=clean_registration,
            )
        stamp = now_iso(self._clock)
        vessel = Vessel(
            id=new_id("ves", now=self._clock.now()),
            owner_id=owner_id,
            name=clean_name,
            registration=clean_registration,
            loa_mm=loa_mm,
            beam_mm=beam_mm,
            draft_mm=draft_mm,
            vessel_type=vessel_type,
            created_at=stamp,
            updated_at=stamp,
        )
        self._connection.execute(
            f"INSERT INTO vessels ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                vessel.id,
                vessel.owner_id,
                vessel.name,
                vessel.registration,
                vessel.loa_mm,
                vessel.beam_mm,
                vessel.draft_mm,
                vessel.vessel_type.value,
                vessel.created_at,
                vessel.updated_at,
            ),
        )
        self.audit(
            "vessel.create",
            "vessel",
            vessel.id,
            {"name": vessel.name, "registration": vessel.registration},
            actor=actor,
        )
        return vessel

    def reassign(
        self, vessel_id: str, *, owner_id: str, on: date, actor: str, reason: str = ""
    ) -> Vessel:
        """Put a boat under another owner, keeping the trail of who it belonged to."""
        actor = require_actor(actor)
        vessel = self.get(vessel_id)
        if vessel.owner_id == owner_id:
            raise ValidationError("that boat already belongs to that owner", vessel=vessel.id)
        update_row(
            self._connection,
            "vessels",
            key={"id": vessel.id},
            values={"owner_id": owner_id, "updated_at": now_iso(self._clock)},
        )
        self.audit(
            "vessel.transferred",
            "vessel",
            vessel.id,
            {
                "from_owner": vessel.owner_id,
                "to_owner": owner_id,
                "on": on.isoformat(),
                "reason": reason,
            },
            actor=actor,
        )
        return self.get(vessel.id)

    def get(self, vessel_id: str) -> Vessel:
        row = self._row(f"SELECT {_COLUMNS} FROM vessels WHERE id = ?", (vessel_id,))
        if row is None:
            raise NotFoundError("no vessel with that id", vessel_id=vessel_id)
        return _to_vessel(row)

    def find_by_registration(self, registration: str) -> Vessel | None:
        row = self._row(
            f"SELECT {_COLUMNS} FROM vessels WHERE registration = ?",
            (registration.strip().upper(),),
        )
        return None if row is None else _to_vessel(row)

    def list_all(self, *, owner_id: str | None = None, search: str | None = None) -> list[Vessel]:
        pattern = f"%{escape_like(search.strip())}%" if search else None
        where = (
            Where()
            .equals("owner_id", owner_id)
            .raw(
                "(name LIKE ? ESCAPE '\\' OR registration LIKE ? ESCAPE '\\')",
                pattern,
                pattern,
            )
        )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM vessels{where.clause()} ORDER BY name", where.params
        )
        return [_to_vessel(row) for row in rows]

    def list_by_ids(self, vessel_ids: list[str]) -> list[Vessel]:
        return select_by_ids(
            self, "vessels", _COLUMNS, vessel_ids, order_by="name", mapper=_to_vessel
        )

    def set_owner(self, vessel_id: str, owner_id: str, *, actor: str) -> Vessel:
        """Record a change of ownership; the caller has checked it may happen."""
        actor = require_actor(actor)
        vessel = self.get(vessel_id)
        if vessel.owner_id == owner_id:
            return vessel
        update_row(
            self._connection,
            "vessels",
            key={"id": vessel_id},
            values={"owner_id": owner_id, "updated_at": now_iso(self._clock)},
        )
        self.audit(
            "vessel.transfer",
            "vessel",
            vessel_id,
            {"from": vessel.owner_id, "to": owner_id},
            actor=actor,
        )
        return self.get(vessel_id)

    def update_dimensions(
        self, vessel_id: str, *, loa_mm: int, beam_mm: int, draft_mm: int, actor: str
    ) -> Vessel:
        actor = require_actor(actor)
        vessel = self.get(vessel_id)
        if loa_mm <= 0 or beam_mm <= 0 or draft_mm < 0:
            raise ValidationError("dimensions must be positive and draft non-negative")
        self._connection.execute(
            "UPDATE vessels SET loa_mm = ?, beam_mm = ?, draft_mm = ?, updated_at = ? WHERE id = ?",
            (loa_mm, beam_mm, draft_mm, now_iso(self._clock), vessel_id),
        )
        self.audit(
            "vessel.dimensions",
            "vessel",
            vessel_id,
            {
                "before": {
                    "loa_mm": vessel.loa_mm,
                    "beam_mm": vessel.beam_mm,
                    "draft_mm": vessel.draft_mm,
                },
                "after": {"loa_mm": loa_mm, "beam_mm": beam_mm, "draft_mm": draft_mm},
            },
            actor=actor,
        )
        return self.get(vessel_id)
