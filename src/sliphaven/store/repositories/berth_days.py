"""Which berth a contract or a stay lay on, on any day.

The agreement keeps only the berth it has now. The day it moved is in the audit trail,
so a question about an earlier day is answered from there.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sliphaven.errors import ValidationError


@dataclass(frozen=True, slots=True)
class BerthMove:
    day: date
    left: str
    took: str


def berth_moves(
    connection: sqlite3.Connection, subject_id: str | None = None
) -> dict[str, list[BerthMove]]:
    """Every move on file, oldest first, by the contract or stay that moved."""
    rows = connection.execute(
        "SELECT entity_id, substr(at,1,10) AS day, json_extract(detail,'$.from') AS left_id,"
        " json_extract(detail,'$.to') AS took_id FROM audit_events"
        " WHERE entity IN ('contract','stay') AND (? IS NULL OR entity_id=?)"
        " AND action IN ('contract.move','stay.move') ORDER BY rowid",
        (subject_id, subject_id),
    ).fetchall()
    found: dict[str, list[BerthMove]] = {}
    for row in rows:
        move = BerthMove(date.fromisoformat(row["day"]), row["left_id"], row["took_id"])
        found.setdefault(row["entity_id"], []).append(move)
    return found


def berths_on(moves: Sequence[BerthMove], berth_now: str, day: date) -> list[str]:
    """The berth at the end of that day first, then any it left during the day."""
    later = next((move.left for move in moves if move.day > day), berth_now)
    return [later, *(move.left for move in moves if move.day == day and move.left != later)]


def require_berth_of_agreement(
    connection: sqlite3.Connection,
    *,
    contract_id: str | None,
    stay_id: str | None,
    berth_id: str,
    day: date,
) -> None:
    """Refuse a dial that was not the boat's own on the day it was read."""
    table, kind, subject = (
        ("contracts", "contract", contract_id) if contract_id else ("stays", "stay", stay_id)
    )
    berth_now = connection.execute(
        f"SELECT berth_id FROM {table} WHERE id=?",
        (subject,),
    ).fetchone()[0]
    allowed = berths_on(berth_moves(connection, subject).get(str(subject), []), berth_now, day)
    if berth_id in allowed:
        return
    codes = [
        str(connection.execute("SELECT code FROM berths WHERE id=?", (item,)).fetchone()[0])
        for item in allowed
    ]
    raise ValidationError(
        f"that {kind} lay on berth {' and '.join(codes)} on {day}. Read the dial there, "
        f"with --berth {codes[0]}",
        **{kind: subject},
    )
