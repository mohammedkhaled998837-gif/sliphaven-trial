"""Invariants that must hold across tables, checked on demand.

Every rule in this module is a claim the rest of the code makes about the data:
a ledger group balances, a berth never holds two running contracts at once, an
invoice total is the sum of its lines. The repositories enforce them when they
write; this is how an operator proves it afterwards, on a database that may have
been edited by hand, restored from a backup, or carried over from another tool.

A check returns the offending rows rather than a boolean, so a finding names the
records to look at.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from sliphaven.spec.enums import ContractStatus, StayStatus

_ACTIVE_CONTRACT = ContractStatus.ACTIVE.value
_LIVE_STAYS = (StayStatus.PLANNED.value, StayStatus.CHECKED_IN.value)


@dataclass(frozen=True, slots=True)
class Check:
    """One invariant and the query that lists the rows breaking it."""

    name: str
    summary: str
    sql: str
    params: tuple[object, ...] = ()


@dataclass(frozen=True, slots=True)
class Finding:
    check: str
    summary: str
    rows: tuple[dict[str, object], ...]


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    """What the checks found, in the order the checks are declared."""

    findings: tuple[Finding, ...]
    checks_run: int

    @property
    def is_clean(self) -> bool:
        return not self.findings

    @property
    def row_count(self) -> int:
        return sum(len(finding.rows) for finding in self.findings)


CHECKS: tuple[Check, ...] = (
    Check(
        name="ledger.balanced",
        summary="every ledger group has debits equal to credits",
        sql=(
            "SELECT group_id, sum(debit_cents) AS debit, sum(credit_cents) AS credit "
            "FROM ledger_entries GROUP BY group_id "
            "HAVING sum(debit_cents) <> sum(credit_cents)"
        ),
    ),
    Check(
        name="contract.no_overlap",
        summary="no berth holds two running contracts at the same time",
        sql=(
            "SELECT a.id AS left_contract, b.id AS right_contract, a.berth_id "
            "FROM berth_use a JOIN berth_use b "
            "ON a.berth_id = b.berth_id AND a.id < b.id "
            "WHERE a.kind = 'contract' AND b.kind = 'contract' AND a.status = ? AND b.status = ? "
            "AND a.from_date < b.to_date AND b.from_date < a.to_date"
        ),
        params=(_ACTIVE_CONTRACT, _ACTIVE_CONTRACT),
    ),
    Check(
        name="stay.no_overlap",
        summary="no berth holds two live stays at the same time",
        sql=(
            "SELECT a.id AS left_stay, b.id AS right_stay, a.berth_id "
            "FROM berth_use a JOIN berth_use b "
            "ON a.berth_id = b.berth_id AND a.id < b.id "
            "WHERE a.kind = 'stay' AND b.kind = 'stay' "
            "AND a.status IN (?, ?) AND b.status IN (?, ?) "
            "AND a.from_date < b.to_date AND b.from_date < a.to_date"
        ),
        params=(*_LIVE_STAYS, *_LIVE_STAYS),
    ),
    Check(
        name="contract.vessel_owner",
        summary="a contract's vessel belongs to the owner on the contract",
        sql=(
            "SELECT c.id AS contract, c.owner_id, v.owner_id AS vessel_owner "
            "FROM contracts c JOIN vessels v ON v.id = c.vessel_id "
            "WHERE c.owner_id <> v.owner_id"
        ),
    ),
    Check(
        name="invoice.totals",
        summary="an invoice total is the sum of its lines",
        sql=(
            "SELECT i.id AS invoice, i.number, i.total_cents, "
            "coalesce(sum(l.amount_cents), 0) AS lines_cents "
            "FROM invoices i LEFT JOIN invoice_lines l ON l.invoice_id = i.id "
            "GROUP BY i.id HAVING i.total_cents <> coalesce(sum(l.amount_cents), 0)"
        ),
    ),
    Check(
        name="refund.within_payments",
        summary="a refund never exceeds what its invoice has taken in",
        sql=(
            "SELECT i.id AS invoice, i.number, i.paid_cents, "
            "coalesce((SELECT sum(r.amount_cents) FROM refunds r WHERE r.invoice_id = i.id), 0)"
            " AS refunded_cents FROM invoices i WHERE refunded_cents > "
            "(SELECT coalesce(sum(amount_cents),0) FROM payments "
            "WHERE invoice_id=i.id AND reversed_on IS NULL)"
        ),
    ),
    Check(
        name="invoice.not_overpaid",
        summary="only documented credits may leave a refundable cash balance",
        sql=(
            "SELECT id AS invoice, number, total_cents, "
            "paid_cents + credited_cents + written_off_cents AS settled "
            "FROM invoices i WHERE paid_cents+credited_cents+written_off_cents > total_cents "
            "+ (SELECT coalesce(sum(amount_cents),0) FROM credit_notes n WHERE n.invoice_id=i.id "
            "AND n.revenue_kind IN ('berth','power','water')) "
            "OR credited_cents+written_off_cents>total_cents"
        ),
    ),
    Check(
        name="payment.matches_invoice",
        summary="the payments less the refunds add up to the invoice's paid total",
        sql=(
            "SELECT i.id AS invoice, i.number, i.paid_cents, "
            "coalesce(sum(m.paid),0) AS payments_cents FROM invoices i "
            "LEFT JOIN money_movements m ON m.invoice_id=i.id "
            "GROUP BY i.id HAVING i.paid_cents<>coalesce(sum(m.paid),0)"
        ),
    ),
    Check(
        name="deposit.within_agreement",
        summary="a contract never holds more than the deposit agreed on it",
        sql=(
            "SELECT d.contract_id, sum(CASE d.kind WHEN 'received' THEN d.amount_cents "
            "WHEN 'restored' THEN d.amount_cents ELSE -d.amount_cents END) AS held, "
            "c.deposit_cents "
            "FROM deposits d JOIN contracts c ON c.id = d.contract_id "
            "GROUP BY d.contract_id "
            "HAVING sum(CASE d.kind WHEN 'received' THEN d.amount_cents "
            "WHEN 'restored' THEN d.amount_cents ELSE -d.amount_cents END) > c.deposit_cents"
        ),
    ),
    Check(
        name="invoice.matches_receivable",
        summary="the receivables in the ledger are the invoices still owed",
        sql=(
            "SELECT ledger_cents, invoice_cents FROM (SELECT "
            "(SELECT coalesce(sum(debit_cents) - sum(credit_cents), 0) FROM ledger_entries "
            " WHERE account = 'receivable') AS ledger_cents, "
            "(SELECT coalesce(sum(total_cents - paid_cents - credited_cents "
            " - written_off_cents), 0) FROM invoices WHERE status = 'issued') AS invoice_cents) "
            "WHERE ledger_cents <> invoice_cents"
        ),
    ),
    Check(
        name="deposit.matches_ledger",
        summary="the deposits held agree with the liability in the ledger",
        sql=(
            "SELECT ledger_held, records_held FROM (SELECT "
            "(SELECT coalesce(sum(credit_cents) - sum(debit_cents), 0) FROM ledger_entries "
            " WHERE account = 'customer_deposits') AS ledger_held, "
            "(SELECT coalesce(sum(CASE kind WHEN 'received' THEN amount_cents "
            " WHEN 'restored' THEN amount_cents ELSE -amount_cents END), 0)"
            " FROM deposits) AS records_held) "
            "WHERE ledger_held <> records_held"
        ),
    ),
    Check(
        name="contract.dates",
        summary="a contract ends after it starts",
        sql=(
            "SELECT id AS contract, start_date, end_date "
            "FROM contracts WHERE end_date <= start_date"
        ),
    ),
    Check(
        name="invoice.subject",
        summary="an invoice points at a contract or a stay that exists",
        sql=(
            "SELECT i.id AS invoice, i.number, i.subject_kind, i.subject_id "
            "FROM invoices i WHERE "
            "(i.subject_kind = 'contract' AND NOT EXISTS "
            "  (SELECT 1 FROM contracts c WHERE c.id = i.subject_id)) "
            "OR (i.subject_kind = 'stay' AND NOT EXISTS "
            "  (SELECT 1 FROM stays s WHERE s.id = i.subject_id))"
        ),
    ),
)


def run_checks(connection: sqlite3.Connection, checks: Sequence[Check] = CHECKS) -> IntegrityReport:
    """Run every check and return the rows that break them."""
    findings: list[Finding] = []
    for check in checks:
        rows = connection.execute(check.sql, check.params).fetchall()
        if rows:
            findings.append(
                Finding(
                    check=check.name,
                    summary=check.summary,
                    rows=tuple(dict(row) for row in rows),
                )
            )
    return IntegrityReport(findings=tuple(findings), checks_run=len(checks))
