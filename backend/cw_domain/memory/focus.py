"""Chapter focus: which remembered facts a chapter must see first.

Pure functions over plain dicts. No I/O, no legacy imports. Each item is a
mapping with ``id``, ``chapter`` (the chapter it was learned from, 0 = author
canon), ``title`` and ``content``.

Why: in the 0.8.6 step-0 labeling of 93 first-round rejections, 38% of all
review issues were cross-chapter contradictions. Of those that cite a
chapter, 62% point at chapter N-1 or N-2, and the rest at older chapters,
mostly standing procedures and object states (who holds the key, what a
signal code means, which clause is number two). The legacy context ranked
facts only by word overlap with the outline, so the previous chapter's facts
and standing procedures often lost to loosely related older ones.

The selector therefore reserves room for, in order:
1. facts learned in the last ``RECENT_CHAPTERS`` chapters;
2. standing rules, procedures and object custody/state, ranked by relevance;
and leaves the rest of the budget to the caller's normal ranking.
It never raises on odd input and never selects facts from the current or
later chapters.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

RECENT_CHAPTERS = 2
FOCUS_CAP = 4000
FOCUS_SHARE = 0.35
RECENT_SHARE = 0.6
LINE_LIMIT = 160

# Rules and procedures, plus the custody/state verbs that step 0 showed the
# rule-word list alone missed (recall 18/30 -> 26/30 on the reference book,
# while flagging about a quarter of all facts).
RULE_RE = re.compile(
    r"规则|规矩|规定|守则|条款|第[一二三四五六七八九十\d]+条|一律|严禁|禁止|不得|不许|不准|必须|只能"
    r"|约定|原则|铁律|须经|方可|才算|才能|不算数|有效|无效|流程|程序|手续|制度|口径|暗号|编码|节拍"
    r"|代表|意味着|保管|交由|改由|交回|持有|锁在|封存|停在|停点|定为|改为|不再|每周|每天|每晚"
    r"|以后|从此|今后|统一|固定"
)


def focus_budget(total: int) -> int:
    """Room reserved for focus lines inside a context of ``total`` chars."""
    try:
        total = int(total)
    except (TypeError, ValueError):
        return 0
    if total <= 0:
        return 0
    return min(FOCUS_CAP, int(total * FOCUS_SHARE))


def is_rule(item: Mapping[str, Any]) -> bool:
    return bool(RULE_RE.search(f"{item.get('title') or ''} {item.get('content') or ''}"))


def _terms(text: str) -> set:
    grams = set()
    for run in re.findall(r"[一-鿿]+", str(text or "")):
        grams.update(run[i:i + 2] for i in range(len(run) - 1))
    grams.update(m.lower() for m in re.findall(r"[A-Za-z0-9]{2,}", str(text or "")))
    return grams


def _chapter(item: Mapping[str, Any]) -> int:
    value = item.get("chapter", 0)
    return value if type(value) is int and value >= 0 else 0


def _clip(text: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def line(item: Mapping[str, Any], limit: int = LINE_LIMIT) -> str:
    where = f"第{_chapter(item)}章" if _chapter(item) else "作者设定"
    return f"- {where}｜{_clip(item.get('title'), 40)}：{_clip(item.get('content'), limit)}"


def _fit(items: Iterable[Mapping[str, Any]], budget: int) -> List[Mapping[str, Any]]:
    chosen, used = [], 0
    for item in items:
        size = len(line(item)) + 1
        if used + size > budget:
            continue
        chosen.append(item)
        used += size
    return chosen


def select(items: Sequence[Mapping[str, Any]], chapter: int, *, outline: str = "",
           budget: int = FOCUS_CAP) -> Dict[str, Any]:
    """Return ``{"recent": [...], "rules": [...], "ids": [...]}``.

    ``recent`` and ``rules`` are lists of the input items, already ordered and
    trimmed so that their rendered lines fit in ``budget`` characters.
    """
    empty = {"recent": [], "rules": [], "ids": []}
    try:
        chapter = int(chapter)
        budget = int(budget)
    except (TypeError, ValueError):
        return empty
    if chapter <= 1 or budget <= 0:
        return empty
    past = [item for item in items or [] if isinstance(item, Mapping) and 0 < _chapter(item) < chapter]
    if not past:
        return empty
    start = chapter - RECENT_CHAPTERS
    recent = sorted((item for item in past if _chapter(item) >= start),
                    key=lambda item: (-_chapter(item), str(item.get("id"))))
    recent = _fit(recent, int(budget * RECENT_SHARE))
    taken = {id(item) for item in recent}
    used = sum(len(line(item)) + 1 for item in recent)

    terms = _terms(outline)

    def relevance(item):
        overlap = len(terms & _terms(f"{item.get('title') or ''}{item.get('content') or ''}"))
        return overlap * 4 + _chapter(item) / chapter * 6

    seen, rules = set(), []
    for item in sorted((item for item in past if id(item) not in taken and is_rule(item)),
                       key=lambda item: (-relevance(item), str(item.get("id")))):
        key = re.sub(r"\W", "", str(item.get("title") or "")).casefold()
        if key and key in seen:
            continue
        seen.add(key)
        rules.append(item)
    rules = _fit(rules, budget - used)
    return {"recent": recent, "rules": rules,
            "ids": [item.get("id") for item in recent + rules]}


def render(selection: Mapping[str, Any]) -> str:
    parts = []
    if selection.get("recent"):
        parts.append("【最近两章已确立的事实（物件位置、持有人、数字与规矩不得前后串掉）】\n"
                      + "\n".join(line(item) for item in selection["recent"]))
    if selection.get("rules"):
        parts.append("【仍在生效的书内规矩、流程与物件状态（除非正文写明改变，否则照旧）】\n"
                      + "\n".join(line(item) for item in selection["rules"]))
    return "\n\n".join(parts)


def order(items: Sequence[Mapping[str, Any]], chapter: int, *, outline: str = "") -> List[Mapping[str, Any]]:
    """Whole list, focus items first, for callers that cut by count."""
    picked = select(items, chapter, outline=outline, budget=10 ** 9)
    first = picked["recent"] + picked["rules"]
    marks = {id(item) for item in first}
    return first + [item for item in items or [] if id(item) not in marks]
