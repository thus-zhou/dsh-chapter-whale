"""自由直写：临时草稿、正式版本、作者定稿与章节编辑闭环。

This module is the single write gate for ``正文/*.md`` used by the new
workbench.  It composes the existing building blocks instead of duplicating
them:

* :mod:`integration.chapter_versions` owns version identity, byte-exact
  restore and the commit marker;
* :mod:`integration.workbench_db` owns drafts, ``draft_epoch`` and
  ``idempotency_keys``;
* :mod:`integration.transaction_journal` owns cross-file atomic writes and the
  Windows path/rename protections;
* :mod:`integration.invalidation` is triggered once by the version layer;
* :mod:`integration.text_checks` / ``style_rules`` / ``style_stats`` power the
  zero-cost local quick check.

No model call happens here except the explicit, non-blocking memory preview.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sqlite3
import stat
import threading
import time
import unicodedata
import uuid
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fanqie_auto_publish import publication_safety as safety
from integration import chapter_versions as versions
from integration import lock_manager, workbench_db as wb

MAX_CONTENT_BYTES = 200 * 1024
MAX_TITLE_CHARS = 120
MAX_IMPORT_BYTES = 8 * 1024 * 1024
_TRASH = "trash"
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                     *(f"LPT{i}" for i in range(1, 10))}
_WINDOWS_BAD = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_OP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
_CHAPTER_HEADING = re.compile(
    r"^\s*(?:第\s*([0-9０-９零〇一二三四五六七八九十百千]+)\s*[章节回]|Chapter\s+(\d+))[ \t　]*(.*)$",
    re.IGNORECASE | re.MULTILINE,
)


class ChapterError(RuntimeError):
    def __init__(self, code: str, *, status: int = 400, detail: Optional[Dict[str, Any]] = None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.detail = detail or {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_lf(text: str) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def _body_digest(text: str) -> str:
    return safety.body_digest(_normalize_lf(text))


def _raw_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _strip_bom(text: str) -> str:
    return text[1:] if text.startswith("\ufeff") else text


def _decode(data: bytes) -> str:
    return _strip_bom(data.decode("utf-8", errors="replace"))


def _count_words(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def _windows_name_problem(name: str) -> Optional[str]:
    raw = unicodedata.normalize("NFC", str(name or ""))
    if not raw or raw.endswith((" ", ".")):
        return "trailing_space_or_dot"
    if _WINDOWS_BAD.search(raw):
        return "invalid_character"
    stem = raw.split(".")[0].strip().upper()
    if stem in _WINDOWS_RESERVED:
        return "windows_reserved_name"
    return None


def _validate_title(title: str) -> str:
    value = unicodedata.normalize("NFC", str(title or "")).strip()
    if len(value) > MAX_TITLE_CHARS:
        raise ChapterError("title_too_long")
    if "\x00" in value or any(ord(ch) < 32 for ch in value):
        raise ChapterError("invalid_title")
    problem = _windows_name_problem(value)
    if problem:
        raise ChapterError(f"invalid_title:{problem}")
    return value


def _validate_title_for_chapter(chapter: int, title: str) -> str:
    """Validate characters *and* the final UTF-8 filename byte budget."""
    value = _validate_title(title)
    try:
        versions.validate_chapter_filename(int(chapter), value, with_temporary=True)
    except versions.VersionConflict as exc:
        raise ChapterError(str(exc) or "title_too_long_for_filesystem", status=400) from None
    return value


def _validate_op_id(value: Any) -> str:
    text = str(value or "")
    if text and not _OP_ID_RE.fullmatch(text):
        raise ChapterError("invalid_op_id")
    return text


def _validate_content(content: str) -> str:
    if not isinstance(content, str):
        raise ChapterError("content_required")
    if "\x00" in content:
        raise ChapterError("invalid_content")
    text = _normalize_lf(content)
    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ChapterError("invalid_content") from exc
    if len(encoded) > MAX_CONTENT_BYTES:
        raise ChapterError("content_too_large", status=413)
    return text


def _receipts_path(project) -> Path:
    return Path(project) / ".webnovel" / "writer_receipts.json"


def _read_receipts(project) -> Dict[str, Any]:
    path = _receipts_path(project)
    if not path.is_file():
        return {}
    try:
        value = safety.read_json_strict(path)
    except (OSError, ValueError, safety.PublicationBlocked) as exc:
        raise ChapterError("receipts_corrupt", status=409) from exc
    if not isinstance(value, dict):
        raise ChapterError("receipts_corrupt", status=409)
    return value


def _update_receipts(project, mutate) -> None:
    """Read-latest → mutate → write under ``receipts.lock``.

    Never rewrite the table from a stale snapshot: a concurrent
    ``author_confirm`` for another chapter must survive a delete (A-P2-14).
    """
    path = _receipts_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.parent / "receipts.lock"
    with safety.file_lock(lock):
        latest = _read_receipts(project)
        mutate(latest)
        safety.atomic_json(path, latest)


def _write_receipts(project, receipts: Dict[str, Any]) -> None:
    _update_receipts(project, lambda latest: latest.update(receipts))


@contextmanager
def _locked(project, chapter: int, *, op_id: Optional[str] = None, action: str = "chapter_save",
            attempt_id: Optional[str] = None):
    folder = Path(project) / ".webnovel" / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with safety.file_lock(folder / f"chapter-{int(chapter):04d}.lock"):
            yield
    except Exception as exc:
        if op_id:
            try:
                wb.idempotency_fail(project, actor="author",
                                    project_id=str(Path(project).resolve()),
                                    action=action, op_id=op_id, attempt_id=attempt_id)
            except Exception:
                pass
        if exc.__class__.__name__ == "PublicationBlocked":
            raise ChapterError("file_in_use_retry", status=409) from None
        raise


def _git_bytes(path: Optional[Path]) -> Optional[bytes]:
    if path is None or not Path(path).is_file():
        return None
    return Path(path).read_bytes()


def _published_state(project, chapter: int, *, fail_closed: bool = False) -> Dict[str, Any]:
    """Read-only publication snapshot for one chapter (never mutates queue).

    审计 P1-A01 / E-01F：破坏性操作（删除/拆分/合并）必须 ``fail_closed=True``，
    回执损坏或为非对象 JSON 时直接抛 409 ``receipts_corrupt``，绝不降级成未发布。
    """
    corrupt = False
    try:
        all_receipts = _read_receipts(project)
        raw_entry = all_receipts.get(str(int(chapter)))
    except ChapterError as exc:
        if fail_closed:
            raise ChapterError("receipts_corrupt", status=409) from exc
        corrupt = True
        raw_entry = None
    if raw_entry is not None and not isinstance(raw_entry, dict):
        if fail_closed:
            raise ChapterError("receipts_corrupt", status=409)
        corrupt = True
        receipts: Dict[str, Any] = {}
    else:
        receipts = raw_entry or {}
    publish = receipts.get("publish")
    pending = receipts.get("publish_pending")
    if any(value is not None and not isinstance(value, dict) for value in (publish, pending)):
        if fail_closed:
            raise ChapterError("receipts_corrupt", status=409)
        corrupt = True
    if corrupt:
        return {
            "status": "unknown_receipts_corrupt",
            "published_sha256": None,
            "local_diverged": False,
        }
    published_sha = receipts.get("published_sha256") or (publish or {}).get("sha256")
    status = "published" if published_sha else ("staged" if pending or receipts.get("staged_at") else "unpublished")
    try:
        disk = versions.file_sha256(versions.chapter_path(project, chapter))
    except versions.VersionConflict:
        # Duplicate chapter files must not turn a committed save into a 500;
        # the reconciliation result already reports the title conflict.
        disk = None
    return {
        "status": status,
        "published_sha256": published_sha,
        "local_diverged": bool(published_sha and disk and published_sha != disk),
    }


def _review_state(project, chapter: int, *, path: Optional[Path] = None) -> Dict[str, Any]:
    try:
        receipts = _read_receipts(project).get(str(int(chapter))) or {}
    except ChapterError:
        receipts = {}
    review = receipts.get("review") if isinstance(receipts, dict) else None
    if not isinstance(review, dict):
        review = {}
    if path is None:
        path = versions.chapter_path(project, chapter)
    disk_sha = versions.file_sha256(path)
    meta = versions.current_version(project, chapter)
    confirmed = review.get("review_decision") == "author_confirmed" and review.get("author_confirmed") is True
    try:
        current_digest = safety.body_digest(_decode(path.read_bytes())) if path and path.is_file() else ""
    except (OSError, ValueError):
        current_digest = ""
    eligible = False
    if review and current_digest:
        try:
            eligible = bool(safety.review_eligible(review, current_digest, project, chapter))
        except (OSError, ValueError):
            eligible = False
    decision = review.get("review_decision")
    eligible_decisions = {"pass", "human_approved", "author_confirmed", "waived_by_author_rule", "waived_by_E"}
    return {
        "reviewed": bool(eligible),
        "human_review_required": decision == "needs_human_review",
        "author_confirmed": confirmed,
        "confirmed_version_id": review.get("confirmed_version_id"),
        "confirmed_title": review.get("confirmed_title"),
        "review_status": decision,
        "auto_review_count": review.get("auto_review_count", 0),
        "publish_eligible": bool(eligible),
        "stale": bool(decision in eligible_decisions and not eligible),
        "current_version_id": (meta or {}).get("version_id"),
        "disk_sha256": disk_sha,
    }


def _readable_chapter_path(project, chapter: int) -> Tuple[Optional[Path], List[str]]:
    """Pick a read-only snapshot when two files claim one chapter number.

    A rename race can leave ``第1章-新.md`` and ``第1章-旧.md``; every
    ``chapter_path`` caller then raises 409, which made the whole chapter
    unreadable until manual cleanup (A-P3-10).  Reads prefer the file the
    index says is current, else the newest one, and report the duplicates.
    """
    try:
        return versions.chapter_path(project, chapter), []
    except versions.VersionConflict as exc:
        if str(exc) != "duplicate_chapter_files":
            raise
    folder = versions.body_dir(project)
    files: List[Path] = []
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() != ".md":
                continue
            parsed = versions.parse_chapter_name(path.name)
            if parsed and parsed[0] == int(chapter) and path.is_file() and not path.is_symlink():
                files.append(path)
    if not files:
        raise versions.VersionConflict("duplicate_chapter_files")
    entry = (versions.load_index(project)["chapters"].get(str(int(chapter))) or {})
    current = entry.get("current")
    if current:
        for path in files:
            if versions.file_sha256(path) == current:
                return path, [item.name for item in files]
    return max(files, key=lambda item: item.stat().st_mtime), [item.name for item in files]


def chapter_state(project, chapter: int, *, include_draft: bool = True) -> Dict[str, Any]:
    chapter = int(chapter)
    if chapter <= 0:
        raise ChapterError("chapter_invalid", status=404)
    path, duplicate_files = _readable_chapter_path(project, chapter)
    if path is None:
        raise ChapterError("chapter_missing", status=404)
    raw = path.read_bytes()
    title = versions.parse_chapter_name(path.name)[1] if versions.parse_chapter_name(path.name) else ""
    text = _decode(raw)
    meta = versions.current_version(project, chapter)
    draft = wb.get_draft(project, chapter) if include_draft else None
    try:
        from integration import annotations
        summary = annotations.summary(project, chapter)
    except Exception:
        summary = {"open_count": 0, "proposed_count": 0, "pending_previews": 0}
    payload = {
        "id": chapter,
        "chapter_uid": wb.chapter_uid(project, chapter),
        "title": title,
        "content": text,
        "words": _count_words(text),
        "sha256": _raw_sha(raw),
        "content_sha256": _raw_sha(raw),
        "body_digest": _body_digest(text),
        "version_id": (meta or {}).get("version_id"),
        "version_seq": (meta or {}).get("version_seq") or (meta or {}).get("seq"),
        "version_source": (meta or {}).get("source"),
        "review_state": _review_state(project, chapter, path=path),
        "publication": _published_state(project, chapter),
        "annotations_summary": summary,
    }
    if duplicate_files:
        payload["duplicate_chapter_files"] = duplicate_files
        payload["duplicate_chapter_files_used"] = path.name
    if include_draft:
        epoch = (draft or {}).get("draft_epoch")
        if epoch is None:
            epoch = wb.draft_epoch(project, chapter)
        base_id = (draft or {}).get("base_version_id") or (draft or {}).get("base_content_sha256")
        base_content = None
        if draft and base_id:
            try:
                base_content = versions.read_version(project, chapter, str(base_id))["text"]
            except Exception:
                base_content = None
        payload["draft"] = {
            "exists": bool(draft),
            "draft_id": (draft or {}).get("draft_id"),
            "draft_epoch": epoch,
            "draft_revision": (draft or {}).get("draft_revision"),
            "base_version_id": (draft or {}).get("base_version_id"),
            "base_sha256": (draft or {}).get("base_content_sha256"),
            "base_content_sha256": (draft or {}).get("base_content_sha256"),
            "base_content": base_content,
            "title": (draft or {}).get("title"),
            "content": (draft or {}).get("content"),
            "cursor": (draft or {}).get("cursor", {}),
            "updated_at": (draft or {}).get("updated_at"),
            "stale": bool(draft and meta and draft.get("base_version_id")
                          and draft.get("base_version_id") not in {meta.get("version_id"), meta.get("sha256")}),
        }
    # v0.7.5 兼容顶层字段
    payload.update({"reviewed": payload["review_state"]["reviewed"],
                    "human_review_required": payload["review_state"]["human_review_required"],
                    "review_status": payload["review_state"]["review_status"],
                    "auto_review_count": payload["review_state"]["auto_review_count"]})
    return payload


def _drop_draft_doc(project, chapter: int, draft_id: Optional[str]) -> None:
    if not draft_id:
        return
    try:
        wb.drop_document(project, f"draft:{int(chapter)}:{draft_id}")
    except Exception:
        pass


def save_draft(project, chapter: int, data: Dict[str, Any]) -> Dict[str, Any]:
    chapter = int(chapter)
    previous = wb.get_draft(project, chapter)
    title = _validate_title(data.get("title", ""))
    content = _validate_content(data.get("content", ""))
    try:
        draft = wb.save_draft(
            project, chapter, title=title, content=content,
            base_version_id=data.get("base_version_id"),
            base_content_sha256=data.get("base_content_sha256"),
            expected_draft_id=data.get("expected_draft_id"),
            expected_draft_epoch=int(data.get("expected_draft_epoch") or 0),
            expected_draft_revision=int(data.get("expected_draft_revision") or 0),
            client_session_id=str(data.get("client_session_id") or ""),
            cursor=data.get("cursor") if isinstance(data.get("cursor"), dict) else {},
        )
    except wb.DraftConflict as exc:
        current = exc.current or wb.get_draft(project, chapter) or {}
        raise ChapterError("draft_conflict", status=409, detail={
            "current_draft": {k: current.get(k) for k in
                              ("draft_id", "draft_epoch", "draft_revision", "title", "content",
                               "base_version_id", "base_content_sha256", "updated_at")},
            "message": "草稿已在其他窗口更新，请比对后保存",
        }) from None
    try:
        wb.index_document(project, doc_key=f"draft:{chapter}:{draft['draft_id']}", kind="draft",
                          chapter_id=chapter, title=title, content=content)
    except Exception:
        pass
    if previous and previous.get("draft_id") != draft.get("draft_id"):
        _drop_draft_doc(project, chapter, previous.get("draft_id"))
    return {"status": "saved", "chapter_id": chapter, "draft": draft}


def discard_draft(project, chapter: int, *, draft_id: Optional[str] = None) -> Dict[str, Any]:
    chapter = int(chapter)
    draft = wb.get_draft(project, chapter)
    if not draft:
        return {"status": "discarded", "deleted": False, "chapter_id": chapter}
    try:
        result = wb.delete_draft(project, chapter, draft_id=draft_id or draft.get("draft_id"))
    except wb.DraftConflict as exc:
        raise ChapterError("draft_conflict", status=409, detail={"current_draft": exc.current}) from None
    try:
        from integration import annotations
        reverted = annotations.revert_draft_hunks(project, chapter, draft.get("draft_id"))
        revert_error = None
    except Exception as exc:
        # The draft was discarded; a failed hunk reset must be visible to the
        # caller instead of silently leaving applied_to_draft behind (A-P3-18).
        reverted = []
        revert_error = f"{type(exc).__name__}: {str(exc)[:120]}"
    _drop_draft_doc(project, chapter, draft.get("draft_id"))
    return {"status": "discarded", "chapter_id": chapter, **result,
            "reverted_hunks": reverted, "revert_error": revert_error}


def _idempotent(project, action: str, op_id: str,
                params: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not op_id:
        raise ChapterError("op_id_required")
    result = wb.idempotency_begin(project, actor="author", project_id=str(Path(project).resolve()),
                                  action=action, op_id=op_id, params=params)
    if result["status"] == "mismatch":
        raise ChapterError("op_id_params_mismatch", status=409)
    if result["status"] == "completed":
        return result.get("response"), None
    if result["status"] == "in_progress":
        raise ChapterError("op_in_progress", status=409, detail={"message": "同一操作正在执行，请稍候"})
    return None, result["attempt_id"]


def _finish(project, action: str, op_id: str, response: Dict[str, Any], *,
            expected_completed_json: Optional[str] = None, attempt_id: Optional[str] = None) -> bool:
    """Best-effort completion; the body commit already succeeded.

    A SQLite busy/disk failure here must not turn a committed save into an
    error response (A-P2-1); retries recover the response from the commit
    marker instead.
    """
    try:
        return wb.idempotency_complete(
            project, actor="author", project_id=str(Path(project).resolve()), action=action,
            op_id=op_id, response=response, expected_completed_json=expected_completed_json,
            attempt_id=attempt_id,
        )
    except Exception:
        return False


def _commit_record(project, op_id: str) -> Optional[Dict[str, Any]]:
    if not op_id:
        return None
    try:
        record = versions._load_commit(project, op_id)
    except versions.VersionError:
        return None
    return record if isinstance(record, dict) else None


def _chapter_matches(project, chapter: int, sha: str) -> bool:
    """True only when body and index still carry exactly ``sha``."""
    try:
        return (versions.file_sha256(versions.chapter_path(project, chapter)) == sha
                and (versions.load_index(project)["chapters"].get(str(int(chapter))) or {})
                .get("current") == sha)
    except (versions.VersionError, OSError):
        return False


def _recover_soft_response(project, action: str, op_id: str,
                           params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Rebuild a completed response for an optional-``op_id`` operation.

    Soft operations have no commit-marker equivalent for their bookkeeping;
    a failed ``idempotency_complete`` used to leave the key ``in_progress``
    (immediate retry 409) and a TTL retry re-ran an operation whose business
    state had already changed (A-P2-01).  Only an authoritative, on-disk fact
    may produce a response here; otherwise ``None`` keeps the normal path.
    """
    if not op_id:
        return None
    try:
        if action == "chapter_new":
            record = _commit_record(project, op_id)
            if (not record or record.get("state") != "committed"
                    or str(record.get("action") or "chapter_new") != "chapter_new"):
                return None
            chapter = int(record.get("chapter_id") or 0)
            sha = str(record.get("content_sha256") or "")
            if chapter <= 0 or not sha or not _chapter_matches(project, chapter, sha):
                return None
            if params.get("title") and (versions.normalize_title(str(params["title"]))
                                        != versions.normalize_title(str(record.get("title") or ""))):
                return None
            if params.get("content") is not None:
                expected = _raw_sha(str(params["content"]).encode("utf-8"))
                if expected != sha:
                    return None
            return {"status": "created", "chapter_id": chapter,
                    "chapter_uid": wb.chapter_uid(project, chapter),
                    "title": record.get("title") or "", "version_id": record.get("version_id"),
                    "sha256": sha}
        if action == "chapter_delete":
            for entry in _trash_entries(project):
                if str(entry.get("op_id") or "") != op_id:
                    continue
                if params.get("chapter") and int(entry.get("chapter_id") or 0) != int(params["chapter"]):
                    continue
                return {"status": "deleted", "chapter_id": int(entry.get("chapter_id") or 0),
                        "trash_entry": entry.get("entry"),
                        "archived_to": str(Path(project) / ".webnovel" / _TRASH / str(entry.get("entry"))),
                        "warnings": []}
            return None
        if action == "chapter_split":
            record_a = _commit_record(project, op_id + "-a")
            record_b = _commit_record(project, op_id + "-b")
            if (not record_a or not record_b
                    or record_a.get("state") != "committed"
                    or record_b.get("state") != "committed"):
                return None
            chapter = int(record_a.get("chapter_id") or 0)
            sha_a = str(record_a.get("content_sha256") or "")
            sha_b = str(record_b.get("content_sha256") or "")
            if (chapter <= 0 or not _chapter_matches(project, chapter, sha_a)
                    or not _chapter_matches(project, chapter + 1, sha_b)):
                return None
            return {"status": "split", "chapter_id": chapter, "new_chapter_id": chapter + 1,
                    "first_version_id": record_a.get("version_id"),
                    "second_version_id": record_b.get("version_id")}
        if action == "chapter_merge":
            record = _commit_record(project, op_id + "-merge")
            if not record or record.get("state") != "committed":
                return None
            chapter = int(record.get("chapter_id") or 0)
            sha = str(record.get("content_sha256") or "")
            if chapter <= 0 or not _chapter_matches(project, chapter, sha):
                return None
            dropped = None
            trash_entry = None
            for entry in _trash_entries(project):
                if str(entry.get("op_id") or "") == op_id + "-drop":
                    dropped = int(entry.get("chapter_id") or 0)
                    trash_entry = entry.get("entry")
                    break
            if dropped is None:
                return None
            return {"status": "merged", "chapter_id": chapter,
                    "dropped_chapter_id": dropped, "version_id": record.get("version_id"),
                    "trash_entry": trash_entry}
        if action == "trash_restore":
            entry = str(params.get("entry") or "")
            if not entry or entry in {".", ".."} or not re.fullmatch(r"[0-9A-Za-z._-]+", entry):
                return None
            manifest_path = Path(project) / ".webnovel" / _TRASH / entry / "manifest.json"
            if not manifest_path.is_file():
                return None
            manifest = safety.read_json_strict(manifest_path)
            if (not isinstance(manifest, dict)
                    or str(manifest.get("restore_op_id") or "") != op_id
                    or not manifest.get("restored_at")):
                return None
            return {"status": "restored", "entry": entry,
                    "chapter_id": int(manifest.get("restored_chapter_id") or 0),
                    "chapter_uid": manifest.get("restored_chapter_uid") or "",
                    "renumbered": bool(manifest.get("restored_renumbered")),
                    "concurrent_save": bool(manifest.get("restore_concurrent_save")),
                    "title": manifest.get("title") or "",
                    "content_sha256": manifest.get("payload_sha256") or manifest.get("content_sha256"),
                    "annotations_restored": int(manifest.get("annotations_restored") or 0),
                    "draft_restored": bool(manifest.get("draft_restored")),
                    "manifest_updated": True}
    except (OSError, ValueError, RuntimeError, versions.VersionError):
        return None
    return None


