"""Attempt-level usage ledger with append-only charges and bill reconciliation."""

from __future__ import annotations

import functools
import json
import sqlite3
import threading
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..errors import Conflict, Invalid, NotFound
from ..ids import new_id
from ..timeutil import iso_utc
from .budget import BudgetService, STALE_RECOVERY_INTERVAL_SECONDS, STALE_RESERVATION_MINUTES
from .pricing import PriceBook, Usage, format_money, usage_charge

TERMINAL_STATUSES = ("success", "failed", "cancelled", "unknown_charge")
ADJUSTMENTS = ("charge", "refund", "correction")


def _entry_amount(value: Any) -> Decimal:
    try:
        out = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise Invalid("charge entry has an invalid amount") from exc
    if not out.is_finite():
        raise Invalid("charge entry amount must be finite")
    return out


def _serialize(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._settle_lock:
            return method(self, *args, **kwargs)
    return wrapper


class _DecimalSumAggregate:
    def __init__(self) -> None:
        self.total = Decimal(0)

    def step(self, value: Any) -> None:
        if value is None:
            return
        self.total += _entry_amount(value)

    def finalize(self) -> str:
        return format(self.total, "f")


class UsageLedger:
    def __init__(self, db, clock, prices: PriceBook) -> None:
        self.db = db
        self.clock = clock
        self.prices = prices
        self.budget = BudgetService(db, clock)
        self._settle_lock = threading.RLock()
        self._last_stale_recovery_ts: Optional[float] = None
        if hasattr(self.db, "create_aggregate"):
            self.db.create_aggregate("cw_decimal_sum", 1, _DecimalSumAggregate)

    def reserve(
        self,
        *,
        logical_call_id: str,
        ordinal: int,
        scope: str,
        scene: str,
        provider_id: str,
        model_id: str,
        config_rev: int,
        effort_requested: str,
        effort_effective: str,
        run_id: str = "",
        step_id: str = "",
        book_id: Optional[str] = None,
        chapter_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._maybe_recover()
        attempt_id = new_id("at")
        price = self.prices.resolve(provider_id, model_id)
        with self.db.tx():
            # The budget check and the reservation happen in the same immediate
            # transaction as the attempt row: a run that cannot afford the call
            # never gets an attempt and never reaches the provider.
            reservation = self.budget.check_and_reserve(
                run_id=run_id, attempt_id=attempt_id, price=price
            )
            self.db.execute(
                "INSERT INTO model_attempts (attempt_id, logical_call_id, ordinal, run_id, step_id, scope, book_id,"
                " chapter_id, scene, provider_id, model_id, config_rev, price_id, effort_requested, effort_effective,"
                " started_utc, status, usage_state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    attempt_id, logical_call_id, int(ordinal), run_id, step_id, scope, book_id, chapter_id, scene,
                    provider_id, model_id, int(config_rev), price.price_id if price else None,
                    effort_requested, effort_effective, iso_utc(self.clock.now()), "reserved", "unknown",
                ),
            )
        return {"attemptId": attempt_id, "priceId": price.price_id if price else None,
                "budget": reservation}

    def dispatch(self, attempt_id: str) -> None:
        with self.db.tx():
            self.db.execute(
                "UPDATE model_attempts SET status='dispatched' WHERE attempt_id=? AND status='reserved'",
                (attempt_id,),
            )

    def enforce_budget(self, run_id: str, budget: Optional[Dict[str, Any]], cost: Any) -> Dict[str, Any]:
        """Check a prospective call against the run/group caps (no reservation)."""
        return self.budget.enforce(run_id, budget, cost)

    @_serialize
    def settle(
        self,
        attempt_id: str,
        *,
        usage: Optional[Usage],
        status: str = "success",
        provider_request_id: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM model_attempts WHERE attempt_id=?", (attempt_id,))
        if row is None:
            raise NotFound(f"attempt {attempt_id} not found")
        if row["status"] in TERMINAL_STATUSES:
            # Terminal is terminal regardless of usage_state: a late duplicate
            # failure must not append an unknown charge after a billed line.
            return self.attempt(attempt_id)
        price = None
        price_window_valid = True
        if row["price_id"]:
            # Settlement uses the exact version reserved before dispatch.  It
            # must never re-resolve by timestamp, or a price inserted later at
            # the same instant would silently change the bill.
            price = self.prices.by_id(row["price_id"])
            if price is not None:
                price_window_valid = price.covers(row["started_utc"])
        parts = None
        charge = {"chargeKind": "unknown", "amount": None, "currency": None, "missing": ["usage"]}
        if usage is not None:
            parts = usage
            if price is not None:
                charge = usage_charge(usage, price)
            else:
                charge = {
                    "chargeKind": "unknown",
                    "amount": None,
                    "currency": None,
                    "missing": ["price"],
                }
        usage_state = {
            "rated": "reported",
            "estimated": "estimated",
            "billed": "reported",
            "unknown": "unknown" if usage is None else ("partial" if charge.get("missing") else "reported"),
        }[charge["chargeKind"]]
        existing = self.db.query(
            "SELECT charge_kind, amount FROM charge_entries WHERE attempt_id=?", (attempt_id,)
        )
        has_billed = any(item["charge_kind"] == "billed" for item in existing)
        has_priced = any(item["charge_kind"] in ("billed", "rated", "estimated") for item in existing)
        append_charge = not has_billed and (not has_priced or (usage is not None and charge["chargeKind"] != "unknown"))
        with self.db.tx():
            self.db.execute(
                "UPDATE model_attempts SET status=?, usage_state=?, finished_utc=?, provider_request_id=?"
                " WHERE attempt_id=?",
                (status, usage_state, iso_utc(self.clock.now()), provider_request_id, attempt_id),
            )
            if parts is not None:
                self.db.execute(
                    "INSERT OR REPLACE INTO usage_parts (attempt_id, uncached_input, cache_read, cache_write,"
                    " output_total, reasoning, reasoning_included_in_output, protocol, source, raw_json)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        attempt_id, parts.uncached_input, parts.cache_read, parts.cache_write,
                        parts.output_total, parts.reasoning,
                        None if parts.reasoning_included_in_output is None else int(parts.reasoning_included_in_output),
                        row["scene"] and "normalized", parts.source, "{}",
                    ),
                )
            if append_charge:
                self._append_charge(
                    attempt_id=attempt_id,
                    charge_kind=charge["chargeKind"],
                    amount=charge["amount"],
                    currency=charge["currency"],
                    source_ref=f"price:{price.price_id}" if price else (error or "usage"),
                    price_id=price.price_id if price else None,
                )
                if has_billed:
                    self.budget.sync_attempt(attempt_id)
                else:
                    self.budget.settle_attempt(
                        attempt_id, amount=charge["amount"], currency=charge["currency"],
                        kind=charge["chargeKind"],
                    )
            elif has_billed:
                # A bill already established the actual spend; keep the
                # reservation in sync instead of overwriting it with a quote.
                self.budget.sync_attempt(attempt_id)
        result = self.attempt(attempt_id)
        if append_charge:
            result["charge"] = charge
        result["priceWindowValid"] = price_window_valid
        return result

    def interrupt(self, attempt_id: str, *, error: str, provider_request_id: Optional[str] = None) -> Dict[str, Any]:
        """Record an attempt whose stream died after dispatch as unknown_charge."""
        row = self.db.one("SELECT status FROM model_attempts WHERE attempt_id=?", (attempt_id,))
        if row is None:
            raise NotFound(f"attempt {attempt_id} not found")
        if row["status"] in TERMINAL_STATUSES:
            return self.attempt(attempt_id)
        return self.settle(attempt_id, usage=None, status="unknown_charge",
                           provider_request_id=provider_request_id, error=error)

    def recover_interrupted(self, *, run_id: str = "") -> List[Dict[str, Any]]:
        """Close attempts left dispatched by a crashed/interrupted stream.

        The agent loop should call this from ``recover`` or a ``finally`` block;
        the loop file is outside this change set, so the hook lives here.
        """
        clauses = ["status IN ('reserved','dispatched')"]
        params: List[Any] = []
        if run_id:
            clauses.append("run_id=?")
            params.append(run_id)
        rows = self.db.query(
            "SELECT attempt_id, status FROM model_attempts WHERE " + " AND ".join(clauses), params
        )
        out = []
        unknown_dispatched = False
        for row in rows:
            if row["status"] == "reserved":
                # Never dispatched: release the reservation instead of
                # inventing an unknown charge for a call that never happened.
                with self.db.tx():
                    self.db.execute(
                        "UPDATE model_attempts SET status='cancelled', finished_utc=? WHERE attempt_id=?",
                        (iso_utc(self.clock.now()), row["attempt_id"]),
                    )
                    self.budget.release_attempt(row["attempt_id"])
                out.append(self.attempt(row["attempt_id"]))
            else:
                unknown_dispatched = True
                out.append(self.interrupt(row["attempt_id"], error="interrupted before settlement"))
        if run_id and unknown_dispatched:
            with self.db.tx():
                self.db.execute(
                    "UPDATE runs SET state='needs_reconciliation', updated_utc=?"
                    " WHERE run_id=? AND state='running'",
                    (iso_utc(self.clock.now()), run_id),
                )
        return out

    def recover_stale_reservations(
        self, *, older_than_minutes: int = STALE_RESERVATION_MINUTES, run_id: str = ""
    ) -> Dict[str, int]:
        """Release orphaned reserved attempts and flag stale dispatched attempts."""
        minutes = max(1, int(older_than_minutes))
        cutoff = iso_utc(self.clock.now() - timedelta(minutes=minutes))
        clauses = ["status IN ('reserved','dispatched')", "started_utc<?"]
        params: List[Any] = [cutoff]
        if run_id:
            clauses.append("run_id=?")
            params.append(run_id)
        rows = self.db.query(
            "SELECT attempt_id, run_id, status FROM model_attempts WHERE " + " AND ".join(clauses),
            params,
        )
        released = 0
        unknown_charge = 0
        affected_runs: set[str] = set()
        for row in rows:
            if row["status"] == "reserved":
                with self.db.tx():
                    self.db.execute(
                        "UPDATE model_attempts SET status='cancelled', finished_utc=? WHERE attempt_id=?",
                        (iso_utc(self.clock.now()), row["attempt_id"]),
                    )
                    self.budget.release_attempt(row["attempt_id"], reason="stale_reserved")
                released += 1
            else:
                self.interrupt(row["attempt_id"], error="stale dispatched reservation recovered")
                unknown_charge += 1
                if row["run_id"]:
                    affected_runs.add(str(row["run_id"]))
        if affected_runs:
            with self.db.tx():
                for rid in affected_runs:
                    self.db.execute(
                        "UPDATE runs SET state='needs_reconciliation', updated_utc=?"
                        " WHERE run_id=? AND state='running'",
                        (iso_utc(self.clock.now()), rid),
                    )
        return {"released": released, "unknown_charge": unknown_charge}

    def _maybe_recover(self) -> None:
        """Periodically sweep stale reservations without blocking normal requests."""
        try:
            now_ts = self.clock.now().timestamp()
            if (
                self._last_stale_recovery_ts is not None
                and now_ts - self._last_stale_recovery_ts < STALE_RECOVERY_INTERVAL_SECONDS
            ):
                return
            self._last_stale_recovery_ts = now_ts
            self.recover_stale_reservations()
        except Exception:
            return

    def reconciliation_status(self, *, group: str = "") -> Dict[str, Any]:
        """Report unknown/TTL-released holds that still await bill reconciliation."""
        return self.budget.unreconciled_unknown(group=group)

    def _append_charge(self, *, attempt_id: str, charge_kind: str, amount: Optional[str], currency: Optional[str],
                       source_ref: str, price_id: Optional[str], adjustment: str = "charge") -> str:
        if adjustment not in ADJUSTMENTS:
            raise Invalid("adjustment must be charge|refund|correction")
        entry_id = new_id("ce")
        rev = int(
            self.db.scalar("SELECT COALESCE(MAX(rev),0)+1 FROM charge_entries WHERE attempt_id=?", (attempt_id,))
            or 1
        )
        self.db.execute(
            "INSERT INTO charge_entries (entry_id, attempt_id, charge_kind, currency, amount, adjustment,"
            " source_ref, price_id, fx_id, rev, created_utc) VALUES (?,?,?,?,?,?,?,?,NULL,?,?)",
            (entry_id, attempt_id, charge_kind, currency, amount, adjustment, source_ref, price_id, rev,
             iso_utc(self.clock.now())),
        )
        return entry_id

    @staticmethod
    def _summary(entries: List[Any]) -> Dict[str, Any]:
        totals = {"billed": Decimal(0), "rated": Decimal(0), "estimated": Decimal(0), "refund": Decimal(0),
                  "billedGross": Decimal(0)}
        count = 0
        unknown = 0
        for entry in entries:
            kind = entry["charge_kind"]
            if kind == "unknown" or entry["amount"] is None:
                unknown += 1
                continue
            value = _entry_amount(entry["amount"])
            count += 1
            if kind in totals:
                totals[kind] += value
            if kind == "billed":
                if entry["adjustment"] == "refund" or value < 0:
                    totals["refund"] += -value
                else:
                    totals["billedGross"] += value
        return {
            "billed": format_money(totals["billed"]),
            "rated": format_money(totals["rated"]),
            "estimated": format_money(totals["estimated"]),
            "refund": format_money(totals["refund"]),
            "billedGross": format_money(totals["billedGross"]),
            "count": count,
            "unknownCount": unknown,
        }

    def attempt(self, attempt_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM model_attempts WHERE attempt_id=?", (attempt_id,))
        if row is None:
            raise NotFound(f"attempt {attempt_id} not found")
        usage = self.db.one("SELECT * FROM usage_parts WHERE attempt_id=?", (attempt_id,))
        entries = self.db.query(
            "SELECT * FROM charge_entries WHERE attempt_id=? ORDER BY rev", (attempt_id,)
        )
        rendered_entries = [
            {
                "entryId": entry["entry_id"],
                "chargeKind": entry["charge_kind"],
                "currency": entry["currency"],
                "amount": entry["amount"],
                "adjustment": entry["adjustment"],
                "sourceRef": entry["source_ref"],
                "priceId": entry["price_id"],
                "rev": int(entry["rev"]),
            }
            for entry in entries
        ]
        latest = rendered_entries[-1] if rendered_entries else None
        return {
            "attemptId": row["attempt_id"],
            "logicalCallId": row["logical_call_id"],
            "ordinal": int(row["ordinal"]),
            "runId": row["run_id"],
            "stepId": row["step_id"],
            "scope": row["scope"],
            "bookId": row["book_id"],
            "chapterId": row["chapter_id"],
            "scene": row["scene"],
            "providerId": row["provider_id"],
            "modelId": row["model_id"],
            "configRev": int(row["config_rev"]),
            "priceId": row["price_id"],
            "effortRequested": row["effort_requested"],
            "effortEffective": row["effort_effective"],
            "startedUtc": row["started_utc"],
            "finishedUtc": row["finished_utc"],
            "status": row["status"],
            "usageState": row["usage_state"],
            "usage": None if usage is None else {
                "uncachedInput": usage["uncached_input"],
                "cacheRead": usage["cache_read"],
                "cacheWrite": usage["cache_write"],
                "outputTotal": usage["output_total"],
                "reasoning": usage["reasoning"],
                "reasoningIncludedInOutput": (
                    None if usage["reasoning_included_in_output"] is None
                    else bool(usage["reasoning_included_in_output"])
                ),
                "source": usage["source"],
            },
            "charge": latest,
            "charges": rendered_entries,
            "netCharge": self._summary(entries),
        }

    def import_bill(self, rows: Iterable[Dict[str, Any]], *, preview: bool = True) -> Dict[str, Any]:
        inserted, duplicates, unmatched = 0, 0, 0
        details = []
        seen: Dict[Any, int] = {}
        for row in rows:
            key = (row.get("providerId"), row.get("invoiceId"), row.get("lineId"))
            if not all(key):
                raise Invalid("bill lines require providerId, invoiceId and lineId")
            if key in seen:
                duplicates += 1
                details.append({"line": row["lineId"], "status": "duplicate"})
                continue
            seen[key] = 1
            amount = self._bill_amount(row)
            adjustment = row.get("adjustment") or ("refund" if amount < 0 else "charge")
            if adjustment not in ADJUSTMENTS:
                raise Invalid("bill adjustment must be charge|refund|correction")
            if amount < 0 and adjustment == "charge":
                # A negative line is a refund by nature, never a discount that
                # silently zeroes a billed charge.
                adjustment = "refund"
            if adjustment == "refund" and amount > 0:
                raise Invalid("refund lines must carry a negative amount")
            attempt_id = row.get("attemptId")
            attempt = None
            if attempt_id:
                attempt = self.db.one("SELECT * FROM model_attempts WHERE attempt_id=?", (attempt_id,))
                if attempt is None:
                    attempt_id = None
                else:
                    self._check_bill_matches(row, attempt)
            if attempt_id is None:
                unmatched += 1
                state = "pending_attribution"
            else:
                state = "matched"
            source_ref = self._bill_source_ref(row, adjustment)
            original = row.get("refundOfLineId") or row.get("originalLineId")
            if adjustment in ("refund", "correction") and original:
                parent = self.db.one(
                    "SELECT 1 FROM bill_lines WHERE provider_id=? AND invoice_id=? AND line_id=?",
                    (row["providerId"], row["invoiceId"], original),
                )
                if parent is None:
                    raise Invalid("refund references a bill line that has not been imported")
            existing = self.db.one(
                "SELECT 1 FROM bill_lines WHERE provider_id=? AND invoice_id=? AND line_id=?", key
            )
            if existing:
                duplicates += 1
                details.append({"line": row["lineId"], "status": "duplicate"})
                continue
            if preview:
                inserted += 1
                details.append({"line": row["lineId"], "status": state})
                continue
            try:
                with self.db.tx():
                    existing = self.db.one(
                        "SELECT 1 FROM bill_lines WHERE provider_id=? AND invoice_id=? AND line_id=?", key
                    )
                    if existing:
                        raise _DuplicateLine()
                    self.db.execute(
                        "INSERT INTO bill_lines (provider_id, invoice_id, line_id, amount, currency,"
                        " matching_attempt_id, imported_utc, raw_json) VALUES (?,?,?,?,?,?,?,?)",
                        (row["providerId"], row["invoiceId"], row["lineId"], str(amount), row["currency"],
                         attempt_id, iso_utc(self.clock.now()),
                         json.dumps(row.get("raw") or {}, ensure_ascii=False)),
                    )
                    if attempt_id:
                        self._append_charge(
                            attempt_id=attempt_id,
                            charge_kind="billed",
                            amount=format(amount, "f"),
                            currency=row["currency"],
                            source_ref=source_ref,
                            price_id=None,
                            adjustment=adjustment,
                        )
                        self.db.execute(
                            "UPDATE model_attempts SET usage_state='billed' WHERE attempt_id=?",
                            (attempt_id,),
                        )
                        self.budget.sync_attempt(attempt_id)
                    inserted += 1
                    details.append({"line": row["lineId"], "status": state})
            except _DuplicateLine:
                duplicates += 1
                details.append({"line": row["lineId"], "status": "duplicate"})
            except sqlite3.IntegrityError:
                duplicates += 1
                details.append({"line": row["lineId"], "status": "duplicate"})
        return {"preview": preview, "inserted": inserted, "duplicates": duplicates,
                "unmatched": unmatched, "details": details}

    def _bill_amount(self, row: Dict[str, Any]) -> Decimal:
        value = row.get("amount")
        if value is None:
            raise Invalid("bill line requires an amount")
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise Invalid(f"invalid bill amount {value!r}") from exc
        if not amount.is_finite():
            raise Invalid("bill amount must be finite")
        if -amount.as_tuple().exponent > 12:
            raise Invalid("bill amount supports at most 12 decimal places")
        return amount

    def _check_bill_matches(self, row: Dict[str, Any], attempt: Any) -> None:
        if row["providerId"] != attempt["provider_id"]:
            raise Invalid("bill provider does not match the attempt provider")
        if attempt["price_id"]:
            price = self.prices.by_id(attempt["price_id"])
            if price is not None and row["currency"] != price.currency:
                raise Invalid("bill currency does not match the attempt price currency")

    @staticmethod
    def _bill_source_ref(row: Dict[str, Any], adjustment: str) -> str:
        base = f"bill:{row['providerId']}:{row['invoiceId']}:{row['lineId']}"
        if adjustment not in ("refund", "correction"):
            return base
        original = row.get("refundOfLineId") or row.get("originalLineId")
        if original:
            return f"refund:{row['providerId']}:{row['invoiceId']}:{original}->{row['lineId']}"
        return f"refund:{base}"

    def _cost_aggregates(self, rows: List[Any]) -> tuple[List[Dict[str, Any]], int]:
        """Aggregate the supplied attempts without letting a detail page hide charges."""

        entries_by_attempt: Dict[str, List[Any]] = {}
        attempt_ids = [row["attempt_id"] for row in rows]
        for offset in range(0, len(attempt_ids), 500):
            chunk = attempt_ids[offset:offset + 500]
            placeholders = ",".join("?" for _ in chunk)
            entry_rows = self.db.query(
                "SELECT * FROM charge_entries WHERE attempt_id IN (" + placeholders + ") ORDER BY attempt_id, rev",
                chunk,
            )
            for entry in entry_rows:
                entries_by_attempt.setdefault(entry["attempt_id"], []).append(entry)
        buckets: Dict[str, Dict[str, Any]] = {}
        unknown = 0
        for row in rows:
            key = row["grp"]
            bucket = buckets.setdefault(key, {"group": key, "byCurrency": {}})
            entries = entries_by_attempt.get(row["attempt_id"], [])
            summary = self._summary(entries)
            if summary["count"] == 0:
                unknown += 1
                continue
            for entry in entries:
                if entry["charge_kind"] == "unknown" or entry["amount"] is None:
                    continue
                kind = entry["charge_kind"]
                if kind not in ("billed", "rated", "estimated"):
                    continue
                currency = entry["currency"]
                target = bucket["byCurrency"].setdefault(
                    currency, {"billed": Decimal(0), "rated": Decimal(0), "estimated": Decimal(0),
                               "refund": Decimal(0), "billedGross": Decimal(0), "count": 0}
                )
                value = _entry_amount(entry["amount"])
                target[kind] += value
                if kind == "billed":
                    if entry["adjustment"] == "refund" or value < 0:
                        target["refund"] += -value
                    else:
                        target["billedGross"] += value
                target["count"] += 1
        groups = []
        for bucket in buckets.values():
            rendered = {"group": bucket["group"], "byCurrency": {}}
            for currency, entry in bucket["byCurrency"].items():
                rendered["byCurrency"][currency] = {
                    "billed": format_money(entry["billed"]),
                    "rated": format_money(entry["rated"]),
                    "estimated": format_money(entry["estimated"]),
                    "refund": format_money(entry["refund"]),
                    "billedGross": format_money(entry["billedGross"]),
                    "count": entry["count"],
                }
            groups.append(rendered)
        return groups, unknown

    def _sql_cost_totals(
        self,
        *,
        key_expr: str,
        clauses: List[str],
        params: List[Any],
    ) -> tuple[List[Dict[str, Any]], int]:
        """Compute full grouped totals via SQL GROUP BY without materializing all attempts."""
        where_sql = " AND ".join(clauses)
        grp_rows = self.db.query(
            f"SELECT {key_expr} AS grp FROM model_attempts a WHERE {where_sql}"
            " GROUP BY grp ORDER BY MIN(a.started_utc), MIN(a.attempt_id)",
            params,
        )
        buckets: Dict[str, Dict[str, Any]] = {
            row["grp"]: {"group": row["grp"], "byCurrency": {}} for row in grp_rows
        }
        agg_rows = self.db.query(
            f"SELECT {key_expr} AS grp,"
            " ce.currency AS currency,"
            " ce.charge_kind AS charge_kind,"
            " CASE WHEN ce.charge_kind='billed' AND (ce.adjustment='refund' OR ce.amount LIKE '-%') THEN 1 ELSE 0 END AS is_refund,"
            " COUNT(*) AS cnt,"
            " cw_decimal_sum(ce.amount) AS total_amount"
            " FROM model_attempts a"
            " JOIN charge_entries ce ON ce.attempt_id = a.attempt_id"
            f" WHERE {where_sql} AND ce.charge_kind IN ('billed','rated','estimated') AND ce.amount IS NOT NULL"
            " GROUP BY grp, ce.currency, ce.charge_kind, is_refund"
            " ORDER BY grp, ce.currency",
            params,
        )
        for row in agg_rows:
            bucket = buckets.setdefault(row["grp"], {"group": row["grp"], "byCurrency": {}})
            currency = row["currency"]
            target = bucket["byCurrency"].setdefault(
                currency,
                {"billed": Decimal(0), "rated": Decimal(0), "estimated": Decimal(0),
                 "refund": Decimal(0), "billedGross": Decimal(0), "count": 0},
            )
            value = _entry_amount(row["total_amount"] or "0")
            kind = row["charge_kind"]
            target[kind] += value
            if kind == "billed":
                if int(row["is_refund"] or 0):
                    target["refund"] += -value
                else:
                    target["billedGross"] += value
            target["count"] += int(row["cnt"] or 0)
        groups = []
        for bucket in buckets.values():
            rendered = {"group": bucket["group"], "byCurrency": {}}
            for currency, entry in bucket["byCurrency"].items():
                rendered["byCurrency"][currency] = {
                    "billed": format_money(entry["billed"]),
                    "rated": format_money(entry["rated"]),
                    "estimated": format_money(entry["estimated"]),
                    "refund": format_money(entry["refund"]),
                    "billedGross": format_money(entry["billedGross"]),
                    "count": entry["count"],
                }
            groups.append(rendered)
        unknown_total = int(
            self.db.scalar(
                f"SELECT COUNT(*) FROM model_attempts a WHERE {where_sql}"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM charge_entries ce"
                "   WHERE ce.attempt_id = a.attempt_id"
                "     AND ce.charge_kind IN ('billed','rated','estimated')"
                "     AND ce.amount IS NOT NULL"
                " )",
                params,
            )
            or 0
        )
        return groups, unknown_total

    def costs(
        self,
        *,
        book_id: Optional[str] = None,
        chapter_id: Optional[str] = None,
        from_utc: Optional[str] = None,
        to_utc: Optional[str] = None,
        group_by: str = "day",
        limit: int = 500,
        cursor: Optional[str] = None,
    ) -> Dict[str, Any]:
        clauses = ["1=1"]
        params: List[Any] = []
        if book_id:
            clauses.append("a.book_id=?")
            params.append(book_id)
        if chapter_id:
            clauses.append("a.chapter_id=?")
            params.append(chapter_id)
        if from_utc:
            clauses.append("a.started_utc>=?")
            params.append(from_utc)
        if to_utc:
            clauses.append("a.started_utc<?")
            params.append(to_utc)
        key_expr = {
            "day": "substr(a.started_utc,1,10)",
            "book": "COALESCE(a.book_id,'unattributed')",
            "chapter": "COALESCE(a.chapter_id,'unattributed')",
            "model": "a.provider_id||'/'||a.model_id",
            "scene": "a.scene",
        }.get(group_by)
        if key_expr is None:
            raise Invalid("groupBy must be day|book|chapter|model|scene")
        try:
            page_limit = int(limit)
        except (TypeError, ValueError) as exc:
            raise Invalid("limit must be an integer") from exc
        if page_limit < 1 or page_limit > 10000:
            raise Invalid("limit must be between 1 and 10000")
        page_clauses = list(clauses)
        page_params = list(params)
        if cursor:
            try:
                started, attempt_id = cursor.split("|", 1)
            except ValueError as exc:
                raise Invalid("cursor is malformed") from exc
            page_clauses.append("(a.started_utc>? OR (a.started_utc=? AND a.attempt_id>?))")
            page_params.extend([started, started, attempt_id])
        page_sql = (
            f"SELECT a.attempt_id, a.started_utc, {key_expr} AS grp FROM model_attempts a WHERE "
            + " AND ".join(page_clauses)
            + " ORDER BY a.started_utc, a.attempt_id LIMIT ?"
        )
        page_rows = self.db.query(page_sql, (*page_params, page_limit + 1))
        has_more = len(page_rows) > page_limit
        page_rows = page_rows[:page_limit]
        groups, page_unknown = self._cost_aggregates(page_rows)
        next_cursor = None
        if has_more and page_rows:
            last = page_rows[-1]
            next_cursor = f"{last['started_utc']}|{last['attempt_id']}"
        if has_more:
            totals, total_unknown = self._sql_cost_totals(
                key_expr=key_expr, clauses=clauses, params=params
            )
        else:
            totals, total_unknown = groups, page_unknown
        return {
            "groupBy": group_by,
            "groups": groups,
            "totals": totals,
            "totalsComplete": True,
            "truncated": has_more,
            "unknownCount": total_unknown,
            "pageUnknownCount": page_unknown,
            "limit": page_limit,
            "nextCursor": next_cursor,
            "pendingAttribution": self._pending_attribution(),
            "unreconciledUnknown": self.reconciliation_status(),
        }

    def import_legacy_costs(
        self,
        legacy_db_path: Any,
        *,
        book_map: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Idempotently import legacy ``usage_events`` / ``request_budget`` and reconcile totals."""
        legacy_path = Path(legacy_db_path).resolve()
        if not legacy_path.is_file():
            raise NotFound(f"legacy cost db {legacy_path} not found")
        conn = sqlite3.connect(f"file:{legacy_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            event_rows = (
                conn.execute("SELECT id, created_at, project, chapter, stage, model, payload FROM usage_events ORDER BY created_at, id").fetchall()
                if "usage_events" in tables
                else []
            )
            budget_rows = (
                conn.execute("SELECT id, created_at, project, chapter, stage, day, state, tokens, cost_cny, unknown_cost, operation FROM request_budget ORDER BY created_at, id").fetchall()
                if "request_budget" in tables
                else []
            )
        finally:
            conn.close()

        imported_events = 0
        skipped_duplicates = 0
        imported_budgets = 0
        skipped_budget_duplicates = 0
        legacy_cost_by_currency: Dict[str, Decimal] = {}
        legacy_budget_states: Dict[str, int] = {}
        mapping = book_map or {}

        with self.db.tx():
            for row in event_rows:
                event_id = str(row["id"])
                payload = json.loads(row["payload"]) if row["payload"] else {}
                if not isinstance(payload, dict):
                    payload = {}
                logical_call_id = f"legacy:event:{event_id}"
                existing = self.db.one(
                    "SELECT attempt_id FROM model_attempts WHERE logical_call_id=? AND ordinal=1",
                    (logical_call_id,),
                )
                price = payload.get("price") if isinstance(payload.get("price"), dict) else None
                metering = str(payload.get("metering") or "unknown")
                currency = None
                amount_str = None
                if payload.get("cost") is not None and isinstance(price, dict) and price.get("currency") in ("CNY", "USD"):
                    currency = str(price["currency"])
                    amount_str = str(payload["cost"])
                elif payload.get("cost_cny") is not None:
                    currency = "CNY"
                    amount_str = str(payload["cost_cny"])
                charge_kind = (
                    "rated"
                    if metering == "reported" and amount_str is not None
                    else "estimated"
                    if metering == "estimated" and amount_str is not None
                    else "unknown"
                )
                if charge_kind != "unknown" and amount_str is not None and currency is not None:
                    legacy_cost_by_currency[currency] = (
                        legacy_cost_by_currency.get(currency, Decimal(0)) + _entry_amount(amount_str)
                    )
                if existing is not None:
                    skipped_duplicates += 1
                    continue

                attempt_id = f"at_legacy_{event_id}"
                project = str(payload.get("project") or row["project"] or "")
                book_id = mapping.get(project)
                chapter_num = payload.get("chapter", row["chapter"])
                chapter_id = None if not chapter_num else f"ch:{chapter_num}"
                raw_status = str(payload.get("status") or "failed")
                mapped_status = {
                    "success": "success",
                    "interrupted": "unknown_charge",
                    "pending": "unknown_charge",
                    "failed": "failed",
                }.get(raw_status, "failed")
                usage_state = {
                    "reported": "reported",
                    "estimated": "estimated",
                    "partial": "partial",
                }.get(metering, "unknown")
                provider_id = str(payload.get("provider_id") or payload.get("base_url") or "legacy")
                model_id = str(payload.get("model") or row["model"] or "legacy")
                scene = str(payload.get("stage") or row["stage"] or "other")
                started_utc = str(payload.get("created_at") or row["created_at"])

                self.db.execute(
                    "INSERT INTO model_attempts (attempt_id, logical_call_id, ordinal, run_id, step_id, scope, book_id,"
                    " chapter_id, scene, provider_id, model_id, config_rev, price_id, effort_requested, effort_effective,"
                    " started_utc, finished_utc, status, usage_state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        attempt_id,
                        logical_call_id,
                        1,
                        "",
                        "",
                        "book" if book_id else "workspace",
                        book_id,
                        chapter_id,
                        scene,
                        provider_id,
                        model_id,
                        0,
                        None,
                        "auto",
                        "auto",
                        started_utc,
                        started_utc,
                        mapped_status,
                        usage_state,
                    ),
                )
                self.db.execute(
                    "INSERT OR REPLACE INTO usage_parts (attempt_id, uncached_input, cache_read, cache_write,"
                    " output_total, reasoning, reasoning_included_in_output, protocol, source, raw_json)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        attempt_id,
                        payload.get("input_tokens"),
                        payload.get("cached_tokens"),
                        payload.get("cache_write_tokens"),
                        payload.get("output_tokens"),
                        payload.get("reasoning_tokens"),
                        None,
                        "legacy",
                        metering,
                        json.dumps(
                            {
                                "legacyEventId": event_id,
                                "operation": payload.get("operation", ""),
                                "project": project,
                            },
                            ensure_ascii=False,
                        ),
                    ),
                )
                self._append_charge(
                    attempt_id=attempt_id,
                    charge_kind=charge_kind,
                    amount=format_money(_entry_amount(amount_str)) if charge_kind != "unknown" and amount_str is not None else None,
                    currency=currency if charge_kind != "unknown" else None,
                    source_ref=f"legacy:event:{event_id}:op:{payload.get('operation', '')}",
                    price_id=None,
                )
                imported_events += 1

            for row in budget_rows:
                rb_id = str(row["id"])
                reservation_id = f"br_legacy_{rb_id}"
                mapped_state = {
                    "reserved": "reserved",
                    "dispatched": "reserved",
                    "settled": "settled",
                    "unknown_charge": "unknown",
                    "released": "released",
                }.get(str(row["state"]), "unknown")
                legacy_budget_states[mapped_state] = legacy_budget_states.get(mapped_state, 0) + 1
                existing_br = self.db.one(
                    "SELECT reservation_id FROM budget_reservations WHERE reservation_id=?",
                    (reservation_id,),
                )
                if existing_br is not None:
                    skipped_budget_duplicates += 1
                    continue
                amount_val = format_money(_entry_amount(row["cost_cny"] if row["cost_cny"] is not None else "0"))
                release_reason = "legacy_released" if mapped_state == "released" else None
                self.db.execute(
                    "INSERT OR IGNORE INTO budget_reservations (reservation_id, budget_group, attempt_id, amount,"
                    " currency, state, created_utc, release_reason) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        reservation_id,
                        f"legacy:{row['project'] or 'default'}",
                        f"at_legacy_rb_{rb_id}",
                        amount_val,
                        "CNY",
                        mapped_state,
                        str(row["created_at"]),
                        release_reason,
                    ),
                )
                imported_budgets += 1

        imported_cost_by_currency: Dict[str, Decimal] = {}
        for crow in self.db.query(
            "SELECT ce.currency, ce.amount FROM charge_entries ce"
            " JOIN model_attempts ma ON ma.attempt_id=ce.attempt_id"
            " WHERE ma.logical_call_id LIKE 'legacy:event:%' AND ce.charge_kind!='unknown' AND ce.amount IS NOT NULL"
        ):
            cur = str(crow["currency"] or "CNY")
            imported_cost_by_currency[cur] = imported_cost_by_currency.get(cur, Decimal(0)) + _entry_amount(crow["amount"])

        imported_budget_states: Dict[str, int] = {}
        for brow in self.db.query(
            "SELECT state, COUNT(*) AS cnt FROM budget_reservations WHERE reservation_id LIKE 'br_legacy_%' GROUP BY state"
        ):
            imported_budget_states[str(brow["state"])] = int(brow["cnt"])

        total_imported_events = int(
            self.db.scalar("SELECT COUNT(*) FROM model_attempts WHERE logical_call_id LIKE 'legacy:event:%'") or 0
        )
        legacy_fmt = {k: format_money(v) for k, v in sorted(legacy_cost_by_currency.items())}
        imported_fmt = {k: format_money(v) for k, v in sorted(imported_cost_by_currency.items())}
        reconciled = (
            len(event_rows) == total_imported_events
            and legacy_fmt == imported_fmt
            and legacy_budget_states == imported_budget_states
        )
        return {
            "reconciled": reconciled,
            "legacyEvents": len(event_rows),
            "importedEvents": imported_events,
            "totalImportedEvents": total_imported_events,
            "skippedDuplicates": skipped_duplicates,
            "legacyBudgets": len(budget_rows),
            "importedBudgets": imported_budgets,
            "skippedBudgetDuplicates": skipped_budget_duplicates,
            "legacyCostByCurrency": legacy_fmt,
            "importedCostByCurrency": imported_fmt,
            "legacyBudgetStates": legacy_budget_states,
            "importedBudgetStates": imported_budget_states,
        }

    def _pending_attribution(self) -> Dict[str, Any]:
        rows = self.db.query(
            "SELECT currency, amount FROM bill_lines WHERE matching_attempt_id IS NULL"
        )
        by_currency: Dict[str, Decimal] = {}
        for row in rows:
            by_currency[row["currency"]] = by_currency.get(row["currency"], Decimal(0)) + _entry_amount(row["amount"])
        return {"count": len(rows),
                "byCurrency": {currency: format_money(value) for currency, value in by_currency.items()}}


class _DuplicateLine(Exception):
    pass
