"""One object carries the database, the clock, the actor and the output mode.

Commands receive it from click, so no command reads the environment, opens a
connection of its own, or decides how to print. That is what keeps a command
thin enough to read in one screen.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field

import click

from sliphaven.clock import Clock, SystemClock
from sliphaven.config import Settings
from sliphaven.domain.fit import FitPolicy
from sliphaven.errors import ValidationError
from sliphaven.store.connection import close, connect
from sliphaven.store.migrations import apply_migrations


@dataclass
class AppContext:
    settings: Settings
    clock: Clock = field(default_factory=SystemClock)
    json_output: bool = False
    actor: str = ""
    _connection: sqlite3.Connection | None = None

    @property
    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            opened = connect(self.settings.db_path)
            apply_migrations(opened, clock=self.clock)
            self._connection = opened
            for row in opened.execute("SELECT DISTINCT reference,event FROM undated_money"):
                click.echo(
                    f"Unknown day for {row['event']} {row['reference']}. "
                    "Excluded from dated reports. Check the original audit trail.",
                    err=True,
                )
        return self._connection

    @property
    def fit_policy(self) -> FitPolicy:
        return FitPolicy(
            overhang_allowance_mm=self.settings.overhang_allowance_mm,
            fender_clearance_mm=self.settings.fender_clearance_mm,
            under_keel_clearance_mm=self.settings.under_keel_clearance_mm,
        )

    def require_actor(self) -> str:
        if not self.actor.strip():
            raise ValidationError("this command records who ran it; pass --actor")
        return self.actor.strip()

    def emit(self, payload: Mapping[str, object], text: str) -> None:
        if self.json_output:
            click.echo(json.dumps(payload, default=str, sort_keys=True))
        elif text:
            click.echo(text)

    def note(self, message: str) -> None:
        """Human commentary that must not pollute JSON output."""
        if not self.json_output and message:
            click.echo(message, err=True)

    def close(self) -> None:
        if self._connection is not None:
            close(self._connection)
            self._connection = None
