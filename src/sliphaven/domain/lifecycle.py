"""Allowed state transitions.

The tables are the contract: a transition that is not listed raises before
anything is written, so an operator cannot take a terminated contract back to
active by mistyping a status.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypeVar

from sliphaven.errors import StateTransitionError
from sliphaven.spec.enums import ContractStatus, InvoiceStatus, StayStatus, WaitlistStatus

StatusT = TypeVar("StatusT")

CONTRACT_TRANSITIONS: Mapping[ContractStatus, frozenset[ContractStatus]] = {
    ContractStatus.DRAFT: frozenset({ContractStatus.ACTIVE, ContractStatus.TERMINATED}),
    ContractStatus.ACTIVE: frozenset({ContractStatus.SUSPENDED, ContractStatus.TERMINATED}),
    ContractStatus.SUSPENDED: frozenset({ContractStatus.ACTIVE, ContractStatus.TERMINATED}),
    ContractStatus.TERMINATED: frozenset(),
}

STAY_TRANSITIONS: Mapping[StayStatus, frozenset[StayStatus]] = {
    StayStatus.PLANNED: frozenset({StayStatus.CHECKED_IN, StayStatus.CANCELLED}),
    StayStatus.CHECKED_IN: frozenset({StayStatus.CHECKED_OUT, StayStatus.CANCELLED}),
    StayStatus.CHECKED_OUT: frozenset(),
    StayStatus.CANCELLED: frozenset(),
}

INVOICE_TRANSITIONS: Mapping[InvoiceStatus, frozenset[InvoiceStatus]] = {
    InvoiceStatus.DRAFT: frozenset({InvoiceStatus.ISSUED, InvoiceStatus.VOID}),
    InvoiceStatus.ISSUED: frozenset({InvoiceStatus.VOID}),
    InvoiceStatus.VOID: frozenset(),
}

WAITLIST_TRANSITIONS: Mapping[WaitlistStatus, frozenset[WaitlistStatus]] = {
    WaitlistStatus.WAITING: frozenset({WaitlistStatus.OFFERED, WaitlistStatus.WITHDRAWN}),
    WaitlistStatus.OFFERED: frozenset({WaitlistStatus.PLACED, WaitlistStatus.WITHDRAWN}),
    WaitlistStatus.PLACED: frozenset(),
    WaitlistStatus.WITHDRAWN: frozenset(),
}


def require_transition(
    current: StatusT,
    target: StatusT,
    table: Mapping[StatusT, frozenset[StatusT]],
    *,
    subject: str = "record",
) -> None:
    """Raise unless ``current`` may move to ``target``."""
    if current == target:
        return
    allowed = table.get(current, frozenset())
    if target not in allowed:
        raise StateTransitionError(
            f"a {subject} cannot move from {current} to {target}",
            subject=subject,
            current=str(current),
            target=str(target),
            allowed=sorted(str(status) for status in allowed),
        )