def _idempotent_soft(project, action: str, op_id: str,
                     params: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Idempotency for optional ``op_id`` write endpoints (A-P2-10)."""
    if not op_id:
        return None, None
    result = wb.idempotency_begin(project, actor="author", project_id=str(Path(project).resolve()),
                                  action=action, op_id=op_id, params=params)
    if result["status"] == "mismatch":
        raise ChapterError("op_id_params_mismatch", status=409)
    if result["status"] == "completed":
        return result.get("response"), None
    if result["status"] in {"in_progress", "failed_retry"}:
        # The business operation may already be complete while the key stayed
        # in progress (completion write failed) or its TTL expired.  Rebuild
        # only from authoritative state; otherwise keep the normal semantics.
        recovered = _recover_soft_response(project, action, op_id, params)
        if recovered is not None:
            attempt_id = result.get("attempt_id") or result["record"].get("attempt_id")
            _finish_soft(project, action, op_id, recovered, attempt_id=attempt_id)
            return {**recovered, "recovered": True}, None
        if result["status"] == "in_progress":
            raise ChapterError("op_in_progress", status=409, detail={"message": "同一操作正在执行，请稍候"})
    return None, result["attempt_id"]


def _finish_soft(project, action: str, op_id: str, response: Dict[str, Any], *,
                 expected_completed_json: Optional[str] = None, attempt_id: Optional[str] = None) -> None:
    if op_id:
        _finish(project, action, op_id, response, expected_completed_json=expected_completed_json,
                attempt_id=attempt_id)


def _fail_soft(project, action: str, op_id: str, *, attempt_id: Optional[str] = None) -> None:
    if not op_id:
        return
    try:
        wb.idempotency_fail(project, actor="author", project_id=str(Path(project).resolve()),
                            action=action, op_id=op_id, attempt_id=attempt_id)
    except Exception:
        pass


def _recover_completed_save(project, chapter: int, op_id: str, content: str,
                            title: str, data: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Rebuild the response of a save whose ``idempotency_complete`` failed.

    The commit marker is the source of truth: only when it is committed, the
    body/index still carry exactly that sha, and title/content match the
    request do we return success.  Otherwise the normal conflict checks run.
    """
    if not op_id:
        return None
    try:
        record = versions._load_commit(project, op_id)
    except versions.VersionError:
        return None
    if not isinstance(record, dict) or record.get("state") != "committed":
        return None
    if str(record.get("action") or "chapter_save") != "chapter_save":
        # A commit left by new_chapter/split/import/restore must never be
        # claimed as this save (A-P3-08).
        return None
    if int(record.get("chapter_id") or 0) != int(chapter):
        return None
    sha = _raw_sha(content.encode("utf-8"))
    if record.get("content_sha256") != sha:
        return None
    if versions.normalize_title(str(record.get("title") or "")) != versions.normalize_title(title):
        return None
    try:
        disk_sha = versions.file_sha256(versions.chapter_path(project, chapter))
    except versions.VersionConflict:
        disk_sha = None
        duplicate_files = True
    else:
        duplicate_files = False
    if not duplicate_files and disk_sha != sha:
        return None
    entry = versions.load_index(project)["chapters"].get(str(int(chapter))) or {}
    if not versions._commit_matches_current_version(entry, record):
        return None
    # Finish a rename/receipt that an earlier failed attempt left behind; the
    # commit marker is the durable source of truth (A-R-03/A-R-06).
    if duplicate_files:
        outcome = {"status": "partial", "title_conflict": True, "renamed": False,
                   "title_renamed": False,
                   "error": "VersionConflict: duplicate_chapter_files"}
    else:
        outcome = versions.reconcile_title(project, chapter, title=title, op_id=op_id)
        if outcome.get("status") == "stale":
            return None
    draft = wb.get_draft(project, chapter)
    draft_cleared = draft is None
    draft_clear_error = None
    submitted_draft_id = (data or {}).get("submitted_draft_id")
    if draft is not None and submitted_draft_id is not None:
        # The body commit landed but the clear failed (or this is a retry):
        # finish it idempotently instead of leaving the old draft visible
        # forever (A-P3-14).
        try:
            cleared = wb.clear_draft_if_matches(
                project, chapter, draft_id=str(submitted_draft_id or ""),
                draft_epoch=int((data or {}).get("submitted_draft_epoch") or 0),
                draft_revision=int((data or {}).get("submitted_draft_revision") or 0))
        except Exception as exc:
            draft_clear_error = f"{type(exc).__name__}: {str(exc)[:120]}"
        else:
            if cleared.get("cleared"):
                _drop_draft_doc(project, chapter, submitted_draft_id)
                draft = None
                draft_cleared = True
    if draft is None:
        try:
            from integration import annotations as _annotations
            _annotations.mark_committed(project, chapter, text=content,
                                        draft_id=str(submitted_draft_id or ""))
        except Exception as exc:
            if draft_clear_error is None:
                draft_clear_error = f"annotation_settlement:{type(exc).__name__}"
    response = {
        "status": "saved", "state": "committed", "chapter_id": int(chapter),
        "title": title, "sha256": sha, "content_sha256": sha,
        "version_id": record.get("version_id") or entry.get("current_version_id"),
        "unchanged": False, "recovered": True, "draft_cleared": draft_cleared,
        "draft_clear_failed": draft_clear_error,
        "draft_preserved": bool(draft is not None), "current_draft_revision": (draft or {}).get("draft_revision", 0),
        "renamed": bool(outcome.get("renamed")),
        "title_renamed": bool(outcome.get("title_renamed")),
        "receipt_synced": bool(outcome.get("receipt_synced")),
    }
    if outcome.get("status") == "partial":
        # Do not cache a partial result: the retry must be able to finish the
        # rename/receipt once the conflicting file is removed.
        response["status"] = "partial"
        response["title_conflict"] = bool(outcome.get("title_conflict"))
        if outcome.get("error"):
            response["title_error"] = outcome["error"]
        if outcome.get("conflict_path"):
            response["title_conflict_path"] = outcome["conflict_path"]
        if outcome.get("message"):
            response["title_message"] = outcome["message"]
        if outcome.get("receipt_error"):
            response["receipt_error"] = outcome["receipt_error"]
        return response
    _finish(project, "chapter_save", op_id, response)
    return {**response, "reused": True}


def save_version(project, chapter: int, data: Dict[str, Any]) -> Dict[str, Any]:
    """提交正式版本；所有磁盘写入持有单章锁并带乐观并发校验。"""
    chapter = int(chapter)
    if chapter <= 0:
        raise ChapterError("chapter_invalid")
    title = _validate_title_for_chapter(chapter, data.get("title", ""))
    content = _validate_content(data.get("content", ""))
    op_id = _validate_op_id(data.get("op_id"))
    expected_version = str(data.get("expected_version_id") or "").strip()
    expected_sha = str(data.get("expected_content_sha256") or "").strip().lower()
    allow_new = bool(data.get("allow_new"))
    params = {"chapter": chapter, "title": title, "content": content,
              "expected_version_id": expected_version, "expected_content_sha256": expected_sha,
              "submitted_draft_id": data.get("submitted_draft_id"),
              "submitted_draft_epoch": data.get("submitted_draft_epoch"),
              "submitted_draft_revision": data.get("submitted_draft_revision")}
    try:
        versions.recover_pending(project)
    except Exception:
        pass
    if op_id:
        with _locked(project, chapter):
            recovered = _recover_completed_save(project, chapter, op_id, content, title, data)
        if recovered is not None:
            return recovered
    if op_id:
        existing_commit = _commit_record(project, op_id)
        if (existing_commit
                and str(existing_commit.get("action") or "chapter_save") != "chapter_save"):
            # The op_id belongs to another operation; do not silently turn a
            # "save" into a no-op against that commit (A-P3-08).
            raise ChapterError("op_id_action_mismatch", status=409,
                               detail={"action": existing_commit.get("action")})
    existing, attempt_id = _idempotent(project, "chapter_save", op_id, params)
    if existing is not None:
        return {**existing, "reused": True}

    uid = wb.chapter_uid(project, chapter)
    with _locked(project, chapter, op_id=op_id, action="chapter_save", attempt_id=attempt_id):
        try:
            corrupt = any(not isinstance(value, dict) for value in _read_receipts(project).values())
        except ChapterError:
            corrupt = True
        if corrupt:
            raise ChapterError("receipts_corrupt", status=409)
        path = versions.chapter_path(project, chapter)
        current_sha = versions.file_sha256(path)
        if current_sha is not None:
            meta = versions.current_version(project, chapter)
            if not meta:
                # 老稿首次编辑：只要求磁盘指纹匹配，先把原字节归档为 v1。
                if not expected_sha:
                    raise ChapterError("expected_version_required")
                meta = versions.snapshot(project, chapter, source="legacy-adopted",
                                         note="首次编辑前自动归档原稿")
            elif not expected_version or not expected_sha:
                raise ChapterError("expected_version_required")
            if expected_sha != current_sha:
                raise ChapterError("concurrent_modification", status=409, detail={
                    "current_version_id": (meta or {}).get("version_id"),
                    "current_content_sha256": current_sha,
                    "current_title": versions.parse_chapter_name(path.name)[1] if path else "",
                    "current_content": _decode(path.read_bytes()) if path else "",
                    "message": "正文已在其他窗口、任务或外部编辑器中更新，请比对后保存",
                })
            if meta and expected_version and expected_version not in {meta.get("version_id"), meta.get("sha256")}:
                raise ChapterError("concurrent_modification", status=409, detail={
                    "current_version_id": meta.get("version_id"),
                    "current_content_sha256": current_sha,
                    "message": "版本已更新，请刷新后重试",
                })
        elif not allow_new:
            raise ChapterError("chapter_missing", status=404)

        current_title = versions.parse_chapter_name(path.name)[1] if path and versions.parse_chapter_name(path.name) else ""
        current_text = _decode(path.read_bytes()) if path else ""
        unchanged = bool(path and current_text == content and current_title == title)

        # Rename preflight before touching the body/index: a directory or file
        # squatting on the target name must not produce a half-committed version.
        if path and not unchanged and title != current_title:
            target = path.with_name(f"第{int(chapter)}章" + (f"-{title}" if title else "") + ".md")
            if target.exists() and target.resolve() != path.resolve():
                raise ChapterError("chapter_filename_conflict", status=409)

        if unchanged:
            result = {"status": "unchanged", "state": "unchanged", "chapter_id": chapter,
                      "unchanged": True, "sha256": current_sha, "content_sha256": current_sha,
                      "version_id": (versions.current_version(project, chapter) or {}).get("version_id")}
        else:
            result = versions.write_chapter(project, chapter, content, op_id=op_id,
                                            expected_sha256=current_sha, title=title,
                                            source=str(data.get("source") or "author_edit"),
                                            note=str(data.get("note") or "")[:400],
                                            allow_new=current_sha is None)
            result["status"] = "saved"
            result["unchanged"] = False
            if current_sha is not None:
                # One idempotent reconciliation owns filename + receipt +
                # commit path, so a rename that loses a race is reported as a
                # partial result instead of a bare 409 after the body changed
                # (A-R-03/A-R-06).
                outcome = versions.reconcile_title(project, chapter, title=title,
                                                   op_id=result.get("op_id"))
                result["renamed"] = bool(outcome.get("renamed"))
                result["title_renamed"] = bool(outcome.get("title_renamed"))
                result["receipt_synced"] = bool(outcome.get("receipt_synced"))
                if outcome.get("status") == "partial":
                    result["status"] = "partial"
                    result["title_conflict"] = bool(outcome.get("title_conflict"))
                    if outcome.get("error"):
                        result["title_error"] = outcome["error"]
                    if outcome.get("conflict_path"):
                        result["title_conflict_path"] = outcome["conflict_path"]
                    if outcome.get("message"):
                        result["title_message"] = outcome["message"]
                    if outcome.get("receipt_error"):
                        result["receipt_error"] = outcome["receipt_error"]

    # 已离开 OS 单章锁：草稿清理与 FTS 更新各自短事务（铁律 A：锁层不嵌套）。
    draft_result = {"cleared": False, "draft_preserved": False}
    draft_clear_error = None
    if data.get("submitted_draft_id") is not None:
        try:
            draft_result = wb.clear_draft_if_matches(
                project, chapter,
                draft_id=str(data.get("submitted_draft_id") or ""),
                draft_epoch=int(data.get("submitted_draft_epoch") or 0),
                draft_revision=int(data.get("submitted_draft_revision") or 0))
        except Exception as exc:
            # The body commit already succeeded; a SQLite failure while
            # clearing the draft must be reported, not turned into a 500
            # (A-P3-14).  A retry finishes the clear.
            draft_clear_error = f"{type(exc).__name__}: {str(exc)[:120]}"
            draft_result = {"cleared": False, "draft_preserved": True,
                            "current_draft_revision": int(data.get("submitted_draft_revision") or 0)}
        if draft_result.get("cleared"):
            _drop_draft_doc(project, chapter, data.get("submitted_draft_id"))
    annotation_settlement = "skipped"
    if wb.get_draft(project, chapter) is None:
        # Settle applied hunks even when this save did not submit the draft
        # (e.g. an earlier mark_committed failed and the draft was already
        # cleared); otherwise the hunk stays applied_to_draft forever
        # (A-P3-09).
        try:
            from integration import annotations as _annotations
            _annotations.mark_committed(project, chapter, text=content,
                                        draft_id=str(data.get("submitted_draft_id") or ""))
            annotation_settlement = "marked"
        except Exception as exc:
            annotation_settlement = f"failed:{type(exc).__name__}"
    published = _published_state(project, chapter)
    response = {
        **result,
        "chapter_id": chapter,
        "title": title,
        "chapter_uid": uid,
        "draft_preserved": draft_result.get("draft_preserved", False),
        "current_draft_revision": draft_result.get("current_draft_revision", 0),
        "draft_cleared": draft_result.get("cleared", False),
        "draft_clear_failed": draft_clear_error,
        "annotation_settlement": annotation_settlement,
        "published_diverged": bool(published.get("published_sha256")
                                   and published.get("published_sha256") != result.get("content_sha256")),
        "published_sha256": published.get("published_sha256"),
    }
    try:
        wb.index_document(project, doc_key=f"正文:{chapter}", kind="chapter", chapter_id=chapter,
                          title=title, content=content)
    except Exception:
        pass
    if response.get("status") != "partial":
        # A partial rename result must not be frozen under the completed key:
        # after the author removes the conflicting file, a retry has to be
        # able to finish the rename (A-P3-17).
        _finish(project, "chapter_save", op_id, response, attempt_id=attempt_id)
    return response


def _rename_chapter_file(project, chapter: int, source: Path, title: str,
                         *, op_id: Optional[str] = None) -> bool:
    """Rename a chapter file through the shared idempotent reconciler.

    Kept as a thin compatibility wrapper: filename, receipt destination and
    the commit record must move together, or an interrupted rename becomes
    permanently invisible to every later retry (A-R-03/A-R-06).
    """
    outcome = versions.reconcile_title(project, chapter, title=title, op_id=op_id)
    if outcome.get("title_conflict"):
        raise ChapterError("chapter_filename_conflict", status=409)
    return bool(outcome.get("renamed"))


def new_chapter(project, data: Dict[str, Any]) -> Dict[str, Any]:
    title = _validate_title(data.get("title") or "未命名章节")
    content = _validate_content(data.get("content") or "")
    op_id = _validate_op_id(data.get("op_id") or "")
    params = {"requested_chapter": data.get("chapter"), "title": title, "content": content}
    cached, attempt_id = _idempotent_soft(project, "chapter_new", op_id, params)
    if cached is not None:
        return {**cached, "reused": True}
    try:
        mapping = versions.chapter_map(project)
        chapter = int(data.get("chapter") or (max(mapping) + 1 if mapping else 1))
        if str(chapter) in {str(x) for x in mapping}:
            raise ChapterError("chapter_exists", status=409)
        title = _validate_title_for_chapter(chapter, title)
        uid = wb.chapter_uid(project, chapter)
        result = versions.commit_raw_bytes(project, chapter, content.encode("utf-8"), title=title,
                                           op_id=op_id or uuid.uuid4().hex,
                                           source="author_new", note="新建空白章节", allow_new=True,
                                           expect_absent=True, action="chapter_new")
        try:
            wb.index_document(project, doc_key=f"正文:{chapter}", kind="chapter", chapter_id=chapter,
                              title=title, content=content)
        except Exception:
            pass
        response = {"status": "created", "chapter_id": chapter, "chapter_uid": uid, "title": title,
                    "version_id": result.get("version_id"), "sha256": result.get("content_sha256")}
    except Exception:
        _fail_soft(project, "chapter_new", op_id, attempt_id=attempt_id)
        raise
    _finish_soft(project, "chapter_new", op_id, response, attempt_id=attempt_id)
    return response


def _chapter_receipt_snapshot(project, chapter: int) -> Dict[str, Any]:
    return _read_receipts(project).get(str(int(chapter))) or {}


def _index_entry(project, chapter: int) -> Dict[str, Any]:
    return (versions.load_index(project)["chapters"].get(str(int(chapter))) or {})


def _drop_index_entry(project, chapter: int) -> None:
    with safety.file_lock(versions._paths(project)["lock"]):
        index = versions.load_index(project)
        if str(int(chapter)) in index["chapters"]:
            index["chapters"].pop(str(int(chapter)), None)
            versions._save_index(project, index)


class _ReceiptsAfterDrop(dict):
    """Late-bound receipts view used when removing one chapter's receipt.

    ``file_lock`` is thread-reentrant, so a same-thread confirm can legitimately
    land after the read but before the write (the adversarial interleaving).
    ``json.dump`` calls ``items()`` at serialization time, so the table we
    actually write always excludes only this chapter and keeps every other
    receipt that exists at that moment (A-P2-14).
    """

    def __init__(self, project, chapter: int):
        super().__init__()
        self._project = project
        self._chapter = str(int(chapter))

    def items(self):
        latest = _read_receipts(self._project)
        latest.pop(self._chapter, None)
        return latest.items()

    def __len__(self):
        latest = _read_receipts(self._project)
        latest.pop(self._chapter, None)
        return len(latest)


def _drop_receipt(project, chapter: int) -> None:
    path = _receipts_path(project)
    if not path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.parent / "receipts.lock"
    with safety.file_lock(lock):
        safety.atomic_json(path, _ReceiptsAfterDrop(project, chapter))


def _active_chapter_tasks(project, chapter: int) -> List[Dict[str, Any]]:
    if not wb.db_path(project).exists():
        return []
    try:
        with wb.connect(project, readonly=True) as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(task_queue)")}
            if not columns:
                return []
            assignment = ("COALESCE(resolved_chapter_id, chapter_id)"
                          if "resolved_chapter_id" in columns else "chapter_id")
            rows = db.execute(
                f"SELECT task_id, state FROM task_queue WHERE {assignment}=? "
                "AND state IN ('pending','running','held') ORDER BY task_id",
                (int(chapter),),
            ).fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        raise ChapterError("chapter_tasks_unavailable", status=409,
                           detail={"message": "当前无法核对该章节的任务，正文已保留"}) from exc


def delete_chapter(project, chapter: int, *, expected_version_id: str = "",
                   expected_content_sha256: str = "", op_id: str = "") -> Dict[str, Any]:
    """受限删除：仅未发布、未入队且为尾章或空章的章节，归档而非物理删除。"""
    chapter = int(chapter)
    op_id = _validate_op_id(op_id)
    params = {"chapter": chapter, "expected_version_id": str(expected_version_id or ""),
              "expected_content_sha256": str(expected_content_sha256 or "")}
    cached, attempt_id = _idempotent_soft(project, "chapter_delete", op_id, params)
    if cached is not None:
        return {**cached, "reused": True}
    try:
        result = _delete_chapter_locked(project, chapter,
                                        expected_version_id=expected_version_id,
                                        expected_content_sha256=expected_content_sha256,
                                        op_id=op_id)
    except Exception:
        _fail_soft(project, "chapter_delete", op_id, attempt_id=attempt_id)
        raise
    _finish_soft(project, "chapter_delete", op_id, result, attempt_id=attempt_id)
    return result


def _delete_chapter_locked(project, chapter: int, *, expected_version_id: str,
                           expected_content_sha256: str, op_id: str) -> Dict[str, Any]:
    with _locked(project, chapter):
        mapping = versions.chapter_map(project)
        if chapter not in mapping:
            raise ChapterError("chapter_missing", status=404)
        path = mapping[chapter]
        payload = path.read_bytes()
        current_sha = versions.raw_sha256(payload)
        text = _decode(payload)
        is_tail = chapter == max(mapping)
        if not is_tail and _count_words(text) > 0:
            raise ChapterError("only_tail_chapter_deletable", status=409)
        published = _published_state(project, chapter, fail_closed=True)
        if published["status"] in {"published", "staged"}:
            raise ChapterError("chapter_published_readonly", status=409)
        meta = versions.current_version(project, chapter) or {}
        if expected_content_sha256 and expected_content_sha256 != current_sha:
            raise ChapterError("concurrent_modification", status=409)
        if not expected_content_sha256:
            raise ChapterError("expected_version_required")
        if expected_version_id and expected_version_id not in {meta.get("version_id"), meta.get("sha256")}:
            raise ChapterError("concurrent_modification", status=409)
        active = _active_chapter_tasks(project, chapter)
        if active:
            raise ChapterError("chapter_has_active_tasks", status=409,
                               detail={"tasks": active,
                                       "message": "章节仍有待执行/执行中的任务，请先取消任务"})
        op = op_id or f"delete-{chapter}-{uuid.uuid4().hex[:8]}"
        archive_base = Path(project) / ".webnovel" / _TRASH / f"{datetime.now().strftime('%Y%m%dT%H%M%S')}-ch{chapter:04d}"
        archive = archive_base
        suffix = 1
        while archive.exists():
            suffix += 1
            archive = Path(str(archive_base) + f"-{suffix}")
        archive.mkdir(parents=True, exist_ok=False)
        receipt_snapshot = _chapter_receipt_snapshot(project, chapter)
        index_snapshot = _index_entry(project, chapter)
        manifest = {
            "chapter_id": chapter,
            "chapter_uid": wb.chapter_uid(project, chapter),
            "title": versions.parse_chapter_name(path.name)[1],
            "filename": path.name,
            "content_sha256": current_sha,
            "version_id": meta.get("version_id"),
            "payload_sha256": current_sha,
            "deleted_at": _now(),
            "index_entry": index_snapshot,
            "receipt": receipt_snapshot,
            "draft": wb.get_draft(project, chapter),
            "annotations": [],
            "op_id": op,
        }
        try:
            from integration import annotations
            manifest["annotations"] = annotations.export_chapter(project, chapter)
        except Exception:
            pass
        # The archived payload and the manifest hash are the same bytes read
        # above; never re-read after a concurrent save (A-P1-4).
        (archive / "original.md").write_bytes(payload)
        safety.atomic_json(archive / "manifest.json", manifest)
        try:
            versions._ensure(project)
            with safety.file_lock(versions._paths(project)["lock"]):
                if versions.file_sha256(path) != current_sha:
                    raise ChapterError("concurrent_modification", status=409)
                try:
                    os.replace(path, archive / path.name)
                except OSError as exc:
                    raise ChapterError("delete_failed") from exc
                try:
                    _drop_receipt(project, chapter)
                except Exception:
                    if (archive / path.name).is_file() and not path.exists():
                        os.replace(archive / path.name, path)
                    raise
                try:
                    _drop_index_entry(project, chapter)
                except Exception:
                    if isinstance(receipt_snapshot, dict) and receipt_snapshot:
                        try:
                            _write_receipts(project, {str(chapter): receipt_snapshot})
                        except Exception:
                            pass
                    if (archive / path.name).is_file() and not path.exists():
                        os.replace(archive / path.name, path)
                    if isinstance(index_snapshot, dict) and index_snapshot:
                        try:
                            index = versions.load_index(project)
                            index["chapters"][str(chapter)] = index_snapshot
                            versions._save_index(project, index)
                        except Exception:
                            pass
                    raise
        except Exception:
            if not (archive / path.name).is_file():
                shutil.rmtree(archive, ignore_errors=True)
            raise
        warnings: List[str] = []
        try:
            wb.delete_draft(project, chapter)
        except Exception as exc:
            warnings.append(f"draft:{type(exc).__name__}")
        try:
            from integration import annotations
            annotations.delete_chapter(project, chapter)
        except Exception as exc:
            warnings.append(f"annotations:{type(exc).__name__}")
        try:
            wb.drop_document(project, f"正文:{chapter}")
        except Exception:
            pass
        if isinstance(manifest.get("draft"), dict):
            _drop_draft_doc(project, chapter, manifest["draft"].get("draft_id"))
        # The engine must not resume a removed tail: its progress counter would
        # skip a chapter number and its draft checkpoints would bring the
        # removed prose back the next time the same chapter is written.
        try:
            _rewind_engine_progress(project, chapter, archive)
        except Exception as exc:
            warnings.append(f"progress:{type(exc).__name__}")
        # Facts, character knowledge and foreshadowing learned from this
        # chapter must not keep steering later chapters once its text is gone
        # (a conversation rewind moves new tail chapters here).  They are only
        # marked for review, never deleted, so a restore from the bin keeps them.
        invalidated: Dict[str, Any] = {}
        try:
            from integration import invalidation
            invalidated = invalidation.invalidate(project, chapters=[chapter], reason="chapter_deleted",
                                                  source=f"trash:{archive.name}"[:120], op_id=op)
        except Exception as exc:
            warnings.append(f"invalidation:{type(exc).__name__}")
        return {"status": "deleted", "chapter_id": chapter, "trash_entry": archive.name,
                "archived_to": str(archive), "warnings": warnings,
                "invalidated": list(invalidated.get("marked") or [])}


def _rewind_engine_progress(project, chapter: int, archive: Path) -> None:
    root = Path(project)
    folder = root / ".webnovel" / "draft_checkpoints"
    if folder.is_dir() and not folder.is_symlink():
        moved = archive / "draft_checkpoints"
        for item in sorted(folder.glob(f"{int(chapter):04d}-*.json")):
            if item.is_file() and not item.is_symlink():
                moved.mkdir(exist_ok=True)
                os.replace(item, moved / item.name)
    path = root / ".webnovel" / "state.json"
    if not path.is_file():
        return
    remaining = [number for number in versions.chapter_map(project) if number != int(chapter)]
    floor = max(remaining, default=0)
    state = safety.read_json_strict(path)
    if not isinstance(state, dict):
        return
    changed = False
    progress = state.get("progress")
    for holder in (state, progress if isinstance(progress, dict) else None):
        if holder is None:
            continue
        value = holder.get("current_chapter")
        if type(value) is int and value >= int(chapter) and value > floor:
            holder["current_chapter"] = floor
            changed = True
    if changed:
        safety.atomic_json(path, state)


def _trash_entries(project) -> List[Dict[str, Any]]:
    folder = Path(project) / ".webnovel" / _TRASH
    entries = []
    for path in sorted(folder.glob("*/manifest.json")) if folder.is_dir() else []:
        try:
            data = safety.read_json_strict(path)
        except Exception:
            continue
        if isinstance(data, dict):
            entries.append({"entry": path.parent.name, **data})
    return entries


def list_trash(project) -> Dict[str, Any]:
    return {"entries": _trash_entries(project)}


def _restore_trash_draft(project, chapter: int, uid: str,
                         draft: Any) -> bool:
    """Re-insert the draft archived with the deleted chapter (A-P2-11)."""
    if not isinstance(draft, dict) or not draft.get("draft_id"):
        return False
    existing = wb.get_draft(project, chapter)
    if existing:
        # Idempotent resume: the archived draft already landed.
        return str(existing.get("draft_id")) == str(draft.get("draft_id"))
    try:
        with wb.write_tx(project) as db:
            row = db.execute("SELECT draft_epoch FROM chapter_meta WHERE chapter_id=?",
                             (int(chapter),)).fetchone()
            epoch = max(int(draft.get("draft_epoch") or 0), int((row or [0])[0] or 0))
            db.execute("UPDATE chapter_meta SET draft_epoch=?, updated_at=? WHERE chapter_id=?",
                       (epoch, wb.now_iso(), int(chapter)))
            db.execute(
                "INSERT OR REPLACE INTO chapter_drafts(chapter_id, draft_id, chapter_uid, "
                "chapter_number, draft_epoch, draft_revision, base_version_id, base_content_sha256, "
                "title, content, cursor_json, dirty, client_session_id, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(chapter), str(draft["draft_id"]), uid or str(draft.get("chapter_uid") or ""),
                 int(chapter), epoch, int(draft.get("draft_revision") or 1),
                 draft.get("base_version_id"), draft.get("base_content_sha256"),
                 str(draft.get("title") or ""), str(draft.get("content") or ""),
                 json.dumps(draft.get("cursor") or {}, ensure_ascii=False),
                 1 if draft.get("dirty") else 0, str(draft.get("client_session_id") or ""),
                 wb.now_iso()),
            )
        return True
    except Exception:
        return False


