"""双轨质量体检（v0.9.5 四期）。

A 轨是纯本地确定性指标（随时可跑、零模型费用）；B 轨是六维审稿融合，
默认最多两次自动审稿，作者手动触发不受该上限约束。两轨数据都落
``quality_reviews``，仪表盘只读最新一条，不覆盖历史。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from integration import chapter_versions as versions
from integration import workbench_db as wb

DIMENSIONS = ("plot", "character", "prose", "continuity", "pacing", "commercial")
DIMENSION_LABELS = {
    "plot": "情节推进", "character": "人物塑造", "prose": "文笔表达",
    "continuity": "连续性", "pacing": "节奏", "commercial": "商业性",
}
WEIGHTS = {"plot": 0.25, "character": 0.20, "prose": 0.20,
           "continuity": 0.15, "pacing": 0.10, "commercial": 0.10}
MAX_AUTO_REVIEWS = 2
THRESHOLD = 60.0


class QualityError(RuntimeError):
    def __init__(self, code: str, *, status: int = 400, detail: Optional[Dict] = None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.detail = detail or {}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _db_exists(project) -> bool:
    return wb.db_path(project).exists()


def _stored_reviews(project, chapter=None) -> List[Dict[str, Any]]:
    """Read the existing quality table without migrating older databases."""
    if not _db_exists(project):
        return []
    try:
        with wb.connect(project, readonly=True) as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quality_reviews'").fetchone()
            if exists is None:
                return []
            if chapter is None:
                rows = db.execute("SELECT * FROM quality_reviews ORDER BY id DESC")
            else:
                rows = db.execute("SELECT * FROM quality_reviews WHERE chapter_id=? ORDER BY id DESC",
                                  (int(chapter),))
            return [dict(row) for row in rows]
    except (sqlite3.Error, OSError):
        raise QualityError("db_unavailable", status=503,
                           detail={"reason": "database_unavailable"}) from None


def _ensure_writable(project) -> None:
    if not _db_exists(project):
        wb.initialize(project)
        return
    from integration import maintenance
    maintenance.ensure_schema(project)
    wb.initialize(project)


def _decode_chapter(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").lstrip("\ufeff")


def _chapter_text(path: Path) -> str:
    return _decode_chapter(path.read_bytes())


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def local_scores(text: str) -> Dict[str, float]:
    """A 轨：确定性的六维粗估，不调用模型。"""
    chars = len(text)
    paragraphs = [line for line in text.split("\n") if line.strip()]
    dialogue = sum(1 for line in paragraphs if re.search(r"[“”\"「」]", line))
    unique = len(set(text))
    repeated = 0
    for line in paragraphs:
        if len(line) > 8 and text.count(line) > 3:
            repeated += 1
    length_score = _clamp(50 + min(40, chars / 60))
    prose = _clamp(52 + min(28, unique / 25) - repeated * 5)
    character = _clamp(48 + min(30, dialogue * 2.5))
    plot = _clamp(45 + min(35, len(paragraphs) * 0.8))
    continuity = _clamp(70 - repeated * 6)
    pacing = _clamp(88 - abs(len(paragraphs) - 18) * 1.6)
    commercial = _clamp(50 + min(25, dialogue * 2) + (8 if chars > 1200 else 0))
    return {"plot": round(plot, 1), "character": round(character, 1), "prose": round(prose, 1),
            "continuity": round(continuity, 1), "pacing": round(pacing, 1),
            "commercial": round(commercial, 1)}


def fuse(judgments: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """六维加权融合；缺维度或越界直接拒绝，避免“平均出一个假高分”。"""
    rows = list(judgments)
    if not rows:
        raise QualityError("review_required")
    totals = {dim: [] for dim in DIMENSIONS}
    for row in rows:
        scores = row.get("scores") if isinstance(row, dict) else None
        if not isinstance(scores, dict):
            raise QualityError("invalid_scores")
        for dim in DIMENSIONS:
            if dim not in scores:
                raise QualityError("missing_dimension", detail={"dimension": dim})
            value = scores[dim]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise QualityError("invalid_score", detail={"dimension": dim})
            if not 0 <= float(value) <= 100:
                raise QualityError("score_out_of_range", detail={"dimension": dim})
            totals[dim].append(float(value))
    average = {dim: round(sum(values) / len(values), 2) for dim, values in totals.items()}
    total = round(sum(average[dim] * WEIGHTS[dim] for dim in DIMENSIONS), 2)
    verdict = "pass" if total >= 75 else ("revise" if total >= THRESHOLD else "block")
    return {"scores": average, "total": total, "verdict": verdict,
            "weights": dict(WEIGHTS), "reviewers": len(rows)}


def _content_sha(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _review_key(version_id: str, text: str) -> str:
    """Review identity: the version id, or the body hash for legacy chapters.

    A chapter created by ``import_chapters`` has no ``chapter_versions`` row;
    storing ``version_id=''`` made the auto-review limit count *every* historic
    B-track review forever and made staleness undetectable (audit C-12).
    """
    if version_id:
        return version_id
    return "sha256:" + _content_sha(text)


def _tracked_version(project, chapter: int, digest: str, *, index=None) -> str:
    meta = versions.current_version(project, chapter, index=index) or {}
    return str(meta.get("version_id") or "") if meta.get("sha256") == digest else ""


def _current_review_identity(project, chapter: int, path: Path, index):
    try:
        raw = path.read_bytes()
    except OSError:
        return "", ""
    digest = versions.raw_sha256(raw)
    current_id = _tracked_version(project, chapter, digest, index=index)
    return _review_key(current_id, _decode_chapter(raw)), digest


def effective_review(rows, keys, digest, legacy_key):
    """Choose the newest publication evidence for this exact body and version."""
    legacy_seen = False
    has_evidence = False
    for row in rows:
        if (not isinstance(row, dict) or row.get("evidence_sha256") == ""
                or str(row.get("reviewer") or "").strip() in ("", "A-local")):
            continue
        has_evidence = True
        stored = str(row.get("version_id") or "")
        evidence = row.get("evidence_sha256")
        if evidence and stored in keys and evidence == digest:
            return row, has_evidence
        if evidence is None and legacy_key and stored == legacy_key and not legacy_seen:
            legacy_seen = True
            if row.get("verdict") == "block":
                return row, has_evidence
    return None, has_evidence


def review(project, chapter: int, *, judgments: Optional[Iterable[Dict[str, Any]]] = None,
           reviewer: str = "auto", force: bool = False,
           expected_content_sha256: str = "", reviewed_sha256: str = "") -> Dict[str, Any]:
    chapter = int(chapter)
    if reviewer not in {"auto", "author"}:
        raise QualityError("invalid_reviewer")
    judgment_list = list(judgments) if judgments is not None else None
    if judgment_list is not None and len(judgment_list) > 8:
        raise QualityError("too_many_reviewers")
    path = versions.chapter_path(project, chapter)
    if path is None:
        raise QualityError("chapter_missing", status=404)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if ((expected_content_sha256 and expected_content_sha256 != digest)
            or (reviewed_sha256 and (judgment_list is None or reviewed_sha256 != digest))):
        raise QualityError("chapter_changed", status=409)
    text = _decode_chapter(raw)
    version_id = _tracked_version(project, chapter, digest)
    review_key = _review_key(version_id, text)
    # 审计 C-02：chapter_uid 在写事务之前解析，避免嵌套 BEGIN IMMEDIATE。
    chapter_uid = wb.chapter_uid(project, chapter)
    rows = judgment_list if judgment_list is not None else [
        {"scores": local_scores(text), "reviewer": "A-local"},
    ]
    fused = fuse(rows)
    _ensure_writable(project)
    stored_reviewer = reviewer if judgment_list is not None else "A-local"
    evidence = reviewed_sha256
    if judgment_list is not None and fused["verdict"] == "block":
        evidence = evidence or expected_content_sha256
    # 审计 C-25：传了 judgments 就是 B 轨，与 reviewer 名字无关。
    track = "B" if judgment_list is not None else "A"
    with wb.write_tx(project) as db:
        if judgment_list is not None and reviewer != "author" and not force:
            row = db.execute("SELECT COUNT(*) FROM quality_reviews WHERE chapter_id=? AND "
                             "reviewer NOT IN ('author','A-local') AND version_id=?",
                             (chapter, review_key)).fetchone()
            if int(row[0] if row else 0) >= MAX_AUTO_REVIEWS:
                raise QualityError("auto_review_limit", status=409,
                                   detail={"max_auto_reviews": MAX_AUTO_REVIEWS})
        db.execute("INSERT INTO quality_reviews(chapter_id, chapter_uid, version_id, reviewer, "
                   "scores_json, evidence_sha256, total, verdict, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                   (chapter, chapter_uid, review_key, stored_reviewer,
                    json.dumps(fused["scores"], ensure_ascii=False), evidence or "", fused["total"],
                    fused["verdict"], _now()))
    return {"status": "reviewed", "chapter_id": chapter, "version_id": version_id,
            "review_key": review_key, **fused, "track": track}


def history(project, chapter: int) -> List[Dict[str, Any]]:
    rows = _stored_reviews(project, chapter)
    for item in rows:
        try:
            item["scores"] = json.loads(item.pop("scores_json", "{}"))
        except (TypeError, ValueError):
            item["scores"] = {}
    return rows


def clear_veto(project, chapter: int, *, chapter_uid: str, version_id: str, digest: str) -> None:
    """Record an explicit author decision for the exact confirmed version."""
    _ensure_writable(project)
    with wb.write_tx(project) as db:
        db.execute("INSERT INTO quality_reviews(chapter_id, chapter_uid, version_id, reviewer, "
                   "scores_json, evidence_sha256, total, verdict, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                   (chapter, chapter_uid, version_id, "author", "{}", digest, 0, "veto_cleared", _now()))


def dashboard(project, *, limit: int = 200, offset: int = 0) -> Dict[str, Any]:
    mapping = versions.chapter_map(project)
    history_by_chapter = {}
    for row in _stored_reviews(project):
        history_by_chapter.setdefault(int(row["chapter_id"]), []).append(row)
    index = versions.load_index(project) if history_by_chapter else None
    order = sorted(mapping)
    total_chapters = len(order)
    offset = max(0, int(offset))
    limit = max(1, int(limit))
    # 审计 C3-27：averages/reviewed 必须是全书聚合，不能随分页窗口变化。
    # stale 判定对全书只做一次，窗口渲染直接复用。
    stale_by_chapter: Dict[int, bool] = {}
    effective_by_chapter = {}
    b_track_rows = []
    local_checked = 0
    b_track_reviewed = 0
    passed_count = 0
    blocked_count = 0
    revise_count = 0
    effective_counts = {"pass": 0, "block": 0, "revise": 0}
    for chapter in order:
        rows = history_by_chapter.get(chapter)
        if not rows:
            continue
        row = rows[0]
        stored_key = str(row.get("version_id") or "")
        current_key, digest = _current_review_identity(project, chapter, mapping[chapter], index)
        effective, _ = effective_review(rows, {current_key, "sha256:" + digest}, digest, current_key)
        verdict = (effective or {}).get("verdict")
        effective_by_chapter[chapter] = verdict
        if verdict in effective_counts:
            effective_counts[verdict] += 1
        stale = not current_key or stored_key != current_key
        stale_by_chapter[chapter] = stale
        if not stale:
            reviewer_name = str(row.get("reviewer") or "").strip()
            if reviewer_name in ("", "A-local"):
                local_checked += 1
                continue
            verdict_val = str(row.get("verdict") or "")
            if verdict_val == "veto_cleared":
                continue
            b_track_reviewed += 1
            if verdict_val == "pass":
                passed_count += 1
            elif verdict_val == "block":
                blocked_count += 1
            elif verdict_val == "revise":
                revise_count += 1
            try:
                scores = json.loads(row.get("scores_json") or "{}")
            except ValueError:
                scores = {}
            if isinstance(scores, dict):
                b_track_rows.append(scores)
    window = order[offset:offset + limit]
    chapters = []
    for chapter in window:
        rows = history_by_chapter.get(chapter)
        row = rows[0] if rows else None
        item = {"chapter_id": chapter, "title": versions.parse_chapter_name(mapping[chapter].name)[1]}
        item["effective_verdict"] = effective_by_chapter.get(chapter)
        if row:
            try:
                item["scores"] = json.loads(row["scores_json"])
            except ValueError:
                item["scores"] = {}
            item.update({"total": None if row["verdict"] == "veto_cleared" else row["total"],
                         "verdict": row["verdict"],
                         "reviewed_at": row["created_at"], "version_id": row["version_id"],
                         "review_key": row["version_id"]})
            # 审计 C-12：无版本章节用正文哈希比较，重写后必须显示 stale。
            item["stale_review"] = stale_by_chapter.get(chapter, False)
            if item["stale_review"]:
                item["verdict"] = "stale"
        else:
            try:
                item["scores"] = local_scores(_chapter_text(mapping[chapter]))
                item["total"] = round(sum(item["scores"][dim] * WEIGHTS[dim] for dim in DIMENSIONS), 2)
                item["verdict"] = "unreviewed"
            except (QualityError, OSError):
                # 审计 C-27：一章在两次系统调用之间消失时，降级该行而不是整盘 404。
                item["scores"] = {}
                item["total"] = None
                item["verdict"] = "missing"
            item["reviewed_at"] = None
            item["stale_review"] = False
        item["flags"] = [DIMENSION_LABELS[dim] for dim in DIMENSIONS
                         if item["scores"].get(dim, 100) < THRESHOLD]
        chapters.append(item)
    averages = {dim: round(sum(row.get(dim, 0) for row in b_track_rows) / max(1, len(b_track_rows)), 2)
                for dim in DIMENSIONS}
    return {"chapters": chapters, "averages": averages,
            "labels": DIMENSION_LABELS, "weights": dict(WEIGHTS),
            "reviewed": b_track_reviewed, "b_track_reviewed": b_track_reviewed,
            "local_checked": local_checked, "passed": passed_count,
            "blocked": blocked_count, "revise": revise_count,
            "effective_verdict_counts": effective_counts,
            "unreviewed": max(0, total_chapters - b_track_reviewed),
            "total": total_chapters, "total_chapters": total_chapters,
            "returned": len(chapters), "offset": offset, "limit": limit,
            "truncated": offset + len(chapters) < total_chapters}
