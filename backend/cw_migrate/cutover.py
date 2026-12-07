"""Generation pointer, atomic switch and rollback drills.

The only authoritative switch is ``<workspace>/.chapterwhale/current.json``.
The single generation layout is::

    <workspace>/.chapterwhale/current.json
    <workspace>/.chapterwhale/generations/<generationId>/

Every consumer (shadow import, verify, switch, rollback) resolves a generation
through :func:`resolve_generation` so the pointer and the on-disk layout can
never disagree.  Workers are expected to read the generation + fence before
every commit and refuse to write after a switch; ``assert_writable`` is the
check they must call (wiring the application bootstrap to it is tracked by the
audit report).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cw_core.errors import Conflict, Invalid, NotFound
from cw_core.paths import is_within
from cw_core.timeutil import iso_utc, parse_iso

from . import atomic_write_bytes, atomic_write_json, sha256_file
from . import legacy

CHAPTERWHALE_DIR = ".chapterwhale"
GENERATIONS_DIR = "generations"
POINTER_NAME = "current.json"
GENERATION_META = "generation.json"
VERIFY_MARKER = "verify.json"
SHADOW_MANIFEST = "shadow-manifest.json"
ROLLBACK_EXPORT_DIR = "rollback-exports"

#: Generation ids become path components; keep the accepted alphabet and
#: length strict so ``\``, ``:``, control characters and ``.``/``..`` can
#: never be used as a path escape on any platform.
_GENERATION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_generation_id(generation_id: str) -> str:
    text = str(generation_id or "")
    if (
        not _GENERATION_ID.fullmatch(text)
        or text in (".", "..")
        or Path(text).name != text
        or "/" in text
        or "\\" in text
        or ":" in text
    ):
        raise Invalid("invalid generation id", details={"generationId": text})
    return text


def generation_layout(workspace: os.PathLike[str] | str) -> Tuple[Path, Path]:
    """Return ``(generations_dir, pointer_path)`` for one workspace."""

    base = Path(workspace) / CHAPTERWHALE_DIR
    return base / GENERATIONS_DIR, base / POINTER_NAME


def _generation_root(workspace: os.PathLike[str] | str, generation_id: str) -> Path:
    generations, _marker = generation_layout(workspace)
    return generations / validate_generation_id(generation_id)


def _fence(value: Any, default: int = 0) -> int:
    """Parse a fence, tolerating the token a shadow pointer may carry."""

    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _atomic_write(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read_pointer(workspace: os.PathLike[str] | str) -> Optional[Dict[str, Any]]:
    """Read ``current.json`` without raising on a missing/unreadable file."""

    _generations, marker = generation_layout(workspace)
    if not marker.exists():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


@dataclass
class Generation:
    generation_id: str
    root: Path
    created_utc: str
    state: str = "prepared"


def _generation_meta(root: Path) -> Dict[str, Any]:
    meta = root / GENERATION_META
    if not meta.is_file():
        return {}
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_generation(
    workspace: os.PathLike[str] | str,
    generation: Optional[str] = None,
) -> Generation:
    """Resolve one generation root, defaulting to the current pointer.

    This is the single resolver every cutover consumer must use.  ``TypeError``
    is never raised for a missing pointer: the caller gets ``NotFound`` so
    shadow/verify/switch all fail with the same error contract.
    """

    if generation is None:
        current = read_pointer(workspace)
        if current is None:
            raise NotFound("no active generation")
        generation = str(current.get("generation") or "")
    generation_id = validate_generation_id(generation)
    root = _generation_root(workspace, generation_id)
    if not root.is_dir():
        raise NotFound(f"generation {generation_id} does not exist")
    meta = _generation_meta(root)
    return Generation(
        generation_id,
        root,
        str(meta.get("createdUtc") or ""),
        str(meta.get("state") or "prepared"),
    )


def _read_verify_marker(root: Path) -> Dict[str, Any]:
    path = root / VERIFY_MARKER
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@dataclass
class _ChapterRow:
    book_id: str
    version: int
    chapter_number: int
    rel_path: str
    title: str
    sha256: str
    object_path: str


def _chapter_rows(gen_root: Path) -> List[_ChapterRow]:
    """Latest imported version per ``(book_id, rel_path)``.

    A generation whose book databases are not readable SQLite (for example a
    hand-made test fixture) contributes no rows: rollback must not guess.
    """

    rows: List[_ChapterRow] = []
    books_dir = Path(gen_root) / "books"
    if not books_dir.is_dir():
        return rows
    for book_dir in sorted((p for p in books_dir.iterdir() if p.is_dir()), key=lambda p: p.name):
        database = book_dir / "book.sqlite3"
        if not database.is_file():
            continue
        try:
            conn = legacy.connect_ro(database)
        except (legacy.LegacyReadError, OSError):
            continue
        try:
            try:
                cursor = conn.execute(
                    "SELECT version, chapter_number, rel_path, title, sha256, object_path "
                    "FROM chapters ORDER BY rel_path, version"
                )
            except sqlite3.Error:
                continue
            latest: Dict[str, _ChapterRow] = {}
            for row in cursor:
                rel_path = str(row["rel_path"])
                latest[rel_path] = _ChapterRow(
                    book_id=book_dir.name,
                    version=int(row["version"] or 0),
                    chapter_number=int(row["chapter_number"] or 0),
                    rel_path=rel_path,
                    title=str(row["title"] or ""),
                    sha256=str(row["sha256"] or ""),
                    object_path=str(row["object_path"] or ""),
                )
            rows.extend(latest.values())
        finally:
            conn.close()
    rows.sort(key=lambda item: (item.book_id, item.chapter_number, item.rel_path))
    return rows


def _visible_chapters(gen_root: Path) -> Dict[Tuple[str, str], _ChapterRow]:
    """Author-visible ``正文/*.md`` files inside one generation.

    A generation may receive writes through the book database, through the
    visible tree, or both; rollback must diff both or a file-only write would
    be silently abandoned.
    """

    out: Dict[Tuple[str, str], _ChapterRow] = {}
    roots: List[Tuple[Path, str]] = [(Path(gen_root), "")]
    books_dir = Path(gen_root) / "books"
    if books_dir.is_dir():
        roots.extend((path, path.name) for path in sorted(books_dir.iterdir()) if path.is_dir())
    for base, book_id in roots:
        body = base / "正文"
        if not body.is_dir():
            continue
        for path in sorted(body.rglob("*.md")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(base).as_posix()
            parsed = legacy.parse_chapter_name(path.name)
            number = int(parsed[0]) if parsed else 0
            title = parsed[1] if parsed else path.stem
            out[(book_id, relative)] = _ChapterRow(
                book_id=book_id,
                version=0,
                chapter_number=number,
                rel_path=relative,
                title=title,
                sha256=sha256_file(path),
                object_path=str(path),
            )
    return out


def _chapter_rows_by_key(gen_root: Path) -> Dict[Tuple[str, str], _ChapterRow]:
    """Merge database rows with visible files; either side may be newer."""

    merged: Dict[Tuple[str, str], _ChapterRow] = {
        (row.book_id, row.rel_path): row for row in _chapter_rows(gen_root)
    }
    for key, visible in _visible_chapters(gen_root).items():
        existing = merged.get(key)
        if existing is None or existing.sha256 != visible.sha256:
            merged[key] = visible
    return merged


def _table_signatures(database: Path, tables: Tuple[str, ...]) -> Dict[str, str]:
    if not database.exists():
        return {}
    conn = legacy.connect_ro(database)
    signatures = {}
    try:
        existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in sorted(existing.intersection(tables)):
            digest = hashlib.sha256()
            # Import timestamps and migration ownership vary between equivalent generations.
            cols = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')
                    if row[1] not in ("created_at", "migration_id")]
            columns = ", ".join('"' + col.replace('"', '""') + '"' for col in cols)
            for row in conn.execute(f'SELECT {columns} FROM "{table}" ORDER BY {columns}'):
                digest.update(json.dumps(list(row), ensure_ascii=True).encode() + b"\n")
            signatures[table] = digest.hexdigest()
    finally:
        conn.close()
    return signatures


def _changed_nonchapter_state(current: Path, target: Path) -> List[str]:
    changed = []
    book_dbs = {path.relative_to(root) for root in (current, target)
                for path in (root / "books").glob("*/book.sqlite3")}
    for rel in [Path("workspace.sqlite3"), *sorted(book_dbs)]:
        a, b = current / rel, target / rel
        if (a.is_file() and b.is_file() and not any(Path(str(p) + "-wal").exists() for p in (a, b))
                and sha256_file(a) == sha256_file(b)):
            continue
        tables = (("books", "book_aliases", "book_paths", "jobs", "accounts", "costs", "publication_receipts")
                  if rel.name == "workspace.sqlite3"
                  else ("resources", "facts", "drafts", "annotations", "legacy_databases"))
        try:
            left, right = _table_signatures(a, tables), _table_signatures(b, tables)
        except (sqlite3.Error, legacy.LegacyReadError, ValueError, OSError, TypeError) as exc:
            raise Conflict("cannot verify rollback database", details={"path": rel.as_posix()}) from exc
        changed.extend(f"{rel.as_posix()}:{t}" for t in sorted(left.keys() | right.keys())
                       if left.get(t) != right.get(t))

    def resources(root: Path):
        files = {}
        for base in [root, *(root / "books").glob("*")]:
            if base.is_symlink():
                raise Conflict("cannot verify linked rollback book")
            for folder in ("大纲", "设定", "设定集", ".webnovel"):
                directory = base / folder
                if directory.is_symlink():
                    raise Conflict("cannot verify linked rollback resource")
                for item in legacy.walk_files(directory):
                    if item.is_symlink:
                        raise Conflict("cannot verify linked rollback resource")
                    files[item.path.relative_to(root).as_posix()] = sha256_file(item.path)
        return files

    left, right = resources(current), resources(target)
    changed.extend(k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k))
    return changed