def _restore_trash_annotations(project, chapter: int, uid: str,
                               rows: Any) -> int:
    """Re-insert annotations/hunks exported into the trash manifest (A-P2-11)."""
    if not isinstance(rows, list):
        return 0
    restored = 0
    try:
        with wb.write_tx(project) as db:
            for row in rows:
                if not isinstance(row, dict) or not row.get("id"):
                    continue
                stamp = str(row.get("created_at") or _now())
                db.execute(
                    "INSERT OR REPLACE INTO annotations(id, chapter_id, chapter_uid, scope, "
                    "anchor_json, instruction, edit_policy, variants_requested, status, "
                    "annotation_revision, conflict_with_json, candidate_ids_json, thread_json, "
                    "group_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(row["id"]), int(chapter), uid or str(row.get("chapter_uid") or ""),
                     str(row.get("scope") or "chapter"),
                     json.dumps(row.get("anchor"), ensure_ascii=False),
                     str(row.get("instruction") or ""),
                     str(row.get("edit_policy") or "strict_selection"),
                     int(row.get("variants_requested") or 1),
                     str(row.get("status") or "open"),
                     int(row.get("annotation_revision") or 1),
                     json.dumps(row.get("conflict_with") or [], ensure_ascii=False),
                     json.dumps(row.get("candidate_ids") or [], ensure_ascii=False),
                     json.dumps(row.get("thread") or [], ensure_ascii=False),
                     row.get("group_id"), stamp, str(row.get("updated_at") or stamp)),
                )
                restored += 1
                for hunk in row.get("hunks") or []:
                    if not isinstance(hunk, dict) or not hunk.get("id"):
                        continue
                    db.execute(
                        "INSERT OR REPLACE INTO annotation_hunks(id, annotation_id, preview_id, "
                        "candidate_id, group_id, chapter_id, chapter_uid, status, before_text, "
                        "after_text, char_start, char_end, applied_draft_id, applied_draft_revision, "
                        "applied_range_json, applied_text_sha256, custom_text, created_at, updated_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (str(hunk["id"]), str(row["id"]), hunk.get("preview_id"),
                         hunk.get("candidate_id"), hunk.get("group_id"), int(chapter),
                         uid or str(hunk.get("chapter_uid") or ""),
                         str(hunk.get("status") or "pending"),
                         str(hunk.get("before_text") or ""), str(hunk.get("after_text") or ""),
                         hunk.get("char_start"), hunk.get("char_end"),
                         hunk.get("applied_draft_id"), hunk.get("applied_draft_revision"),
                         json.dumps(hunk.get("applied_range"), ensure_ascii=False),
                         hunk.get("applied_text_sha256"), hunk.get("custom_text"),
                         str(hunk.get("created_at") or stamp),
                         str(hunk.get("updated_at") or stamp)),
                    )
        return restored
    except Exception:
        return 0


