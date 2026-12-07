"""Domain tools exposed to the agent: chapters, memory, quality, jobs, publishing."""

from __future__ import annotations

from typing import Any, Dict

import sqlite3

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Conflict, Forbidden, Invalid
from cw_core.policy.engine import ToolSpec


def _book(ctx: ToolContext):
    book_id = ctx.scope.get("bookId")
    if not book_id:
        raise Invalid("this call needs a book-bound session")
    resolver = ctx.require("book_store")
    return resolver(book_id)


def _list_chapters(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    return {"chapters": _book(ctx).chapters()}


def _create_chapter(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    store = _book(ctx)
    try:
        number = int(args["number"])
    except (KeyError, TypeError, ValueError) as exc:
        raise Invalid("number must be an integer") from exc
    title = str(args.get("title") or f"第{number}章")
    text = args.get("text") or ""
    if not isinstance(text, str):
        raise Invalid("text must be a string")
    try:
        chapter = store.add_chapter(number=number, title=title, text=text)
    except sqlite3.IntegrityError as exc:
        raise Conflict(f"chapter {number} already exists") from exc
    return {"chapter": chapter}


def _read_chapter(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    store = _book(ctx)
    if args.get("chapterId"):
        chapter = store.chapter(args["chapterId"])
    else:
        number = int(args.get("number") or 0)
        match = [item for item in store.chapters() if item["number"] == number]
        if not match:
            raise Invalid(f"chapter {number} does not exist")
        chapter = match[0]
    return {"chapter": chapter, "text": store.read_chapter(chapter["chapterId"])}


def _outline(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    resources = _book(ctx).resources("outline")
    return {"resources": [{"path": item["path"], "content": item["content"], "revision": item["revision"]}
                          for item in resources]}


def _commit_outline(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    if not args.get("content"):
        raise Invalid("content is required")
    return _book(ctx).put_resource(
        "outline", args.get("path") or "大纲.md", args["content"],
        op_id=args.get("opId") or ctx.op_id or None,
        expected_revision=args.get("expectedRevision"),
    )


def _draft(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    return ctx.require("writing")(ctx.scope["bookId"]).draft_chapter(
        chapter_number=int(args["chapterNumber"]),
        outline=args.get("outline") or "",
        target_words=int(args.get("targetWords") or 3000),
        style_profile=args.get("styleProfile"),
        extra_instructions=args.get("instructions") or "",
        scene=args.get("scene") or "draft",
    )


def _commit_chapter(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    return _book(ctx).commit(
        args["chapterId"], expected_version_id=args.get("expectedVersionId"),
        draft_epoch=int(args.get("draftEpoch") or 0), text=args.get("text"),
        op_id=args.get("opId") or ctx.op_id, author="agent", status="draft",
    )


def _memory_search(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    facts = ctx.require("facts")(ctx.scope["bookId"])
    return facts.for_chapter(int(args["chapterNumber"]), query=args.get("query"), limit=int(args.get("limit") or 40))


def _memory_add(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    facts = ctx.require("facts")(ctx.scope["bookId"])
    authority = args.get("authority") or "extracted"
    if authority != "extracted":
        raise Invalid("the model may only add extracted facts; confirmation requires the author channel")
    return facts.add(subject=args["subject"], predicate=args["predicate"], value=args["value"],
                     source_version_id=args.get("sourceVersionId"), quote=args.get("quote") or "",
                     valid_from_chapter=args.get("validFromChapter"),
                     valid_to_chapter=args.get("validToChapter"),
                     authority=authority)


def _quality(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    store = _book(ctx)
    from cw_domain.quality.gates import QualityGate

    # The contract is server policy.  Model-supplied minChars/banned used to let
    # a model mark a one-character "pass" receipt for a full chapter.
    return QualityGate(store).review(args["versionId"])


def _jobs_create(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    jobs = ctx.require("jobs")
    spec = {
        "bookId": ctx.scope["bookId"],
        "kind": args.get("kind") or "daily_write",
        "schedule": args["schedule"],
        "tz": args.get("tz") or "Asia/Shanghai",
        "misfirePolicy": args.get("misfirePolicy") or "coalesce",
        "grants": args.get("grants") or [],
        "enabled": bool(args.get("enabled", True)),
    }
    if args.get("budgetGroup") is not None:
        spec["budgetGroup"] = args["budgetGroup"]
    return jobs.create(spec)


def _publish_prepare(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    store = _book(ctx)
    version_id = args["versionId"]
    version = store.version(version_id)
    return ctx.require("publication").create_intent(
        book_id=ctx.scope["bookId"], account_id=args["accountId"],
        remote_book_id=args["remoteBookId"], remote_chapter_slot=str(args["remoteChapterSlot"]),
        version_id=version_id, body_sha256=version["bodySha256"], policy_rev=int(args.get("policyRev") or 0),
        mode=args.get("mode") or "now", scheduled_utc=args.get("scheduledUtc"), op_id=args.get("opId") or "",
        # Never trust an author flag from the model.  A warn/needs-review
        # version must go through the author channel, not a tool argument.
        author_approved=False,
    )


def _publish_submit(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    service = ctx.require("publication")
    intent = service.intent(args["intentId"])
    if not ctx.scope.get("bookId") or intent["bookId"] != ctx.scope["bookId"]:
        raise Forbidden("publication intent belongs to another book")
    return service.submit(args["intentId"])


def _publish_reconcile(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    service = ctx.require("publication")
    intent = service.intent(args["intentId"])
    if not ctx.scope.get("bookId") or intent["bookId"] != ctx.scope["bookId"]:
        raise Forbidden("publication intent belongs to another book")
    return service.reconcile(args["intentId"],
                             platform_absent_proof=bool(args.get("platformAbsentProof", False)))


def _brief(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    return ctx.require("readers").create_brief(book_id=ctx.scope["bookId"], window_start=args["windowStart"],
                                               window_end=args["windowEnd"],
                                               policy_rev=int(args.get("policyRev") or 1))


def _spec(tool_id: str, risk: int, effect: str, description: str, schema: Dict[str, Any],
          idempotency: str = "pure", scope=("bookId", "rootIds")) -> ToolSpec:
    return ToolSpec(id=tool_id, version="1.0.0", risk=risk, effect=effect, idempotency=idempotency,
                    timeout_ms=120000, scope_fields=scope, description=description, input_schema=schema)


def register_book_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(_spec("book.list_chapters", 0, "read", "列出章节",
                                 {"type": "object"}), _list_chapters))
    registry.register(Tool(_spec("chapter.create", 1, "write_local", "新建章节（可同时写入初稿）",
                                 {"type": "object", "properties": {"number": {"type": "integer"},
                                                                    "title": {"type": "string"},
                                                                    "text": {"type": "string"}},
                                  "required": ["number"]}, idempotency="operation_key"), _create_chapter))
    registry.register(Tool(_spec("chapter.read", 0, "read", "读取章节正文",
                                 {"type": "object", "properties": {"chapterId": {"type": "string"},
                                                                    "number": {"type": "integer"}}}), _read_chapter))
    registry.register(Tool(_spec("outline.read", 0, "read", "读取大纲", {"type": "object"}), _outline))
    registry.register(Tool(_spec("outline.commit", 1, "write_local", "写入大纲",
                                 {"type": "object", "properties": {"path": {"type": "string"},
                                                                    "content": {"type": "string"},
                                                                    "expectedRevision": {"type": "integer"},
                                                                    "opId": {"type": "string"}},
                                  "required": ["content", "expectedRevision"]}, idempotency="operation_key"), _commit_outline))
    registry.register(Tool(_spec("chapter.draft", 2, "model_call", "按大纲与事实起草一章",
                                 {"type": "object", "properties": {"chapterNumber": {"type": "integer"},
                                                                    "outline": {"type": "string"},
                                                                    "targetWords": {"type": "integer"},
                                                                    "styleProfile": {"type": "object"},
                                                                    "instructions": {"type": "string"},
                                                                    "scene": {"type": "string"}},
                                  "required": ["chapterNumber"]}), _draft))
    registry.register(Tool(_spec("chapter.commit", 1, "write_local", "提交章节新版本",
                                 {"type": "object", "properties": {"chapterId": {"type": "string"},
                                                                    "expectedVersionId": {"type": "string"},
                                                                    "draftEpoch": {"type": "integer"},
                                                                    "text": {"type": "string"},
                                                                    "opId": {"type": "string"}},
                                  "required": ["chapterId", "text"]},
                                 idempotency="operation_key"), _commit_chapter))
    registry.register(Tool(_spec("memory.search", 0, "read", "检索本书事实",
                                 {"type": "object", "properties": {"chapterNumber": {"type": "integer"},
                                                                    "query": {"type": "string"},
                                                                    "limit": {"type": "integer"}},
                                  "required": ["chapterNumber"]}), _memory_search))
    registry.register(Tool(_spec("memory.add", 1, "write_local", "记录候选事实",
                                 {"type": "object", "properties": {"subject": {"type": "string"},
                                                                    "predicate": {"type": "string"},
                                                                    "value": {"type": "string"},
                                                                    "sourceVersionId": {"type": "string"},
                                                                    "quote": {"type": "string"},
                                                                    "validFromChapter": {"type": "integer"},
                                                                    "validToChapter": {"type": "integer"}},
                                  "required": ["subject", "predicate", "value"]}, idempotency="operation_key"),
                            _memory_add))
    registry.register(Tool(_spec("quality.check", 1, "write_local", "质量检查并记录回执",
                                 {"type": "object", "properties": {"versionId": {"type": "string"}},
                                  "required": ["versionId"]}, idempotency="operation_key"), _quality))
    registry.register(Tool(_spec("jobs.create", 1, "write_local", "创建日更任务",
                                 {"type": "object", "properties": {"schedule": {"type": "object"},
                                                                    "kind": {"type": "string"},
                                                                    "tz": {"type": "string"},
                                                                    "misfirePolicy": {"type": "string"},
                                                                    "grants": {"type": "array"},
                                                                    "budgetGroup": {"type": "string"},
                                                                    "enabled": {"type": "boolean"}},
                                  "required": ["schedule"]}, idempotency="operation_key"), _jobs_create))
    registry.register(Tool(_spec("publish.prepare", 2, "platform_write", "创建发布意图",
                                 {"type": "object", "properties": {"versionId": {"type": "string"},
                                                                    "accountId": {"type": "string"},
                                                                    "remoteBookId": {"type": "string"},
                                                                    "remoteChapterSlot": {"type": "string"},
                                                                    "mode": {"type": "string"},
                                                                    "scheduledUtc": {"type": "string"},
                                                                    "policyRev": {"type": "integer"},
                                                                    "opId": {"type": "string"}},
                                  "required": ["versionId", "accountId", "remoteBookId", "remoteChapterSlot"]},
                                 idempotency="operation_key", scope=("bookId", "accountId", "remoteBookId")),
                            _publish_prepare))
    registry.register(Tool(_spec("publish.submit", 2, "platform_write", "提交发布（结果未知必须先对账）",
                                 {"type": "object", "properties": {"intentId": {"type": "string"}},
                                  "required": ["intentId"]}, idempotency="reconcile_required",
                                 scope=("bookId", "accountId", "remoteBookId")), _publish_submit))
    registry.register(Tool(_spec("publish.reconcile", 1, "write_local", "核验发布结果（会更新意图状态）",
                                 {"type": "object", "properties": {"intentId": {"type": "string"},
                                                                    "platformAbsentProof": {"type": "boolean"}},
                                  "required": ["intentId"]}), _publish_reconcile))
    registry.register(Tool(_spec("readers.brief", 1, "write_local", "生成评论简报并落库",
                                 {"type": "object", "properties": {"windowStart": {"type": "string"},
                                                                    "windowEnd": {"type": "string"},
                                                                    "policyRev": {"type": "integer"}},
                                  "required": ["windowStart", "windowEnd"]}), _brief))
