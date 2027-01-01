"""A balanced double-entry ledger behind the invoices and payments.

Every money movement posts at least two entries in one group whose debits equal
its credits. The ledger is append-only: a correction is a new group, never an
edit, so a statement can always be rebuilt from the entries.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from sliphaven.errors import ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import LedgerEntry
from sliphaven.spec.enums import Account
from sliphaven.store.repositories.common import Audited, integer, opt_text, text

_COLUMNS = "id, group_id, account, debit_cents, credit_cents, memo, created_at"


@dataclass(frozen=True, slots=True)
class LedgerEntryInput:
    """One side of a posting."""

    account: Account
    debit: Money = field(default_factory=Money.zero)
    credit: Money = field(default_factory=Money.zero)

    def __post_init__(self) -> None:
        if self.debit.is_negative or self.credit.is_negative:
            raise ValidationError("ledger amounts cannot be negative")
        if self.debit.is_zero == self.credit.is_zero:
            raise ValidationError("a ledger entry is either a debit or a credit, not both")


class LedgerRepository(Audited):
    def billing_day(self, number: str) -> date | None:
        row = self._row("SELECT billed_on FROM invoice_days WHERE number=?", (number,))
        return date.fromisoformat(row["billed_on"]) if row else None

    def post(
        self, entries: Sequence[LedgerEntryInput], *, memo: str, on: date | None = None
    ) -> str:
        """Write one balanced group; return its id."""
        if len(entries) < 2:
            raise ValidationError("a posting needs at least two entries")
        debits = Money.sum(entry.debit for entry in entries)
        credits = Money.sum(entry.credit for entry in entries)
        if debits != credits:
            raise ValidationError(
                "a posting must balance", debits=str(debits), credits=str(credits)
            )
        clean_memo = memo.strip()
        if not clean_memo:
            raise ValidationError("a posting needs a memo")
        group_id = new_id("led", now=self._clock.now())
        stamp = self._clock.now().isoformat()
        for entry in entries:
            self._connection.execute(
                f"INSERT INTO ledger_entries ({_COLUMNS},posted_on)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id("ent", now=self._clock.now()),
                    group_id,
                    entry.account.value,
                    entry.debit.cents,
                    entry.credit.cents,
                    clean_memo,
                    stamp,
                    (on or self._clock.today()).isoformat(),
                ),
            )
        return group_id

    def entries_for_group(self, group_id: str) -> list[LedgerEntry]:
        rows = self._rows(
            f"SELECT {_COLUMNS},posted_on FROM ledger_entries WHERE group_id = ? ORDER BY id",
            (group_id,),
        )
        return [_to_entry(row) for row in rows]

    def entries(self, *, since: date | None = None, until: date | None = None) -> list[LedgerEntry]:
        """Every posting in a window, oldest first, for a trial balance somebody can read."""
        rows = self._rows(
            f"SELECT {_COLUMNS},posted_on"
            " FROM ledger_entries"
            " WHERE (? IS NULL OR posted_on >= ?)"
            "   AND (? IS NULL OR posted_on <= ?)"
            " ORDER BY posted_on,created_at,id",
            (
                None if since is None else since.isoformat(),
                None if since is None else since.isoformat(),
                None if until is None else until.isoformat(),
                None if until is None else until.isoformat(),
            ),
        )
        return [_to_entry(row) for row in rows]

    def balance(self, account: Account) -> Money:
        row = self._one(
            "SELECT coalesce(sum(debit_cents), 0) AS debits, "
            "coalesce(sum(credit_cents), 0) AS credits FROM ledger_entries WHERE account = ?",
            (account.value,),
        )
        return Money(integer(row, "debits") - integer(row, "credits"))

    def trial_balance(self, *, as_of: date | None = None) -> dict[str, int]:
        """Debit-minus-credit per account; the values sum to zero.

        With ``as_of`` the balance is read as it stood at the end of that day, which is how a
        month is closed: entries written afterwards are not allowed to change what was signed.
        """
        if as_of is None:
            rows = self._rows(
                "SELECT account, sum(debit_cents) - sum(credit_cents) AS net "
                "FROM ledger_entries GROUP BY account ORDER BY account"
            )
        else:
            from sliphaven.store.money_days import movements

            rows = movements(
                self._connection,
                "SELECT account,sum(debit_cents-credit_cents) net FROM dated_ledger "
                "GROUP BY account ORDER BY account",
                through=as_of,
            )
        return {text(row, "account"): integer(row, "net") for row in rows}

    def total_debits(self) -> Money:
        row = self._one("SELECT coalesce(sum(debit_cents), 0) AS total FROM ledger_entries")
        return Money(integer(row, "total"))


def _to_entry(row: sqlite3.Row) -> LedgerEntry:
    return LedgerEntry(
        id=text(row, "id"),
        group_id=text(row, "group_id"),
        account=text(row, "account"),
        debit=Money(integer(row, "debit_cents")),
        credit=Money(integer(row, "credit_cents")),
        memo=text(row, "memo"),
        created_at=text(row, "created_at"),
        posted_on=opt_text(row, "posted_on"),
    )
