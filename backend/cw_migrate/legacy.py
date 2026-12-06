"""Standalone, read-only parsers for legacy ChapterWhale data.

Nothing in this module imports the legacy application, executes one of its
initialisers, or writes to a source database.  Databases are opened with
``mode=ro`` (or ``immutable=1`` when no WAL sidecar exists, so that merely
inventorying a workspace cannot create a ``-shm`` file).  Callers receive
plain dictionaries that are safe to serialise.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import quote

MANAGER_RELATIVE = ("integration_data/manager.sqlite3", "manager.sqlite3")
COSTS_RELATIVE = "integration_data/costs.sqlite3"
SCHEDULER_RELATIVE = "integration_data/scheduler.json"
AI_CONFIG_RELATIVE = "integration_data/ai_config.json"
MANIFEST_RELATIVE = "integration_data/manifest.json"
NOTIFICATIONS_RELATIVE = "notifications.sqlite3"

WEBNOVEL_KNOWN = (
    "state.json",
    "story_plan.json",
    "story_plan_meta.json",
    "creative_brief.json",
    "shared_memory.json",
    "characters.json",
    "entities.json",
    "continuity_index.json",
    "writer_receipts.json",
    "platform_binding.json",
    "workbench.sqlite3",
)
WEBNOVEL_DIRS = ("browser", "publish", "recovery", "candidates", "samples", "review", "trash", "transactions")

CHAPTER_PATTERNS = (
    re.compile(r"^\s*第\s*0*(\d+)\s*[章回节]\s*(.*)$"),
    re.compile(r"^\s*chapter\s+0*(\d+)\b\s*(.*)$", re.IGNORECASE),
    re.compile(r"^\s*0*(\d{1,6})\s*[-_—–.、:：\s]\s*(.*)$"),
)

#: Known user-data folders inside a book.  The classifier is used for the
#: manifest and the shadow import, never to *exclude* an unknown file.
BOOK_KIND_DIRS = {
    "正文": "chapter",
    "大纲": "outline",
    "设定": "setting",
    "设定集": "setting_collection",
    ".webnovel": "webnovel",
    ".publication": "publication",
}

WORKSPACE_KIND_DIRS = {
    "integration_data": "integration",
    "accounts": "account",
    ".publication": "publication",
    ".webnovel": "webnovel",
    "notifications.sqlite3": "notification",
}

CREDENTIAL_NAME_MARKERS = (
    "secrets.dpapi",
    "secrets.key",
    "storage_state.json",
    "cookies.json",
    "cookie.json",
    "auth.json",
)


class LegacyReadError(Exception):
    """A legacy artefact exists but cannot be read safely."""

    def __init__(self, code: str, message: str, *, path: Optional[Path] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = path


@dataclass(frozen=True)
class FileRecord:
    path: Path
    rel: str
    kind: str
    is_symlink: bool
    target: str
    length: int
    mode: int


def is_sqlite_name(name: str) -> bool:
    lower = name.lower()
    return lower.endswith((".sqlite3", ".sqlite", ".db", ".db3"))


class SnapshotConnection(sqlite3.Connection):
    """A read-only connection backed by a private copy of a WAL database.

    SQLite must write reader marks into ``-shm`` when it opens a WAL database
    in place.  Inventory/backup/verify promise not to change a single source
    byte, so a WAL family is copied to a temporary directory first and the copy
    is opened instead.  Closing the connection removes the private copy.
    """

    _cw_tmpdir: Optional[str] = None

    def close(self) -> None:
        try:
            super().close()
        finally:
            temporary = self._cw_tmpdir
            self._cw_tmpdir = None
            if temporary:
                shutil.rmtree(temporary, ignore_errors=True)


def connect_ro(path: os.PathLike[str] | str) -> sqlite3.Connection:
    """Open a legacy database strictly read-only.

    Without a WAL sidecar ``immutable=1`` guarantees no file is created or
    touched.  With a WAL sidecar the database family is copied to a private
    temp directory first, so committed WAL rows remain visible without writing
    a reader mark into the author's ``-shm`` file.
    """
    database = Path(path)
    if not database.is_file():
        raise LegacyReadError("database_missing", f"database not found: {database}", path=database)
    wal = database.with_name(database.name + "-wal")
    try:
        if wal.exists():
            temporary = tempfile.mkdtemp(prefix="cw-ro-")
            try:
                copy = Path(temporary) / database.name
                shutil.copy2(database, copy)
                shutil.copy2(wal, Path(temporary) / (database.name + "-wal"))
                shm = database.with_name(database.name + "-shm")
                if shm.exists():
                    shutil.copy2(shm, Path(temporary) / (database.name + "-shm"))
                uri = f"file:{quote(copy.as_posix(), safe='/:')}?mode=ro"
                conn = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None, factory=SnapshotConnection)
                conn._cw_tmpdir = temporary
            except BaseException:
                shutil.rmtree(temporary, ignore_errors=True)
                raise
        else:
            uri = f"file:{quote(database.as_posix(), safe='/:')}?mode=ro&immutable=1"
            conn = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
    except sqlite3.Error as exc:
        raise LegacyReadError("database_unreadable", str(exc), path=database) from exc
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA busy_timeout=5000")
    except sqlite3.Error as exc:
        conn.close()
        raise LegacyReadError("database_unreadable", str(exc), path=database) from exc
    return conn


def table_names(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [str(row[0]) for row in rows]


def table_columns(conn: sqlite3.Connection, table: str) -> List[str]:
    return [str(row[1]) for row in conn.execute(f'PRAGMA table_info("{table}")')]


def schema_snapshot(conn: sqlite3.Connection) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {}
    for table in table_names(conn):
        result[table] = table_columns(conn, table)
    return result


def table_counts(conn: sqlite3.Connection) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for table in table_names(conn):
        counts[table] = int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    return counts


def integrity(conn: sqlite3.Connection) -> Dict[str, Any]:
    try:
        result = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
    except sqlite3.Error as exc:
        return {"integrity": "error", "error": str(exc), "foreignKeyViolations": None}
    try:
        foreign = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    except sqlite3.Error:
        foreign = None
    return {"integrity": result, "foreignKeyViolations": foreign}


def user_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)


def read_json(path: os.PathLike[str] | str) -> Dict[str, Any]:
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise LegacyReadError("json_unreadable", str(exc), path=target) from exc
    text = raw.decode("utf-8-sig", errors="strict") if raw.startswith(b"\xef\xbb\xbf") else raw.decode("utf-8", errors="strict")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LegacyReadError("json_invalid", str(exc), path=target) from exc
    if not isinstance(data, dict):
        raise LegacyReadError("json_not_object", "top level is not an object", path=target)
    return data


def try_read_json(path: os.PathLike[str] | str) -> Optional[Dict[str, Any]]:
    try:
        return read_json(path)
    except (LegacyReadError, OSError):
        return None


def manager_path(workspace: os.PathLike[str] | str) -> Optional[Path]:
    root = Path(workspace)
    for rel in MANAGER_RELATIVE:
        candidate = root / rel
        if candidate.is_file():
            return candidate
    return None


def read_manager(workspace: os.PathLike[str] | str) -> Dict[str, Any]:
    """Read projects/operations/settings without creating anything."""
    path = manager_path(workspace)
    if path is None:
        return {"present": False, "path": None, "schema": {}, "projects": [], "operations": [], "settings": {}}
    conn = connect_ro(path)
    try:
        schema = schema_snapshot(conn)
        result: Dict[str, Any] = {
            "present": True,
            "path": str(path),
            "schema": schema,
            "tables": table_names(conn),
            "indexes": [
                str(row[0])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ],
        }
        if "projects" in schema and {"id", "path"}.issubset(schema["projects"]):
            result["projects"] = [
                dict(row) for row in conn.execute("SELECT id, path FROM projects ORDER BY rowid")
            ]
        else:
            result["projects"] = []
        if "operations" in schema:
            result["operations"] = [
                dict(row) for row in conn.execute("SELECT id, payload FROM operations ORDER BY rowid")
            ]
        if "settings" in schema:
            result["settings"] = {
                str(row[0]): str(row[1])
                for row in conn.execute("SELECT key, payload FROM settings ORDER BY key")
            }
        else:
            result["settings"] = {}
        result["counts"] = table_counts(conn)
        return result
    finally:
        conn.close()


def read_workbench(path: os.PathLike[str] | str) -> Dict[str, Any]:
    """Read a 0.8 ``.webnovel/workbench.sqlite3`` (version from data, not a tag)."""
    database = Path(path)
    conn = connect_ro(database)
    try:
        schema = schema_snapshot(conn)
        result: Dict[str, Any] = {
            "present": True,
            "path": str(database),
            "user_version": user_version(conn),
            "schema": schema,
            "tables": sorted(schema),
            "counts": table_counts(conn),
            "meta": {},
            "drafts": [],
            "annotations": [],
        }
        if "workbench_meta" in schema:
            result["meta"] = {
                str(row[0]): str(row[1])
                for row in conn.execute("SELECT key, value FROM workbench_meta ORDER BY key")
            }
        columns = schema.get("chapter_drafts", [])
        if columns:
            selected = [
                name
                for name in (
                    "draft_id",
                    "chapter_uid",
                    "chapter_number",
                    "draft_epoch",
                    "draft_revision",
                    "base_version_id",
                    "base_content_sha256",
                    "title",
                    "content",
                    "dirty",
                    "updated_at",
                )
                if name in columns
            ]
            result["drafts"] = [
                dict(row) for row in conn.execute(f'SELECT {", ".join(selected)} FROM chapter_drafts ORDER BY rowid')
            ]
        columns = schema.get("annotations", [])
        if columns:
            selected = [
                name
                for name in (
                    "id",
                    "chapter_id",
                    "chapter_uid",
                    "scope",
                    "anchor_json",
                    "instruction",
                    "status",
                    "annotation_revision",
                    "created_at",
                    "updated_at",
                )
                if name in columns
            ]
            result["annotations"] = [
                dict(row) for row in conn.execute(f'SELECT {", ".join(selected)} FROM annotations ORDER BY rowid')
            ]
        return result
    finally:
        conn.close()


def read_scheduler(workspace: os.PathLike[str] | str) -> Dict[str, Any]:
    path = Path(workspace) / SCHEDULER_RELATIVE
    if not path.is_file():
        return {"present": False, "path": None, "version": None, "jobs": {}, "settings": {}}
    doc = try_read_json(path)
    if doc is None:
        return {"present": True, "path": str(path), "version": None, "jobs": {}, "settings": {}, "invalid": True}
    jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    settings = doc.get("settings") if isinstance(doc.get("settings"), dict) else {}
    return {
        "present": True,
        "path": str(path),
        "version": doc.get("version"),
        "revision": doc.get("revision"),
        "updated_at": doc.get("updated_at"),
        "jobs": jobs,
        "settings": settings,
        "raw": doc,
    }


def read_webnovel(book_root: os.PathLike[str] | str) -> Dict[str, Any]:
    root = Path(book_root) / ".webnovel"
    result: Dict[str, Any] = {
        "present": root.is_dir(),
        "root": str(root),
        "files": {},
        "invalid": [],
    }
    if not root.is_dir():
        return result
    for name in WEBNOVEL_KNOWN:
        path = root / name
        if not path.is_file():
            continue
        if name.endswith(".json"):
            try:
                result["files"][name] = read_json(path)
            except LegacyReadError as exc:
                result["invalid"].append({"name": name, "code": exc.code, "detail": exc.message})
        else:
            result["files"][name] = {"_binary": True, "length": path.stat().st_size}
    extra = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        if entry.name in WEBNOVEL_KNOWN or entry.name in WEBNOVEL_DIRS:
            continue
        if entry.is_file() and not entry.is_symlink():
            extra.append(entry.name)
    result["extraFiles"] = extra
    return result


def parse_chapter_name(name: str) -> Optional[Tuple[int, str]]:
    stem = Path(name).stem.strip()
    for pattern in CHAPTER_PATTERNS:
        match = pattern.search(stem)
        if match:
            return int(match.group(1)), (match.group(2) or "").strip(" -—–_：:　")
    return None


def chapter_title(raw: bytes, chapter_number: int) -> str:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        stripped = re.sub(r"^#{1,6}\s*", "", stripped).strip()
        parsed = parse_chapter_name(stripped)
        if parsed and parsed[0] == chapter_number:
            return parsed[1]
        break
    return ""


def text_shape(raw: bytes) -> Dict[str, Any]:
    bom = raw.startswith(b"\xef\xbb\xbf")
    crlf = b"\r\n" in raw
    cr_only = (not crlf) and (b"\r" in raw)
    return {"bom": bom, "crlf": crlf, "cr_only": cr_only, "length": len(raw)}


def classify_book_file(rel: str) -> str:
    parts = Path(rel).parts
    if not parts:
        return "unknown"
    head = parts[0]
    if head in BOOK_KIND_DIRS:
        kind = BOOK_KIND_DIRS[head]
        if head == "正文" and Path(rel).suffix.lower() == ".md":
            return "chapter"
        if head == "正文":
            return "chapter_other"
        return kind
    if head == "设定" and len(parts) == 1:
        return "setting"
    name = Path(rel).name.lower()
    if is_sqlite_name(name):
        return "db"
    return "unknown"


def classify_workspace_file(rel: str) -> str:
    parts = Path(rel).parts
    if not parts:
        return "unknown"
    head = parts[0]
    if head in WORKSPACE_KIND_DIRS:
        return WORKSPACE_KIND_DIRS[head]
    if is_sqlite_name(parts[-1]):
        return "db"
    return "unknown"


def is_credential_path(rel: str) -> bool:
    """Credential-bearing material that must be encrypted in a backup."""
    lower = rel.replace("\\", "/").lower()
    parts = lower.split("/")
    if "accounts" in parts:
        return True
    if ".webnovel/browser/" in lower or lower.endswith(".webnovel/browser"):
        return True
    name = parts[-1] if parts else lower
    if any(marker in name for marker in CREDENTIAL_NAME_MARKERS):
        return True
    if name == "ai_config.json" and ("integration_data/" in lower or lower == "ai_config.json"):
        return True
    return False


def walk_files(root: os.PathLike[str] | str) -> Iterator[FileRecord]:
    """Yield every regular file and every symlink, never following links."""
    base = Path(root)
    if not base.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(dirpath)
        dirnames.sort(key=str.casefold)
        keep: List[str] = []
        for name in dirnames:
            path = current / name
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISLNK(info.st_mode):
                rel = path.relative_to(base).as_posix()
                try:
                    target = os.readlink(path)
                except OSError:
                    target = ""
                yield FileRecord(
                    path=path,
                    rel=rel,
                    kind="symlink",
                    is_symlink=True,
                    target=target,
                    length=0,
                    mode=0,
                )
                continue
            keep.append(name)
        dirnames[:] = keep
        for name in sorted(filenames, key=str.casefold):
            path = current / name
            try:
                info = path.lstat()
            except OSError:
                continue
            rel = path.relative_to(base).as_posix()
            if stat.S_ISLNK(info.st_mode):
                try:
                    target = os.readlink(path)
                except OSError:
                    target = ""
                yield FileRecord(path, rel, "symlink", True, target, 0, 0)
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            yield FileRecord(
                path=path,
                rel=rel,
                kind="file",
                is_symlink=False,
                target="",
                length=info.st_size,
                mode=stat.S_IMODE(info.st_mode),
            )


def read_costs(path: os.PathLike[str] | str) -> Dict[str, Any]:
    database = Path(path)
    conn = connect_ro(database)
    try:
        schema = schema_snapshot(conn)
        result: Dict[str, Any] = {
            "present": True,
            "path": str(database),
            "schema": schema,
            "counts": table_counts(conn),
            "usage_events": [],
            "pricing": None,
            "request_budget": [],
        }
        if "usage_events" in schema:
            columns = schema["usage_events"]
            selected = [
                name
                for name in (
                    "id",
                    "created_at",
                    "project",
                    "chapter",
                    "stage",
                    "model",
                    "payload",
                )
                if name in columns
            ]
            result["usage_events"] = [
                dict(row)
                for row in conn.execute(f'SELECT {", ".join(selected)} FROM usage_events ORDER BY rowid')
            ]
        if "pricing" in schema:
            row = conn.execute("SELECT payload FROM pricing WHERE id=1").fetchone()
            result["pricing"] = row[0] if row else None
        if "request_budget" in schema:
            columns = schema["request_budget"]
            selected = [
                name
                for name in (
                    "id",
                    "created_at",
                    "project",
                    "chapter",
                    "stage",
                    "day",
                    "state",
                    "tokens",
                    "cost_cny",
                    "unknown_cost",
                    "operation",
                )
                if name in columns
            ]
            result["request_budget"] = [
                dict(row)
                for row in conn.execute(f'SELECT {", ".join(selected)} FROM request_budget ORDER BY rowid')
            ]
        return result
    finally:
        conn.close()


def read_accounts(workspace: os.PathLike[str] | str) -> Dict[str, Any]:
    """List account files by hash only.  Ciphertext is never parsed."""
    root = Path(workspace) / "accounts"
    result: Dict[str, Any] = {"present": root.is_dir(), "root": str(root), "accounts": []}
    if not root.is_dir():
        return result
    for directory in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.casefold()):
        state = directory / "state.json"
        entry: Dict[str, Any] = {
            "accountId": directory.name,
            "statePath": str(state),
            "exists": state.is_file(),
        }
        if state.is_file():
            data = state.read_bytes()
            entry["length"] = len(data)
            entry["sha256"] = _sha256(data)
            entry["looksLikeJson"] = data.lstrip()[:1] == b"{"
        result["accounts"].append(entry)
    return result


def read_publication(workspace: os.PathLike[str] | str) -> Dict[str, Any]:
    root = Path(workspace) / ".publication"
    result: Dict[str, Any] = {"present": root.is_dir(), "root": str(root), "receipts": [], "queue": None}
    if not root.is_dir():
        return result
    reports = root / "reports"
    if reports.is_dir():
        for path in sorted(reports.glob("*.json"), key=lambda p: p.name.casefold()):
            doc = try_read_json(path)
            result["receipts"].append({"path": str(path), "name": path.name, "payload": doc, "valid": doc is not None})
    for name in ("queue.json", "queue-state.json", "latest.json"):
        candidate = root / name
        if candidate.is_file():
            result["queue"] = {"path": str(candidate), "payload": try_read_json(candidate)}
            break
    return result


def _sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def db_file_family(path: Path) -> List[Path]:
    """Return the database plus any present ``-wal``/``-shm``/``-journal`` files."""
    family = [path]
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.is_file():
            family.append(sidecar)
    return family


def summarize_sqlite(path: os.PathLike[str] | str) -> Dict[str, Any]:
    """Read-only semantic summary used by inventory and verification."""
    database = Path(path)
    try:
        conn = connect_ro(database)
    except LegacyReadError as exc:
        return {"ok": False, "code": exc.code, "error": exc.message}
    try:
        return {
            "ok": True,
            "userVersion": user_version(conn),
            "tables": table_names(conn),
            "counts": table_counts(conn),
            **integrity(conn),
        }
    except sqlite3.Error as exc:
        return {"ok": False, "code": "sqlite_unreadable", "error": str(exc)}
    finally:
        conn.close()


def safe_relpath(rel: str) -> str:
    normalized = rel.replace("\\", "/").strip("/")
    if not normalized or normalized.startswith("../") or "/../" in normalized or normalized == "..":
        raise LegacyReadError("unsafe_relative_path", f"unsafe relative path: {rel!r}")
    if any(part in ("", ".", "..") for part in normalized.split("/")):
        raise LegacyReadError("unsafe_relative_path", f"unsafe relative path: {rel!r}")
    return normalized


def iter_chapter_files(book_root: os.PathLike[str] | str) -> List[Tuple[Path, str, int, str]]:
    """Return chapters as ``(path, rel, number, title_from_name)`` sorted by number."""
    root = Path(book_root) / "正文"
    if not root.is_dir():
        return []
    found: List[Tuple[Path, str, int, str]] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return []
    for path in entries:
        if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".md":
            continue
        parsed = parse_chapter_name(path.name)
        if not parsed:
            continue
        found.append((path, f"正文/{path.name}", parsed[0], parsed[1]))
    found.sort(key=lambda item: (item[2], item[0].name.casefold()))
    return found
