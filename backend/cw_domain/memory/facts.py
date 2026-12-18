"""Facts with provenance, authority, time validity and retrieval manifests."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from cw_core.errors import Invalid, NotFound
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

AUTHORITY_ORDER = {"author_locked": 5, "author": 4, "published": 3, "confirmed": 2, "extracted": 1}
# Authorities a model-facing tool may mint without an author-channel operation.
# author_locked always requires the author channel; the tools layer is expected
# to narrow this further to extracted/confirmed.
AGENT_AUTHORITIES = ("extracted", "confirmed", "published", "author")


class FactStore:
    def __init__(self, store) -> None:
        self.store = store
        self.db = store.db
        self.clock = store.clock

    def add(
        self,
        *,
        subject: str,
        predicate: str,
        value: str,
        source_version_id: Optional[str] = None,
        quote: str = "",
        story_time: Optional[str] = None,
        valid_from_chapter: Optional[int] = None,
        valid_to_chapter: Optional[int] = None,
        authority: str = "extracted",
        status: str = "active",
        from_author_channel: bool = False,
    ) -> Dict[str, Any]:
        if not subject or not predicate:
            raise Invalid("fact subject and predicate are required")
        if authority not in AUTHORITY_ORDER:
            raise Invalid(f"unknown authority {authority}")
        if authority not in AGENT_AUTHORITIES and not from_author_channel:
            raise Invalid("author/author_locked facts require an author-channel operation")
        source_chapter: Optional[int] = None
        with self.store.tx():
            if source_version_id:
                row = self.db.execute(
                    "SELECT c.number FROM versions v JOIN chapters c ON c.chapter_id=v.chapter_id"
                    " WHERE v.version_id=?", (source_version_id,),
                ).fetchone()
                if row is None:
                    raise NotFound(f"source version {source_version_id} not found")
                source_chapter = int(row["number"])
                if valid_from_chapter is None:
                    valid_from_chapter = source_chapter
                elif int(valid_from_chapter) < source_chapter:
                    raise Invalid("validFromChapter cannot predate the source chapter")
            fact_id = new_id("fact")
            now = iso_utc(self.clock.now())
            self.db.execute(
                "INSERT INTO facts (fact_id, subject, predicate, value, source_version_id, quote, story_time,"
                " valid_from_chapter, valid_to_chapter, authority, status, created_utc)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (fact_id, subject, predicate, value, source_version_id, quote, story_time,
                 valid_from_chapter, valid_to_chapter, authority, status, now),
            )
        return self.get(fact_id)

    def get(self, fact_id: str) -> Dict[str, Any]:
        row = self.db.execute("SELECT * FROM facts WHERE fact_id=?", (fact_id,)).fetchone()
        if row is None:
            raise NotFound(f"fact {fact_id} not found")
        return self._row(row)

    def _row(self, row) -> Dict[str, Any]:
        return {
            "factId": row["fact_id"],
            "subject": row["subject"],
            "predicate": row["predicate"],
            "value": row["value"],
            "sourceVersionId": row["source_version_id"],
            "quote": row["quote"],
            "storyTime": row["story_time"],
            "validFromChapter": row["valid_from_chapter"],
            "validToChapter": row["valid_to_chapter"],
            "authority": row["authority"],
            "authorityRank": AUTHORITY_ORDER.get(row["authority"], 0),
            "status": row["status"],
            "createdUtc": row["created_utc"],
        }

    def confirm(self, fact_id: str) -> Dict[str, Any]:
        """Confirm a fact without ever lowering its authority rank."""
        with self.store.tx():
            row = self.db.execute("SELECT authority FROM facts WHERE fact_id=?", (fact_id,)).fetchone()
            if row is None:
                raise NotFound(f"fact {fact_id} not found")
            current = row["authority"]
            rank = AUTHORITY_ORDER.get(current, 0)
            new_authority = current if rank >= AUTHORITY_ORDER["confirmed"] else "confirmed"
            self.db.execute("UPDATE facts SET status='active', authority=? WHERE fact_id=?",
                            (new_authority, fact_id))
        return self.get(fact_id)

    def lock(self, fact_id: str) -> Dict[str, Any]:
        with self.store.tx():
            self.db.execute("UPDATE facts SET authority='author_locked', status='active' WHERE fact_id=?",
                            (fact_id,))
        return self.get(fact_id)

    def invalidate(self, fact_id: str, reason: str = "") -> Dict[str, Any]:
        fact = self.get(fact_id)
        if fact["authority"] == "author_locked":
            raise Invalid("author_locked facts cannot be invalidated without an explicit unlock")
        with self.store.tx():
            self.db.execute("UPDATE facts SET status='inactive' WHERE fact_id=?", (fact_id,))
        fact = self.get(fact_id)
        fact["invalidationReason"] = reason
        return fact

    def for_chapter(self, chapter_number: int, *, query: Optional[str] = None,
                    limit: int = 40, focus: Optional[str] = None) -> Dict[str, Any]:
        rows = self.db.execute(
            "SELECT f.* FROM facts f"
            " LEFT JOIN versions v ON v.version_id=f.source_version_id"
            " LEFT JOIN chapters c ON c.chapter_id=v.chapter_id"
            " WHERE f.status='active'"
            " AND (COALESCE(f.valid_from_chapter, c.number) IS NULL"
            "      OR COALESCE(f.valid_from_chapter, c.number)<=?)"
            " AND (f.valid_to_chapter IS NULL OR f.valid_to_chapter>=?)",
            (int(chapter_number), int(chapter_number)),
        ).fetchall()
        facts = [self._row(row) for row in rows]
        if query:
            terms = [term for term in query.lower().split() if term]
            scored = []
            for fact in facts:
                blob = f"{fact['subject']} {fact['predicate']} {fact['value']}".lower()
                score = sum(1 for term in terms if term in blob)
                if score:
                    scored.append((score, fact))
            # Relevance first, authority only as a tie-break.
            scored.sort(key=lambda item: (-item[0], -item[1]["authorityRank"]))
            facts = [fact for _, fact in scored]
        else:
            facts.sort(key=lambda fact: -fact["authorityRank"])
        if focus is not None:
            # Last two chapters and standing procedures first (see focus.py).
            from .focus import order
            items = [{"id": fact["factId"], "chapter": fact["validFromChapter"] or 0,
                      "title": f"{fact['subject']} {fact['predicate']}", "content": fact["value"], "fact": fact}
                     for fact in facts]
            facts = [item["fact"] for item in order(items, int(chapter_number), outline=focus)]
        omitted = []
        if limit and len(facts) > limit:
            omitted = [fact["factId"] for fact in facts[limit:]]
            facts = facts[:limit]
        manifest = {
            "bookId": self.store.book_id,
            "chapterNumber": int(chapter_number),
            "asOf": iso_utc(self.clock.now()),
            "evidenceIds": [fact["factId"] for fact in facts],
            "omitted": omitted,
            "coverage": "full" if not omitted else "partial",
            "query": query or "",
            "manifestHash": hashlib.sha256(
                json.dumps([fact["factId"] for fact in facts], sort_keys=True).encode()
            ).hexdigest(),
        }
        return {"facts": facts, "contextManifest": manifest}

    def impact(self, version_id: str) -> Dict[str, Any]:
        rows = self.db.execute(
            "SELECT * FROM facts WHERE source_version_id=?", (version_id,)
        ).fetchall()
        facts = [self._row(row) for row in rows]
        chapter = self.db.execute("SELECT c.chapter_id, c.number FROM chapters c JOIN versions v"
                                  " ON v.chapter_id=c.chapter_id WHERE v.version_id=?",
                                  (version_id,)).fetchone()
        downstream = []
        if chapter:
            downstream = [
                {"chapterId": row["chapter_id"], "number": int(row["number"]), "title": row["title"]}
                for row in self.db.execute(
                    "SELECT chapter_id, number, title FROM chapters WHERE number>? ORDER BY number",
                    (int(chapter["number"]),),
                ).fetchall()
            ]
        return {"versionId": version_id, "facts": facts, "downstreamChapters": downstream,
                "affectedFactCount": len(facts)}
