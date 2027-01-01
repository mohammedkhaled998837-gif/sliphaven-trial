"""Helpers every repository shares: row reading, auditing and bound lists.

Row values come back as ``Any`` from SQLite, so the typed accessors here are the
single place that narrows them. Writing them once keeps a cast out of every
repository and keeps a schema drift loud: a missing column raises KeyError
instead of turning into a silent ``None``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import TypeVar

from sliphaven.clock import Clock
from sliphaven.errors import StorageError, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Invoice
from sliphaven.store.repositories.tables import TABLE_COLUMNS


def text(row: sqlite3.Row, key: str) -> str:
    value = row[key]
    if not isinstance(value, str):
        raise TypeError(f"column {key} is not text")
    return value


def opt_text(row: sqlite3.Row, key: str) -> str | None:
    value = row[key]
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"column {key} is not text")
    return value


def integer(row: sqlite3.Row, key: str) -> int:
    value = row[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"column {key} is not an integer")
    return value


def opt_integer(row: sqlite3.Row, key: str) -> int | None:
    value = row[key]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"column {key} is not an integer")
    return value


def flag(row: sqlite3.Row, key: str) -> bool:
    return integer(row, key) != 0


def fetch_all(
    connection: sqlite3.Connection, sql: str, params: Sequence[object] = ()
) -> list[sqlite3.Row]:
    """Run a query and return every row; the one place queries are executed."""
    return connection.execute(sql, tuple(params)).fetchall()


def fetch_one(
    connection: sqlite3.Connection, sql: str, params: Sequence[object] = ()
) -> sqlite3.Row | None:
    row: sqlite3.Row | None = connection.execute(sql, tuple(params)).fetchone()
    return row


def require_actor(actor: str) -> str:
    """Every mutation names who made it; a blank actor is refused."""
    if not isinstance(actor, str) or not actor.strip():
        raise ValidationError("every change must record a non-blank actor", given=repr(actor))
    return actor.strip()


def bound_list(values: Sequence[str]) -> str:
    """One JSON parameter for an IN list, read back with ``json_each``."""
    if not values:
        raise ValidationError("a bound list needs at least one value")
    return json.dumps(list(values))


def escape_like(fragment: str) -> str:
    """Escape LIKE wildcards so a search term is matched literally."""
    return fragment.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def insert_row(connection: sqlite3.Connection, table: str, values: Mapping[str, object]) -> None:
    """Insert one row from a mapping, with the columns checked against a closed set."""
    columns = tuple(values)
    _check_columns(table, columns)
    placeholders = ", ".join("?" for _ in columns)
    connection.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        tuple(values[column] for column in columns),
    )


def update_row(
    connection: sqlite3.Connection,
    table: str,
    *,
    key: Mapping[str, object],
    values: Mapping[str, object],
) -> None:
    """Update one row identified by ``key``, with both sides checked."""
    if not key:
        raise ValidationError("an update needs a key", table=table)
    if not values:
        raise ValidationError("an update needs at least one column", table=table)
    _check_columns(table, tuple(key))
    _check_columns(table, tuple(values))
    assignments = ", ".join(f"{column} = ?" for column in values)
    conditions = " AND ".join(f"{column} = ?" for column in key)
    connection.execute(
        f"UPDATE {table} SET {assignments} WHERE {conditions}",
        tuple(values[column] for column in values) + tuple(key[column] for column in key),
    )


def _check_columns(table: str, columns: Sequence[str]) -> None:
    allowed = TABLE_COLUMNS.get(table)
    if allowed is None:
        raise ValidationError("that table is not writable from a repository", table=table)
    unknown = [column for column in columns if column not in allowed]
    if unknown:
        raise ValidationError("that column is not part of the table", table=table, columns=unknown)


def record_audit(
    connection: sqlite3.Connection,
    clock: Clock,
    actor: str,
    action: str,
    entity: str,
    entity_id: str,
    detail: Mapping[str, object] | None = None,
) -> str:
    """Append one audit row; the only writer of ``audit_events``."""
    actor = require_actor(actor)
    event_id = new_id("aud", now=clock.now())
    connection.execute(
        "INSERT INTO audit_events (id, at, actor, action, entity, entity_id, detail) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            event_id,
            clock.now().isoformat(),
            actor,
            action,
            entity,
            entity_id,
            json.dumps(dict(detail or {}), sort_keys=True),
        ),
    )
    return event_id


class Audited:
    """A repository that records an audit row for every change it makes.

    Every repository holds a connection and a clock and writes what changed. That
    binding lives here once, so a write site says what changed instead of naming
    the connection and the clock again.
    """

    _connection: sqlite3.Connection
    _clock: Clock

    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        """Every repository is bound to one connection and one clock."""
        self._connection = connection
        self._clock = clock

    def _rows(self, sql: str, params: Sequence[object] = ()) -> list[sqlite3.Row]:
        """Every row a query returns, so a read site names only its SQL."""
        return list(self._connection.execute(sql, tuple(params)).fetchall())

    def _row(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Row | None:
        """The single row a lookup expects, or None when there is none."""
        found: sqlite3.Row | None = self._connection.execute(sql, tuple(params)).fetchone()
        return found

    def _one(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Row:
        """The row a query that cannot come back empty returns."""
        row = self._row(sql, params)
        if row is None:
            raise StorageError("a query that cannot be empty returned no row")
        return row

    def audit(
        self,
        action: str,
        entity: str,
        entity_id: str,
        detail: Mapping[str, object] | None = None,
        *,
        actor: str,
    ) -> str:
        return record_audit(self._connection, self._clock, actor, action, entity, entity_id, detail)


def require_vessel_of_owner(
    connection: sqlite3.Connection, clock: Clock, owner_id: str, vessel_id: str
) -> None:
    """Refuse a boat that belongs to somebody else.

    The database would refuse the row too, but as a foreign-key failure with no
    explanation; a booking desk that mixed two owners up needs to be told which
    of the two ids is wrong.
    """
    from sliphaven.store.repositories.vessels import VesselRepository

    vessel = VesselRepository(connection, clock).get(vessel_id)
    if vessel.owner_id != owner_id:
        raise ValidationError(
            "that vessel belongs to another owner",
            vessel=vessel_id,
            owner=owner_id,
            vessel_owner=vessel.owner_id,
        )


def now_iso(clock: Clock) -> str:
    return clock.now().isoformat()


class Where:
    """A WHERE clause built from the filters a caller actually passed.

    Every list query on a repository takes optional filters and would otherwise
    rebuild the same clause list, so the shape lives here once: an equality is
    added only when a value was given, and a raw fragment carries its own
    parameters for the range and search cases.
    """

    def __init__(self) -> None:
        self._clauses: list[str] = []
        self.params: list[object] = []

    def equals(self, column: str, value: object | None) -> Where:
        if value is not None:
            self._clauses.append(f"{column} = ?")
            self.params.append(value)
        return self

    def raw(self, clause: str, *values: object | None) -> Where:
        if any(value is None for value in values):
            return self
        self._clauses.append(clause)
        self.params.extend(values)
        return self

    def clause(self) -> str:
        return f" WHERE {' AND '.join(self._clauses)}" if self._clauses else ""


T = TypeVar("T")


def select_by_ids(
    repository: Audited,
    table: str,
    columns: str,
    ids: list[str],
    *,
    order_by: str,
    mapper: Callable[[sqlite3.Row], T],
) -> list[T]:
    """Rows for a list of ids in one query, in the order the table declares.

    Every repository has the same "fetch these ids" method, and the only thing
    that changes between them is the table, the columns and how a row is turned
    back into a record.
    """
    if not ids:
        return []
    rows = repository._rows(
        f"SELECT {columns} FROM {table} "
        f"WHERE id IN (SELECT value FROM json_each(?)) ORDER BY {order_by}",
        (bound_list(ids),),
    )
    return [mapper(row) for row in rows]


def totals_by_subject(
    connection: sqlite3.Connection,
    *,
    table: str,
    quantity: str,
    subject_kind: str,
    period: DateRange,
    noun: str,
) -> dict[str, int]:
    """Sum one metered quantity per contract or per stay inside a period.

    Meters and water read the same way: pick the subject column, sum the
    quantity over the rows that have a subject, group by it. Two copies of that
    query is how one of them ends up including rows the other excludes.
    """
    if subject_kind not in ("contract", "stay"):
        raise ValidationError(f"{noun} totals need a contract or stay subject", given=subject_kind)
    column = "contract_id" if subject_kind == "contract" else "stay_id"
    rows = connection.execute(
        f"SELECT {column} AS subject, sum({quantity}) AS total FROM {table} "
        f"WHERE {column} IS NOT NULL AND read_on >= ? AND read_on < ? GROUP BY {column}",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return {text(row, "subject"): integer(row, "total") for row in rows}


def require_bill_issued(invoice: Invoice, day: date) -> None:
    """Nothing can settle or reduce a bill before the day it was issued."""
    if invoice.issued_on and day < invoice.issued_on:
        raise ValidationError(
            f"{invoice.number} was issued on {invoice.issued_on}, so nothing against it can be "
            f"dated {day}. Use --on {invoice.issued_on} or later"
        )


def require_billable_agreement(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    contract_id: str | None,
    stay_id: str | None,
) -> None:
    """Refuse a reading against an agreement that can never be billed.

    A reading on a cancelled stay, or on a contract that is still a draft, is
    accepted by the table and then quietly left out of every invoice: the office
    believes the power was charged and it never is. The refusal names the state
    instead of losing the money.
    """
    from sliphaven.spec.enums import ContractStatus, StayStatus
    from sliphaven.store.repositories.contracts import ContractRepository
    from sliphaven.store.repositories.stays import StayRepository

    if stay_id is not None:
        stay = StayRepository(connection, clock).get(stay_id)
        if stay.status is StayStatus.CANCELLED:
            raise ValidationError(
                "a cancelled stay cannot carry a reading", stay=stay_id, status=stay.status.value
            )
    if contract_id is not None:
        contract = ContractRepository(connection, clock).get(contract_id)
        if contract.status is ContractStatus.DRAFT:
            raise ValidationError(
                "a draft contract cannot carry a reading",
                contract=contract_id,
                status=contract.status.value,
            )


def require_reading_on_agreement(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    contract_id: str | None,
    stay_id: str | None,
    read_on: date,
) -> None:
    """Refuse a reading dated outside the agreement it is recorded against.

    A reading before the season started or after it ended can never be billed: the
    invoice only looks at days the agreement covers, so the units vanish while the
    office believes they were charged. It also breaks the chain the next reading is
    compared against, which is how a lower reading is spotted.
    """
    from sliphaven.store.repositories.contracts import ContractRepository
    from sliphaven.store.repositories.stays import StayRepository

    if stay_id is not None:
        period = StayRepository(connection, clock).get(stay_id).period
        subject = {"stay": stay_id}
    elif contract_id is not None:
        period = ContractRepository(connection, clock).get(contract_id).period
        subject = {"contract": contract_id}
    else:  # the caller already refused this, so it is a programming mistake
        raise ValidationError("a reading needs an agreement to belong to")
    if (
        contract_id
        and not connection.execute(
            "SELECT 1 FROM billable_contracts WHERE id=? AND start_date<=? AND service_end>?",
            (contract_id, read_on.isoformat(), read_on.isoformat()),
        ).fetchone()
    ):
        raise ValidationError(
            "a reading has to fall inside the agreement's own period",
            read_on=read_on.isoformat(),
            agreement_period=str(period),
            **subject,
        )
    if not (period.start <= read_on < period.end):
        raise ValidationError(
            "a reading has to fall inside the agreement's own period",
            read_on=read_on.isoformat(),
            agreement_period=str(period),
            **subject,
        )

    invoice = connection.execute(
        "SELECT number FROM invoices WHERE subject_id=? AND status='issued' "
        "AND period_start<=? AND period_end>?",
        (contract_id or stay_id, read_on.isoformat(), read_on.isoformat()),
    ).fetchone()
    if invoice:
        raise ValidationError(
            f"already billed on {invoice[0]}. Use meter correct or water correct with --rebill "
            f"for an existing reading, or invoice charge --invoice {invoice[0]} "
            "--kind power|water --description TEXT --amount MONEY for missing usage."
        )
