"""引用计数 GC、五态资源账本与诊断包（v0.9.5 四期）。

GC 只删“无引用且已过保留期”的历史快照，绝不碰当前版本、草稿、批注证据、
回收站和作者设定。诊断包默认剥离正文与大纲，只保留哈希、计数和健康结论。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from integration import chapter_versions as versions
from integration import lock_manager, transaction_journal
from integration import workbench_db as wb

# 审计 C3-06：snapshots / revision_previews 不再整目录永久保护。
# - snapshots：只保护仍被 annotations/preview_index 引用的基线；无法解析
#   引用时 fail-closed 整目录保护。
# - revision_previews：pending（待作者裁决）或损坏的预览永久保护，已决/过期
#   的候选才进入 GC 候选集。
_PREVIEW_DIRS = ("previews", "preview-cache", "history")
_EVIDENCE_DIRS = ("snapshots", "revision_previews")
_KEEP_NAMES = {"manifest.json", "index.json", "receipts.json", "writer_receipts.json"}
_QUALITY_HISTORY_KEEP = 20
_RETENTION_KEEP = {"drafts_history": 20, "context_manifests": 5}
_SECRET_KEYS = {"api_key", "apikey", "token", "secret", "password", "authorization",
                "content", "body", "outline", "master_outline", "card_md", "text"}


class MaintenanceError(RuntimeError):
    def __init__(self, code: str, *, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _referenced_snapshot_ids(project) -> Tuple[Set[str], bool]:
    """Snapshot ids still referenced by annotations / previews.

    Returns ``(ids, unknown)``.  ``unknown`` means at least one anchor could not
    be parsed or the database could not be read; the caller must then protect
    every snapshot rather than risk deleting evidence (audit C3-06).
    """
    ids: Set[str] = set()
    if not wb.db_path(project).exists():
        return ids, False
    try:
        with wb.connect(project, readonly=True) as db:
            for row in db.execute("SELECT anchor_json FROM annotations "
                                  "WHERE anchor_json IS NOT NULL AND anchor_json!=''"):
                try:
                    anchor = json.loads(row[0] or "{}")
                except ValueError:
                    return ids, True
                if not isinstance(anchor, dict):
                    return ids, True
                digest = anchor.get("base_snapshot_id")
                if digest:
                    ids.add(str(digest))
            for row in db.execute("SELECT base_snapshot_id FROM preview_index "
                                  "WHERE base_snapshot_id IS NOT NULL AND base_snapshot_id!=''"):
                ids.add(str(row[0]))
    except sqlite3.Error:
        return ids, True
    return ids, False


def _protected_paths(project) -> Tuple[Set[str], bool, bool]:
    protected: Set[str] = set()
    mapping = versions.chapter_map(project)
    for path in mapping.values():
        protected.add(str(Path(path).resolve()))
    meta_dir = Path(project) / ".webnovel"
    for name in ("chapter_versions", "drafts", "trash"):
        folder = meta_dir / name
        if folder.is_dir():
            for path in folder.rglob("*"):
                if path.is_file():
                    protected.add(str(path.resolve()))
    referenced, unknown_refs = _referenced_snapshot_ids(project)
    for digest in referenced:
        protected.add(str((meta_dir / "snapshots" / f"{digest}.txt").resolve()))
    if not wb.db_path(project).exists():
        return protected, unknown_refs, False
    try:
        with wb.connect(project, readonly=True) as db:
            for row in db.execute("SELECT path, ref_count, protected FROM artifact_refs"):
                if row[0] and (int(row[1] or 0) > 0 or int(row[2] or 0)):
                    protected.add(str((Path(project) / row[0]).resolve()))
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return protected, unknown_refs, True
    return protected, unknown_refs, False


def _candidate_files(project) -> List[Path]:
    root = Path(project) / ".webnovel"
    result = []
    for name in _PREVIEW_DIRS + _EVIDENCE_DIRS:
        folder = root / name
        try:
            transaction_journal.assert_within(project, folder.absolute())
        except (OSError, transaction_journal.UnsafePath):
            continue
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            if path.is_file() and path.name not in _KEEP_NAMES and not path.is_symlink():
                try:
                    transaction_journal.assert_within(project, path.absolute())
                except (OSError, transaction_journal.UnsafePath):
                    continue
                result.append(path)
    return sorted(result)


def _revision_preview_open(path: Path) -> bool:
    """Pending (or unreadable) revision previews are author evidence."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if not isinstance(data, dict):
        return True
    return str(data.get("state") or "pending") == "pending"


