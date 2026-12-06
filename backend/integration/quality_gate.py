"""质量门禁：全项目唯一的"能否算质量通过"程序判断。

分工：模型只给分项、问题与证据；总分、权重、门槛、放行、哈希、报告是否过期都由这里算。
作者接受风险（waived_by_author_rule）与 E 授权（waived_by_E）是**另外两件事**，不伪装成质量通过。
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import quality_score as score

SCHEMA = 1


def _now():
    return datetime.now(timezone.utc).isoformat()


def _config():
    try:
        from . import model_roles
        return model_roles.load_config()
    except Exception:
        return {}


def values(config=None):
    config = _config() if config is None else config
    return score.settings(config)


def judge(review, config=None, body=None, project=None):
    """返回质量判断。quality_pass 为 True/False/None（None = 证据不足，不等于通过）。

    `body` 给出时并入本地文风定位（local_style）：只作并列证据，不改变模型结论与门槛判定。
    """
    review = review if isinstance(review, dict) else {}
    parsed = review.get("quality")
    computed = score.compute(parsed if parsed is not None else review.get("raw_review", ""), values(config))
    verdict = review.get("review_decision")
    reasons, failures, restricted = [], [], []
    if computed["blocking"]:
        reasons.append("blocking_issue")
        failures = [issue["issue"] for issue in computed["blocking"]]
        restricted = sorted({score.NAMES.get(issue["dimension"], "未标注维度") for issue in computed["blocking"]})
        passed = False
    elif computed["total"] is None:
        reasons.append("scores_missing")
        passed = None
    elif not computed["complete"]:
        reasons.append("dimensions_missing")
        passed = None
    else:
        short = [key for key, value in computed["scores"].items() if value < computed["thresholds"]["item"]]
        if computed["total"] < computed["thresholds"]["total"]:
            reasons.append("total_below_threshold")
            failures.append(f"总分 {computed['total']} < {computed['thresholds']['total']}")
        if short:
            reasons.append("dimension_below_threshold")
            failures.extend(f"{score.NAMES[key]} {computed['scores'][key]} < {computed['thresholds']['item']}" for key in short)
            restricted = [score.NAMES[key] for key in short]
        passed = not reasons
        if passed and verdict == "needs_revision":
            passed = False
            reasons.append("model_verdict_conflict")
            failures.append("模型结论为需修改，但分项均在门槛之上")
    local = {"count": 0, "rules": [], "advisory_only": [], "skipped": True}
    if isinstance(body, str) and body.strip():
        from . import style_rules
        found = style_rules.check(body, scope="quality_gate", project=project,
                                  ignore_terms=style_rules.ignore_terms(project) if project else ())
        local = {"count": len(found["findings"]),
                 "rules": sorted({row["rule_id"] for row in found["findings"]}),
                 "advisory_only": found["advisory_only"], "skipped": False}
    reader_advice = {"count": 0, "cards": [], "skipped": True}
    if project is not None:
        chapter = review.get("chapter")
        if isinstance(chapter, int) and chapter > 0:
            from . import observation
            cards = observation.active_cards(project, chapter, work_id=observation.current_work_id(project))
            reader_advice = {"count": len(cards),
                             "cards": [{"id": card.get("id"), "range": card.get("range"),
                                        "metric": card.get("metric_label")} for card in cards],
                             "skipped": False}
    return {
        "schema_version": SCHEMA,
        "quality_pass": passed,
        "reasons": reasons,
        "failures": failures,
        "restricted": restricted,
        "legacy_unscored": computed["format"] != "json",
        "unverified": computed["unverified"],
        "computed": computed,
        "config_hash": computed["config_hash"],
        "thresholds": computed["thresholds"],
        "judged_at": _now(),
        "local_style": local,
        "reader_advice": reader_advice,
    }


def legacy_passed(review):
    """旧的 review_passed 语义：成功且模型没要求修改。保留给兼容调用方。"""
    return bool(isinstance(review, dict) and review.get("success") is True and review.get("needs_revision") is False)


def _allow_unscored_pass(config=None):
    """旧无分回执只有在配置显式开启兼容时才可视为通过；默认 fail-closed。"""
    config = _config() if config is None else config
    section = config.get("review_quality") if isinstance(config, dict) else None
    return isinstance(section, dict) and section.get("allow_unscored_pass") is True


def review_passed(review, config=None):
    """review_passed 的新实现：旧语义 + 按**当前**门槛重算的质量判断。

    缓存里的 quality_gate 只是当时的结论；门槛改过之后必须重新计算，不能沿用旧通过。
    模型未给分项（quality_pass=None）默认不通过；只有显式 allow_unscored_pass 才兼容。
    """
    if not legacy_passed(review):
        return False
    result = judge(review, config)
    if result.get("quality_pass") is True:
        return True
    return result.get("quality_pass") is None and _allow_unscored_pass(config)


def pass_ok(review, body_sha256=None, project=None, chapter=None, config=None):
    """质量通过分支的唯一判定：默认必须 quality_pass is True。"""
    if not isinstance(review, dict):
        return False
    result = judge(review, config)
    if body_sha256 is not None:
        bound = review.get("body_sha256") or (review.get("quality") or {}).get("body_sha256")
        if bound and bound != body_sha256:
            return False
    verdict = result.get("quality_pass")
    if verdict is True:
        return True
    return verdict is None and _allow_unscored_pass(config)


def blocked_reason(review):
    result = review.get("quality_gate") if isinstance(review, dict) else None
    result = result if isinstance(result, dict) else judge(review)
    return result.get("reasons") or []


# ==================== 报告持久化与过期 ====================

def reports_dir(project):
    return Path(project) / ".webnovel" / "quality_reports"


def report_id(review):
    payload = json.dumps({"raw": (review or {}).get("raw_review", ""), "quality": (review or {}).get("quality")},
                         sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def save_report(project, chapter, review, *, body_sha256, version_id=None, contract_hash=None, config=None):
    """把审查结果与它绑定的正文、约定、审查配置一起留档；正文一变，报告即过期。"""
    values_ = values(config)
    record = {
        "schema_version": SCHEMA,
        "chapter_id": int(chapter),
        "report_id": uuid.uuid4().hex[:16],
        "review_fingerprint": report_id(review),
        "created_at": _now(),
        "body_sha256": body_sha256,
        "version_id": version_id,
        "contract_hash": contract_hash,
        "review_config_hash": score.config_hash(values_),
        "review_config": {"weights": values_["weights"], "threshold_total": values_["threshold_total"],
                          "threshold_item": values_["threshold_item"], "source": values_["source"]},
        "review": review,
    }
    directory = reports_dir(project)
    directory.mkdir(parents=True, exist_ok=True)
    from . import writer_runner as writer
    with writer.file_lock(directory / f"{int(chapter):04d}.lock", blocking=True):
        previous = history(project, chapter)
        record["sequence"] = max((item.get("sequence", 0) for item in previous
                                  if type(item.get("sequence", 0)) is int), default=0) + 1
        target = directory / f"{int(chapter):04d}-{record['report_id']}.json"
        writer.atomic_json(target, record)
    return record


def history(project, chapter):
    directory = reports_dir(project)
    if not directory.is_dir():
        return []
    records = []
    for path in sorted(directory.glob(f"{int(chapter):04d}-*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and doc.get("chapter_id") == int(chapter):
            doc["path"] = str(path)
            records.append(doc)
    records.sort(key=lambda item: (item.get("sequence", 0) if type(item.get("sequence", 0)) is int else 0,
                                  str(item.get("created_at") or "")), reverse=True)
    return records


def latest(project, chapter):
    records = history(project, chapter)
    return records[0] if records else None


def _current_digests(project, chapter):
    """当前正文的两种指纹：原始字节 sha256 与规范化文本摘要。"""
    from .chapter_versions import chapter_path, raw_sha256
    from fanqie_auto_publish.publication_safety import body_digest

    path = chapter_path(project, chapter)
    if not path or not Path(path).exists():
        return None, None
    data = Path(path).read_bytes()
    return raw_sha256(data), body_digest(data.decode("utf-8-sig", errors="replace"))


def status(project, chapter, record=None, body_sha256=None, contract_hash=None, config=None):
    """报告是否仍然适用。仅门槛/权重变化时只要求重算，不要求重新调用模型。"""
    record = latest(project, chapter) if record is None else record
    if not record:
        return {"valid": False, "stale_reason": "no_report", "recompute_only": False}
    raw, digest = _current_digests(project, chapter)
    recorded_digest = record.get("body_sha256")
    if not isinstance(recorded_digest, str) or not recorded_digest:
        return {"valid": False, "stale_reason": "body_unbound", "recompute_only": False}
    bound = {value for value in (raw, digest, body_sha256) if value}
    if not bound:
        return {"valid": False, "stale_reason": "body_missing", "recompute_only": False}
    if recorded_digest not in bound:
        return {"valid": False, "stale_reason": "body_changed", "recompute_only": False}
    recorded_version = record.get("version_id")
    if isinstance(recorded_version, str) and recorded_version.startswith("ver_"):
        from . import chapter_versions

        current = chapter_versions.current_version(project, chapter) or {}
        if current.get("version_id") != recorded_version:
            return {"valid": False, "stale_reason": "version_changed", "recompute_only": False}
    if contract_hash is None:
        try:
            from . import bridge
            contract_hash = bridge.creative_contract_hash(project)
        except Exception:
            contract_hash = ""
    bound_contract = record.get("contract_hash")
    if contract_hash or bound_contract:
        if not bound_contract:
            return {"valid": False, "stale_reason": "contract_unbound", "recompute_only": False}
        if contract_hash != bound_contract:
            return {"valid": False, "stale_reason": "contract_changed", "recompute_only": False}
    if score.config_hash(values(config)) != record.get("review_config_hash"):
        return {"valid": True, "stale_reason": "config_changed", "recompute_only": True,
                "current_pass": judge(record.get("review") or {}, config).get("quality_pass")}
    return {"valid": True, "stale_reason": None, "recompute_only": False}


def public_report(project, chapter, config=None):
    """面板用最小视图：结论、总分、主要问题、受限范围、过期原因。"""
    record = latest(project, chapter)
    if not record:
        return {"chapter_id": int(chapter), "report": None, "status": {"valid": False, "stale_reason": "no_report"}}
    review = record.get("review")
    if not isinstance(review, dict):
        review = {}
    # 永远按当前配置重算：报告的分数是证据，能否通过由现在的门槛决定。
    result = judge(review, config)
    computed = result.get("computed") or {}
    return {
        "chapter_id": int(chapter),
        "report": {
            "report_id": record.get("report_id"),
            "created_at": record.get("created_at"),
            "review_decision": review.get("review_decision"),
            "quality_pass": result.get("quality_pass"),
            "total": computed.get("total"),
            "scores": computed.get("scores"),
            "names": computed.get("names"),
            "thresholds": computed.get("thresholds"),
            "missing": computed.get("missing"),
            "reasons": result.get("reasons"),
            "failures": result.get("failures"),
            "restricted": result.get("restricted"),
            "issues": (computed.get("issues") or [])[:8],
            "summary": (computed.get("evidence") or "")[:600],
            "legacy_unscored": result.get("legacy_unscored"),
            "local_style": _local_style(project, chapter),
        },
        "status": status(project, chapter, record, config=config),
    }


def _local_style(project, chapter):
    """面板读报告时顺带给出本地文风定位：只读，不写指标、不改判定。"""
    try:
        from . import style_rules
        from .chapter_versions import chapter_path

        path = chapter_path(project, chapter)
        if not path or not Path(path).exists():
            return {"count": 0, "rules": [], "advisory_only": [], "skipped": "no_body"}
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        found = style_rules.check(text, scope="quality_report", project=project,
                                  ignore_terms=style_rules.ignore_terms(project), record=False)
        return {"count": len(found["findings"]), "rules": found["counts"],
                "advisory_only": found["advisory_only"], "skipped": ""}
    except (ValueError, OSError, RuntimeError) as error:
        return {"count": 0, "rules": [], "advisory_only": [], "skipped": f"unavailable:{error}"}
