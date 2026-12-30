"""One row of an agreement list: what it is, whose it is, and where.

Several reports answer the same shape of question about the agreements on the
books — the meter nobody read, the invoice nobody raised — and the answer is
always a kind, an id, a berth and an owner. The row lives here once so those
reports cannot drift into different names for the same four facts.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class AgreementRow:
    kind: str
    subject_id: str
    berth_code: str
    owner_name: str


def agreement_rows(
    connection: sqlite3.Connection, query: str, params: tuple[object, ...]
) -> tuple[AgreementRow, ...]:
    """Run an agreement query whose columns are kind, subject_id, berth, owner."""
    return tuple(
        AgreementRow(
            kind=text(row, "kind"),
            subject_id=text(row, "subject_id"),
            berth_code=text(row, "berth"),
            owner_name=text(row, "owner"),
        )
        for row in connection.execute(query, params).fetchall()
    )
