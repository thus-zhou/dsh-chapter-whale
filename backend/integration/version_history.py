"""章节历史、最佳版本推荐与恢复（只读推荐，恢复是显式操作）。

版本数据来自 :mod:`chapter_versions`；审查回执与质量报告的关联只按哈希匹配，
不猜章号，也不把过期报告当成通过依据。
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import chapter_versions

SCHEMA_VERSION = 1
_MAX_VERSIONS = 200


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8-sig")
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def attempts(project, chapter: int) -> List[Dict[str, Any]]:
    """该章的全部审查回执，按时间倒序。"""
    folder = Path(project) / ".webnovel" / "review_attempts"
    if not folder.is_dir():
        return []
    rows = []
    for path in folder.glob(f"{int(chapter):04d}-*.json"):
        record = _read_json(path)
        if record.get("chapter_id") in (int(chapter), str(int(chapter))):
            rows.append(record)
    rows.sort(key=lambda item: item.get("reviewed_at") or "", reverse=True)
    return rows


def _reports(project, chapter: int) -> List[Dict[str, Any]]:
    from . import quality_gate

    return quality_gate.history(project, chapter)


def _attach(meta: Dict[str, Any], receipts: List[Dict[str, Any]], reports: List[Dict[str, Any]],
            config=None, contract_hash="") -> Dict[str, Any]:
    from . import quality_gate

    digest = meta.get("body_digest")
    sha = meta.get("sha256")
    version_uid = meta.get("version_id")
    body_refs = {value for value in (digest, sha) if value}
    linked = [receipt for receipt in receipts if receipt.get("body_sha256") in body_refs]
    matching_reports = [record for record in reports if record.get("body_sha256") in body_refs]
    report = next((record for record in matching_reports
                   if version_uid and record.get("version_id") == version_uid), None)
    if report is None:
        # Older records carry the body SHA as their version reference, or
        # omit the version reference entirely. A specific other UID never
        # follows the body to a retitle or restore.
        report = next((record for record in matching_reports
                       if record.get("version_id") in ("", None, sha)), None)
    quality = None
    if report:
        review = report.get("review") or {}
        gate = quality_gate.judge(review, config)
        bound_contract = report.get("contract_hash")
        stale_reason = ("contract_unbound" if not bound_contract else "contract_changed") if (
            (contract_hash or bound_contract) and bound_contract != contract_hash) else None
        computed = gate.get("computed") or {}
        quality = {
            "report_id": report.get("report_id"),
            "pass": gate.get("quality_pass") is True and stale_reason is None,
            "stale_reason": stale_reason,
            "total": computed.get("total"),
            "blocking": len(computed.get("blocking") or []),
            "created_at": report.get("created_at"),
        }
    return {
        "version_id": sha,
        "version_uid": meta.get("version_id"),
        "content_sha256": meta.get("content_sha256") or sha,
        "title_digest": meta.get("title_digest"),
        "version_fingerprint": meta.get("version_fingerprint"),
        "seq": meta.get("seq"),
        "version_seq": meta.get("version_seq") or meta.get("seq"),
        "sha256": sha,
        "body_digest": digest,
        "bytes": meta.get("bytes"),
        "source": meta.get("source"),
        "op_id": meta.get("op_id"),
        "run_id": meta.get("run_id"),
        "attempt_id": meta.get("attempt_id"),
        "parent": meta.get("parent"),
        "title": meta.get("title"),
        "note": meta.get("note"),
        "created_at": meta.get("created_at"),
        "current": bool(meta.get("current")),
        "reviews": [
            {
                "reviewed_at": row.get("reviewed_at"),
                "decision": (row.get("review") or {}).get("review_decision"),
                "needs_revision": (row.get("review") or {}).get("needs_revision"),
            }
            for row in linked[:3]
        ],
        "quality": quality,
    }


def history(project, chapter: int, *, limit: int = _MAX_VERSIONS, config=None) -> Dict[str, Any]:
    """版本列表：轮次倒序，带原稿/当前/候选引用与关联的质量结论。"""
    versions = chapter_versions.list_versions(project, chapter)
    current = chapter_versions.current_version(project, chapter)
    current_id = (current or {}).get("sha256")
    current_uid = (current or {}).get("version_id")
    receipts = attempts(project, chapter)
    reports = _reports(project, chapter)
    from . import bridge
    contract_hash = bridge.creative_contract_hash(project)
    rows = []
    for meta in reversed(versions[-limit:]):
        meta = dict(meta)
        meta["current"] = (meta.get("version_id") == current_uid if current_uid
                           else bool(current_id and meta.get("sha256") == current_id))
        rows.append(_attach(meta, receipts, reports, config, contract_hash))
    from . import revision_plan

    preview = revision_plan.public(project, chapter).get("preview")
    return {
        "schema_version": SCHEMA_VERSION,
        "chapter_id": int(chapter),
        "current_version_id": current_id,
        "current_version_uid": current_uid,
        "versions": rows,
        "pending_preview": preview,
        "count": len(rows),
    }


def read(project, chapter: int, version_id: str) -> Dict[str, Any]:
    """按需读取某一版正文（大文本不随列表返回）。接受 ver_* 或 64 位 sha256。"""
    result = chapter_versions.read_version(project, chapter, version_id)
    meta = result.get("meta") or {}
    return {
        "chapter_id": int(chapter),
        "version_id": result.get("sha256"),
        "version_uid": meta.get("version_id"),
        "sha256": result.get("sha256"),
        "body": result.get("text") or "",
        "bytes": len((result.get("text") or "").encode("utf-8")),
    }


def _rank_key(row: Dict[str, Any]) -> tuple:
    quality = row.get("quality") or {}
    passed = quality.get("pass") is True
    total = quality.get("total")
    return (
        0 if passed else 1,
        quality.get("blocking") if quality.get("blocking") is not None else 99,
        -(total if isinstance(total, (int, float)) else -1),
        row.get("bytes") or 0,
        row.get("created_at") or "",
    )


def best(project, chapter: int, *, config=None) -> Dict[str, Any]:
    """推荐候选：先满足硬检查与质量门槛，再比较严重问题、分项与改动范围。

    只给建议，从不改写当前正文；作者手动选定或恢复的正文不会被后台覆盖。
    """
    data = history(project, chapter, config=config)
    if not data["versions"]:
        return {"chapter_id": int(chapter), "status": "no_versions", "recommended": None,
                "note": "还没有保存过的版本", "compared": []}
    scored = [row for row in data["versions"] if row.get("quality")]
    if not scored:
        current = next((row for row in data["versions"] if row.get("current")), data["versions"][0])
        return {
            "chapter_id": int(chapter),
            "status": "no_passing_version",
            "recommended": current,
            "note": "还没有质量报告；当前正文保持不变，先审查再比较版本",
            "compared": [],
        }
    ranked = sorted(scored, key=_rank_key)
    top = ranked[0]
    quality = top.get("quality") or {}
    status = "passing" if quality.get("pass") is True else "no_passing_version"
    note = ("仅为推荐，不会自动覆盖当前正文；恢复需要作者确认" if status == "passing"
            else "没有质量通过的版本；下表只作参考，不会自动覆盖当前正文")
    return {
        "chapter_id": int(chapter),
        "status": status,
        "recommended": top,
        "note": note,
        "compared": [
            {
                "version_id": row.get("version_id"),
                "pass": (row.get("quality") or {}).get("pass"),
                "total": (row.get("quality") or {}).get("total"),
                "blocking": (row.get("quality") or {}).get("blocking"),
                "bytes": row.get("bytes"),
                "created_at": row.get("created_at"),
            }
            for row in ranked[:5]
        ],
    }


def restore(project, chapter: int, version_id: str, *, op_id: Optional[str] = None,
            config=None, restore_title: bool = True) -> Dict[str, Any]:
    """恢复旧版本：备份当前稿、登记新版本、重算报告有效性。

    失效只由 ``chapter_versions`` 提交层触发一次（方案 01 §2.2 第 6 条），
    这里不再重复调用 ``invalidation.invalidate()``。
    """
    before = chapter_versions.current_version(project, chapter)
    snapshot = chapter_versions.snapshot(project, chapter, source="backup", note=f"恢复前备份（来自 {version_id[:12]}）")
    identifier = op_id or f"restore-{uuid.uuid4().hex}"
    result = chapter_versions.restore_version(project, chapter, version_id, op_id=identifier,
                                              note=f"恢复 {version_id[:12]}",
                                              restore_title=restore_title)
    from . import quality_gate

    after = chapter_versions.current_version(project, chapter)
    report = quality_gate.status(project, chapter, config=config)
    impact = result.get("invalidation") or {}
    backup = snapshot or before or {}
    partial = (result.get("status") == "partial"
               or result.get("title_renamed") is False)
    return {
        "status": "partial" if partial else "restored",
        "chapter_id": int(chapter),
        "op_id": identifier,
        "version_id": (after or {}).get("sha256"),
        "sha256": (after or {}).get("sha256"),
        "version_uid": (after or {}).get("version_id"),
        "backup_version_id": backup.get("sha256"),
        "backup_version_uid": backup.get("version_id"),
        "report_status": report,
        "invalidated": impact.get("marked", []),
        "index_rebuilt": bool(impact.get("rebuilt")),
        "title_renamed": result.get("title_renamed"),
        "title_conflict": result.get("title_conflict"),
        "receipt_synced": result.get("receipt_synced"),
        "commit": result,
    }


def workbench(project, chapter: int, *, config=None) -> Dict[str, Any]:
    """章节质量工作台的最小聚合视图：报告、版本、候选与最佳推荐。"""
    from . import quality_gate, revision_plan

    latest = history(project, chapter, limit=20, config=config)
    return {
        "chapter_id": int(chapter),
        "report": quality_gate.public_report(project, chapter, config),
        "history": latest,
        "preview": revision_plan.public(project, chapter).get("preview"),
        "best": best(project, chapter, config=config),
    }


# Sources that mean "the author changed this by hand" (as opposed to the
# writing engine or the agent).  Rolling such a chapter back would throw away
# the author's own work, so a rewind preview calls it a conflict.
AUTHOR_SOURCES = frozenset({"author_edit", "manual", "author_new", "author_confirmed", "client",
                            "chapter_editor", "imported"})


def _instant(value: Any):
    from datetime import datetime, timezone

    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def changes_since(project, at: str) -> Dict[str, Any]:
    """Which chapters changed after ``at`` and what rolling each back would do.

    Read only.  For every chapter whose current text differs from the text it
    had at ``at`` this reports one row:

    * ``action`` ``restore`` (go back to ``to_version``) or ``trash`` (the
      chapter did not exist yet, so rolling back moves it to the recycle bin);
    * ``blocked`` with a reason when it must not be touched: it has been
      published or staged for publishing, or (for ``trash``) it is not the
      last chapter;
    * ``conflict`` ``author_edit`` when the author edited it by hand after
      ``at``.

    Chapters with no saved history at all are listed under ``unknown``: their
    past cannot be reconstructed, so they are never rolled back.
    """
    from . import chapter_editor

    moment = _instant(at)
    if moment is None:
        raise ValueError("时间点无效")
    index = chapter_versions.load_index(project)
    entries = index.get("chapters") or {}
    on_disk = chapter_versions.chapter_map(project)
    numbers = sorted({int(key) for key in entries if str(key).isdigit()} | set(on_disk))
    rows: List[Dict[str, Any]] = []
    unknown: List[int] = []
    last = max(on_disk) if on_disk else 0
    for number in numbers:
        entry = entries.get(str(number)) or {}
        versions = [meta for meta in (entry.get("versions") or []) if isinstance(meta, dict)]
        if not versions:
            if number in on_disk:
                unknown.append(number)
            continue
        current = chapter_versions.current_version(project, number, index=index)
        if number not in on_disk:
            continue  # already gone (deleted or moved to the recycle bin)
        before = [meta for meta in versions if (_instant(meta.get("created_at")) or moment) <= moment]
        after = [meta for meta in versions if (_instant(meta.get("created_at")) or moment) > moment]
        if not after:
            continue
        target = before[-1] if before else None
        if target is not None and current is not None and target.get("sha256") == current.get("sha256") \
                and (target.get("title") or "") == (current.get("title") or ""):
            continue
        if target is None and any(meta.get("source") in ("legacy-adopted", "originals-legacy") for meta in versions):
            unknown.append(number)
            continue
        title = (current or {}).get("title") or chapter_versions.parse_chapter_name(on_disk[number].name)[1]
        row: Dict[str, Any] = {
            "chapter": number,
            "title": title,
            "action": "restore" if target is not None else "trash",
            "from_version": (current or {}).get("version_id") or (current or {}).get("sha256"),
            "from_sha256": (current or {}).get("sha256"),
            "to_version": (target or {}).get("version_id") or (target or {}).get("sha256"),
            "to_sha256": (target or {}).get("sha256"),
            "to_created_at": (target or {}).get("created_at"),
            "changes": len(after),
            "sources": sorted({str(meta.get("source") or "") for meta in after} - {""}),
            "conflict": "author_edit" if any(meta.get("source") in AUTHOR_SOURCES for meta in after) else None,
            "blocked": None,
        }
        try:
            published = chapter_editor._published_state(project, number, fail_closed=True)["status"]
        except Exception:  # noqa: BLE001 - unreadable receipts must fail closed
            published = "unknown_receipts_corrupt"
        if published in ("published", "staged", "unknown_receipts_corrupt"):
            row["blocked"] = {"published": "published", "staged": "staged"}.get(published, "receipts_unreadable")
        rows.append(row)
    # New chapters go to the recycle bin from the end backwards, so only a
    # run of them at the very end of the book can go; a new chapter with an
    # older chapter after it stays.
    trashable = {row["chapter"] for row in rows if row["action"] == "trash" and not row["blocked"]}
    tail = set()
    number = last
    while number in trashable:
        tail.add(number)
        number -= 1
    for row in rows:
        if row["action"] == "trash" and not row["blocked"] and row["chapter"] not in tail:
            row["blocked"] = "not_last_chapter"
    return {"schema_version": SCHEMA_VERSION, "at": at, "chapters": rows, "unknown": unknown}
