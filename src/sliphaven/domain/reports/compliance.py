"""The papers that are missing, expired, or about to run out.

A marina is asked for a boat's insurance and registration by the harbour master
and by its own contract, and the office finds out they lapsed when a claim
arrives. This report reads the dates on file and names the boats that would fail
that question today, or will within the notice the marina allows itself.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.errors import ValidationError
from sliphaven.spec.enums import DocumentKind
from sliphaven.store.repositories.common import text

REQUIRED: tuple[DocumentKind, ...] = (DocumentKind.INSURANCE, DocumentKind.REGISTRATION)


@dataclass(frozen=True, slots=True)
class ComplianceRow:
    vessel_id: str
    vessel_name: str
    registration: str
    kind: DocumentKind
    state: str
    expires_on: date | None
    days_left: int | None

    @property
    def is_missing(self) -> bool:
        return self.state == "missing"


@dataclass(frozen=True, slots=True)
class ComplianceReport:
    day: date
    notice_days: int
    rows: tuple[ComplianceRow, ...]
    vessels_checked: int

    @property
    def count(self) -> int:
        return len(self.rows)

    def of_state(self, state: str) -> tuple[ComplianceRow, ...]:
        return tuple(row for row in self.rows if row.state == state)

    @property
    def missing(self) -> tuple[ComplianceRow, ...]:
        return self.of_state("missing")

    @property
    def expired(self) -> tuple[ComplianceRow, ...]:
        return self.of_state("expired")

    @property
    def expiring(self) -> tuple[ComplianceRow, ...]:
        return self.of_state("expiring")

    @property
    def compliant_vessels(self) -> int:
        return self.vessels_checked - len({row.vessel_id for row in self.rows})


def build_compliance_report(
    connection: sqlite3.Connection,
    day: date,
    *,
    notice_days: int = 30,
    required: tuple[DocumentKind, ...] = REQUIRED,
) -> ComplianceReport:
    """Every boat whose papers are missing, expired, or expiring soon."""
    if notice_days < 0:
        raise ValidationError("notice days cannot be negative", given=notice_days)
    vessels = connection.execute(
        "SELECT id, name, registration FROM vessels ORDER BY name"
    ).fetchall()
    documents = connection.execute(
        "SELECT vessel_id, kind, expires_on FROM vessel_documents"
    ).fetchall()
    on_file: dict[str, dict[DocumentKind, date]] = {}
    for document in documents:
        on_file.setdefault(text(document, "vessel_id"), {})[
            DocumentKind.parse(text(document, "kind"))
        ] = date.fromisoformat(text(document, "expires_on"))
    rows: list[ComplianceRow] = []
    for vessel in vessels:
        vessel_id = text(vessel, "id")
        for kind in required:
            row = _row_for(
                vessel_id, vessel, kind, on_file.get(vessel_id, {}).get(kind), day, notice_days
            )
            if row is not None:
                rows.append(row)
    rows.sort(
        key=lambda row: (row.state != "missing", row.days_left if row.days_left is not None else -1)
    )
    return ComplianceReport(
        day=day, notice_days=notice_days, rows=tuple(rows), vessels_checked=len(vessels)
    )


def _row_for(
    vessel_id: str,
    vessel: object,
    kind: DocumentKind,
    expires_on: date | None,
    day: date,
    notice_days: int,
) -> ComplianceRow | None:
    """The row this boat's paper deserves, or nothing when it is still valid."""
    name = text(vessel, "name")  # type: ignore[arg-type]
    registration = text(vessel, "registration")  # type: ignore[arg-type]
    if expires_on is None:
        return ComplianceRow(
            vessel_id=vessel_id,
            vessel_name=name,
            registration=registration,
            kind=kind,
            state="missing",
            expires_on=None,
            days_left=None,
        )
    days_left = (expires_on - day).days
    if days_left < 0:
        state = "expired"
    elif days_left <= notice_days:
        state = "expiring"
    else:
        return None
    return ComplianceRow(
        vessel_id=vessel_id,
        vessel_name=name,
        registration=registration,
        kind=kind,
        state=state,
        expires_on=expires_on,
        days_left=days_left,
    )