def _migrate_merged_annotations(project, chapter: int, trash_entry: Any,
                                merged_text: str, tail_text: str,
                                shift: int) -> Dict[str, Any]:
    """Move a just-archived tail chapter's annotations onto the merged chapter.

    The rows are taken from the trash manifest written by ``delete_chapter``
    (the DB rows for the tail are already gone).  Only annotations anchored
    to the exact tail body can be re-anchored without guessing; the rest stay
    in the trash manifest so nothing is destroyed (A-P2-08).
    """
    if not trash_entry:
        return {"annotations": 0, "previews": 0, "skipped": 0}
    archive = Path(project) / ".webnovel" / _TRASH / str(trash_entry)
    manifest_path = archive / "manifest.json"
    if not manifest_path.is_file():
        return {"annotations": 0, "previews": 0, "skipped": 0}
    try:
        manifest = safety.read_json_strict(manifest_path)
    except Exception:
        return {"annotations": 0, "previews": 0, "skipped": 0}
    rows = manifest.get("annotations") if isinstance(manifest, dict) else None
    if not isinstance(rows, list) or not rows:
        return {"annotations": 0, "previews": 0, "skipped": 0}
    merged = _normalize_lf(merged_text)
    tail = _normalize_lf(tail_text)
    tail_digest = hashlib.sha256(tail.encode("utf-8")).hexdigest()
    try:
        from integration import annotations as _annotations
        merged_digest = _annotations.save_snapshot(project, merged)
    except Exception as exc:
        # Without a snapshot the re-anchored rows would be permanently
        # unreadable; leave them in the trash manifest instead.
        return {"annotations": 0, "previews": 0, "skipped": len(rows),
                "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    try:
        from integration import text_merge
    except Exception:  # pragma: no cover - text_merge is a hard dependency
        text_merge = None
    uid = wb.chapter_uid(project, chapter)
    adjusted: List[Dict[str, Any]] = []
    skipped = 0
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            skipped += 1
            continue
        anchor = row.get("anchor") or {}
        if not isinstance(anchor, dict) or not anchor:
            skipped += 1
            continue
        if str(anchor.get("base_snapshot_id") or "") != tail_digest:
            skipped += 1
            continue
        item = json.loads(json.dumps(row, ensure_ascii=False))
        new_anchor = dict(anchor)
        start = int(anchor.get("char_start") or 0) + int(shift)
        end = int(anchor.get("char_end") or 0) + int(shift)
        new_anchor.update({"char_start": start, "char_end": end,
                           "base_snapshot_id": merged_digest, "base_origin": "merge"})
        if text_merge is not None:
            new_anchor["para_start"] = text_merge.paragraph_index(merged, start)
            new_anchor["para_end"] = text_merge.paragraph_index(merged, end)
            prefix, suffix = text_merge.context_of(merged, start, end)
            new_anchor["prefix_ctx"] = prefix
            new_anchor["suffix_ctx"] = suffix
        item["anchor"] = new_anchor
        for hunk in item.get("hunks") or []:
            if not isinstance(hunk, dict):
                continue
            if hunk.get("char_start") is not None:
                hunk["char_start"] = int(hunk["char_start"]) + int(shift)
            if hunk.get("char_end") is not None:
                hunk["char_end"] = int(hunk["char_end"]) + int(shift)
            if str(hunk.get("status") or "") in {"pending", "applied_to_draft"}:
                hunk["status"] = "pending"
                hunk["applied_draft_id"] = None
                hunk["applied_draft_revision"] = None
                hunk["applied_range"] = None
                hunk["applied_text_sha256"] = None
        adjusted.append(item)
    restored = _restore_trash_annotations(project, chapter, uid, adjusted) if adjusted else 0
    preview_ids = {}
    for item in adjusted:
        for hunk in item.get("hunks") or []:
            if isinstance(hunk, dict) and hunk.get("preview_id"):
                preview_ids[str(hunk["preview_id"])] = (item, hunk)
    if preview_ids:
        stamp = _now()
        with wb.write_tx(project) as db:
            for preview_id, (item, hunk) in preview_ids.items():
                db.execute(
                    "INSERT OR IGNORE INTO preview_index(preview_id, chapter_id, chapter_uid, "
                    "group_id, annotation_id, status, base_snapshot_id, base_version_id, "
                    "artifacts_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (preview_id, int(chapter), uid, hunk.get("group_id") or item.get("group_id"),
                     item["id"], "pending", merged_digest, None, "{}", stamp, stamp))
    return {"annotations": restored, "previews": len(preview_ids), "skipped": skipped}


