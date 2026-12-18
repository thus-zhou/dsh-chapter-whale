"""Severity circuit breaker for unattended writing (0.8.6).

A chapter handed to the author is normally saved and writing continues: prose,
dialogue and style problems do not get worse by writing the next chapter. A
*critical, evidenced* conflict with established canon (setting, character
identity or timeline) does: every later chapter would be built on it. Such a
handoff puts the book on hold. Batch writing, daily delivery and queue tasks
all go through ``writer_runner.generate_chapter``, which refuses to start a
new chapter while the hold is active.

The hold lifts by itself once the held chapter is no longer the same pending
handoff: the author approved it, edited the body, or the chapter was removed.
Facts from a handoff chapter already stay out of shared memory until approval
(``writer_runner._commit_review_candidates``).
"""
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

CANON_DIMENSIONS = {"setting", "character"}
TIMELINE = re.compile(r"时间线|时序|前后矛盾|与第?\s*[0-9零一二三四五六七八九十百]+\s*章(?:矛盾|冲突|不符)|已死|复活|死而复生|年龄|日期")


class ContinuityHold(RuntimeError):
    """Raised before writing a new chapter while a canon conflict awaits the author."""

    failure_kind = "continuity_hold"

    def __init__(self, hold: Dict[str, Any]):
        self.hold = hold
        first = (hold.get("issues") or [{}])[0]
        super().__init__(
            f"第{hold.get('chapter')}章有设定/人物/时间线的严重冲突，已暂停后续写作和日更："
            f"{first.get('issue') or '见审稿意见'}。请先处理该章（人工批准或修改正文）后再继续。")


def _path(project) -> Path:
    return Path(project) / ".webnovel" / "continuity_hold.json"


def _issues(review: Any) -> List[Dict[str, Any]]:
    if not isinstance(review, dict):
        return []
    quality = review.get("quality") if isinstance(review.get("quality"), dict) else {}
    rows = quality.get("issues")
    if isinstance(rows, list) and rows:
        return [row for row in rows if isinstance(row, dict)]
    try:
        from . import quality_score
        return [row for row in quality_score.extract(review.get("raw_review") or "").get("issues", [])
                if isinstance(row, dict)]
    except Exception:  # noqa: BLE001 - an unparsable review never holds the book
        return []


def severe_issues(review: Any) -> List[Dict[str, Any]]:
    """Critical issues with evidence about canon: setting, character, or timeline."""
    found = []
    for row in _issues(review):
        if row.get("severity") != "critical" or not str(row.get("evidence") or "").strip():
            continue
        text = f"{row.get('issue') or ''} {row.get('evidence') or ''}"
        if row.get("dimension") in CANON_DIMENSIONS or TIMELINE.search(text):
            found.append({"dimension": row.get("dimension"), "issue": str(row.get("issue") or "")[:300],
                          "evidence": str(row.get("evidence") or "")[:300]})
    return found


def read(project) -> Optional[Dict[str, Any]]:
    try:
        value = json.loads(_path(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("chapter"), int) else None


def _write(project, value: Dict[str, Any]) -> None:
    path = _path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".hold-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def clear(project) -> bool:
    try:
        _path(project).unlink()
        return True
    except FileNotFoundError:
        return False


def record(project, chapter: int, review: Any, body_sha256: str) -> Optional[Dict[str, Any]]:
    """Put the book on hold when a handoff review carries a severe canon conflict."""
    issues = severe_issues(review)
    if not issues:
        return None
    value = {"schema": 1, "chapter": int(chapter), "body_sha256": str(body_sha256 or ""),
             "issues": issues[:5], "created_at": datetime.now(timezone.utc).isoformat()}
    _write(project, value)
    return value


def active(project, receipts: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The hold if it still applies; a stale hold is removed."""
    hold = read(project)
    if hold is None:
        return None
    if receipts is None:
        try:
            raw = json.loads((Path(project) / ".webnovel" / "writer_receipts.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raw = {}
        receipts = raw if isinstance(raw, dict) else {}
    entry = receipts.get(str(hold["chapter"])) if isinstance(receipts, dict) else None
    review = entry.get("review") if isinstance(entry, dict) and isinstance(entry.get("review"), dict) else {}
    pending = (review.get("review_decision") == "needs_human_review"
               and review.get("human_review_required") is True
               and str(review.get("body_sha256") or "").lower() == str(hold.get("body_sha256") or "").lower())
    if pending and _body_unchanged(entry):
        return hold
    clear(project)
    return None


def _body_unchanged(entry: Dict[str, Any]) -> bool:
    destination = entry.get("destination")
    expected = entry.get("sha256")
    if not destination or not expected:
        return True
    try:
        return hashlib.sha256(Path(destination).read_bytes()).hexdigest() == expected
    except OSError:
        return False


def require_clear(project, chapter: int) -> None:
    """Refuse to start a later chapter while an earlier canon conflict is pending."""
    hold = active(project)
    if hold is not None and int(chapter) > int(hold["chapter"]):
        raise ContinuityHold(hold)
