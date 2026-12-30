"""The marina record itself and the key/value settings hung off it."""

from __future__ import annotations

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Marina
from sliphaven.store.repositories.common import Audited, now_iso, require_actor, text


class MarinaRepository(Audited):
    def create(self, *, name: str, currency: str, actor: str) -> Marina:
        actor = require_actor(actor)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("a marina needs a name")
        code = currency.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValidationError("currency must be a three letter code", given=currency)
        existing = self.find_first()
        if existing is not None:
            raise ConflictError("this database already holds a marina", marina=existing.name)
        marina = Marina(
            id=new_id("mrn", now=self._clock.now()),
            name=clean_name,
            currency=code,
            created_at=now_iso(self._clock),
        )
        self._connection.execute(
            "INSERT INTO marinas (id, name, currency, created_at) VALUES (?, ?, ?, ?)",
            (marina.id, marina.name, marina.currency, marina.created_at),
        )
        self.audit(
            "marina.create",
            "marina",
            marina.id,
            {"name": marina.name, "currency": marina.currency},
            actor=actor,
        )
        return marina

    def find_first(self) -> Marina | None:
        row = self._row("SELECT id, name, currency, created_at FROM marinas ORDER BY id LIMIT 1")
        if row is None:
            return None
        return Marina(
            id=text(row, "id"),
            name=text(row, "name"),
            currency=text(row, "currency"),
            created_at=text(row, "created_at"),
        )

    def require_first(self) -> Marina:
        marina = self.find_first()
        if marina is None:
            raise NotFoundError("no marina has been set up in this database")
        return marina
