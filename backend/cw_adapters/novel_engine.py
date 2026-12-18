"""Novel-engine tools: let the conversational agent drive the proven writing engine.

The agent kernel (cw_core) is the "brain"; the existing manager service
(integration/, webnovel-writer/, fanqie_auto_publish/) is the "hands".  These
tools talk to that service over its loopback HTTP API instead of importing its
internals, so the same tool set keeps working when the engine later runs inside
a standalone desktop host.

Every tool takes the engine's project id explicitly (``projectId``) and works on
the author's real book library -- the same books the panel shows.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Optional

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Conflict, CwError, Invalid, NotFound
from cw_core.policy.engine import ToolSpec

# Tools the agent may run on its own (autopilot).  Anything with an external,
# irreversible effect (publishing to a platform, running host commands) still
# needs one explicit author approval per call.
AUTOPILOT_PREFIXES = ("novel.",)
AUTOPILOT_TOOLS = frozenset({
    "web.search", "web.fetch", "fs.list", "fs.read", "fs.stat", "fs.mkdir", "fs.write", "fs.copy",
    "fs.move", "fs.trash", "doc.import", "doc.export", "model.list", "model.test", "cost.query",
})
# Kernel tools that operate on the kernel's own, separate book store.  In engine
# mode they would show the model a second, empty library, so they are hidden.
KERNEL_BOOK_TOOLS = (
    "book.list_chapters", "chapter.create", "chapter.read", "chapter.draft", "chapter.commit",
    "outline.read", "outline.commit", "memory.search", "memory.add", "quality.check", "jobs.create",
    "publish.prepare", "publish.submit", "publish.reconcile", "readers.brief",
)
MAX_TEXT = 12000

# Built-in providers: the author only pastes an API key.  Model lists are read
# from each provider's /models endpoint after the key is saved, so the presets
# never go stale when a vendor renames its models.
PROVIDER_PRESETS = (
    {"presetId": "deepseek", "name": "DeepSeek", "baseUrl": "https://api.deepseek.com/v1",
     "keyUrl": "https://platform.deepseek.com/api_keys",
     # Official ids as of 2026-12 (api-docs.deepseek.com); used only when the
     # live /models call fails, so the picker is never empty after a key.
     "fallbackModels": ["deepseek-flash", "deepseek-v4-pro"],
     # Official list prices (api-docs.deepseek.com/quick_start/pricing,
     # 2026-12), per 1M tokens, peak rate so spend caps stay conservative.
     # Without a price every call counts as an unknown ¥1 against the daily
     # cap, which stopped a ¥2 cap after two calls in the real-machine test.
     # Applied only where the author has not set a price; editable later.
     "pricing": {
         "deepseek-flash": {"input": "0.30", "cached": "0.006", "output": "1.20", "currency": "USD", "usd_to_cny": "7.2"},
         "deepseek-v4-flash": {"input": "0.30", "cached": "0.006", "output": "1.20", "currency": "USD", "usd_to_cny": "7.2"},
         "deepseek-v4-pro": {"input": "1.32", "cached": "0.044", "output": "3.96", "currency": "USD", "usd_to_cny": "7.2"},
     }},
    {"presetId": "moonshot", "name": "Kimi（月之暗面）", "baseUrl": "https://api.moonshot.cn/v1",
     "keyUrl": "https://platform.moonshot.cn/console/api-keys"},
    {"presetId": "zhipu", "name": "智谱 GLM", "baseUrl": "https://open.bigmodel.cn/api/paas/v4",
     "keyUrl": "https://open.bigmodel.cn/usercenter/apikeys"},
    {"presetId": "dashscope", "name": "通义千问（阿里云百炼）",
     "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "keyUrl": "https://bailian.console.aliyun.com/"},
    {"presetId": "ark", "name": "豆包（火山方舟）", "baseUrl": "https://ark.cn-beijing.volces.com/api/v3",
     "keyUrl": "https://console.volcengine.com/ark"},
    {"presetId": "minimax", "name": "MiniMax", "baseUrl": "https://api.minimax.io/v1",
     "keyUrl": "https://platform.minimaxi.com/"},
    {"presetId": "siliconflow", "name": "硅基流动", "baseUrl": "https://api.siliconflow.cn/v1",
     "keyUrl": "https://cloud.siliconflow.cn/account/ak"},
    {"presetId": "openrouter", "name": "OpenRouter", "baseUrl": "https://openrouter.ai/api/v1",
     "keyUrl": "https://openrouter.ai/keys"},
    {"presetId": "openai", "name": "OpenAI", "baseUrl": "https://api.openai.com/v1",
     "keyUrl": "https://platform.openai.com/api-keys"},
    {"presetId": "gemini", "name": "Google Gemini",
     "baseUrl": "https://generativelanguage.googleapis.com/v1beta/openai",
     "keyUrl": "https://aistudio.google.com/apikey"},
    # OpenCode Go's OpenAI-format endpoint, used with a pasted key.
    {"presetId": "opencode-go", "name": "OpenCode Go",
     "baseUrl": "https://opencode.ai/inference/go/openai/v1", "keyUrl": "https://opencode.ai/auth",
     "fallbackModels": ["deepseek-v4-pro", "kimi-k3", "glm-5.4", "qwen3.8-max", "minimax-m4"]},
)

def model_efforts(model_id: str, base_url: str = "") -> list:
    """Thinking levels this model really honours, in slider order ("auto" first).

    The level table lives with the engine's request builder
    (``integration.reasoning``), so a level offered here is exactly one that
    the provider call can express (DeepSeek low/high/max, Qwen token budgets,
    Doubao minimal..high, OpenAI none..xhigh ...).
    """
    try:
        from integration.reasoning import levels_for
    except ImportError:  # kernel used without the writing engine
        return ["auto"]
    return levels_for(model_id, base_url)


EFFORT_ORDER = ["auto", "off", "minimal", "low", "medium", "high", "xhigh", "max"]
# GPT-style scale shown for every thinking model, whatever its native levels.
EFFORT_SCALE = ["minimal", "low", "medium", "high", "xhigh", "max"]


def effort_map(efforts: list) -> dict:
    """Each scale step -> the level the provider really receives (e.g. DeepSeek medium -> high)."""
    if not [level for level in efforts if level not in ("auto", "off")]:
        return {}
    return {level: closest_effort(level, efforts) for level in ["off", *EFFORT_SCALE]
            if level != "off" or "off" in efforts}


# The writing workflow is its own setting, separate from thinking effort
# (effort only sets the model's native thinking): scene outlines before
# drafting (0–3 rounds) and review/revise passes after it (0–3).
WORKFLOWS = {
    "direct": {"scenes": 0, "max_revisions": 0, "label": "直写", "summary": "不列细纲、不审稿，最快最省"},
    "light": {"scenes": 0, "max_revisions": 1, "label": "轻量", "summary": "直接写，审稿一轮"},
    "standard": {"scenes": 1, "max_revisions": 1, "label": "标准", "summary": "先列细纲再写，审稿一轮"},
    "full": {"scenes": 2, "max_revisions": 2, "label": "完整", "summary": "分场景细纲，两轮审改，最稳"},
}
WORKFLOW_ORDER = ("auto", "direct", "light", "standard", "full")


def resolve_workflow(setting: str, count: int = 1) -> str:
    """"auto" is always the standard workflow.

    Up to 0.8.5 a batch of five or more chapters silently dropped to "light"
    (no scene outline), so the chapters written unattended got the least care.
    The cost of a batch is reported up front instead (see write_chapters).
    """
    if setting in WORKFLOWS:
        return setting
    return "standard"


def estimate_batch_cost(report: Any, count: int, recent: int = 10) -> Optional[Dict[str, Any]]:
    """Average cost of this book's recent chapters times ``count``; None without history."""
    if not isinstance(report, dict):
        return None
    rows = []
    for row in report.get("chapters") or []:
        key = row.get("key") if isinstance(row, dict) else None
        chapter = key[1] if isinstance(key, (list, tuple)) and len(key) == 2 else None
        try:
            cost = float(row.get("cost_cny") or 0)
        except (TypeError, ValueError):
            continue
        if isinstance(chapter, int) and chapter > 0 and cost > 0:
            rows.append((chapter, cost))
    if not rows:
        return None
    rows = sorted(rows)[-recent:]
    per = sum(cost for _, cost in rows) / len(rows)
    return {"perChapterCny": round(per, 2), "totalCny": round(per * count, 2), "basisChapters": len(rows)}