def _unmerged_chapters(current_root: Path, target_root: Path) -> List[Dict[str, Any]]:
    """Chapters present/updated in ``current_root`` but absent from the target."""

    target = _chapter_rows_by_key(target_root)
    unmerged: List[Dict[str, Any]] = []
    for key, row in sorted(
        _chapter_rows_by_key(current_root).items(),
        key=lambda item: (item[1].book_id, item[1].chapter_number, item[1].rel_path),
    ):
        existing = target.get(key)
        if existing is not None and existing.sha256 == row.sha256:
            continue
        unmerged.append(
            {
                "bookId": row.book_id,
                "chapterNumber": row.chapter_number,
                "relPath": row.rel_path,
                "title": row.title,
                "sha256": row.sha256,
                "objectPath": row.object_path,
                "status": "new" if existing is None else "modified",
            }
        )
    return unmerged


def _export_unmerged_chapters(
    source_root: Path,
    destination: Path,
    unmerged: List[Dict[str, Any]],
    *,
    source_generation: str,
    target_generation: str,
    clock,
) -> Dict[str, Any]:
    """Materialise the abandoned generation's chapters as legacy-style files."""

    exported: List[Dict[str, Any]] = []
    for row in unmerged:
        relative = legacy.safe_relpath(str(row.get("relPath") or ""))
        source_object = Path(str(row.get("objectPath") or ""))
        object_path = source_object if source_object.is_absolute() else Path(source_root) / source_object
        if not is_within(object_path, Path(source_root)):
            exported.append({**row, "exported": False, "error": "object outside generation"})
            continue
        if not object_path.is_file():
            exported.append({**row, "exported": False, "error": "object missing"})
            continue
        target = Path(destination) / "books" / str(row["bookId"]) / relative
        atomic_write_bytes(target, object_path.read_bytes(), mode=0o644)
        exported.append({**row, "exported": True, "path": str(target)})
    receipt = {
        "schema": 1,
        "kind": "rollback-export",
        "sourceGeneration": source_generation,
        "targetGeneration": target_generation,
        "destination": str(destination),
        "files": exported,
        "exportedUtc": iso_utc(clock.now()),
    }
    atomic_write_json(Path(destination) / "rollback-export.json", receipt)
    return receipt


