"""Who is on a holder's berth, and what the yard's share of it comes to.

A sublet is money the marina earns without selling anything, and the office only finds out it
happened when the guest's boat is on the mooring. This reads the ones on the record in a window: the
holder, the guest, the nights, what the guest paid and the share the yard is owed for the privilege.

Cancelled sublets are kept on the report rather than dropped, because a cancelled one that still
shows a guest who arrived is the mistake the office needs to see.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Sublet
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.sublets import SubletRepository

#: A window wider than this is a whole season of lets, not a question about one guest.
LONGEST_WINDOW_DAYS = 400


@dataclass(frozen=True, slots=True)
class SubletRow:
    """One sublet with the holder's name on it."""

    sublet: Sublet
    owner_name: str
    berth_code: str


@dataclass(frozen=True, slots=True)
class SubletReport:
    """Every sublet touching a window, with what the yard is owed for them."""

    start: date
    end: date
    rows: tuple[SubletRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def nights(self) -> int:
        return sum(row.sublet.nights for row in self.rows if row.sublet.live)

    @property
    def worth(self) -> Money:
        return Money.sum(row.sublet.worth for row in self.rows if row.sublet.live)

    @property
    def share(self) -> Money:
        return Money.sum(row.sublet.share for row in self.rows if row.sublet.live)

    @property
    def cancelled(self) -> int:
        return sum(1 for row in self.rows if not row.sublet.live)


def build_sublet_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> SubletReport:
    """Every sublet that touches a window, earliest first."""
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    if (end - start).days > LONGEST_WINDOW_DAYS:
        raise ValidationError(
            "that window is longer than a season of lets",
            given=(end - start).days,
            longest=LONGEST_WINDOW_DAYS,
        )
    sublets = SubletRepository(connection, clock).between(start, end)
    contracts = ContractRepository(connection, clock)
    owners = OwnerRepository(connection, clock)
    berths = BerthRepository(connection, clock)
    rows: list[SubletRow] = []
    for sublet in sublets:
        contract = contracts.get(sublet.contract_id)
        rows.append(
            SubletRow(
                sublet=sublet,
                owner_name=owners.get(contract.owner_id).name,
                berth_code=berths.get(contract.berth_id).code,
            )
        )
    return SubletReport(start=start, end=end, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class HolderRow:
    """One holder who lent their berth, and what the yard earned from it."""

    owner_name: str
    berth_code: str
    lets: int
    nights: int
    worth: Money
    share: Money


@dataclass(frozen=True, slots=True)
class HolderReport:
    """Who lends their berth, and which of them the office should be watching."""

    start: date
    end: date
    rows: tuple[HolderRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def share(self) -> Money:
        return Money.sum(row.share for row in self.rows)


def build_holder_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> HolderReport:
    """Every holder who lent a berth in a window, with the most nights first."""
    found = build_sublet_report(connection, clock, start=start, end=end)
    grouped: dict[tuple[str, str], tuple[int, int, int, int]] = {}
    for row in found.rows:
        if not row.sublet.live:
            continue
        key = (row.owner_name, row.berth_code)
        lets, nights, worth, share = grouped.get(key, (0, 0, 0, 0))
        grouped[key] = (
            lets + 1,
            nights + row.sublet.nights,
            worth + row.sublet.worth.cents,
            share + row.sublet.share.cents,
        )
    rows = [
        HolderRow(
            owner_name=owner,
            berth_code=berth,
            lets=lets,
            nights=nights,
            worth=Money(worth),
            share=Money(share),
        )
        for (owner, berth), (lets, nights, worth, share) in grouped.items()
    ]
    rows.sort(key=lambda row: (-row.nights, row.owner_name))
    return HolderReport(start=start, end=end, rows=tuple(rows))
