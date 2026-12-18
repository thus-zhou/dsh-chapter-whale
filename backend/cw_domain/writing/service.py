"""Drafting and revision on top of the model port; no legacy writer imports."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from cw_core.errors import Invalid
from cw_core.ids import new_id
from cw_core.ports.model import Binding, ModelRequest

DRAFT_SYSTEM = """你是网文写作引擎。按作者的大纲与创作约定写正文：
- 只写本章内容，不写作者说明、不加标题标记、不输出 JSON。
- 沿用给定的叙事视角、人物口吻与已确认事实；不得引入与事实冲突的情节。
- 章末留一个可兑现的钩子，但不得泄露尚未发生的剧情。
- 目标字数 {target}。"""


class WritingService:
    def __init__(self, *, store, facts, skills, quality, model, binding: Binding) -> None:
        self.store = store
        self.facts = facts
        self.skills = skills
        self.quality = quality
        self.model = model
        self.binding = binding

    def draft_chapter(
        self,
        *,
        chapter_number: int,
        outline: str,
        target_words: int = 3000,
        style_profile: Optional[Dict[str, Any]] = None,
        extra_instructions: str = "",
        scene: str = "draft",
    ) -> Dict[str, Any]:
        memory = self.facts.for_chapter(chapter_number, limit=60, focus=outline)
        messages = [
            {"role": "system", "content": DRAFT_SYSTEM.format(target=target_words)},
            {"role": "user", "content": json.dumps({
                "chapterNumber": chapter_number,
                "outline": outline,
                "facts": [
                    {"subject": fact["subject"], "predicate": fact["predicate"], "value": fact["value"],
                     "factId": fact["factId"], "authority": fact["authority"]}
                    for fact in memory["facts"]
                ],
                "memoryCoverage": {
                    "coverage": memory["contextManifest"]["coverage"],
                    "omitted": memory["contextManifest"]["omitted"],
                    "manifestHash": memory["contextManifest"]["manifestHash"],
                },
                "styleProfile": style_profile or {},
                "instructions": extra_instructions,
            }, ensure_ascii=False)},
        ]
        request = ModelRequest(binding=self.binding, messages=messages, effort="medium",
                               book_id=self.store.book_id, scene=scene,
                               metadata={"chapterNumber": chapter_number})
        text_parts: List[str] = []
        for event in self.model.stream(request):
            if event.type == "text_delta":
                text_parts.append(event.text)
            elif event.type == "error":
                raise Invalid(f"draft model error: {event.error}")
        text = "".join(text_parts).strip()
        if not text:
            raise Invalid("model returned an empty draft")
        return {
            "text": text,
            "contextManifest": memory["contextManifest"],
            "chapterNumber": chapter_number,
            "wordCount": len(text),
        }

    def revise_selection(self, *, chapter_id: str, selection: str, style_profile: Optional[Dict[str, Any]] = None,
                         keep_facts: Optional[List[str]] = None) -> Dict[str, Any]:
        if not selection.strip():
            raise Invalid("selection is empty")
        chapter = self.store.chapter(chapter_id)
        current = self.store.read_chapter(chapter_id) or ""
        occurrences = current.count(selection)
        if occurrences == 0:
            raise Invalid("selection no longer exists in the current chapter")
        if occurrences != 1:
            raise Invalid("selection is not unique; provide a larger selection")
        result = self.skills.run("novel.natural_edit", self.model, self.binding, {
            "selection": selection,
            "styleProfile": style_profile or {},
            "keepFacts": keep_facts or [],
        })
        start = current.find(selection)
        end = start + len(selection)
        interior = current[start:end]
        for edit in result["edits"]:
            expected = edit.get("expected") or ""
            if not expected or expected not in interior:
                raise Invalid("edit target is not inside the selected range")
            interior = interior.replace(expected, edit.get("replacement") or "", 1)
        revised = current[:start] + interior + current[end:]
        return {"selection": selection, "edits": result["edits"], "revisedText": revised,
                "chapterId": chapter_id, "baseVersionId": chapter["currentVersionId"],
                "revisedSha256": hashlib.sha256(revised.encode("utf-8")).hexdigest()}
