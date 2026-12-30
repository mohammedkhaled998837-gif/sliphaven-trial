"""Owners are the billing party; a vessel always belongs to exactly one."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.domain.contacts import check_email, check_phone
from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import Owner
from sliphaven.store.repositories.common import (
    Audited,
    now_iso,
    opt_text,
    require_actor,
    select_by_ids,
    text,
)

_COLUMNS = (
    "id, name, email, phone, tax_id, billing_address, created_at, updated_at,"
    " merged_into, merged_on"
)


def _to_owner(row: sqlite3.Row) -> Owner:
    return Owner(
        id=text(row, "id"),
        name=text(row, "name"),
        email=opt_text(row, "email"),
        phone=opt_text(row, "phone"),
        tax_id=opt_text(row, "tax_id"),
        billing_address=opt_text(row, "billing_address"),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
        merged_into=opt_text(row, "merged_into"),
        merged_on=_opt_day(row, "merged_on"),
    )


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    """A stored day, or nothing when the column has never been written."""
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


class OwnerRepository(Audited):
    def create(
        self,
        *,
        name: str,
        email: str | None = None,
        phone: str | None = None,
        tax_id: str | None = None,
        billing_address: str | None = None,
        actor: str,
    ) -> Owner:
        actor = require_actor(actor)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("an owner needs a name")
        email = check_email(email)
        phone = check_phone(phone)
        stamp = now_iso(self._clock)
        owner = Owner(
            id=new_id("own", now=self._clock.now()),
            name=clean_name,
            email=_clean_optional(email),
            phone=_clean_optional(phone),
            tax_id=_clean_optional(tax_id),
            billing_address=_clean_optional(billing_address),
            created_at=stamp,
            updated_at=stamp,
        )
        self._connection.execute(
            "INSERT INTO owners (id, name, email, phone, tax_id, billing_address,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                owner.id,
                owner.name,
                owner.email,
                owner.phone,
                owner.tax_id,
                owner.billing_address,
                owner.created_at,
                owner.updated_at,
            ),
        )
        self.audit(
            "owner.create",
            "owner",
            owner.id,
            {"name": owner.name},
            actor=actor,
        )
        return owner

    def get(self, owner_id: str) -> Owner:
        row = self._row(f"SELECT {_COLUMNS} FROM owners WHERE id = ?", (owner_id,))
        if row is None:
            raise NotFoundError("no owner with that id", owner_id=owner_id)
        return _to_owner(row)

    def list_all(self, *, include_merged: bool = False) -> list[Owner]:
        """Every owner on file, oldest name first, with the folded records left out by default."""
        clause = "" if include_merged else " WHERE merged_into IS NULL"
        rows = self._rows(f"SELECT {_COLUMNS} FROM owners{clause} ORDER BY name")
        return [_to_owner(row) for row in rows]

    def mark_merged(self, owner_id: str, *, into: str, on: date, actor: str) -> Owner:
        """Point a folded owner record at the one that took it over."""
        actor = require_actor(actor)
        owner = self.get(owner_id)
        if owner.merged:
            raise ConflictError(
                "that owner was already folded into another",
                owner=owner.id,
                merged_into=owner.merged_into or "",
            )
        self._connection.execute(
            "UPDATE owners SET merged_into = ?, merged_on = ?, updated_at = ? WHERE id = ?",
            (into, on.isoformat(), now_iso(self._clock), owner.id),
        )
        self.audit(
            "owner.merged",
            "owner",
            owner.id,
            {"into": into, "on": on.isoformat(), "name": owner.name},
            actor=actor,
        )
        return self.get(owner.id)

    def list_by_ids(self, owner_ids: list[str]) -> list[Owner]:
        return select_by_ids(self, "owners", _COLUMNS, owner_ids, order_by="name", mapper=_to_owner)

    def update_contact(
        self,
        owner_id: str,
        *,
        email: str | None,
        phone: str | None,
        billing_address: str | None,
        actor: str,
    ) -> Owner:
        actor = require_actor(actor)
        owner = self.get(owner_id)
        email = check_email(email)
        phone = check_phone(phone)
        stamp = now_iso(self._clock)
        self._connection.execute(
            "UPDATE owners SET email = ?, phone = ?, billing_address = ?, updated_at = ? "
            "WHERE id = ?",
            (
                _clean_optional(email),
                _clean_optional(phone),
                _clean_optional(billing_address),
                stamp,
                owner_id,
            ),
        )
        self.audit(
            "owner.contact",
            "owner",
            owner_id,
            {
                "before": {"email": owner.email, "phone": owner.phone},
                "after": {"email": email, "phone": phone},
            },
            actor=actor,
        )
        return self.get(owner_id)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None
