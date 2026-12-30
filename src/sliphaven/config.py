"""Runtime settings, read once at the edge and injected inwards.

The domain never reads ``os.environ``: it receives a :class:`Settings` built by
the CLI. That keeps a test from depending on the machine it runs on, and keeps
one place responsible for defaults.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sliphaven.errors import ValidationError

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
DEFAULT_ACTOR = "cli"
DEFAULT_DB_NAME = "sliphaven.db"


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything the application needs to know about its environment."""

    db_path: Path
    default_actor: str = DEFAULT_ACTOR
    log_level: str = "WARNING"
    # Clearances used by the fit rules. Millimetres.
    overhang_allowance_mm: int = 500
    fender_clearance_mm: int = 300
    under_keel_clearance_mm: int = 300
    default_tide_mm: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.db_path, Path):
            raise ValidationError("the database path must be a Path", given=repr(self.db_path))
        if not self.default_actor.strip():
            raise ValidationError("the default actor must not be blank")
        if self.log_level not in LOG_LEVELS:
            raise ValidationError(
                "log level must be one of " + ", ".join(LOG_LEVELS), given=self.log_level
            )
        for name in (
            "overhang_allowance_mm",
            "fender_clearance_mm",
            "under_keel_clearance_mm",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValidationError(f"{name} must be a non-negative integer", given=repr(value))

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        source = os.environ if env is None else env
        raw_db = source.get("SLIPHAVEN_DB", "").strip()
        db_path = Path(raw_db).expanduser() if raw_db else Path.cwd() / DEFAULT_DB_NAME
        actor = source.get("SLIPHAVEN_ACTOR", "").strip() or DEFAULT_ACTOR
        level = source.get("SLIPHAVEN_LOG_LEVEL", "").strip().upper() or "WARNING"
        return cls(
            db_path=db_path,
            default_actor=actor,
            log_level=level,
            overhang_allowance_mm=_int_from_env(source, "SLIPHAVEN_OVERHANG_MM", 500),
            fender_clearance_mm=_int_from_env(source, "SLIPHAVEN_FENDER_MM", 300),
            under_keel_clearance_mm=_int_from_env(source, "SLIPHAVEN_UNDER_KEEL_MM", 300),
            default_tide_mm=_int_from_env(source, "SLIPHAVEN_TIDE_MM", 0),
        )


def _int_from_env(source: Mapping[str, str], name: str, fallback: int) -> int:
    raw = source.get(name, "").strip()
    if not raw:
        return fallback
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be a whole number", given=raw) from exc
    if value < 0:
        raise ValidationError(f"{name} must not be negative", given=raw)
    return value
