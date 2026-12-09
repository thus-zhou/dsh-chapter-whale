from __future__ import annotations

from typing import Any, Dict

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid
from cw_core.policy.engine import ToolSpec
from cw_core.ports.model import Binding, ModelRequest
from cw_core.models.metered import MeteredModel


class LocalModelTester:
    def __init__(self, model, ledger) -> None:
        self.model = model
        self.ledger = ledger

    def test(self, provider_id: str, model_id: str, *, scene: str, cancel=None) -> Dict[str, Any]:
        binding = Binding(provider_id, model_id)
        available = any(
            item.get("providerId") == provider_id and item.get("modelId") == model_id
            for item in self.model.list_models() if isinstance(item, dict)
        )
        if not available:
            raise Invalid("requested provider/model is not available in this host")
        # Thinking models spend their output budget on reasoning first, so a
        # tiny budget comes back empty and reads as "model unavailable".  A
        # reply, reasoning, or reported usage all prove the model answered.
        request = ModelRequest(binding=binding, messages=[
            {"role": "system", "content": "Connectivity test. Reply with OK only."},
            {"role": "user", "content": "ping"},
        ], scene=scene, effort="low", max_output_tokens=1024)
        text = ""
        reasoned = False
        usage = None
        for event in MeteredModel(self.model, self.ledger).stream(request, cancel):
            if event.type == "error":
                raise CapabilityUnavailable(event.error or "model test failed")
            if event.type == "text_delta":
                text += event.text or ""
            elif event.type == "reasoning_delta":
                reasoned = reasoned or bool(event.text)
            elif event.type == "usage":
                usage = event.usage
        result = {"ok": True, "providerId": provider_id, "modelId": model_id,
                  "text": text, "usageKnown": usage is not None}
        if not text.strip():
            result["note"] = ("模型已连通并作出响应，只是这次测试没有返回可见文字"
                              "（思考模型常见），不代表模型不可用或模型名有误")
            result["reasoningSeen"] = reasoned
        return result


def _list(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    return {"models": ctx.require("model_catalog").list_models()}


def _test(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    tester = ctx.services.get("model_tester") or LocalModelTester(
        ctx.require("model_catalog"), ctx.require("usage_ledger"),
    )
    return tester.test(args["providerId"], args["modelId"], scene=args.get("scene", "connectivity_test"),
                       cancel=ctx.cancel)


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
    book_id = ctx.scope.get("bookId")
    if not book_id:
        raise Forbidden("cost.query requires a book-bound session")
    if args.get("bookId") and args["bookId"] != book_id:
        raise Forbidden("cost.query cannot read another book's ledger")
    report = ledger.costs(book_id=book_id, chapter_id=args.get("chapterId"),
                          from_utc=args.get("fromUtc"), to_utc=args.get("toUtc"),
                          group_by=args.get("groupBy") or "day", limit=int(args.get("limit") or 500),
                          cursor=args.get("cursor"))
    # Unmatched invoice lines belong to the author's workspace-level report.
    report.pop("pendingAttribution", None)
    return report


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
        id="price.upsert", version="1.0.0", risk=3, effect="change_config",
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
        id="config.propose", version="1.0.0", risk=3, effect="change_config",
        idempotency="operation_key", timeout_ms=15000, description="提出模型配置修改（返回 diff）",
        input_schema={"type": "object", "properties": {"diff": {"type": "object"},
                                                       "expectedRev": {"type": "integer"},
                                                       "opId": {"type": "string"}},
                      "required": ["diff"]}), _config))