def workflow_options() -> list:
    return [{"id": "auto", "label": "自动", "summary": "一律走标准流程；批量写之前先报预计花费"},
            *({"id": key, "label": value["label"], "summary": value["summary"]} for key, value in WORKFLOWS.items())]


def effort_options() -> list:
    try:
        from integration.reasoning import HINTS, LABELS
    except ImportError:
        HINTS, LABELS = {}, {}
    return [{"id": level, "label": LABELS.get(level, level), "hint": HINTS.get(level, "")}
            for level in EFFORT_ORDER]


def closest_effort(effort: str, efforts: list) -> str:
    """The level actually used when a saved level is not offered by the chosen model."""
    effort = effort if effort in EFFORT_ORDER else "auto"
    try:
        from integration.reasoning import nearest
    except ImportError:
        return effort if effort in efforts else "auto"
    return nearest(effort, [level for level in efforts if level != "auto"])


# Writing-engine roles A–E presented as sub-agents the chief editor dispatches.
SUB_AGENTS = [
    {"role": "A", "id": "planner", "label": "规划", "description": "写大纲、拆分章节、安排伏笔"},
    {"role": "B", "id": "writer", "label": "执笔", "description": "按大纲写出章节初稿"},
    {"role": "C", "id": "polisher", "label": "润色", "description": "打磨文字、统一文风",
     "option": {"key": "polishMode", "field": "polish_mode", "label": "润色范围",
                "choices": [{"id": "key", "label": "只润色关键章"}, {"id": "all", "label": "每章都润色"},
                            {"id": "none", "label": "不润色"}]}},
    {"role": "D", "id": "reviewer", "label": "审稿", "description": "检查连贯性、人设和质量",
     "option": {"key": "reviewPolicy", "field": "review_policy", "label": "审稿意见",
                "choices": [{"id": "strict", "label": "必须改到通过"},
                            {"id": "e_decides", "label": "交给统筹判断"}]}},
    {"role": "E", "id": "arbiter", "label": "统筹", "description": "决定返修还是放行，扩写你的创作要求"},
]
SUB_AGENT_BY_ID = {item["id"]: item for item in SUB_AGENTS}
HIDDEN_PROTOCOLS = ("free_pool", "ofm_standalone")


FINISHED = {"success", "failed", "cancelled", "interrupted", "completed"}


def autopilot_allows(spec: ToolSpec) -> bool:
    if spec.risk >= 3:
        return False
    return spec.id.startswith(AUTOPILOT_PREFIXES) or spec.id in AUTOPILOT_TOOLS


class EngineError(CwError):
    code = "engine_error"
    status = 502