def restore_trash(project, entry: str, *, op_id: str = "", force: bool = False) -> Dict[str, Any]:
    safe_entry = str(entry or "")
    if safe_entry in {".", ".."} or not re.fullmatch(r"[0-9A-Za-z._-]+", safe_entry):
        raise ChapterError("trash_entry_invalid")
    op_id = _validate_op_id(op_id)
    cached, attempt_id = _idempotent_soft(project, "trash_restore", op_id,
                              {"entry": safe_entry, "force": bool(force)})
    if cached is not None:
        return {**cached, "reused": True}
    try:
        result = _restore_trash_impl(project, safe_entry, op_id=op_id, force=bool(force))
    except Exception:
        _fail_soft(project, "trash_restore", op_id, attempt_id=attempt_id)
        raise
    if result.get("status") == "partial":
        # Do not freeze a partially restored entry under the completed key;
        # release the key so a retry can finish annotations/draft (A-P3-11).
        _fail_soft(project, "trash_restore", op_id, attempt_id=attempt_id)
        return result
    _finish_soft(project, "trash_restore", op_id, result, attempt_id=attempt_id)
    return result


def _read_trash_payload(archive: Path, manifest: Dict[str, Any]) -> bytes:
    filename = str(manifest.get("filename") or "original.md")
    source = (archive / filename)
    try:
        source_resolved = source.resolve()
        archive_resolved = archive.resolve()
    except OSError as exc:
        raise ChapterError("trash_entry_corrupt") from exc
    if source_resolved.parent != archive_resolved:
        raise ChapterError("trash_entry_corrupt")
    if not source_resolved.is_file():
        fallback = archive / "original.md"
        if fallback.is_file() and fallback.resolve().parent == archive_resolved:
            source = fallback
        else:
            raise ChapterError("trash_payload_missing", status=404)
    data = source.read_bytes()
    expected_sha = str(manifest.get("payload_sha256") or manifest.get("content_sha256") or "")
    if expected_sha and hashlib.sha256(data).hexdigest() != expected_sha:
        raise ChapterError("trash_payload_corrupt")
    return data


def _finish_trash_restore(project, archive: Path, manifest_path: Path,
                          manifest: Dict[str, Any], safe_entry: str, chapter: int,
                          renumbered: bool, uid: str, data: bytes, title: str,
                          result: Dict[str, Any]) -> Dict[str, Any]:
    """Finish the index/receipt/evidence stages of one trash restore.

    Called both after a fresh body commit and when a previous attempt already
    landed the body (resume).  Each stage is idempotent; the manifest records
    ``restore_stage`` so a retry finishes only what is missing instead of
    returning ``already_restored`` while annotations/draft were never restored
    (A-P3-11).
    """
    if uid:
        with wb.write_tx(project) as db:
            db.execute("UPDATE chapter_meta SET chapter_uid=?, updated_at=? WHERE chapter_id=?",
                       (uid, wb.now_iso(), chapter))
    entry_data = manifest.get("index_entry") or {}
    concurrent_restore = False
    if isinstance(entry_data, dict) and entry_data.get("versions"):
        with safety.file_lock(versions._paths(project)["lock"]):
            index = versions.load_index(project)
            target = versions._chapter_entry(index, chapter)
            # Do not overwrite a version committed by another window between
            # commit_raw_bytes and this index update.  The body sha and the
            # index current must both still be this restore's result (A P1-05).
            current_ok = (versions._commit_matches_current_version(target, result)
                          and versions.file_sha256(versions.chapter_path(project, chapter))
                          == result.get("content_sha256"))
            if not current_ok:
                concurrent_restore = True
            else:
                versions._merge_archived_history(target, entry_data["versions"])
                target["current"] = result.get("content_sha256")
                target["current_version_id"] = result.get("version_id")
            versions._save_index(project, index)
    receipt = manifest.get("receipt") or {}
    if isinstance(receipt, dict) and receipt:
        receipt = dict(receipt)
        receipt["destination"] = str(versions.chapter_path(project, chapter) or "")

        def merge_receipt(latest):
            key = str(chapter)
            existing = latest.get(key)
            existing = existing if isinstance(existing, dict) else {}
            merged = dict(receipt)
            # Preserve publication/author facts written while the restore was
            # copying; only the archived review/destination fields are ours.
            for field in ("published_sha256", "published_at", "publish",
                          "staged_at", "stage", "author_confirm"):
                if field in existing:
                    merged[field] = existing[field]
            latest[key] = merged

        _update_receipts(project, merge_receipt)
    try:
        wb.index_document(project, doc_key=f"正文:{chapter}", kind="chapter", chapter_id=chapter,
                          title=title, content=_decode(data))
    except Exception:
        pass
    restored_uid = uid or wb.chapter_uid(project, chapter)
    manifest["restore_stage"] = "bookkeeping"
    try:
        safety.atomic_json(manifest_path, manifest)
    except Exception:
        pass
    annotations_rows = manifest.get("annotations")
    annotations_expected = len(annotations_rows) if isinstance(annotations_rows, list) else 0
    annotations_restored = 0
    annotations_error = None
    if annotations_expected:
        try:
            annotations_restored = _restore_trash_annotations(project, chapter, restored_uid,
                                                              annotations_rows)
        except Exception as exc:  # noqa: BLE001 - body is committed; report partial
            annotations_error = f"{type(exc).__name__}: {str(exc)[:120]}"
    draft_expected = (isinstance(manifest.get("draft"), dict)
                      and bool(manifest["draft"].get("draft_id")))
    draft_restored = False
    draft_error = None
    if draft_expected:
        try:
            draft_restored = _restore_trash_draft(project, chapter, restored_uid,
                                                  manifest.get("draft"))
        except Exception as exc:  # noqa: BLE001
            draft_error = f"{type(exc).__name__}: {str(exc)[:120]}"
    annotations_complete = (annotations_restored >= annotations_expected
                            if annotations_expected else True)
    draft_complete = draft_restored or not draft_expected
    complete = bool(annotations_complete and draft_complete)
    manifest.update({
        "restored_chapter_id": chapter,
        "restored_chapter_uid": restored_uid,
        "restored_renumbered": bool(renumbered),
        "annotations_restored": annotations_restored,
        "draft_restored": bool(draft_restored),
        "restore_concurrent_save": bool(concurrent_restore),
    })
    if complete:
        manifest["restored_at"] = _now()
        manifest["restore_stage"] = "complete"
        manifest.pop("restore_started_at", None)
    else:
        # Keep the resume marker: a later retry finishes annotations/draft
        # without copying the body again.
        manifest["restore_stage"] = "evidence_pending"
    try:
        safety.atomic_json(manifest_path, manifest)
        manifest_updated = True
    except Exception:
        manifest_updated = False
    response = {
        "status": "restored" if complete else "partial",
        "entry": safe_entry, "chapter_id": chapter, "chapter_uid": uid,
        "renumbered": renumbered, "concurrent_save": concurrent_restore,
        "title": title, "content_sha256": result.get("content_sha256"),
        "annotations_restored": annotations_restored,
        "annotations_expected": annotations_expected,
        "annotations_error": annotations_error,
        "draft_restored": draft_restored, "draft_expected": draft_expected,
        "draft_error": draft_error,
        "manifest_updated": manifest_updated,
    }
    return response


def _restore_trash_impl(project, safe_entry: str, *, op_id: str = "",
                        force: bool = False) -> Dict[str, Any]:
    archive = Path(project) / ".webnovel" / _TRASH / safe_entry
    manifest_path = archive / "manifest.json"
    if not manifest_path.is_file():
        raise ChapterError("trash_entry_missing", status=404)
    from . import lock_manager
    with lock_manager.hold(project, "chapter_text", "trash"):
        return _restore_trash_locked(project, archive, manifest_path, safe_entry, force=force, op_id=op_id)


