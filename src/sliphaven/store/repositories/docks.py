"""Docks group berths so a closure can take a whole walkway out of service."""

from __future__ import annotations

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Dock
from sliphaven.store.repositories.common import Audited, require_actor, text


class DockRepository(Audited):
    def create(self, *, marina_id: str, code: str, name: str, actor: str) -> Dock:
        actor = require_actor(actor)
        clean_code = code.strip()
        clean_name = name.strip()
        if not clean_code:
            raise ValidationError("a dock needs a code")
        if not clean_name:
            raise ValidationError("a dock needs a name")
        if self._row(
            "SELECT 1 FROM docks WHERE marina_id = ? AND code = ?", (marina_id, clean_code)
        ):
            raise ConflictError("a dock with that code already exists", code=clean_code)
        dock = Dock(
            id=new_id("dck", now=self._clock.now()),
            marina_id=marina_id,
            code=clean_code,
            name=clean_name,
        )
        self._connection.execute(
            "INSERT INTO docks (id, marina_id, code, name) VALUES (?, ?, ?, ?)",
            (dock.id, dock.marina_id, dock.code, dock.name),
        )
        self.audit(
            "dock.create",
            "dock",
            dock.id,
            {"code": dock.code, "name": dock.name},
            actor=actor,
        )
        return dock

    def get(self, dock_id: str) -> Dock:
        row = self._row("SELECT id, marina_id, code, name FROM docks WHERE id = ?", (dock_id,))
        if row is None:
            raise NotFoundError("no dock with that id", dock_id=dock_id)
        return Dock(
            id=text(row, "id"),
            marina_id=text(row, "marina_id"),
            code=text(row, "code"),
            name=text(row, "name"),
        )

    def resolve(self, reference: str) -> Dock:
        """A dock by id or by the code painted on the end of it."""
        for dock in self.list_all():
            if reference in (dock.id, dock.code):
                return dock
        raise NotFoundError("no dock with that code", dock=reference)

    def list_all(self) -> list[Dock]:
        rows = self._rows("SELECT id, marina_id, code, name FROM docks ORDER BY code")
        return [
            Dock(
                id=text(row, "id"),
                marina_id=text(row, "marina_id"),
                code=text(row, "code"),
                name=text(row, "name"),
            )
            for row in rows
        ]
