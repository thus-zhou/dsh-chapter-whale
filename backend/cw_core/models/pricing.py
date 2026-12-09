"""Price book with immutable versions and deterministic Decimal rating."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, Overflow, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from ..errors import Conflict, Invalid, NotFound, RevisionConflict
from ..ids import new_id
from ..timeutil import iso_utc, parse_iso

MICRO = Decimal(1000000)
CENT = Decimal("0.000001")
# A per-million-token rate above this is almost certainly a unit mistake and
# would overflow every later charge calculation.  Reject it at the boundary.
MAX_RATE = Decimal("1000000000")
MAX_RATE_PLACES = 12


def format_money(value: Decimal) -> str:
    """Canonical decimal string: trim trailing zeros but keep two decimals."""
    text = format(value, "f")
    if "." in text:
        whole, frac = text.split(".", 1)
        frac = frac.rstrip("0")
        if len(frac) < 2:
            frac = frac.ljust(2, "0")
        return f"{whole}.{frac}"
    return text + ".00"


def _rate(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    if isinstance(value, Decimal):
        out = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            out = Decimal(text)
        except (InvalidOperation, ValueError, OverflowError) as exc:
            raise Invalid(f"invalid decimal {value!r}") from exc
    if not out.is_finite():
        raise Invalid("rates must be finite decimals")
    if out < 0:
        raise Invalid("rates cannot be negative")
    if out > MAX_RATE:
        raise Invalid("rate exceeds the supported maximum")
    fractional_places = -out.as_tuple().exponent
    if fractional_places > MAX_RATE_PLACES:
        raise Invalid(f"rates support at most {MAX_RATE_PLACES} decimal places")
    return out


def _timestamp(value: Any, label: str) -> str:
    """Parse an ISO-8601 instant and normalise it to canonical UTC."""
    if not isinstance(value, str) or not value.strip():
        raise Invalid(f"{label} must be an ISO-8601 UTC instant")
    try:
        return iso_utc(parse_iso(value.strip()))
    except (TypeError, ValueError) as exc:
        raise Invalid(f"{label} must be an ISO-8601 UTC instant") from exc


def _count(value: Any, label: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool):
        raise Invalid(f"{label} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise Invalid(f"{label} must be an integer") from exc
    if number != value:
        raise Invalid(f"{label} must be an integer")
    if number < 0:
        raise Invalid(f"negative usage count for {label}")
    return number


@dataclass(frozen=True)
class Price:
    price_id: str
    provider_id: str
    model_id: str
    effective_from_utc: str
    effective_to_utc: Optional[str]
    currency: str
    unit: int
    input: str
    output: str
    cache_read: Optional[str]
    cache_write: Optional[str]
    reasoning: Optional[str]
    inherit: tuple[str, ...]
    fx_id: Optional[str]
    rev: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "priceId": self.price_id,
            "providerId": self.provider_id,
            "modelId": self.model_id,
            "effectiveFromUtc": self.effective_from_utc,
            "currency": self.currency,
            "unit": self.unit,
            "input": self.input,
            "output": self.output,
            "cacheRead": self.cache_read,
            "cacheWrite": self.cache_write,
            "reasoning": self.reasoning,
            "inheritInputFor": list(self.inherit),
            "fxId": self.fx_id,
            "rev": self.rev,
        }

    def covers(self, moment: str) -> bool:
        """Half-open effective interval: [effective_from, effective_to)."""
        if moment < self.effective_from_utc:
            return False
        return self.effective_to_utc is None or moment < self.effective_to_utc


@dataclass
class Usage:
    uncached_input: Optional[int]
    cache_read: Optional[int]
    cache_write: Optional[int]
    output_total: Optional[int]
    reasoning: Optional[int] = None
    reasoning_included_in_output: Optional[bool] = None
    source: str = "reported"


def usage_charge(usage: Usage, price: Price) -> Dict[str, Any]:
    """Return {chargeKind, amount, currency, missing[]} using mutually exclusive buckets.

    Contradictory provider counters (negative, reasoning larger than the total
    output, non-integers) raise Invalid rather than producing a wrong bill.
    When reasoning inclusion is unknown we assume the provider follows the
    OpenAI convention (reasoning is already inside output_total); otherwise the
    known output charge would be discarded and the call would become unknown.
    """
    rates = {
        "input": _rate(price.input),
        "output": _rate(price.output),
        "cacheRead": _rate(price.cache_read) if price.cache_read is not None else (
            _rate(price.input) if "cacheRead" in price.inherit else None
        ),
        "cacheWrite": _rate(price.cache_write) if price.cache_write is not None else (
            _rate(price.input) if "cacheWrite" in price.inherit else None
        ),
        "reasoning": _rate(price.reasoning),
    }
    missing: List[str] = []
    total = Decimal(0)
    used = False

    input_count = _count(usage.uncached_input, "uncachedInput")
    cache_read_count = _count(usage.cache_read, "cacheRead")
    cache_write_count = _count(usage.cache_write, "cacheWrite")
    output_total = _count(usage.output_total, "outputTotal")
    reasoning = _count(usage.reasoning, "reasoning") or 0

    buckets = (
        ("input", input_count, "input"),
        ("cacheRead", cache_read_count, "cacheRead"),
        ("cacheWrite", cache_write_count, "cacheWrite"),
    )
    for key, count, label in buckets:
        if count is None:
            continue
        used = True
        rate = rates[key]
        if rate is None:
            if count:
                missing.append(key)
            continue
        total += Decimal(count) * rate

    included = usage.reasoning_included_in_output
    if included is None:
        # OpenAI-compatible protocols report completion_tokens inclusive of
        # reasoning.  Treat unknown as inclusive instead of inventing a missing
        # "reasoning" rate and downgrading the whole call to unknown.
        included = True
    if output_total is not None:
        used = True
        if included and reasoning > output_total:
            raise Invalid("reasoning exceeds output total")
        separate_reasoning = not included
        billable_output = output_total - reasoning if separate_reasoning else output_total
        if billable_output < 0:
            raise Invalid("reasoning exceeds output total")
        output_rate = rates["output"]
        if output_rate is None:
            if billable_output:
                missing.append("output")
        else:
            total += Decimal(billable_output) * output_rate
        if separate_reasoning and reasoning:
            reasoning_rate = rates["reasoning"]
            if reasoning_rate is None:
                missing.append("reasoning")
            else:
                total += Decimal(reasoning) * reasoning_rate
    elif reasoning:
        if not included:
            reasoning_rate = rates["reasoning"]
            if reasoning_rate is None:
                missing.append("reasoning")
            else:
                total += Decimal(reasoning) * reasoning_rate

    if not used and not missing:
        return {"chargeKind": "unknown", "amount": None, "currency": price.currency, "missing": ["usage"]}
    if missing:
        kind = "unknown" if usage.source == "unknown" else ("estimated" if usage.source == "estimated" else "unknown")
        return {"chargeKind": kind, "amount": None, "currency": price.currency, "missing": sorted(set(missing))}
    amount = (total / MICRO).quantize(CENT, rounding=ROUND_HALF_UP)
    kind = "estimated" if usage.source == "estimated" else "rated"
    return {"chargeKind": kind, "amount": format_money(amount), "currency": price.currency, "missing": []}


class PriceBook:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    def _max_rev(self, provider_id: str, model_id: str) -> int:
        return int(
            self.db.scalar(
                "SELECT COALESCE(MAX(rev),0) FROM price_versions WHERE provider_id=? AND model_id=?",
                (provider_id, model_id),
            )
            or 0
        )

    def _price_from_row(self, row) -> Price:
        return Price(
            price_id=row["price_id"],
            provider_id=row["provider_id"],
            model_id=row["model_id"],
            effective_from_utc=row["effective_from_utc"],
            effective_to_utc=row["effective_to_utc"],
            currency=row["currency"],
            unit=int(row["unit"]),
            input=row["input_rate"],
            output=row["output_rate"],
            cache_read=row["cache_read_rate"],
            cache_write=row["cache_write_rate"],
            reasoning=row["reasoning_rate"],
            inherit=tuple(json.loads(row["inherit_json"])),
            fx_id=row["fx_id"],
            rev=int(row["rev"]),
        )

    def upsert(
        self,
        provider_id: str,
        model_id: str,
        *,
        expected_rev: int,
        rate: Dict[str, Any],
        op_id: str = "",
    ) -> Dict[str, Any]:
        currency = rate.get("currency")
        if currency not in ("CNY", "USD"):
            raise Invalid("currency must be CNY or USD")
        input_rate = _rate(rate.get("input"))
        output_rate = _rate(rate.get("output"))
        if input_rate is None or output_rate is None:
            raise Invalid("input and output rates are required (explicit 0 is allowed)")
        cache_read_rate = _rate(rate.get("cacheRead"))
        cache_write_rate = _rate(rate.get("cacheWrite"))
        reasoning_rate = _rate(rate.get("reasoning"))
        inherit = rate.get("inheritInputFor") or []
        if not isinstance(inherit, (list, tuple)) or any(item not in ("cacheRead", "cacheWrite") for item in inherit):
            raise Invalid("inheritInputFor may only contain cacheRead/cacheWrite")
        if len(set(inherit)) != len(inherit):
            raise Invalid("inheritInputFor must not contain duplicates")
        effective_from = _timestamp(
            rate.get("effectiveFromUtc") or iso_utc(self.clock.now()), "effectiveFromUtc"
        )
        price_id = new_id("pr")
        with self.db.tx():
            current = self._max_rev(provider_id, model_id)
            if int(expected_rev) != current:
                raise RevisionConflict(
                    f"price revision changed for {provider_id}/{model_id}",
                    details={"expectedRev": int(expected_rev), "currentRev": current},
                )
            latest = self.db.one(
                "SELECT effective_from_utc, effective_to_utc FROM price_versions"
                " WHERE provider_id=? AND model_id=? ORDER BY effective_from_utc DESC LIMIT 1",
                (provider_id, model_id),
            )
            if latest is not None and effective_from <= latest["effective_from_utc"]:
                raise Invalid(
                    "effectiveFromUtc must be strictly later than the latest version",
                    details={"latestEffectiveFromUtc": latest["effective_from_utc"]},
                )
            if latest is not None and latest["effective_to_utc"] and effective_from < latest["effective_to_utc"]:
                raise Invalid(
                    "effectiveFromUtc would overlap the previous closed version",
                    details={"latestEffectiveToUtc": latest["effective_to_utc"]},
                )
            duplicate = self.db.one(
                "SELECT price_id FROM price_versions WHERE provider_id=? AND model_id=?"
                " AND effective_from_utc=?",
                (provider_id, model_id, effective_from),
            )
            if duplicate is not None:
                raise Invalid("a price version already starts at this instant")
            rev = current + 1
            self.db.execute(
                "UPDATE price_versions SET effective_to_utc=? WHERE provider_id=? AND model_id=?"
                " AND effective_to_utc IS NULL AND effective_from_utc<?",
                (effective_from, provider_id, model_id, effective_from),
            )
            self.db.execute(
                "INSERT INTO price_versions (price_id, provider_id, model_id, effective_from_utc, effective_to_utc,"
                " currency, unit, input_rate, output_rate, cache_read_rate, cache_write_rate, reasoning_rate,"
                " inherit_json, fx_id, rev, created_utc) VALUES (?,?,?,?,NULL,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    price_id,
                    provider_id,
                    model_id,
                    effective_from,
                    currency,
                    1000000,
                    format(input_rate, "f"),
                    format(output_rate, "f"),
                    format(cache_read_rate, "f") if cache_read_rate is not None else None,
                    format(cache_write_rate, "f") if cache_write_rate is not None else None,
                    format(reasoning_rate, "f") if reasoning_rate is not None else None,
                    json.dumps(inherit),
                    rate.get("fxId"),
                    rev,
                    iso_utc(self.clock.now()),
                ),
            )
        return {"priceId": price_id, "rev": rev, "providerId": provider_id, "modelId": model_id}

    def close(self, provider_id: str, model_id: str, *, expected_rev: int) -> Dict[str, Any]:
        now = iso_utc(self.clock.now())
        with self.db.tx():
            current = self._max_rev(provider_id, model_id)
            if int(expected_rev) != current:
                raise RevisionConflict("price revision changed", details={"currentRev": current})
            active = self.db.one(
                "SELECT * FROM price_versions WHERE provider_id=? AND model_id=?"
                " AND effective_from_utc<=? AND (effective_to_utc IS NULL OR effective_to_utc>?)"
                " ORDER BY effective_from_utc DESC LIMIT 1",
                (provider_id, model_id, now, now),
            )
            if active is None:
                raise NotFound("no price version is active at the current instant")
            rev = current + 1
            # Closing is itself a revision: bump rev on the row that is being
            # closed so CAS callers cannot overwrite the closure and the audit
            # trail records when it happened.  Future-dated versions are left
            # untouched, so a scheduled price still applies on its own date.
            self.db.execute(
                "UPDATE price_versions SET effective_to_utc=?, rev=? WHERE price_id=?",
                (now, rev, active["price_id"]),
            )
        return {"providerId": provider_id, "modelId": model_id, "closedUtc": now, "rev": rev,
                "priceId": active["price_id"]}

    def by_id(self, price_id: str) -> Optional[Price]:
        row = self.db.one("SELECT * FROM price_versions WHERE price_id=?", (price_id,))
        return None if row is None else self._price_from_row(row)

    def resolve(self, provider_id: str, model_id: str, at_utc: Optional[str] = None) -> Optional[Price]:
        moment = _timestamp(at_utc, "atUtc") if at_utc is not None else iso_utc(self.clock.now())
        row = self.db.one(
            "SELECT * FROM price_versions WHERE provider_id=? AND model_id=? AND effective_from_utc<=?"
            " AND (effective_to_utc IS NULL OR effective_to_utc>?) ORDER BY effective_from_utc DESC LIMIT 1",
            (provider_id, model_id, moment, moment),
        )
        if row is None:
            return None
        return self._price_from_row(row)

    def list_prices(self, provider_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if provider_id:
            rows = self.db.query("SELECT * FROM price_versions WHERE provider_id=? ORDER BY model_id, effective_from_utc", (provider_id,))
        else:
            rows = self.db.query("SELECT * FROM price_versions ORDER BY provider_id, model_id, effective_from_utc")
        out = []
        for row in rows:
            out.append(
                {
                    "priceId": row["price_id"],
                    "providerId": row["provider_id"],
                    "modelId": row["model_id"],
                    "effectiveFromUtc": row["effective_from_utc"],
                    "effectiveToUtc": row["effective_to_utc"],
                    "currency": row["currency"],
                    "input": row["input_rate"],
                    "output": row["output_rate"],
                    "cacheRead": row["cache_read_rate"],
                    "cacheWrite": row["cache_write_rate"],
                    "reasoning": row["reasoning_rate"],
                    "rev": int(row["rev"]),
                }
            )
        return out
