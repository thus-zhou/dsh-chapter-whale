"""Price book with immutable versions and deterministic Decimal rating."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from ..errors import Conflict, Invalid, NotFound, RevisionConflict
from ..ids import new_id
from ..timeutil import iso_utc

MICRO = Decimal(1000000)
CENT = Decimal("0.000001")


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
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        out = Decimal(text)
    except Exception as exc:  # noqa: BLE001
        raise Invalid(f"invalid decimal {value!r}") from exc
    if out < 0:
        raise Invalid("rates cannot be negative")
    return out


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
    """Return {chargeKind, amount, currency, missing[]} using mutually exclusive buckets."""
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

    buckets = (
        ("input", usage.uncached_input, "uncachedInput"),
        ("cacheRead", usage.cache_read, "cacheRead"),
        ("cacheWrite", usage.cache_write, "cacheWrite"),
    )
    for key, count, label in buckets:
        if count is None:
            continue
        if count < 0:
            raise Invalid(f"negative usage count for {label}")
        used = True
        rate = rates[key]
        if rate is None:
            if count:
                missing.append(key)
            continue
        total += Decimal(count) * rate

    output_total = usage.output_total
    reasoning = usage.reasoning or 0
    included = usage.reasoning_included_in_output
    if output_total is not None:
        if output_total < 0:
            raise Invalid("negative output count")
        used = True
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
        if rates["reasoning"] is None:
            missing.append("reasoning")
        else:
            total += Decimal(reasoning) * rates["reasoning"]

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

    def upsert(
        self,
        provider_id: str,
        model_id: str,
        *,
        expected_rev: int,
        rate: Dict[str, Any],
        op_id: str = "",
    ) -> Dict[str, Any]:
        current = self._max_rev(provider_id, model_id)
        if int(expected_rev) != current:
            raise RevisionConflict(
                f"price revision changed for {provider_id}/{model_id}",
                details={"expectedRev": int(expected_rev), "currentRev": current},
            )
        currency = rate.get("currency")
        if currency not in ("CNY", "USD"):
            raise Invalid("currency must be CNY or USD")
        input_rate = _rate(rate.get("input"))
        output_rate = _rate(rate.get("output"))
        if input_rate is None or output_rate is None:
            raise Invalid("input and output rates are required (explicit 0 is allowed)")
        effective_from = rate.get("effectiveFromUtc") or iso_utc(self.clock.now())
        price_id = new_id("pr")
        rev = current + 1
        with self.db.tx():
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
                    format(_rate(rate["cacheRead"]), "f") if rate.get("cacheRead") is not None else None,
                    format(_rate(rate["cacheWrite"]), "f") if rate.get("cacheWrite") is not None else None,
                    format(_rate(rate["reasoning"]), "f") if rate.get("reasoning") is not None else None,
                    __import__("json").dumps(rate.get("inheritInputFor") or []),
                    rate.get("fxId"),
                    rev,
                    iso_utc(self.clock.now()),
                ),
            )
        return {"priceId": price_id, "rev": rev, "providerId": provider_id, "modelId": model_id}

    def close(self, provider_id: str, model_id: str, *, expected_rev: int) -> Dict[str, Any]:
        current = self._max_rev(provider_id, model_id)
        if int(expected_rev) != current:
            raise RevisionConflict("price revision changed", details={"currentRev": current})
        now = iso_utc(self.clock.now())
        with self.db.tx():
            self.db.execute(
                "UPDATE price_versions SET effective_to_utc=? WHERE provider_id=? AND model_id=? AND effective_to_utc IS NULL",
                (now, provider_id, model_id),
            )
        return {"providerId": provider_id, "modelId": model_id, "closedUtc": now, "rev": current}

    def resolve(self, provider_id: str, model_id: str, at_utc: Optional[str] = None) -> Optional[Price]:
        moment = at_utc or iso_utc(self.clock.now())
        row = self.db.one(
            "SELECT * FROM price_versions WHERE provider_id=? AND model_id=? AND effective_from_utc<=?"
            " AND (effective_to_utc IS NULL OR effective_to_utc>?) ORDER BY effective_from_utc DESC LIMIT 1",
            (provider_id, model_id, moment, moment),
        )
        if row is None:
            return None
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
            inherit=tuple(__import__("json").loads(row["inherit_json"])),
            fx_id=row["fx_id"],
            rev=int(row["rev"]),
        )

    def list_prices(self, provider_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if provider_id:
            rows = self.db.query("SELECT * FROM price_versions WHERE provider_id=? ORDER BY model_id, effective_from_utc", (provider_id,))
        else:
            rows = self.db.query("SELECT * FROM price_versions ORDER BY provider_id, model_id, effective_from_utc")
        out = []
        for row in rows:
            price = self.resolve(row["provider_id"], row["model_id"], row["effective_from_utc"])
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
