"""Deterministic quality checks and the review/publish gate state machine."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from cw_core.errors import Forbidden, Invalid
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

MAX_AUTO_REVIEWS = 2
RULES = ("empty", "too_short", "duplicate_paragraph", "meta_reference",
         "banned_phrase", "weak_hook")
BANNED_PATTERNS = (
    (r"(?i)(作为|身为)(一个)?(AI|人工智能|语言模型)", "meta_reference", "正文提到 AI/语言模型"),
    (r"(本章完|未完待续)\s*$", "trailing_marker", "结尾出现章节标记"),
)


@dataclass(frozen=True)
class QualityPolicy:
    """Server-owned quality contract; callers never supply these values."""

    min_chars: int = 200
    require_hook: bool = False
    banned: Tuple[str, ...] = field(default_factory=tuple)
    max_auto_reviews: int = MAX_AUTO_REVIEWS

    def contract(self) -> Dict[str, Any]:
        return {
            "rules": list(RULES),
            "minChars": int(self.min_chars),
            "requireHook": bool(self.require_hook),
            "banned": list(self.banned),
        }

    def contract_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.contract(), sort_keys=True,
                                         ensure_ascii=False).encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "QualityPolicy":
        if not isinstance(payload, dict):
            raise Invalid("quality policy must be a JSON object")
        banned = payload.get("banned") or []
        if not isinstance(banned, (list, tuple)) or not all(isinstance(item, str) for item in banned):
            raise Invalid("quality policy banned must be a list of strings")
        try:
            min_chars = int(payload.get("minChars", 200))
            max_reviews = int(payload.get("maxAutoReviews", MAX_AUTO_REVIEWS))
        except (TypeError, ValueError) as exc:
            raise Invalid("quality policy has non-numeric limits") from exc
        return cls(min_chars=min_chars, require_hook=bool(payload.get("requireHook", False)),
                   banned=tuple(banned), max_auto_reviews=max_reviews)


DEFAULT_POLICY = QualityPolicy()


def run_checks(text: str, *, min_chars: int = 200, require_hook: bool = False,
               banned: Optional[List[str]] = None) -> Dict[str, Any]:
    issue_list: List[Dict[str, Any]] = []
    stripped = text.strip()
    if not stripped:
        issue_list.append({"rule": "empty", "severity": "blocker", "quote": "", "remediation": "正文为空"})
    if len(stripped) < min_chars:
        issue_list.append({"rule": "too_short", "severity": "warn", "quote": stripped[:40],
                           "remediation": f"少于 {min_chars} 字，确认是否完整"})
    paragraphs = [p for p in re.split(r"\n\s*\n", stripped) if p.strip()]
    seen = {}
    for paragraph in paragraphs:
        key = paragraph.strip()
        if key in seen:
            issue_list.append({"rule": "duplicate_paragraph", "severity": "warn", "quote": key[:40],
                               "remediation": "删除重复段落"})
            break
        seen[key] = True
    for pattern, rule, message in BANNED_PATTERNS:
        match = re.search(pattern, stripped)
        if match:
            issue_list.append({"rule": rule, "severity": "blocker" if rule == "meta_reference" else "warn",
                               "quote": match.group(0)[:60], "remediation": message})
    for phrase in banned or []:
        if phrase and phrase in stripped:
            issue_list.append({"rule": "banned_phrase", "severity": "warn", "quote": phrase,
                               "remediation": "作者禁写词"})
    if require_hook and stripped and not re.search(r"[？?！!…]$", stripped[-80:]):
        issue_list.append({"rule": "weak_hook", "severity": "warn", "quote": stripped[-40:],
                           "remediation": "结尾缺少悬念钩子"})
    blockers = [issue for issue in issue_list if issue["severity"] == "blocker"]
    decision = "blocked" if blockers else ("warn" if issue_list else "pass")
    contract = {
        "rules": list(RULES),
        "minChars": int(min_chars),
        "requireHook": bool(require_hook),
        "banned": list(banned or []),
    }
    return {
        "decision": decision,
        "issues": issue_list,
        "contract": contract,
        "contractHash": hashlib.sha256(json.dumps(contract, sort_keys=True,
                                                  ensure_ascii=False).encode("utf-8")).hexdigest(),
    }


class QualityGate:
    """Auto reviews stop at the policy's max; 0 means author review immediately."""

    def __init__(self, store, policy: Optional[QualityPolicy] = None) -> None:
        self.store = store
        self.db = store.db
        self.clock = store.clock
        self.policy = policy or self._load_policy()

    def _load_policy(self) -> QualityPolicy:
        raw = self.store.meta("quality_policy")
        if not raw:
            return DEFAULT_POLICY
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise Invalid("server quality policy is not valid JSON") from exc
        return QualityPolicy.from_dict(payload)

    def review(self, version_id: str, *, policy: Optional[QualityPolicy] = None,
               **_legacy_args) -> Dict[str, Any]:
        """Review a version under the server policy.

        Contract knobs from old callers are accepted but deliberately ignored;
        only the policy supplied by the server (or a trusted explicit policy)
        determines the contract.
        """
        active = policy or self.policy
        text = self.store.read_version(version_id)
        previous = int(self.db.execute(
            "SELECT COUNT(*) FROM quality WHERE version_id=?", (version_id,)
        ).fetchone()[0])
        result = run_checks(text, min_chars=active.min_chars, require_hook=active.require_hook,
                            banned=list(active.banned))
        if result["contractHash"] != active.contract_hash():
            raise Invalid("quality contract hash mismatch")
        needs_human = previous >= active.max_auto_reviews
        if needs_human and result["decision"] != "blocked":
            result["decision"] = "needs_human_review"
        quality_id = new_id("q")
        with self.store.tx():
            self.db.execute(
                "INSERT INTO quality (quality_id, version_id, contract_hash, decision, issues_json, created_utc)"
                " VALUES (?,?,?,?,?,?)",
                (quality_id, version_id, result["contractHash"], result["decision"],
                 json.dumps(result["issues"], ensure_ascii=False), iso_utc(self.clock.now())),
            )
            self.db.execute("UPDATE versions SET quality_json=? WHERE version_id=?",
                            (json.dumps({"qualityId": quality_id, "decision": result["decision"],
                                         "contractHash": result["contractHash"]},
                                        ensure_ascii=False), version_id))
        result["qualityId"] = quality_id
        result["autoReviewCount"] = previous
        return result

    def latest(self, version_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.execute("SELECT * FROM quality WHERE version_id=? ORDER BY rowid DESC LIMIT 1",
                              (version_id,)).fetchone()
        if row is None:
            return None
        return {"qualityId": row["quality_id"], "decision": row["decision"],
                "contractHash": row["contract_hash"], "issues": json.loads(row["issues_json"])}

    def publish_gate(self, version_id: str, *, author_approved: bool = False) -> Dict[str, Any]:
        latest = self.latest(version_id)
        if latest is None:
            raise Forbidden("version has no quality review")
        # A receipt produced under a different contract cannot certify this
        # version under the current server policy.
        if latest["contractHash"] != self.policy.contract_hash():
            raise Forbidden("quality receipt was produced under a different contract; re-review")
        decision = latest["decision"]
        if decision == "pass" or (decision in ("warn", "needs_human_review") and author_approved):
            return {"allowed": True, "decision": decision, "authorApproved": author_approved,
                    "contractHash": latest["contractHash"]}
        if decision == "needs_human_review":
            raise Forbidden("needs author review before publishing")
        raise Forbidden("quality gate blocked this version")
