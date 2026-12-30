"""Owners on file who look like the same person twice.

A duplicate starts as a typing shortcut and ends as two balances, two sets of reminders and a boat
whose invoices go to an address nobody reads. This report is the pairs worth looking at, with the
reason they were paired, so the office can fold the real ones with `owner merge` and leave the rest.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from itertools import combinations

from sliphaven.spec.entities import Owner


@dataclass(frozen=True, slots=True)
class DuplicatePair:
    """Two owner records that may be one person, and why they were paired."""

    first: Owner
    second: Owner
    reason: str
    weight: int

    @property
    def names(self) -> tuple[str, str]:
        return (self.first.name, self.second.name)


def _normalised(name: str) -> str:
    """A name with the punctuation, the spacing and the case taken out of it."""
    return " ".join("".join(char for char in name.lower() if char.isalnum() or char == " ").split())


def _reason(first: Owner, second: Owner) -> tuple[str, int] | None:
    """Why these two records might be one person, and how strong the evidence is."""
    if first.phone and second.phone and first.phone == second.phone:
        return ("the same phone number", 3)
    if first.email and second.email and first.email.lower() == second.email.lower():
        return ("the same email address", 3)
    if first.tax_id and second.tax_id and first.tax_id == second.tax_id:
        return ("the same tax id", 3)
    if _normalised(first.name) == _normalised(second.name):
        return ("the same name", 1)
    return None


def find_duplicates(connection: sqlite3.Connection, owners: list[Owner]) -> list[DuplicatePair]:
    """Every pair of owner records that might be one person, strongest evidence first."""
    found: list[DuplicatePair] = []
    for first, second in combinations(owners, 2):
        reason = _reason(first, second)
        if reason is not None:
            found.append(
                DuplicatePair(first=first, second=second, reason=reason[0], weight=reason[1])
            )
    return sorted(found, key=lambda pair: (-pair.weight, pair.first.name, pair.second.name))


def duplicates_for_owner(
    connection: sqlite3.Connection, owners: list[Owner], owner_id: str
) -> list[DuplicatePair]:
    """The pairs one owner record appears in, for the office looking at a single account."""
    return [
        pair
        for pair in find_duplicates(connection, owners)
        if owner_id in (pair.first.id, pair.second.id)
    ]
