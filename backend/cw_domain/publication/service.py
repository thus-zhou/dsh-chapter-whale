"""Publish intents with durable state, receipts and no blind re-send."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from typing import Any, Dict, Optional

from cw_core.errors import (CapabilityUnavailable, Conflict, Invalid, NeedsReconciliation, NotFound)
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

STATES = ("prepared", "dispatching", "remote_pending", "verified", "rejected", "needs_reconciliation")


def _digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def normalize_body(text: str) -> str:
    """Platforms collapse blank lines and trailing spaces; hash the same normal form."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    collapsed = []
    blank = False
    for line in lines:
        if not line.strip():
            if blank:
                continue
            blank = True
            collapsed.append("")
        else:
            blank = False
            collapsed.append(line)
    return "\n".join(collapsed).strip()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class PublicationService:
    def __init__(self, db, clock, transport, stores=None) -> None:
        self.db = db
        self.clock = clock
        self.transport = transport
        self.stores = stores

    # -- stores -----------------------------------------------------------
    @contextmanager
    def _tx(self):
        """Reuse an already-open transaction (same connection) or begin one.

        The workspace API may call this service from an outer write
        transaction on the same connection; joining it keeps the check-and-set
        atomic instead of raising "cannot start a transaction within a
        transaction".
        """
        in_thread = getattr(self.db, "in_transaction_this_thread", None)
        if in_thread is not None:
            active = in_thread() if callable(in_thread) else bool(in_thread)
            if active:
                yield self.db
                return
            with self.db.tx():
                yield self.db
            return
        connection = getattr(self.db, "connection", None)
        if connection is not None and connection.in_transaction:
            yield self.db
            return
        with self.db.tx():
            yield self.db

    def _resolve_store(self, book_id: str):
        if callable(self.stores):
            return self.stores(book_id)
        if isinstance(self.stores, dict):
            return self.stores.get(book_id)
        return None

    def _require_store(self, book_id: str):
        store = self._resolve_store(book_id)
        if store is None:
            raise CapabilityUnavailable("book store is unavailable; refusing to publish without a quality gate")
        return store

    def _normalized_sha(self, store, version_id: str) -> Optional[str]:
        if store is None:
            return None
        try:
            text = store.read_version(version_id)
        except NotFound:
            return None
        return _sha256_text(normalize_body(text))

    # -- intents ----------------------------------------------------------
    def create_intent(
        self,
        *,
        book_id: str,
        account_id: str,
        remote_book_id: str,
        remote_chapter_slot: str,
        version_id: str,
        body_sha256: str,
        policy_rev: int,
        mode: str = "now",
        scheduled_utc: Optional[str] = None,
        op_id: str = "",
        author_approved: bool = False,
    ) -> Dict[str, Any]:
        if mode not in ("now", "scheduled", "edit_existing"):
            raise Invalid("invalid publish mode")
        if mode == "scheduled" and not scheduled_utc:
            raise Invalid("scheduled mode needs scheduledUtc")

        # Fail closed: an intent is never created without a resolvable book,
        # a quality receipt under the current contract and a matching body.
        store = self._require_store(book_id)
        if getattr(store, "book_id", None) is not None and store.book_id != book_id:
            raise Invalid("book store does not match bookId")
        version = store.version(version_id)
        from cw_domain.quality.gates import QualityGate

        gate = QualityGate(store)
        gate.publish_gate(version_id, author_approved=author_approved)
        if version["bodySha256"] != body_sha256:
            raise Conflict("body hash does not match the stored version")

        now = iso_utc(self.clock.now())
        with self._tx():
            existing = self.db.one(
                "SELECT * FROM publication_intents WHERE account_id=? AND remote_book_id=?"
                " AND remote_chapter_slot=?",
                (account_id, remote_book_id, remote_chapter_slot),
            )
            if existing:
                state = existing["state"]
                intent_id = existing["intent_id"]
                if state in ("dispatching", "remote_pending", "verified"):
                    if existing["version_id"] == version_id:
                        return self.intent(intent_id)
                    if state == "dispatching":
                        raise Conflict("this chapter slot is currently being dispatched; reconcile first")
                    if state == "remote_pending":
                        raise Conflict("the remote platform has not acknowledged this chapter yet; reconcile first")
                    if mode != "edit_existing":
                        raise Conflict("this chapter slot already has a verified version; use edit_existing")
                    self._supersede_row(existing, now)
                    self.db.execute(
                        "UPDATE publication_intents SET version_id=?, body_sha256=?, policy_rev=?, mode=?,"
                        " scheduled_utc=?, op_id=?, state='prepared', remote_state='unknown', receipt_ref=NULL,"
                        " updated_utc=? WHERE intent_id=?",
                        (version_id, body_sha256, int(policy_rev), mode, scheduled_utc,
                         op_id or new_id("op"), now, intent_id),
                    )
                    return self.intent(intent_id)
                if state == "prepared":
                    if existing["version_id"] == version_id and existing["body_sha256"] == body_sha256:
                        return self.intent(intent_id)
                    self.db.execute(
                        "UPDATE publication_intents SET version_id=?, body_sha256=?, policy_rev=?, mode=?,"
                        " scheduled_utc=?, op_id=?, updated_utc=? WHERE intent_id=?",
                        (version_id, body_sha256, int(policy_rev), mode, scheduled_utc,
                         op_id or new_id("op"), now, intent_id),
                    )
                    return self.intent(intent_id)
                if state == "needs_reconciliation":
                    raise NeedsReconciliation("previous attempt for this slot is unresolved; reconcile first")
                if state == "rejected":
                    # A platform rejection is retryable: reuse the slot row
                    # for a fresh attempt instead of hitting UNIQUE(...).
                    self.db.execute(
                        "UPDATE publication_intents SET version_id=?, body_sha256=?, policy_rev=?, mode=?,"
                        " scheduled_utc=?, op_id=?, state='prepared', remote_state='unknown', receipt_ref=NULL,"
                        " updated_utc=? WHERE intent_id=?",
                        (version_id, body_sha256, int(policy_rev), mode, scheduled_utc,
                         op_id or new_id("op"), now, intent_id),
                    )
                    return self.intent(intent_id)
                raise Conflict(f"intent is {state}")
            intent_id = new_id("pi")
            try:
                self.db.execute(
                    "INSERT INTO publication_intents (intent_id, book_id, account_id, remote_book_id,"
                    " remote_chapter_slot, version_id, body_sha256, policy_rev, mode, scheduled_utc, op_id, state,"
                    " remote_state, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (intent_id, book_id, account_id, remote_book_id, remote_chapter_slot, version_id,
                     body_sha256, int(policy_rev), mode, scheduled_utc, op_id or new_id("op"), "prepared",
                     "unknown", now, now),
                )
            except Exception as exc:  # sqlite3.IntegrityError is not a CwError
                if "UNIQUE" in str(exc):
                    existing = self.db.one(
                        "SELECT * FROM publication_intents WHERE account_id=? AND remote_book_id=?"
                        " AND remote_chapter_slot=?",
                        (account_id, remote_book_id, remote_chapter_slot),
                    )
                    if existing is not None:
                        return self.intent(existing["intent_id"])
                raise
            return self.intent(intent_id)

    def _supersede_row(self, row, now: str) -> None:
        evidence = {"mode": "edit_existing", "previousVersionId": row["version_id"],
                    "previousBodySha256": row["body_sha256"],
                    "previousState": row["state"], "previousRemoteState": row["remote_state"]}
        if row["receipt_ref"]:
            receipt = self.db.one("SELECT evidence_json FROM publication_receipts WHERE receipt_id=?",
                                  (row["receipt_ref"],))
            if receipt:
                try:
                    previous = json.loads(receipt["evidence_json"])
                except ValueError:
                    previous = {}
                if isinstance(previous, dict) and previous.get("remoteChapterId"):
                    evidence["remoteChapterId"] = previous["remoteChapterId"]
        self.db.execute(
            "INSERT INTO publication_receipts (receipt_id, intent_id, remote_state, remote_body_sha256,"
            " observed_utc, evidence_json) VALUES (?,?,?,?,?,?)",
            (new_id("rcp"), row["intent_id"], "superseded", row["body_sha256"], now,
             json.dumps(evidence, ensure_ascii=False)),
        )

    def _intent_row(self, row) -> Dict[str, Any]:
        return {
            "intentId": row["intent_id"], "bookId": row["book_id"], "accountId": row["account_id"],
            "remoteBookId": row["remote_book_id"], "remoteChapterSlot": row["remote_chapter_slot"],
            "versionId": row["version_id"], "bodySha256": row["body_sha256"],
            "policyRev": int(row["policy_rev"]), "mode": row["mode"], "scheduledUtc": row["scheduled_utc"],
            "opId": row["op_id"], "state": row["state"], "remoteState": row["remote_state"],
            "receiptRef": row["receipt_ref"],
        }

    def intent(self, intent_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM publication_intents WHERE intent_id=?", (intent_id,))
        if row is None:
            raise NotFound(f"intent {intent_id} not found")
        return self._intent_row(row)

    # -- dispatch ---------------------------------------------------------
    def submit(self, intent_id: str) -> Dict[str, Any]:
        intent = self.intent(intent_id)
        if intent["state"] == "verified":
            return intent
        if intent["state"] == "rejected":
            raise Conflict("intent was rejected; create a new intent before retrying")
        if intent["state"] == "needs_reconciliation":
            raise NeedsReconciliation("intent needs reconciliation before another attempt")
        if intent["state"] != "prepared":
            raise Conflict(f"intent is {intent['state']}")
        caps = self.transport.capabilities() if self.transport is not None else None
        if caps is None or not caps.submit_now:
            raise CapabilityUnavailable("this build cannot publish to fanqie without a verified transport")

        store = None
        try:
            store = self._resolve_store(intent["bookId"])
        except Exception:  # noqa: BLE001 - optional enrichment only
            store = None
        normalized_sha = self._normalized_sha(store, intent["versionId"])

        now = iso_utc(self.clock.now())
        with self._tx():
            # Atomic claim: only one caller may move prepared -> dispatching.
            cursor = self.db.execute(
                "UPDATE publication_intents SET state='dispatching', updated_utc=?"
                " WHERE intent_id=? AND state='prepared'", (now, intent_id),
            )
            if cursor.rowcount != 1:
                raise Conflict("intent was claimed by another submit",
                               details={"intentId": intent_id})
            row = self.db.one("SELECT * FROM publication_intents WHERE intent_id=?", (intent_id,))
            if row is None:
                raise NotFound(f"intent {intent_id} not found")
            intent = self._intent_row(row)
        payload = {
            "key": f"{intent['accountId']}|{intent['remoteBookId']}|{intent['remoteChapterSlot']}",
            "intentId": intent_id,
            "bookId": intent["bookId"],
            "accountId": intent["accountId"],
            "remoteBookId": intent["remoteBookId"],
            "remoteChapterSlot": intent["remoteChapterSlot"],
            "versionId": intent["versionId"],
            "bodySha256": intent["bodySha256"],
            "normalizedBodySha256": normalized_sha,
            "mode": intent["mode"],
            "scheduledUtc": intent["scheduledUtc"],
        }
        try:
            result = self.transport.submit(payload)
        except Exception as exc:  # noqa: BLE001 - unknown external effect
            self._unknown(intent_id, {"error": str(exc), "stage": "submit"})
            raise NeedsReconciliation("submit outcome is unknown; reconcile before retrying") from exc
        remote_state = result.get("remoteState", "unknown")
        if result.get("state") == "rejected":
            with self._tx():
                self.db.execute(
                    "UPDATE publication_intents SET state='rejected', remote_state='rejected',"
                    " updated_utc=? WHERE intent_id=? AND state='dispatching'",
                    (iso_utc(self.clock.now()), intent_id),
                )
            return self.intent(intent_id)
        with self._tx():
            self.db.execute(
                "UPDATE publication_intents SET state='remote_pending', remote_state=?,"
                " updated_utc=? WHERE intent_id=? AND state='dispatching'",
                (remote_state, iso_utc(self.clock.now()), intent_id),
            )
        self._receipt(intent_id, remote_state, result.get("bodySha256"), result)
        return self.intent(intent_id)

    def _unknown(self, intent_id: str, detail: Dict[str, Any]) -> None:
        with self._tx():
            self.db.execute(
                "UPDATE publication_intents SET state='needs_reconciliation', updated_utc=?"
                " WHERE intent_id=? AND state='dispatching'",
                (iso_utc(self.clock.now()), intent_id),
            )
            self.db.execute("INSERT INTO publication_receipts (receipt_id, intent_id, remote_state,"
                            " remote_body_sha256, observed_utc, evidence_json) VALUES (?,?,?,?,?,?)",
                            (new_id("rcp"), intent_id, "unknown", None, iso_utc(self.clock.now()),
                             json.dumps(detail, ensure_ascii=False)))

    def _receipt(self, intent_id: str, remote_state: str, body_sha256: Optional[str],
                 evidence: Dict[str, Any]) -> str:
        receipt_id = new_id("rcp")
        with self._tx():
            self.db.execute("INSERT INTO publication_receipts (receipt_id, intent_id, remote_state,"
                            " remote_body_sha256, observed_utc, evidence_json) VALUES (?,?,?,?,?,?)",
                            (receipt_id, intent_id, remote_state, body_sha256, iso_utc(self.clock.now()),
                             json.dumps(evidence, ensure_ascii=False)))
            self.db.execute("UPDATE publication_intents SET receipt_ref=? WHERE intent_id=?",
                            (receipt_id, intent_id))
        return receipt_id

    # -- reconciliation ---------------------------------------------------
    def reconcile(self, intent_id: str, *, platform_absent_proof: bool = False) -> Dict[str, Any]:
        intent = self.intent(intent_id)
        payload = {
            "key": f"{intent['accountId']}|{intent['remoteBookId']}|{intent['remoteChapterSlot']}",
            "intentId": intent_id, "remoteBookId": intent["remoteBookId"],
            "remoteChapterSlot": intent["remoteChapterSlot"], "bodySha256": intent["bodySha256"],
        }
        result = self.transport.verify(payload)
        remote_state = result.get("remoteState", "unknown")
        receipt_id = self._receipt(intent_id, remote_state, result.get("bodySha256"), result)
        store = None
        try:
            store = self._resolve_store(intent["bookId"])
        except Exception:  # noqa: BLE001 - optional status update
            store = None
        if remote_state == "published" and self._body_matches(store, intent, result.get("bodySha256")):
            with self._tx():
                self.db.execute("UPDATE publication_intents SET state='verified', remote_state='published',"
                                " receipt_ref=?, updated_utc=? WHERE intent_id=?",
                                (receipt_id, iso_utc(self.clock.now()), intent_id))
            if store is not None:
                try:
                    store.mark_published(intent["versionId"])
                except NotFound:
                    pass
        elif remote_state in ("reviewing", "scheduled"):
            with self._tx():
                self.db.execute("UPDATE publication_intents SET state='remote_pending', remote_state=?,"
                                " updated_utc=? WHERE intent_id=?",
                                (remote_state, iso_utc(self.clock.now()), intent_id))
        elif platform_absent_proof and remote_state == "absent":
            # Only the verifier can attest absence for the requested slot. An
            # unknown result (including a timeout) leaves the intent unresolved.
            with self._tx():
                self.db.execute("UPDATE publication_intents SET state='rejected', remote_state='absent',"
                                " updated_utc=? WHERE intent_id=?", (iso_utc(self.clock.now()), intent_id))
        else:
            with self._tx():
                self.db.execute("UPDATE publication_intents SET state='needs_reconciliation',"
                                " remote_state=?, updated_utc=? WHERE intent_id=?",
                                (remote_state, iso_utc(self.clock.now()), intent_id))
        return self.intent(intent_id)

    def _body_matches(self, store, intent: Dict[str, Any], remote_sha: Optional[str]) -> bool:
        if not remote_sha:
            return False
        if remote_sha == intent["bodySha256"]:
            return True
        normalized = self._normalized_sha(store, intent["versionId"])
        return normalized is not None and remote_sha == normalized
