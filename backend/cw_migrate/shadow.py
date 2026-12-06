"""Shadow migration into a new generation.

Layout (the single layout shared with :mod:`cw_migrate.cutover`)::

    <destination>/.chapterwhale/current.json
    <destination>/.chapterwhale/generations/G1/workspace.sqlite3
    <destination>/.chapterwhale/generations/G1/books/<bookId>/book.sqlite3
    <destination>/.chapterwhale/generations/G1/objects/<sha256>

Every write is idempotent by source digest plus natural key.  A migration
journal records each step and checkpoint, so an injected interruption at any
checkpoint can be resumed without duplicating a chapter, resource, fact, job,
cost, receipt or alias.  Imported scheduler jobs are always stored with
``runnable=0``; the migration never makes an old task executable.

A run that imports no books (or that has a hard inventory problem) fails
before writing anything: the live pointer is never advanced to a generation
that does not contain the author's work.
"""

from __future__ import annotations

import json
import os
import sqlite3
import stat
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from cw_adapters.sqlite.db import Database
from cw_adapters.workspace.locator import BookRecord, stable_token
from cw_core.paths import is_within, real
from cw_core.timeutil import iso_utc

from . import (
    DestinationInvalid,
    MigrationError,
    MigrationInterrupted,
    atomic_write_bytes,
    atomic_write_json,
    canonical_json,
    empty_result,
    ensure_absolute,
    normalize_result,
    sha256_bytes,
    sha256_file,
    sha256_text,
    utc_stamp,
)
from . import backup, inventory, legacy
from .cutover import generation_layout, validate_generation_id

WORKSPACE_SCHEMA = 1
BOOK_SCHEMA = 1

