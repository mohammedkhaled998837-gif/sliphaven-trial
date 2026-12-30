"""The papers a marina keeps on a boat, and the day each one runs out."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError
from sliphaven.ids import new_id
from sliphaven.spec.entities import VesselDocument
from sliphaven.spec.enums import DocumentKind
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    opt_text,
    require_actor,
    text,
    update_row,
)

_COLUMNS = "id, vessel_id, kind, reference, expires_on, created_at, updated_at"


def _to_document(row: sqlite3.Row) -> VesselDocument:
    return VesselDocument(
        id=text(row, "id"),
        vessel_id=text(row, "vessel_id"),
        kind=DocumentKind.parse(text(row, "kind")),
        reference=opt_text(row, "reference"),
        expires_on=date.fromisoformat(text(row, "expires_on")),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
    )


class VesselDocumentRepository(Audited):
    def record(
        self,
        *,
        vessel_id: str,
        kind: DocumentKind,
        expires_on: date,
        actor: str,
        reference: str | None = None,
    ) -> VesselDocument:
        """Put a paper on file, replacing the one it renews."""
        actor = require_actor(actor)
        existing = self.find(vessel_id, kind)
        now = self._clock.now().isoformat()
        if existing is not None:
            update_row(
                self._connection,
                "vessel_documents",
                key={"id": existing.id},
                values={
                    "reference": reference,
                    "expires_on": expires_on.isoformat(),
                    "updated_at": now,
                },
            )
            self.audit(
                "vessel_document.renew",
                "vessel_document",
                existing.id,
                {"kind": kind.value, "expires_on": expires_on.isoformat()},
                actor=actor,
            )
            return self.get(existing.id)
        document = VesselDocument(
            id=new_id("vdc", now=self._clock.now()),
            vessel_id=vessel_id,
            kind=kind,
            reference=reference,
            expires_on=expires_on,
            created_at=now,
            updated_at=now,
        )
        self._connection.execute(
            f"INSERT INTO vessel_documents ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                document.id,
                document.vessel_id,
                document.kind.value,
                document.reference,
                document.expires_on.isoformat(),
                document.created_at,
                document.updated_at,
            ),
        )
        self.audit(
            "vessel_document.record",
            "vessel_document",
            document.id,
            {"kind": kind.value, "expires_on": expires_on.isoformat()},
            actor=actor,
        )
        return document

    def renew(
        self,
        *,
        vessel_id: str,
        kind: DocumentKind,
        expires_on: date,
        actor: str,
        reference: str | None = None,
    ) -> VesselDocument:
        """Put a new date on a paper the boat already has, keeping its reference when none is given.

        A renewal is not a new paper: the same cover continues from the day the old one ran out. The
        policy number stays unless the insurer sent a new one, and a renewal that would shorten the
        cover is refused, because that is a correction rather than a renewal and it needs saying out
        loud.
        """
        actor = require_actor(actor)
        existing = self.find(vessel_id, kind)
        if existing is None:
            raise NotFoundError(
                "that boat has no such paper to renew", vessel=vessel_id, kind=kind.value
            )
        if expires_on <= existing.expires_on:
            raise ConflictError(
                "a renewal has to run past the paper it replaces",
                kind=kind.value,
                current=existing.expires_on.isoformat(),
                given=expires_on.isoformat(),
            )
        return self.record(
            vessel_id=vessel_id,
            kind=kind,
            expires_on=expires_on,
            actor=actor,
            reference=(reference or "").strip() or existing.reference,
        )

    def get(self, document_id: str) -> VesselDocument:
        row = self._row(f"SELECT {_COLUMNS} FROM vessel_documents WHERE id = ?", (document_id,))
        if row is None:
            raise NotFoundError("no vessel document with that id", document_id=document_id)
        return _to_document(row)

    def find(self, vessel_id: str, kind: DocumentKind) -> VesselDocument | None:
        row = self._row(
            f"SELECT {_COLUMNS} FROM vessel_documents WHERE vessel_id = ? AND kind = ?",
            (vessel_id, kind.value),
        )
        return None if row is None else _to_document(row)

    def list_for_vessel(self, vessel_id: str) -> list[VesselDocument]:
        where = Where().equals("vessel_id", vessel_id)
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM vessel_documents{where.clause()} ORDER BY kind",
            where.params,
        )
        return [_to_document(row) for row in rows]

    def list_all(self) -> list[VesselDocument]:
        rows = self._rows(f"SELECT {_COLUMNS} FROM vessel_documents ORDER BY expires_on, id")
        return [_to_document(row) for row in rows]

    def remove(self, vessel_id: str, kind: DocumentKind, *, actor: str) -> VesselDocument:
        """Take a paper off file: withdrawn, or filed against the wrong boat."""
        actor = require_actor(actor)
        existing = self.find(vessel_id, kind)
        if existing is None:
            raise NotFoundError(
                "no such paper is on file for that boat", vessel_id=vessel_id, kind=kind.value
            )
        self._connection.execute("DELETE FROM vessel_documents WHERE id = ?", (existing.id,))
        self.audit(
            "vessel_document.remove",
            "vessel_document",
            existing.id,
            {"kind": kind.value, "expires_on": existing.expires_on.isoformat()},
            actor=actor,
        )
        return existing
