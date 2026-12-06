"""Selection anchors, patch application and a deterministic three-way merge."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from cw_core.errors import Conflict, Invalid

MAX_CONTEXT = 200


def _codepoints(text: str) -> List[str]:
    return list(text)


def relocate(text: str, anchor: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    """Find the selection again using before/selection/after context (code points)."""
    selection = anchor.get("selection") or ""
    before = (anchor.get("before") or "")[-MAX_CONTEXT:]
    after = (anchor.get("after") or "")[:MAX_CONTEXT]
    if not selection:
        return None
    start = 0
    while True:
        index = text.find(selection, start)
        if index < 0:
            break
        prefix_ok = not before or text[:index].endswith(before)
        suffix_ok = not after or text[index + len(selection):].startswith(after)
        if prefix_ok and suffix_ok:
            return index, index + len(selection)
        start = index + 1
    if text.count(selection) == 1:
        index = text.find(selection)
        return index, index + len(selection)
    return None


@dataclass
class Patch:
    base_version_id: str
    hunks: List[Dict[str, Any]] = field(default_factory=list)
    anchor: Optional[Dict[str, Any]] = None
    offset_unit: str = "codepoint"
    op_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "baseVersionId": self.base_version_id,
            "hunks": self.hunks,
            "anchor": self.anchor,
            "offsetUnit": self.offset_unit,
            "opId": self.op_id,
        }


def apply_patch(base: str, patch: Patch | Dict[str, Any]) -> str:
    data = patch.to_dict() if isinstance(patch, Patch) else dict(patch)
    base_version = data.get("baseVersionId")
    if base_version is None:
        raise Invalid("patch.baseVersionId is required")
    hunks = data.get("hunks") or []
    if not isinstance(hunks, list) or not hunks:
        raise Invalid("patch.hunks must be a non-empty list")
    result = base
    # apply right-to-left on the original coordinates
    positions: List[Tuple[int, int, str]] = []
    for hunk in hunks:
        expected = hunk.get("expected") or ""
        replacement = hunk.get("replacement") or ""
        if not expected:
            raise Invalid("hunk.expected is required")
        index = result.find(expected)
        if index < 0:
            anchor = data.get("anchor")
            located = relocate(result, anchor) if anchor else None
            if located:
                index = located[0]
            else:
                raise Conflict("hunk context no longer matches the base text",
                               details={"expected": expected[:80]})
        positions.append((index, index + len(expected), replacement))
    positions.sort(key=lambda item: item[0], reverse=True)
    for start, end, replacement in positions:
        result = result[:start] + replacement + result[end:]
    return result


def _blocks(base: List[str], other: List[str]) -> List[Tuple[int, int, List[str]]]:
    matcher = difflib.SequenceMatcher(a=base, b=other, autojunk=False)
    out: List[Tuple[int, int, List[str]]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            out.append((i1, i2, other[j1:j2]))
    return out


def _render(base: List[str], start: int, end: int, blocks: List[Tuple[int, int, List[str]]]) -> List[str]:
    out: List[str] = []
    cursor = start
    for b_start, b_end, replacement in blocks:
        out.extend(base[cursor:b_start])
        out.extend(replacement)
        cursor = b_end
    out.extend(base[cursor:end])
    return out


def merge3(base_text: str, ours: str, theirs: str) -> Dict[str, Any]:
    """Line-based three-way merge returning text, conflicts and six-state hunk info."""
    base = base_text.splitlines(keepends=True)
    a_blocks = _blocks(base, ours.splitlines(keepends=True))
    b_blocks = _blocks(base, theirs.splitlines(keepends=True))
    tagged = [("a", *block) for block in a_blocks] + [("b", *block) for block in b_blocks]
    tagged.sort(key=lambda item: (item[1], item[2]))
    groups: List[Dict[str, Any]] = []
    for side, start, end, replacement in tagged:
        previous = groups[-1] if groups else None
        overlaps = False
        if previous is not None:
            prev_start, prev_end = previous["start"], previous["end"]
            if start == end and prev_start == prev_end:
                overlaps = start == prev_start
            elif start == end:
                overlaps = prev_start <= start < prev_end or (start == prev_end and False)
            elif prev_start == prev_end:
                overlaps = start < prev_start < end
            else:
                overlaps = max(start, prev_start) < min(end, prev_end)
        if overlaps:
            group = groups[-1]
            group["end"] = max(group["end"], end)
            group[side].append((start, end, replacement))
        else:
            groups.append({"start": start, "end": end, "a": [], "b": []})
            groups[-1][side].append((start, end, replacement))
    merged: List[str] = []
    conflicts: List[Dict[str, Any]] = []
    states: List[str] = []
    cursor = 0
    for group in groups:
        merged.extend(base[cursor:group["start"]])
        start, end = group["start"], group["end"]
        a_part = _render(base, start, end, group["a"]) if group["a"] else None
        b_part = _render(base, start, end, group["b"]) if group["b"] else None

        def text_of(parts: Optional[List[str]]) -> str:
            return "".join(parts) if parts is not None else "".join(base[start:end])

        if not group["a"] or not group["b"]:
            states.append("one_side")
            merged.extend(a_part if group["a"] else b_part)
        elif text_of(a_part) == text_of(b_part):
            states.append("same_result")
            merged.extend(a_part)
        else:
            states.append("conflict")
            conflicts.append({
                "state": "conflict",
                "base": "".join(base[start:end]),
                "ours": text_of(a_part),
                "theirs": text_of(b_part),
                "start": len("".join(merged)),
                "startLine": start,
                "endLine": end,
            })
            merged.extend(a_part)
        cursor = end
    merged.extend(base[cursor:])
    return {"text": "".join(merged), "conflicts": conflicts, "resolved": not conflicts,
            "hunkStates": states, "conflictCount": len(conflicts)}
