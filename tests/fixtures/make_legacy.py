"""Build synthetic but shape-realistic legacy ChapterWhale workspaces.

The fixtures differ by data shape, not by a renamed copy: optional scheduler
fields are absent in 0.7.0, 0.7.1/0.8 carry two books with the same title,
0.7.2+ have BOM/CRLF chapters, 0.7.3+ have both ``设定/`` and ``设定集/``,
0.7.4+ register a book outside the workspace, 0.7.5 keeps a committed cost row
only in the WAL and has handoff receipts, and 0.8 has a per-book
``workbench.sqlite3`` with drafts and annotations.

Usage::

    from tests.fixtures.make_legacy import build_fixture, make_all
    fixture = build_fixture("0.7.5", tmp_path / "fixture")
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

TAGS = ("0.7.0", "0.7.1", "0.7.2", "0.7.3", "0.7.4", "0.7.5", "0.8.0")

SPECS: Dict[str, Dict[str, Any]] = {
    "0.7.0": {
        "runtime": "bundled",
        "books": 1,
        "same_name": False,
        "external": False,
        "bom_crlf": False,
        "both_settings": False,
        "creative_brief": False,
        "credential_store": False,
        "entity_evidence": False,
        "handoff": False,
        "workbench": False,
        "story_plan": "list",
        "story_plan_meta": False,
        "wal_only_cost": False,
        "optional_fields_missing": True,
        "zero_revision": True,
        "receipt_generation": "0.7",
    },
    "0.7.1": {
        "runtime": "macos-venv",
        "books": 2,
        "same_name": True,
        "external": False,
        "bom_crlf": False,
        "both_settings": False,
        "creative_brief": False,
        "credential_store": False,
        "entity_evidence": False,
        "handoff": False,
        "workbench": False,
        "story_plan": "list",
        "story_plan_meta": False,
        "wal_only_cost": False,
        "optional_fields_missing": False,
        "zero_revision": False,
        "receipt_generation": "0.7",
    },
    "0.7.2": {
        "runtime": "macos-venv",
        "books": 1,
        "same_name": False,
        "external": False,
        "bom_crlf": True,
        "both_settings": False,
        "creative_brief": True,
        "credential_store": False,
        "entity_evidence": False,
        "handoff": False,
        "workbench": False,
        "story_plan": "list",
        "story_plan_meta": False,
        "wal_only_cost": False,
        "optional_fields_missing": False,
        "zero_revision": False,
        "receipt_generation": "0.7",
    },
    "0.7.3": {
        "runtime": "macos-venv",
        "books": 1,
        "same_name": False,
        "external": False,
        "bom_crlf": False,
        "both_settings": True,
        "creative_brief": True,
        "credential_store": True,
        "entity_evidence": False,
        "handoff": False,
        "workbench": False,
        "story_plan": "list",
        "story_plan_meta": False,
        "wal_only_cost": False,
        "optional_fields_missing": False,
        "zero_revision": False,
        "receipt_generation": "0.7",
    },
    "0.7.4": {
        "runtime": "macos-venv",
        "books": 1,
        "same_name": False,
        "external": True,
        "bom_crlf": True,
        "both_settings": False,
        "creative_brief": True,
        "credential_store": True,
        "entity_evidence": True,
        "handoff": False,
        "workbench": False,
        "story_plan": "list",
        "story_plan_meta": False,
        "wal_only_cost": False,
        "optional_fields_missing": False,
        "zero_revision": False,
        "receipt_generation": "0.7",
    },
    "0.7.5": {
        "runtime": "macos-venv",
        "books": 2,
        "same_name": True,
        "external": False,
        "bom_crlf": False,
        "both_settings": False,
        "creative_brief": True,
        "credential_store": True,
        "entity_evidence": True,
        "handoff": True,
        "workbench": False,
        "story_plan": "list",
        "story_plan_meta": False,
        "wal_only_cost": True,
        "optional_fields_missing": False,
        "zero_revision": False,
        "receipt_generation": "0.7",
    },
    "0.8.0": {
        "runtime": "macos-venv",
        "books": 2,
        "same_name": True,
        "external": True,
        "bom_crlf": True,
        "both_settings": True,
        "creative_brief": True,
        "credential_store": True,
        "entity_evidence": True,
        "handoff": True,
        "workbench": True,
        "story_plan": "dict",
        "story_plan_meta": True,
        "wal_only_cost": False,
        "optional_fields_missing": False,
        "zero_revision": False,
        "receipt_generation": "0.8",
    },
}


@dataclass
class BookFixture:
    book_id: str
    path: Path
    title: str
    legacy_project_id: str
    chapters: List[Path] = field(default_factory=list)

    def chapter_hashes(self) -> Dict[str, str]:
        return {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(self.chapters, key=lambda item: item.name)
        }


@dataclass
class Fixture:
    tag: str
    root: Path
    workspace: Path
    books: List[BookFixture]
    external_book: Optional[BookFixture]
    wal_only_cost_id: Optional[str]

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def source_files(self) -> List[Path]:
        return sorted(
            (path for path in self.workspace.rglob("*") if path.is_file()),
            key=lambda path: str(path),
        )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _legacy_project_id(path: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(path.resolve())).encode("utf-8")).hexdigest()[:16]


def _write(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    return path


def _write_json(path: Path, value: Any) -> Path:
    return _write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _make_book(
    path: Path,
    *,
    title: str,
    spec: Dict[str, Any],
    suffix: str = "",
) -> BookFixture:
    path.mkdir(parents=True, exist_ok=True)
    chapters: List[Path] = []
    first = _write(
        path / "正文" / "第1章 星门初开.md",
        "# 第一章 星门初开\n\n"
        "夜色压在观测站穹顶上，林澈把最后一枚校准片扣进星门。\n\n"
        f"这是《{title}》的开篇，专为迁移夹具准备{suffix}。\n",
    )
    chapters.append(first)
    second_text = (
        "# 第二章 风从海底来\n\n"
        "警报响起时，海面像被谁从下方敲了一下。\n\n"
        "林澈没有回头，他知道那道门正在呼吸。\n"
    )
    if spec["bom_crlf"]:
        second = _write(
            path / "正文" / "第2章 风从海底来.md",
            b"\xef\xbb\xbf" + second_text.replace("\n", "\r\n").encode("utf-8"),
        )
    else:
        second = _write(path / "正文" / "第2章 风从海底来.md", second_text)
    chapters.append(second)
    if spec["same_name"] and suffix:
        third = _write(
            path / "正文" / "第3章 同名副本.md",
            "# 第三章 同名副本\n\n同名书保留独立身份，不由路径或内容合并。\n",
        )
        chapters.append(third)
    _write(path / "正文" / "notes.txt", "编辑备注：这一行不是章节，不得当作正文导入。\n")

    _write(path / "大纲" / "第一卷 星门.md", "# 第一卷\n\n1. 星门初开\n2. 风从海底来\n")
    _write(path / "大纲" / "分卷" / "第二卷 潮汐.md", "# 第二卷\n\n待定。\n")
    setting_text = "# 主角\n\n林澈，观测站工程师，怕水。\n"
    _write(path / "设定" / "主角.md", setting_text)
    _write(path / "设定" / "世界观.md", "# 世界观\n\n星门是潮汐文明的遗物。\n")
    if spec["both_settings"]:
        _write(path / "设定集" / "主角.md", "# 主角（设定集版）\n\n更完整的人物小传，与设定目录并列保留。\n")
        _write(path / "设定集" / "势力.md", "# 势力\n\n观测站、潮汐议会。\n")

    webnovel = path / ".webnovel"
    webnovel.mkdir(parents=True, exist_ok=True)
    _write_json(
        webnovel / "state.json",
        {
            "project_info": {"title": title},
            "chapter": 2,
            "word_count": 1280,
        },
    )
    revision = 0 if spec["zero_revision"] else 3
    _write_json(
        webnovel / "shared_memory.json",
        {
            "schema": 1,
            "revision": revision,
            "items": [
                {
                    "id": "fact-1",
                    "chapter": 1,
                    "kind": "world",
                    "text": "星门位于观测站地下三层。",
                    "entities": ["星门", "观测站"],
                },
                {
                    "id": "fact-2",
                    "chapter": 2,
                    "kind": "character",
                    "text": "林澈怕水。",
                    "entities": ["林澈"],
                },
            ],
            "chapters": {"1": {"sha256": _sha256_bytes(first.read_bytes()), "facts": 2}},
            "history": [{"revision": revision, "action": "seed"}],
        },
    )
    persons = {
        "林澈": {"name": "林澈", "role": "主角", "traits": ["克制", "怕水"]},
        "周舵": {"name": "周舵", "role": "站长", "traits": ["沉稳"]},
    }
    _write_json(
        webnovel / "characters.json",
        {
            "schema_version": 1,
            "revision": revision,
            "persons": persons,
            "relations": [{"from": "周舵", "to": "林澈", "kind": "上级"}],
            "knowledge": [{"person": "林澈", "entity": "星门", "chapter": 1}],
            "history": [],
        },
    )
    events = [
        {
            "chapter": 1,
            "entity": "星门",
            "before": "封闭",
            "after": "开启",
            "status": "confirmed",
            "quote": "星门",
        }
    ]
    if spec["entity_evidence"]:
        events[0]["evidence"] = {
            "sha256": _sha256_bytes(first.read_bytes()),
            "quote": "星门初开",
            "source": "正文/第1章 星门初开.md",
        }
    _write_json(
        webnovel / "entities.json",
        {
            "schema_version": 1,
            "revision": revision,
            "items": {"星门": {"name": "星门", "kind": "artifact"}, "观测站": {"name": "观测站", "kind": "place"}},
            "events": events,
            "history": [],
        },
    )
    _write_json(
        webnovel / "story_plan.json",
        {
            "version": 1,
            "chapters": (
                [{"number": 1, "title": "星门初开", "summary": "开篇"}, {"number": 2, "title": "风从海底来"}]
                if spec["story_plan"] == "list"
                else {
                    "1": {"number": 1, "title": "星门初开", "summary": "开篇"},
                    "2": {"number": 2, "title": "风从海底来"},
                }
            ),
        },
    )
    if spec["story_plan_meta"]:
        _write_json(
            webnovel / "story_plan_meta.json",
            {"revision": 4, "outline_revision": 2, "updated_at": "2026-12-01T00:00:00Z"},
        )
    if spec["creative_brief"]:
        _write_json(
            webnovel / "creative_brief.json",
            {
                "revision": 2,
                "request_signature": _sha256_bytes(b"creative-brief"),
                "tone": "冷峻",
                "pov": "third-limited",
            },
        )
    _write_json(
        webnovel / "continuity_index.json",
        {"schema": 1, "chapters": {"1": {"hash": _sha256_bytes(first.read_bytes())}}},
    )
    _write_json(
        webnovel / "platform_binding.json",
        {"platform": "fanqie", "account": "acc-main", "book": title, "remoteBookId": "7000000000000000001"},
    )
    receipts: Dict[str, Any] = {
        "1": {"state": "reviewed", "chapter_sha256": _sha256_bytes(first.read_bytes()), "reviewed_at": "2026-11-20T10:00:00Z"},
        "2": {"state": "committed", "chapter_sha256": _sha256_bytes(second.read_bytes()), "committed_at": "2026-11-21T10:00:00Z"},
    }
    if spec["handoff"]:
        _write_json(
            webnovel / "writer_receipts.json",
            {"handoff": {"2": {"state": "committed", "body_sha256": _sha256_bytes(second.read_bytes())}}, "chapters": receipts},
        )
        (webnovel / "handoff").mkdir(exist_ok=True)
        _write_json(webnovel / "handoff" / "chapter-2.json", {"chapter": 2, "state": "committed"})
    else:
        _write_json(webnovel / "writer_receipts.json", {"chapters": receipts})

    if spec["workbench"]:
        _make_workbench(path / ".webnovel" / "workbench.sqlite3", title)
    return BookFixture(
        book_id=_legacy_project_id(path),
        path=path,
        title=title,
        legacy_project_id=_legacy_project_id(path),
        chapters=chapters,
    )


def _make_workbench(path: Path, title: str) -> None:
    conn = _connect(path)
    try:
        conn.executescript(
            """
            PRAGMA user_version=2;
            CREATE TABLE IF NOT EXISTS workbench_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chapter_meta (
                chapter_id INTEGER PRIMARY KEY,
                chapter_uid TEXT NOT NULL UNIQUE,
                draft_epoch INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chapter_drafts (
                chapter_id INTEGER PRIMARY KEY,
                draft_id TEXT NOT NULL UNIQUE,
                chapter_uid TEXT NOT NULL,
                chapter_number INTEGER NOT NULL,
                draft_epoch INTEGER NOT NULL,
                draft_revision INTEGER NOT NULL,
                base_version_id TEXT,
                base_content_sha256 TEXT,
                title TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL DEFAULT '',
                cursor_json TEXT NOT NULL DEFAULT '{}',
                dirty INTEGER NOT NULL DEFAULT 1,
                client_session_id TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS annotations (
                id TEXT PRIMARY KEY,
                chapter_id INTEGER NOT NULL,
                chapter_uid TEXT NOT NULL,
                scope TEXT NOT NULL,
                anchor_json TEXT,
                instruction TEXT NOT NULL,
                edit_policy TEXT NOT NULL DEFAULT 'strict_selection',
                variants_requested INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'open',
                annotation_revision INTEGER NOT NULL DEFAULT 1,
                run_owner TEXT,
                conflict_with_json TEXT NOT NULL DEFAULT '[]',
                candidate_ids_json TEXT NOT NULL DEFAULT '[]',
                thread_json TEXT NOT NULL DEFAULT '[]',
                group_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute("INSERT OR REPLACE INTO workbench_meta(key, value) VALUES ('schema_version','2')")
        conn.execute("INSERT OR REPLACE INTO workbench_meta(key, value) VALUES ('commit_generation','3')")
        conn.execute(
            "INSERT OR REPLACE INTO chapter_meta(chapter_id, chapter_uid, draft_epoch, created_at, updated_at) VALUES (1,?,0,?,?)",
            (f"uid-{title}-1", "2026-11-20T10:00:00Z", "2026-11-20T10:00:00Z"),
        )
        conn.execute(
            "INSERT OR REPLACE INTO chapter_drafts(chapter_id, draft_id, chapter_uid, chapter_number, draft_epoch, draft_revision, "
            "base_version_id, base_content_sha256, title, content, dirty, updated_at) "
            "VALUES (1,?,?,1,0,2,?,?,?,?,1,?)",
            (
                f"draft-{title}-1",
                f"uid-{title}-1",
                "version-1",
                "",
                "第一章 星门初开",
                "作者尚未提交的草稿：星门的第二层在夜里发光。\n",
                "2026-12-01T08:00:00Z",
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO annotations(id, chapter_id, chapter_uid, scope, anchor_json, instruction, status, "
            "annotation_revision, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                f"ann-{title}-1",
                1,
                f"uid-{title}-1",
                "selection",
                json.dumps({"start": 10, "end": 24}, ensure_ascii=False),
                "把这里的海面写得再冷一些",
                "open",
                1,
                "2026-12-01T09:00:00Z",
                "2026-12-01T09:00:00Z",
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _make_manager(workspace: Path, books: Sequence[BookFixture], tag: str, spec: Dict[str, Any]) -> None:
    conn = _connect(workspace / "integration_data" / "manager.sqlite3")
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS operations_operation_key
                ON operations(json_extract(payload, '$.operation_key'))
                WHERE json_extract(payload, '$.operation_key') IS NOT NULL;
            """
        )
        for book in books:
            conn.execute("INSERT OR REPLACE INTO projects(id, path) VALUES (?,?)", (book.legacy_project_id, str(book.path)))
        completed = {
            "id": f"op-{tag}-completed",
            "operation_key": f"generate:{tag}:1",
            "status": "completed",
            "project": str(books[0].path),
            "chapter": 1,
            "created_at": "2026-11-20T09:00:00Z",
        }
        active = {
            "id": f"op-{tag}-active",
            "operation_key": f"generate:{tag}:2",
            "status": "running",
            "project": str(books[0].path),
            "chapter": 2,
            "created_at": "2026-11-21T09:00:00Z",
        }
        conn.execute(
            "INSERT OR REPLACE INTO operations(id, payload) VALUES (?,?)",
            (completed["id"], json.dumps(completed, ensure_ascii=False)),
        )
        conn.execute(
            "INSERT OR REPLACE INTO operations(id, payload) VALUES (?,?)",
            (active["id"], json.dumps(active, ensure_ascii=False)),
        )
        conn.execute(
            "INSERT OR REPLACE INTO settings(key, payload) VALUES ('manager', ?)",
            (json.dumps({"scheduler_enabled": True, "version": 2}),),
        )
        conn.commit()
    finally:
        conn.close()


def _make_costs(workspace: Path, books: Sequence[BookFixture], wal_only: bool) -> Optional[str]:
    path = workspace / "integration_data" / "costs.sqlite3"
    conn = _connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS usage_events(id TEXT PRIMARY KEY, created_at TEXT NOT NULL, project TEXT NOT NULL,
              chapter INTEGER NOT NULL, stage TEXT NOT NULL, model TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS usage_project_chapter ON usage_events(project,chapter);
            CREATE INDEX IF NOT EXISTS usage_created ON usage_events(created_at);
            CREATE TABLE IF NOT EXISTS pricing(id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS request_budget(id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
              project TEXT NOT NULL, chapter INTEGER NOT NULL, stage TEXT NOT NULL, day TEXT NOT NULL,
              state TEXT NOT NULL, tokens INTEGER NOT NULL DEFAULT 0, cost_cny TEXT,
              unknown_cost INTEGER NOT NULL DEFAULT 0, operation TEXT);
            """
        )
        attributed = {
            "id": "cost-1",
            "created_at": "2026-11-20T10:00:00Z",
            "project": str(books[0].path),
            "chapter": 1,
            "stage": "write",
            "model": "fixture-model",
            "payload": json.dumps({"input_tokens": 1200, "output_tokens": 800, "cny": "0.02"}),
        }
        conn.execute(
            "INSERT OR REPLACE INTO usage_events VALUES (?,?,?,?,?,?,?)",
            (
                attributed["id"],
                attributed["created_at"],
                attributed["project"],
                attributed["chapter"],
                attributed["stage"],
                attributed["model"],
                attributed["payload"],
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO usage_events VALUES (?,?,?,?,?,?,?)",
            (
                "cost-unattributed",
                "2026-11-19T10:00:00Z",
                "",
                0,
                "review",
                "fixture-model",
                json.dumps({"input_tokens": 300, "output_tokens": 0}),
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO request_budget(id, created_at, project, chapter, stage, day, state, tokens, cost_cny, unknown_cost, operation) "
            "VALUES ('budget-1', '2026-11-20T10:00:00Z', ?, 1, 'write', '2026-11-20', 'settled', 2000, '0.02', 0, ?)",
            (str(books[0].path), f"op-{books[0].legacy_project_id}"),
        )
        conn.execute(
            "INSERT OR REPLACE INTO pricing(id, payload) VALUES (1, ?)",
            (json.dumps({"rates": [{"model": "fixture-model", "input": 2, "output": 8}], "currency": "CNY"}),),
        )
        conn.commit()
    finally:
        conn.close()
    if not wal_only:
        return None
    event_id = "cost-wal-only"
    script = r"""
import json, os, sqlite3, sys
path, event_id = sys.argv[1], sys.argv[2]
conn = sqlite3.connect(path)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA wal_autocheckpoint=0")
conn.execute("PRAGMA synchronous=FULL")
conn.execute(
    "INSERT OR REPLACE INTO usage_events VALUES (?,?,?,?,?,?,?)",
    (event_id, "2026-11-22T10:00:00Z", "", 0, "audit", "fixture-model",
     json.dumps({"input_tokens": 42, "output_tokens": 0, "note": "committed only in WAL"})),
)
conn.commit()
os._exit(0)
"""
    subprocess.run(
        [sys.executable, "-c", script, str(path), event_id],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return event_id


def _make_scheduler(workspace: Path, books: Sequence[BookFixture], tag: str, spec: Dict[str, Any]) -> None:
    job: Dict[str, Any] = {
        "name": "日更·星海",
        "project": str(books[0].path),
        "book": books[0].title,
        "account": "acc-main",
        "daily_time": "20:00",
        "timezone": "Asia/Shanghai",
        "chapters_per_run": 2,
        "word_count": 3000,
        "max_revisions": 0 if tag in {"0.7.5", "0.8.0"} else 2,
        "volume": "第一卷",
        "approval_mode": "unattended",
        "enabled": True,
        "delivery_mode": "batch",
        "daily_word_goals": {},
        "recovery_policy": "resume",
    }
    if not spec["optional_fields_missing"]:
        job.update(
            {
                "daily_times": ["20:00"],
                "quota_phases": [],
                "slot_quotas": {},
                "publication_mode": "publish_now",
                "schedule_buffer": {"enabled": False},
                "platform": "fanqie",
            }
        )
    disabled = {
        "name": "存稿·星海",
        "project": str(books[-1].path),
        "book": books[-1].title,
        "account": "acc-main",
        "daily_time": "09:00",
        "timezone": "Asia/Shanghai",
        "chapters_per_run": 1,
        "word_count": 2000,
        "max_revisions": 0,
        "approval_mode": "unattended",
        "enabled": False,
        "delivery_mode": "serial",
        "publication_mode": "draft_only",
    }
    _write_json(
        workspace / "integration_data" / "scheduler.json",
        {
            "version": 2,
            "revision": 7,
            "updated_at": "2026-11-22T12:00:00Z",
            "jobs": {f"job-{tag}-daily": job, f"job-{tag}-draft": disabled},
            "settings": {"auto_schedule": False},
        },
    )


def _make_ai_config(workspace: Path, spec: Dict[str, Any]) -> None:
    config: Dict[str, Any] = {
        "providers": {
            "fixture-provider": {
                "base_url": "https://example.invalid/v1",
                "models": ["fixture-model"],
                "roles": {"A": "fixture-model"},
                "legacy_pricing": True,
            }
        },
        "default_provider": "fixture-provider",
    }
    if spec["credential_store"]:
        config["credential_store"] = {"backend": "secret_store", "version": 1, "sealed": True}
    _write_json(workspace / "integration_data" / "ai_config.json", config)


def _make_accounts(workspace: Path, tag: str) -> None:
    # Ciphertext that is deliberately not valid JSON: the migration must never
    # try to decrypt or parse it.
    blob = b"\x00\x01CWDPAPI\x00" + hashlib.sha256(f"account-{tag}".encode()).digest() * 3
    _write(workspace / "accounts" / "acc-main" / "state.json", blob)


def _make_notifications(workspace: Path, tag: str) -> None:
    conn = _connect(workspace / "notifications.sqlite3")
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_version (id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                state TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            """
        )
        conn.execute("INSERT OR REPLACE INTO schema_version(id, version) VALUES (1, 1)")
        conn.execute(
            "INSERT OR REPLACE INTO outbox(id, created_at, state, payload) VALUES (?,?,?,?)",
            (f"notice-{tag}", "2026-11-22T10:00:00Z", "delivered", json.dumps({"text": "日更完成"}, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()


def _make_publication(workspace: Path, books: Sequence[BookFixture], spec: Dict[str, Any]) -> None:
    safe = books[0].title
    payload: Dict[str, Any] = {
        "project": str(books[0].path),
        "account": "acc-main",
        "book": books[0].title,
        "chapter": 1,
        "status": "confirmed",
        "remote_chapter_id": "7000000000000000123",
        "reported_at": "2026-11-21T12:00:00Z",
        "body_sha256": _sha256_bytes(books[0].chapters[0].read_bytes()),
    }
    if spec["receipt_generation"] == "0.8":
        payload["readback"] = {"title": "第一章 星门初开", "verified_at": "2026-11-21T12:05:00Z"}
        payload["reconciliation"] = "verified"
    _write_json(workspace / ".publication" / "reports" / f"book-{safe}.latest.json", payload)
    _write_json(
        workspace / "integration_data" / "manifest.json",
        {
            "version": 1,
            "updated_at": "2026-11-21T12:05:00Z",
            "books": {
                safe: {
                    "project": str(books[0].path),
                    "account": "acc-main",
                    "chapter": 1,
                    "status": "confirmed",
                    "queued_at": "2026-11-21T11:00:00Z",
                }
            },
        },
    )


def _make_release_record(workspace: Path, tag: str, spec: Dict[str, Any]) -> None:
    _write_json(
        workspace / ".chapter-whale-release.json",
        {
            "schema_version": 1,
            "appVersion": tag,
            "runtimeKind": spec["runtime"],
            "runtime": {"kind": spec["runtime"]},
            "buildId": hashlib.sha256(f"build-{tag}".encode()).hexdigest(),
        },
    )


def build_fixture(tag: str, root: os.PathLike[str] | str) -> Fixture:
    if tag not in SPECS:
        raise ValueError(f"unknown legacy tag: {tag}")
    spec = SPECS[tag]
    base = Path(root)
    if base.exists() and any(base.iterdir()):
        raise ValueError(f"fixture root is not empty: {base}")
    workspace = base / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)

    books: List[BookFixture] = []
    first_title = "星海"
    first = _make_book(workspace / "books" / "星海", title=first_title, spec=spec)
    books.append(first)
    if spec["same_name"]:
        second = _make_book(
            workspace / "books" / "星海二号",
            title=first_title,
            spec=spec,
            suffix="（同名副本）",
        )
        books.append(second)
    elif spec["books"] > 1:
        second = _make_book(workspace / "books" / "潮汐档案", title="潮汐档案", spec=spec)
        books.append(second)

    external: Optional[BookFixture] = None
    if spec["external"]:
        external = _make_book(base / "external" / "外置书·潮汐", title="外置书·潮汐", spec=spec)
        books.append(external)

    _make_manager(workspace, books, tag, spec)
    _make_costs(workspace, books, spec["wal_only_cost"])
    _make_scheduler(workspace, books, tag, spec)
    _make_ai_config(workspace, spec)
    _make_accounts(workspace, tag)
    _make_notifications(workspace, tag)
    _make_publication(workspace, books, spec)
    _make_release_record(workspace, tag, spec)
    wal_only = "cost-wal-only" if spec["wal_only_cost"] else None
    return Fixture(
        tag=tag,
        root=base,
        workspace=workspace,
        books=books,
        external_book=external,
        wal_only_cost_id=wal_only,
    )


def make_all(root: os.PathLike[str] | str) -> Dict[str, Fixture]:
    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    return {tag: build_fixture(tag, base / tag.replace(".", "_")) for tag in TAGS}


if __name__ == "__main__":
    import argparse
    import tempfile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", nargs="?", choices=TAGS)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    if args.out:
        target = Path(args.out)
        fixtures = make_all(target) if args.tag is None else {args.tag: build_fixture(args.tag, target / args.tag)}
        for tag, fixture in fixtures.items():
            print(f"{tag}\t{fixture.workspace}")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_fixture(args.tag or "0.8.0", Path(tmp) / "fixture")
            print(f"{fixture.tag}\t{fixture.workspace}")
