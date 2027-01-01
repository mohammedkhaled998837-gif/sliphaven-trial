"""Turning what an operator typed into the record it means.

An operator knows an owner by name, a boat by its registration, a berth by its
code. The store keys everything by id, and a wrong id used to reach the database
as `FOREIGN KEY constraint failed`, which names neither the record nor the field.
Each resolver here accepts an id or the name a person would use, and refuses with
a message that says which kind of record was not found and what was asked for.
"""

from __future__ import annotations

import sqlite3

from sliphaven.clock import Clock
from sliphaven.errors import NotFoundError
from sliphaven.spec.entities import Berth, Invoice, Owner, RatePlan, Vessel
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.vessels import VesselRepository


def owner(connection: sqlite3.Connection, clock: Clock, reference: str) -> Owner:
    """An owner by id or by name, refusing with the name the operator used."""
    found = OwnerRepository(connection, clock)
    for candidate in found.list_all():
        if reference in (candidate.id, candidate.name):
            return candidate
    for candidate in found.list_all():
        if candidate.name.casefold() == reference.casefold():
            return candidate
    raise NotFoundError("no owner with that id or name", owner=reference)


def vessel(connection: sqlite3.Connection, clock: Clock, reference: str) -> Vessel:
    """A vessel by id or by registration."""
    found = VesselRepository(connection, clock)
    for candidate in found.list_all():
        if reference in (candidate.id, candidate.registration):
            return candidate
    for candidate in found.list_all():
        if candidate.registration.casefold() == reference.casefold():
            return candidate
    raise NotFoundError("no vessel with that id or registration", vessel=reference)


def berth(connection: sqlite3.Connection, clock: Clock, reference: str) -> Berth:
    """A berth by id or by its code on the walkway."""
    found = BerthRepository(connection, clock)
    matches = [
        candidate for candidate in found.list_all() if reference in (candidate.id, candidate.code)
    ]
    if len(matches) > 1:
        raise NotFoundError(
            "more than one berth carries that code; use the id",
            berth=reference,
            berths=[candidate.id for candidate in matches],
        )
    if not matches:
        raise NotFoundError("no berth with that id or code", berth=reference)
    return matches[0]


def place(
    connection: sqlite3.Connection, clock: Clock, berth_ref: str | None, dock_ref: str | None
) -> tuple[str | None, str | None]:
    """The ids of the berth or the dock a command was pointed at, whichever was given."""
    return (
        berth(connection, clock, berth_ref).id if berth_ref else None,
        DockRepository(connection, clock).resolve(dock_ref).id if dock_ref else None,
    )


def place_codes(connection: sqlite3.Connection, clock: Clock) -> dict[str, str]:
    """What is painted on each berth and dock, by the id the records keep."""
    berths = {item.id: item.code for item in BerthRepository(connection, clock).list_all()}
    docks = {item.id: item.code for item in DockRepository(connection, clock).list_all()}
    return berths | docks


def invoice(connection: sqlite3.Connection, clock: Clock, reference: str) -> Invoice:
    """An invoice by id or by the number printed on it."""
    found = InvoiceRepository(connection, clock)
    for candidate in found.list_all():
        if reference in (candidate.id, candidate.number):
            return candidate
    for candidate in found.list_all():
        if candidate.number.casefold() == reference.casefold():
            return candidate
    raise NotFoundError("no invoice with that id or number", invoice=reference)


def rate_plan(connection: sqlite3.Connection, clock: Clock, reference: str) -> RatePlan:
    """A tariff by id or by its code."""
    found = RatePlanRepository(connection, clock)
    for candidate in found.list_all():
        if reference in (candidate.id, candidate.code):
            return candidate
    for candidate in found.list_all():
        if candidate.code.casefold() == reference.casefold():
            return candidate
    raise NotFoundError("no rate plan with that id or code", plan=reference)