def _prune_quality_reviews(db: sqlite3.Connection) -> int:
    from integration.quality import MAX_AUTO_REVIEWS

    # Local diagnostics cannot expire binding evidence or reset the auto-review quota.
    db.execute(
        """WITH recent AS (
            SELECT id, ROW_NUMBER() OVER (PARTITION BY chapter_id ORDER BY id DESC) AS position
            FROM quality_reviews
        ), evidence AS (
            SELECT id, ROW_NUMBER() OVER (
                PARTITION BY chapter_id, version_id, evidence_sha256 ORDER BY id DESC
            ) AS position
            FROM quality_reviews
            WHERE TRIM(reviewer) NOT IN ('', 'A-local')
                AND (evidence_sha256 IS NULL OR evidence_sha256 != '')
        ), auto_reviews AS (
            SELECT id, ROW_NUMBER() OVER (
                PARTITION BY chapter_id, version_id ORDER BY id DESC
            ) AS position
            FROM quality_reviews WHERE reviewer NOT IN ('author', 'A-local')
        )
        DELETE FROM quality_reviews
        WHERE id NOT IN (
            SELECT id FROM recent WHERE position <= ?
            UNION ALL SELECT id FROM evidence WHERE position = 1
            UNION ALL SELECT id FROM auto_reviews WHERE position <= ?
        )""",
        (_QUALITY_HISTORY_KEEP, MAX_AUTO_REVIEWS),
    )
    return int(db.execute("SELECT changes()").fetchone()[0])


def _apply_db_retention(project, now: float) -> Dict[str, int]:
    """Bounded DB retention; GC previously only removed files (audit C3-25)."""
    if not wb.db_path(project).exists():
        return {}
    removed: Dict[str, int] = {}
    try:
        with wb.write_tx(project) as db:
            cutoff = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 30 * 86400))
            cur = db.execute("DELETE FROM task_events WHERE datetime(created_at) < datetime(?)",
                             (cutoff,))
            removed["task_events"] = int(cur.rowcount or 0)
            now_stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
            cur = db.execute("DELETE FROM idempotency_keys WHERE datetime(expires_at) < datetime(?)",
                             (now_stamp,))
            removed["idempotency_keys"] = int(cur.rowcount or 0)
            removed["quality_reviews"] = _prune_quality_reviews(db)
            for table, keep in _RETENTION_KEEP.items():
                cur = db.execute(
                    f"DELETE FROM {table} WHERE id NOT IN (SELECT id FROM "
                    f"(SELECT id, ROW_NUMBER() OVER (PARTITION BY chapter_id ORDER BY id DESC) rn "
                    f"FROM {table}) WHERE rn <= ?)", (int(keep),))
                removed[table] = int(cur.rowcount or 0)
    except sqlite3.Error:
        return {}
    return removed


