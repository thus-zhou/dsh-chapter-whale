"""Durable session journal and event log."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, List, Optional

from ..errors import Conflict, IdempotencyConflict, NotFound, ResyncRequired
from ..ids import new_id
from ..timeutil import iso_utc


def _digest(payload: Any) -> str:
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


class SessionJournal:
    def __init__(self, db, workspace_id: str, clock) -> None:
        self.db = db
        self.workspace_id = workspace_id
        self.clock = clock

    # -- sessions ---------------------------------------------------------
    def create_session(self, *, book_id: Optional[str] = None, label: str = "") -> Dict[str, Any]:
        session_id = new_id("ses")
        now = iso_utc(self.clock.now())
        with self.db.tx():
            self.db.execute(
                "INSERT INTO sessions (session_id, workspace_id, book_id, label, revision, created_utc)"
                " VALUES (?,?,?,?,?,?)",
                (session_id, self.workspace_id, book_id, label, 1, now),
            )
        session = self.session(session_id)
        self.append("session.created", {"session": session}, session_id=session_id, book_id=book_id)
        return session

    def session_by_label(self, label: str) -> Optional[Dict[str, Any]]:
        row = self.db.one("SELECT session_id FROM sessions WHERE workspace_id=? AND label=?"
                          " ORDER BY created_utc DESC LIMIT 1", (self.workspace_id, label))
        return self.session(row["session_id"]) if row is not None else None

    def session(self, session_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM sessions WHERE session_id=?", (session_id,))
        if row is None:
            raise NotFound(f"session {session_id} not found")
        return {
            "sessionId": row["session_id"],
            "workspaceId": row["workspace_id"],
            "bookId": row["book_id"],
            "label": row["label"],
            "revision": row["revision"],
            "createdUtc": row["created_utc"],
            "scope": "book" if row["book_id"] else "workspace",
        }

    def bump_session_revision(self, session_id: str, expected: Optional[int] = None) -> int:
        with self.db.tx():
            row = self.db.one("SELECT revision FROM sessions WHERE session_id=?", (session_id,))
            if row is None:
                raise NotFound(f"session {session_id} not found")
            if expected is not None and int(row["revision"]) != int(expected):
                raise Conflict("session revision changed", details={"currentRevision": int(row["revision"])})
            self.db.execute("UPDATE sessions SET revision=revision+1 WHERE session_id=?", (session_id,))
        return int(self.db.scalar("SELECT revision FROM sessions WHERE session_id=?", (session_id,)))

    # -- events -----------------------------------------------------------
    def append(
        self,
        event_type: str,
        payload: Dict[str, Any],
        *,
        session_id: str,
        book_id: Optional[str] = None,
        durable: bool = True,
        event_id: Optional[str] = None,
    ) -> int:
        now = iso_utc(self.clock.now())
        with self.db.tx():
            cursor = self.db.execute(
                "INSERT INTO events (event_id, workspace_id, session_id, book_id, occurred_at, type,"
                " payload_json, scope_json, durable) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    event_id or new_id("evt"),
                    self.workspace_id,
                    session_id,
                    book_id,
                    now,
                    event_type,
                    json.dumps(payload, ensure_ascii=False),
                    json.dumps({"workspaceId": self.workspace_id, "bookId": book_id}, ensure_ascii=False),
                    1 if durable else 0,
                ),
            )
            seq = int(cursor.lastrowid)
        return seq

    def events_after(self, session_id: str, after_seq: int, limit: int = 500) -> List[Dict[str, Any]]:
        lowest = self.db.scalar("SELECT MIN(seq) FROM events WHERE session_id=?", (session_id,))
        if lowest is not None and int(after_seq) == 0:
            # A fresh subscriber (the workbench always starts at 0) must get the
            # session's whole retained history.  The old code compared a global
            # AUTOINCREMENT seq with a per-session MIN, so every session after
            # the first raised ResyncRequired.  Only a pruned session.created
            # marker means the initial window is genuinely gone.
            first_type = self.db.scalar(
                "SELECT type FROM events WHERE session_id=? ORDER BY seq LIMIT 1", (session_id,)
            )
            if first_type != "session.created":
                raise ResyncRequired("event cursor is outside the retained window")
        elif lowest is not None and int(after_seq) + 1 < int(lowest):
            raise ResyncRequired("event cursor is outside the retained window")
        rows = self.db.query(
            "SELECT * FROM events WHERE session_id=? AND seq>? ORDER BY seq LIMIT ?",
            (session_id, int(after_seq), int(limit)),
        )
        return [
            {
                "seq": int(r["seq"]),
                "eventId": r["event_id"],
                "type": r["type"],
                "occurredAt": r["occurred_at"],
                "sessionId": r["session_id"],
                "bookId": r["book_id"],
                "durable": bool(r["durable"]),
                "payload": json.loads(r["payload_json"]),
            }
            for r in rows
        ]

    def last_seq(self, session_id: str) -> int:
        return int(self.db.scalar("SELECT COALESCE(MAX(seq),0) FROM events WHERE session_id=?", (session_id,)) or 0)

    # -- messages ---------------------------------------------------------
    def add_message(
        self,
        session_id: str,
        *,
        role: str,
        text: str,
        client_message_id: Optional[str] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        status: str = "completed",
        request_digest: Optional[str] = None,
        response: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        message_id = new_id("msg")
        now = iso_utc(self.clock.now())
        with self.db.tx():
            self.db.execute(
                "INSERT INTO messages (message_id, session_id, client_message_id, role, text, attachments_json,"
                " status, request_digest, response_json, created_utc) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    message_id,
                    session_id,
                    client_message_id,
                    role,
                    text,
                    json.dumps(attachments or [], ensure_ascii=False),
                    status,
                    request_digest,
                    json.dumps(response, ensure_ascii=False) if response else None,
                    now,
                ),
            )
        return self.message(message_id)

    def message(self, message_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM messages WHERE message_id=?", (message_id,))
        if row is None:
            raise NotFound(f"message {message_id} not found")
        return self._message_row(row)

    def _message_row(self, row) -> Dict[str, Any]:
        return {
            "messageId": row["message_id"],
            "sessionId": row["session_id"],
            "clientMessageId": row["client_message_id"],
            "role": row["role"],
            "text": row["text"],
            "attachments": json.loads(row["attachments_json"]),
            "status": row["status"],
            "requestDigest": row["request_digest"],
            "response": json.loads(row["response_json"]) if row["response_json"] else None,
            "createdUtc": row["created_utc"],
        }

    def messages(self, session_id: str, limit: int = 200) -> List[Dict[str, Any]]:
        """The visible conversation; messages the author rewound past are left out."""
        rows = self.db.query(
            "SELECT * FROM (SELECT messages.*, messages.rowid AS _rowid FROM messages WHERE session_id=?"
            " AND status!='rewound' ORDER BY created_utc DESC, _rowid DESC LIMIT ?) ORDER BY created_utc, _rowid",
            (session_id, int(limit)),
        )
        return [self._message_row(r) for r in rows]

    def dedupe_turn(self, session_id: str, client_message_id: str, digest: str) -> Optional[Dict[str, Any]]:
        row = self.db.one(
            "SELECT * FROM messages WHERE session_id=? AND client_message_id=?",
            (session_id, client_message_id),
        )
        if row is None:
            return None
        if row["request_digest"] and row["request_digest"] != digest:
            raise IdempotencyConflict(
                "clientMessageId reused with different content",
                details={"messageId": row["message_id"]},
            )
        stored = json.loads(row["response_json"]) if row["response_json"] else None
        return {"message": self._message_row(row), "response": stored}

    def snapshot(self, session_id: str) -> Dict[str, Any]:
        session = self.session(session_id)
        return {
            "session": session,
            "asOfSeq": self.last_seq(session_id),
            "messages": self.messages(session_id),
        }

    @staticmethod
    def digest(payload: Any) -> str:
        return _digest(payload)
