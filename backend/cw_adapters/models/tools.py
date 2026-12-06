from __future__ import annotations

from typing import Any, Dict

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Invalid
from cw_core.policy.engine import ToolSpec


def _list(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    return {"models": ctx.require("model_catalog").list_models()}


def _test(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    tester = ctx.require("model_tester")
    return tester.test(args["providerId"], args["modelId"], scene=args.get("scene", "connectivity_test"))


def _price(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    book = ctx.require("price_book")
    rate = {
        "currency": args.get("currency", "CNY"),
        "input": args.get("input"),
        "output": args.get("output"),
        "cacheRead": args.get("cacheRead"),
        "cacheWrite": args.get("cacheWrite"),
        "reasoning": args.get("reasoning"),
        "inheritInputFor": args.get("inheritInputFor") or [],
        "fxId": args.get("fxId"),
    }
    saved = book.upsert(args["providerId"], args["modelId"], expected_rev=int(args.get("expectedRev") or 0),
                        rate=rate, op_id=args.get("opId", ""))
    return saved


def _costs(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    ledger = ctx.require("usage_ledger")
    return ledger.costs(book_id=args.get("bookId"), chapter_id=args.get("chapterId"),
                        from_utc=args.get("fromUtc"), to_utc=args.get("toUtc"),
                        group_by=args.get("groupBy") or "day", limit=int(args.get("limit") or 500),
                        cursor=args.get("cursor"))


def _config(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    service = ctx.require("config_service")
    return service.propose(diff=args["diff"], expected_rev=int(args.get("expectedRev") or 0),
                           op_id=args.get("opId", ""))


def register_model_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(ToolSpec(
        id="model.list", version="1.0.0", risk=0, effect="read", idempotency="pure", timeout_ms=10000,
        description="列出可用模型", input_schema={"type": "object"}), _list))
    registry.register(Tool(ToolSpec(
        id="model.test", version="1.0.0", risk=2, effect="model_call", idempotency="pure", timeout_ms=60000,
        scope_fields=("providerIds",), description="用短请求测试模型连接（计入账本）",
        input_schema={"type": "object", "properties": {"providerId": {"type": "string"},
                                                       "modelId": {"type": "string"},
                                                       "scene": {"type": "string"}},
                      "required": ["providerId", "modelId"]}), _test))
    registry.register(Tool(ToolSpec(
        id="price.upsert", version="1.0.0", risk=1, effect="change_config",
        idempotency="operation_key", timeout_ms=15000, scope_fields=("providerIds",),
        description="新增或更新模型单价",
        input_schema={"type": "object", "properties": {"providerId": {"type": "string"},
                                                       "modelId": {"type": "string"},
                                                       "expectedRev": {"type": "integer"},
                                                       "currency": {"type": "string"},
                                                       "input": {"type": "string"}, "output": {"type": "string"},
                                                       "cacheRead": {"type": "string"},
                                                       "cacheWrite": {"type": "string"},
                                                       "reasoning": {"type": "string"},
                                                       "inheritInputFor": {"type": "array", "items": {"type": "string"}},
                                                       "fxId": {"type": "string"},
                                                       "opId": {"type": "string"}},
                      "required": ["providerId", "modelId", "input", "output"]}), _price))
    registry.register(Tool(ToolSpec(
        id="cost.query", version="1.0.0", risk=0, effect="read", idempotency="pure", timeout_ms=15000,
        description="查看费用汇总",
        input_schema={"type": "object", "properties": {"bookId": {"type": "string"},
                                                       "chapterId": {"type": "string"},
                                                       "fromUtc": {"type": "string"},
                                                       "toUtc": {"type": "string"},
                                                       "groupBy": {"type": "string"},
                                                       "limit": {"type": "integer"},
                                                       "cursor": {"type": "string"}}}), _costs))
    registry.register(Tool(ToolSpec(
        id="config.propose", version="1.0.0", risk=1, effect="change_config",
        idempotency="operation_key", timeout_ms=15000, description="提出模型配置修改（返回 diff）",
        input_schema={"type": "object", "properties": {"diff": {"type": "object"},
                                                       "expectedRev": {"type": "integer"},
                                                       "opId": {"type": "string"}},
                      "required": ["diff"]}), _config))
