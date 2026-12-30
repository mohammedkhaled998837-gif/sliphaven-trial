"""Marina settings that the billing rules read, with typed accessors."""

from __future__ import annotations

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.store.repositories.common import Audited, require_actor, text

GRACE_DAYS = "grace_days"
LATE_FEE_BPS = "late_fee_bps"
LATE_DEPARTURE_CENTS_PER_DAY = "late_departure_cents_per_day"
LIVEABOARD_NOTICE_DAYS = "liveaboard_notice_days"
REQUIRE_INSURANCE_TO_RENEW = "require_insurance_to_renew"

_DEFAULTS: dict[str, str] = {
    GRACE_DAYS: "0",
    LATE_FEE_BPS: "0",
    LATE_DEPARTURE_CENTS_PER_DAY: "0",
    LIVEABOARD_NOTICE_DAYS: "0",
    REQUIRE_INSURANCE_TO_RENEW: "0",
}


class SettingsRepository(Audited):
    def raw(self, marina_id: str) -> dict[str, str]:
        rows = self._rows(
            "SELECT key, value FROM marina_settings WHERE marina_id = ? ORDER BY key",
            (marina_id,),
        )
        return {text(row, "key"): text(row, "value") for row in rows}

    def effective(self, marina_id: str) -> dict[str, str]:
        """Every setting this build knows, with the value the rules will read."""
        return {**_DEFAULTS, **self.raw(marina_id)}

    def get_int(self, marina_id: str, key: str) -> int:
        stored = self.raw(marina_id).get(key, _DEFAULTS.get(key))
        if stored is None:
            raise ValidationError("that setting has no default", key=key)
        try:
            return int(stored)
        except ValueError as exc:  # pragma: no cover - set_int writes only integers
            raise ValidationError("that setting is not an integer", key=key, value=stored) from exc

    def get_money(self, marina_id: str, key: str) -> Money:
        return Money(self.get_int(marina_id, key))

    def set_int(self, marina_id: str, key: str, value: int, *, actor: str) -> None:
        actor = require_actor(actor)
        if value < 0:
            raise ValidationError("a marina setting cannot be negative", key=key, given=value)
        if key == LATE_FEE_BPS and value > 10_000:
            # The charging rule refuses this too; refusing it at the setting means
            # the marina never stores a rate that every charge would then reject.
            raise ValidationError("a late fee rate cannot exceed 100% a year", key=key, given=value)
        previous = self.get_int(marina_id, key)
        self._connection.execute(
            "INSERT INTO marina_settings (marina_id, key, value) VALUES (?, ?, ?) "
            "ON CONFLICT (marina_id, key) DO UPDATE SET value = excluded.value",
            (marina_id, key, str(value)),
        )
        self.audit(
            "settings.set",
            "marina",
            marina_id,
            {"key": key, "from": previous, "to": value},
            actor=actor,
        )
