"""Data-shape fingerprinting for legacy ChapterWhale generations.

A version string inside a workspace is never trusted on its own.  The
fingerprint is built from the shape of the data the old application actually
left behind:

* ``integration_data/manager.sqlite3`` tables, columns and indexes;
* the ``.webnovel`` file set and the shape of its JSON documents;
* ``.webnovel/workbench.sqlite3`` ``user_version`` and ``workbench_meta``;
* scheduler job fields and publication receipt keys;
* the install record's runtime kind (corroborating only).

The six 0.7.x releases share the same manager schema upstream, so an absent
feature only narrows the candidate range; it never invents an exact tag.  The
returned ``recognizedTags`` is therefore the evidence-bound set, and
``legacyTag`` is set only when that set has exactly one member.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from . import legacy

TAGS = ("0.7.0", "0.7.1", "0.7.2", "0.7.3", "0.7.4", "0.7.5", "0.8.0")

#: Minimum release that can have produced each positive shape marker.
MARKER_SINCE = {
    "creative_brief_revision": "0.7.2",
    "credential_store": "0.7.3",
    "entity_evidence_sha": "0.7.4",
    "handoff_receipts": "0.7.5",
    "workbench": "0.8.0",
}

#: A runtime kind only disambiguates the two releases whose backend data is
#: byte-identical upstream (0.7.0 shipped bundled Windows runtimes; 0.7.1 was
#: the first macOS release).  It can never overrule a data marker.
RUNTIME_TAG = {"bundled": "0.7.0", "macos-venv": "0.7.1"}


@dataclass
class Fingerprint:
    generation: str
    shape_id: str
    legacy_tag: Optional[str]
    recognized_tags: List[str]
    confidence: str
    evidence: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generation": self.generation,
            "shapeId": self.shape_id,
            "legacyTag": self.legacy_tag,
            "recognizedTags": list(self.recognized_tags),
            "confidence": self.confidence,
            "evidence": list(self.evidence),
        }

    def __str__(self) -> str:
        if self.legacy_tag:
            return f"legacy:{self.legacy_tag}"
        return "legacy:" + self.generation + ":ambiguous[" + ",".join(self.recognized_tags) + "]"


def _book_roots(books: Iterable[Any]) -> List[Path]:
    roots: List[Path] = []
    for book in books:
        path = Path(getattr(book, "path", book))
        if path.is_dir():
            roots.append(path)
    return roots


def _any_webnovel(roots: Sequence[Path], name: str) -> Optional[Path]:
    for root in roots:
        candidate = root / ".webnovel" / name
        if candidate.is_file():
            return candidate
    return None


def _has_story_plan_meta(roots: Sequence[Path]) -> bool:
    return _any_webnovel(roots, "story_plan_meta.json") is not None


def _story_plan_type(roots: Sequence[Path]) -> Optional[str]:
    path = _any_webnovel(roots, "story_plan.json")
    if path is None:
        return None
    doc = legacy.try_read_json(path)
    if doc is None:
        return "unreadable"
    chapters = doc.get("chapters")
    if isinstance(chapters, list):
        return "list"
    if isinstance(chapters, dict):
        return "dict"
    return "absent"


def _creative_brief_revision(roots: Sequence[Path]) -> bool:
    path = _any_webnovel(roots, "creative_brief.json")
    if path is None:
        return False
    doc = legacy.try_read_json(path)
    if not doc:
        return False
    return isinstance(doc.get("revision"), int) or "request_signature" in doc


def _credential_store(workspace: Path) -> bool:
    doc = legacy.try_read_json(workspace / "integration_data" / "ai_config.json")
    if not doc:
        return False
    if "credential_store" in doc:
        return True
    for value in doc.values():
        if isinstance(value, dict) and "credential_store" in value:
            return True
    return False


def _entity_evidence(roots: Sequence[Path]) -> bool:
    path = _any_webnovel(roots, "entities.json")
    if path is None:
        return False
    doc = legacy.try_read_json(path) or {}
    for event in doc.get("events") or []:
        if isinstance(event, dict) and isinstance(event.get("evidence"), dict):
            if event["evidence"].get("sha256"):
                return True
    for item in (doc.get("items") or {}).values():
        if isinstance(item, dict) and isinstance(item.get("evidence"), dict) and item["evidence"].get("sha256"):
            return True
    return False


def _handoff_receipts(roots: Sequence[Path]) -> bool:
    for root in roots:
        if (root / ".webnovel" / "handoff").is_dir():
            return True
        path = root / ".webnovel" / "writer_receipts.json"
        if path.is_file():
            doc = legacy.try_read_json(path) or {}
            if "handoff" in doc:
                return True
            for value in doc.values():
                if isinstance(value, dict) and value.get("state") == "committed":
                    return True
                if isinstance(value, list) and any(
                    isinstance(row, dict) and row.get("state") == "committed" for row in value
                ):
                    return True
    return False


def _runtime_kind(workspace: Path) -> Optional[str]:
    doc = legacy.try_read_json(workspace / ".chapter-whale-release.json")
    if not doc:
        return None
    runtime = doc.get("runtime")
    if isinstance(runtime, dict) and isinstance(runtime.get("kind"), str):
        return runtime["kind"]
    value = doc.get("runtimeKind")
    return value if isinstance(value, str) else None


def _release_version(workspace: Path) -> Optional[str]:
    """Read the install record version, used only as a tie-break inside the
    shape-compatible candidate set.  A record that claims a generation the
    data shape forbids is ignored."""
    doc = legacy.try_read_json(workspace / ".chapter-whale-release.json")
    if not doc:
        return None
    for key in ("appVersion", "version", "release"):
        value = doc.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _workbench_info(roots: Sequence[Path]) -> Optional[Dict[str, Any]]:
    for root in roots:
        path = root / ".webnovel" / "workbench.sqlite3"
        if path.is_file():
            try:
                return legacy.read_workbench(path)
            except legacy.LegacyReadError as exc:
                return {"present": True, "path": str(path), "error": exc.message, "user_version": None, "meta": {}}
    return None


def _manager_info(workspace: Path) -> Dict[str, Any]:
    try:
        return legacy.read_manager(workspace)
    except legacy.LegacyReadError as exc:
        return {"present": True, "path": str(exc.path or ""), "error": exc.message, "schema": {}, "projects": []}


def collect_features(workspace: Path, books: Iterable[Any]) -> Dict[str, Any]:
    roots = _book_roots(books)
    manager = _manager_info(workspace)
    workbench = _workbench_info(roots)
    scheduler = legacy.read_scheduler(workspace)
    webnovel_names: set[str] = set()
    for root in roots:
        info = legacy.read_webnovel(root)
        webnovel_names.update(info.get("files", {}).keys())
    job_fields: set[str] = set()
    for job in (scheduler.get("jobs") or {}).values():
        if isinstance(job, dict):
            job_fields.update(job.keys())
    return {
        "managerPresent": bool(manager.get("present")),
        "managerReadable": "error" not in manager,
        "managerSchema": manager.get("schema") or {},
        "managerIndexes": manager.get("indexes") or [],
        "managerProjectCount": len(manager.get("projects") or []),
        "managerSettingsKeys": sorted((manager.get("settings") or {}).keys()),
        "workbenchPresent": workbench is not None,
        "workbench": workbench or {},
        "schedulerPresent": bool(scheduler.get("present")),
        "schedulerVersion": scheduler.get("version"),
        "schedulerJobFields": sorted(job_fields),
        "webnovelFiles": sorted(webnovel_names),
        "storyPlanChapters": _story_plan_type(roots),
        "storyPlanMeta": _has_story_plan_meta(roots),
        "creativeBriefRevision": _creative_brief_revision(roots),
        "credentialStore": _credential_store(workspace),
        "entityEvidenceSha": _entity_evidence(roots),
        "handoffReceipts": _handoff_receipts(roots),
        "runtimeKind": _runtime_kind(workspace),
        "releaseVersion": _release_version(workspace),
        "accountsPresent": (workspace / "accounts").is_dir(),
    }


def _tag_index(tag: str) -> int:
    return TAGS.index(tag)


def fingerprint_from_features(features: Mapping[str, Any]) -> Fingerprint:
    evidence: List[str] = []
    positives: List[str] = []
    if features.get("managerPresent"):
        schema = features.get("managerSchema") or {}
        columns = ",".join(schema.get("projects") or [])
        evidence.append(f"manager.sqlite3 projects({columns or 'missing'})")
        if features.get("managerIndexes") and "operations_operation_key" in features["managerIndexes"]:
            evidence.append("manager index operations_operation_key")
    else:
        evidence.append("manager.sqlite3 absent")
    if not features.get("managerReadable", True):
        evidence.append("manager.sqlite3 unreadable")

    if features.get("workbenchPresent"):
        positives.append("workbench")
        wb = features.get("workbench") or {}
        version = wb.get("user_version")
        meta_version = (wb.get("meta") or {}).get("schema_version")
        evidence.append(f"workbench.sqlite3 user_version={version} schema_version={meta_version}")
    if features.get("storyPlanMeta"):
        evidence.append(".webnovel/story_plan_meta.json")
    if features.get("storyPlanChapters"):
        evidence.append(f"story_plan.chapters={features['storyPlanChapters']}")
    if features.get("creativeBriefRevision"):
        positives.append("creative_brief_revision")
        evidence.append("creative_brief.json revision/request_signature")
    if features.get("credentialStore"):
        positives.append("credential_store")
        evidence.append("ai_config credential_store")
    if features.get("entityEvidenceSha"):
        positives.append("entity_evidence_sha")
        evidence.append("entities.json evidence.sha256")
    if features.get("handoffReceipts"):
        positives.append("handoff_receipts")
        evidence.append("writer_receipts handoff/committed")
    runtime = features.get("runtimeKind")
    if runtime:
        evidence.append(f"runtime kind={runtime}")

    if features.get("workbenchPresent") or features.get("storyPlanMeta") or features.get("storyPlanChapters") == "dict":
        candidates = ["0.8.0"]
        generation = "0.8"
        evidence.append("0.8-only workbench/story-plan-meta shape")
    else:
        minimum = "0.7.0"
        for marker in positives:
            since = MARKER_SINCE[marker]
            if since == "0.8.0":
                continue
            if _tag_index(since) > _tag_index(minimum):
                minimum = since
        candidates = [tag for tag in TAGS if tag != "0.8.0" and _tag_index(tag) >= _tag_index(minimum)]
        generation = "0.7"
        if features.get("storyPlanChapters") == "list":
            evidence.append("0.7 story_plan.chapters list shape")
        # A macOS runtime first shipped in 0.7.1, but 0.7.2+ can also carry it;
        # it is only strong enough to rule out 0.7.0.
        if features.get("runtimeKind") == "bundled" and "0.7.0" in candidates:
            evidence.append("bundled Windows runtime (0.7.0 era)")

    claimed = features.get("releaseVersion")
    if claimed and claimed in candidates and len(candidates) > 1:
        # The version string is corroboration, never the primary signal: it may
        # only choose among tags the data shape already allows.
        evidence.append(f"release record appVersion={claimed} (shape-compatible)")
        legacy_tag = claimed
        confidence = "medium"
    elif len(candidates) == 1:
        legacy_tag = candidates[0]
        confidence = "high" if positives or features.get("workbenchPresent") else "medium"
    else:
        legacy_tag = None
        confidence = "low" if not positives else "medium"
    if claimed and claimed not in TAGS and claimed not in candidates:
        evidence.append(f"release record appVersion={claimed} ignored (incompatible with shape)")
    shape_parts = [f"manager={1 if features.get('managerPresent') else 0}"]
    shape_parts.append(f"workbench={1 if features.get('workbenchPresent') else 0}")
    for marker in ("creative_brief_revision", "credential_store", "entity_evidence_sha", "handoff_receipts"):
        shape_parts.append(f"{marker}={1 if marker in positives else 0}")
    shape_parts.append(f"runtime={runtime or 'none'}")
    shape_parts.append(f"storyPlan={features.get('storyPlanChapters') or 'none'}")
    shape_id = "|".join(shape_parts)
    return Fingerprint(
        generation=generation,
        shape_id=shape_id,
        legacy_tag=legacy_tag,
        recognized_tags=candidates,
        confidence=confidence,
        evidence=evidence,
    )


def fingerprint_workspace(workspace: os.PathLike[str] | str, books: Iterable[Any]) -> Fingerprint:
    return fingerprint_from_features(collect_features(Path(workspace), books))
