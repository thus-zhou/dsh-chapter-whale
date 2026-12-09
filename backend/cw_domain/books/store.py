"""Per-book versioned store: atomic objects, op receipts and change outbox."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from cw_core.errors import IdempotencyConflict, Invalid, NotFound, RevisionConflict
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

SCHEMA = 2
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
    2: """
ALTER TABLE chapters ADD COLUMN draft_epoch INTEGER NOT NULL DEFAULT 0;
""",
}

PATH_SEPARATORS = ("/", "\\", "\x00")
MAX_TITLE_CHARS = 120


def _digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def sanitize_title(title: Optional[str]) -> str:
    """Make a chapter title safe for a file name; never returns an empty name."""
    text = (title or "").strip()
    for separator in PATH_SEPARATORS:
        text = text.replace(separator, "／")
    text = " ".join(text.split())
    if not text:
        raise Invalid("chapter title must not be empty")
    return text[:MAX_TITLE_CHARS]


def _serialized(method):
    """Run the whole commit (DB tx + visible file export) under one lock.

    sqlite's transaction only covers the database half; without this lock a
    second commit could write an older visible chapter after a newer one.
    """
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._commit_lock:
            return method(self, *args, **kwargs)
    return wrapper


class BookStore:
    def __init__(self, root: Path, clock, book_id: Optional[str] = None, title: str = "") -> None:
        self.root = Path(root)
        self.clock = clock
        self.data_dir = self.root / ".chapterwhale"
        self.objects = self.data_dir / "objects"
        self.objects.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.data_dir / "book.sqlite3"), isolation_level=None,
                                  check_same_thread=False)
        # One BookStore is shared by the API thread pool, job worker and model
        # loop.  sqlite3 connections are not safe to interleave even with
        # check_same_thread=False; serialize statements and transactions.
        self._lock = threading.RLock()
        self._commit_lock = threading.RLock()
        self.db.row_factory = sqlite3.Row
        self._execute("PRAGMA foreign_keys=ON")
        self._execute("PRAGMA journal_mode=WAL")
        self._execute("PRAGMA busy_timeout=5000")
        self._migrate()
        row = self.meta("book_id")
        if row is None:
            self.set_meta("book_id", book_id or new_id("bk"))
            self.set_meta("title", title or self.root.name)
        self.book_id = self.meta("book_id")
        self.repair_visible()

    def _execute(self, sql: str, params=()):
        with self._lock:
            return self.db.execute(sql, params)

    def _migrate(self) -> None:
        current = int(self._execute("PRAGMA user_version").fetchone()[0])
        for version in range(current + 1, SCHEMA + 1):
            self._execute("BEGIN IMMEDIATE")
            for statement in [part.strip() for part in MIGRATIONS[version].split(";") if part.strip()]:
                self._execute(statement)
            self._execute(f"PRAGMA user_version={version}")
            self._execute("COMMIT")

    def close(self) -> None:
        self.db.close()

    # -- meta -------------------------------------------------------------
    def set_meta(self, key: str, value: str) -> None:
        with self.tx():
            self._execute("INSERT INTO meta (key, value) VALUES (?,?)"
                            " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def meta(self, key: str) -> Optional[str]:
        row = self._execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def tx(self):
        from contextlib import contextmanager

        @contextmanager
        def _tx():
            with self._lock:
                self._execute("BEGIN IMMEDIATE")
                try:
                    yield self.db
                    self._execute("COMMIT")
                except BaseException:
                    self._execute("ROLLBACK")
                    raise

        return _tx()

    # -- chapters ---------------------------------------------------------
    def add_chapter(self, *, number: int, title: str, text: str = "", author: str = "author") -> Dict[str, Any]:
        chapter_id = new_id("ch")
        title = sanitize_title(title)
        now = iso_utc(self.clock.now())
        with self.tx():
            self._execute("INSERT INTO chapters (chapter_id, number, title, current_version_id, revision,"
                            " created_utc) VALUES (?,?,?,NULL,0,?)",
                            (chapter_id, int(number), title, now))
        if text:
            self.commit(chapter_id, expected_version_id=None, draft_epoch=0, text=text,
                        op_id=new_id("op"), author=author, title=title)
        return self.chapter(chapter_id)

    def chapter(self, chapter_id: str) -> Dict[str, Any]:
        row = self._execute("SELECT * FROM chapters WHERE chapter_id=?", (chapter_id,)).fetchone()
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
            "draftEpoch": int(row["draft_epoch"]),
            "createdUtc": row["created_utc"],
            "currentVersion": version,
        }

    def chapters(self) -> List[Dict[str, Any]]:
        rows = self._execute("SELECT chapter_id FROM chapters ORDER BY number").fetchall()
        return [self.chapter(row["chapter_id"]) for row in rows]

    def version(self, version_id: str) -> Dict[str, Any]:
        row = self._execute("SELECT * FROM versions WHERE version_id=?", (version_id,)).fetchone()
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
    def _write_object(self, object_path: Path, text: str) -> None:
        data = text.encode("utf-8")
        if object_path.exists():
            if object_path.read_bytes() != data:
                raise Conflict("stored object content differs from requested bytes")
            return
        fd, tmp_name = tempfile.mkstemp(prefix=f"{object_path.stem}.", suffix=".tmp", dir=str(self.objects))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                # On Windows rename never replaces an existing destination, so
                # a concurrent reader can keep its original handle open.
                os.rename(tmp_name, object_path)
            except (FileExistsError, FileNotFoundError, PermissionError):
                if not object_path.is_file() or object_path.read_bytes() != data:
                    raise
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    @_serialized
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
        if title is not None:
            title = sanitize_title(title)
        request = {"chapterId": chapter_id, "expectedVersionId": expected_version_id,
                   "draftEpoch": int(draft_epoch), "text": text,
                   "patch": patch.to_dict() if hasattr(patch, "to_dict") else patch,
                   "title": title, "opId": op_id}
        digest = _digest(request)
        chapter_title = ""
        result: Dict[str, Any] = {}
        new_text = ""
        with self.tx():
            # Everything from the op lookup through the chapter update happens
            # under one BEGIN IMMEDIATE lock, so two writers that started from
            # the same base cannot both commit.
            existing = self._execute("SELECT * FROM operations WHERE op_id=?", (op_id,)).fetchone()
            if existing:
                if existing["request_digest"] != digest:
                    raise IdempotencyConflict("opId reused with different content")
                return json.loads(existing["result_json"])
            chapter_row = self._execute("SELECT * FROM chapters WHERE chapter_id=?",
                                          (chapter_id,)).fetchone()
            if chapter_row is None:
                raise NotFound(f"chapter {chapter_id} not found")
            current_version_id = chapter_row["current_version_id"]
            chapter_title = chapter_row["title"]
            if current_version_id != expected_version_id:
                raise RevisionConflict(
                    "chapter changed since the draft was based on",
                    details={"currentVersionId": current_version_id,
                             "expectedVersionId": expected_version_id},
                )
            current_draft_epoch = int(chapter_row["draft_epoch"])
            if int(draft_epoch) != current_draft_epoch:
                raise RevisionConflict(
                    "draft epoch is stale",
                    details={"currentDraftEpoch": current_draft_epoch, "expectedDraftEpoch": int(draft_epoch)},
                )
            base_text = ""
            if current_version_id:
                base_text = self.read_version(current_version_id)
            if patch is not None:
                from . import patches

                patch_data = patch.to_dict() if hasattr(patch, "to_dict") else dict(patch)
                patch_base = patch_data.get("baseVersionId")
                if patch_base != current_version_id:
                    raise RevisionConflict(
                        "patch was authored against a different version",
                        details={"patchBaseVersionId": patch_base,
                                 "currentVersionId": current_version_id},
                    )
                new_text = patches.apply_patch(base_text, patch)
            elif text is not None:
                new_text = text
            else:
                raise Invalid("commit requires text or patch")
            if new_text == base_text and current_version_id:
                raise Invalid("no changes to commit", code="empty_commit")
            sha = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
            object_path = self.objects / f"{sha}.md"
            self._write_object(object_path, new_text)
            seq = int(self._execute("SELECT COALESCE(MAX(seq),0)+1 FROM versions WHERE chapter_id=?",
                                      (chapter_id,)).fetchone()[0])
            version_id = new_id("ver")
            now = iso_utc(self.clock.now())
            try:
                self._execute(
                    "INSERT INTO versions (version_id, chapter_id, seq, body_sha256, object_path, title,"
                    " created_utc, author, parent_version_id, status) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (version_id, chapter_id, seq, sha, str(object_path), title or chapter_title, now,
                     author, current_version_id, status),
                )
            except sqlite3.IntegrityError as exc:
                if "UNIQUE" in str(exc):
                    raise RevisionConflict("chapter revision changed while committing") from exc
                raise
            cursor = self._execute(
                "UPDATE chapters SET current_version_id=?, revision=revision+1, draft_epoch=draft_epoch+1,"
                " title=COALESCE(?, title) WHERE chapter_id=? AND current_version_id IS ? AND draft_epoch=?",
                (version_id, title, chapter_id, current_version_id, current_draft_epoch),
            )
            if cursor.rowcount != 1:
                raise RevisionConflict("chapter changed while committing",
                                       details={"chapterId": chapter_id})
            self._execute("INSERT INTO journal (op_id, state, detail_json, created_utc) VALUES (?,?,?,?)",
                            (op_id, "committed", json.dumps({"versionId": version_id,
                                                              "draftEpoch": int(draft_epoch)},
                                                             ensure_ascii=False), now))
            self._execute("INSERT INTO outbox (outbox_id, topic, payload_json, created_utc) VALUES (?,?,?,?)",
                            (new_id("obx"), "chapter.changed",
                             json.dumps({"bookId": self.book_id, "chapterId": chapter_id,
                                         "versionId": version_id, "bodySha256": sha,
                                         "previousVersionId": current_version_id},
                                        ensure_ascii=False), now))
            # Facts extracted from the superseded version describe text that no
            # longer exists; keep the rows for audit but stop recalling them.
            old_facts = self._execute(
                "SELECT fact_id FROM facts WHERE source_version_id=? AND status='active'"
                " AND authority!='author_locked'",
                (expected_version_id,),
            ).fetchall()
            pending = [row["fact_id"] for row in old_facts]
            if pending:
                placeholders = ",".join("?" for _ in pending)
                self._execute(f"UPDATE facts SET status='stale' WHERE fact_id IN ({placeholders})",
                                pending)
                self._execute(
                    "INSERT INTO outbox (outbox_id, topic, payload_json, created_utc) VALUES (?,?,?,?)",
                    (new_id("obx"), "facts.rebuild",
                     json.dumps({"bookId": self.book_id, "chapterId": chapter_id,
                                 "versionId": version_id, "factIds": pending}, ensure_ascii=False), now),
                )
            result = {
                "versionId": version_id,
                "chapterId": chapter_id,
                "bodySha256": sha,
                "seq": seq,
                "pendingRebuild": {"factIds": pending},
            }
            self._execute("INSERT INTO operations (op_id, request_digest, result_json, created_utc)"
                            " VALUES (?,?,?,?)", (op_id, digest, json.dumps(result, ensure_ascii=False), now))
        if update_visible:
            visible_ok = self._write_visible(chapter_id, title or chapter_title, new_text)
            if not visible_ok:
                result["visiblePending"] = True
                with self.tx():
                    self._execute("UPDATE operations SET result_json=? WHERE op_id=?",
                                    (json.dumps(result, ensure_ascii=False), op_id))
        return result

    # -- visible export ---------------------------------------------------
    def _pending_marker(self, chapter_id: str) -> Path:
        return self.data_dir / "pending-visible" / f"{chapter_id}.json"

    def _write_pending_marker(self, chapter_id: str, title: str, error: BaseException) -> None:
        marker = self._pending_marker(chapter_id)
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(json.dumps({"chapterId": chapter_id, "title": title,
                                          "error": str(error)[:500]}, ensure_ascii=False),
                              encoding="utf-8")
        except OSError:
            pass

    def _write_visible(self, chapter_id: str, title: str, text: str) -> bool:
        try:
            chapter = self.chapter(chapter_id)
            try:
                safe_title = sanitize_title(title or chapter["title"])
            except Invalid:
                safe_title = sanitize_title(f"第{chapter['number']}章")
            folder = self.root / "正文"
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{chapter['number']:04d} {safe_title}.md"
            fd, tmp_name = tempfile.mkstemp(prefix=".visible-", suffix=".tmp", dir=str(folder))
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                    handle.write(text)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, target)
            finally:
                if os.path.exists(tmp_name):
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
            # Only delete the exact file this store wrote last time; never use
            # a broad glob that could eat an author-authored file.
            previous = self.meta(f"visible.{chapter_id}")
            if previous:
                previous_path = folder / previous
                if previous_path != target and previous_path.exists():
                    try:
                        previous_path.unlink()
                    except OSError:
                        pass
            self.set_meta(f"visible.{chapter_id}", target.name)
            marker = self._pending_marker(chapter_id)
            if marker.exists():
                marker.unlink()
            return True
        except (OSError, Invalid) as exc:
            self._write_pending_marker(chapter_id, title, exc)
            return False

    def repair_visible(self) -> List[str]:
        """Retry exports whose DB commit succeeded but file write failed."""
        repaired: List[str] = []
        folder = self.data_dir / "pending-visible"
        if not folder.exists():
            return repaired
        for marker in sorted(folder.glob("*.json")):
            try:
                payload = json.loads(marker.read_text(encoding="utf-8"))
                chapter_id = payload["chapterId"]
                chapter = self.chapter(chapter_id)
                if not chapter["currentVersionId"]:
                    continue
                text = self.read_version(chapter["currentVersionId"])
                if self._write_visible(chapter_id, payload.get("title") or chapter["title"], text):
                    repaired.append(chapter_id)
            except (OSError, ValueError, KeyError, NotFound):
                continue
        return repaired

    # -- resources --------------------------------------------------------
    def put_resource(self, kind: str, path: str, content: str,
                     op_id: Optional[str] = None, expected_revision: Optional[int] = None) -> Dict[str, Any]:
        sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
        now = iso_utc(self.clock.now())
        request_digest = _digest({"kind": kind, "path": path, "sha256": sha,
                                  "expectedRevision": expected_revision})
        with self.tx():
            if op_id:
                existing = self._execute("SELECT * FROM operations WHERE op_id=?", (op_id,)).fetchone()
                if existing:
                    if existing["request_digest"] != request_digest:
                        # v1 receipts predate revision preconditions.
                        legacy_digest = _digest({"kind": kind, "path": path, "sha256": sha})
                        if expected_revision is not None or existing["request_digest"] != legacy_digest:
                            raise IdempotencyConflict("opId reused with different content")
                    return json.loads(existing["result_json"])
            row = self._execute("SELECT resource_id, revision, sha256 FROM resources WHERE kind=? AND path=?",
                                  (kind, path)).fetchone()
            if row:
                resource_id, revision = row["resource_id"], int(row["revision"])
                if expected_revision is not None and int(expected_revision) != revision:
                    raise RevisionConflict("resource revision changed", details={
                        "currentRevision": revision, "expectedRevision": int(expected_revision),
                    })
                if row["sha256"] != sha:
                    previous_revision = revision
                    revision += 1
                    cursor = self._execute(
                        "UPDATE resources SET content=?, revision=?, sha256=?, updated_utc=?"
                        " WHERE resource_id=? AND revision=?",
                        (content, revision, sha, now, resource_id, previous_revision),
                    )
                    if cursor.rowcount != 1:
                        raise RevisionConflict("resource changed while committing")
            else:
                if expected_revision not in (None, 0):
                    raise RevisionConflict("resource does not exist", details={
                        "currentRevision": 0, "expectedRevision": int(expected_revision),
                    })
                resource_id, revision = new_id("res"), 1
                self._execute("INSERT INTO resources (resource_id, kind, path, content, revision, sha256,"
                                " updated_utc) VALUES (?,?,?,?,?,?,?)",
                                (resource_id, kind, path, content, revision, sha, now))
            result = {"resourceId": resource_id, "revision": revision, "sha256": sha,
                      "kind": kind, "path": path}
            if op_id:
                self._execute("INSERT INTO operations (op_id, request_digest, result_json, created_utc)"
                                " VALUES (?,?,?,?)",
                                (op_id, request_digest, json.dumps(result, ensure_ascii=False), now))
        return result

    def resources(self, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        if kind:
            rows = self._execute("SELECT * FROM resources WHERE kind=? ORDER BY path", (kind,)).fetchall()
        else:
            rows = self._execute("SELECT * FROM resources ORDER BY kind, path").fetchall()
        return [{"resourceId": r["resource_id"], "kind": r["kind"], "path": r["path"],
                 "content": r["content"], "revision": int(r["revision"]), "sha256": r["sha256"]}
                for r in rows]

    # -- publication status (P3-3) ---------------------------------------
    def mark_published(self, version_id: str) -> Dict[str, Any]:
        with self.tx():
            row = self._execute("SELECT chapter_id FROM versions WHERE version_id=?",
                                  (version_id,)).fetchone()
            if row is None:
                raise NotFound(f"version {version_id} not found")
            chapter_id = row["chapter_id"]
            self._execute("UPDATE versions SET status='superseded' WHERE chapter_id=? AND"
                            " version_id<>? AND status='published'", (chapter_id, version_id))
            self._execute("UPDATE versions SET status='published' WHERE version_id=?", (version_id,))
        return self.version(version_id)

    # -- outbox -----------------------------------------------------------
    def outbox(self, undelivered_only: bool = False) -> List[Dict[str, Any]]:
        query = "SELECT * FROM outbox" + (" WHERE delivered_utc IS NULL" if undelivered_only else "") + " ORDER BY rowid"
        rows = self._execute(query).fetchall()
        return [{"outboxId": r["outbox_id"], "topic": r["topic"], "payload": json.loads(r["payload_json"]),
                 "createdUtc": r["created_utc"], "deliveredUtc": r["delivered_utc"]} for r in rows]

    def mark_outbox_delivered(self, outbox_id: str) -> None:
        with self.tx():
            self._execute("UPDATE outbox SET delivered_utc=? WHERE outbox_id=? AND delivered_utc IS NULL",
                            (iso_utc(self.clock.now()), outbox_id))

    def dispatch_outbox(self, handler) -> List[str]:
        delivered: List[str] = []
        for item in self.outbox(undelivered_only=True):
            handler(item)
            self.mark_outbox_delivered(item["outboxId"])
            delivered.append(item["outboxId"])
        return delivered
