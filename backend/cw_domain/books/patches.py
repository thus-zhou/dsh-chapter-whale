"""Selection anchors, patch application and a deterministic three-way merge."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from cw_core.errors import Conflict, Invalid

MAX_CONTEXT = 200
OFFSET_UNITS = ("codepoint",)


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
        prefix = text[:index]
        suffix = text[index + len(selection):]
        # Context may be separated by a line break; compare across a single
        # newline boundary without weakening the context itself.
        prefix_ok = (not before or prefix.endswith(before)
                     or prefix.rstrip("\r\n").endswith(before))
        suffix_ok = (not after or suffix.startswith(after)
                     or suffix.lstrip("\r\n").startswith(after))
        if prefix_ok and suffix_ok:
            return index, index + len(selection)
        start = index + 1
    if text.count(selection) == 1:
        index = text.find(selection)
        return index, index + len(selection)
    return None


def _occurrences(text: str, needle: str) -> List[int]:
    out: List[int] = []
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            return out
        out.append(index)
        start = index + 1


def _offset_unit(data: Dict[str, Any]) -> str:
    anchor = data.get("anchor") or {}
    unit = data.get("offsetUnit") or (anchor.get("offsetUnit") if isinstance(anchor, dict) else None)
    unit = unit or "codepoint"
    if unit not in OFFSET_UNITS:
        raise Invalid(f"unsupported offsetUnit {unit!r}; convert offsets to Unicode code points")
    return unit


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


def _resolve_hunk(base: str, hunk: Dict[str, Any], patch_anchor: Optional[Dict[str, Any]]) -> Tuple[int, int, str]:
    expected = hunk.get("expected") or ""
    replacement = hunk.get("replacement") or ""
    if not expected:
        raise Invalid("hunk.expected is required")
    if not isinstance(expected, str) or not isinstance(replacement, str):
        raise Invalid("hunk.expected and hunk.replacement must be strings")

    if "start" in hunk or "end" in hunk:
        if "start" not in hunk or "end" not in hunk:
            raise Invalid("hunk.start and hunk.end must be supplied together")
        start, end = int(hunk["start"]), int(hunk["end"])
        if not 0 <= start <= end <= len(base):
            raise Invalid("hunk range is outside the base text")
        if base[start:end] != expected:
            raise Conflict("hunk range no longer matches the base text",
                           details={"expected": expected[:80]})
        return start, end, replacement

    anchor = hunk.get("anchor") if isinstance(hunk.get("anchor"), dict) else patch_anchor
    located = relocate(base, anchor) if anchor else None
    occurrences = _occurrences(base, expected)
    if not occurrences:
        raise Conflict("hunk context no longer matches the base text",
                       details={"expected": expected[:80]})
    if located is not None:
        # Keep only occurrences that overlap the anchored selection.  This is
        # what lets an anchor pick the second of two identical sentences.
        candidates = [index for index in occurrences
                      if index < located[1] and index + len(expected) > located[0]]
        if len(candidates) != 1:
            raise Conflict("hunk.expected is ambiguous inside its anchor selection",
                           details={"expected": expected[:80], "occurrences": len(candidates)})
        index = candidates[0]
    elif len(occurrences) == 1:
        index = occurrences[0]
    else:
        raise Conflict("hunk.expected occurs more than once; provide an anchor or explicit range",
                       details={"expected": expected[:80], "occurrences": len(occurrences)})
    return index, index + len(expected), replacement


def apply_patch(base: str, patch: Patch | Dict[str, Any]) -> str:
    data = patch.to_dict() if isinstance(patch, Patch) else dict(patch)
    base_version = data.get("baseVersionId")
    if not isinstance(base_version, str) or not base_version.strip():
        raise Invalid("patch.baseVersionId is required")
    _offset_unit(data)
    hunks = data.get("hunks") or []
    if not isinstance(hunks, list) or not hunks:
        raise Invalid("patch.hunks must be a non-empty list")

    ranges: List[Tuple[int, int, str]] = []
    for hunk in hunks:
        if not isinstance(hunk, dict):
            raise Invalid("hunk must be an object")
        ranges.append(_resolve_hunk(base, hunk, data.get("anchor")))

    # Duplicate or overlapping hunks would silently delete text between them.
    ordered = sorted(ranges, key=lambda item: (item[0], item[1]))
    for previous, current in zip(ordered, ordered[1:]):
        if current[0] < previous[1]:
            raise Conflict("patch hunks overlap",
                           details={"first": [previous[0], previous[1]],
                                    "second": [current[0], current[1]]})

    result = base
    for start, end, replacement in sorted(ranges, key=lambda item: item[0], reverse=True):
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
    """Line-based three-way merge returning text, conflicts and six-state hunk info.

    Resolved output is directly applicable.  Unresolved output carries
    ``<<<<<<< ours`` / ``=======`` / ``>>>>>>> theirs`` markers so callers can
    never mistake one side for a valid merge.
    """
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
            ours_text = text_of(a_part)
            theirs_text = text_of(b_part)
            conflicts.append({
                "state": "conflict",
                "base": "".join(base[start:end]),
                "ours": ours_text,
                "theirs": theirs_text,
                "start": len("".join(merged)),
                "startLine": start,
                "endLine": end,
            })
            merged.append("<<<<<<< ours\n")
            merged.append(ours_text)
            if ours_text and not ours_text.endswith("\n"):
                merged.append("\n")
            merged.append("=======\n")
            merged.append(theirs_text)
            if theirs_text and not theirs_text.endswith("\n"):
                merged.append("\n")
            merged.append(">>>>>>> theirs\n")
        cursor = end
    merged.extend(base[cursor:])
    return {"text": "".join(merged), "conflicts": conflicts, "resolved": not conflicts,
            "hunkStates": states, "conflictCount": len(conflicts),
            "applicable": not conflicts}
