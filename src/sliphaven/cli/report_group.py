"""The report group, shared by the two modules that fill it."""

from __future__ import annotations

import click


@click.group()
def report() -> None:
    """Read-only reports over the marina."""
