"""Two records for one owner, folded into one.

The same person gets typed twice: once when the contract is written and again when a second boat is
added, and the marina then chases two balances for one owner. Merging moves everything that hangs
off the duplicate - boats, contracts, stays, waiting entries - onto the record that survives, and
leaves the duplicate on file pointing at the survivor, because invoices and the audit trail already
name it.

Two things are refused. A record that was already folded cannot be folded again, and two records
with different contact details are refused unless the office says outright that they are the same
person: a shared name is not proof, and folding the wrong two owners together is worse than the
duplicate.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.spec.entities import Owner
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.owners import OwnerRepository

#: What moves from the folded record to the one that survives: the table, how many rows point at
#: one owner, and the statement that moves them. Written out rather than built from the names,
#: because a query assembled from strings is the one shape a reader cannot check at a glance.
_MOVED: tuple[tuple[str, str, str], ...] = (
    (
        "vessels",
        "SELECT count(*) FROM vessels WHERE owner_id = ?",
        "UPDATE vessels SET owner_id = ? WHERE owner_id = ?",
    ),
    (
        "contracts",
        "SELECT count(*) FROM contracts WHERE owner_id = ?",
        "UPDATE contracts SET owner_id = ? WHERE owner_id = ?",
    ),
    (
        "stays",
        "SELECT count(*) FROM stays WHERE owner_id = ?",
        "UPDATE stays SET owner_id = ? WHERE owner_id = ?",
    ),
    (
        "waitlist_entries",
        "SELECT count(*) FROM waitlist_entries WHERE owner_id = ?",
        "UPDATE waitlist_entries SET owner_id = ? WHERE owner_id = ?",
    ),
)


@dataclass(frozen=True, slots=True)
class MergePlan:
    """What a merge would move, counted before it is done."""

    source: Owner
    target: Owner
    moved: dict[str, int]

    @property
    def total(self) -> int:
        return sum(self.moved.values())

    @property
    def has_work(self) -> bool:
        """True when the duplicate still has something hanging off it."""
        return self.total > 0


def _counts(connection: sqlite3.Connection, owner_id: str) -> dict[str, int]:
    """How many rows of each kind point at one owner."""
    counted: dict[str, int] = {}
    for table, statement, _move in _MOVED:
        row = connection.execute(statement, (owner_id,)).fetchone()
        counted[table] = int(row[0]) if row is not None else 0
    return counted


def _different_contact(source: Owner, target: Owner) -> list[str]:
    """The contact fields both records carry and disagree about."""
    clashes: list[str] = []
    for field in ("email", "phone"):
        left = getattr(source, field)
        right = getattr(target, field)
        if left and right and left != right:
            clashes.append(field)
    return clashes


def plan_merge(
    connection: sqlite3.Connection, clock: Clock, source_id: str, target_id: str
) -> MergePlan:
    """Read both records and count what a merge would move, writing nothing."""
    owners = OwnerRepository(connection, clock)
    source = owners.get(source_id)
    target = owners.get(target_id)
    if source.id == target.id:
        raise ValidationError("an owner cannot be folded into itself", owner=source.id)
    if source.merged:
        raise ConflictError(
            "that record was already folded into another",
            owner=source.id,
            merged_into=source.merged_into or "",
        )
    if target.merged:
        raise ConflictError(
            "the owner that would take it over was itself folded away",
            owner=target.id,
            merged_into=target.merged_into or "",
        )
    return MergePlan(source=source, target=target, moved=_counts(connection, source.id))


def merge_owners(
    connection: sqlite3.Connection,
    clock: Clock,
    source_id: str,
    target_id: str,
    *,
    on: date,
    actor: str,
    same_person: bool = False,
) -> MergePlan:
    """Fold one owner record into another and move everything that pointed at it."""
    with transaction(connection):
        plan = plan_merge(connection, clock, source_id, target_id)
        clashes = _different_contact(plan.source, plan.target)
        if clashes and not same_person:
            raise RuleViolation(
                "those two records carry different contact details",
                owner=plan.source.id,
                into=plan.target.id,
                fields=", ".join(clashes),
            )
        for _table, _count, move in _MOVED:
            connection.execute(move, (plan.target.id, plan.source.id))
        OwnerRepository(connection, clock).mark_merged(
            plan.source.id, into=plan.target.id, on=on, actor=actor
        )
    return plan
