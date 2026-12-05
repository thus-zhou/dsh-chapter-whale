"""发布状态回写：真实入队/发布成功后写 ``writer_receipts``（E-01）。

读侧 :func:`integration.chapter_editor._published_state` 只认两个事实：
``published_sha256``（或 ``publish.sha256``）表示已发布，``staged_at`` 表示已入队。
本模块是这两个字段唯一的生产者，边界如下：

* 写入前重新解析该章正文：摘要必须等于当前磁盘正文，或该章版本库里的真实
  历史版本；调用方随便给的摘要不会被写成发布事实（E-03 的伪造正文场景）。
* 在 ``receipts.lock`` 内读取最新回执再原子合并：保留审查结果、其他章节以及
  ``destination``/``sha256`` 等既有字段，兼容没有发布字段的旧回执。
* 写入失败（锁忙、回执损坏）返回 ``recorded=False``，绝不伪造成功；真实平台
  写入已经完成时调用方不应因此回滚发布，只需把原因暴露给诊断面板。
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from fanqie_auto_publish import publication_safety as safety

from . import chapter_versions

RECEIPTS_NAME = "writer_receipts.json"
LOCK_NAME = "receipts.lock"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _now() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def receipts_path(project) -> Path:
    return Path(project) / ".webnovel" / RECEIPTS_NAME


def load_receipts(project) -> Dict[str, Any]:
    """读取回执表；文件损坏或根节点不是对象时抛出 ``ValueError``。"""
    path = receipts_path(project)
    if not path.is_file():
        return {}
    value = safety.read_json_strict(path)
    if not isinstance(value, dict):
        raise ValueError("receipts_corrupt")
    return value


def chapter_receipt(project, chapter: int, *, strict: bool = False) -> Dict[str, Any]:
    """读取单章回执；``strict=True`` 时损坏或非对象 JSON 抛出 ``ValueError`` (E-01F)。"""
    try:
        receipts = load_receipts(project)
    except (OSError, ValueError, TypeError, safety.PublicationBlocked):
        if strict:
            raise ValueError("receipts_corrupt")
        return {}
    key = str(int(chapter))
    if key not in receipts:
        return {}
    value = receipts.get(key)
    if not isinstance(value, dict):
        if strict:
            raise ValueError("receipt_not_object")
        return {}
    return value


def _resolve_binding(project, chapter, content_sha256: str,
                     *, require_current: bool) -> Tuple[Optional[Path], str]:
    """确认 ``content_sha256`` 是该章真实正文，返回 ``(正文路径, 绑定类型)``。

    ``require_current=True`` 用于入队：只接受当前磁盘正文；发布回写允许历史
    版本（作者在发布过程中改稿时，已发布内容仍必须可追溯），但该摘要必须真的
    存在于该章版本库，不能是调用方编造的。
    """
    if not isinstance(content_sha256, str) or not _SHA256_RE.fullmatch(content_sha256):
        return None, "sha256_invalid"
    try:
        number = int(chapter)
    except (TypeError, ValueError):
        return None, "chapter_invalid"
    if number <= 0:
        return None, "chapter_invalid"
    try:
        path = chapter_versions.chapter_path(project, number)
        if path is None:
            return None, "chapter_missing"
        disk = chapter_versions.file_sha256(path)
        if not disk:
            return None, "chapter_missing"
        meta = chapter_versions.current_version(project, number)
        if disk == content_sha256:
            if isinstance(meta, dict):
                indexed = meta.get("sha256") or meta.get("content_sha256")
                if indexed and indexed != disk:
                    return None, "version_mismatch"
            return path, "current"
        if require_current:
            return None, "chapter_changed"
        versions = chapter_versions.list_versions(project, number)
        if any(isinstance(item, dict)
               and content_sha256 in {item.get("sha256"), item.get("content_sha256")}
               for item in versions):
            return path, "version"
        return None, "sha256_not_bound"
    except (OSError, ValueError, RuntimeError):
        return None, "version_store_unavailable"


_RECEIPT_LOCK_RETRIES = 3


def _update(project, chapter: int, mutate) -> Dict[str, Any]:
    """在 ``receipts.lock`` 内读最新表 → 改单章 → 原子写回。

    回执锁是非阻塞的：并发写者相遇时做很短的有限重试，避免“锁忙”直接把
    发布/入队事实丢掉；损坏的回执不重试，返回稳定原因让调用方 fail-closed。
    """
    path = receipts_path(project)
    last_reason = "receipts_busy"
    for attempt in range(_RECEIPT_LOCK_RETRIES):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with safety.file_lock(path.parent / LOCK_NAME):
                latest = load_receipts(project)
                key = str(int(chapter))
                entry = latest.get(key)
                if entry is None:
                    entry = {}
                elif not isinstance(entry, dict):
                    return {"recorded": False, "reason": "receipt_not_object"}
                mutate(entry)
                latest[key] = entry
                safety.atomic_json(path, latest)
                return {"recorded": True}
        except safety.PublicationBlocked as exc:
            # ``resource_busy`` is a transient inode lock; ``invalid_json`` is
            # corruption and must never be retried as if it were busy.
            if str(exc) != "resource_busy":
                return {"recorded": False, "reason": "receipts_corrupt"}
            last_reason = "receipts_busy"
            if attempt + 1 < _RECEIPT_LOCK_RETRIES:
                time.sleep(0.05 * (attempt + 1))
        except (OSError, ValueError):
            return {"recorded": False, "reason": "receipts_corrupt"}
    return {"recorded": False, "reason": last_reason}


def record_pending(project, chapter: int, *, content_sha256: str,
                   platform: str = "", account: str = "", platform_book_id: str = "",
                   source: str = "", evidence: str = "", reason: str = "",
                   at: str = "") -> Dict[str, Any]:
    """把“已发起真实平台写入、结果未知”记成只读待核对状态（E-01D）。

    浏览器与第三层提交没有队列文件可以兜底。现有读模型只认 ``staged_at``，
    因此这里在写入 ``publish_pending`` 证据的同时补上 staged 标记；已有真实
    入队 staged 记录时保留原记录，不覆盖队列来源。摘要必须先是合法 sha256；
    能解析到当前稿或历史版本时标记 ``verified``，否则按“未绑定正文”记录，
    仍然阻止 delete/split/merge，但不冒充已绑定。
    """
    try:
        number = int(chapter)
    except (TypeError, ValueError):
        return {"recorded": False, "reason": "chapter_invalid", "chapter": chapter}
    if number <= 0:
        return {"recorded": False, "reason": "chapter_invalid", "chapter": number}
    sha = str(content_sha256 or "").strip().lower()
    if not _SHA256_RE.fullmatch(sha):
        return {"recorded": False, "reason": "sha256_invalid", "chapter": number}
    path, binding = _resolve_binding(project, number, sha, require_current=False)
    verified = binding in {"current", "version"}
    # Anchor the existing read-side staged marker to the chapter's current
    # bytes when known, so a later "staged_sha != disk" stale check cannot
    # silently unblock an unresolved platform write.  The attempted body stays
    # in publish_pending.content_sha256 / stage.body_sha256.
    anchor = ""
    if path is not None:
        try:
            anchor = chapter_versions.file_sha256(path) or ""
        except (OSError, ValueError, RuntimeError):
            anchor = ""
    stamp = str(at or _now())
    pending = {
        "content_sha256": sha,
        "platform": str(platform or ""),
        "account": str(account or ""),
        "platform_book_id": str(platform_book_id or ""),
        "source": str(source or ""),
        "evidence": str(evidence or ""),
        "reason": str(reason or ""),
        "binding": binding,
        "verified": verified,
        "at": stamp,
    }

    def mutate(entry: Dict[str, Any]) -> None:
        entry["publish_pending"] = pending
        # Preserve a real queue stage (E-01C); otherwise create the read-side
        # read-only marker so unknown/browser results cannot be deleted.
        if not entry.get("staged_at"):
            entry["staged_at"] = stamp
            entry["staged_sha256"] = anchor or sha
            entry["stage"] = {
                "kind": "publish_pending",
                "sha256": anchor or sha,
                "body_sha256": sha,
                "book": "",
                "queue_file": "",
                "at": stamp,
            }

    result = _update(project, number, mutate)
    result.update({"chapter": number, "sha256": sha, "binding": binding,
                   "verified": verified, "at": stamp})
    return result


def clear_pending(project, chapter: int, *, reason: str = "",
                  evidence: str = "") -> Dict[str, Any]:
    """清除结果待核对状态；只在确实存在 pending 时写回执（E-01D）。

    ``abandoned`` 对账证明平台没有写入，才允许清除；已发布章节的
    ``published_sha256`` 不会被这里改动。给出 ``evidence`` 时只清除属于同一
    账本/证据的 pending，避免一次未写入的新尝试把另一条未知结果洗掉。
    """
    try:
        number = int(chapter)
    except (TypeError, ValueError):
        return {"recorded": False, "cleared": False, "reason": "chapter_invalid",
                "chapter": chapter}
    outcome: Dict[str, Any] = {"cleared": False, "skip_reason": ""}

    def mutate(entry: Dict[str, Any]) -> None:
        stage = entry.get("stage") if isinstance(entry.get("stage"), dict) else {}
        pending = entry.get("publish_pending") if isinstance(entry.get("publish_pending"), dict) else {}
        had_pending = bool(pending or stage.get("kind") == "publish_pending")
        if not had_pending:
            outcome["cleared"] = False
            return
        if evidence and str(pending.get("evidence") or "") != str(evidence):
            outcome["cleared"] = False
            outcome["skip_reason"] = "pending_belongs_to_other_attempt"
            return
        entry.pop("publish_pending", None)
        if isinstance(stage, dict) and stage.get("kind") == "publish_pending":
            entry.pop("staged_at", None)
            entry.pop("staged_sha256", None)
            entry.pop("stage", None)
        outcome["cleared"] = True

    result = _update(project, number, mutate)
    cleared = bool(result.get("recorded")) and bool(outcome["cleared"])
    result.update({"chapter": number, "cleared": cleared})
    if outcome["skip_reason"]:
        result["reason"] = outcome["skip_reason"]
    elif reason and cleared:
        result["reason"] = str(reason)
    return result


def record_staged(project, chapter: int, *, content_sha256: str,
                  source_path=None, book: str = "", queue_file: str = "",
                  body_sha256: str = "", at: str = "") -> Dict[str, Any]:
    """把“该章已真实写入发布队列”写成 ``staged_at``（delete/split/merge 据此只读）。

    只接受当前磁盘正文摘要；队列写入与正文读取之间发生改稿时宁可不写，也不
    把旧摘要冒充成当前稿。
    """
    path, binding = _resolve_binding(project, chapter, content_sha256, require_current=True)
    if path is None:
        return {"recorded": False, "reason": binding, "chapter": int(chapter)}
    if source_path is not None:
        try:
            if Path(source_path).resolve() != path.resolve():
                return {"recorded": False, "reason": "source_mismatch", "chapter": int(chapter)}
        except OSError:
            return {"recorded": False, "reason": "source_mismatch", "chapter": int(chapter)}
    stamp = str(at or _now())

    def mutate(entry: Dict[str, Any]) -> None:
        entry["staged_at"] = stamp
        entry["staged_sha256"] = content_sha256
        entry["stage"] = {
            "sha256": content_sha256,
            "body_sha256": str(body_sha256 or ""),
            "book": str(book or ""),
            "queue_file": str(queue_file or ""),
            "at": stamp,
        }

    result = _update(project, chapter, mutate)
    result.update({"chapter": int(chapter), "sha256": content_sha256,
                   "binding": binding, "at": stamp})
    return result


def record_published(project, chapter: int, *, content_sha256: str,
                     platform: str = "", account: str = "", platform_book_id: str = "",
                     remote_id: str = "", source: str = "", evidence: str = "",
                     at: str = "") -> Dict[str, Any]:
    """把真实平台成功写成 ``published_sha256`` / ``publish`` 回执。

    摘要必须是当前正文或该章版本库中的历史版本；仅凭调用方声明不会写入。
    """
    path, binding = _resolve_binding(project, chapter, content_sha256, require_current=False)
    if path is None:
        return {"recorded": False, "reason": binding, "chapter": int(chapter)}
    stamp = str(at or _now())

    def mutate(entry: Dict[str, Any]) -> None:
        entry["published_sha256"] = content_sha256
        entry["published_at"] = stamp
        publish = entry.get("publish")
        publish = dict(publish) if isinstance(publish, dict) else {}
        publish.update({
            "sha256": content_sha256,
            "platform": str(platform or ""),
            "account": str(account or ""),
            "platform_book_id": str(platform_book_id or ""),
            "remote_id": str(remote_id or ""),
            "source": str(source or ""),
            "evidence": str(evidence or ""),
            "at": stamp,
        })
        entry["publish"] = publish
        # A confirmed publish resolves the unknown-result marker.  Only drop
        # the staged fields when they were created by record_pending; a real
        # queue stage stays as queue provenance (E-01D).
        entry.pop("publish_pending", None)
        stage = entry.get("stage")
        if isinstance(stage, dict) and stage.get("kind") == "publish_pending":
            entry.pop("staged_at", None)
            entry.pop("staged_sha256", None)
            entry.pop("stage", None)

    result = _update(project, chapter, mutate)
    result.update({"chapter": int(chapter), "sha256": content_sha256,
                   "binding": binding, "at": stamp})
    return result


def quality_advisory(project, chapter: int, *, content_sha256: str = "",
                     version_id: str = "") -> Dict[str, Any]:
    """只读 v0.9 ``quality_reviews``：返回绑定当前版本的最新质量结论（E-01G）。

    v0.9 质量层只写 ``quality_reviews``，旧回执只写 ``writer_receipts.review``；
    这里把前者按“当前版本/当前正文”对齐后交给发布门禁。数据库不可读时返回
    ``available=False`` 供提交入口暂停写入。``gate`` 仍反映绑定到当前版本的结论。
    """
    try:
        number = int(chapter)
    except (TypeError, ValueError):
        return {"available": False, "reason": "chapter_invalid", "gate": "unknown"}
    try:
        from . import quality  # local import: keep publication_state importable early
        source = chapter_versions.chapter_path(project, number)
        raw = source.read_bytes() if source is not None else None
        disk_sha256 = chapter_versions.raw_sha256(raw) if raw is not None else ""
        content_sha256 = content_sha256 or disk_sha256
        meta_id = quality._tracked_version(project, number, disk_sha256)
        current_id = str(version_id or meta_id)
        legacy_key = (quality._review_key(meta_id, quality._decode_chapter(raw))
                      if raw is not None and disk_sha256 == content_sha256 else "")
        keys = [value for value in (
            current_id,
            ("sha256:" + str(content_sha256).lower()) if content_sha256 else "",
            legacy_key,
        ) if value]
        rows = quality.history(project, number)
        match, has_evidence = quality.effective_review(rows, keys, content_sha256, legacy_key)
        if match is None:
            return {"available": True, "verdict": None, "total": None,
                    "version_id": None, "current_version_id": current_id,
                    "stale": has_evidence, "gate": "unknown",
                    "reason": "quality_stale" if has_evidence else "quality_unreviewed"}
        verdict = str(match.get("verdict") or "")
        if verdict == "veto_cleared":
            return {"available": True, "verdict": verdict, "total": None,
                    "version_id": match["version_id"], "current_version_id": current_id,
                    "stale": False, "gate": "unknown", "reason": "quality_veto_cleared",
                    "reviewer": match.get("reviewer"), "reviewed_at": match.get("created_at")}
        return {"available": True, "verdict": verdict or None,
                "total": match.get("total"), "version_id": match.get("version_id"),
                "current_version_id": current_id, "stale": False,
                "gate": "block" if verdict == "block" else
                        ("pass" if verdict == "pass" else "review"),
                "reviewer": match.get("reviewer"),
                "reviewed_at": match.get("created_at")}
    except Exception as exc:  # noqa: BLE001 - preserve a structured result for all callers
        return {"available": False, "reason": type(exc).__name__,
                "verdict": None, "gate": "unknown"}


def world_facts_binding(project, chapter: int, *, content_sha256: str = "") -> Dict[str, Any]:
    """检查章节世界观事实门禁（P2-B07 / C3-01）。

    未初始化 ``workbench.sqlite3`` 的旧项目返回 ``ok=True, available=False`` 保持兼容；
    已启用世界状态引擎时，调用 ``world_state.facts_for_chapter`` 并拦截该章存在
    ``conflicted`` / ``needs_review`` 或高危 ``pending_confirm`` 事实的发布。
    """
    try:
        number = int(chapter)
    except (TypeError, ValueError):
        return {"ok": False, "available": False, "reason": "chapter_invalid", "blocking": []}
    from . import workbench_db as wb
    if not wb.db_path(project).exists():
        return {"ok": True, "available": False, "reason": "world_state_not_initialized",
                "active_count": 0, "blocking": []}
    from . import world_state
    try:
        active = world_state.facts_for_chapter(project, number)
        conflicted = world_state.facts_by_status(project, "conflicted")
        needs_review = world_state.facts_by_status(project, "needs_review")
        pending = world_state.facts_by_status(project, "pending_confirm")
    except Exception as exc:  # noqa: BLE001 - fail-closed when world DB is corrupt
        return {"ok": False, "available": False, "reason": "world_state_unavailable",
                "error": type(exc).__name__, "blocking": []}

    def _applies(fact: Dict[str, Any]) -> bool:
        narr = fact.get("narrative_chapter")
        v_from = fact.get("valid_from_chapter")
        v_until = fact.get("valid_until_chapter")
        if narr is not None and int(narr) == number:
            return True
        if v_from is not None or v_until is not None:
            lo = int(v_from) if v_from is not None else 0
            hi = int(v_until) if v_until is not None else 10**9
            return lo <= number <= hi
        return narr is None

    blocking = []
    for fact in conflicted + needs_review:
        if _applies(fact):
            blocking.append({
                "fact_id": fact.get("fact_id"),
                "status": fact.get("status"),
                "subject": fact.get("subject"),
                "predicate": fact.get("predicate"),
                "object": fact.get("object"),
            })
    for fact in pending:
        if _applies(fact) and str(fact.get("predicate") or "") in world_state.HIGH_RISK_PREDICATES:
            blocking.append({
                "fact_id": fact.get("fact_id"),
                "status": fact.get("status"),
                "subject": fact.get("subject"),
                "predicate": fact.get("predicate"),
                "object": fact.get("object"),
            })
    if blocking:
        return {"ok": False, "available": True, "reason": "world_facts_conflict",
                "active_count": len(active), "blocking": blocking}
    return {"ok": True, "available": True, "active_count": len(active), "blocking": []}


def review_binding(project, chapter: int, *, content_sha256: str, text: str) -> Dict[str, Any]:
    """校验回执是否绑定“这份正文 + 这个版本”，供 publish/submit 门禁使用。

    ``ok=False`` 的 reason 是稳定短码，可直接进 API 说明；不返回正文。
    若 legacy 回执完全没有 review，则允许同版本、同正文的 v0.9 B 轨质量
    ``pass`` 作为等效事实源（E-01G）；A 轨本地启发式（A-local）绝不放行。
    回执文件损坏或非对象 JSON 时一律 fail-closed 阻断（E-01F）。
    """
    try:
        entry = chapter_receipt(project, chapter, strict=True)
    except ValueError as exc:
        return {"ok": False, "reason": str(exc) or "receipts_corrupt"}
    if entry.get("review_pending") or entry.get("pending_writer_commit"):
        return {"ok": False, "reason": "review_receipt_pending"}
    review = entry.get("review")
    if not isinstance(review, dict):
        quality = quality_advisory(project, chapter, content_sha256=content_sha256)
        reviewer = str(quality.get("reviewer") or "").strip()
        if quality.get("gate") == "pass" and reviewer not in ("", "A-local"):
            return {"ok": True,
                    "review": {"success": True, "review_decision": "pass",
                               "source": "quality.reviews",
                               "reviewer": reviewer,
                               "version_id": quality.get("version_id"),
                               "total": quality.get("total")},
                    "version_id": quality.get("version_id"),
                    "source": "quality"}
        return {"ok": False, "reason": "review_missing", "quality": quality}
    try:
        number = int(chapter)
        path = chapter_versions.chapter_path(project, number)
        if path is None:
            return {"ok": False, "reason": "chapter_missing"}
        if str(entry.get("destination") or "") != str(path.resolve()):
            return {"ok": False, "reason": "review_destination_mismatch"}
        if str(entry.get("sha256") or "") != content_sha256:
            return {"ok": False, "reason": "review_sha256_mismatch"}
        if not safety.review_eligible(review, safety.body_digest(text), project, number):
            return {"ok": False, "reason": "review_not_eligible"}
        # 回执可能由旧发布门禁按全局约定写入，也可能由 author_confirm 按单章
        # 约定写入；两者都与当前值一致才算未过期。
        hashes = {safety.creative_contract_hash(project),
                  safety.creative_contract_hash_for_chapter(project, number)}
        if not any(safety.qualification_contract_matches(project, number, entry, value)
                   for value in hashes):
            return {"ok": False, "reason": "creative_contract_mismatch"}
        return {"ok": True, "review": review, "version_id": entry.get("version_id")}
    except (OSError, ValueError, RuntimeError, TypeError):
        return {"ok": False, "reason": "review_unreadable"}
