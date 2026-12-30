"""Contact details an owner gives, and what makes one usable.

A marina sends invoices and reminders to these, so an address that cannot receive
mail is worse than no address at all: it looks recorded, the office stops asking,
and the reminder goes nowhere. The rules here are deliberately loose enough for
every real address and tight enough to catch a typo.
"""

from __future__ import annotations

import re

from sliphaven.errors import ValidationError

#: One at-sign, something either side of it, and a dot with a label after it.
EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")

#: A phone number as the marina writes it: an optional plus, then digits, spaces,
#: dashes and brackets, with at least seven digits in it.
PHONE = re.compile(r"^\+?[0-9(][0-9 ()\-]{5,}$")


def check_email(value: str | None) -> str | None:
    """The address as given, or a refusal that says what an address looks like."""
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    if not EMAIL.match(clean):
        raise ValidationError("that is not an email address", given=clean)
    return clean


def check_phone(value: str | None) -> str | None:
    """The number as given, or a refusal naming the shape that is accepted."""
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    if not PHONE.match(clean) or sum(character.isdigit() for character in clean) < 7:
        raise ValidationError("that is not a phone number", given=clean)
    return clean
