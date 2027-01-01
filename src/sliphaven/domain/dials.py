"""One berth's physical dial, independent of the agreement paying for it."""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, ValidationError


class DuplicateReading(ConflictError):
    """Only a repeated entry may be skipped by an import."""


def neighbours(
    db: sqlite3.Connection, utility: str, berth: str, day: date, phase: int = 1
) -> tuple[sqlite3.Row | None, sqlite3.Row | None]:
    key = (utility, berth, day.isoformat(), phase)
    before = db.execute(
        "SELECT * FROM dial_points WHERE utility=? AND berth_id=? AND (read_on,phase)<(?,?) "
        "ORDER BY read_on DESC,phase DESC LIMIT 1",
        key,
    ).fetchone()
    after = db.execute(
        "SELECT * FROM dial_points WHERE utility=? AND berth_id=? AND (read_on,phase)>(?,?) "
        "ORDER BY read_on,phase LIMIT 1",
        key,
    ).fetchone()
    return before, after


def check_dial(
    db: sqlite3.Connection,
    utility: str,
    berth: str,
    day: date,
    amount: int,
    phase: int = 1,
    *,
    correcting: bool = False,
) -> None:
    before, after = neighbours(db, utility, berth, day, phase)
    if before and amount < before["amount"]:
        raise ConflictError(
            "a reading cannot be lower than the one before it", previous=before["amount"]
        )
    if after and after["phase"] == 2 and after["read_on"] == day.isoformat():
        closing = db.execute(
            "SELECT closing FROM dial_swaps WHERE berth_id=? AND utility=? AND swapped_on=?",
            (berth, utility, day.isoformat()),
        ).fetchone()
        if correcting or closing["closing"] != amount:
            raise ConflictError(f"swap readings are fixed. Review {utility} swaps")
    if after and after["phase"] != 2:
        if amount > after["amount"]:
            raise ConflictError(
                "a reading cannot be higher than the one after it", following=after["amount"]
            )
        if not correcting:
            check_successor(db, after)


def check_successor(db: sqlite3.Connection, after: sqlite3.Row) -> None:
    bill = db.execute(
        "SELECT number FROM invoices WHERE subject_id=coalesce(?,?) "
        "AND status='issued' AND period_start<=? AND period_end>?",
        (after["contract_id"], after["stay_id"], after["read_on"], after["read_on"]),
    ).fetchone()
    if bill:
        raise ConflictError(
            f"late dial would change billed interval on {bill[0]}. "
            f"Review invoice show {bill[0]} before voiding and reissuing it."
        )


def opening_mark(
    db: sqlite3.Connection,
    utility: str,
    berth: str,
    day: date,
    amount: int,
    actor: str,
    *,
    subject: str | None = None,
) -> None:
    if amount < 0:
        raise ValidationError("a dial cannot be negative")
    if subject is None:
        occupied = db.execute(
            "SELECT 1 FROM billable_contracts WHERE berth_id=? AND start_date<=? AND service_end>? "
            "UNION ALL SELECT 1 FROM occupied_stays WHERE berth_id=? AND arrival_date<=? "
            "AND service_end>? AND status<>'planned'",
            (berth, day.isoformat(), day.isoformat()) * 2,
        ).fetchone()
        if occupied:
            raise ValidationError("the berth is occupied. Record the dial against its agreement")
    elif db.execute(
        "SELECT 1 FROM dial_points WHERE utility=? AND berth_id=? "
        "AND coalesce(contract_id,stay_id)=? AND read_on<?",
        (utility, berth, subject, day.isoformat()),
    ).fetchone():
        raise ValidationError("give the opening dial only with the first reading")
    check_dial(db, utility, berth, day, amount, 0)
    if db.execute(
        "SELECT 1 FROM dial_points WHERE utility=? AND berth_id=? AND read_on=?",
        (utility, berth, day.isoformat()),
    ).fetchone():
        raise ConflictError("a dial is already recorded on this day")
    db.execute(
        "INSERT INTO dial_marks VALUES(lower(hex(randomblob(16))),?,?,?,?,?)",
        (utility, berth, day.isoformat(), amount, actor),
    )


def intervals(db: sqlite3.Connection, utility: str, ids: list[str]) -> dict[str, sqlite3.Row]:
    return {
        row["id"]: row
        for row in db.execute(
            "SELECT id,previous,used FROM dial_intervals WHERE utility=? AND phase=1 "
            "AND id IN (SELECT value FROM json_each(?))",
            (utility, json.dumps(ids)),
        )
    }


def vacant_usage(db: sqlite3.Connection, utility: str, start: date, end: date) -> int:
    return int(
        db.execute(
            "SELECT coalesce(sum(used),0) FROM usage_journal WHERE utility=? "
            "AND contract_id IS NULL "
            "AND stay_id IS NULL AND read_on>=? AND read_on<?",
            (utility, start.isoformat(), end.isoformat()),
        ).fetchone()[0]
    )
