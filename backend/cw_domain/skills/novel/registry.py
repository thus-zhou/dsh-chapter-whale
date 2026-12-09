"""Self-authored novel skills.  Each skill is separately registered and validated."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional

from cw_core.errors import Invalid
from cw_core.ports.model import Binding, ModelRequest


def extract_json(text: str) -> Dict[str, Any]:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    payload = fenced.group(1) if fenced else None
    if payload is None:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise Invalid("model did not return a JSON object")
        payload = text[start:end + 1]
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise Invalid(f"model returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise Invalid("model output must be a JSON object")
    return data


@dataclass(frozen=True)
class SkillSpec:
    id: str
    version: str
    scene: str
    description: str
    required_output: tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {"skillId": self.id, "version": self.version, "scene": self.scene,
                "description": self.description, "requiredOutput": list(self.required_output)}


@dataclass
class NovelSkill:
    spec: SkillSpec
    prompt: Callable[[Dict[str, Any]], List[Dict[str, str]]]
    validate: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]

    def run(self, model, binding: Binding, inputs: Dict[str, Any], *, effort: str = "high") -> Dict[str, Any]:
        request = ModelRequest(binding=binding, messages=self.prompt(inputs), effort=effort, scene=self.spec.scene)
        text_parts: List[str] = []
        for event in model.stream(request):
            if event.type == "text_delta":
                text_parts.append(event.text)
            elif event.type == "error":
                raise Invalid(f"skill {self.spec.id} model error: {event.error}")
        data = extract_json("".join(text_parts))
        return self.validate(data, inputs)


REQUIRED = {"required": True}


def _opening_prompt(inputs: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": "你是网文开篇策划。只输出 JSON，不要解释。结构："
                                      '{"options":[{"title":"","summary":"","reason":""}]}，至少两个方案。'},
        {"role": "user", "content": json.dumps({
            "genre": inputs.get("genre"), "audience": inputs.get("audience"),
            "protagonistGoal": inputs.get("protagonistGoal"), "obstacles": inputs.get("obstacles"),
            "forbidden": inputs.get("forbidden") or [], "premise": inputs.get("premise"),
        }, ensure_ascii=False)},
    ]


def _validate_opening(data: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    options = data.get("options")
    if not isinstance(options, list) or len(options) < 2:
        raise Invalid("opening skill must return at least two options")
    for option in options:
        if not isinstance(option, dict) or not option.get("title") or not option.get("summary"):
            raise Invalid("each opening option needs title and summary")
    return {"options": options, "skillId": "novel.opening"}


def _hook_prompt(inputs: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": "你是网文章尾钩子编辑。只输出 JSON："
                                      '{"hooks":[{"text":"","source":"","expectedChapter":18}]}。'
                                      "不得引入本章未证实的人物知识或未来剧情。"},
        {"role": "user", "content": json.dumps({
            "chapterText": inputs.get("chapterText", "")[-4000:],
            "openThreads": inputs.get("openThreads") or [],
            "nextConstraints": inputs.get("nextConstraints") or [],
        }, ensure_ascii=False)},
    ]


def _validate_hook(data: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    hooks = data.get("hooks")
    if not isinstance(hooks, list) or not hooks:
        raise Invalid("hook skill returned no hooks")
    for hook in hooks:
        for key in ("text", "source", "expectedChapter"):
            if key not in hook:
                raise Invalid(f"hook missing {key}")
        if not isinstance(hook["expectedChapter"], int):
            raise Invalid("hook expectedChapter must be an integer")
        if hook["text"] and hook["text"] in (inputs.get("forbiddenText") or ""):
            raise Invalid("hook reuses author-forbidden text")
    return {"hooks": hooks, "skillId": "novel.hook"}


def _pacing_prompt(inputs: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": "你是网文节奏编辑。只输出 JSON："
                                      '{"segments":[{"start":0,"end":0,"phase":"铺垫|压迫|兑现","density":1}],'
                                      '"suggestions":[""]}。'},
        {"role": "user", "content": json.dumps({"chapterText": inputs.get("chapterText", ""),
                                                "preference": inputs.get("preference")}, ensure_ascii=False)},
    ]


def _validate_pacing(data: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    segments = data.get("segments")
    if not isinstance(segments, list):
        raise Invalid("pacing needs segments")
    for segment in segments:
        if segment.get("phase") not in ("铺垫", "压迫", "兑现"):
            raise Invalid("segment phase must be 铺垫/压迫/兑现")
    return {"segments": segments, "suggestions": data.get("suggestions") or [], "skillId": "novel.pacing"}


def _style_prompt(inputs: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": "你是文风分析器。只输出 JSON："
                                      '{"profile":{"narrativeDistance":"","sentenceLength":"","dialogueRatio":0,'
                                      '"lexicon":[],"forbidden":[]}}。'},
        {"role": "user", "content": json.dumps({"samples": inputs.get("samples") or [],
                                                "scope": inputs.get("scope") or "book"}, ensure_ascii=False)},
    ]


def _validate_style(data: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    profile = data.get("profile")
    if not isinstance(profile, dict):
        raise Invalid("style skill needs profile")
    for key in ("narrativeDistance", "sentenceLength", "dialogueRatio"):
        if key not in profile:
            raise Invalid(f"style profile missing {key}")
    profile.setdefault("lexicon", [])
    profile.setdefault("forbidden", [])
    return {"profile": profile, "skillId": "novel.style"}


def _edit_prompt(inputs: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": "你是自然化润色编辑。只输出 JSON："
                                      '{"edits":[{"expected":"原文片段","replacement":"改后片段","reason":""}]}。'
                                      "expected 必须逐字出现在给定选区内；不得改人名、事实、视角。"},
        {"role": "user", "content": json.dumps({
            "selection": inputs.get("selection", ""),
            "styleProfile": inputs.get("styleProfile") or {},
            "keepFacts": inputs.get("keepFacts") or [],
        }, ensure_ascii=False)},
    ]


def _validate_edit(data: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    selection = inputs.get("selection") or ""
    edits = data.get("edits")
    if not isinstance(edits, list) or not edits:
        raise Invalid("natural edit returned no edits")
    for edit in edits:
        expected = edit.get("expected")
        if not expected or expected not in selection:
            raise Invalid("edit expected text is not present in the selection")
        if not isinstance(edit.get("replacement"), str):
            raise Invalid("edit replacement must be a string")
        for fact in inputs.get("keepFacts") or []:
            if fact and fact not in edit["replacement"] and fact in expected:
                raise Invalid(f"edit would drop protected fact {fact!r}")
    return {"edits": edits, "skillId": "novel.natural_edit"}


def _continuity_prompt(inputs: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": "你是连续性审查员。只输出 JSON："
                                      '{"issues":[{"rule":"","quote":"","evidenceId":""}],"candidates":[]}。'
                                      "只用给定事实作证据，不臆造。"},
        {"role": "user", "content": json.dumps({
            "chapterText": inputs.get("chapterText", ""),
            "facts": inputs.get("facts") or [],
            "outline": inputs.get("outline") or "",
        }, ensure_ascii=False)},
    ]


def _validate_continuity(data: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    evidence_ids = {fact.get("factId") for fact in inputs.get("facts") or []}
    issues = data.get("issues")
    if not isinstance(issues, list):
        raise Invalid("continuity needs issues list")
    for issue in issues:
        if issue.get("evidenceId") and evidence_ids and issue["evidenceId"] not in evidence_ids:
            raise Invalid("continuity issue cites unknown evidence")
    return {"issues": issues, "candidates": data.get("candidates") or [], "skillId": "novel.continuity"}


def build_default_skills() -> List[NovelSkill]:
    return [
        NovelSkill(SkillSpec("novel.opening", "1.0.0", "outline", "黄金开篇方案", ("options",)),
                   _opening_prompt, _validate_opening),
        NovelSkill(SkillSpec("novel.hook", "1.0.0", "draft", "章尾钩子", ("hooks",)),
                   _hook_prompt, _validate_hook),
        NovelSkill(SkillSpec("novel.pacing", "1.0.0", "draft", "爽点与节奏", ("segments",)),
                   _pacing_prompt, _validate_pacing),
        NovelSkill(SkillSpec("novel.style", "1.0.0", "style", "文风学习", ("profile",)),
                   _style_prompt, _validate_style),
        NovelSkill(SkillSpec("novel.natural_edit", "1.0.0", "revision", "自然化润色", ("edits",)),
                   _edit_prompt, _validate_edit),
        NovelSkill(SkillSpec("novel.continuity", "1.0.0", "quality", "连续性/因果检查", ("issues",)),
                   _continuity_prompt, _validate_continuity),
    ]


class NovelSkillRegistry:
    def __init__(self) -> None:
        self._skills: Dict[str, NovelSkill] = {}

    def register(self, skill: NovelSkill) -> None:
        key = skill.spec.id
        if key in self._skills:
            raise ValueError(f"duplicate skill {key}")
        self._skills[key] = skill

    def get(self, skill_id: str) -> NovelSkill:
        if skill_id not in self._skills:
            raise Invalid(f"unknown novel skill {skill_id}")
        return self._skills[skill_id]

    def catalog(self) -> List[Dict[str, Any]]:
        return [skill.spec.to_dict() for skill in sorted(self._skills.values(), key=lambda s: s.spec.id)]

    def run(self, skill_id: str, model, binding: Binding, inputs: Dict[str, Any], *, effort: str = "high"):
        return self.get(skill_id).run(model, binding, inputs, effort=effort)