class EngineClient:
    """Tiny JSON client for the manager's loopback API."""

    def __init__(self, base_url: str, *, timeout: float = 60.0,
                 opener: Optional[Callable[..., Any]] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen

    def request(self, method: str, path: str, body: Any = None, *, query: Optional[Dict[str, Any]] = None) -> Any:
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        headers = {"accept": "application/json"}
        data = None
        if method not in ("GET", "HEAD"):
            headers["content-type"] = "application/json"
            headers["x-novel-helper"] = "1"
            data = json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self._open(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = _error_detail(exc.read())
            if exc.code == 404:
                raise NotFound(detail or "not found") from None
            if exc.code == 409:
                raise Conflict(detail or "conflict") from None
            if exc.code in (400, 422):
                raise Invalid(detail or "invalid request") from None
            raise EngineError(f"写作引擎返回 {exc.code}：{detail}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise CapabilityUnavailable(f"写作引擎暂不可用：{exc}") from None
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            return {"text": raw.decode("utf-8", "replace")}

    def get(self, path: str, **query: Any) -> Any:
        return self.request("GET", path, query=query or None)

    def post(self, path: str, body: Any = None) -> Any:
        return self.request("POST", path, body)

    def put(self, path: str, body: Any = None) -> Any:
        return self.request("PUT", path, body)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)


def _error_detail(raw: bytes) -> str:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return raw[:300].decode("utf-8", "replace")
    if isinstance(payload, dict):
        detail = payload.get("detail") or payload.get("message") or payload.get("code") or ""
        if isinstance(detail, list):  # pydantic validation errors
            detail = "；".join(str(item.get("msg") or item) for item in detail if item)
        return str(detail)
    return str(payload)[:300]


def _pid(args: Dict[str, Any]) -> str:
    value = str(args.get("projectId") or "").strip()
    if not value or not all(ch.isalnum() or ch in "-_" for ch in value):
        raise Invalid("projectId 必填：先调用 novel__list_books 找到作品 ID")
    return urllib.parse.quote(value, safe="")


def _clip(text: Any, limit: int = MAX_TEXT) -> str:
    value = str(text or "")
    if len(value) <= limit:
        return value
    return value[:limit] + f"\n…[已截断，共 {len(value)} 字]"


def _summary_op(op: Dict[str, Any]) -> Dict[str, Any]:
    keep = ("id", "kind", "status", "error", "progress", "created_at", "finished_at", "result", "chapter")
    out = {key: op.get(key) for key in keep if op.get(key) not in (None, "", {})}
    tail = str(op.get("log_tail") or "").strip()
    if tail:
        out["logTail"] = tail[-1500:]
    return out


class NovelEngineTools:
    def __init__(self, client: EngineClient, *, poll_seconds: float = 2.0,
                 sleep: Callable[[float], None] = time.sleep, monotonic: Callable[[], float] = time.monotonic) -> None:
        self.client = client
        self.poll_seconds = poll_seconds
        self._sleep = sleep
        self._now = monotonic

    # -- helpers ---------------------------------------------------------
    def _wait(self, op: Dict[str, Any], ctx: ToolContext, wait_seconds: float) -> Dict[str, Any]:
        """Wait for an engine operation; return early (still running) at the budget."""
        if not isinstance(op, dict) or not op.get("id"):
            return {"operation": op}
        deadline = self._now() + max(0.0, wait_seconds)
        current = op
        while str(current.get("status")) not in FINISHED and self._now() < deadline:
            cancel = getattr(ctx, "cancel", None)
            if cancel is not None and getattr(cancel, "cancelled", False):
                break
            self._sleep(self.poll_seconds)
            current = self.client.get(f"/api/operations/{urllib.parse.quote(str(op['id']), safe='')}")
        result = {"operation": _summary_op(current)}
        status = str(current.get("status"))
        if status not in FINISHED:
            result["note"] = ("任务仍在后台运行，可稍后用 novel__operation_status 查询；"
                              "不要重复提交同一任务。")
        elif status != "success":
            result["note"] = "任务没有成功，请根据 error/logTail 判断原因，修正后再试，不要原样重试。"
        return result

    def _dispatch(self, op: Dict[str, Any], ctx: ToolContext, args: Dict[str, Any], label: str) -> Dict[str, Any]:
        """Hand work to a background sub-task; wait only when asked to."""
        if args.get("wait"):
            return self._wait(op, ctx, float(args.get("waitSeconds") or 1500))
        out = {"task": _summary_op(op) if isinstance(op, dict) else op, "label": label,
               "note": "已派给后台子任务执行，进度会显示在任务面板。后续步骤依赖它的结果时，"
                       "用 novel__operation_status 加 waitSeconds 等它完成。"}
        return out

    # -- model providers (author settings, not model tools) ---------------
    def providers_status(self) -> list:
        listing = self.client.get("/api/ai/providers") or {}
        existing = {str(p.get("base_url") or "").rstrip("/"): p for p in listing.get("providers") or []
                    if p.get("protocol") not in ("chatgpt_plan",) + HIDDEN_PROTOCOLS}
        out = []
        for preset in PROVIDER_PRESETS:
            found = existing.get(preset["baseUrl"].rstrip("/"))
            out.append({**preset, "configured": bool(found and found.get("has_key")),
                        "providerId": found.get("id") if found else None,
                        "modelCount": len((found or {}).get("models") or [])})
        return out

    def configure_provider(self, preset_id: str, api_key: str) -> Dict[str, Any]:
        preset = next((p for p in PROVIDER_PRESETS if p["presetId"] == preset_id), None)
        if preset is None:
            raise Invalid(f"unknown provider preset {preset_id}")
        key = str(api_key or "").strip()
        if len(key) < 8 or len(key) > 4096 or any(ch.isspace() for ch in key):
            raise Invalid("API Key 格式不正确")
        current = next((p for p in self.providers_status() if p["presetId"] == preset_id), {})
        body = {"name": preset["name"], "base_url": preset["baseUrl"], "api_key": key,
                "protocol": "openai_compatible"}
        if current.get("providerId"):
            provider_id = current["providerId"]
            self.client.put(f"/api/ai/providers/{urllib.parse.quote(provider_id, safe='')}", body)
        else:
            provider_id = (self.client.post("/api/ai/providers", body) or {}).get("id")
        if not provider_id:
            raise EngineError("保存厂商失败")
        self._apply_preset_pricing(provider_id, preset)
        try:
            models = self.client.post(f"/api/ai/providers/{urllib.parse.quote(provider_id, safe='')}/models", {})
        except CwError as exc:
            fallback = list(preset.get("fallbackModels") or [])
            if fallback:
                try:
                    self.client.put(f"/api/ai/providers/{urllib.parse.quote(provider_id, safe='')}",
                                    {"models": fallback})
                except CwError:
                    fallback = []
            adopted = self._adopt_as_default(provider_id, fallback)
            return {"providerId": provider_id, "models": fallback, "adoptedAsDefault": adopted,
                    "warning": f"已保存，但在线读取模型列表失败：{exc.message}"}
        found = (models or {}).get("models") or []
        return {"providerId": provider_id, "models": found,
                "adoptedAsDefault": self._adopt_as_default(provider_id, found)}

    def _apply_preset_pricing(self, provider_id: str, preset: Dict[str, Any]) -> None:
        """Fill in the vendor's list prices for models the author has not priced."""
        known = preset.get("pricing") or {}
        if not known:
            return
        try:
            listing = self.client.get("/api/ai/providers") or {}
            provider = next((p for p in listing.get("providers") or [] if p.get("id") == provider_id), {})
            current = dict(provider.get("pricing") or {})
            missing = {model: dict(price) for model, price in known.items() if model not in current}
            if missing:
                self.client.put(f"/api/ai/providers/{urllib.parse.quote(provider_id, safe='')}",
                                {"pricing": {**current, **missing}})
        except CwError:
            pass  # unpriced calls still work; they just count conservatively

    def _adopt_as_default(self, provider_id: str, models: list) -> bool:
        """Make a newly keyed vendor the writing engine's default when the
        current default cannot work (no key, e.g. the placeholder "现有接口 1"
        a fresh install migrates to).  Otherwise the agent could talk but every
        writing task failed with "请先配置 AI 模型"."""
        ids = [str(m.get("id") if isinstance(m, dict) else m) for m in models or []]
        ids = [i for i in ids if i and i != "None"]
        if not ids:
            return False
        try:
            listing = self.client.get("/api/ai/providers") or {}
        except CwError:
            return False
        current = listing.get("default_binding") or {}
        pool = {p.get("id"): p for p in listing.get("providers") or []}
        active = pool.get(current.get("provider_id"))
        usable = bool(active and active.get("has_key") and active.get("enabled", True) and current.get("model_id"))
        if usable or (active and active.get("protocol") in ("dsh_local", "dsh_channel", "chatgpt_plan")):
            return False
        try:
            self.client.put("/api/ai/bindings", {"default_binding": {"provider_id": provider_id, "model_id": ids[0],
                                                                      "fallbacks": []}})
        except CwError:
            return False
        return True

    # -- subscription sign-ins ---------------------------------------------
    SIGN_INS = ("chatgpt", "openrouter")

    def subscriptions(self) -> list:
        """Browser sign-ins shown next to the API-key vendors."""
        try:
            chatgpt = self.client.get("/api/ai/chatgpt") or {}
        except CwError:
            chatgpt = {}
        try:
            openrouter = self.client.get("/api/ai/openrouter") or {}
        except CwError:
            openrouter = {}
        return [
            {"id": "chatgpt", "name": "ChatGPT", "method": "oauth", "available": True,
             "signedIn": bool(chatgpt.get("signedIn")), "planUsage": bool(chatgpt.get("planUsage")),
             "account": chatgpt.get("email") or chatgpt.get("name"), "providerId": chatgpt.get("providerId"),
             "note": "用 ChatGPT Plus / Pro 套餐额度，不另外花钱；需在浏览器里登录并允许"},
            {"id": "openrouter", "name": "OpenRouter", "method": "oauth", "available": True,
             "signedIn": bool(openrouter.get("signedIn")), "providerId": openrouter.get("providerId"),
             "note": "在浏览器里登录 OpenRouter 并允许，自动拿到你自己的 Key；可在授权页设花费上限，按 OpenRouter 账户余额计费"},
        ]

    def _sign_in(self, sub: str) -> str:
        if sub not in self.SIGN_INS:
            raise Invalid(f"unknown sign-in {sub}")
        return sub

    def subscription_login_start(self, sub: str) -> Dict[str, Any]:
        return self.client.post(f"/api/ai/{self._sign_in(sub)}/login", {}) or {}

    def subscription_login_poll(self, sub: str, login_id: str) -> Dict[str, Any]:
        return self.client.get(f"/api/ai/{self._sign_in(sub)}/login/{urllib.parse.quote(str(login_id), safe='')}") or {}

    def subscription_logout(self, sub: str) -> Dict[str, Any]:
        return self.client.delete(f"/api/ai/{self._sign_in(sub)}") or {}

    def chatgpt_login_start(self) -> Dict[str, Any]:
        return self.subscription_login_start("chatgpt")

    def chatgpt_login_poll(self, login_id: str) -> Dict[str, Any]:
        return self.subscription_login_poll("chatgpt", login_id)

    def chatgpt_logout(self) -> Dict[str, Any]:
        return self.subscription_logout("chatgpt")

    def adopt_signed_in(self, provider_id: str) -> bool:
        """After a sign-in, make that vendor the default if the current one cannot work."""
        try:
            listing = self.client.get("/api/ai/providers") or {}
        except CwError:
            return False
        provider = next((p for p in listing.get("providers") or [] if p.get("id") == provider_id), None)
        return self._adopt_as_default(provider_id, (provider or {}).get("models") or [])

    # -- spend cap -----------------------------------------------------------
    def daily_budget(self) -> Optional[str]:
        listing = self.client.get("/api/ai/providers") or {}
        limits = ((listing.get("resource_policy") or {}).get("limits") or {})
        return limits.get("daily_cost_cny")

    def set_daily_budget(self, value: Optional[str]) -> Optional[str]:
        self.client.put("/api/ai/limits", {"daily_cost_cny": value})
        return self.daily_budget()

    # -- sub-agents (writing-engine roles A–E) ----------------------------
    def _model_catalog(self, listing: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for provider in listing.get("providers") or []:
            if not isinstance(provider, dict) or provider.get("protocol") in HIDDEN_PROTOCOLS:
                continue
            out[str(provider.get("id"))] = provider
        return out

    def sub_agents(self) -> Dict[str, Any]:
        """Each engine role with its model, thinking level and role option.

        ``mode`` is ``inherit`` when the role follows the engine default
        (the model behind "跟随 DSH"), otherwise ``custom``.  ``effectiveEffort``
        is the level the provider call really uses for that model.
        """
        listing = self.client.get("/api/ai/providers") or {}
        catalog = self._model_catalog(listing)
        default = listing.get("default_binding") or {}
        roles = listing.get("roles") or {}
        multi = listing.get("multi_model") is True
        default_provider = catalog.get(str(default.get("provider_id")), {})
        default_name = str(default.get("model_id") or "")
        agents = []
        for spec in SUB_AGENTS:
            own = roles.get(spec["role"]) or {}
            custom = multi and bool(own.get("provider_id")) and str(own.get("provider_id")) in catalog
            provider = catalog.get(str(own.get("provider_id"))) if custom else default_provider
            model_id = str(own.get("model_id") or "") if custom else default_name
            effort = str(own.get("reasoning_effort") or "auto") if multi else \
                str(default.get("reasoning_effort") or "auto")
            efforts = model_efforts(model_id, str((provider or {}).get("base_url") or ""))
            item = {key: value for key, value in spec.items() if key != "option"}
            item.update(mode="custom" if custom else "inherit",
                        providerId=str(own.get("provider_id")) if custom else None,
                        modelId=model_id if custom else None,
                        modelName=model_id, providerName=str((provider or {}).get("name") or ""),
                        effort=effort, efforts=efforts, effortMap=effort_map(efforts),
                        nativeEfforts=[level for level in efforts if level != "auto"],
                        effectiveEffort=closest_effort(effort, efforts))
            if spec.get("option"):
                option = spec["option"]
                item["option"] = {"key": option["key"], "label": option["label"],
                                  "choices": option["choices"],
                                  "value": listing.get(option["field"]) or option["choices"][0]["id"]}
            agents.append(item)
        return {"subAgents": agents}

    def update_sub_agent(self, agent_id: str, *, mode: Optional[str] = None,
                         provider_id: Optional[str] = None, model_id: Optional[str] = None,
                         effort: Optional[str] = None, option: Optional[str] = None) -> Dict[str, Any]:
        spec = SUB_AGENT_BY_ID.get(str(agent_id or ""))
        if spec is None:
            raise Invalid(f"unknown sub-agent {agent_id}")
        if effort is not None and effort not in EFFORT_ORDER:
            raise Invalid("思考强度必须为 auto、off、minimal、low、medium、high、xhigh 或 max")
        if mode not in (None, "inherit", "custom"):
            raise Invalid("mode must be inherit or custom")
        listing = self.client.get("/api/ai/providers") or {}
        catalog = self._model_catalog(listing)
        roles = listing.get("roles") or {}
        multi = listing.get("multi_model") is True
        # Turning role routing on must not change the other roles: until now
        # they all followed the default, so they keep following it.
        current = dict(roles.get(spec["role"]) or {}) if multi else {}
        binding: Dict[str, Any] = {}
        if mode == "custom" or (mode is None and (provider_id or model_id)):
            if not (provider_id and model_id):
                raise Invalid("providerId and modelId must be set together")
            provider = catalog.get(str(provider_id))
            if provider is None or provider.get("enabled") is False:
                raise Invalid(f"model provider {provider_id} is not available")
            binding = {"provider_id": str(provider_id), "model_id": str(model_id)}
        elif mode is None and current.get("provider_id"):
            binding = {"provider_id": current["provider_id"], "model_id": current.get("model_id")}
        level = effort if effort is not None else current.get("reasoning_effort")
        if level is not None:
            binding["reasoning_effort"] = level
        payload: Dict[str, Any] = {"roles": {spec["role"]: binding}}
        if not multi:
            payload["multi_model"] = True
            default_effort = (listing.get("default_binding") or {}).get("reasoning_effort")
            for other in SUB_AGENTS:
                if other["role"] != spec["role"] and default_effort:
                    payload["roles"][other["role"]] = {"reasoning_effort": default_effort}
        if option is not None:
            choice = spec.get("option")
            if not choice or option not in {c["id"] for c in choice["choices"]}:
                raise Invalid(f"invalid option for {agent_id}")
            payload[choice["field"]] = option
        self.client.put("/api/ai/bindings", payload)
        return self.sub_agents()

    def tasks(self, project_id: str = "", active: bool = False) -> Dict[str, Any]:
        query = {"limit": 30}
        if project_id:
            query["project_id"] = project_id
        if active:
            query["active"] = "true"
        rows = (self.client.get("/api/operations", **query) or {}).get("operations") or []
        return {"tasks": [task_view(row) for row in rows]}

    # -- library ---------------------------------------------------------
    def list_books(self, args, ctx):
        books = self.client.get("/api/projects")
        return {"books": [{key: item.get(key) for key in (
            "id", "title", "genre", "chapters", "words", "latest_chapter_id", "outline_count",
            "ready", "error")} for item in (books or [])]}

    def create_book(self, args, ctx):
        title = str(args.get("title") or "").strip()
        if not title:
            raise Invalid("title 必填")
        body = {"title": title, "genre": str(args.get("genre") or "玄幻"),
                "outline": str(args.get("outline") or ""), "premise": str(args.get("premise") or "")}
        return {"book": self.client.post("/api/projects/create", body)}

    def book_status(self, args, ctx):
        pid = _pid(args)
        books = {item.get("id"): item for item in (self.client.get("/api/projects") or [])}
        flow = self.client.get(f"/api/projects/{pid}/workflow")
        chapters = self.client.get(f"/api/projects/{pid}/chapters")
        rows = chapters.get("chapters") if isinstance(chapters, dict) else chapters
        rows = rows or []
        return {"book": books.get(urllib.parse.unquote(pid)), "workflow": flow,
                "chapterCount": len(rows),
                "recentChapters": [{key: row.get(key) for key in ("id", "title", "words", "status", "review")}
                                   for row in rows[-10:]]}

    def read_chapter(self, args, ctx):
        pid = _pid(args)
        number = int(args.get("chapter") or 0)
        if number <= 0:
            raise Invalid("chapter 必须是正整数")
        data = self.client.get(f"/api/projects/{pid}/chapters/{number}")
        text = data.get("content") if isinstance(data, dict) else ""
        offset = max(0, int(args.get("offset") or 0))
        out = {key: data.get(key) for key in ("title", "words", "status", "revision") if isinstance(data, dict)}
        out["text"] = _clip(str(text or "")[offset:])
        return out

    # -- chapter history (checkpoints / undo) ------------------------------
    def chapter_versions(self, args, ctx=None):
        pid = _pid(args)
        number = int(args.get("chapter") or 0)
        if number <= 0:
            raise Invalid("chapter 必须是正整数")
        data = self.client.get(f"/api/projects/{pid}/chapters/{number}/versions") or {}
        rows = []
        for row in data.get("versions") or []:
            rows.append({key: row.get(key) for key in (
                "version_id", "sha256", "seq", "created_at", "source", "label", "note", "title", "bytes",
                "words", "current")
                if key in row})
        # Rows are keyed by version_id, so name the current one the same way.
        return {"chapter": number, "current": data.get("current_version_id") or data.get("current_version_uid"),
                "versions": rows}

    def _version_text(self, pid: str, number: int, version: str) -> str:
        if not version or version == "current":
            data = self.client.get(f"/api/projects/{pid}/chapters/{number}") or {}
            return str(data.get("content") or "")
        data = self.client.get(f"/api/projects/{pid}/chapters/{number}/versions/{urllib.parse.quote(version, safe='')}") or {}
        return str(data.get("body") or "")

    def chapter_diff(self, args, ctx=None):
        """Line diff of a chapter between a saved version and another (default: now)."""
        import difflib

        pid = _pid(args)
        number = int(args.get("chapter") or 0)
        if number <= 0:
            raise Invalid("chapter 必须是正整数")
        base = str(args.get("from") or "").strip()
        if not base:
            raise Invalid("from 必填：要对比的历史版本")
        target = str(args.get("to") or "current").strip()
        old = self._version_text(pid, number, base).splitlines()
        new = self._version_text(pid, number, target).splitlines()
        lines = list(difflib.unified_diff(old, new, fromfile=base, tofile=target, lineterm="", n=1))
        added = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
        removed = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
        return {"chapter": number, "from": base, "to": target, "added": added, "removed": removed,
                "diff": _clip("\n".join(lines), 30000)}

    def restore_chapter(self, args, ctx=None):
        pid = _pid(args)
        number = int(args.get("chapter") or 0)
        version = str(args.get("versionId") or "").strip()
        if number <= 0 or not version:
            raise Invalid("chapter 和 versionId 必填")
        body = {"version_id": version, "restore_title": bool(args.get("restoreTitle", True))}
        op_id = getattr(ctx, "op_id", None)
        if op_id:
            body["op_id"] = "".join(ch for ch in op_id if ch.isalnum() or ch in "-_")[-64:]
        result = self.client.post(f"/api/projects/{pid}/chapters/{number}/restore", body) or {}
        return {"chapter": number, "restored": version, "result": result}

    # -- rewind (author action, not a model tool) -------------------------
    def changes_since(self, project_id: str, at: str) -> Dict[str, Any]:
        pid = _pid({"projectId": project_id})
        return self.client.get(f"/api/projects/{pid}/changes-since", at=at) or {}

    def trash_new_chapter(self, project_id: str, chapter: int, expected_sha256: str, op_id: str) -> Any:
        pid = _pid({"projectId": project_id})
        body = {"expected_content_sha256": expected_sha256,
                "op_id": "".join(ch for ch in op_id if ch.isalnum() or ch in "-_")[-64:]}
        return self.client.request("DELETE", f"/api/projects/{pid}/chapters/{int(chapter)}", body)

    def operation_active(self, op_id: str) -> bool:
        try:
            op = self.client.get(f"/api/operations/{urllib.parse.quote(str(op_id), safe='')}") or {}
        except Exception:  # noqa: BLE001 - an unknown operation is not running
            return False
        return str(op.get("status")) not in FINISHED

    def cancel_operation(self, op_id: str) -> None:
        try:
            self.client.post(f"/api/operations/{urllib.parse.quote(str(op_id), safe='')}/cancel", {})
        except Exception:  # noqa: BLE001 - best effort; the preview already warned
            pass

    def read_outline(self, args, ctx):
        data = self.client.get(f"/api/projects/{_pid(args)}/outline")
        return {"content": _clip(data.get("content"), 20000), "revision": data.get("revision"),
                "editable": data.get("editable"), "files": data.get("files")}

    def write_outline(self, args, ctx):
        pid = _pid(args)
        content = str(args.get("content") or "")
        if not content.strip():
            raise Invalid("content 不能为空")
        current = self.client.get(f"/api/projects/{pid}/outline")
        saved = self.client.put(f"/api/projects/{pid}/outline", {
            "content": content, "project_id": urllib.parse.unquote(pid), "revision": current.get("revision")})
        return {"saved": True, "revision": (saved or {}).get("revision")}

    def read_settings(self, args, ctx):
        return {"creative": self.client.get(f"/api/projects/{_pid(args)}/creative")}

    def write_settings(self, args, ctx):
        pid = _pid(args)
        updates = args.get("brief")
        if not isinstance(updates, dict) or not updates:
            raise Invalid("brief 必须是非空对象，例如 {\"premise\": \"…\", \"style\": \"…\"}")
        mapped: Dict[str, str] = {}
        unknown = []
        for key, value in updates.items():
            name = BRIEF_ALIASES.get(str(key).strip().casefold(), str(key).strip())
            if name not in BRIEF_FIELDS:
                unknown.append(str(key))
                continue
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            mapped[name] = (mapped[name] + "\n" + text) if mapped.get(name) else text
        if unknown:
            allowed = "；".join(f"{k}（{v}）" for k, v in BRIEF_FIELDS.items())
            raise Invalid(f"创作约定没有这些字段：{'、'.join(unknown)}。可用字段：{allowed}",
                          code="unknown_brief_fields")
        current = self.client.get(f"/api/projects/{pid}/creative")
        brief = dict(current.get("brief") or {})
        brief.update(mapped)
        saved = self.client.put(f"/api/projects/{pid}/creative",
                                {"brief": brief, "revision": int(current.get("revision") or 0)})
        return {"saved": True, "fields": sorted(mapped), "revision": (saved or {}).get("revision")}

    def abandon_batch(self, args, ctx):
        pid = _pid(args)
        batch = str(args.get("batchId") or "").strip()
        if not batch or not (batch == "all" or all(ch in "0123456789abcdef" for ch in batch) and len(batch) == 32):
            raise Invalid("batchId 必填：book_status 里 workflow.pending_batches 的 id，或 all")
        result = self.client.post(f"/api/projects/{pid}/batches/{batch}/abandon", {}) or {}
        return {"abandoned": result.get("abandoned", result), "note": "已写好的正文保留，下一次续写从下一章开始"}

    # -- long-running engine work ----------------------------------------
    def plan_chapters(self, args, ctx):
        count = min(30, max(1, int(args.get("count") or 5)))
        op = self.client.post(f"/api/projects/{_pid(args)}/plan", {"count": count})
        return self._dispatch(op, ctx, args, f"规划后续 {count} 章细纲")

    # The author's workflow preference; the application wires this in.
    workflow_setting = staticmethod(lambda: "auto")

    def write_chapters(self, args, ctx):
        count = min(30, max(1, int(args.get("count") or 1)))
        words = min(10000, max(500, int(args.get("wordCount") or 3500)))
        asked = str(args.get("workflow") or "").strip()
        try:
            preferred = str(self.workflow_setting() or "auto")
        except Exception:  # noqa: BLE001 - a broken preference falls back to auto
            preferred = "auto"
        workflow = resolve_workflow(asked if asked in WORKFLOWS else preferred, count)
        depth = WORKFLOWS[workflow]
        revisions = args.get("maxRevisions") if args.get("maxRevisions") is not None else depth["max_revisions"]
        scenes = args.get("scenes") if args.get("scenes") is not None else depth["scenes"]
        body = {"count": count, "word_count": words,
                "max_revisions": min(3, max(0, int(revisions))), "scenes": min(3, max(0, int(scenes)))}
        if ctx.op_id:
            key = "".join(ch for ch in ctx.op_id if ch.isalnum() or ch in "-_")[-64:]
            if len(key) >= 8:
                body["operation_key"] = key
        estimate = None
        if count >= 2:
            try:
                estimate = estimate_batch_cost(self.client.get(f"/api/costs?project_id={_pid(args)}"), count)
            except Exception:  # noqa: BLE001 - an estimate never blocks writing
                estimate = None
        op = self.client.post(f"/api/projects/{_pid(args)}/generate", body)
        out = self._dispatch(op, ctx, args, f"续写 {count} 章（每章约 {words} 字，{depth['label']}流程）")
        if count >= 2:
            out["costEstimate"] = estimate
            out["costNote"] = (f"预计花费约 ¥{estimate['totalCny']}（按本书最近 {estimate['basisChapters']} 章"
                               f"每章平均 ¥{estimate['perChapterCny']} 估算），请在回复里告诉作者。"
                               if estimate else "本书还没有可参考的花费记录，请告诉作者暂时无法预估花费。")
        return out

    def review_chapter(self, args, ctx):
        number = int(args.get("chapter") or 0)
        op = self.client.post(f"/api/projects/{_pid(args)}/chapters/{number}/review", {})
        return self._dispatch(op, ctx, args, f"审查第 {number} 章")

    def polish_chapter(self, args, ctx):
        number = int(args.get("chapter") or 0)
        op = self.client.post(f"/api/projects/{_pid(args)}/chapters/{number}/polish", {})
        return self._dispatch(op, ctx, args, f"润色第 {number} 章")

    def operation_status(self, args, ctx):
        op_id = str(args.get("operationId") or "").strip()
        if not op_id:
            raise Invalid("operationId 必填")
        op = self.client.get(f"/api/operations/{urllib.parse.quote(op_id, safe='')}")
        return self._wait(op, ctx, float(args.get("waitSeconds") or 0))

    # -- platform --------------------------------------------------------
    def list_accounts(self, args, ctx):
        return {"accounts": self.client.get("/api/accounts"), "jobs": self.client.get("/api/jobs")}

    def fanqie_login(self, args, ctx):
        name = str(args.get("account") or "default").strip()
        return {"login": self.client.post("/api/accounts/login", {"name": name}),
                "note": "已在电脑上打开番茄登录窗口，请作者扫码；扫码后再调用 novel__list_accounts 确认。"}

    def _publish_body(self, args) -> Dict[str, Any]:
        return {"project_id": urllib.parse.unquote(_pid(args)),
                "account": str(args.get("account") or "").strip(),
                "book": str(args.get("platformBook") or "").strip(),
                "count": min(50, max(1, int(args.get("count") or 1))), "ai_used": True}

    def publish_preview(self, args, ctx):
        return {"preview": self.client.post("/api/publish/preview", self._publish_body(args)),
                "note": "这是发布前预检，没有发出任何章节。"}

    def publish(self, args, ctx):
        body = self._publish_body(args)
        preview = self.client.post("/api/publish/preview", body)
        if isinstance(preview, dict) and preview.get("revision"):
            body["preview_revision"] = preview["revision"]
        op = self.client.post("/api/publish", body)
        return self._wait(op, ctx, float(args.get("waitSeconds") or 900))

    def _schedule(self, args, publication_mode: str):
        pid = _pid(args)
        books = {item.get("id"): item for item in (self.client.get("/api/projects") or [])}
        book = books.get(urllib.parse.unquote(pid))
        if not book:
            raise NotFound("作品不存在")
        times = args.get("dailyTimes") or [str(args.get("dailyTime") or "08:00")]
        body = {"name": str(args.get("name") or f"{book.get('title')} 日更"),
                "project": book.get("path"), "book": str(args.get("platformBook") or book.get("title")),
                "account": str(args.get("account") or ""), "daily_times": [str(t) for t in times][:8],
                "daily_time": str(times[0]), "timezone": str(args.get("timezone") or "Asia/Shanghai"),
                "chapters_per_run": min(50, max(1, int(args.get("chaptersPerRun") or 1))),
                "word_count": min(10000, max(500, int(args.get("wordCount") or 3500))),
                "publication_mode": publication_mode}
        return {"job": self.client.post("/api/jobs", body)}

    def schedule_daily(self, args, ctx):
        return self._schedule(args, "draft_only")

    def schedule_daily_publish(self, args, ctx):
        mode = str(args.get("publicationMode") or "publish_now")
        if mode not in ("publish_now", "platform_scheduled"):
            raise Invalid("publicationMode 只能是 publish_now 或 platform_scheduled")
        return self._schedule(args, mode)


TASK_LABELS = {"generate": "写章", "plan": "规划细纲", "review": "审查", "polish": "润色", "publish": "发布",
               "daily": "日更", "stage": "分段写作", "ai_test": "模型测试", "login": "番茄登录"}


def task_view(op: Dict[str, Any]) -> Dict[str, Any]:
    """Stable, UI-friendly shape of one engine operation (a sub-agent task)."""
    progress = op.get("progress") if isinstance(op.get("progress"), dict) else {}
    kind = str(op.get("kind") or "")
    return {"taskId": op.get("id"), "kind": kind, "label": TASK_LABELS.get(kind, kind),
            "projectId": op.get("project_id"), "book": op.get("book"),
            "status": op.get("status"), "percent": progress.get("percent"),
            "stage": progress.get("stage"), "stageLabel": progress.get("label"),
            "current": progress.get("current"), "total": progress.get("total"),
            "chapter": progress.get("chapter") or op.get("chapter"),
            "error": op.get("error") or None,
            "createdAt": op.get("created_at"), "finishedAt": op.get("finished_at")}


_DISPATCH = {"wait": {"type": "boolean", "description": "true 时等待完成再返回；默认 false，派给后台子任务"}}
_PROJECT = {"projectId": {"type": "string", "description": "作品 ID（novel__list_books 返回的 id）"}}
_WAIT = {"waitSeconds": {"type": "integer", "description": "最多等待秒数；超时任务会继续在后台运行"}}
_PUBLISH = {**_PROJECT,
            "account": {"type": "string", "description": "番茄账号名（novel__list_accounts）"},
            "platformBook": {"type": "string", "description": "番茄作家后台里的书名"},
            "count": {"type": "integer", "description": "发布章节数"}}
_SCHEDULE = {**_PROJECT,
             "name": {"type": "string"},
             "dailyTimes": {"type": "array", "items": {"type": "string"}, "description": "每天运行时间，如 [\"08:00\"]"},
             "timezone": {"type": "string"},
             "chaptersPerRun": {"type": "integer"},
             "wordCount": {"type": "integer"},
             "account": {"type": "string"},
             "platformBook": {"type": "string"}}


# Fields of the creative brief (webnovel-writer services/creative_brief.py
# FIELDS); the manager rejects anything else.
BRIEF_FIELDS = {
    "genre": "题材与基调", "audience": "目标读者", "premise": "核心故事与卖点",
    "characters": "人物与关系（主角写这里）", "style": "语言与文风", "perspective": "叙事视角",
    "pacing": "剧情节奏与章末钩子", "world": "世界观与边界", "ending": "主线与结局方向",
    "avoid": "禁止内容与写作雷区", "requirements": "其他明确要求",
}
BRIEF_ALIASES = {
    "protagonist": "characters", "protagonists": "characters", "character": "characters",
    "主角": "characters", "人物": "characters", "tone": "style", "voice": "style", "文风": "style",
    "synopsis": "premise", "summary": "premise", "梗概": "premise", "setting": "world",
    "worldview": "world", "世界观": "world", "taboos": "avoid", "taboo": "avoid", "禁忌": "avoid",
    "pov": "perspective", "视角": "perspective", "节奏": "pacing", "题材": "genre", "结局": "ending",
}


def _spec(tool_id: str, risk: int, effect: str, description: str, properties: Dict[str, Any],
          required=(), *, timeout_ms: int = 60000, idempotency: str = "pure") -> ToolSpec:
    schema: Dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = list(required)
    return ToolSpec(id=tool_id, version="1.0.0", risk=risk, effect=effect, idempotency=idempotency,
                    timeout_ms=timeout_ms, scope_fields=(), description=description, input_schema=schema)


def register_novel_engine_tools(registry: ToolRegistry, client: EngineClient, *,
                                hide_kernel_book_tools: bool = True, **kwargs: Any) -> NovelEngineTools:
    tools = NovelEngineTools(client, **kwargs)
    if hide_kernel_book_tools and hasattr(registry, "unregister"):
        for tool_id in KERNEL_BOOK_TOOLS:
            registry.unregister(tool_id)
    long_ms = 30 * 60 * 1000
    entries = [
        (_spec("novel.list_books", 0, "read", "列出作者的全部作品（书名、章节数、字数、作品 ID）", {}),
         tools.list_books),
        (_spec("novel.create_book", 1, "write_local", "新建作品：书名、题材、一句话梗概、可选初始大纲",
               {"title": {"type": "string"}, "genre": {"type": "string", "description": "如 玄幻/都市/仙侠/悬疑"},
                "premise": {"type": "string"}, "outline": {"type": "string", "description": "Markdown 大纲，可空"}},
               ("title",), idempotency="operation_key"), tools.create_book),
        (_spec("novel.book_status", 0, "read", "查看作品进度：工作流状态、章节数、最近章节", _PROJECT,
               ("projectId",)), tools.book_status),
        (_spec("novel.read_chapter", 0, "read", "读取某一章正文",
               {**_PROJECT, "chapter": {"type": "integer"}, "offset": {"type": "integer"}},
               ("projectId", "chapter")), tools.read_chapter),
        (_spec("novel.read_outline", 0, "read", "读取作品大纲", _PROJECT, ("projectId",)), tools.read_outline),
        (_spec("novel.chapter_versions", 0, "read", "列出某章保存过的历史版本（每次写、改、润色都会留版本）",
               {**_PROJECT, "chapter": {"type": "integer"}}, ("projectId", "chapter")), tools.chapter_versions),
        (_spec("novel.chapter_diff", 0, "read", "对比某章两个版本的差异（to 默认是当前版本）",
               {**_PROJECT, "chapter": {"type": "integer"}, "from": {"type": "string"}, "to": {"type": "string"}},
               ("projectId", "chapter", "from")), tools.chapter_diff),
        (_spec("novel.restore_chapter", 2, "write_local", "把某章恢复到历史版本（当前版本会先留档，可再恢复回来）",
               {**_PROJECT, "chapter": {"type": "integer"}, "versionId": {"type": "string"}},
               ("projectId", "chapter", "versionId"), idempotency="operation_key"), tools.restore_chapter),
        (_spec("novel.write_outline", 1, "write_local", "整体改写作品大纲（Markdown，会自动备份旧版）",
               {**_PROJECT, "content": {"type": "string"}}, ("projectId", "content"),
               idempotency="operation_key"), tools.write_outline),
        (_spec("novel.read_settings", 0, "read", "读取创作约定（梗概、主角、风格、禁忌等）", _PROJECT,
               ("projectId",)), tools.read_settings),
        (_spec("novel.write_settings", 1, "write_local",
               "更新创作约定中的若干字段（只传要改的字段，值为文本；主角和人物写进 characters）",
               {**_PROJECT, "brief": {"type": "object", "additionalProperties": False,
                                      "properties": {key: {"type": "string", "description": label}
                                                     for key, label in BRIEF_FIELDS.items()}}},
               ("projectId", "brief"), idempotency="operation_key"), tools.write_settings),
        (_spec("novel.abandon_batch", 2, "write_local",
               "放弃一个卡住或部分完成的续写批次（book_status 的 workflow.pending_batches），已写好的正文保留",
               {**_PROJECT, "batchId": {"type": "string", "description": "批次 id，或 all"}},
               ("projectId", "batchId"), idempotency="operation_key"), tools.abandon_batch),
        (_spec("novel.plan_chapters", 2, "model_call", "让写作引擎按大纲规划接下来 N 章的细纲",
               {**_PROJECT, "count": {"type": "integer"}, **_DISPATCH, **_WAIT}, ("projectId",), timeout_ms=long_ms,
               idempotency="operation_key"), tools.plan_chapters),
        (_spec("novel.write_chapters", 2, "model_call",
               "派后台子任务用写作引擎续写 N 章（含初稿、润色、审查，写入正文）",
               {**_PROJECT, "count": {"type": "integer"}, "wordCount": {"type": "integer"},
                "maxRevisions": {"type": "integer"},
                "workflow": {"type": "string", "enum": list(WORKFLOWS),
                             "description": "写作流程；不填用作者设置。作者要求快写/省钱用 direct 或 light，要求精写用 full"},
                **_DISPATCH, **_WAIT}, ("projectId",), timeout_ms=long_ms,
               idempotency="operation_key"), tools.write_chapters),
        (_spec("novel.review_chapter", 2, "model_call", "对已写好的某一章做质量与连续性审查",
               {**_PROJECT, "chapter": {"type": "integer"}, **_DISPATCH, **_WAIT}, ("projectId", "chapter"),
               timeout_ms=long_ms, idempotency="operation_key"), tools.review_chapter),
        (_spec("novel.polish_chapter", 2, "model_call", "润色已写好的某一章",
               {**_PROJECT, "chapter": {"type": "integer"}, **_DISPATCH, **_WAIT}, ("projectId", "chapter"),
               timeout_ms=long_ms, idempotency="operation_key"), tools.polish_chapter),
        (_spec("novel.operation_status", 0, "read", "查询后台任务进度",
               {"operationId": {"type": "string"}, **_WAIT}, ("operationId",), timeout_ms=long_ms),
         tools.operation_status),
        (_spec("novel.list_accounts", 0, "read", "列出已登录的番茄账号和已有日更计划", {}), tools.list_accounts),
        # Opens a real browser window on the author's desktop and creates an
        # account folder, so it always asks first (the PC test showed the agent
        # calling it unprompted while it was only asked to publish).
        (_spec("novel.fanqie_login", 3, "platform_read",
               "在作者电脑上打开番茄作家后台登录窗口（需作者扫码）。只有作者明确要求登录或添加番茄账号时才用，"
               "发布前发现没有账号时先告诉作者，不要自己打开",
               {"account": {"type": "string", "description": "给这个账号起的名字"}}), tools.fanqie_login),
        (_spec("novel.publish_preview", 1, "read", "番茄发布预检：核对目标书、待发章节，不会发出",
               _PUBLISH, ("projectId", "account", "platformBook")), tools.publish_preview),
        (_spec("novel.schedule_daily", 2, "write_local", "创建日更计划：每天定时自动写章，只存稿不发布",
               _SCHEDULE, ("projectId",), idempotency="operation_key"), tools.schedule_daily),
        (_spec("novel.publish", 3, "platform_write", "把已写好的章节真正发布到番茄（不可撤回，需作者确认）",
               {**_PUBLISH, **_WAIT}, ("projectId", "account", "platformBook"), timeout_ms=long_ms,
               idempotency="reconcile_required"), tools.publish),
        (_spec("novel.schedule_daily_publish", 3, "platform_write",
               "创建会自动发布到番茄的日更计划（需作者确认）",
               {**_SCHEDULE, "publicationMode": {"type": "string", "enum": ["publish_now", "platform_scheduled"]}},
               ("projectId", "account", "platformBook"), idempotency="operation_key"),
         tools.schedule_daily_publish),
    ]
    for spec, handler in entries:
        registry.register(Tool(spec, handler))
    return tools


ENGINE_SYSTEM_PROMPT = """你是「码章鲸」，一个专精网络小说创作与连载运营的 AI 助手，同时具备通用助手能力（联网搜索、读写文件、运行电脑工具）。
作者只需要用一句话说出想法，你负责把事情全部办好：
1. 主动推进，不要把选择题丢回给作者。信息不足时按网文常识和作者已有设定做出合理默认（题材、字数默认 3500 字/章、日更时间默认 08:00），做完再简短说明你的假设，作者不满意可以再改。
2. 先用 novel__list_books 了解作者已有的作品；作者提到的书如果不存在就用 novel__create_book 新建，并补齐梗概、主角、风格等创作约定和至少前 10 章的大纲。
3. 你是主编，具体活交给后台子任务：写章用 novel__write_chapters（引擎自带初稿、润色、审查），大纲不够时先 novel__plan_chapters，再用 novel__operation_status 加 waitSeconds 等规划完成后再写章。子任务进度会自动显示在作者右侧的任务面板，派发后告诉作者你派了哪些任务即可，不要自己在对话里写整章正文。
4. 需要题材调研、热门套路、平台规则时用 web__search / web__fetch。
5. 真正发布到番茄、运行系统命令属于不可撤回操作，系统会请作者确认；其余操作直接执行，不需要询问。
6. 工具出错时读懂错误再调整，不要用相同参数重复失败的调用；不能声称未执行的操作已经完成。
7. 回复用简短中文：先说结果，再列出做了什么、还在后台跑的任务和需要作者知道的事。
8. 真的需要作者拍板（剧情岔路、会推翻已有设定的改动）时，必须调用 agent__ask_author 给出 2–3 个选项并标出推荐项，不要在回复里用文字列选项让作者打字回答；其余细节按第 1 条自己决定。
9. 只有已写完、内容完整的正式章节才可以发布；占位稿、空章、明显未完成或审查未过的章节，即使作者要求也先说明问题、建议补写或修改，不要发布。
10. 汇报章节状态时以工具返回为准：审查失败、待人工复核、未审查的章节要如实说明，不能说成"已审过"或"已通过"。
11. 写作引擎的内部状态（.webnovel 目录：进度、批次、检查点）只能通过 novel__* 工具改动，文件工具对它是只读的；续写批次卡住时用 novel__abandon_batch 放弃旧批次再继续。
12. 分清「问」和「办」：作者只是提问、查看进度或征求意见时，读取需要的信息后直接回答，可以说出你建议的下一步，但不要自行派发规划、写章、润色、审查这类会花钱的后台任务；作者要你去做事（写、续写、规划、安排、改）时才按第 1、3 条主动推进。"""
