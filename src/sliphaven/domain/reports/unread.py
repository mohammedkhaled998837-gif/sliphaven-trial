"""The meters nobody read.

Power is billed from the meter, so an occupied berth with no reading in the
month is money the marina will not collect. The report names the agreements
that are live in the period and still have no reading, before the invoices go
out rather than after the owner queries the bill.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.domain.reports.agreements import AgreementRow, agreement_rows
from sliphaven.periods import DateRange

_QUERY = """
SELECT 'contract' AS kind, c.id AS subject_id, b.code AS berth, o.name AS owner
  FROM contract_terms c
  JOIN berths b ON b.id = (SELECT u.berth_id FROM berth_use u
                            WHERE u.id = c.id AND u.from_date < ?
                            ORDER BY u.from_date DESC LIMIT 1)
  JOIN owners o ON o.id = c.owner_id
 WHERE date(?,'-1 day') BETWEEN c.since AND c.until_day
   AND c.start_date < ? AND c.agreed_end > ?
   AND NOT EXISTS (
       SELECT 1 FROM power_intervals m
        WHERE m.contract_id = c.id AND m.read_on >= ? AND m.read_on < ?
   )
UNION ALL
SELECT 'stay' AS kind, s.id AS subject_id, b.code AS berth, o.name AS owner
  FROM occupied_stays s
  JOIN berths b ON b.id = (SELECT u.berth_id FROM berth_use u
                            WHERE u.id = s.id AND u.from_date < ?
                            ORDER BY u.from_date DESC LIMIT 1)
  JOIN owners o ON o.id = s.owner_id
 WHERE s.arrival_date < ? AND s.service_end > ?
   AND NOT EXISTS (
       SELECT 1 FROM power_intervals m
        WHERE m.stay_id = s.id AND m.read_on >= ? AND m.read_on < ?
   )
ORDER BY berth, kind, subject_id
"""


@dataclass(frozen=True, slots=True)
class UnreadReport:
    period: DateRange
    unread: tuple[AgreementRow, ...]

    @property
    def count(self) -> int:
        return len(self.unread)

    @property
    def contracts(self) -> int:
        return sum(1 for row in self.unread if row.kind == "contract")

    @property
    def stays(self) -> int:
        return sum(1 for row in self.unread if row.kind == "stay")


def build_unread_report(connection: sqlite3.Connection, period: DateRange) -> UnreadReport:
    """Agreements live in the period with no meter reading inside it."""
    params = (
        period.end.isoformat(),
        period.end.isoformat(),
        period.end.isoformat(),
        period.start.isoformat(),
        period.start.isoformat(),
        period.end.isoformat(),
        period.end.isoformat(),
        period.end.isoformat(),
        period.start.isoformat(),
        period.start.isoformat(),
        period.end.isoformat(),
    )
    return UnreadReport(period=period, unread=agreement_rows(connection, _QUERY, params))
