"""Read-only inventory plus the shared migration plan.

The plan is the single description of every source file a backup, shadow
import or verification run will consider.  Building it only reads: no database
is created, no legacy module is imported and no file inside the source is
touched.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from cw_adapters.workspace.locator import BookRecord, WorkspaceLocator, stable_token
from cw_core.paths import is_within

from . import (
    MigrationError,
    canonical_json,
    empty_result,
    normalize_result,
    sha256_file,
    sha256_text,
    utc_stamp,
)
from . import discover, legacy

#: Directories that belong to the installed application rather than the
#: author, and only when the workspace root really is an install root.  They
#: are excluded with an explicit reason; unknown user content is never
#: excluded.
MANAGED_TOP_DIRS = {
    "backend",
    "node_modules",
    "runtime",
    "playwright-browsers",
    ".venv",
    "vendor",
    "market",
    "assets",
    "deploy",
    "scripts",
    "locale",
    "docs",
    "test",
    "tests",
    ".git",
    "__pycache__",
}
MANAGED_TOP_FILES = {
    "index.js",
    "client.js",
    "package.json",
    "package-lock.json",
    "managed-runtime.mjs",
    "dsh-model-bridge.mjs",
}

SQLITE_SUFFIXES = (".sqlite3", ".sqlite", ".db", ".db3")


@dataclass
class PlannedFile:
    archive_path: str
    restore_path: str
    source_path: Path
    scope: str
    book_id: Optional[str]
    kind: str
    type: str
    length: int
    mode: int
    sha256: Optional[str] = None
    source_sha256: Optional[str] = None
    raw_source_sha256: Optional[str] = None
    stored_path: Optional[str] = None
    stored_length: Optional[int] = None
    stored_sha256: Optional[str] = None
    sqlite: Optional[Dict[str, Any]] = None
    symlink_target: str = ""
    encrypted: bool = False
    excluded_reason: Optional[str] = None
    error: Optional[str] = None

    def identity(self) -> Dict[str, Any]:
        return {
            "archivePath": self.archive_path,
            "length": self.length,
            "sha256": self.source_sha256 or self.sha256 or "",
            "type": self.type,
            "symlinkTarget": self.symlink_target,
        }

    def manifest_entry(self) -> Dict[str, Any]:
        return {
            "archivePath": self.archive_path,
            "restorePath": self.restore_path,
            "sourcePath": str(self.source_path),
            "scope": self.scope,
            "bookId": self.book_id,
            "kind": self.kind,
            "type": self.type,
            "length": self.length,
            "mode": self.mode,
            "sha256": self.sha256,
            "sourceSha256": self.source_sha256,
            "sourceRawSha256": self.raw_source_sha256,
            "storedPath": self.stored_path,
            "storedLength": self.stored_length,
            "storedSha256": self.stored_sha256,
            "sqlite": self.sqlite,
            "symlinkTarget": self.symlink_target,
            "encrypted": self.encrypted,
            "excludedReason": self.excluded_reason,
            "error": self.error,
        }


@dataclass
class Plan:
    workspace: Path
    locator: WorkspaceLocator
    fingerprint: discover.Fingerprint
    books: List[BookRecord]
    files: List[PlannedFile]
    unresolved: List[Dict[str, Any]]
    excluded_by_reason: Dict[str, List[str]]
    source_signature: str
    book_states: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    hard_problems: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def workspace_id(self) -> str:
        return self.locator.workspace_id

    def entries(self) -> List[PlannedFile]:
        return sorted(self.files, key=lambda item: item.archive_path)

    def book_result(self, book: BookRecord) -> Dict[str, Any]:
        state = self.book_states.get(book.book_id, {})
        rows = [item for item in self.files if item.book_id == book.book_id]
        return {
            "bookId": book.book_id,
            "legacyProjectId": book.legacy_project_id,
            "path": str(book.path),
            "source": book.source,
            "external": book.external,
            "title": book.title,
            "status": state.get("status", "ready"),
            "files": len(rows),
            "bytes": sum(item.length for item in rows),
            "chapters": sum(1 for item in rows if item.kind == "chapter"),
            "resources": sum(1 for item in rows if item.kind in {"outline", "setting", "setting_collection"}),
            "webnovelFiles": sum(1 for item in rows if item.kind == "webnovel"),
            "dbFiles": sum(1 for item in rows if item.type == "sqlite"),
            "jobs": state.get("jobs", 0),
            "costs": state.get("costs", 0),
            "receipts": state.get("receipts", 0),
            "notes": list(book.notes),
        }


def _looks_like_install_root(workspace: Path) -> bool:
    return (workspace / "backend" / "manager" / "app.py").is_file() or (
        (workspace / "package.json").is_file() and (workspace / "index.js").is_file()
    )


def _managed_reason(workspace: Path, rel: str, install_root: bool) -> Optional[str]:
    if not install_root:
        return None
    parts = Path(rel).parts
    if not parts:
        return None
    head = parts[0]
    if head in MANAGED_TOP_DIRS:
        return "managed_code"
    if len(parts) == 1 and head in MANAGED_TOP_FILES:
        return "managed_code"
    return None


def _sqlite_summary(path: Path) -> Dict[str, Any]:
    summary = legacy.summarize_sqlite(path)
    return summary


def _make_entry(
    *,
    source_path: Path,
    rel: str,
    scope: str,
    book_id: Optional[str],
    kind: str,
    file_type: str,
    length: int,
    mode: int,
    symlink_target: str = "",
) -> PlannedFile:
    if scope == "workspace":
        archive = f"workspace/{rel}"
    else:
        archive = f"books/{book_id}/{rel}"
    return PlannedFile(
        archive_path=archive,
        restore_path=archive,
        source_path=source_path,
        scope=scope,
        book_id=book_id,
        kind=kind,
        type=file_type,
        length=length,
        mode=mode,
        symlink_target=symlink_target,
    )


def _hash_entry(entry: PlannedFile) -> None:
    try:
        if entry.type == "symlink":
            return
        entry.source_sha256 = sha256_file(entry.source_path)
        entry.sha256 = entry.source_sha256
        entry.raw_source_sha256 = entry.source_sha256
    except OSError as exc:
        entry.error = str(exc)
        entry.excluded_reason = "unreadable"


def build_plan(
    workspace: os.PathLike[str] | str,
    *,
    exclude_paths: Sequence[os.PathLike[str] | str] = (),
    require_books: bool = True,
) -> Plan:
    locator = WorkspaceLocator.resolve(workspace)
    books = locator.books()
    unresolved: List[Dict[str, Any]] = list(locator.unresolved())
    hard_problems: List[Dict[str, Any]] = []
    excluded: Dict[str, List[str]] = {}
    book_states: Dict[str, Dict[str, Any]] = {}

    exclude_real = [Path(os.path.realpath(str(path))) for path in exclude_paths]

    accepted: List[BookRecord] = []
    for book in books:
        real_path = Path(os.path.realpath(book.path))
        if real_path == Path(os.path.realpath(locator.root)):
            unresolved.append(
                {"code": "book_root_is_workspace", "path": str(book.path), "detail": book.book_id}
            )
            book_states[book.book_id] = {"status": "invalid"}
            continue
        nested_in = next((other for other in accepted if is_within(real_path, other.path)), None)
        if nested_in is not None:
            unresolved.append(
                {
                    "code": "book_root_overlap",
                    "path": str(book.path),
                    "detail": f"nested in {nested_in.book_id}",
                }
            )
            book_states[book.book_id] = {"status": "overlap"}
            continue
        if not book.path.is_dir():
            unresolved.append(
                {"code": "book_root_missing", "path": str(book.path), "detail": book.book_id}
            )
            book_states[book.book_id] = {"status": "missing"}
            hard_problems.append(
                {"code": "book_root_missing", "path": str(book.path), "detail": book.book_id}
            )
            accepted.append(book)
            continue
        accepted.append(book)
        book_states[book.book_id] = {"status": "ready"}

    install_root = _looks_like_install_root(locator.root)
    files: List[PlannedFile] = []

    def add_walked(root: Path, scope: str, book_id: Optional[str], scope_root: Path) -> None:
        for record in legacy.walk_files(root):
            if any(is_within(record.path, blocked) for blocked in exclude_real):
                excluded.setdefault("destination_inside_source", []).append(record.rel)
                continue
            if scope == "workspace":
                if any(is_within(record.path, book.path) for book in accepted):
                    continue
                reason = _managed_reason(locator.root, record.rel, install_root)
                if reason:
                    excluded.setdefault(reason, []).append(record.rel)
                    continue
                kind = legacy.classify_workspace_file(record.rel)
            else:
                kind = legacy.classify_book_file(record.rel)
            entry = _make_entry(
                source_path=record.path,
                rel=record.rel,
                scope=scope,
                book_id=book_id,
                kind=kind,
                file_type="file",
                length=record.length,
                mode=record.mode,
            )
            if record.is_symlink:
                entry.type = "symlink"
                entry.length = 0
                entry.mode = 0
                entry.symlink_target = record.target
                target = record.target
                if not os.path.isabs(target):
                    target = os.path.join(str(record.path.parent), target)
                target_real = Path(os.path.realpath(target))
                escaped = not is_within(target_real, scope_root)
                entry.excluded_reason = "symlink_escapes_scope" if escaped else "symlink"
                excluded.setdefault(entry.excluded_reason, []).append(entry.archive_path)
                files.append(entry)
                continue
            if entry.source_path.name.endswith(("-wal", "-shm", "-journal")):
                entry.type = (
                    "sqlite-wal"
                    if entry.source_path.name.endswith("-wal")
                    else "sqlite-shm"
                    if entry.source_path.name.endswith("-shm")
                    else "sqlite-journal"
                )
                entry.kind = "sqlite_sidecar"
            elif entry.source_path.suffix.lower() in SQLITE_SUFFIXES:
                entry.type = "sqlite"
                entry.sqlite = _sqlite_summary(entry.source_path)
                if not entry.sqlite.get("ok", False):
                    unresolved.append(
                        {
                            "code": "sqlite_unreadable",
                            "path": str(entry.source_path),
                            "detail": entry.sqlite.get("error", ""),
                        }
                    )
            if legacy.is_credential_path(entry.archive_path):
                entry.encrypted = True
            _hash_entry(entry)
            if entry.error:
                unresolved.append(
                    {"code": "file_unreadable", "path": str(entry.source_path), "detail": entry.error}
                )
                excluded.setdefault("unreadable", []).append(entry.archive_path)
                hard_problems.append(
                    {"code": "file_unreadable", "path": str(entry.source_path), "detail": entry.error}
                )
            files.append(entry)

    add_walked(locator.root, "workspace", None, locator.root)
    for book in accepted:
        if book_states.get(book.book_id, {}).get("status") != "ready":
            continue
        add_walked(book.path, "book", book.book_id, book.path)

    if require_books and not accepted:
        row = {"code": "no_books", "path": str(locator.root), "detail": ""}
        unresolved.append(row)
        # A shadow migration must never report success while importing zero
        # books; making this a hard problem lets run_shadow refuse before it
        # writes a generation or advances current.json.
        hard_problems.append(dict(row))

    root_body = locator.root / "正文"
    if root_body.is_dir():
        root_chapters = [
            path
            for path in root_body.rglob("*")
            if path.is_file() and not path.is_symlink() and path.suffix.lower() == ".md"
        ]
        if root_chapters:
            row = {
                "code": "root_chapters_unsupported",
                "path": str(root_body),
                "detail": f"{len(root_chapters)} chapter file(s) at the workspace root; register the book or move 正文/ under books/<name>/",
            }
            unresolved.append(row)
            hard_problems.append(dict(row))

    source_signature = sha256_text(
        canonical_json(
            {
                "workspace": str(locator.root),
                "files": [entry.identity() for entry in sorted(files, key=lambda item: item.archive_path)],
            }
        )
    )

    plan = Plan(
        workspace=locator.root,
        locator=locator,
        fingerprint=discover.fingerprint_workspace(locator.root, books),
        books=accepted,
        files=files,
        unresolved=unresolved,
        excluded_by_reason=excluded,
        source_signature=source_signature,
        book_states=book_states,
        hard_problems=hard_problems,
    )
    _attach_activity_counts(plan)
    return plan


def _attach_activity_counts(plan: Plan) -> None:
    """Count jobs/costs/receipts per book without mutating anything."""
    scheduler = legacy.read_scheduler(plan.workspace)
    job_counts: Dict[str, int] = {}
    for job in (scheduler.get("jobs") or {}).values():
        if not isinstance(job, dict):
            continue
        book = _match_book(plan, job.get("project"))
        if book:
            job_counts[book.book_id] = job_counts.get(book.book_id, 0) + 1
    try:
        costs = legacy.read_costs(plan.workspace / legacy.COSTS_RELATIVE) if (
            plan.workspace / legacy.COSTS_RELATIVE
        ).is_file() else {"usage_events": []}
    except legacy.LegacyReadError:
        costs = {"usage_events": []}
    cost_counts: Dict[str, int] = {}
    for row in costs.get("usage_events") or []:
        book = _match_book(plan, row.get("project"))
        if book:
            cost_counts[book.book_id] = cost_counts.get(book.book_id, 0) + 1
    publication = legacy.read_publication(plan.workspace)
    receipt_counts: Dict[str, int] = {}
    for receipt in publication.get("receipts") or []:
        payload = receipt.get("payload") or {}
        project = payload.get("project") if isinstance(payload, dict) else None
        book = _match_book(plan, project)
        if book:
            receipt_counts[book.book_id] = receipt_counts.get(book.book_id, 0) + 1
    for book in plan.books:
        state = plan.book_states.setdefault(book.book_id, {"status": "ready"})
        state["jobs"] = job_counts.get(book.book_id, 0)
        state["costs"] = cost_counts.get(book.book_id, 0)
        state["receipts"] = receipt_counts.get(book.book_id, 0)


def _match_book(plan: Plan, project: Any) -> Optional[BookRecord]:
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


def inventory_manifest(plan: Plan) -> Dict[str, Any]:
    return {
        "schema": 1,
        "kind": "inventory",
        "createdAt": utc_stamp(),
        "workspace": str(plan.workspace),
        "workspaceId": plan.workspace_id,
        "fingerprint": plan.fingerprint.to_dict(),
        "sourceSignature": plan.source_signature,
        "books": [book.to_dict() for book in plan.books],
        "files": [entry.manifest_entry() for entry in plan.entries()],
    }


def manifest_hash(manifest: Dict[str, Any]) -> str:
    """Hash the stable part of a manifest (timestamps do not affect identity)."""
    stable = {key: value for key, value in manifest.items() if key != "createdAt"}
    return sha256_text(canonical_json(stable))


def run_inventory(workspace: os.PathLike[str] | str) -> Tuple[Dict[str, Any], Plan]:
    plan = build_plan(workspace, require_books=False)
    manifest = inventory_manifest(plan)
    digest = manifest_hash(manifest)
    migration_id = stable_token(
        "migrate", plan.workspace_id, plan.fingerprint.shape_id, plan.source_signature, length=24
    )
    result = empty_result(
        fingerprint=str(plan.fingerprint), migration_id=migration_id, manifest_hash=digest
    )
    result["state"] = "inventory"
    result["bookResults"] = [plan.book_result(book) for book in plan.books]
    result["unresolved"] = list(plan.unresolved)
    result["excludedByReason"] = _excluded_counts(plan)
    result["inventory"] = {
        "workspaceId": plan.workspace_id,
        "workspace": str(plan.workspace),
        "fingerprint": plan.fingerprint.to_dict(),
        "sourceSignature": plan.source_signature,
        "files": len(plan.files),
        "bytes": sum(item.length for item in plan.files),
        "books": len(plan.books),
    }
    return normalize_result(result), plan


def _excluded_counts(plan: Plan) -> Dict[str, List[str]]:
    return {reason: sorted(set(paths)) for reason, paths in plan.excluded_by_reason.items()}


def excluded_counts(plan: Plan) -> Dict[str, List[str]]:
    return _excluded_counts(plan)