def _restore_trash_locked(project, archive: Path, manifest_path: Path, safe_entry: str, *,
                          force: bool, op_id: Optional[str]) -> Dict[str, Any]:
    try:
        manifest = safety.read_json_strict(manifest_path)
    except Exception as exc:
        raise ChapterError("trash_entry_corrupt") from exc
    if not isinstance(manifest, dict):
        raise ChapterError("trash_entry_corrupt")
    payload_sha = str(manifest.get("payload_sha256") or manifest.get("content_sha256") or "")
    if not force:
        if (manifest.get("restored_at")
                and manifest.get("restore_stage") in {None, "complete"}):
            raise ChapterError("already_restored", status=409, detail={
                "entry": safe_entry, "restored_at": manifest.get("restored_at"),
                "chapter_id": manifest.get("restored_chapter_id"),
                "message": "该回收站条目已还原；如需再复制一份，请显式 force",
            })
        try:
            started_chapter = int(manifest.get("restore_target_chapter") or 0)
        except (TypeError, ValueError):
            started_chapter = 0
        if manifest.get("restore_started_at") and started_chapter > 0 and payload_sha:
            started_path = versions.chapter_path(project, started_chapter)
            entry_state = (versions.load_index(project)["chapters"].get(str(started_chapter)) or {})
            recorded_id = manifest.get("restore_commit_id")
            record = _commit_record(project, str(recorded_id or "")) if recorded_id else None
            if recorded_id and record:
                if (record.get("action") != "trash_restore" or record.get("chapter_id") != started_chapter
                        or record.get("content_sha256") != payload_sha):
                    raise ChapterError("trash_restore_identity_mismatch", status=409)
                if record.get("state") in {"prepared", "chapter_written"} and not entry_state.get("current"):
                    disk_sha = versions.file_sha256(started_path)
                    durable = set(record.get("done") or [])
                    title_matches = (started_path is None or
                                     versions.parse_chapter_name(started_path.name)[1] == record.get("title"))
                    if durable & {"object", "chapter"} and disk_sha in {None, payload_sha} and title_matches:
                        versions.recover_pending(project, op_id=recorded_id)
                        record = _commit_record(project, recorded_id)
                        started_path = versions.chapter_path(project, started_chapter)
                        entry_state = (versions.load_index(project)["chapters"].get(str(started_chapter)) or {})
            if (versions.file_sha256(started_path) == payload_sha and entry_state.get("current") == payload_sha
                    and (not recorded_id or (record and record.get("state") == "committed"
                                             and versions._commit_matches_current_version(entry_state, record)))):
                # The previous attempt already landed the body; finish only
                # the remaining index/receipt/annotation/draft stages.  Do not
                # claim success before annotations/draft actually exist
                # (A-P3-11).
                data = _read_trash_payload(archive, manifest)
                title = _validate_title_for_chapter(started_chapter,
                                                    str(manifest.get("title") or ""))
                renumbered = started_chapter != int(manifest.get("chapter_id") or 0)
                uid = "" if renumbered else str(manifest.get("chapter_uid") or "")
                if renumbered:
                    uid = wb.chapter_uid(project, started_chapter)
                result = {"content_sha256": payload_sha,
                          "version_id": entry_state.get("current_version_id")}
                response = _finish_trash_restore(
                    project, archive, manifest_path, manifest, safe_entry, started_chapter,
                    renumbered, uid, data, title, result)
                response["recovered"] = True
                return response
            if recorded_id and record and record.get("state") == "committed":
                raise ChapterError("trash_restore_concurrent_modification", status=409,
                                   detail={"message": "还原提交之后已有新版本，已保留当前正文"})
    original_chapter = int(manifest.get("chapter_id") or 0)
    if original_chapter <= 0:
        raise ChapterError("trash_entry_corrupt")
    data = _read_trash_payload(archive, manifest)
    base_op = op_id or f"restore-trash-{uuid.uuid4().hex[:8]}"
    result = None
    chapter = original_chapter
    renumbered = False
    uid = ""
    title = ""
    for attempt in range(5):
        mapping = versions.chapter_map(project)
        chapter = original_chapter
        renumbered = False
        if chapter in mapping:
            chapter = max(mapping) + 1
            renumbered = True
        title = _validate_title_for_chapter(chapter, str(manifest.get("title") or ""))
        uid = "" if renumbered else str(manifest.get("chapter_uid") or "")
        if renumbered:
            uid = wb.chapter_uid(project, chapter)
        commit_op = base_op if attempt == 0 else f"{base_op}-r{attempt}"
        manifest["restore_started_at"] = _now()
        manifest["restore_commit_id"] = commit_op
        manifest["restore_target_chapter"] = chapter
        manifest["restore_op_id"] = op_id
        manifest["restore_stage"] = "body_pending"
        manifest["restored_chapter_uid"] = uid
        try:
            safety.atomic_json(manifest_path, manifest)
        except (OSError, RuntimeError) as exc:
            raise ChapterError("trash_manifest_write_failed") from exc
        saved_index = manifest.get("index_entry")
        archived_versions = saved_index.get("versions") if isinstance(saved_index, dict) else None
        try:
            result = versions.commit_raw_bytes(project, chapter, data, title=title,
                                               op_id=commit_op,
                                               source="trash-restored", allow_new=True,
                                               expect_absent=True,
                                               note=f"从回收站还原 {safe_entry}",
                                               action="trash_restore", archived_versions=archived_versions)
            break
        except versions.VersionConflict as exc:
            code = getattr(exc, "code", None) or str(exc)
            if code == "chapter_exists" and attempt < 4:
                continue
            raise ChapterError(code, status=409) from exc
    assert result is not None
    return _finish_trash_restore(project, archive, manifest_path, manifest, safe_entry,
                                 chapter, renumbered, uid, data, title, result)


def _require_tail_unpublished(project, chapter: int) -> Path:
    mapping = versions.chapter_map(project)
    if chapter not in mapping:
        raise ChapterError("chapter_missing", status=404)
    if chapter != max(mapping):
        raise ChapterError("only_tail_chapter_supported", status=409)
    if _published_state(project, chapter, fail_closed=True)["status"] in {"published", "staged"}:
        raise ChapterError("chapter_published_readonly", status=409)
    return mapping[chapter]


def _split_entry_is_ours(entry: Dict[str, Any], second_sha: str, op_b: str) -> bool:
    """True only when the index entry is still the version this split wrote."""
    if not isinstance(entry, dict) or not entry:
        return False
    if entry.get("current") != second_sha:
        return False
    versions_list = entry.get("versions") if isinstance(entry.get("versions"), list) else []
    if not versions_list:
        return False
    latest = versions_list[-1]
    # Only the newest version identifies the current writer.  A concurrent
    # title-only save can keep the same sha; matching any old op_b entry would
    # then delete that save's index/receipt (P1-03 same-sha residual).
    return (isinstance(latest, dict) and latest.get("op_id") == op_b
            and latest.get("sha256") == second_sha)


def _rollback_split(project, chapter: int, raw: bytes, first_sha: str, second_sha: str,
                    chapter_entry: Dict[str, Any], next_entry: Dict[str, Any],
                    op_a: str, op_b: str, base_title: str) -> Dict[str, Any]:
    """Undo only this split's effects; never overwrite a concurrent save.

    The second half is removed only while its on-disk bytes and index entry
    still carry this split's ``second_sha``/``op_b``.  A page that saved
    ``chapter+1`` after the first commit keeps its body, index entry and
    receipt; the caller reports ``split_rollback_skipped_concurrent`` instead
    of silently deleting another writer's version (A-P1-03).
    """
    path = versions.chapter_path(project, chapter)
    current_sha = versions.file_sha256(path)
    raw_sha = _raw_sha(raw)
    restore_body = current_sha in {raw_sha, first_sha}
    external = current_sha not in {raw_sha, first_sha, None}
    if restore_body and path is not None:
        try:
            versions._write_chapter_bytes(project, chapter, raw, base_title)
        except OSError:
            pass
    second_path = versions.chapter_path(project, chapter + 1)
    second_disk_sha = versions.file_sha256(second_path)
    concurrent = False
    with safety.file_lock(versions._paths(project)["lock"]):
        index = versions.load_index(project)
        current_next = index["chapters"].get(str(chapter + 1)) or {}
        ours = _split_entry_is_ours(current_next, second_sha, op_b)
        changed = False
        if restore_body:
            if isinstance(chapter_entry, dict) and chapter_entry:
                index["chapters"][str(chapter)] = chapter_entry
            else:
                index["chapters"].pop(str(chapter), None)
            changed = True
        if ours:
            if second_path is not None and second_disk_sha == second_sha:
                try:
                    second_path.unlink()
                except OSError:
                    pass
            if isinstance(next_entry, dict) and next_entry:
                index["chapters"][str(chapter + 1)] = next_entry
            else:
                index["chapters"].pop(str(chapter + 1), None)
            changed = True
        else:
            # Do not touch an entry/receipt we cannot prove we created.
            if current_next and current_next != next_entry:
                concurrent = True
            elif second_disk_sha not in {None, second_sha}:
                concurrent = True
            elif second_disk_sha == second_sha and not current_next and second_path is not None:
                # Index write failed after the body landed: remove our own
                # orphan half instead of leaving a duplicate chapter file.
                try:
                    second_path.unlink()
                except OSError:
                    pass
        if changed:
            versions._save_index(project, index)
    for op in (op_a, op_b):
        try:
            versions.discard_commit(project, op)
        except versions.VersionError:
            pass
    # Never drop the chapter+1 receipt here: split does not create receipts,
    # so any receipt belongs to a concurrent save (A-P1-03).
    return {"external_sha": current_sha if external else None, "concurrent": concurrent}


def split_chapter(project, chapter: int, *, offset: int, title: str = "",
                  expected_content_sha256: str = "", op_id: str = "") -> Dict[str, Any]:
    chapter = int(chapter)
    op_id = _validate_op_id(op_id)
    params = {"chapter": chapter, "offset": int(offset), "title": str(title or ""),
              "expected_content_sha256": str(expected_content_sha256 or "")}
    cached, attempt_id = _idempotent_soft(project, "chapter_split", op_id, params)
    if cached is not None:
        return {**cached, "reused": True}
    try:
        with _locked(project, chapter, op_id=op_id or None, action="chapter_split", attempt_id=attempt_id):
            result = _split_chapter_locked(project, chapter, offset=offset, title=title,
                                           expected_content_sha256=expected_content_sha256,
                                           op_id=op_id)
    except Exception:
        _fail_soft(project, "chapter_split", op_id, attempt_id=attempt_id)
        raise
    _finish_soft(project, "chapter_split", op_id, result, attempt_id=attempt_id)
    return result


