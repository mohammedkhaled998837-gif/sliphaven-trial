"""The lines an invoice statement carries under its table.

A statement is read by an owner, not by the office: the fee has to say how it was
worked out, and a disputed invoice has to say why nobody is chasing it. Both are
pure functions of what the invoice holds, so they live here rather than inside the
command that prints them.
"""

from __future__ import annotations

from collections.abc import Sequence

from sliphaven.spec.entities import Invoice, LateFeeRecord


def dispute_note(invoice: Invoice) -> str:
    """The line that says an invoice is under dispute, or nothing."""
    if not invoice.disputed or invoice.disputed_on is None:
        return ""
    # The bill stands, so the statement has to say why it is not being chased.
    return f"\ndisputed since {invoice.disputed_on.isoformat()}: {invoice.dispute_reason}"


def late_fee_note(fees: Sequence[LateFeeRecord]) -> str:
    """The fees with how each was worked out, or nothing.

    The days are how late the invoice was that day, not the days the charge covers:
    a daily sweep charges the difference, so the figure alone would mislead.
    """
    if not fees:
        return ""
    return "\nlate fees: " + ", ".join(
        f"{fee.amount} on {fee.charged_on.isoformat()} "
        f"(accrued to day {fee.days_late} at {fee.rate_bps / 100:.2f}%)"
        for fee in fees
    )
