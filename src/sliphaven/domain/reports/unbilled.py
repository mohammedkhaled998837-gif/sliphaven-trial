"""The billing that has not happened yet.

A month can close with an active contract that was never invoiced, or a stay
that left without a bill, and nothing about the marina looks wrong until the
revenue report comes in short. This report names those agreements before the
month is closed, so the invoice run is checked against a list instead of a
memory.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.domain.reports.agreements import AgreementRow, agreement_rows
from sliphaven.periods import DateRange

_QUERY = """
SELECT 'contract' AS kind, c.id AS subject_id, b.code AS berth, o.name AS owner
  FROM contract_terms c
  JOIN berths b ON b.id = c.berth_id
  JOIN owners o ON o.id = c.owner_id
 WHERE date(?,'-1 day') BETWEEN c.since AND c.until_day
   AND c.start_date < ? AND c.agreed_end > ?
   AND NOT EXISTS (
       SELECT 1 FROM invoices i
        WHERE i.subject_kind = 'contract' AND i.subject_id = c.id
          AND nullif(i.issued_on,'') IS NOT NULL
          AND (i.voided_on IS NULL OR i.voided_on >= ?)
          AND i.period_start < ? AND i.period_end > ?
   )
UNION ALL
SELECT 'stay' AS kind, s.id AS subject_id, b.code AS berth, o.name AS owner
  FROM stays s
  JOIN berths b ON b.id = s.berth_id
  JOIN owners o ON o.id = s.owner_id
 WHERE s.status = 'checked_out'
   AND s.checked_out_on >= ? AND s.checked_out_on < ?
   AND NOT EXISTS (
       SELECT 1 FROM invoices i
        WHERE i.subject_kind = 'stay' AND i.subject_id = s.id AND nullif(i.issued_on,'') IS NOT NULL
          AND (i.voided_on IS NULL OR i.voided_on >= ?)
   )
ORDER BY berth, kind, subject_id
"""


@dataclass(frozen=True, slots=True)
class UnbilledReport:
    period: DateRange
    rows: tuple[AgreementRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def contracts(self) -> int:
        return sum(1 for row in self.rows if row.kind == "contract")

    @property
    def stays(self) -> int:
        return sum(1 for row in self.rows if row.kind == "stay")


def build_unbilled_report(connection: sqlite3.Connection, period: DateRange) -> UnbilledReport:
    """Agreements live in the period that no issued invoice covers."""
    start = period.start.isoformat()
    end = period.end.isoformat()
    return UnbilledReport(
        period=period,
        rows=agreement_rows(
            connection, _QUERY, (end, end, start, end, end, start, start, end, end)
        ),
    )
