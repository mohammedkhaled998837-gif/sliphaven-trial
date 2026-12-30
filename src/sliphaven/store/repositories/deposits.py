"""The deposit movements on a contract: what was taken and what went back."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.store.repositories.common import Audited, integer, opt_text, text

_COLUMNS = "id, contract_id, kind, amount_cents, reason, moved_on, created_at"

KIND_RECEIVED = "received"
KIND_REFUNDED = "refunded"
KIND_FORFEITED = "forfeited"
KIND_RESTORED = "restored"
KIND_APPLIED = "applied"

#: The sign each kind carries when the held balance is added up.
SIGN_BY_KIND = {
    KIND_RECEIVED: 1,
    KIND_REFUNDED: -1,
    KIND_FORFEITED: -1,
    KIND_RESTORED: 1,
    KIND_APPLIED: -1,
}


@dataclass(frozen=True, slots=True)
class DepositMovement:
    """One line of a contract's deposit history."""

    kind: str
    amount: Money
    moved_on: date
    reason: str | None = None

    @property
    def signed(self) -> Money:
        """The movement as it moves the held balance."""
        return self.amount if SIGN_BY_KIND[self.kind] > 0 else -self.amount


class DepositRepository(Audited):
    def record(
        self,
        *,
        contract_id: str,
        kind: str,
        amount: Money,
        moved_on: date,
        actor: str,
        reason: str | None = None,
    ) -> str:
        """Write one movement and return its id; the ledger is posted by the caller."""
        identifier = new_id("dep", now=self._clock.now())
        self._connection.execute(
            f"INSERT INTO deposits ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                identifier,
                contract_id,
                kind,
                amount.cents,
                reason,
                moved_on.isoformat(),
                self._clock.now().isoformat(),
            ),
        )
        self.audit(
            f"deposit.{kind}",
            "contract",
            contract_id,
            {
                "amount_cents": amount.cents,
                "on": moved_on.isoformat(),
                **({} if reason is None else {"reason": reason}),
            },
            actor=actor,
        )
        return identifier

    def held(self, contract_id: str) -> Money:
        """What the marina is still holding for this contract."""
        row = self._one(
            "SELECT coalesce(sum(CASE kind WHEN ? THEN amount_cents"
            " WHEN ? THEN amount_cents ELSE -amount_cents END), 0) AS held"
            " FROM deposits WHERE contract_id = ?",
            (KIND_RECEIVED, KIND_RESTORED, contract_id),
        )
        return Money(integer(row, "held"))

    def forfeited_net(self, contract_id: str) -> Money:
        """What the marina has kept after every restoration: the most it can give back."""
        row = self._one(
            "SELECT coalesce(sum(CASE WHEN kind = ? THEN amount_cents"
            " WHEN kind = ? THEN -amount_cents ELSE 0 END), 0) AS kept"
            " FROM deposits WHERE contract_id = ?",
            (KIND_FORFEITED, KIND_RESTORED, contract_id),
        )
        return Money(integer(row, "kept"))

    def all_movements(self) -> list[tuple[str, DepositMovement]]:
        """Every deposit movement on file, oldest first, with the contract it belongs to."""
        rows = self._rows(f"SELECT {_COLUMNS} FROM deposits ORDER BY moved_on, created_at")
        return [
            (
                text(row, "contract_id"),
                DepositMovement(
                    kind=text(row, "kind"),
                    amount=Money(integer(row, "amount_cents")),
                    moved_on=date.fromisoformat(text(row, "moved_on")),
                    reason=opt_text(row, "reason"),
                ),
            )
            for row in rows
        ]

    def movements(self, contract_id: str) -> list[DepositMovement]:
        """Every movement on a contract, oldest first, with the reason a forfeit gave."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM deposits WHERE contract_id = ? ORDER BY moved_on, created_at",
            (contract_id,),
        )
        return [
            DepositMovement(
                kind=text(row, "kind"),
                amount=Money(integer(row, "amount_cents")),
                moved_on=date.fromisoformat(text(row, "moved_on")),
                reason=opt_text(row, "reason"),
            )
            for row in rows
        ]
