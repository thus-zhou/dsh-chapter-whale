"""Attempt-level usage ledger with append-only charges and bill reconciliation."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional

from ..errors import Conflict, Invalid, NotFound
from ..ids import new_id
from ..timeutil import iso_utc
from .pricing import PriceBook, Usage, format_money, usage_charge


class UsageLedger:
    def __init__(self, db, clock, prices: PriceBook) -> None:
        self.db = db
        self.clock = clock
        self.prices = prices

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
        attempt_id = new_id("at")
        price = self.prices.resolve(provider_id, model_id)
        with self.db.tx():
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
        return {"attemptId": attempt_id, "priceId": price.price_id if price else None}

    def dispatch(self, attempt_id: str) -> None:
        with self.db.tx():
            self.db.execute(
                "UPDATE model_attempts SET status='dispatched' WHERE attempt_id=? AND status='reserved'",
                (attempt_id,),
            )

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
        if row["status"] in ("success", "failed", "cancelled", "unknown_charge") and row["usage_state"] != "unknown":
            # idempotent duplicate terminal callback: do not double-charge
            return self.attempt(attempt_id)
        price = None
        if row["price_id"]:
            price = self.prices.resolve(row["provider_id"], row["model_id"], row["started_utc"])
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
            self._append_charge(
                attempt_id=attempt_id,
                charge_kind=charge["chargeKind"],
                amount=charge["amount"],
                currency=charge["currency"],
                source_ref=f"price:{price.price_id}" if price else (error or "usage"),
                price_id=price.price_id if price else None,
            )
        result = self.attempt(attempt_id)
        result["charge"] = charge
        return result

    def _append_charge(self, *, attempt_id: str, charge_kind: str, amount: Optional[str], currency: Optional[str],
                       source_ref: str, price_id: Optional[str], adjustment: str = "charge") -> str:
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

    def attempt(self, attempt_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM model_attempts WHERE attempt_id=?", (attempt_id,))
        if row is None:
            raise NotFound(f"attempt {attempt_id} not found")
        usage = self.db.one("SELECT * FROM usage_parts WHERE attempt_id=?", (attempt_id,))
        charge = self.db.one(
            "SELECT * FROM charge_entries WHERE attempt_id=? ORDER BY rev DESC LIMIT 1", (attempt_id,)
        )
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
                "source": usage["source"],
            },
            "charge": None if charge is None else {
                "entryId": charge["entry_id"],
                "chargeKind": charge["charge_kind"],
                "currency": charge["currency"],
                "amount": charge["amount"],
                "adjustment": charge["adjustment"],
                "sourceRef": charge["source_ref"],
            },
        }

    def import_bill(self, rows: Iterable[Dict[str, Any]], *, preview: bool = True) -> Dict[str, Any]:
        inserted, duplicates, unmatched = 0, 0, 0
        details = []
        for row in rows:
            key = (row["providerId"], row["invoiceId"], row["lineId"])
            existing = self.db.one(
                "SELECT * FROM bill_lines WHERE provider_id=? AND invoice_id=? AND line_id=?", key
            )
            if existing:
                duplicates += 1
                details.append({"line": row["lineId"], "status": "duplicate"})
                continue
            attempt_id = row.get("attemptId")
            state = "matched" if attempt_id else "pending_attribution"
            if not attempt_id:
                unmatched += 1
            details.append({"line": row["lineId"], "status": state})
            if preview:
                inserted += 1
                continue
            with self.db.tx():
                self.db.execute(
                    "INSERT INTO bill_lines (provider_id, invoice_id, line_id, amount, currency, matching_attempt_id,"
                    " imported_utc, raw_json) VALUES (?,?,?,?,?,?,?,?)",
                    (row["providerId"], row["invoiceId"], row["lineId"], str(row["amount"]), row["currency"],
                     attempt_id, iso_utc(self.clock.now()), json.dumps(row.get("raw") or {}, ensure_ascii=False)),
                )
                if attempt_id:
                    self._append_charge(
                        attempt_id=attempt_id,
                        charge_kind="billed",
                        amount=str(row["amount"]),
                        currency=row["currency"],
                        source_ref=f"bill:{row['providerId']}:{row['invoiceId']}:{row['lineId']}",
                        price_id=None,
                    )
                inserted += 1
        return {"preview": preview, "inserted": inserted, "duplicates": duplicates,
                "unmatched": unmatched, "details": details}

    def costs(
        self,
        *,
        book_id: Optional[str] = None,
        chapter_id: Optional[str] = None,
        from_utc: Optional[str] = None,
        to_utc: Optional[str] = None,
        group_by: str = "day",
        limit: int = 500,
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
        sql = (
            f"SELECT {key_expr} AS grp, c.charge_kind, c.currency, c.amount, a.attempt_id "
            "FROM model_attempts a LEFT JOIN charge_entries c ON c.entry_id = ("
            "SELECT entry_id FROM charge_entries WHERE attempt_id=a.attempt_id ORDER BY rev DESC LIMIT 1"
            ") WHERE " + " AND ".join(clauses) + " ORDER BY a.started_utc LIMIT ?"
        )
        rows = self.db.query(sql, (*params, int(limit)))
        buckets: Dict[str, Dict[str, Any]] = {}
        unknown = 0
        for row in rows:
            key = row["grp"]
            bucket = buckets.setdefault(key, {"group": key, "byCurrency": {}})
            if row["charge_kind"] is None or row["charge_kind"] == "unknown" or row["amount"] is None:
                unknown += 1
                continue
            currency = row["currency"]
            entry = bucket["byCurrency"].setdefault(currency, {"billed": Decimal(0), "rated": Decimal(0),
                                                               "estimated": Decimal(0), "count": 0})
            entry[row["charge_kind"]] += Decimal(row["amount"])
            entry["count"] += 1
        groups = []
        for bucket in buckets.values():
            rendered = {"group": bucket["group"], "byCurrency": {}}
            for currency, entry in bucket["byCurrency"].items():
                rendered["byCurrency"][currency] = {
                    "billed": format_money(entry["billed"]),
                    "rated": format_money(entry["rated"]),
                    "estimated": format_money(entry["estimated"]),
                    "count": entry["count"],
                }
            groups.append(rendered)
        return {"groupBy": group_by, "groups": groups, "unknownCount": unknown, "nextCursor": None}
