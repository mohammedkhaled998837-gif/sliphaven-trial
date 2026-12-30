"""How much of the marina is in the database, and how much of it is empty space.

A marina's file grows all season: imports, meter readings, every reminder written down. Deleting
rows and correcting mistakes leaves the pages behind, so the file keeps its size long after the
records are gone. Compacting gives those pages back, and the table counts say which part of the
marina makes the file big, which is the question asked before a backup window is booked.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from sliphaven.errors import StorageError

#: The tables whose growth is worth naming when somebody asks why the file is large.
BUSIEST = (
    "audit_events",
    "meter_readings",
    "water_readings",
    "payments",
    "invoices",
    "invoice_lines",
    "contracts",
    "stays",
    "owner_notes",
)

#: Free pages under this share of the file are not worth a rewrite.
WORTH_COMPACTING = 0.05


@dataclass(frozen=True, slots=True)
class DatabaseSize:
    """The file, the pages it is made of, and how many of them hold nothing."""

    path: str
    bytes_on_disk: int
    page_size: int
    page_count: int
    free_pages: int

    @property
    def used_bytes(self) -> int:
        return (self.page_count - self.free_pages) * self.page_size

    @property
    def wasted_bytes(self) -> int:
        return self.free_pages * self.page_size

    @property
    def free_share(self) -> float:
        """How much of the file is pages that hold nothing, as a fraction of one."""
        if self.page_count <= 0:
            return 0.0
        return round(self.free_pages / self.page_count, 4)

    @property
    def worth_compacting(self) -> bool:
        return self.free_share >= WORTH_COMPACTING


@dataclass(frozen=True, slots=True)
class TableCount:
    """One table and how many rows it holds."""

    table: str
    rows: int


@dataclass(frozen=True, slots=True)
class Compaction:
    """What a compaction started with and what it left behind."""

    before: DatabaseSize
    after: DatabaseSize

    @property
    def reclaimed_bytes(self) -> int:
        return max(self.before.bytes_on_disk - self.after.bytes_on_disk, 0)


def _pragmas(connection: sqlite3.Connection) -> tuple[int, int, int]:
    """The page size, the page count and the free list, read in one place."""
    page_size = int(connection.execute("PRAGMA page_size").fetchone()[0])
    page_count = int(connection.execute("PRAGMA page_count").fetchone()[0])
    free_pages = int(connection.execute("PRAGMA freelist_count").fetchone()[0])
    return page_size, page_count, free_pages


def database_size(connection: sqlite3.Connection, path: Path | str) -> DatabaseSize:
    """The size of the database file and how much of it is free pages."""
    page_size, page_count, free_pages = _pragmas(connection)
    target = Path(str(path))
    on_disk = target.stat().st_size if target.exists() else 0
    return DatabaseSize(
        path=str(target),
        bytes_on_disk=on_disk,
        page_size=page_size,
        page_count=page_count,
        free_pages=free_pages,
    )


#: One statement per table the marina ships, written out rather than assembled: a row count is a
#: query against a table whose name is known when this file is read, not one built from a string.
_COUNT_STATEMENTS: dict[str, str] = {
    "audit_events": "SELECT COUNT(*) FROM audit_events",
    "berth_holds": "SELECT COUNT(*) FROM berth_holds",
    "berths": "SELECT COUNT(*) FROM berths",
    "closures": "SELECT COUNT(*) FROM closures",
    "contract_suspensions": "SELECT COUNT(*) FROM contract_suspensions",
    "contracts": "SELECT COUNT(*) FROM contracts",
    "credit_notes": "SELECT COUNT(*) FROM credit_notes",
    "deposits": "SELECT COUNT(*) FROM deposits",
    "docks": "SELECT COUNT(*) FROM docks",
    "invoice_late_fees": "SELECT COUNT(*) FROM invoice_late_fees",
    "invoice_lines": "SELECT COUNT(*) FROM invoice_lines",
    "invoice_reminders": "SELECT COUNT(*) FROM invoice_reminders",
    "invoices": "SELECT COUNT(*) FROM invoices",
    "ledger_entries": "SELECT COUNT(*) FROM ledger_entries",
    "marina_settings": "SELECT COUNT(*) FROM marina_settings",
    "marinas": "SELECT COUNT(*) FROM marinas",
    "meter_readings": "SELECT COUNT(*) FROM meter_readings",
    "owner_notes": "SELECT COUNT(*) FROM owner_notes",
    "owners": "SELECT COUNT(*) FROM owners",
    "payment_plans": "SELECT COUNT(*) FROM payment_plans",
    "payments": "SELECT COUNT(*) FROM payments",
    "plan_instalments": "SELECT COUNT(*) FROM plan_instalments",
    "power_tiers": "SELECT COUNT(*) FROM power_tiers",
    "rate_plans": "SELECT COUNT(*) FROM rate_plans",
    "refunds": "SELECT COUNT(*) FROM refunds",
    "schema_migrations": "SELECT COUNT(*) FROM schema_migrations",
    "stays": "SELECT COUNT(*) FROM stays",
    "vessel_documents": "SELECT COUNT(*) FROM vessel_documents",
    "vessels": "SELECT COUNT(*) FROM vessels",
    "waitlist_entries": "SELECT COUNT(*) FROM waitlist_entries",
    "water_readings": "SELECT COUNT(*) FROM water_readings",
    "work_orders": "SELECT COUNT(*) FROM work_orders",
    "write_offs": "SELECT COUNT(*) FROM write_offs",
}


def table_counts(connection: sqlite3.Connection) -> list[TableCount]:
    """Every table this build knows with its row count, largest first.

    A table the database holds and this list does not is named in the guard test rather than
    counted here, so adding one to a migration means adding its statement beside the others.
    """
    counts = []
    for table, statement in _COUNT_STATEMENTS.items():
        row = connection.execute(statement).fetchone()
        counts.append(TableCount(table=table, rows=int(row[0]) if row else 0))
    return sorted(counts, key=lambda count: (-count.rows, count.table))


def compact(connection: sqlite3.Connection, path: Path | str, *, force: bool = False) -> Compaction:
    """Give the free pages back to the filesystem.

    SQLite cannot vacuum inside a transaction, so the connection is committed first and the work
    runs on its own. A file with almost nothing free is left alone unless the operator insists:
    rewriting a database to reclaim a handful of pages costs more than it saves.
    """
    before = database_size(connection, path)
    if not before.worth_compacting and not force:
        return Compaction(before=before, after=before)
    connection.commit()
    try:
        connection.execute("VACUUM")
    except sqlite3.Error as error:
        raise StorageError("the database could not be compacted", reason=str(error)) from error
    after = database_size(connection, path)
    return Compaction(before=before, after=after)
