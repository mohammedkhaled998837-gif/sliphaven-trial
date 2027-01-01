"""Which rows of a bank file the books have already.

A bank file says nothing that tells two equal payments apart, so the rows are counted. With
one such payment on file the first equal row is that payment, and a second one is new money.
"""

from __future__ import annotations

from datetime import date

from sliphaven.money import Money
from sliphaven.store.repositories.payments import PaymentRepository

Row = tuple[str, int, str, date, str]


class OnFile:
    """Match each row against the payments that stood before the file was read."""

    def __init__(self, payments: PaymentRepository) -> None:
        self._payments = payments
        self._left: dict[Row, int] = {}

    def holds(
        self, invoice_id: str, amount: Money, method: str, received_on: date, reference: str | None
    ) -> bool:
        key = (invoice_id, amount.cents, method, received_on, reference or "")
        if key not in self._left:
            self._left[key] = self._payments.on_file(
                invoice_id,
                amount=amount,
                method=method,
                received_on=received_on,
                reference=reference,
            )
        if self._left[key] == 0:
            return False
        self._left[key] -= 1
        return True
