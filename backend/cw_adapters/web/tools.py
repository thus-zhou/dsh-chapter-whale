from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid
from cw_core.policy.engine import ToolSpec
from cw_core.timeutil import iso_utc

MAX_BYTES = 2 * 1024 * 1024
_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)


def _search(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    provider = ctx.services.get("search")
    if provider is None:
        raise CapabilityUnavailable("no search capability: host search is unavailable and no provider is configured")
    query = str(args.get("query") or "").strip()
    if not query:
        raise Invalid("query is required")
    limit = min(int(args.get("limit") or 5), 20)
    result = provider.search(query, limit)
    return {"query": query, "results": result["results"], "source": result.get("source", "provider"),
            "fetchedAt": iso_utc(ctx.clock.now())}


def _fetch(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    url = str(args.get("url") or "")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise Invalid("only public http(s) URLs are allowed")
    allowed = ctx.scope.get("domainIds")
    if allowed and parsed.netloc not in allowed:
        raise Forbidden("domain is outside the authorized scope", details={"domain": parsed.netloc})
    request = urllib.request.Request(url, headers={"User-Agent": "ChapterWhale/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=float(args.get("timeoutSeconds") or 15)) as response:
            raw = response.read(MAX_BYTES)
            final_url = response.geturl()
            status = response.status
    except urllib.error.URLError as exc:
        raise CapabilityUnavailable(f"fetch failed: {exc}") from exc
    final_host = urllib.parse.urlparse(final_url).netloc
    if final_host != parsed.netloc and (allowed and final_host not in allowed):
        raise Forbidden("redirect left the authorized domain", details={"finalUrl": final_url})
    text = raw.decode("utf-8", "replace")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    title = html.unescape(title_match.group(1)).strip() if title_match else ""
    body = _TAG.sub(" ", _SCRIPT.sub(" ", text))
    body = html.unescape(re.sub(r"\s+", " ", body)).strip()
    return {"url": final_url, "status": status, "title": title, "text": body[:20000],
            "truncated": len(body) > 20000, "fetchedAt": iso_utc(ctx.clock.now())}


def register_web_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(ToolSpec(
        id="web.search", version="1.0.0", risk=2, effect="transmit", idempotency="pure", timeout_ms=30000,
        scope_fields=(), description="联网搜索；优先使用宿主搜索能力",
        input_schema={"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                      "required": ["query"]},
    ), _search))
    registry.register(Tool(ToolSpec(
        id="web.fetch", version="1.0.0", risk=2, effect="transmit", idempotency="pure", timeout_ms=30000,
        scope_fields=("domainIds",), description="读取公开网页正文",
        input_schema={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
    ), _fetch))
