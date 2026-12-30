"""What a command module needs, in one place.

Every command module starts the same way: the application context, the parsers
that turn operator input into domain values, and the renderers that turn domain
values into text. They are gathered here so a new module has one import line for
the house style instead of five that drift apart.
"""

from __future__ import annotations

from sliphaven.cli.context import AppContext
from sliphaven.cli.params import (
    DateParam,
    MetresParam,
    MoneyParam,
    period_from_options,
    period_options,
)
from sliphaven.cli.render import field_table, listing, money, percent, table, yes_no

__all__ = [
    "AppContext",
    "DateParam",
    "MetresParam",
    "MoneyParam",
    "field_table",
    "listing",
    "money",
    "percent",
    "period_from_options",
    "period_options",
    "table",
    "yes_no",
]