def _split_chapter_locked(project, chapter: int, *, offset: int, title: str,
                          expected_content_sha256: str, op_id: str) -> Dict[str, Any]:
    path = _require_tail_unpublished(project, chapter)
    raw = path.read_bytes()
    if expected_content_sha256 and expected_content_sha256 != _raw_sha(raw):
        raise ChapterError("concurrent_modification", status=409)
    text = _normalize_lf(_decode(raw))
    points = list(text)
    if not 0 < int(offset) < len(points):
        raise ChapterError("split_offset_invalid")
    first = "".join(points[:int(offset)])
    second = "".join(points[int(offset):])
    if not second.strip():
        raise ChapterError("split_empty_tail")
    if not first.endswith("\n"):
        first += "\n"
    base_title = versions.parse_chapter_name(path.name)[1]
    first_title = _validate_title_for_chapter(chapter, title or base_title)
    second_title = _validate_title_for_chapter(chapter + 1, f"{first_title}（续）")
    first_payload = first.encode("utf-8")
    second_payload = second.encode("utf-8")
    first_sha = _raw_sha(first_payload)
    second_sha = _raw_sha(second_payload)
    op_a = (op_id + "-a") if op_id else f"split-{chapter}-a"
    op_b = (op_id + "-b") if op_id else f"split-{chapter + 1}-b"
    chapter_entry = json.loads(json.dumps(_index_entry(project, chapter), ensure_ascii=False))
    next_entry = json.loads(json.dumps(_index_entry(project, chapter + 1), ensure_ascii=False))
    try:
        # 先落后半章，再截断前半章：即使两次提交之间进程死亡，原文仍完整存在于
        # 前一章，不会出现“后半章永久丢失”；重试可幂等补齐。
        created = versions.commit_raw_bytes(project, chapter + 1, second_payload,
                                            title=second_title, op_id=op_b,
                                            source="split", allow_new=True,
                                            expect_absent=not next_entry,
                                            note="尾章拆分（下）", action="chapter_split")
        versions.commit_raw_bytes(project, chapter, first_payload, title=first_title,
                                  op_id=op_a, source="split",
                                  expected_sha256=_raw_sha(raw), note="尾章拆分（上）",
                                  action="chapter_split")
    except Exception as exc:
        rollback = _rollback_split(project, chapter, raw, first_sha, second_sha,
                                   chapter_entry, next_entry, op_a, op_b, base_title)
        if rollback.get("external_sha") is not None:
            raise ChapterError("split_aborted_concurrent_modification", status=409,
                               detail={"current_content_sha256": rollback["external_sha"]}) from exc
        if rollback.get("concurrent"):
            raise ChapterError("split_rollback_skipped_concurrent", status=409,
                               detail={"new_chapter_id": chapter + 1,
                                       "message": "后半章在拆分期间被并发保存，已保留其正文与版本"}) from exc
        raise
    uid = wb.chapter_uid(project, chapter + 1)
    try:
        from integration import annotations
        migration = annotations.migrate_split(project, chapter, int(offset), text, second)
    except Exception as exc:
        migration = {"annotations": [], "hunks": 0,
                     "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    outcome = versions.reconcile_title(project, chapter, title=first_title, op_id=op_a)
    response = {"status": "split", "chapter_id": chapter, "new_chapter_id": chapter + 1,
                "first_version_id": versions.current_version(project, chapter).get("version_id"),
                "second_version_id": created.get("version_id"),
                "annotations_migrated": len(migration.get("annotations") or []),
                "hunks_migrated": int(migration.get("hunks") or 0),
                "annotations_migration_error": migration.get("error"),
                "title_renamed": bool(outcome.get("title_renamed")),
                "renamed": bool(outcome.get("renamed")),
                "receipt_synced": bool(outcome.get("receipt_synced"))}
    if outcome.get("status") == "partial":
        response["status"] = "partial"
        response["title_conflict"] = bool(outcome.get("title_conflict"))
        if outcome.get("error"):
            response["title_error"] = outcome["error"]
        if outcome.get("conflict_path"):
            response["title_conflict_path"] = outcome["conflict_path"]
        if outcome.get("message"):
            response["title_message"] = outcome["message"]
        if outcome.get("receipt_error"):
            response["receipt_error"] = outcome["receipt_error"]
    return response


def _rollback_merge(project, previous: int, last: int, old_bytes: bytes, merge_sha: str,
                    previous_entry: Dict[str, Any], last_entry: Dict[str, Any],
                    merge_op: str, drop_op: str) -> None:
    path = versions.chapter_path(project, previous)
    current_sha = versions.file_sha256(path)
    restored = False
    if path is not None and current_sha == merge_sha:
        try:
            versions._write_chapter_bytes(project, previous, old_bytes,
                                          versions.parse_chapter_name(path.name)[1])
            restored = True
        except OSError:
            pass
    with safety.file_lock(versions._paths(project)["lock"]):
        index = versions.load_index(project)
        changed = False
        if restored:
            if isinstance(previous_entry, dict) and previous_entry:
                index["chapters"][str(previous)] = previous_entry
            else:
                index["chapters"].pop(str(previous), None)
            changed = True
        if isinstance(last_entry, dict) and last_entry:
            if index["chapters"].get(str(last)) != last_entry:
                index["chapters"][str(last)] = last_entry
                changed = True
        if changed:
            versions._save_index(project, index)
    for op in (merge_op, drop_op):
        try:
            versions.discard_commit(project, op)
        except versions.VersionError:
            pass


def merge_tail(project, *, op_id: str = "", expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    op_id = _validate_op_id(op_id)
    if expected is None:
        try:
            params = _tail_binding(project)
        except ChapterError as exc:
            if exc.code == "merge_needs_two_chapters":
                recovered = _recover_soft_response(project, "chapter_merge", op_id, {})
                if recovered is not None:
                    return {**recovered, "reused": True}
            raise
    else:
        keys = {"previous", "last", "previous_sha256", "last_sha256"}
        if (not isinstance(expected, dict) or set(expected) != keys
                or any(type(expected[key]) is not int or expected[key] <= 0 for key in ("previous", "last"))
                or expected["previous"] + 1 != expected["last"]
                or any(not isinstance(expected[key], str) or not re.fullmatch(r"[a-f0-9]{64}", expected[key])
                       for key in ("previous_sha256", "last_sha256"))):
            raise ChapterError("invalid_merge_binding")
        params = expected
    cached, attempt_id = _idempotent_soft(project, "chapter_merge", op_id, params)
    if cached is not None:
        return {**cached, "reused": True}
    previous, last = params["previous"], params["last"]
    try:
        with _locked(project, previous, op_id=op_id or None, action="chapter_merge", attempt_id=attempt_id):
            with _locked(project, last, op_id=op_id or None, action="chapter_merge", attempt_id=attempt_id):
                if _tail_binding(project) != params:
                    raise ChapterError("merge_target_changed", status=409)
                result = _merge_tail_locked(project, previous, last, op_id, params)
    except Exception:
        _fail_soft(project, "chapter_merge", op_id, attempt_id=attempt_id)
        raise
    _finish_soft(project, "chapter_merge", op_id, result, attempt_id=attempt_id)
    return result


def _tail_binding(project) -> Dict[str, Any]:
    mapping = versions.chapter_map(project)
    if len(mapping) < 2:
        raise ChapterError("merge_needs_two_chapters", status=409)
    last, previous = max(mapping), max(mapping) - 1
    if previous not in mapping:
        raise ChapterError("merge_needs_adjacent_chapters", status=409)
    return {"previous": previous, "last": last,
            "previous_sha256": versions.file_sha256(mapping[previous]),
            "last_sha256": versions.file_sha256(mapping[last])}


def _merge_tail_locked(project, previous: int, last: int, op_id: str, binding: Dict[str, Any]) -> Dict[str, Any]:
    mapping = versions.chapter_map(project)
    if previous not in mapping or last not in mapping or max(mapping) != last:
        raise ChapterError("merge_needs_adjacent_chapters", status=409)
    for number in (last, previous):
        if _published_state(project, number, fail_closed=True)["status"] in {"published", "staged"}:
            raise ChapterError("chapter_published_readonly", status=409)
    old_bytes = mapping[previous].read_bytes()
    tail_bytes = mapping[last].read_bytes()
    previous_sha, last_sha = _raw_sha(old_bytes), _raw_sha(tail_bytes)
    if previous_sha != binding["previous_sha256"] or last_sha != binding["last_sha256"]:
        raise ChapterError("merge_target_changed", status=409)
    tail_raw = _normalize_lf(_decode(tail_bytes))
    first_text = _normalize_lf(_decode(old_bytes)).rstrip()
    second_text = tail_raw.lstrip("\n")
    merged = first_text + "\n\n" + second_text
    title = versions.parse_chapter_name(mapping[previous].name)[1]
    merge_op = (op_id + "-merge") if op_id else f"merge-{previous}-{last}"
    drop_op = (op_id + "-drop") if op_id else f"merge-drop-{last}"
    previous_entry = json.loads(json.dumps(_index_entry(project, previous), ensure_ascii=False))
    last_entry = json.loads(json.dumps(_index_entry(project, last), ensure_ascii=False))
    try:
        result = versions.write_chapter(project, previous, merged, op_id=merge_op,
                                        expected_sha256=previous_sha,
                                        title=title, source="merge", note="尾章合并",
                                        action="chapter_merge")
        deleted = delete_chapter(project, last,
                                 expected_content_sha256=last_sha, op_id=drop_op)
        try:
            from integration import annotations
            migration = _migrate_merged_annotations(
                project, previous, deleted.get("trash_entry"), merged, tail_raw,
                len(first_text) + 2 - (len(tail_raw) - len(second_text)))
        except Exception as exc:
            migration = {"annotations": 0, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    except Exception:
        # 若前半章已是完整合并稿（典型：上次崩溃在合并写入之后、删除尾章之前），
        # 重试只需补删尾章，不能把已合并正文回滚掉。
        try:
            current_prev = versions.chapter_path(project, previous)
            current_last = versions.chapter_path(project, last)
            if (current_prev is not None and current_last is not None
                    and versions.file_sha256(current_last) == last_sha
                    and _normalize_lf(_decode(current_prev.read_bytes())) == merged):
                deleted = delete_chapter(
                    project, last,
                    expected_content_sha256=last_sha, op_id=drop_op)
                try:
                    from integration import annotations
                    migration = _migrate_merged_annotations(
                        project, previous, deleted.get("trash_entry"), merged, tail_raw,
                        len(first_text) + 2 - (len(tail_raw) - len(second_text)))
                except Exception as exc:
                    migration = {"annotations": 0,
                                 "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
                current = versions.current_version(project, previous) or {}
                return {"status": "merged", "chapter_id": previous, "dropped_chapter_id": last,
                        "version_id": current.get("version_id"),
                        "trash_entry": deleted.get("trash_entry"),
                        "annotations_migrated": migration.get("annotations", 0),
                        "annotations_migration_error": migration.get("error")}
        except Exception:
            pass
        # 只回滚本操作改过的两章；绝不整份索引覆盖其他章的并发提交。
        _rollback_merge(project, previous, last, old_bytes, _raw_sha(merged.encode("utf-8")),
                        previous_entry, last_entry, merge_op, drop_op)
        raise
    return {"status": "merged", "chapter_id": previous, "dropped_chapter_id": last,
            "version_id": result.get("version_id"), "trash_entry": deleted.get("trash_entry"),
            "annotations_migrated": migration.get("annotations", 0),
            "annotations_migration_error": migration.get("error")}


def import_preview(project, *, text: str, start_chapter: Optional[int] = None) -> Dict[str, Any]:
    if not isinstance(text, str):
        raise ChapterError("import_content_required")
    try:
        raw_bytes = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ChapterError("invalid_content") from exc
    if len(raw_bytes) > MAX_IMPORT_BYTES:
        raise ChapterError("import_too_large", status=413)
    normalized = _normalize_lf(_strip_bom(text))
    matches = list(_CHAPTER_HEADING.finditer(normalized))
    chapters: List[Dict[str, Any]] = []
    for index, match in enumerate(matches):
        heading = match.group(0).strip()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(normalized)
        body = normalized[match.end():end].strip("\n")
        title = re.sub(r"^第\s*[0-9０-９零〇一二三四五六七八九十百千]+\s*[章节回]\s*", "", heading).strip(" ：:-")
        chapters.append({"index": index + 1, "heading": heading,
                         "title": title or heading, "content": body,
                         "words": _count_words(body)})
    mapping = versions.chapter_map(project)
    start = int(start_chapter or (max(mapping) + 1 if mapping else 1))
    return {"chapters": chapters, "count": len(chapters), "start_chapter": start,
            "total_words": sum(item["words"] for item in chapters)}


def import_chapters(project, *, text: str, start_chapter: Optional[int] = None,
                    preview: bool = True, op_id: str = "") -> Dict[str, Any]:
    op_id = _validate_op_id(op_id)
    if preview:
        return {"status": "preview", **import_preview(project, text=text, start_chapter=start_chapter)}
    lock = lock_manager.hold(project, "book_meta", f"import:{op_id}") if op_id else nullcontext()
    try:
        with lock:
            return _import_chapters_locked(project, text, start_chapter, op_id)
    except lock_manager.LockError as exc:
        raise ChapterError(exc.code, status=exc.status, detail=exc.detail) from exc


def _import_chapters_locked(project, text: str, start_chapter: Optional[int], op_id: str) -> Dict[str, Any]:
    # A legacy interrupted import may have chapter markers but no saved start.
    # Recover its original range before deriving a new tail from the filesystem.
    prior = {}
    expected_completed_json = None
    attempt_id = None
    if op_id:
        for path in versions._paths(project)["commits"].glob(op_id + "-*.json"):
            suffix = path.stem[len(op_id) + 1:]
            if suffix.isdecimal():
                record = _commit_record(project, path.stem)
                if record and record.get("action") == "chapter_import" and record.get("chapter_id") == int(suffix):
                    prior[int(suffix)] = record
    plan = import_preview(project, text=text, start_chapter=start_chapter or (min(prior) if prior else None))
    if op_id:
        identity = str(Path(project).resolve())
        key = wb.idempotency_begin(
            project, actor="author", project_id=identity, action="chapter_import", op_id=op_id,
            params={"text": text, "start_chapter": start_chapter, "preview": False},
            operation_id=str(plan["start_chapter"]), preserve_operation_id=True)
        if key["status"] == "mismatch":
            raise ChapterError("op_id_params_mismatch", status=409)
        if key["status"] == "completed":
            cached = key.get("response")
            if isinstance(cached, dict) and cached.get("count") == plan["count"]:
                return {**cached, "reused": True}
            expected_completed_json = key["record"].get("response_json")
        attempt_id = key.get("attempt_id") or (key.get("record") or {}).get("attempt_id")
        original = str((key.get("record") or {}).get("operation_id") or "")
        if original.isdecimal():
            plan["start_chapter"] = int(original)

    new_records = []
    try:
        entries = []
        existing = versions.chapter_map(project)
        for offset, item in enumerate(plan["chapters"]):
            chapter = plan["start_chapter"] + offset
            title = _validate_title_for_chapter(chapter, item["title"])
            content = _validate_content(item["content"]).encode("utf-8")
            commit_op = f"{op_id}-{chapter}" if op_id else f"import-{chapter}-{uuid.uuid4().hex[:8]}"
            record = prior.get(chapter)
            digest = _raw_sha(content)
            if record and (record.get("content_sha256") != digest or record.get("title") != title):
                raise ChapterError("import_chapter_changed", status=409)
            if record and record.get("state") == "committed":
                _check_import_commit(project, chapter, record)
            elif chapter in existing:
                if (not record or record.get("state") not in {"prepared", "chapter_written"}
                        or versions.file_sha256(existing[chapter]) != digest):
                    raise ChapterError("chapter_exists", status=409)
            entries.append((chapter, title, content, digest, commit_op, record, item["words"]))
        created = []
        for chapter, title, content, digest, commit_op, record, words in entries:
            with _locked(project, chapter):
                if record and record.get("state") == "committed":
                    _check_import_commit(project, chapter, record)
                else:
                    body = versions.chapter_path(project, chapter)
                    if record and versions.discard_unwritten_new_chapter(project, chapter, commit_op, digest):
                        record = None
                    if record:
                        if body is not None and versions.file_sha256(body) != digest:
                            raise ChapterError("chapter_exists", status=409)
                        versions.recover_pending(project, op_id=commit_op)
                        record = _commit_record(project, commit_op)
                        _check_import_commit(project, chapter, record)
                    else:
                        record = versions.commit_raw_bytes(
                            project, chapter, content, title=title, op_id=commit_op,
                            source="imported", allow_new=True, expect_absent=True, note="导入旧稿",
                            action="chapter_import")
                    if body is None:
                        new_records.append(record)
            created.append({"chapter_id": chapter, "title": title, "version_id": record.get("version_id"),
                            "commit_op": commit_op, "words": words})
    except Exception:
        for record in reversed(new_records):
            _rollback_import_chapter(project, record)
        _fail_soft(project, "chapter_import", op_id, attempt_id=attempt_id)
        raise
    response = {"status": "imported", "count": len(created), "chapters": created}
    _finish_soft(project, "chapter_import", op_id, response, expected_completed_json=expected_completed_json,
                 attempt_id=attempt_id)
    return response


def _check_import_commit(project, chapter: int, record: Optional[Dict[str, Any]]) -> None:
    current = versions.current_version(project, chapter) or {}
    if (not record or record.get("state") != "committed"
            or current.get("op_id") != record.get("op_id")
            or current.get("version_id") != record.get("version_id")
            or not _chapter_matches(project, chapter, record.get("content_sha256"))):
        raise ChapterError("import_chapter_changed", status=409)


def _rollback_import_chapter(project, record: Dict[str, Any]) -> None:
    chapter = record["chapter_id"]
    try:
        with _locked(project, chapter):
            with versions.file_lock(versions._paths(project)["lock"]):
                index = versions.load_index(project)
                entry = index["chapters"].get(str(chapter), {})
                path = versions.chapter_path(project, chapter)
                if (path is None or entry.get("current_version_id") != record["version_id"]
                        or versions.file_sha256(path) != record["content_sha256"]
                        or _published_state(project, chapter, fail_closed=True)["status"] != "unpublished"
                        or _chapter_receipt_snapshot(project, chapter)):
                    return
                path.unlink()
                index["chapters"].pop(str(chapter), None)
                versions._save_index(project, index)
                versions._commit_path(project, record["op_id"]).unlink(missing_ok=True)
    except (OSError, RuntimeError, ValueError):
        # If another writer holds the chapter, its work takes precedence.
        return


def author_confirm(project, chapter: int, data: Dict[str, Any]) -> Dict[str, Any]:
    chapter = int(chapter)
    expected_version = str(data.get("expected_version_id") or "").strip()
    expected_sha = str(data.get("expected_content_sha256") or "").strip().lower()
    if not expected_version or not expected_sha:
        raise ChapterError("expected_version_required")
    clear_quality_veto = data.get("clear_quality_veto", False)
    if type(clear_quality_veto) is not bool:
        raise ChapterError("invalid_clear_quality_veto")
    op_id = _validate_op_id(data.get("op_id"))
    params = {"chapter": chapter, "expected_version_id": expected_version,
              "expected_content_sha256": expected_sha, "note": data.get("note")}
    if clear_quality_veto:
        params["clear_quality_veto"] = True
    cached, attempt_id = _idempotent(project, "author_confirm", op_id, params) if op_id else (None, None)
    if cached is not None:
        return {**cached, "reused": True}
    with _locked(project, chapter, op_id=op_id, action="author_confirm", attempt_id=attempt_id):
        path = versions.chapter_path(project, chapter)
        if path is None:
            raise ChapterError("chapter_missing", status=404)
        meta = versions.current_version(project, chapter)
        disk_sha = versions.file_sha256(path)
        indexed_sha = (meta or {}).get("content_sha256") or (meta or {}).get("sha256")
        if (not meta or disk_sha != expected_sha or indexed_sha != disk_sha
                or expected_version not in {meta.get("version_id"), indexed_sha}):
            raise ChapterError("concurrent_modification", status=409,
                               detail={"current_version_id": (meta or {}).get("version_id"),
                                       "current_content_sha256": disk_sha})
        if clear_quality_veto and expected_version != meta.get("version_id"):
            raise ChapterError("expected_version_required")
        raw = path.read_bytes()
        if versions.raw_sha256(raw) != expected_sha:
            raise ChapterError("concurrent_modification", status=409)
        text = _decode(raw)
        title = versions.parse_chapter_name(path.name)[1]
        chapter_uid = wb.chapter_uid(project, chapter)
        contract_hash = safety.creative_contract_hash_for_chapter(project, chapter)
        body_sha = safety.body_digest(text)
        stamp = _now()
        review_updates = {
            "success": True,
            "review_decision": "author_confirmed",
            "needs_revision": False,
            "author_confirmed": True,
            "confirmed_by": "author",
            "confirmed_at": stamp,
            "confirmed_version_id": meta["version_id"],
            "confirmed_content_sha256": indexed_sha,
            "confirmed_title": title,
            "confirmed_title_digest": meta.get("title_digest") or versions.title_digest(title),
            "confirmed_version_fingerprint": meta.get("version_fingerprint"),
            "body_sha256": body_sha,
            "note": str(data.get("note") or "")[:400],
        }
        saved_holder: Dict[str, Any] = {}

        def _mutate_confirm(latest: Dict[str, Any]) -> None:
            current_entry = latest.get(str(chapter))
            if not isinstance(current_entry, dict):
                current_entry = {}
            same_body = current_entry.get("sha256") == disk_sha
            previous_review = current_entry.get("review")
            review = dict(previous_review) if same_body and isinstance(previous_review, dict) else {}
            review.update(review_updates)
            merged = {
                **current_entry,
                "chapter_uid": chapter_uid,
                "destination": str(path.resolve()),
                "sha256": indexed_sha,
                "version_id": meta["version_id"],
                "creative_contract_hash": contract_hash,
                "reviewed_at": (current_entry.get("reviewed_at") or stamp) if same_body else stamp,
                "review": review,
            }
            merged.pop("review_pending", None)
            merged.pop("pending_writer_commit", None)
            merged.pop("review_task_id", None)
            if not same_body:
                for name in ("post_save_pending", "post_save", "candidates", "op_id"):
                    merged.pop(name, None)
            latest[str(chapter)] = merged
            saved_holder["saved"] = merged

        _update_receipts(project, _mutate_confirm)
        saved = saved_holder["saved"]
        if clear_quality_veto:
            from . import quality
            quality.clear_veto(project, chapter, chapter_uid=chapter_uid, version_id=meta["version_id"],
                               digest=disk_sha)
        review = saved["review"]
        memory = None
        if data.get("commit_pending_memory"):
            try:
                from integration import memory_library
                memory = memory_library.commit_candidates(project, chapter,
                                                          body_sha256=body_sha)
            except Exception as exc:
                memory = {"status": "skipped", "error": str(exc)[:200]}
        result = {"status": "confirmed", "chapter_id": chapter, "chapter_uid": saved["chapter_uid"],
                  "version_id": meta["version_id"], "content_sha256": saved["sha256"],
                  "title": title, "review": review, "memory": memory}
        if clear_quality_veto:
            result["quality_veto_cleared"] = True
    if op_id:
        _finish(project, "author_confirm", op_id, result, attempt_id=attempt_id)
    return result


def revoke_author_confirm(project, chapter: int, *, op_id: str = "") -> Dict[str, Any]:
    chapter = int(chapter)
    clean_op = _validate_op_id(op_id) if op_id else None
    attempt_id = None
    if clean_op:
        cached, attempt_id = _idempotent(project, "revoke_author_confirm", clean_op, {"chapter": chapter})
        if cached is not None:
            return {**cached, "reused": True}
    changed_flag = [False]
    with _locked(project, chapter, op_id=clean_op, action="revoke_author_confirm", attempt_id=attempt_id):
        def _mutate_revoke(latest: Dict[str, Any]) -> None:
            entry = latest.get(str(chapter))
            if not isinstance(entry, dict):
                return
            review = dict(entry.get("review") or {})
            if review.get("review_decision") == "author_confirmed" or review.get("author_confirmed"):
                review.update({"author_confirmed": False, "review_decision": "author_revoked",
                               "needs_revision": False, "success": False})
                for key in ("confirmed_version_id", "confirmed_content_sha256", "confirmed_title",
                            "confirmed_title_digest", "confirmed_version_fingerprint", "confirmed_at"):
                    review.pop(key, None)
                entry = {**entry, "review": review}
                latest[str(chapter)] = entry
                changed_flag[0] = True

        _update_receipts(project, _mutate_revoke)
    result = {"status": "revoked", "chapter_id": chapter, "changed": changed_flag[0]}
    if clean_op:
        _finish(project, "revoke_author_confirm", clean_op, result, attempt_id=attempt_id)
    return result


def quick_check(project, chapter: int, *, content: Optional[str] = None) -> Dict[str, Any]:
    started = time.perf_counter()
    if content is not None:
        try:
            text = _normalize_lf(str(content))[:MAX_CONTENT_BYTES]
        except Exception as exc:
            raise ChapterError("invalid_content") from exc
    else:
        path = versions.chapter_path(project, chapter)
        if path is None:
            raise ChapterError("chapter_missing", status=404)
        text = _decode(path.read_bytes())[:MAX_CONTENT_BYTES]
    issues: List[Dict[str, Any]] = []
    try:
        from integration import style_rules
        report = style_rules.check(text, scope="chapter", record=False, project=project)
        for item in report.get("findings", [])[:80]:
            issues.append({"type": "style_rule", "severity": item.get("severity") or "warning",
                           "message": item.get("message") or item.get("rule") or "风格规则命中",
                           "quote": item.get("quote", ""), "start": item.get("start")})
    except Exception:
        pass
    issues.extend(_local_language_issues(text))
    issues.sort(key=lambda item: (item.get("start") is None, item.get("start") or 0))
    stats = {}
    try:
        from integration import style_stats
        stats = style_stats.statistics(text)
    except Exception:
        stats = {}
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    return {"chapter_id": int(chapter), "elapsed_ms": elapsed, "issues": issues,
            "issue_count": len(issues), "stats": stats, "model_calls": 0}


def _local_language_issues(text: str) -> List[Dict[str, Any]]:
    issues = []
    for match in re.finditer(r"([，。！？、；：,.!?;:])\1{1,}", text):
        issues.append({"type": "punctuation_repeat", "severity": "warning",
                       "message": "连续重复标点", "quote": match.group(0), "start": match.start()})
    for match in re.finditer(r"[“”「」『』]", text):
        pass
    opens = text.count("“") + text.count("「") + text.count("『")
    closes = text.count("”") + text.count("」") + text.count("』")
    if opens != closes:
        issues.append({"type": "quote_unbalanced", "severity": "warning",
                       "message": f"成对引号未闭合（开 {opens} / 闭 {closes}）", "quote": "", "start": None})
    for word in ("突然", "不禁", "冷笑", "微微一笑", "倒吸一口凉气"):
        count = text.count(word)
        if count >= 4:
            issues.append({"type": "verbal_tics", "severity": "info",
                           "message": f"高频口癖「{word}」出现 {count} 次", "quote": word,
                           "start": text.find(word)})
    # 第一人称与第三人称在非对白段落的异常切换（粗筛，不阻断保存）
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    first = sum(1 for p in paragraphs if re.search(r"(?<![“”])我(?![^“”]*[”])", p))
    third = sum(1 for p in paragraphs if re.search(r"(他|她)(?![^“”]*[”])", p))
    if first >= 3 and third >= 3:
        issues.append({"type": "person_drift", "severity": "info",
                       "message": "第一人称与第三人称叙述可能混用，请检查视角", "quote": "",
                       "start": None})
    return issues


def sync_memory_preview(project, chapter: int, *, expected_version_id: str = "") -> Dict[str, Any]:
    """Deterministic, non-blocking change triage before any model extraction.

    The actual extraction stays in the memory pipeline; this reports whether a
    one-character core fact change warrants the lightweight badge and binds the
    preview to the exact version that produced it.
    """
    chapter = int(chapter)
    path = versions.chapter_path(project, chapter)
    if path is None:
        raise ChapterError("chapter_missing", status=404)
    meta = versions.current_version(project, chapter)
    if expected_version_id and meta and expected_version_id not in {meta.get("version_id"), meta.get("sha256")}:
        raise ChapterError("concurrent_modification", status=409)
    current_text = _decode(path.read_bytes())
    previous_text = ""
    items = versions.list_versions(project, chapter)
    if len(items) >= 2:
        previous = items[-2]
        try:
            previous_text = versions.read_version(project, chapter, previous.get("version_id") or previous.get("sha256"))["text"]
        except Exception:
            previous_text = ""
    triggers: List[Dict[str, Any]] = []
    if previous_text:
        import difflib
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, previous_text, current_text).get_opcodes():
            if tag == "equal":
                continue
            removed, added = previous_text[i1:i2], current_text[j1:j2]
            if len(removed) + len(added) <= 8:
                fragment = f"{removed}→{added}"
                if re.search(r"(死|活|未|没|不|三|十|百|千|\d)", fragment):
                    triggers.append({"kind": "core_fact_char_change", "before": removed,
                                     "after": added, "position": j1})
    return {"status": "preview", "chapter_id": chapter, "chapter_uid": wb.chapter_uid(project, chapter),
            "version_id": (meta or {}).get("version_id"),
            "content_sha256": versions.file_sha256(path),
            "triggers": triggers[:20], "requires_extraction": True,
            "needs_badge": bool(triggers), "model_calls": 0}


def _search_source_stamp(path: Path) -> Optional[str]:
    try:
        info = path.stat(follow_symlinks=False)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    return f"{path.name}:{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"


def index_project(project, *, force: bool = False) -> Dict[str, Any]:
    """Refresh changed 正文/大纲/设定 files in the local search index."""
    root = Path(project).resolve()
    observed = wb.search_source_state(project)
    files = {}
    for kind, folder in (("chapter", "正文"), ("outline", "大纲"), ("lore", "设定")):
        base = root / folder
        if not base.is_dir() or base.is_symlink() or not base.resolve().is_relative_to(root):
            continue
        for path in sorted(base.iterdir()):
            if path.suffix.lower() != ".md":
                continue
            stamp = _search_source_stamp(path)
            if stamp is None:
                continue
            parsed = versions.parse_chapter_name(path.name) if kind == "chapter" else None
            chapter = parsed[0] if parsed else None
            key = f"正文:{chapter}" if chapter is not None else f"{folder}:{path.name}"
            files[key] = (kind, chapter, path, stamp)
    documents = []
    for key, (kind, chapter, path, stamp) in files.items():
        previous = observed.get(key)
        if not force and previous is not None and previous[-1] == stamp:
            continue
        try:
            text = _decode(path.read_bytes())
        except OSError:
            continue
        if _search_source_stamp(path) == stamp:
            documents.append((key, kind, chapter, path.stem, text, stamp))
    wb.sync_search_sources(project, documents, files.keys(), observed)
    return {"status": "indexed", "documents": len(files)}


def search_project(project, query: str, *, limit: int = 20, reindex: bool = False) -> Dict[str, Any]:
    if not str(query or "").strip():
        return {"query": query, "results": [], "count": 0}
    try:
        index_project(project, force=reindex)
        if reindex:
            wb.rebuild_search(project)
        results = wb.search(project, str(query), limit=limit)
    except (PermissionError, sqlite3.OperationalError) as error:
        sqlite_code = getattr(error, "sqlite_errorcode", 0) & 0xff
        if reindex or not wb.db_path(project).is_file() or not (
                isinstance(error, PermissionError) or sqlite_code == sqlite3.SQLITE_READONLY):
            raise
        results = wb.search(project, str(query), limit=limit, use_existing_index=True)
    return {"query": query, "results": results, "count": len(results)}
