"""The papers on the boats that run out soon, and the boats left uncovered.

Insurance and a lifting certificate are the two papers a marina cannot be without: a boat whose
cover lapsed is a boat the yard is exposed on, and the office finds out on the day something goes
wrong unless somebody works the list first. This report is that list, worst first: what has already
lapsed, then what lapses inside the window, with the boat and the owner to call.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError
from sliphaven.spec.enums import DocumentKind
from sliphaven.store.repositories.common import opt_text, text

#: The papers that matter to the yard: the ones an insurer or a surveyor asks for.
COVERING = (DocumentKind.INSURANCE, DocumentKind.SURVEY)

#: A window longer than a season is not a list anybody works, it is the whole fleet.
LONGEST_WINDOW = 365


@dataclass(frozen=True, slots=True)
class LapsingDocument:
    """One certificate on one boat, and the day it stops covering it."""

    document_id: str
    vessel_id: str
    vessel_name: str
    registration: str
    owner_id: str
    owner_name: str
    kind: str
    reference: str | None
    expires_on: date
    days_left: int

    @property
    def lapsed(self) -> bool:
        """Whether the paper has already run out."""
        return self.days_left < 0


@dataclass(frozen=True, slots=True)
class DocumentReport:
    on: date
    window_days: int
    rows: tuple[LapsingDocument, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def lapsed(self) -> tuple[LapsingDocument, ...]:
        return tuple(row for row in self.rows if row.lapsed)

    @property
    def uncovered(self) -> tuple[LapsingDocument, ...]:
        """The boats whose insurance has already run out: the yard is exposed on them."""
        return tuple(row for row in self.lapsed if row.kind == DocumentKind.INSURANCE.value)

    def by_kind(self) -> dict[str, int]:
        """How many papers of each kind are on the list."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.kind] = totals.get(row.kind, 0) + 1
        return dict(sorted(totals.items()))


def build_document_report(
    connection: sqlite3.Connection, *, on: date, window_days: int = 60
) -> DocumentReport:
    """Every covering paper that has lapsed or lapses inside the window, worst first."""
    if window_days < 1 or window_days > LONGEST_WINDOW:
        raise ValidationError(
            "a document window runs from one day to a year",
            given=window_days,
            longest=LONGEST_WINDOW,
        )
    horizon = on + timedelta(days=window_days)
    rows = connection.execute(
        """
        SELECT d.id AS document_id, d.vessel_id AS vessel_id, v.name AS vessel_name,
               v.registration AS registration, v.owner_id AS owner_id, o.name AS owner_name,
               d.kind AS kind, d.reference AS reference, d.expires_on AS expires_on
          FROM vessel_documents d
          JOIN vessels v ON v.id = d.vessel_id
          JOIN owners o ON o.id = v.owner_id
         WHERE d.expires_on <= ?
           AND d.kind IN (?, ?)
         ORDER BY d.expires_on, v.name
        """,
        (horizon.isoformat(), COVERING[0].value, COVERING[1].value),
    ).fetchall()
    found = tuple(
        LapsingDocument(
            document_id=text(row, "document_id"),
            vessel_id=text(row, "vessel_id"),
            vessel_name=text(row, "vessel_name"),
            registration=text(row, "registration"),
            owner_id=text(row, "owner_id"),
            owner_name=text(row, "owner_name"),
            kind=text(row, "kind"),
            reference=opt_text(row, "reference"),
            expires_on=date.fromisoformat(text(row, "expires_on")),
            days_left=(date.fromisoformat(text(row, "expires_on")) - on).days,
        )
        for row in rows
    )
    return DocumentReport(on=on, window_days=window_days, rows=found)


def boats_without_cover(connection: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """The boats on the books with no insurance paper recorded at all."""
    rows = connection.execute(
        """
        SELECT v.id AS vessel_id, v.name AS vessel_name, o.name AS owner_name
          FROM vessels v
          JOIN owners o ON o.id = v.owner_id
         WHERE NOT EXISTS (
                   SELECT 1 FROM vessel_documents d
                    WHERE d.vessel_id = v.id AND d.kind = ?
               )
         ORDER BY o.name, v.name
        """,
        (DocumentKind.INSURANCE.value,),
    ).fetchall()
    return [
        (text(row, "vessel_id"), text(row, "vessel_name"), text(row, "owner_name")) for row in rows
    ]
