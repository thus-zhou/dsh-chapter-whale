"""Comment ingestion, deduplicated briefs and author adoptions."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional

from cw_core.errors import Conflict, Invalid, NotFound
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

POSITIVE = ("好看", "喜欢", "加油", "追更", "精彩", "催更")
NEGATIVE = ("弃", "难看", "拖沓", "水", "崩", "毒", "失望")


def _fingerprint(book_id: str, item: Dict[str, Any]) -> str:
    if item.get("platformCommentId"):
        key = f"id:{item['platformCommentId']}"
    else:
        body = re.sub(r"\s+", " ", (item.get("body") or "").strip().lower())
        key = f"text:{item.get('chapterRef')}|{item.get('postedUtc')}|{body}|{item.get('authorHash') or ''}"
    return hashlib.sha256(f"{book_id}:{key}".encode("utf-8")).hexdigest()


def classify(text: str) -> str:
    positive = sum(1 for word in POSITIVE if word in text)
    negative = sum(1 for word in NEGATIVE if word in text)
    if positive and negative:
        return "mixed"
    if positive:
        return "positive"
    if negative:
        return "negative"
    return "neutral"


class ReaderService:
    def __init__(self, db, clock, model=None) -> None:
        self.db = db
        self.clock = clock
        self.model = model

    def ingest_comments(self, book_id: str, items: List[Dict[str, Any]], *,
                        complete: bool = False,
                        coverage: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if coverage is not None:
            complete = bool(coverage.get("complete"))
        inserted = updated = 0
        seen: List[str] = []
        chapter_refs = set()
        for item in items:
            fingerprint = _fingerprint(book_id, item)
            seen.append(fingerprint)
            if item.get("chapterRef") is not None:
                chapter_refs.add(item["chapterRef"])
            sentiment = item.get("sentiment") or classify(item.get("body") or "")
            now = iso_utc(self.clock.now())
            with self.db.tx():
                existing = self.db.one("SELECT comment_id FROM comments WHERE book_id=? AND fingerprint=?",
                                       (book_id, fingerprint))
                if existing:
                    self.db.execute(
                        "UPDATE comments SET body=?, sentiment=?, observed_utc=?, deleted=? WHERE comment_id=?",
                        (item.get("body", ""), sentiment, now, 1 if item.get("deleted") else 0,
                         existing["comment_id"]),
                    )
                    updated += 1
                else:
                    self.db.execute(
                        "INSERT INTO comments (comment_id, book_id, chapter_ref, platform_comment_id, fingerprint,"
                        " author_hash, body, posted_utc, observed_utc, sentiment, deleted, raw_json)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (new_id("cmt"), book_id, item.get("chapterRef"), item.get("platformCommentId"), fingerprint,
                         item.get("authorHash"), item.get("body", ""), item.get("postedUtc"), now, sentiment,
                         1 if item.get("deleted") else 0, json.dumps(item, ensure_ascii=False)),
                    )
                    inserted += 1
        deleted = 0
        if complete:
            # A complete snapshot is authoritative: comments the platform no
            # longer returns are soft-deleted so briefs stop counting them.
            with self.db.tx():
                sql = "UPDATE comments SET deleted=1 WHERE book_id=? AND deleted=0"
                params: List[Any] = [book_id]
                if seen:
                    sql += f" AND fingerprint NOT IN ({','.join('?' for _ in seen)})"
                    params.extend(seen)
                if chapter_refs:
                    sql += f" AND chapter_ref IN ({','.join('?' for _ in chapter_refs)})"
                    params.extend(sorted(chapter_refs))
                cursor = self.db.execute(sql, params)
                deleted = int(cursor.rowcount)
        return {"inserted": inserted, "updated": updated, "deleted": deleted,
                "total": inserted + updated}

    def record_rankings(self, snapshot: Dict[str, Any], *,
                        reimport: bool = False) -> str:
        for key in ("genre", "listId", "window", "sourceUrl", "observedAt", "rows"):
            if key not in snapshot:
                raise Invalid(f"ranking snapshot is missing {key}")
        if reimport and snapshot.get("snapshotId"):
            # Only an explicit re-import of the same observation replaces it.
            snapshot_id = snapshot["snapshotId"]
            verb = "INSERT OR REPLACE"
        else:
            snapshot_id = new_id("rank")
            verb = "INSERT"
        with self.db.tx():
            self.db.execute(
                f"{verb} INTO ranking_snapshots (snapshot_id, genre, list_id, window, source_url,"
                " observed_utc, rows_json, page_fingerprint) VALUES (?,?,?,?,?,?,?,?)",
                (snapshot_id, snapshot["genre"], snapshot["listId"], snapshot["window"],
                 snapshot["sourceUrl"], snapshot["observedAt"],
                 json.dumps(snapshot["rows"], ensure_ascii=False), snapshot.get("pageFingerprint")),
            )
        return snapshot_id

    def create_brief(self, *, book_id: str, window_start: str, window_end: str, policy_rev: int = 1,
                     brief_type: str = "comments") -> Dict[str, Any]:
        now = iso_utc(self.clock.now())
        with self.db.tx():
            existing = self.db.one(
                "SELECT brief_id FROM briefs WHERE book_id=? AND brief_type=? AND window_start=?"
                " AND window_end=? AND policy_rev=?", (book_id, brief_type, window_start, window_end, policy_rev),
            )
            if existing:
                return self.brief(existing["brief_id"])
            rows = self.db.query(
                "SELECT * FROM comments WHERE book_id=? AND observed_utc>=? AND observed_utc<? AND deleted=0",
                (book_id, window_start, window_end),
            )
            by_chapter: Dict[str, List[Dict[str, Any]]] = {}
            for row in rows:
                by_chapter.setdefault(row["chapter_ref"] or "unattributed", []).append(dict(row))
            suggestions = []
            findings = []
            for chapter, comments in by_chapter.items():
                sentiments = [item["sentiment"] for item in comments]
                negative = sentiments.count("negative")
                positive = sentiments.count("positive")
                finding = {
                    "chapterRef": chapter,
                    "sampleSize": len(comments),
                    "sentiment": "negative" if negative > positive else ("positive" if positive else "neutral"),
                    "evidenceIds": [item["comment_id"] for item in comments[:5]],
                    "window": [window_start, window_end],
                    "confidence": "low" if len(comments) < 3 else "medium",
                }
                findings.append(finding)
                if negative:
                    suggestions.append({
                        "text": f"第 {chapter} 章出现 {negative} 条负面反馈，建议检查该章节奏与爽点并出一版局部修订提案",
                        "evidence": finding["evidenceIds"],
                    })
            brief_id = new_id("brf")
            payload = {"findings": findings, "suggestions": suggestions,
                       "sourceRefs": [item["comment_id"] for item in rows[:20]]}
            self.db.execute(
                "INSERT INTO briefs (brief_id, book_id, brief_type, window_start, window_end, policy_rev,"
                " payload_json, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?)",
                (brief_id, book_id, brief_type, window_start, window_end, int(policy_rev),
                 json.dumps(payload, ensure_ascii=False), now, now),
            )
            for suggestion in suggestions:
                self.db.execute(
                    "INSERT INTO brief_suggestions (suggestion_id, brief_id, text, evidence_json, state)"
                    " VALUES (?,?,?,?, 'proposed')",
                    (new_id("sug"), brief_id, suggestion["text"],
                     json.dumps(suggestion["evidence"], ensure_ascii=False)),
                )
            self.db.execute(
                "INSERT INTO inbox (item_id, book_id, kind, payload_json, created_utc)"
                " VALUES (?,?,?,?,?) ON CONFLICT(kind, item_id) DO NOTHING",
                (brief_id, book_id, "brief", json.dumps({"briefId": brief_id}, ensure_ascii=False), now),
            )
        return self.brief(brief_id)

    def brief(self, brief_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM briefs WHERE brief_id=?", (brief_id,))
        if row is None:
            raise NotFound(f"brief {brief_id} not found")
        suggestions = self.db.query("SELECT * FROM brief_suggestions WHERE brief_id=? ORDER BY rowid", (brief_id,))
        return {
            "briefId": row["brief_id"], "bookId": row["book_id"], "briefType": row["brief_type"],
            "window": [row["window_start"], row["window_end"]],
            "payload": json.loads(row["payload_json"]),
            "suggestions": [{"suggestionId": s["suggestion_id"], "text": s["text"], "state": s["state"],
                             "evidence": json.loads(s["evidence_json"])} for s in suggestions],
            "createdUtc": row["created_utc"],
        }

    def adopt(self, suggestion_id: str, *, op_id: str, expected_version_id: Optional[str] = None,
              proposal_kind: str = "outline_proposal", proposal: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        now = iso_utc(self.clock.now())
        with self.db.tx():
            existing = self.db.one("SELECT * FROM adoptions WHERE op_id=?", (op_id,))
            if existing:
                return self._adoption(existing)
            row = self.db.one("SELECT * FROM brief_suggestions WHERE suggestion_id=?", (suggestion_id,))
            if row is None:
                raise NotFound(f"suggestion {suggestion_id} not found")
            brief = self.db.one("SELECT book_id FROM briefs WHERE brief_id=?", (row["brief_id"],))
            # Claim the suggestion atomically: a second adoption with a
            # different opId must not queue duplicate proposal work.
            cursor = self.db.execute(
                "UPDATE brief_suggestions SET state='adopted', adopted_op_id=?"
                " WHERE suggestion_id=? AND state<>'adopted'", (op_id, suggestion_id),
            )
            if cursor.rowcount != 1:
                raise Conflict("suggestion already adopted")
            adoption_id = new_id("adp")
            self.db.execute(
                "INSERT INTO adoptions (adoption_id, suggestion_id, book_id, op_id, expected_version_id,"
                " proposal_kind, proposal_json, state, created_utc) VALUES (?,?,?,?,?,?,?,?,?)",
                (adoption_id, suggestion_id, brief["book_id"], op_id, expected_version_id, proposal_kind,
                 json.dumps(proposal or {"text": row["text"]}, ensure_ascii=False), "adopted", now),
            )
        return self._adoption(self.db.one("SELECT * FROM adoptions WHERE adoption_id=?", (adoption_id,)))

    def revoke(self, adoption_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM adoptions WHERE adoption_id=?", (adoption_id,))
        if row is None:
            raise NotFound(f"adoption {adoption_id} not found")
        with self.db.tx():
            self.db.execute("UPDATE adoptions SET state='revoked', revoked_utc=? WHERE adoption_id=?",
                            (iso_utc(self.clock.now()), adoption_id))
            self.db.execute("UPDATE brief_suggestions SET state='revoked' WHERE suggestion_id=?",
                            (row["suggestion_id"],))
        return self._adoption(self.db.one("SELECT * FROM adoptions WHERE adoption_id=?", (adoption_id,)))

    def _adoption(self, row) -> Dict[str, Any]:
        return {"adoptionId": row["adoption_id"], "suggestionId": row["suggestion_id"],
                "bookId": row["book_id"], "opId": row["op_id"], "state": row["state"],
                "proposalKind": row["proposal_kind"], "proposal": json.loads(row["proposal_json"]),
                "createdUtc": row["created_utc"], "revokedUtc": row["revoked_utc"]}
