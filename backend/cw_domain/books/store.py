"""Per-book versioned store: atomic objects, op receipts and change outbox."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from cw_core.errors import Conflict, IdempotencyConflict, Invalid, NotFound, RevisionConflict
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

SCHEMA = 1
MIGRATIONS = {
    1: """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE chapters (
  chapter_id TEXT PRIMARY KEY,
  number INTEGER NOT NULL,
  title TEXT NOT NULL,
  current_version_id TEXT,
  revision INTEGER NOT NULL DEFAULT 0,
  created_utc TEXT NOT NULL,
  UNIQUE(number)
);
CREATE TABLE versions (
  version_id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL REFERENCES chapters(chapter_id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  body_sha256 TEXT NOT NULL,
  object_path TEXT NOT NULL,
  title TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  author TEXT NOT NULL,
  parent_version_id TEXT,
  status TEXT NOT NULL DEFAULT 'draft',
  quality_json TEXT,
  UNIQUE(chapter_id, seq)
);
CREATE INDEX idx_versions_chapter ON versions(chapter_id, seq);
CREATE TABLE operations (
  op_id TEXT PRIMARY KEY,
  request_digest TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_utc TEXT NOT NULL
);
CREATE TABLE journal (
  journal_id INTEGER PRIMARY KEY AUTOINCREMENT,
  op_id TEXT NOT NULL,
  state TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_utc TEXT NOT NULL
);
CREATE TABLE resources (
  resource_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  path TEXT NOT NULL,
  content TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1,
  sha256 TEXT NOT NULL,
  updated_utc TEXT NOT NULL,
  UNIQUE(kind, path)
);
CREATE TABLE facts (
  fact_id TEXT PRIMARY KEY,
  subject TEXT NOT NULL,
  predicate TEXT NOT NULL,
  value TEXT NOT NULL,
  source_version_id TEXT,
  quote TEXT NOT NULL DEFAULT '',
  story_time TEXT,
  valid_from_chapter INTEGER,
  valid_to_chapter INTEGER,
  authority TEXT NOT NULL DEFAULT 'extracted',
  status TEXT NOT NULL DEFAULT 'active',
  created_utc TEXT NOT NULL
);
CREATE TABLE quality (
  quality_id TEXT PRIMARY KEY,
  version_id TEXT NOT NULL,
  contract_hash TEXT NOT NULL,
  decision TEXT NOT NULL,
  issues_json TEXT NOT NULL DEFAULT '[]',
  created_utc TEXT NOT NULL
);
CREATE TABLE outbox (
  outbox_id TEXT PRIMARY KEY,
  topic TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  delivered_utc TEXT
);
""",
}


def _digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


class BookStore:
    def __init__(self, root: Path, clock, book_id: Optional[str] = None, title: str = "") -> None:
        self.root = Path(root)
        self.clock = clock
        self.data_dir = self.root / ".chapterwhale"
        self.objects = self.data_dir / "objects"
        self.objects.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.data_dir / "book.sqlite3"), isolation_level=None,
                                  check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self._migrate()
        row = self.meta("book_id")
        if row is None:
            self.set_meta("book_id", book_id or new_id("bk"))
            self.set_meta("title", title or self.root.name)
        self.book_id = self.meta("book_id")

    def _migrate(self) -> None:
        current = int(self.db.execute("PRAGMA user_version").fetchone()[0])
        for version in range(current + 1, SCHEMA + 1):
            self.db.execute("BEGIN IMMEDIATE")
            for statement in [part.strip() for part in MIGRATIONS[version].split(";") if part.strip()]:
                self.db.execute(statement)
            self.db.execute(f"PRAGMA user_version={version}")
            self.db.execute("COMMIT")

    def close(self) -> None:
        self.db.close()

    # -- meta -------------------------------------------------------------
    def set_meta(self, key: str, value: str) -> None:
        with self.tx():
            self.db.execute("INSERT INTO meta (key, value) VALUES (?,?)"
                            " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def meta(self, key: str) -> Optional[str]:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def tx(self):
        from contextlib import contextmanager

        @contextmanager
        def _tx():
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

        return _tx()

    # -- chapters ---------------------------------------------------------
    def add_chapter(self, *, number: int, title: str, text: str = "", author: str = "author") -> Dict[str, Any]:
        chapter_id = new_id("ch")
        now = iso_utc(self.clock.now())
        with self.tx():
            self.db.execute("INSERT INTO chapters (chapter_id, number, title, current_version_id, revision,"
                            " created_utc) VALUES (?,?,?,NULL,0,?)",
                            (chapter_id, int(number), title, now))
        if text:
            self.commit(chapter_id, expected_version_id=None, draft_epoch=0, text=text,
                        op_id=new_id("op"), author=author, title=title)
        return self.chapter(chapter_id)

    def chapter(self, chapter_id: str) -> Dict[str, Any]:
        row = self.db.execute("SELECT * FROM chapters WHERE chapter_id=?", (chapter_id,)).fetchone()
        if row is None:
            raise NotFound(f"chapter {chapter_id} not found")
        version = None
        if row["current_version_id"]:
            version = self.version(row["current_version_id"])
        return {
            "chapterId": row["chapter_id"],
            "number": int(row["number"]),
            "title": row["title"],
            "currentVersionId": row["current_version_id"],
            "revision": int(row["revision"]),
            "createdUtc": row["created_utc"],
            "currentVersion": version,
        }

    def chapters(self) -> List[Dict[str, Any]]:
        rows = self.db.execute("SELECT chapter_id FROM chapters ORDER BY number").fetchall()
        return [self.chapter(row["chapter_id"]) for row in rows]

    def version(self, version_id: str) -> Dict[str, Any]:
        row = self.db.execute("SELECT * FROM versions WHERE version_id=?", (version_id,)).fetchone()
        if row is None:
            raise NotFound(f"version {version_id} not found")
        return {
            "versionId": row["version_id"],
            "chapterId": row["chapter_id"],
            "seq": int(row["seq"]),
            "bodySha256": row["body_sha256"],
            "objectPath": row["object_path"],
            "title": row["title"],
            "createdUtc": row["created_utc"],
            "author": row["author"],
            "parentVersionId": row["parent_version_id"],
            "status": row["status"],
            "quality": json.loads(row["quality_json"]) if row["quality_json"] else None,
        }

    def read_version(self, version_id: str) -> str:
        version = self.version(version_id)
        return Path(version["objectPath"]).read_text(encoding="utf-8")

    def read_chapter(self, chapter_id: str) -> Optional[str]:
        chapter = self.chapter(chapter_id)
        if not chapter["currentVersionId"]:
            return None
        return self.read_version(chapter["currentVersionId"])

    # -- commit -----------------------------------------------------------
    def commit(
        self,
        chapter_id: str,
        *,
        expected_version_id: Optional[str],
        draft_epoch: int,
        text: Optional[str] = None,
        patch=None,
        op_id: str,
        author: str = "author",
        title: Optional[str] = None,
        status: str = "draft",
        update_visible: bool = True,
    ) -> Dict[str, Any]:
        request = {"chapterId": chapter_id, "expectedVersionId": expected_version_id,
                   "draftEpoch": int(draft_epoch), "text": text,
                   "patch": patch.to_dict() if hasattr(patch, "to_dict") else patch,
                   "title": title, "opId": op_id}
        digest = _digest(request)
        existing = self.db.execute("SELECT * FROM operations WHERE op_id=?", (op_id,)).fetchone()
        if existing:
            if existing["request_digest"] != digest:
                raise IdempotencyConflict("opId reused with different content")
            return json.loads(existing["result_json"])
        chapter = self.chapter(chapter_id)
        if chapter["currentVersionId"] != expected_version_id:
            raise RevisionConflict(
                "chapter changed since the draft was based on",
                details={"currentVersionId": chapter["currentVersionId"],
                         "expectedVersionId": expected_version_id},
            )
        base_text = ""
        if chapter["currentVersionId"]:
            base_text = self.read_version(chapter["currentVersionId"])
        if patch is not None:
            from . import patches

            new_text = patches.apply_patch(base_text, patch)
        elif text is not None:
            new_text = text
        else:
            raise Invalid("commit requires text or patch")
        if new_text == base_text and chapter["currentVersionId"]:
            raise Invalid("no changes to commit", code="empty_commit")
        sha = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
        object_path = self.objects / f"{sha}.md"
        if not object_path.exists():
            tmp = object_path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8", newline="") as handle:
                handle.write(new_text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, object_path)
        seq = int(self.db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM versions WHERE chapter_id=?",
                                  (chapter_id,)).fetchone()[0])
        version_id = new_id("ver")
        now = iso_utc(self.clock.now())
        pending = []
        with self.tx():
            self.db.execute(
                "INSERT INTO versions (version_id, chapter_id, seq, body_sha256, object_path, title,"
                " created_utc, author, parent_version_id, status) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (version_id, chapter_id, seq, sha, str(object_path), title or chapter["title"], now,
                 author, chapter["currentVersionId"], status),
            )
            self.db.execute("UPDATE chapters SET current_version_id=?, revision=revision+1,"
                            " title=COALESCE(?, title) WHERE chapter_id=?",
                            (version_id, title, chapter_id))
            self.db.execute("INSERT INTO journal (op_id, state, detail_json, created_utc) VALUES (?,?,?,?)",
                            (op_id, "committed", json.dumps({"versionId": version_id}, ensure_ascii=False), now))
            self.db.execute("INSERT INTO outbox (outbox_id, topic, payload_json, created_utc) VALUES (?,?,?,?)",
                            (new_id("obx"), "chapter.changed",
                             json.dumps({"bookId": self.book_id, "chapterId": chapter_id,
                                         "versionId": version_id, "bodySha256": sha}, ensure_ascii=False), now))
            old_facts = self.db.execute(
                "SELECT fact_id FROM facts WHERE source_version_id=? AND status='active'",
                (expected_version_id,),
            ).fetchall()
            pending = [row["fact_id"] for row in old_facts]
            result = {
                "versionId": version_id,
                "chapterId": chapter_id,
                "bodySha256": sha,
                "seq": seq,
                "pendingRebuild": {"factIds": pending},
            }
            self.db.execute("INSERT INTO operations (op_id, request_digest, result_json, created_utc)"
                            " VALUES (?,?,?,?)", (op_id, digest, json.dumps(result, ensure_ascii=False), now))
        if update_visible:
            self._write_visible(chapter_id, title or chapter["title"], new_text)
        return result

    def _write_visible(self, chapter_id: str, title: str, text: str) -> None:
        chapter = self.chapter(chapter_id)
        folder = self.root / "正文"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{chapter['number']:04d} {title}.md"
        for stale in folder.glob(f"{chapter['number']:04d} *.md"):
            if stale != target:
                stale.unlink()
        tmp = target.with_name(target.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)

    # -- resources --------------------------------------------------------
    def put_resource(self, kind: str, path: str, content: str) -> Dict[str, Any]:
        sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
        now = iso_utc(self.clock.now())
        with self.tx():
            row = self.db.execute("SELECT resource_id, revision FROM resources WHERE kind=? AND path=?",
                                  (kind, path)).fetchone()
            if row:
                resource_id, revision = row["resource_id"], int(row["revision"]) + 1
                self.db.execute("UPDATE resources SET content=?, revision=?, sha256=?, updated_utc=?"
                                " WHERE resource_id=?", (content, revision, sha, now, resource_id))
            else:
                resource_id, revision = new_id("res"), 1
                self.db.execute("INSERT INTO resources (resource_id, kind, path, content, revision, sha256,"
                                " updated_utc) VALUES (?,?,?,?,?,?,?)",
                                (resource_id, kind, path, content, revision, sha, now))
        return {"resourceId": resource_id, "revision": revision, "sha256": sha, "kind": kind, "path": path}

    def resources(self, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        if kind:
            rows = self.db.execute("SELECT * FROM resources WHERE kind=? ORDER BY path", (kind,)).fetchall()
        else:
            rows = self.db.execute("SELECT * FROM resources ORDER BY kind, path").fetchall()
        return [{"resourceId": r["resource_id"], "kind": r["kind"], "path": r["path"],
                 "content": r["content"], "revision": int(r["revision"]), "sha256": r["sha256"]}
                for r in rows]

    def outbox(self, undelivered_only: bool = False) -> List[Dict[str, Any]]:
        query = "SELECT * FROM outbox" + (" WHERE delivered_utc IS NULL" if undelivered_only else "") + " ORDER BY rowid"
        rows = self.db.execute(query).fetchall()
        return [{"outboxId": r["outbox_id"], "topic": r["topic"], "payload": json.loads(r["payload_json"]),
                 "createdUtc": r["created_utc"], "deliveredUtc": r["delivered_utc"]} for r in rows]