class GenerationManager:
    def __init__(self, workspace: Path, clock) -> None:
        self.workspace = Path(workspace)
        self.generations, self.marker = generation_layout(self.workspace)
        self.clock = clock

    # -- read -------------------------------------------------------------
    def current(self) -> Optional[Dict[str, Any]]:
        if not self.marker.exists():
            return None
        try:
            data = json.loads(self.marker.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Conflict(f"current.json is unreadable: {exc}") from exc
        if not isinstance(data, dict):
            raise Conflict("current.json is not an object")
        return data

    def require_current(self) -> Dict[str, Any]:
        current = self.current()
        if current is None:
            raise NotFound("no active generation")
        return current

    def resolve(self, generation: Optional[str] = None) -> Generation:
        return resolve_generation(self.workspace, generation)

    def list_generations(self) -> List[Generation]:
        if not self.generations.is_dir():
            return []
        out = []
        for path in sorted(self.generations.iterdir()):
            if not path.is_dir() or not _GENERATION_ID.fullmatch(path.name):
                continue
            meta = _generation_meta(path)
            out.append(
                Generation(
                    path.name,
                    path,
                    str(meta.get("createdUtc") or ""),
                    str(meta.get("state") or "prepared"),
                )
            )
        return out

    # -- write ------------------------------------------------------------
    def prepare(self, generation_id: str) -> Generation:
        generation_id = validate_generation_id(generation_id)
        root = self.generations / generation_id
        root.mkdir(parents=True, exist_ok=True)
        meta = root / GENERATION_META
        if not meta.exists():
            _atomic_write(
                meta,
                {
                    "generationId": generation_id,
                    "createdUtc": iso_utc(self.clock.now()),
                    "state": "prepared",
                },
            )
        return Generation(generation_id, root, iso_utc(self.clock.now()))

    def verify_ready(self, generation_id: str) -> Dict[str, Any]:
        """Recompute every binding recorded in ``verify.json``.

        A marker is only accepted when the generation still contains exactly
        the source signature, shadow manifest bytes and workspace database
        bytes that were verified.  A stale or hand-written state-only marker
        (the previous format) is rejected.
        """

        generation_id = validate_generation_id(generation_id)
        root = self.generations / generation_id
        if not root.is_dir():
            raise NotFound(f"generation {generation_id} does not exist")
        report = _read_verify_marker(root)
        missing: List[str] = []
        if not (root / "workspace.sqlite3").exists():
            missing.append("workspace.sqlite3")
        books = root / "books"
        if not (books.is_dir() and any(books.iterdir())):
            if not (report.get("allowEmpty") is True and books.is_dir()):
                missing.append("books/")
        if not report:
            missing.append(VERIFY_MARKER)
        else:
            if report.get("state") not in ("verified", "shadow-verified"):
                missing.append("verify.json:state")
            if report.get("generation") not in (None, "", generation_id):
                missing.append("verify.json:generation")
            if not str(report.get("sourceSignature") or ""):
                missing.append("verify.json:sourceSignature")
            if not str(report.get("verifiedUtc") or ""):
                missing.append("verify.json:verifiedUtc")
            else:
                try:
                    verified_at = parse_iso(str(report["verifiedUtc"])).timestamp()
                except ValueError:
                    missing.append("verify.json:verifiedUtc")
                else:
                    verify_path = root / VERIFY_MARKER
                    newest = max(
                        (
                            item.stat().st_mtime
                            for item in root.rglob("*")
                            if item.is_file() and item != verify_path
                        ),
                        default=0.0,
                    )
                    # One second of tolerance for filesystems with coarse
                    # mtimes; anything newer means the generation changed after
                    # the verify marker was written.
                    if newest > verified_at + 1.0:
                        missing.append("verify.json:stale")
            manifest_path = root / SHADOW_MANIFEST
            if not manifest_path.is_file():
                missing.append(SHADOW_MANIFEST)
            else:
                actual_manifest_sha = sha256_file(manifest_path)
                if str(report.get("shadowManifestSha256") or "") != actual_manifest_sha:
                    missing.append("verify.json:shadowManifestSha256")
                else:
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        manifest = {}
                    if not isinstance(manifest, dict):
                        manifest = {}
                    if str(report.get("sourceSignature") or "") != str(
                        manifest.get("sourceSignature") or ""
                    ):
                        missing.append("verify.json:sourceSignature")
        if (root / "workspace.sqlite3").is_file() and report:
            if str(report.get("workspaceDbSha256") or "") != sha256_file(root / "workspace.sqlite3"):
                missing.append("verify.json:workspaceDbSha256")
        if missing:
            raise Invalid("generation is not ready to switch", details={"missing": missing})
        return {
            "generationId": generation_id,
            "ready": True,
            "verifiedUtc": report.get("verifiedUtc"),
            "shadowManifestSha256": report.get("shadowManifestSha256"),
            "workspaceDbSha256": report.get("workspaceDbSha256"),
        }

    def switch(self, generation_id: str, *, expected_fence: Optional[int] = None) -> Dict[str, Any]:
        self.verify_ready(generation_id)
        current = self.current()
        fence = _fence((current or {}).get("fence", 0))
        if expected_fence is not None and fence != int(expected_fence):
            raise Conflict("generation fence changed", details={"fence": fence})
        previous = (current or {}).get("generation")
        history = list((current or {}).get("history") or [])
        if previous and previous != generation_id:
            history.append({"generation": previous, "switchedAt": iso_utc(self.clock.now())})
        payload = {
            "schema": 1,
            "generation": generation_id,
            "fence": fence + 1,
            "previous": previous,
            "history": history[-10:],
            "updatedUtc": iso_utc(self.clock.now()),
        }
        _atomic_write(self.marker, payload)
        return payload

    def _rollback_target(self, generation_id: str) -> Generation:
        generation_id = validate_generation_id(generation_id)
        root = self.generations / generation_id
        if not root.is_dir():
            raise NotFound(f"generation {generation_id} does not exist")
        missing: List[str] = []
        if not (root / "workspace.sqlite3").is_file():
            missing.append("workspace.sqlite3")
        if not (root / "books").is_dir():
            missing.append("books/")
        report = _read_verify_marker(root)
        if not report:
            missing.append(VERIFY_MARKER)
        elif report.get("state") not in ("verified", "shadow-verified"):
            missing.append("verify.json:state")
        if missing:
            raise Invalid("rollback target is not a complete generation", details={"missing": missing})
        self.verify_ready(generation_id)
        return Generation(generation_id, root, str(_generation_meta(root).get("createdUtc") or ""))

    def rollback(
        self,
        *,
        to_generation: Optional[str] = None,
        expected_fence: Optional[int] = None,
        export_unmerged: bool = False,
        export_root: Optional[os.PathLike[str] | str] = None,
    ) -> Dict[str, Any]:
        """Switch back without silently abandoning post-switch chapters.

        New or modified chapters in the generation being abandoned are either
        exported (``export_unmerged=True``) or the rollback is refused with the
        exact chapter list, so an author can never lose a chapter to a
        rollback undetected.
        """

        current = self.require_current()
        if expected_fence is not None and _fence(current["fence"]) != int(expected_fence):
            raise Conflict("generation fence changed", details={"fence": current["fence"]})
        target = to_generation or current.get("previous")
        if not target:
            raise Conflict("no previous generation recorded; restore from backup instead")
        target_generation = self._rollback_target(str(target))
        current_generation = validate_generation_id(str(current["generation"]))
        current_root = self.generations / current_generation
        state_changes = _changed_nonchapter_state(current_root, target_generation.root)
        if state_changes:
            raise Conflict("rollback needs an explicit merge of changed data",
                           details={"target": target_generation.generation_id, "unmergedState": state_changes})
        unmerged = _unmerged_chapters(current_root, target_generation.root)
        export_receipt: Optional[Dict[str, Any]] = None
        if unmerged:
            if not export_unmerged:
                raise Conflict(
                    "rollback would abandon chapters written after the switch",
                    details={"target": target_generation.generation_id, "unmergedChapters": unmerged},
                )
            if export_root is not None:
                destination = Path(export_root)
                if destination.exists() and any(destination.iterdir()):
                    raise Invalid("rollback export destination must be empty")
            else:
                stamp = iso_utc(self.clock.now()).replace(":", "").replace("-", "")
                destination = self.workspace / CHAPTERWHALE_DIR / ROLLBACK_EXPORT_DIR / stamp
                if destination.exists():
                    suffix = 1
                    while (destination.parent / f"{stamp}-{suffix}").exists():
                        suffix += 1
                    destination = destination.parent / f"{stamp}-{suffix}"
            export_receipt = _export_unmerged_chapters(
                current_root,
                destination,
                unmerged,
                source_generation=current_generation,
                target_generation=target_generation.generation_id,
                clock=self.clock,
            )
        entry: Dict[str, Any] = {
            "generation": current["generation"],
            "rolledBackAt": iso_utc(self.clock.now()),
        }
        if unmerged:
            entry["unmergedChapters"] = unmerged
            entry["export"] = export_receipt
        payload = {
            "schema": 1,
            "generation": target_generation.generation_id,
            "fence": _fence(current["fence"]) + 1,
            "previous": current["generation"],
            "history": list(current.get("history") or []) + [entry],
            "updatedUtc": iso_utc(self.clock.now()),
            "rolledBack": True,
        }
        _atomic_write(self.marker, payload)
        return payload

    def assert_writable(self, generation_id: str, fence: int) -> None:
        current = self.require_current()
        if current["generation"] != generation_id or _fence(current["fence"]) != int(fence):
            raise Conflict(
                "generation or fence changed; stop writing",
                details={
                    "current": current,
                    "expected": {"generation": generation_id, "fence": fence},
                },
            )


def export_legacy_copy(generation_root: Path, destination: Path, *, clock) -> Dict[str, Any]:
    """Copy author-visible chapters/outline/settings into a legacy-compatible tree.

    New-only data (sessions, grants, approvals) stays in the generation; this is
    what an old build can open after a rollback.
    """

    import shutil

    source = Path(generation_root)
    target = Path(destination)
    if target.exists() and any(target.iterdir()):
        raise Invalid("export destination must be empty")
    target.mkdir(parents=True, exist_ok=True)
    copied: List[str] = []
    for relative in ("正文", "大纲", "设定", "设定集"):
        folder = source / relative
        if folder.is_dir():
            shutil.copytree(folder, target / relative)
            copied.append(relative)
    books = source / "books"
    if books.is_dir():
        for book in books.iterdir():
            for relative in ("正文", "大纲", "设定", "设定集"):
                folder = book / relative
                if folder.is_dir():
                    shutil.copytree(folder, target / book.name / relative)
                    copied.append(f"{book.name}/{relative}")
    report = {
        "destination": str(target),
        "copied": copied,
        "exportedUtc": iso_utc(clock.now()),
        "source": str(source),
    }
    _atomic_write(target / "legacy-export.json", report)
    return report