WORKSPACE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS migration_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS migration_journal (
    migration_id TEXT NOT NULL,
    step TEXT NOT NULL,
    status TEXT NOT NULL,
    checkpoint TEXT,
    detail_json TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (migration_id, step)
);
CREATE TABLE IF NOT EXISTS books (
    book_id TEXT PRIMARY KEY,
    legacy_project_id TEXT,
    title TEXT NOT NULL DEFAULT '',
    root TEXT NOT NULL,
    source TEXT NOT NULL,
    external INTEGER NOT NULL DEFAULT 0,
    migration_id TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS books_legacy_id
    ON books(legacy_project_id) WHERE legacy_project_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS book_aliases (
    legacy_id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    path TEXT NOT NULL,
    source TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS book_paths (
    book_id TEXT NOT NULL,
    path TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (book_id, path)
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    book_id TEXT,
    name TEXT,
    enabled INTEGER NOT NULL DEFAULT 0,
    runnable INTEGER NOT NULL DEFAULT 0,
    schedule_json TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    migration_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY,
    state_path TEXT NOT NULL,
    cipher_sha256 TEXT NOT NULL,
    length INTEGER NOT NULL,
    object_path TEXT NOT NULL,
    source_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS costs (
    cost_key TEXT PRIMARY KEY,
    book_id TEXT,
    table_name TEXT NOT NULL,
    attributed INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL,
    source_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS publication_receipts (
    receipt_key TEXT PRIMARY KEY,
    book_id TEXT,
    account TEXT,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS unresolved (
    code TEXT NOT NULL,
    path TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (code, path, detail)
);
"""

BOOK_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS book_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chapters (
    book_id TEXT NOT NULL,
    chapter_number INTEGER NOT NULL,
    rel_path TEXT NOT NULL,
    source_path TEXT NOT NULL,
    version INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL,
    object_path TEXT NOT NULL,
    length INTEGER NOT NULL,
    bom INTEGER NOT NULL DEFAULT 0,
    crlf INTEGER NOT NULL DEFAULT 0,
    mtime_ns INTEGER,
    source_digest TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    PRIMARY KEY (book_id, rel_path, version)
);
CREATE INDEX IF NOT EXISTS chapters_number ON chapters(book_id, chapter_number);
CREATE TABLE IF NOT EXISTS resources (
    resource_key TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    source_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    object_path TEXT NOT NULL,
    length INTEGER NOT NULL,
    source_digest TEXT NOT NULL,
    UNIQUE(book_id, kind, rel_path)
);
CREATE TABLE IF NOT EXISTS facts (
    fact_key TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    natural_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    provenance TEXT NOT NULL,
    source_path TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    staged INTEGER NOT NULL DEFAULT 1,
    UNIQUE(book_id, kind, source_path, natural_key)
);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    chapter_uid TEXT,
    chapter_number INTEGER,
    draft_epoch INTEGER,
    draft_revision INTEGER,
    base_version_id TEXT,
    base_content_sha256 TEXT,
    title TEXT,
    content TEXT,
    dirty INTEGER,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS annotations (
    annotation_id TEXT PRIMARY KEY,
    chapter_id INTEGER,
    chapter_uid TEXT,
    scope TEXT,
    anchor_json TEXT,
    instruction TEXT,
    status TEXT,
    annotation_revision INTEGER,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS legacy_databases (
    source_path TEXT PRIMARY KEY,
    rel_path TEXT,
    sha256 TEXT,
    object_path TEXT,
    tables_json TEXT
);
"""

REQUIRED_STEPS = ("prepare", "books", "scheduler", "accounts", "costs", "receipts", "pointer")


class ShadowError(MigrationError):
    code = "shadow_failed"


def _interrupt(point: str) -> None:
    target = os.environ.get("CW_MIGRATE_INTERRUPT_AT", "")
    if not target:
        return
    if target == point or target.startswith(point + ":"):
        raise MigrationInterrupted(f"injected interruption at {point}", details={"point": point})


def generation_root(destination: Path, generation: str) -> Path:
    generations, _marker = generation_layout(destination)
    return generations / validate_generation_id(generation)


def _journal(db: Database, migration_id: str, step: str, status: str, checkpoint: str = "", detail: Any = None) -> None:
    db.execute(
        "INSERT INTO migration_journal(migration_id, step, status, checkpoint, detail_json, updated_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(migration_id, step) DO UPDATE SET "
        "status=excluded.status, checkpoint=excluded.checkpoint, detail_json=excluded.detail_json, "
        "updated_at=excluded.updated_at",
        (migration_id, step, status, checkpoint, canonical_json(detail) if detail is not None else None, utc_stamp()),
    )


def _step_done(db: Database, migration_id: str, step: str) -> bool:
    row = db.one(
        "SELECT status FROM migration_journal WHERE migration_id=? AND step=?",
        (migration_id, step),
    )
    return bool(row and row[0] == "done")


def _put_object(objects_root: Path, data: bytes, *, sensitive: bool = False) -> Tuple[str, str]:
    digest = sha256_bytes(data)
    rel = f"objects/{digest[:2]}/{digest}"
    target = objects_root.parent / rel
    mode = 0o600 if sensitive else 0o644
    if target.is_file() and target.stat().st_size == len(data):
        if sensitive:
            try:
                os.chmod(target, mode)
            except OSError:
                pass
        return digest, rel
    atomic_write_bytes(target, data, mode=mode)
    if sensitive:
        try:
            os.chmod(target.parent, 0o700)
        except OSError:
            pass
    return digest, rel


def _read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _snapshot_sqlite(source: Path, target: Path) -> Dict[str, Any]:
    conn = legacy.connect_ro(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    if temp.exists():
        temp.unlink()
    out = sqlite3.connect(str(temp))
    try:
        conn.backup(out)
    finally:
        out.close()
        conn.close()
    check = sqlite3.connect(str(temp))
    try:
        integrity = str(check.execute("PRAGMA integrity_check").fetchone()[0])
        foreign = len(check.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        check.close()
    if integrity != "ok":
        try:
            temp.unlink()
        except OSError:
            pass
        raise ShadowError(f"workbench snapshot failed integrity_check: {integrity}")
    os.replace(temp, target)
    return {"integrity": integrity, "foreignKeyViolations": foreign, "sha256": sha256_file(target)}


class _Progress:
    def __init__(self, total: int) -> None:
        self.total = total
        self.done = 0
        self.fired = False

    def tick(self) -> None:
        self.done += 1
        if not self.fired and self.total >= 2 and self.done >= self.total // 2:
            self.fired = True
            _interrupt("files_half")


def _book_counts(db: Database) -> Dict[str, int]:
    return {
        "chapters": int(db.scalar("SELECT COUNT(*) FROM chapters", default=0) or 0),
        "resources": int(db.scalar("SELECT COUNT(*) FROM resources", default=0) or 0),
        "facts": int(db.scalar("SELECT COUNT(*) FROM facts", default=0) or 0),
        "drafts": int(db.scalar("SELECT COUNT(*) FROM drafts", default=0) or 0),
        "annotations": int(db.scalar("SELECT COUNT(*) FROM annotations", default=0) or 0),
    }


def _upsert_book(wdb: Database, plan: inventory.Plan, book: BookRecord, migration_id: str) -> None:
    digest = sha256_text(canonical_json({"bookId": book.book_id, "path": str(book.path), "source": book.source}))
    wdb.execute(
        "INSERT INTO books(book_id, legacy_project_id, title, root, source, external, migration_id, source_digest, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(book_id) DO UPDATE SET "
        "title=excluded.title, root=excluded.root, source=excluded.source, external=excluded.external, "
        "source_digest=excluded.source_digest",
        (
            book.book_id,
            book.legacy_project_id,
            book.title,
            str(book.path),
            book.source,
            1 if book.external else 0,
            migration_id,
            digest,
            utc_stamp(),
        ),
    )
    if book.legacy_project_id:
        wdb.execute(
            "INSERT INTO book_aliases(legacy_id, book_id, path, source, note) VALUES (?,?,?,?,?) "
            "ON CONFLICT(legacy_id) DO UPDATE SET book_id=excluded.book_id, path=excluded.path, source=excluded.source",
            (book.legacy_project_id, book.book_id, str(book.path), book.source, ",".join(book.notes)),
        )
    for alias in book.aliases:
        wdb.execute(
            "INSERT OR IGNORE INTO book_paths(book_id, path, source) VALUES (?,?,?)",
            (book.book_id, str(alias), book.source),
        )


def _resource_paths(book_root: Path) -> Iterator[Tuple[Path, str, str]]:
    for folder, kind in (("大纲", "outline"), ("设定", "setting"), ("设定集", "setting_collection")):
        root = book_root / folder
        if not root.is_dir():
            continue
        for record in legacy.walk_files(root):
            if record.is_symlink:
                continue
            yield record.path, f"{folder}/{record.rel}", kind
    webnovel = book_root / ".webnovel"
    for name in legacy.WEBNOVEL_KNOWN:
        path = webnovel / name
        if path.is_file() and not path.is_symlink() and name.endswith(".json"):
            yield path, f".webnovel/{name}", "webnovel_document"


def _fact_rows(book: BookRecord) -> Iterator[Tuple[str, str, str, Any, str]]:
    """Yield ``(kind, natural_key, payload, provenance, source_path)``."""
    webnovel = book.path / ".webnovel"
    shared = legacy.try_read_json(webnovel / "shared_memory.json")
    if shared:
        items = shared.get("items")
        if isinstance(items, list):
            for index, item in enumerate(items):
                key = str(item.get("id") if isinstance(item, dict) and item.get("id") else index)
                yield "shared_memory", f"item:{key}", item, f".webnovel/shared_memory.json#items/{key}", str(webnovel / "shared_memory.json")
        chapters = shared.get("chapters")
        if isinstance(chapters, dict):
            for chapter in sorted(chapters, key=lambda value: str(value)):
                yield "memory_chapter", f"chapter:{chapter}", chapters[chapter], f".webnovel/shared_memory.json#chapters/{chapter}", str(webnovel / "shared_memory.json")
        history = shared.get("history")
        if isinstance(history, list):
            for index, row in enumerate(history):
                yield "memory_history", f"history:{index}", row, f".webnovel/shared_memory.json#history/{index}", str(webnovel / "shared_memory.json")
    characters = legacy.try_read_json(webnovel / "characters.json")
    if characters:
        persons = characters.get("persons")
        if isinstance(persons, dict):
            for person in sorted(persons):
                yield "character", f"person:{person}", persons[person], f".webnovel/characters.json#persons/{person}", str(webnovel / "characters.json")
        for field_name in ("relations", "knowledge", "history"):
            rows = characters.get(field_name)
            if isinstance(rows, list):
                for index, row in enumerate(rows):
                    yield f"character_{field_name}", f"{field_name}:{index}", row, f".webnovel/characters.json#{field_name}/{index}", str(webnovel / "characters.json")
    entities = legacy.try_read_json(webnovel / "entities.json")
    if entities:
        items = entities.get("items")
        if isinstance(items, dict):
            for entity in sorted(items):
                yield "entity", f"entity:{entity}", items[entity], f".webnovel/entities.json#items/{entity}", str(webnovel / "entities.json")
        events = entities.get("events")
        if isinstance(events, list):
            for index, row in enumerate(events):
                yield "entity_event", f"event:{index}", row, f".webnovel/entities.json#events/{index}", str(webnovel / "entities.json")
        history = entities.get("history")
        if isinstance(history, list):
            for index, row in enumerate(history):
                yield "entity_history", f"history:{index}", row, f".webnovel/entities.json#history/{index}", str(webnovel / "entities.json")


def _import_workbench(book: BookRecord, book_db: Database, objects_parent: Path) -> Dict[str, Any]:
    path = book.path / ".webnovel" / "workbench.sqlite3"
    if not path.is_file():
        return {"present": False}
    try:
        info = legacy.read_workbench(path)
    except legacy.LegacyReadError as exc:
        return {"present": True, "ok": False, "error": exc.message}
    target_rel = f"legacy/workbench.sqlite3"
    target = book_db.path.parent / target_rel
    summary = _snapshot_sqlite(path, target)
    with book_db.tx():
        book_db.execute(
            "INSERT INTO legacy_databases(source_path, rel_path, sha256, object_path, tables_json) VALUES (?,?,?,?,?) "
            "ON CONFLICT(source_path) DO UPDATE SET rel_path=excluded.rel_path, sha256=excluded.sha256, object_path=excluded.object_path, tables_json=excluded.tables_json",
            (str(path), target_rel, summary["sha256"], target_rel, canonical_json(info.get("counts") or {})),
        )
        for draft in info.get("drafts") or []:
            book_db.execute(
                "INSERT INTO drafts(draft_id, chapter_uid, chapter_number, draft_epoch, draft_revision, base_version_id, "
                "base_content_sha256, title, content, dirty, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(draft_id) DO UPDATE SET content=excluded.content, title=excluded.title, dirty=excluded.dirty, updated_at=excluded.updated_at",
                (
                    str(draft.get("draft_id")),
                    draft.get("chapter_uid"),
                    draft.get("chapter_number"),
                    draft.get("draft_epoch"),
                    draft.get("draft_revision"),
                    draft.get("base_version_id"),
                    draft.get("base_content_sha256"),
                    draft.get("title"),
                    draft.get("content"),
                    0 if draft.get("dirty") in (0, False, "0") else 1,
                    draft.get("updated_at"),
                ),
            )
        for annotation in info.get("annotations") or []:
            book_db.execute(
                "INSERT INTO annotations(annotation_id, chapter_id, chapter_uid, scope, anchor_json, instruction, status, "
                "annotation_revision, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(annotation_id) DO UPDATE SET status=excluded.status, instruction=excluded.instruction, updated_at=excluded.updated_at",
                (
                    str(annotation.get("id")),
                    annotation.get("chapter_id"),
                    annotation.get("chapter_uid"),
                    annotation.get("scope"),
                    annotation.get("anchor_json"),
                    annotation.get("instruction"),
                    annotation.get("status"),
                    annotation.get("annotation_revision"),
                    annotation.get("created_at"),
                    annotation.get("updated_at"),
                ),
            )
    return {
        "present": True,
        "ok": True,
        "userVersion": info.get("user_version"),
        "schemaVersion": (info.get("meta") or {}).get("schema_version"),
        "drafts": len(info.get("drafts") or []),
        "annotations": len(info.get("annotations") or []),
        "sha256": summary["sha256"],
    }


def _import_book(
    gen_root: Path,
    plan: inventory.Plan,
    book: BookRecord,
    migration_id: str,
    progress: _Progress,
) -> Dict[str, Any]:
    book_dir = gen_root / "books" / book.book_id
    book_dir.mkdir(parents=True, exist_ok=True)
    db = Database(book_dir / "book.sqlite3")
    try:
        db.migrate(BOOK_SCHEMA, {1: BOOK_SCHEMA_SQL})
        db.execute(
            "INSERT INTO book_meta(key, value) VALUES ('book_id', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (book.book_id,),
        )
        db.execute(
            "INSERT INTO book_meta(key, value) VALUES ('legacy_project_id', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (book.legacy_project_id or "",),
        )
        imported_workbench: Dict[str, Any] = {}
        with db.tx():
            for path, rel, number, file_title in legacy.iter_chapter_files(book.path):
                raw = _read_bytes(path)
                digest, object_rel = _put_object(gen_root / "objects", raw)
                shape = legacy.text_shape(raw)
                title = file_title or legacy.chapter_title(raw, number)
                db.execute(
                    "INSERT INTO chapters(book_id, chapter_number, rel_path, source_path, version, title, sha256, "
                    "object_path, length, bom, crlf, mtime_ns, source_digest, imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(book_id, rel_path, version) DO UPDATE SET chapter_number=excluded.chapter_number, "
                    "title=excluded.title, sha256=excluded.sha256, object_path=excluded.object_path, length=excluded.length, "
                    "bom=excluded.bom, crlf=excluded.crlf, mtime_ns=excluded.mtime_ns, source_digest=excluded.source_digest, "
                    "imported_at=excluded.imported_at",
                    (
                        book.book_id,
                        number,
                        rel,
                        str(path),
                        1,
                        title,
                        digest,
                        object_rel,
                        len(raw),
                        1 if shape["bom"] else 0,
                        1 if shape["crlf"] else 0,
                        path.stat().st_mtime_ns,
                        digest,
                        utc_stamp(),
                    ),
                )
                progress.tick()
            for path, rel, kind in _resource_paths(book.path):
                raw = _read_bytes(path)
                digest, object_rel = _put_object(gen_root / "objects", raw)
                resource_key = sha256_text(canonical_json([book.book_id, kind, rel]))
                db.execute(
                    "INSERT INTO resources(resource_key, book_id, kind, rel_path, source_path, sha256, object_path, length, source_digest) "
                    "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(resource_key) DO UPDATE SET source_path=excluded.source_path, "
                    "sha256=excluded.sha256, object_path=excluded.object_path, length=excluded.length, source_digest=excluded.source_digest",
                    (resource_key, book.book_id, kind, rel, str(path), digest, object_rel, len(raw), digest),
                )
                progress.tick()
            for kind, natural_key, payload, provenance, source_path in _fact_rows(book):
                payload_json = canonical_json(payload)
                digest = sha256_text(payload_json)
                fact_key = sha256_text(canonical_json([book.book_id, kind, source_path, natural_key]))
                db.execute(
                    "INSERT INTO facts(fact_key, book_id, kind, natural_key, payload_json, provenance, source_path, source_digest, staged) "
                    "VALUES (?,?,?,?,?,?,?,?,1) ON CONFLICT(fact_key) DO UPDATE SET payload_json=excluded.payload_json, "
                    "provenance=excluded.provenance, source_digest=excluded.source_digest, staged=1",
                    (fact_key, book.book_id, kind, natural_key, payload_json, provenance, source_path, digest),
                )
        imported_workbench = _import_workbench(book, db, gen_root)
        counts = _book_counts(db)
        counts["workbench"] = imported_workbench
        counts["database"] = str(db.path)
        return counts
    finally:
        db.close()


def _match_book(plan: inventory.Plan, project: Any) -> Optional[BookRecord]:
    if not isinstance(project, str) or not project.strip():
        return None
    try:
        target = Path(os.path.realpath(os.path.expanduser(project.strip())))
    except (OSError, ValueError):
        return None
    for book in plan.books:
        if Path(os.path.realpath(book.path)) == target:
            return book
    return None


def _import_scheduler(wdb: Database, plan: inventory.Plan, migration_id: str) -> Dict[str, Any]:
    info = legacy.read_scheduler(plan.workspace)
    imported = 0
    unattributed = 0
    active = 0
    with wdb.tx():
        for job_id, job in (info.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            book = _match_book(plan, job.get("project"))
            if book is None:
                unattributed += 1
            payload = canonical_json(job)
            digest = sha256_text(payload)
            enabled = 1 if job.get("enabled", True) else 0
            if enabled:
                active += 1
            wdb.execute(
                "INSERT INTO jobs(job_id, book_id, name, enabled, runnable, schedule_json, source_digest, migration_id) "
                "VALUES (?,?,?,?,0,?,?,?) ON CONFLICT(job_id) DO UPDATE SET book_id=excluded.book_id, name=excluded.name, "
                "enabled=excluded.enabled, runnable=0, schedule_json=excluded.schedule_json, source_digest=excluded.source_digest",
                (
                    str(job_id),
                    book.book_id if book else None,
                    str(job.get("name") or ""),
                    enabled,
                    payload,
                    digest,
                    migration_id,
                ),
            )
            imported += 1
        wdb.execute(
            "INSERT INTO migration_meta(key, value) VALUES ('scheduler_settings', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (canonical_json(info.get("settings") or {}),),
        )
    return {"imported": imported, "unattributed": unattributed, "enabled": active, "runnable": 0}


def _import_accounts(wdb: Database, plan: inventory.Plan, gen_root: Path) -> Dict[str, Any]:
    info = legacy.read_accounts(plan.workspace)
    imported = 0
    with wdb.tx():
        for account in info.get("accounts") or []:
            if not account.get("exists"):
                continue
            source = Path(account["statePath"])
            raw = source.read_bytes()
            # Credential ciphertext is owner-only in the shadow tree too; the
            # legacy workspace stored it 0600 and the copy must not widen it.
            digest, object_rel = _put_object(gen_root / "objects", raw, sensitive=True)
            wdb.execute(
                "INSERT INTO accounts(account_id, state_path, cipher_sha256, length, object_path, source_digest) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET state_path=excluded.state_path, "
                "cipher_sha256=excluded.cipher_sha256, length=excluded.length, object_path=excluded.object_path, "
                "source_digest=excluded.source_digest",
                (
                    str(account["accountId"]),
                    str(source),
                    account.get("sha256") or digest,
                    int(account.get("length") or len(raw)),
                    object_rel,
                    account.get("sha256") or digest,
                ),
            )
            imported += 1
    return {"imported": imported, "decrypted": False}


def _import_costs(wdb: Database, plan: inventory.Plan) -> Dict[str, Any]:
    path = plan.workspace / legacy.COSTS_RELATIVE
    if not path.is_file():
        return {"imported": 0, "unattributed": 0}
    try:
        info = legacy.read_costs(path)
    except legacy.LegacyReadError as exc:
        return {"imported": 0, "unattributed": 0, "error": exc.message}
    imported = 0
    unattributed = 0

    def insert_row(table: str, row: Dict[str, Any]) -> None:
        nonlocal imported, unattributed
        book = _match_book(plan, row.get("project"))
        if book is None:
            unattributed += 1
        payload = canonical_json(row)
        digest = sha256_text(payload)
        cost_key = sha256_text(canonical_json([table, row]))
        wdb.execute(
            "INSERT INTO costs(cost_key, book_id, table_name, attributed, payload_json, source_digest) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(cost_key) DO UPDATE SET book_id=excluded.book_id, "
            "attributed=excluded.attributed, payload_json=excluded.payload_json, source_digest=excluded.source_digest",
            (cost_key, book.book_id if book else None, table, 1 if book else 0, payload, digest),
        )
        imported += 1

    with wdb.tx():
        for row in info.get("usage_events") or []:
            insert_row("usage_events", row)
        if info.get("pricing"):
            insert_row("pricing", {"id": 1, "payload": info["pricing"]})
        for row in info.get("request_budget") or []:
            insert_row("request_budget", row)
    return {"imported": imported, "unattributed": unattributed}


def _import_receipts(wdb: Database, plan: inventory.Plan) -> Dict[str, Any]:
    imported = 0
    with wdb.tx():
        publication = legacy.read_publication(plan.workspace)
        for receipt in publication.get("receipts") or []:
            payload = receipt.get("payload")
            if not isinstance(payload, dict):
                continue
            book = _match_book(plan, payload.get("project"))
            account = payload.get("account")
            body = canonical_json(payload)
            digest = sha256_text(body)
            wdb.execute(
                "INSERT INTO publication_receipts(receipt_key, book_id, account, kind, payload_json, source_digest) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(receipt_key) DO UPDATE SET book_id=excluded.book_id, "
                "account=excluded.account, payload_json=excluded.payload_json, source_digest=excluded.source_digest",
                (
                    f"report:{receipt.get('name')}",
                    book.book_id if book else None,
                    str(account) if account else None,
                    "report",
                    body,
                    digest,
                ),
            )
            imported += 1
        manifest = legacy.try_read_json(plan.workspace / legacy.MANIFEST_RELATIVE) or {}
        books_doc = manifest.get("books") if isinstance(manifest, dict) else None
        if books_doc is None:
            books_doc = {}
        if not isinstance(books_doc, dict):
            # A corrupt or malicious manifest.json must not abort the whole
            # generation after other steps were journalled done: record the
            # shape problem and keep importing everything else.
            wdb.execute(
                "INSERT OR IGNORE INTO unresolved(code, path, detail) VALUES (?,?,?)",
                (
                    "manifest_books_not_object",
                    str(plan.workspace / legacy.MANIFEST_RELATIVE),
                    type(books_doc).__name__,
                ),
            )
            books_doc = {}
        for key, record in books_doc.items():
            body = canonical_json(record)
            digest = sha256_text(body)
            project = record.get("project") if isinstance(record, dict) else None
            book = _match_book(plan, project)
            wdb.execute(
                "INSERT INTO publication_receipts(receipt_key, book_id, account, kind, payload_json, source_digest) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(receipt_key) DO UPDATE SET book_id=excluded.book_id, "
                "payload_json=excluded.payload_json, source_digest=excluded.source_digest",
                (
                    f"manifest:{key}",
                    book.book_id if book else None,
                    (record.get("account") if isinstance(record, dict) else None),
                    "manifest",
                    body,
                    digest,
                ),
            )
            imported += 1
        for book in plan.books:
            receipts_path = book.path / ".webnovel" / "writer_receipts.json"
            doc = legacy.try_read_json(receipts_path)
            if not doc:
                continue
            body = canonical_json(doc)
            wdb.execute(
                "INSERT INTO publication_receipts(receipt_key, book_id, account, kind, payload_json, source_digest) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(receipt_key) DO UPDATE SET payload_json=excluded.payload_json, "
                "source_digest=excluded.source_digest",
                (f"writer_receipts:{book.book_id}", book.book_id, None, "writer_receipts", body, sha256_text(body)),
            )
            imported += 1
            binding = legacy.try_read_json(book.path / ".webnovel" / "platform_binding.json")
            if binding:
                bound = canonical_json(binding)
                wdb.execute(
                    "INSERT INTO publication_receipts(receipt_key, book_id, account, kind, payload_json, source_digest) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT(receipt_key) DO UPDATE SET payload_json=excluded.payload_json, "
                    "source_digest=excluded.source_digest",
                    (
                        f"platform_binding:{book.book_id}",
                        book.book_id,
                        str(binding.get("account") or "") or None,
                        "platform_binding",
                        bound,
                        sha256_text(bound),
                    ),
                )
                imported += 1
    return {"imported": imported}


def write_current(
    destination: Path,
    *,
    generation: str,
    migration_id: str,
    workspace_id: str,
    books: Sequence[Dict[str, str]],
    fence: str,
) -> Dict[str, Any]:
    validate_generation_id(generation)
    _generations, marker = generation_layout(destination)
    payload = {
        "schema": 1,
        "generation": generation,
        "workspaceId": workspace_id,
        "migrationId": migration_id,
        "fence": fence,
        "books": sorted(books, key=lambda row: row["bookId"]),
        "writtenAt": utc_stamp(),
    }
    atomic_write_json(marker, payload)
    return payload


def read_current(destination: Path) -> Optional[Dict[str, Any]]:
    _generations, marker = generation_layout(destination)
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _shadow_manifest(plan: inventory.Plan, generation: str, counts: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schema": 1,
        "kind": "shadow",
        "generation": generation,
        "workspaceId": plan.workspace_id,
        "sourceSignature": plan.source_signature,
        "fromFingerprint": str(plan.fingerprint),
        "books": counts,
    }


def _merge_unresolved(*groups: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    seen = set()
    for group in groups:
        for row in group:
            if not isinstance(row, dict):
                continue
            marker = (
                str(row.get("code") or ""),
                str(row.get("path") or ""),
                str(row.get("detail") or ""),
            )
            if marker in seen:
                continue
            seen.add(marker)
            merged.append({"code": marker[0], "path": marker[1], "detail": marker[2]})
    return merged


def _result_from_db(
    plan: inventory.Plan,
    gen_root: Path,
    migration_id: str,
    state: str,
    *,
    generation: str,
    unresolved: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    counts: Dict[str, Any] = {}
    db = Database(gen_root / "workspace.sqlite3")
    database_unresolved: List[Dict[str, Any]] = []
    try:
        for book in plan.books:
            book_db_path = gen_root / "books" / book.book_id / "book.sqlite3"
            if not book_db_path.is_file():
                counts[book.book_id] = {}
                continue
            bdb = Database(book_db_path)
            try:
                counts[book.book_id] = _book_counts(bdb)
            finally:
                bdb.close()
        try:
            database_unresolved = [
                {"code": str(row[0]), "path": str(row[1]), "detail": str(row[2])}
                for row in db.execute("SELECT code, path, detail FROM unresolved ORDER BY code, path, detail")
            ]
        except Exception:
            database_unresolved = []
    finally:
        db.close()
    manifest = _shadow_manifest(plan, generation, counts)
    digest = sha256_text(canonical_json(manifest))
    result = empty_result(
        fingerprint=str(plan.fingerprint), migration_id=migration_id, manifest_hash=digest
    )
    result["state"] = state
    rows = []
    for book in plan.books:
        row = plan.book_result(book)
        row.update({key: value for key, value in (counts.get(book.book_id) or {}).items() if isinstance(value, int)})
        rows.append(row)
    result["bookResults"] = rows
    result["unresolved"] = _merge_unresolved(plan.unresolved, database_unresolved, unresolved or [])
    result["excludedByReason"] = inventory.excluded_counts(plan)
    result["shadow"] = {
        "generation": generation,
        "path": str(gen_root),
        "workspaceDatabase": str(gen_root / "workspace.sqlite3"),
        "objects": sum(1 for _ in (gen_root / "objects").rglob("*") if _.is_file())
        if (gen_root / "objects").is_dir()
        else 0,
        "pointer": str(generation_layout(gen_root.parent.parent.parent)[1]),
    }
    return result


def run_shadow(
    workspace: os.PathLike[str] | str,
    destination: os.PathLike[str] | str,
    *,
    generation: str = "G1",
    allow_empty: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    workspace_path = ensure_absolute(workspace, label="--workspace")
    destination_path = ensure_absolute(destination, label="--destination")
    plan = inventory.build_plan(workspace_path)
    migration_id = stable_token(
        "migrate", plan.workspace_id, plan.fingerprint.shape_id, plan.source_signature, length=24
    )
    fence = stable_token("fence", migration_id, generation, plan.source_signature)
    blocking = [
        problem
        for problem in plan.hard_problems
        if not (allow_empty and problem.get("code") == "no_books")
    ]
    if not plan.books and not allow_empty:
        if not any(problem.get("code") == "no_books" for problem in blocking):
            blocking.append(
                {"code": "no_books", "path": str(plan.workspace), "detail": ""}
            )
    if allow_empty:
        plan.unresolved = [
            row for row in plan.unresolved if row.get("code") != "no_books"
        ]
    if blocking:
        result = empty_result(
            fingerprint=str(plan.fingerprint), migration_id=migration_id, manifest_hash=""
        )
        result["state"] = "failed"
        result["bookResults"] = [plan.book_result(book) for book in plan.books]
        result["unresolved"] = list(plan.unresolved) + blocking
        result["excludedByReason"] = inventory.excluded_counts(plan)
        result["shadow"] = {
            "generation": generation,
            "written": False,
            "pointer": str(generation_layout(destination_path)[1]),
        }
        return normalize_result(result), {"hardProblems": blocking, "written": False}
    backup._assert_destination(workspace_path, destination_path, plan.books)
    gen_root = generation_root(destination_path, generation)
    if destination_path.exists() and not destination_path.is_dir():
        raise DestinationInvalid("destination exists and is not a directory")
    destination_path.mkdir(parents=True, exist_ok=True)
    gen_root.mkdir(parents=True, exist_ok=True)
    (gen_root / "objects").mkdir(parents=True, exist_ok=True)
    (gen_root / "books").mkdir(parents=True, exist_ok=True)
    atomic_write_json(
        gen_root / "generation.json",
        {
            "generationId": generation,
            "createdUtc": utc_stamp(),
            "state": "preparing",
            "allowEmpty": allow_empty,
        },
    )

    migration_id = stable_token(
        "migrate", plan.workspace_id, plan.fingerprint.shape_id, plan.source_signature, length=24
    )
    fence = stable_token("fence", migration_id, generation, plan.source_signature)
    current = read_current(destination_path)
    if current and current.get("generation") == generation and current.get("migrationId") != migration_id:
        raise ShadowError("a different migration already owns the active generation")

    wdb = Database(gen_root / "workspace.sqlite3")
    try:
        existing = None
        if wdb.scalar("SELECT name FROM sqlite_master WHERE type='table' AND name='migration_meta'", default=None):
            existing = wdb.scalar("SELECT value FROM migration_meta WHERE key='migration_id'", default=None)
        if existing and existing != migration_id:
            raise ShadowError(
                "generation already contains a different migration; use a fresh destination",
                details={"existing": existing, "requested": migration_id},
            )
        wdb.migrate(WORKSPACE_SCHEMA, {1: WORKSPACE_SCHEMA_SQL})
        with wdb.tx():
            wdb.execute(
                "INSERT INTO migration_meta(key, value) VALUES ('migration_id', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (migration_id,),
            )
            wdb.execute(
                "INSERT INTO migration_meta(key, value) VALUES ('from_fingerprint', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(plan.fingerprint),),
            )
            wdb.execute(
                "INSERT INTO migration_meta(key, value) VALUES ('source_signature', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (plan.source_signature,),
            )
            wdb.execute(
                "INSERT INTO migration_meta(key, value) VALUES ('generation', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (generation,),
            )
            wdb.execute(
                "INSERT INTO migration_meta(key, value) VALUES ('state', 'running') ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            )
            for row in plan.unresolved:
                wdb.execute(
                    "INSERT OR IGNORE INTO unresolved(code, path, detail) VALUES (?,?,?)",
                    (str(row.get("code") or ""), str(row.get("path") or ""), str(row.get("detail") or "")),
                )
        _journal(wdb, migration_id, "prepare", "done", "schema")

        progress = _Progress(sum(1 for book in plan.books for _ in _book_import_total(book)))
        for book in plan.books:
            step = f"book:{book.book_id}"
            if not _step_done(wdb, migration_id, step):
                with wdb.tx():
                    _upsert_book(wdb, plan, book, migration_id)
                counts = _import_book(gen_root, plan, book, migration_id, progress)
                with wdb.tx():
                    _journal(wdb, migration_id, step, "done", f"chapters={counts.get('chapters', 0)}", counts)
                _interrupt("book_complete")
            else:
                # Still tick through the book's files so a resumed run past a
                # half-way checkpoint keeps the same boundary semantics.
                for _ in _book_import_total(book):
                    progress.tick()
        with wdb.tx():
            _journal(wdb, migration_id, "books", "done", f"books={len(plan.books)}")

        if not _step_done(wdb, migration_id, "scheduler"):
            detail = _import_scheduler(wdb, plan, migration_id)
            with wdb.tx():
                _journal(wdb, migration_id, "scheduler", "done", "jobs", detail)
        if not _step_done(wdb, migration_id, "accounts"):
            detail = _import_accounts(wdb, plan, gen_root)
            with wdb.tx():
                _journal(wdb, migration_id, "accounts", "done", "ciphertext-only", detail)
        if not _step_done(wdb, migration_id, "costs"):
            detail = _import_costs(wdb, plan)
            with wdb.tx():
                _journal(wdb, migration_id, "costs", "done", "rows", detail)
        if not _step_done(wdb, migration_id, "receipts"):
            detail = _import_receipts(wdb, plan)
            with wdb.tx():
                _journal(wdb, migration_id, "receipts", "done", "receipts", detail)

        if not _step_done(wdb, migration_id, "pointer"):
            fresh = inventory.build_plan(workspace_path)
            if fresh.source_signature != plan.source_signature:
                raise ShadowError(
                    "source changed before the generation pointer was written",
                    details={"expected": plan.source_signature, "actual": fresh.source_signature},
                )
            _interrupt("pointer_before")
            books = [
                {"bookId": book.book_id, "database": f"books/{book.book_id}/book.sqlite3"}
                for book in plan.books
            ]
            write_current(
                destination_path,
                generation=generation,
                migration_id=migration_id,
                workspace_id=plan.workspace_id,
                books=books,
                fence=fence,
            )
            with wdb.tx():
                _journal(wdb, migration_id, "pointer", "done", "current.json")
            _interrupt("pointer_after")
        with wdb.tx():
            wdb.execute(
                "INSERT INTO migration_meta(key, value) VALUES ('state', 'complete') ON CONFLICT(key) DO UPDATE SET value=excluded.value"
            )
        atomic_write_json(
            gen_root / "generation.json",
            {
                "generationId": generation,
                "createdUtc": utc_stamp(),
                "state": "shadow-complete",
                "allowEmpty": allow_empty,
            },
        )
    except MigrationInterrupted:
        try:
            with wdb.tx():
                wdb.execute(
                    "INSERT INTO migration_meta(key, value) VALUES ('state', 'interrupted') ON CONFLICT(key) DO UPDATE SET value=excluded.value"
                )
                _journal(wdb, migration_id, "state", "interrupted", "interrupted")
        except Exception:
            pass
        raise
    finally:
        wdb.close()

    result = _result_from_db(
        plan, gen_root, migration_id, "shadow-complete", generation=generation
    )
    shadow_manifest = _shadow_manifest(plan, generation, {
        row["bookId"]: {key: row[key] for key in ("chapters", "resources", "facts", "drafts", "annotations")}
        for row in result["bookResults"]
    })
    shadow_manifest["manifestHash"] = sha256_text(canonical_json(shadow_manifest))
    atomic_write_json(gen_root / "shadow-manifest.json", shadow_manifest)
    return normalize_result(result), {"shadow": result.get("shadow", {}), "manifest": shadow_manifest}


def _book_import_total(book: BookRecord) -> List[Tuple[Path, str, int, str]]:
    """Used only to size the deterministic half-way checkpoint."""
    chapters = legacy.iter_chapter_files(book.path)
    resources = list(_resource_paths(book.path))
    return [(path, rel, number, title) for path, rel, number, title in chapters] + [
        (path, rel, 0, kind) for path, rel, kind in resources
    ]
