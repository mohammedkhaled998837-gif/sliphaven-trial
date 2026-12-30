"""Business metrics in the Prometheus text exposition format.

A marina office does not want a dashboard it has to build. It wants the numbers
its monitoring already scrapes: how full the marina is, what is outstanding, how
many contracts are running. This module reads them from the database and prints
them in the plain-text format Prometheus scrapes, either to stdout or to a file
its node exporter reads from disk.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.store.migrations import applied_versions

#: The content type Prometheus expects on a scrape endpoint.
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

_HELP = {
    "berths": "Berths the marina can let.",
    "berths_occupied": "Berths with a vessel on them today.",
    "contracts_active": "Seasonal contracts currently running.",
    "stays_afloat": "Stays with the vessel checked in.",
    "waitlist_waiting": "Owners waiting for a berth.",
    "waitlist_offered": "Offers standing with a waiting owner.",
    "occupancy_ratio": "Occupied berths as a share of all berths.",
    "invoices_issued": "Invoices issued so far.",
    "invoices_outstanding_cents": "Money invoiced and not yet paid, in cents.",
    "ledger_entries": "Entries in the append-only ledger.",
    "deposits_held_cents": "Money held for owners as deposits, in cents.",
    "schema_version": "Applied database migration.",
}

_COUNTERS = {"invoices_issued", "ledger_entries"}
_GAUGES = set(_HELP) - _COUNTERS


@dataclass(frozen=True, slots=True)
class Sample:
    name: str
    value: float
    help: str
    kind: str = "gauge"


def collect_metrics(connection: sqlite3.Connection, *, today: date) -> tuple[Sample, ...]:
    """Read every metric from the database in one pass."""
    counts = _counts(connection, today)
    samples = [
        Sample(name, float(value), _HELP[name], "counter" if name in _COUNTERS else "gauge")
        for name, value in counts.items()
    ]
    version = applied_versions(connection)
    samples.append(
        Sample("schema_version", float(version[-1] if version else 0), _HELP["schema_version"])
    )
    return tuple(samples)


def _counts(connection: sqlite3.Connection, today: date) -> dict[str, float]:
    stamp = today.isoformat()
    row = connection.execute(
        """
        SELECT
            (SELECT count(*) FROM berths) AS berths,
            (SELECT count(*) FROM berths WHERE status = 'in_service') AS berths_in_service,
            (SELECT count(*) FROM contracts WHERE status = 'active') AS contracts_active,
            (SELECT count(*) FROM stays WHERE status = 'checked_in') AS stays_afloat,
            (SELECT count(*) FROM waitlist_entries WHERE status = 'waiting') AS waitlist_waiting,
            (SELECT count(*) FROM waitlist_entries WHERE status = 'offered') AS waitlist_offered,
            (SELECT count(*) FROM invoices WHERE status = 'issued') AS invoices_issued,
            (SELECT coalesce(sum(total_cents - paid_cents - credited_cents - written_off_cents), 0)
                FROM invoices WHERE status = 'issued') AS outstanding_cents,
            (SELECT count(*) FROM ledger_entries) AS ledger_entries,
            (SELECT coalesce(sum(credit_cents) - sum(debit_cents), 0) FROM ledger_entries
                WHERE account = 'customer_deposits') AS deposits_held_cents
        """
    ).fetchone()
    berths = int(row["berths"])
    occupied = _occupied(connection, stamp)
    return {
        "berths": berths,
        "berths_occupied": occupied,
        "contracts_active": int(row["contracts_active"]),
        "stays_afloat": int(row["stays_afloat"]),
        "waitlist_waiting": int(row["waitlist_waiting"]),
        "waitlist_offered": int(row["waitlist_offered"]),
        "occupancy_ratio": round(occupied / berths, 4) if berths else 0.0,
        "invoices_issued": int(row["invoices_issued"]),
        "invoices_outstanding_cents": int(row["outstanding_cents"]),
        "ledger_entries": int(row["ledger_entries"]),
        "deposits_held_cents": int(row["deposits_held_cents"]),
    }


def _occupied(connection: sqlite3.Connection, stamp: str) -> int:
    """Berths holding a vessel today: a running contract or a live stay."""
    row = connection.execute(
        "SELECT count(*) AS occupied FROM ("
        "  SELECT berth_id FROM contracts"
        "   WHERE status = 'active' AND start_date <= ? AND end_date > ?"
        "  UNION SELECT berth_id FROM stays"
        "   WHERE status IN ('planned', 'checked_in')"
        "     AND arrival_date <= ? AND departure_date > ?)",
        (stamp, stamp, stamp, stamp),
    ).fetchone()
    return int(row["occupied"])


def render_prometheus(samples: tuple[Sample, ...], *, prefix: str = "sliphaven") -> str:
    """Render samples in the text exposition format, one family per metric."""
    lines: list[str] = []
    for sample in samples:
        name = f"{prefix}_{sample.name}"
        lines.append(f"# HELP {name} {sample.help}")
        lines.append(f"# TYPE {name} {sample.kind}")
        lines.append(f"{name} {_format(sample.value)}")
    return "\n".join(lines) + "\n"


def _format(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"