def collect_garbage(project, *, dry_run: bool = True, min_age_seconds: int = 7 * 86400) -> Dict[str, Any]:
    # 审计 C-04：诊断域锁先于 SQLite 事务，GC 与导出不会交错删/读。
    # 审计 C3-05：锁文件现在位于管理器数据目录/系统临时目录，dry-run 不会
    # 在只读书的项目目录里 mkdir/open 失败，也不留下永久 L8 文件。
    with lock_manager.hold(project, "diagnostics", "diagnostics", timeout=10.0):
        protected, protect_evidence, protect_artifacts = _protected_paths(project)
        root = Path(project) / ".webnovel"
        cutoff = time.time() - max(0, int(min_age_seconds))
        removed, kept, freed = [], [], 0
        for path in _candidate_files(project):
            resolved = str(path.resolve())
            kind = path.relative_to(root).parts[0]
            if protect_artifacts or resolved in protected:
                kept.append(resolved)
                continue
            if protect_evidence and kind in _EVIDENCE_DIRS:
                kept.append(resolved)
                continue
            if kind == "revision_previews" and _revision_preview_open(path):
                kept.append(resolved)
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_mtime > cutoff:
                kept.append(resolved)
                continue
            removed.append(resolved)
            freed += stat.st_size
            if not dry_run:
                try:
                    path.unlink()
                except OSError:
                    removed.pop()
                    freed -= stat.st_size
        retention = {} if dry_run or protect_artifacts else _apply_db_retention(project, time.time())
        return {"status": "dry_run" if dry_run else "collected", "dry_run": bool(dry_run),
                "removed": removed, "kept": len(kept), "bytes": freed,
                "count": len(removed), "db_retention": retention}


def register_artifact(project, path, *, kind: str = "history", ref_count: int = 0,
                      protected: bool = False) -> Dict[str, Any]:
    wb.initialize(project)
    root = Path(project).resolve()
    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = root / file_path
    try:
        if file_path.is_symlink():
            raise MaintenanceError("unsafe_artifact_path")
        resolved = file_path.resolve()
        rel = resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise MaintenanceError("unsafe_artifact_path") from exc
    if not resolved.is_file():
        raise MaintenanceError("artifact_missing")
    artifact_id = wb.new_id("art")
    with wb.write_tx(project) as db:
        db.execute("INSERT OR REPLACE INTO artifact_refs(artifact_id, path, kind, ref_count, bytes, "
                   "protected, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                   (artifact_id, str(rel), kind, int(ref_count),
                    resolved.stat().st_size, 1 if protected else 0, _now(), _now()))
    return {"artifact_id": artifact_id, "path": str(resolved), "bytes": resolved.stat().st_size}


def resource_ledger(project, costs_db=None) -> Dict[str, Any]:
    states = {state: {"count": 0, "tokens": 0, "cost_cny": 0.0}
              for state in ("reserved", "dispatched", "settled", "unknown_charge", "released")}
    # 审计 C-30：只读账本不得为未初始化的项目创建 workbench.sqlite3。
    if not wb.db_path(project).exists():
        return {"states": states, "tasks": {}, "artifacts": {"count": 0, "bytes": 0},
                "total_tokens": 0, "total_cost_cny": 0.0}
    budget_db = Path(costs_db) if costs_db is not None and Path(costs_db).is_file() else None
    if budget_db is None:
        candidate = wb.db_path(project)
        probe = None
        try:
            probe = sqlite3.connect(candidate.resolve(strict=False).as_uri() + "?mode=ro", uri=True)
            if probe.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='request_budget'").fetchone():
                budget_db = candidate
        except sqlite3.Error:
            budget_db = None
        finally:
            if probe is not None:
                probe.close()
    if budget_db is not None:
        db = None
        try:
            db = sqlite3.connect(budget_db.resolve(strict=False).as_uri() + "?mode=ro", uri=True)
            for row in db.execute("SELECT state, COUNT(*), COALESCE(SUM(tokens),0), "
                                  "COALESCE(SUM(cost_cny),0) FROM request_budget GROUP BY state"):
                state = str(row[0])
                if state in states:
                    states[state] = {"count": int(row[1]), "tokens": int(row[2]),
                                     "cost_cny": round(float(row[3]), 4)}
        except sqlite3.Error:
            pass
        finally:
            if db is not None:
                db.close()
    tasks = {}
    try:
        with wb.connect(project, readonly=True) as db:
            for row in db.execute("SELECT state, COUNT(*) FROM task_queue GROUP BY state"):
                tasks[str(row[0])] = int(row[1])
    except sqlite3.Error:
        pass
    artifacts = {"count": 0, "bytes": 0}
    try:
        with wb.connect(project, readonly=True) as db:
            row = db.execute("SELECT COUNT(*), COALESCE(SUM(bytes),0) FROM artifact_refs").fetchone()
            artifacts = {"count": int(row[0]), "bytes": int(row[1])}
    except sqlite3.Error:
        pass
    return {"states": states, "tasks": tasks, "artifacts": artifacts,
            "total_tokens": sum(item["tokens"] for item in states.values()),
            "total_cost_cny": round(sum(item["cost_cny"] for item in states.values()), 4)}


