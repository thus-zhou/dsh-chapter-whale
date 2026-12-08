"""Budget reservations and pre-dispatch enforcement.

The agent loop never needs to know the details: ``UsageLedger.reserve`` opens a
reservation before an attempt row is written, and ``settle``/bill import close
it.  ``enforce_budget(run_id, budget, cost)`` is the explicit hook for callers
that estimate a next call before dispatching it.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Optional

from ..errors import BudgetExceeded, Invalid
from ..ids import new_id
from ..timeutil import iso_utc
from .pricing import format_money

DEFAULT_RESERVE = {"CNY": Decimal("1.00"), "USD": Decimal("0.15")}
DEFAULT_UNKNOWN_RESERVE_CNY = Decimal("1.00")
STALE_RESERVATION_MINUTES = 120
STALE_RECOVERY_INTERVAL_SECONDS = 600
CAP_KEYS = ("maxCny", "maxUsd", "dailyCny", "dailyUsd")
OPEN_STATES = ("reserved", "unknown", "settled")
UNKNOWN_RESERVATION_TTL_SECONDS = 15 * 60


def _decimal(value: Any, label: str) -> Decimal:
    try:
        out = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError, OverflowError) as exc:
        raise Invalid(f"{label} must be a finite decimal") from exc
    if not out.is_finite() or out < 0:
        raise Invalid(f"{label} must be a non-negative finite decimal")
    return out


def _optional_decimal(budget: Dict[str, Any], key: str) -> Optional[Decimal]:
    if budget.get(key) is None:
        return None
    return _decimal(budget[key], key)


def _optional_calls(budget: Dict[str, Any], key: str = "maxCalls") -> Optional[int]:
    if budget.get(key) is None:
        return None
    value = budget[key]
    if isinstance(value, bool):
        raise Invalid(f"{key} must be a non-negative integer")
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise Invalid(f"{key} must be a non-negative integer") from exc
    if number != value or number < 0:
        raise Invalid(f"{key} must be a non-negative integer")
    return number


def normalize_budget(budget: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if budget is None:
        return {}
    if not isinstance(budget, dict):
        raise Invalid("budget must be an object")
    out: Dict[str, Any] = {}
    for key in CAP_KEYS:
        value = _optional_decimal(budget, key)
        if value is not None:
            out[key] = value
    calls = _optional_calls(budget)
    if calls is not None:
        out["maxCalls"] = calls
    for key in ("group", "reserveCny", "reserveUsd", "unknownReserveCny"):
        if budget.get(key) is not None:
            out[key] = budget[key]
    if "reserveCny" in out:
        out["reserveCny"] = _decimal(out["reserveCny"], "reserveCny")
    if "reserveUsd" in out:
        out["reserveUsd"] = _decimal(out["reserveUsd"], "reserveUsd")
    if "unknownReserveCny" in out:
        out["unknownReserveCny"] = _decimal(out["unknownReserveCny"], "unknownReserveCny")
    if budget.get("countOnly") is not None:
        if not isinstance(budget["countOnly"], bool):
            raise Invalid("budget.countOnly must be a boolean")
        out["countOnly"] = budget["countOnly"]
    if "group" in out and not isinstance(out["group"], str):
        raise Invalid("budget.group must be a string")
    return out


def normalize_cost(cost: Any) -> Dict[str, Any]:
    """Accept a Decimal/str/int or {amount, currency} for a prospective call."""
    if cost is None:
        return {"amount": Decimal(0), "currency": None}
    if isinstance(cost, dict):
        amount = cost.get("amount")
        currency = cost.get("currency")
        if amount is None:
            return {"amount": Decimal(0), "currency": currency}
        return {"amount": _decimal(amount, "cost.amount"), "currency": currency}
    return {"amount": _decimal(cost, "cost"), "currency": None}


class BudgetService:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    # -- reads ------------------------------------------------------------
    def run_budget(self, run_id: str) -> Dict[str, Any]:
        if not run_id:
            return {}
        import json

        row = self.db.one("SELECT budget_json FROM runs WHERE run_id=?", (run_id,))
        if row is None:
            return {}
        try:
            payload = json.loads(row["budget_json"] or "{}")
        except ValueError as exc:
            raise Invalid(f"run {run_id} has an invalid budget") from exc
        return normalize_budget(payload)

    def group_for(self, run_id: str, budget: Dict[str, Any]) -> str:
        return str(budget.get("group") or (f"run:{run_id}" if run_id else "default"))

    def _sum(self, group: str, currency: str, states=OPEN_STATES, *, day: Optional[str] = None) -> Decimal:
        clauses = ["budget_group=?", "currency=?", "state IN (%s)" % ",".join("?" for _ in states)]
        params: list[Any] = [group, currency, *states]
        if day is not None:
            clauses.append("substr(created_utc,1,10)=?")
            params.append(day)
        total = Decimal(0)
        for row in self.db.query(
            "SELECT amount FROM budget_reservations WHERE " + " AND ".join(clauses), params
        ):
            try:
                total += Decimal(str(row["amount"]))
            except (InvalidOperation, ValueError):
                raise Invalid("budget reservation has an invalid amount")
        return total

    def _calls(self, group: str) -> int:
        return int(
            self.db.scalar(
                "SELECT COUNT(*) FROM budget_reservations WHERE budget_group=? AND state!='released'",
                (group,),
            )
            or 0
        )

    def _currency_cap(self, budget: Dict[str, Any], currency: str) -> Optional[Decimal]:
        if currency == "CNY":
            return budget.get("maxCny")
        if currency == "USD":
            return budget.get("maxUsd")
        return None

    def _daily_cap(self, budget: Dict[str, Any], currency: str) -> Optional[Decimal]:
        if currency == "CNY":
            return budget.get("dailyCny")
        if currency == "USD":
            return budget.get("dailyUsd")
        return None

    def _check(self, *, group: str, budget: Dict[str, Any], amount: Decimal, currency: str,
               calls: int, day: Optional[str]) -> Dict[str, Any]:
        max_calls = budget.get("maxCalls")
        if max_calls is not None and calls >= max_calls:
            raise BudgetExceeded(
                f"budget group {group} reached its call limit",
                details={"limit": "maxCalls", "limitValue": max_calls, "used": calls, "group": group},
            )
        cap = self._currency_cap(budget, currency)
        if cap is None and (budget.get("maxCny") is not None or budget.get("maxUsd") is not None):
            other = "maxUsd" if currency == "CNY" else "maxCny"
            raise BudgetExceeded(
                f"budget group {group} has no {currency} cap; refusing to spend unaccounted currency",
                details={"limit": other, "reason": "currency_mismatch", "currency": currency, "group": group},
            )
        used = self._sum(group, currency)
        if cap is not None and used + amount > cap:
            raise BudgetExceeded(
                f"budget group {group} would exceed {currency} {cap}",
                details={
                    "limit": "maxCny" if currency == "CNY" else "maxUsd",
                    "limitValue": str(cap),
                    "used": str(used),
                    "requested": str(amount),
                    "currency": currency,
                    "group": group,
                },
            )
        daily = self._daily_cap(budget, currency)
        if daily is not None and day is not None:
            daily_used = self._sum(group, currency, day=day)
            if daily_used + amount > daily:
                raise BudgetExceeded(
                    f"budget group {group} would exceed its daily {currency} cap",
                    details={
                        "limit": "dailyCny" if currency == "CNY" else "dailyUsd",
                        "limitValue": str(daily),
                        "used": str(daily_used),
                        "requested": str(amount),
                        "currency": currency,
                        "group": group,
                    },
                )
        return {"ok": True, "group": group, "currency": currency, "used": str(used),
                "requested": str(amount), "limit": None if cap is None else str(cap)}

    # -- lifecycle --------------------------------------------------------
    @staticmethod
    def _worst_case(price) -> Decimal:
        """A conservative per-call hold: 32k input + 128k output tokens."""
        if price is None:
            return Decimal(0)
        try:
            unit = Decimal(str(price.unit or 1000000))
            if unit <= 0:
                unit = Decimal(1000000)
            return (Decimal(str(price.input or "0")) * Decimal(32768)
                    + Decimal(str(price.output or "0")) * Decimal(131072)) / unit
        except (InvalidOperation, TypeError, ValueError):
            return Decimal(0)

    def release_expired_unknown(self) -> int:
        """Bound unknown holds without pretending that their charge was zero."""
        cutoff = iso_utc(self.clock.now() - timedelta(seconds=UNKNOWN_RESERVATION_TTL_SECONDS))
        cursor = self.db.execute(
            "UPDATE budget_reservations SET state='released', release_reason='unknown_ttl_expired'"
            " WHERE state='unknown' AND created_utc<?",
            (cutoff,),
        )
        return int(cursor.rowcount)

    @staticmethod
    def _has_monetary_cap(normalized: Dict[str, Any]) -> bool:
        return any(normalized.get(key) is not None for key in CAP_KEYS)

    def _reserve_amount(self, normalized: Dict[str, Any], price) -> tuple[Decimal, str]:
        currency = getattr(price, "currency", None)
        if currency not in ("CNY", "USD"):
            currency = (
                "USD"
                if normalized.get("maxUsd") is not None and normalized.get("maxCny") is None
                else "CNY"
            )
        if price is None and normalized.get("countOnly") is True:
            if self._has_monetary_cap(normalized):
                if currency == "USD":
                    amount = normalized.get("reserveUsd", DEFAULT_RESERVE["USD"])
                else:
                    amount = normalized.get(
                        "unknownReserveCny",
                        normalized.get("reserveCny", DEFAULT_UNKNOWN_RESERVE_CNY),
                    )
                return Decimal(str(amount)), currency
            return Decimal(0), currency
        if price is None:
            if currency == "USD":
                amount = normalized.get("reserveUsd", DEFAULT_RESERVE["USD"])
            else:
                amount = normalized.get(
                    "unknownReserveCny",
                    normalized.get("reserveCny", DEFAULT_RESERVE["CNY"]),
                )
            return Decimal(str(amount)), currency
        if currency == "USD":
            base = normalized.get("reserveUsd", DEFAULT_RESERVE["USD"])
        else:
            base = normalized.get("reserveCny", DEFAULT_RESERVE["CNY"])
        return max(Decimal(str(base)), self._worst_case(price)), currency

    def preflight(self, run_id: str, budget: Optional[Dict[str, Any]], price) -> Dict[str, Any]:
        """Reject an impossible run before HTTP 202 without creating a reservation."""
        normalized = normalize_budget(budget if budget is not None else self.run_budget(run_id))
        if not normalized:
            return {"ok": True}
        group = self.group_for(run_id, normalized)
        amount, currency = self._reserve_amount(normalized, price)
        return self._check(group=group, budget=normalized, amount=amount, currency=currency,
                           calls=self._calls(group), day=iso_utc(self.clock.now())[:10])

    def check_and_reserve(self, *, run_id: str, attempt_id: str, price, budget: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Check caps and insert the reservation; caller must hold a DB transaction."""
        self.release_expired_unknown()
        normalized = normalize_budget(budget if budget is not None else self.run_budget(run_id))
        group = self.group_for(run_id, normalized)
        amount, currency = self._reserve_amount(normalized, price)
        day = iso_utc(self.clock.now())[:10]
        self._check(group=group, budget=normalized, amount=amount, currency=currency,
                    calls=self._calls(group), day=day)
        reservation_id = new_id("br")
        self.db.execute(
            "INSERT INTO budget_reservations (reservation_id, budget_group, attempt_id, amount, currency,"
            " state, created_utc) VALUES (?,?,?,?,?,?,?)",
            (reservation_id, group, attempt_id, format(amount, "f"), currency, "reserved",
             iso_utc(self.clock.now())),
        )
        return {"reservationId": reservation_id, "group": group, "amount": format(amount, "f"),
                "currency": currency}

    def enforce(self, run_id: str, budget: Optional[Dict[str, Any]], cost: Any) -> Dict[str, Any]:
        """Check a prospective call against the run/group caps without reserving."""
        normalized = normalize_budget(budget if budget is not None else self.run_budget(run_id))
        if not normalized:
            return {"ok": True, "group": self.group_for(run_id, normalized), "used": "0", "requested": "0"}
        group = self.group_for(run_id, normalized)
        prospective = normalize_cost(cost)
        currency = prospective.get("currency")
        if currency is None:
            currency = "CNY" if normalized.get("maxCny") is not None else "USD"
        day = iso_utc(self.clock.now())[:10]
        return self._check(group=group, budget=normalized, amount=prospective["amount"], currency=currency,
                           calls=self._calls(group), day=day)

    def settle_attempt(self, attempt_id: str, *, amount: Optional[str], currency: Optional[str],
                       kind: str) -> None:
        row = self.db.one(
            "SELECT * FROM budget_reservations WHERE attempt_id=? AND state IN ('reserved','unknown')"
            " ORDER BY created_utc DESC LIMIT 1",
            (attempt_id,),
        )
        if row is None:
            return
        if kind == "unknown" or amount is None:
            self.db.execute(
                "UPDATE budget_reservations SET state='unknown' WHERE reservation_id=?",
                (row["reservation_id"],),
            )
            return
        try:
            value = Decimal(str(amount))
        except (InvalidOperation, ValueError) as exc:
            raise Invalid("settled charge has an invalid amount") from exc
        self.db.execute(
            "UPDATE budget_reservations SET amount=?, currency=COALESCE(?, currency), state='settled'"
            " WHERE reservation_id=?",
            (format_money(value), currency, row["reservation_id"]),
        )

    def sync_attempt(self, attempt_id: str) -> None:
        """Make the reservation reflect all billed lines (including refunds)."""
        rows = self.db.query(
            "SELECT amount FROM charge_entries WHERE attempt_id=? AND charge_kind='billed'"
            " AND amount IS NOT NULL",
            (attempt_id,),
        )
        if not rows:
            return
        total = Decimal(0)
        for row in rows:
            try:
                total += Decimal(str(row["amount"]))
            except (InvalidOperation, ValueError) as exc:
                raise Invalid("billed charge has an invalid amount") from exc
        reservation = self.db.one(
            "SELECT reservation_id, currency FROM budget_reservations WHERE attempt_id=?",
            (attempt_id,),
        )
        if reservation is None:
            return
        self.db.execute(
            "UPDATE budget_reservations SET amount=?, state='settled', release_reason=NULL"
            " WHERE reservation_id=?",
            (format_money(total), reservation["reservation_id"]),
        )

    def release_attempt(self, attempt_id: str, *, reason: str = "cancelled") -> None:
        self.db.execute(
            "UPDATE budget_reservations SET state='released', release_reason=?"
            " WHERE attempt_id=? AND state IN ('reserved','unknown')",
            (reason, attempt_id),
        )

    def unreconciled_unknown(self, *, group: str = "") -> Dict[str, Any]:
        """List unknown/TTL-released holds that still lack a billed settlement."""
        clauses = [
            "(br.state='unknown' OR (br.state='released' AND br.release_reason='unknown_ttl_expired'))",
            "NOT EXISTS (SELECT 1 FROM charge_entries ce WHERE ce.attempt_id=br.attempt_id AND ce.charge_kind='billed')",
        ]
        params: list[Any] = []
        if group:
            clauses.append("br.budget_group=?")
            params.append(group)
        rows = self.db.query(
            "SELECT br.attempt_id, br.currency, br.amount, br.state, br.release_reason"
            " FROM budget_reservations br WHERE " + " AND ".join(clauses) + " ORDER BY br.created_utc, br.reservation_id",
            params,
        )
        by_currency: Dict[str, Decimal] = {}
        active_count = 0
        expired_count = 0
        attempt_ids: list[str] = []
        for row in rows:
            attempt_ids.append(str(row["attempt_id"]))
            if row["state"] == "unknown":
                active_count += 1
            else:
                expired_count += 1
            currency = str(row["currency"] or "CNY")
            try:
                value = Decimal(str(row["amount"]))
            except (InvalidOperation, ValueError):
                value = Decimal(0)
            by_currency[currency] = by_currency.get(currency, Decimal(0)) + value
        return {
            "count": len(rows),
            "activeUnknownCount": active_count,
            "expiredUnknownCount": expired_count,
            "byCurrency": {k: format_money(v) for k, v in by_currency.items()},
            "attemptIds": attempt_ids,
        }

    def status(self, *, run_id: str = "", group: str = "") -> Dict[str, Any]:
        scope = group or (f"run:{run_id}" if run_id else "default")
        rows = self.db.query(
            "SELECT currency, state, amount FROM budget_reservations WHERE budget_group=?",
            (scope,),
        )
        by_currency: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            bucket = by_currency.setdefault(row["currency"], {"reserved": Decimal(0), "settled": Decimal(0),
                                                               "unknown": Decimal(0), "released": 0, "count": 0})
            if row["state"] == "released":
                bucket["released"] += 1
                continue
            bucket["count"] += 1
            value = Decimal(str(row["amount"]))
            if row["state"] in bucket:
                bucket[row["state"]] += value
        rendered = {}
        for currency, bucket in by_currency.items():
            rendered[currency] = {key: (format_money(value) if isinstance(value, Decimal) else value)
                                  for key, value in bucket.items()}
        return {
            "group": scope,
            "byCurrency": rendered,
            "unreconciledUnknown": self.unreconciled_unknown(group=scope),
        }


def enforce_budget(run_id: str, budget: Optional[Dict[str, Any]], cost: Any, *, ledger) -> Dict[str, Any]:
    """Explicit pre-dispatch hook for the agent loop.

    The loop file is outside this change set; the main agent can call
    ``enforce_budget(run_id, budget, cost, ledger=self.ledger)`` (or the
    equivalent ``ledger.enforce_budget``) before ``model.stream`` if it wants a
    second estimate-based check on top of the reservation in ``reserve``.
    """
    return ledger.enforce_budget(run_id, budget, cost)