# ------------------------------------------------------------ schema 自愈

_SCHEMA_DEFINITIONS: Optional[Dict[str, Dict[str, str]]] = None
_SCHEMA_CACHE: Dict[str, Any] = {}


def _split_top_level(text: str) -> List[str]:
    parts: List[str] = []
    current: List[str] = []
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts


def _schema_definitions() -> Dict[str, Dict[str, str]]:
    """``{table: {column: definition}}`` parsed from ``workbench_db.SCHEMA``.

    审计 C3-03：DDL 只在 ``workbench_db.SCHEMA`` 维护一份；维护层从同一来源
    派生期望的表/列清单，避免自愈清单再次漂移（旧实现只检查 9 张表）。
    """
    global _SCHEMA_DEFINITIONS
    if _SCHEMA_DEFINITIONS is not None:
        return _SCHEMA_DEFINITIONS
    definitions: Dict[str, Dict[str, str]] = {}
    for statement in str(wb.SCHEMA).split(";"):
        statement = statement.strip()
        match = re.match(
            r"(?is)^CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)$",
            statement)
        if not match:
            continue
        table, body = match.group(1), match.group(2)
        columns: Dict[str, str] = {}
        for part in _split_top_level(body):
            part = part.strip()
            if not part:
                continue
            name = part.split(None, 1)[0].strip('"`[]')
            if re.match(r"(?i)^(PRIMARY|UNIQUE|FOREIGN|CHECK|CONSTRAINT)\b", part):
                continue
            columns[name] = part
        if columns:
            definitions[table] = columns
    _SCHEMA_DEFINITIONS = definitions
    return definitions


def _required_tables() -> Set[str]:
    # search_fts 是虚拟表，出现在 sqlite_master(type='table')，但不来自
    # CREATE TABLE 语句；FTS5 的影子表由 SQLite 自行维护。
    return set(_schema_definitions()) | {"search_fts"}


def _schema_primary_keys() -> Dict[str, List[str]]:
    """Expected primary-key column order parsed from ``workbench_db.SCHEMA``."""
    keys: Dict[str, List[str]] = {}
    for statement in str(wb.SCHEMA).split(";"):
        statement = statement.strip()
        match = re.match(
            r"(?is)^CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)$",
            statement)
        if not match:
            continue
        table, body = match.group(1), match.group(2)
        primary: List[str] = []
        for part in _split_top_level(body):
            part = part.strip()
            if not part:
                continue
            table_key = re.match(r"(?is)^PRIMARY\s+KEY\s*\((.*)\)\s*$", part)
            if table_key:
                primary = [item.strip().strip('"`[]')
                           for item in table_key.group(1).split(",") if item.strip()]
                break
            if re.search(r"(?i)\bPRIMARY\s+KEY\b", part):
                primary = [part.split(None, 1)[0].strip('"`[]')]
        if primary:
            keys[table] = primary
    return keys


def _schema_create_statements() -> Dict[str, str]:
    """``{table: CREATE TABLE statement}`` for constraint-preserving rebuilds."""
    statements: Dict[str, str] = {}
    for statement in (part.strip() for part in str(wb.SCHEMA).split(";") if part.strip()):
        match = re.match(
            r"(?is)^CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(",
            statement)
        if match:
            statements[match.group(1)] = statement
    return statements


def _inspect_schema(db: sqlite3.Connection) -> Dict[str, Any]:
    tables = {str(row[0]) for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    definitions = _schema_definitions()
    expected_keys = _schema_primary_keys()
    missing_tables = sorted(name for name in _required_tables() if name not in tables)
    missing_columns: Dict[str, List[str]] = {}
    constraint_mismatches: Dict[str, Dict[str, List[str]]] = {}
    for table, columns in definitions.items():
        if table not in tables:
            continue
        info = [dict(row) for row in db.execute(f"PRAGMA table_info({table})")]
        actual = {str(row["name"]) for row in info}
        missing = [name for name in columns if name not in actual]
        if missing:
            missing_columns[table] = missing
        if table in expected_keys:
            ordered = sorted((row for row in info if int(row.get("pk") or 0) > 0),
                             key=lambda row: int(row["pk"]))
            found = [str(row["name"]) for row in ordered]
            expected = expected_keys[table]
            if found != expected:
                # 审计 C4-03：列名齐全但缺主键/主键顺序不同的表不能报 current，
                # 否则 schema 修复后仍可写重复 scope/事实。
                constraint_mismatches[table] = {"expected": expected, "actual": found}
    try:
        row = db.execute("SELECT value FROM workbench_meta WHERE key='schema_version'").fetchone()
        version = str(row[0]) if row else None
    except sqlite3.Error:
        version = None
    current = (not missing_tables and not missing_columns and not constraint_mismatches
               and version is not None and version == str(wb.SCHEMA_VERSION))
    return {"current": current, "version": version,
            "missing_tables": missing_tables, "missing_columns": missing_columns,
            "constraint_mismatches": constraint_mismatches}


def schema_report(project) -> Dict[str, Any]:
    """Read-only schema drift report; never creates the database (audit C3-04)."""
    path = wb.db_path(project)
    base = {"current": False, "exists": path.is_file(), "version": None,
            "missing_tables": [], "missing_columns": {}, "constraint_mismatches": {}}
    if not base["exists"]:
        return base
    key = str(path.resolve())
    try:
        info = path.stat()
        file_state = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
        with wb.connect(project, readonly=True) as db:
            stamp = int(db.execute("PRAGMA schema_version").fetchone()[0])
            try:
                meta_row = db.execute("SELECT value FROM workbench_meta WHERE key='schema_version'").fetchone()
                meta_version = str(meta_row[0]) if meta_row else None
            except sqlite3.Error:
                meta_version = None
            cache_key = (file_state, stamp, meta_version)
            cached = _SCHEMA_CACHE.get(key)
            if cached is not None and cached[0] == cache_key:
                return {**base, **dict(cached[1])}
            report = _inspect_schema(db)
    except (OSError, sqlite3.Error) as exc:
        return {**base, "error": str(exc)}
    _SCHEMA_CACHE[key] = (cache_key, report)
    return {**base, **report}


def _addable_column(definition: str) -> str:
    """Turn one CREATE TABLE column definition into a legal ADD COLUMN clause."""
    text = re.sub(r"(?i)\b(PRIMARY\s+KEY|AUTOINCREMENT|UNIQUE)\b", " ", definition)
    text = re.sub(r"\s+", " ", text).strip().rstrip(",")
    if re.search(r"(?i)\bNOT\s+NULL\b", text) and not re.search(r"(?i)\bDEFAULT\b", text):
        # SQLite refuses NOT NULL without a default on a non-empty table.
        affinity = "0" if re.search(r"(?i)\b(INT|REAL|NUMERIC)\b", text) else "''"
        text = f"{text} DEFAULT {affinity}"
    return text


def ensure_schema(project, *, create: bool = False) -> Dict[str, Any]:
    """Recreate missing tables/columns from ``SCHEMA``; idempotent.

    审计 C3-03：``workbench_db.initialize`` 的存量检查过窄，部分恢复的旧库
    永远停留在缺表/缺列状态并把功能变成 500。读取路径（``create=False``）
    绝不创建数据库；只有确认数据库已存在时才做写修复。
    """
    path = wb.db_path(project)
    if not path.is_file():
        if not create:
            return schema_report(project)
        wb.initialize(project)
        return schema_report(project)
    report = schema_report(project)
    if report.get("current") or report.get("error"):
        return report
    definitions = _schema_definitions()
    create_statements = _schema_create_statements()
    has_rebuild = bool(report.get("constraint_mismatches"))
    try:
        if has_rebuild:
            # 审计 P1-A14：SQLite 官方 12 步表重建规程要求在事务外关闭
            # PRAGMA foreign_keys，重建后执行 PRAGMA foreign_key_check，再恢复开启。
            with wb.connect(project) as db:
                db.execute("PRAGMA foreign_keys=OFF")
                try:
                    db.execute("BEGIN IMMEDIATE")
                    try:
                        for statement in (part.strip() for part in str(wb.SCHEMA).split(";") if part.strip()):
                            db.execute(statement)
                        for table, columns in (report.get("missing_columns") or {}).items():
                            actual = {str(row[1]) for row in db.execute(f"PRAGMA table_info({table})")}
                            for column in columns:
                                if column in actual:
                                    continue
                                definition = definitions.get(table, {}).get(column)
                                if not definition:
                                    continue
                                db.execute(f"ALTER TABLE {table} ADD COLUMN {_addable_column(definition)}")
                        for table in list(report.get("constraint_mismatches") or {}):
                            statement = create_statements.get(table)
                            if not statement:
                                continue
                            old_columns = {str(row[1]) for row in db.execute(f"PRAGMA table_info({table})")}
                            common = [name for name in definitions.get(table, {}) if name in old_columns]
                            temporary = f"{table}__fixc_{wb.new_id('r')[:8]}"
                            db.execute(f"ALTER TABLE {table} RENAME TO {temporary}")
                            db.execute(statement)
                            if common:
                                columns_sql = ", ".join(common)
                                db.execute(f"INSERT OR IGNORE INTO {table}({columns_sql}) "
                                           f"SELECT {columns_sql} FROM {temporary}")
                            db.execute(f"DROP TABLE {temporary}")
                        for statement in (part.strip() for part in str(wb.SCHEMA).split(";") if part.strip()):
                            db.execute(statement)
                        db.execute("INSERT INTO workbench_meta(key, value) VALUES('schema_version', ?) "
                                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                   (str(wb.SCHEMA_VERSION),))
                        db.execute("INSERT OR IGNORE INTO workbench_meta(key, value) "
                                   "VALUES('commit_generation', '0')")
                        fk_violations = db.execute("PRAGMA foreign_key_check").fetchall()
                        if fk_violations:
                            raise sqlite3.IntegrityError(f"foreign_key_check_failed:{len(fk_violations)}")
                        db.execute("COMMIT")
                    except Exception:
                        if db.in_transaction:
                            db.execute("ROLLBACK")
                        raise
                finally:
                    try:
                        db.execute("PRAGMA foreign_keys=ON")
                    except sqlite3.Error:
                        pass
        else:
            with wb.write_tx(project) as db:
                for statement in (part.strip() for part in str(wb.SCHEMA).split(";") if part.strip()):
                    db.execute(statement)
                for table, columns in (report.get("missing_columns") or {}).items():
                    actual = {str(row[1]) for row in db.execute(f"PRAGMA table_info({table})")}
                    for column in columns:
                        if column in actual:
                            continue
                        definition = definitions.get(table, {}).get(column)
                        if not definition:
                            continue
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {_addable_column(definition)}")
                db.execute("INSERT INTO workbench_meta(key, value) VALUES('schema_version', ?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           (str(wb.SCHEMA_VERSION),))
                db.execute("INSERT OR IGNORE INTO workbench_meta(key, value) "
                           "VALUES('commit_generation', '0')")
    except sqlite3.Error as exc:
        return {**schema_report(project), "repair_error": str(exc)}
    _SCHEMA_CACHE.pop(str(path.resolve()), None)
    return {"repaired": True, **schema_report(project)}


def health(project) -> Dict[str, Any]:
    issues: List[Dict[str, Any]] = []
    root = Path(project)
    # 审计 C-30：对不存在/非项目目录只读返回，绝不 initialize 出
    # ``.webnovel/workbench.sqlite3`` 的写副作用。
    if not root.is_dir():
        return {"status": "missing", "integrity": "missing", "issues": [],
                "chapters": 0, "versions": 0, "drafts": 0,
                "counts": {level: 0 for level in ("P0", "P1", "P2")},
                "schema": {"current": False, "exists": False},
                "disk_free_bytes": 0, "checked_at": _now()}
    db_path = wb.db_path(project)
    db_ready = db_path.exists()
    integrity = "missing"
    schema: Dict[str, Any] = {"current": False, "exists": db_ready}
    if db_ready:
        # 审计 P1-A14：health() 是只读诊断接口，绝不隐式执行 DDL 或 wb.initialize()；
        # Schema 漂移只如实报告，修复交由显式 self_heal(project, "rebuild_schema")。
        schema = schema_report(project)
        if not schema.get("current"):
            issues.append({"code": "schema_incomplete", "severity": "P0",
                           "missing_tables": list(schema.get("missing_tables") or []),
                           "missing_columns": dict(schema.get("missing_columns") or {}),
                           "constraint_mismatches": dict(schema.get("constraint_mismatches") or {}),
                           "detail": schema.get("error") or ""})
        try:
            with wb.connect(project, readonly=True) as db:
                integrity = str(db.execute("PRAGMA integrity_check").fetchone()[0])
                if integrity != "ok":
                    issues.append({"code": "db_integrity", "severity": "P0", "detail": integrity})
        except sqlite3.Error as exc:
            integrity = "error"
            issues.append({"code": "db_open_failed", "severity": "P0", "detail": str(exc)})
    mapping = versions.chapter_map(project)
    indexed: Set[str] = set()
    drafts = 0
    if db_ready:
        try:
            with wb.connect(project, readonly=True) as db:
                indexed = {str(row[0]) for row in db.execute("SELECT chapter_id FROM chapter_meta")}
                drafts = int(db.execute("SELECT COUNT(*) FROM chapter_drafts").fetchone()[0])
        except sqlite3.Error:
            indexed = set()
    for chapter in sorted(indexed):
        if int(chapter) not in mapping:
            # 审计 C-28：chapter_meta 永久保留 uid，正常删章后必然出现该索引；
            # 降为 P2 信息，不再把每次删除都报成 P1 并使整盘永久 degraded。
            issues.append({"code": "orphan_chapter_index", "severity": "P2", "chapter": int(chapter)})
    try:
        versions.load_index(project)
    except Exception as exc:  # noqa: BLE001
        issues.append({"code": "version_index_corrupt", "severity": "P0", "detail": str(exc)})
    receipts = Path(project) / ".webnovel" / "writer_receipts.json"
    if receipts.is_file():
        try:
            data = json.loads(receipts.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not object")
            for key, value in data.items():
                if not isinstance(value, dict):
                    issues.append({"code": "receipt_corrupt", "severity": "P1", "chapter": key})
        except ValueError:
            issues.append({"code": "receipt_corrupt", "severity": "P1"})
    try:
        usage = shutil.disk_usage(root)
        free = usage.free
    except OSError:
        free = 0
    if free and free < 512 * 1024 * 1024:
        issues.append({"code": "disk_low", "severity": "P1", "free_bytes": free})
    blocking = [item for item in issues if item["severity"] in {"P0", "P1"}]
    return {"status": "degraded" if blocking else "ok", "integrity": integrity,
            "chapters": len(mapping), "versions": len(mapping), "drafts": drafts,
            "issues": issues, "schema": schema,
            "counts": {level: sum(1 for item in issues if item["severity"] == level)
                       for level in ("P0", "P1", "P2")},
            "disk_free_bytes": free, "checked_at": _now()}


def _strip(value):
    if isinstance(value, dict):
        return {key: _strip(item) for key, item in value.items()
                if str(key).lower() not in _SECRET_KEYS}
    if isinstance(value, list):
        return [_strip(item) for item in value[:50]]
    if isinstance(value, str) and len(value) > 200:
        return value[:80] + "…[stripped]"
    return value


def export_bundle(project, destination, *, allowed_dir=None) -> Dict[str, Any]:
    """Write a diagnostics zip; never create the project database (audit C-30)."""
    if not Path(project).is_dir():
        raise MaintenanceError("project_missing", status=404)
    destination = Path(destination).expanduser()
    project_root = Path(project).resolve()
    try:
        resolved = destination.resolve(strict=False)
    except OSError:
        raise MaintenanceError("destination_invalid")
    if resolved.suffix.lower() != ".zip":
        raise MaintenanceError("destination_must_be_zip")
    if project_root == resolved or project_root in resolved.parents:
        raise MaintenanceError("destination_inside_project")
    # 审计 C-14：调用方（API）固定导出目录；维护层再做一次越界校验。
    if allowed_dir is not None:
        allowed = Path(allowed_dir).expanduser().resolve(strict=False)
        if resolved != allowed and allowed not in resolved.parents:
            raise MaintenanceError("destination_outside_allowed")
    if destination.is_symlink() or resolved.exists():
        raise MaintenanceError("destination_exists")
    with lock_manager.hold(project, "diagnostics", "diagnostics", timeout=10.0):
        return _export_bundle_locked(project, resolved)


def _export_bundle_locked(project, destination: Path) -> Dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    report = {"health": health(project), "ledger": resource_ledger(project),
              "schema_version": wb.SCHEMA_VERSION, "generated_at": _now()}
    mapping = versions.chapter_map(project)
    index = []
    for chapter in sorted(mapping):
        meta = versions.current_version(project, chapter) or {}
        index.append({"chapter_id": chapter, "version_id": meta.get("version_id"),
                      "sha256": versions.file_sha256(mapping[chapter]),
                      "bytes": mapping[chapter].stat().st_size})
    manifest = {"chapters": _strip(index), "count": len(index)}
    handle, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp",
                                         dir=str(destination.parent))
    os.close(handle)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("diagnostics.json", json.dumps(_strip(report), ensure_ascii=False, indent=2))
            bundle.writestr("chapters.index.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            bundle.writestr("README.txt", "诊断包默认不含正文、大纲与密钥；仅哈希与计数。\n")
        size = os.stat(temporary).st_size
        try:
            if os.name == "nt":
                os.rename(temporary, destination)
            else:
                os.link(temporary, destination)
        except FileExistsError:
            raise MaintenanceError("destination_exists") from None
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return {"status": "exported", "path": str(destination), "bytes": size,
            "contains_content": False}


def system_health(data_dir) -> Dict[str, Any]:
    """Global diagnostic view without project text."""
    root = Path(data_dir)
    checks = []
    # 审计 C-29：costs/agent_room 是按需创建的库；新装环境缺失不等于 degraded。
    for name, required in (("manager.sqlite3", True), ("costs.sqlite3", False),
                           ("agent_room.sqlite3", False)):
        path = root / name
        exists = path.is_file()
        checks.append({"name": name, "ok": exists or not required,
                       "bytes": path.stat().st_size if exists else 0,
                       "state": "ok" if exists else ("missing" if required else "not_created")})
    usage = shutil.disk_usage(root if root.exists() else Path("."))
    checks.append({"name": "disk_free", "ok": usage.free > 512 * 1024 * 1024,
                   "bytes": usage.free})
    return {"status": "ok" if all(item["ok"] for item in checks) else "degraded",
            "checks": checks, "checked_at": _now()}


def self_heal(project, action: str) -> Dict[str, Any]:
    if action == "rebuild_schema":
        # 审计 C3-03：缺表/缺列的库需要一条显式修复入口，而不只是 500。
        with lock_manager.hold(project, "diagnostics", "diagnostics", timeout=10.0):
            report = ensure_schema(project, create=True)
        return {"status": "healed", "action": action, "schema": report}
    if action == "rebuild_search":
        with lock_manager.hold(project, "diagnostics", "diagnostics", timeout=10.0):
            ensure_schema(project)
            count = wb.rebuild_search(project)
        return {"status": "healed", "action": action, "documents": count}
    if action == "checkpoint":
        with lock_manager.hold(project, "diagnostics", "diagnostics", timeout=10.0):
            ensure_schema(project)
            wb.initialize(project)
            with wb.connect(project) as db:
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return {"status": "healed", "action": action}
    raise MaintenanceError("unsafe_heal_action", status=400)
