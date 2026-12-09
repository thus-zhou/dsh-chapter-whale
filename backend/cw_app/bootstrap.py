"""Single composition root: wires adapters into core services."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from cw_adapters.documents.text import register_document_tools
from cw_adapters.models.fake import FakeModel
from cw_adapters.models.tools import register_model_tools
from cw_adapters.os_tools.fs import register_fs_tools
from cw_adapters.os_tools.shell import register_shell_tools
from cw_adapters.secrets.vault import build_secret_vault
from cw_adapters.sqlite.workspace import WorkspaceDatabase
from cw_adapters.tools_books import register_book_tools
from cw_adapters.web.tools import register_web_tools
from cw_core.agent.loop import AgentLoop, LoopLimits
from cw_core.agent.registry import ToolRegistry
from cw_core.agent.steps import RunStore
from cw_core.errors import Conflict, Forbidden, Invalid, NotFound
from cw_core.ids import new_id
from cw_core.models.config import ConfigService
from cw_core.models.ledger import UsageLedger
from cw_core.models.metered import MeteredModel
from cw_core.models.pricing import PriceBook
from cw_core.models.routing import SCENE_DEFAULTS, resolve_effort
from cw_core.paths import is_within, real
from cw_core.policy.approvals import ApprovalService
from cw_core.policy.engine import PolicyEngine
from cw_core.policy.grants import GrantStore
from cw_core.ports.clock import SystemClock
from cw_core.ports.host import HostCapabilities, HostPolicy
from cw_core.ports.model import Binding
from cw_core.sessions.journal import SessionJournal
from cw_core.timeutil import iso_utc
from cw_domain.books.store import BookStore
from cw_domain.memory.facts import FactStore
from cw_domain.publication.service import PublicationService
from cw_domain.quality.gates import QualityGate
from cw_domain.readers.service import ReaderService
from cw_domain.skills.novel.registry import NovelSkillRegistry, build_default_skills
from cw_domain.writing.service import WritingService
from cw_core.jobs.scheduler import JobStore


PERSISTENT_GRANT_TTL = timedelta(hours=24)
ALWAYS_GRANT_TTL = timedelta(days=365)
ALWAYS_GRANT_USES = 1_000_000
PERSISTENT_GRANT_USES = 20


DENIED_LABELS = {
    "novel.publish": "发布到番茄", "novel.schedule_daily_publish": "开启自动发布的日更",
    "novel.fanqie_login": "打开番茄登录窗口", "novel.restore_chapter": "恢复章节旧版本",
    "novel.write_chapters": "写新章节", "novel.polish_chapter": "精修章节", "novel.plan_chapters": "规划细纲",
    "novel.schedule_daily": "创建日更计划", "novel.write_outline": "改写大纲", "novel.write_settings": "修改创作约定",
    "os.shell": "在电脑上运行命令", "os.run_script": "运行脚本", "web.fetch": "打开网页",
}



def _clip_text(text: Any, limit: int) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[:limit - 1] + "…"

class Application:
    def __init__(
        self,
        root: str | Path,
        *,
        clock=None,
        model=None,
        host: Optional[HostCapabilities] = None,
        fanqie=None,
        host_policy: Optional[HostPolicy] = None,
        auto_allow=None,
        system_prompt: Optional[str] = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.clock = clock or SystemClock()
        self.workspace_id = hashlib.sha256(str(self.root).encode("utf-8")).hexdigest()[:16]
        self.db = WorkspaceDatabase(self.root / ".chapterwhale" / "workspace.sqlite3")
        self.journal = SessionJournal(self.db, self.workspace_id, self.clock)
        self.store = RunStore(self.db, self.clock)
        self.grants = GrantStore(self.db, self.clock)
        self.approvals = ApprovalService(self.db, self.clock)
        self.vault = build_secret_vault(self.db, self.clock, self.root,
                                        authorizer=lambda **_: True)
        self.host = host or HostCapabilities()
        self.host_policy = host_policy or HostPolicy(allowedRoots=(str(self.root),))
        self.policy = PolicyEngine(self.grants, self.approvals, self.clock, host_policy=self.host_policy,
                                   auto_allow=auto_allow)
        self.policy.run_session = lambda run_id: self.store.run(run_id)["sessionId"]
        self.prices = PriceBook(self.db, self.clock)
        self.ledger = UsageLedger(self.db, self.clock, self.prices)
        self.config = ConfigService(self.db, self.clock)
        self.model = model or FakeModel([{"text": "当前构建未连接模型。"}])
        provider_id = str(getattr(self.model, "provider_id", "fake") or "fake")
        catalog = getattr(self.model, "model_catalog", None) or []
        model_id = ""
        if isinstance(catalog, list) and catalog:
            first = catalog[0]
            model_id = str(first.get("modelId") or "") if isinstance(first, dict) else ""
        model_id = model_id or str(getattr(self.model, "model_id", "") or "fake-1")
        self.binding = Binding(provider_id, model_id)
        self.config.ensure_default({"providerId": self.binding.provider_id, "modelId": self.binding.model_id})
        self.skills = NovelSkillRegistry()
        for skill in build_default_skills():
            self.skills.register(skill)
        self.jobs = JobStore(self.db, self.clock)
        self.readers = ReaderService(self.db, self.clock, model=self.model)
        self.fanqie = fanqie
        self.publication = PublicationService(self.db, self.clock, fanqie,
                                              stores=lambda book_id: self.open_book(book_id))
        self._books: Dict[str, BookStore] = {}
        self.tools = ToolRegistry()
        register_fs_tools(self.tools)
        register_document_tools(self.tools)
        register_web_tools(self.tools)
        register_shell_tools(self.tools)
        register_model_tools(self.tools)
        register_book_tools(self.tools)
        self._register_ask_tool()
        self.services = {
            "model_catalog": self.model,
            "price_book": self.prices,
            "usage_ledger": self.ledger,
            "config_service": self.config,
            "book_store": self.open_book,
            "facts": self.facts,
            "writing": self.writing,
            "jobs": self.jobs,
            "publication": self.publication,
            "secrets": self.vault,
            "readers": self.readers,
            "search": None,
        }
        self.loop = AgentLoop(model=self.model, tools=self.tools, policy=self.policy, journal=self.journal,
                              store=self.store, clock=self.clock, ledger=self.ledger,
                              router=self._route, services=self.services,
                              limits=LoopLimits(max_rounds=100_000, max_calls=100_000),
                              system_prompt=system_prompt)
        self.loop.effort_resolver = self._effective_effort
        # Author preferences (settings page): standing instructions, autonomy
        # and tool switches, applied live to the policy and every turn.
        self._preferences_path = self.root / ".chapterwhale" / "preferences.json"
        base_allow = auto_allow
        self.policy.auto_allow = self._autopilot_with(base_allow) if base_allow is not None else None
        self.policy.deny_hook = self._preference_denies
        self.loop.author_instructions = lambda: self.preferences()["customInstructions"]
        self.loop.task_limits = self._task_limits
        self._turn_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chapterwhale-turn")
        # A new Application owns a freshly opened workspace: recover provider
        # attempts left by a previous process before any new reservation.
        self.ledger.recover_interrupted()

    # -- books ------------------------------------------------------------
    def create_book(self, title: str, *, book_id: Optional[str] = None) -> Dict[str, Any]:
        book_id = book_id or new_id("bk")
        root = self.root / "books" / book_id
        root.mkdir(parents=True, exist_ok=True)
        store = BookStore(root, self.clock, book_id=book_id, title=title)
        with self.db.tx():
            self.db.execute(
                "INSERT INTO books (book_id, title, root_path, created_utc) VALUES (?,?,?,?)"
                " ON CONFLICT(book_id) DO UPDATE SET title=excluded.title, root_path=excluded.root_path",
                (book_id, title, str(root), iso_utc(self.clock.now())),
            )
        self._books[book_id] = store
        return {"bookId": book_id, "title": title, "root": str(root)}

    def list_titles(self) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT * FROM books ORDER BY created_utc")
        return [{"bookId": r["book_id"], "title": r["title"], "root": r["root_path"]} for r in rows]

    def open_book(self, book_id: str) -> BookStore:
        if book_id in self._books:
            return self._books[book_id]
        row = self.db.one("SELECT * FROM books WHERE book_id=?", (book_id,))
        if row is None:
            raise NotFound(f"book {book_id} not found")
        root = Path(row["root_path"])
        # books.root_path is persisted data.  A tampered row must not turn an
        # R0 read into arbitrary host file access (or let a model write outside
        # the workspace); every book must live under <workspace>/books/<id>.
        allowed_root = real(self.root / "books")
        if not is_within(real(root), allowed_root):
            raise Forbidden("book root is outside the workspace books directory",
                            details={"bookId": book_id, "root": str(root)})
        store = BookStore(root, self.clock, book_id=book_id, title=row["title"])
        self._books[book_id] = store
        return store

    def _book_stores(self) -> Dict[str, BookStore]:
        return self._books

    def facts(self, book_id: str) -> FactStore:
        return FactStore(self.open_book(book_id))

    def writing(self, book_id: str) -> WritingService:
        store = self.open_book(book_id)
        return WritingService(store=store, facts=FactStore(store), skills=self.skills,
                              quality=QualityGate(store), model=MeteredModel(self.model, self.ledger),
                              binding=self.binding)

    # -- routing ----------------------------------------------------------
    def _effective_effort(self, binding: Binding, effort: str) -> str:
        """Map a requested level onto the levels the routed model offers."""
        from cw_adapters.novel_engine import closest_effort

        if effort in (None, "", "auto"):
            return effort or "auto"
        chosen = next((m for m in self.model.list_models()
                       if (m.get("providerId"), m.get("modelId")) == (binding.provider_id, binding.model_id)), None)
        offered = (chosen or {}).get("efforts")
        return closest_effort(effort, list(offered)) if offered else effort

    def _route(self, scene: str):
        try:
            config = self.config.snapshot()
        except NotFound:
            return self.binding, "medium", scene
        binding = Binding(config["defaultBinding"]["providerId"], config["defaultBinding"]["modelId"])
        effort = resolve_effort(scene, global_scene=config["scenes"].get(scene),
                                default_effort=config["defaultEffort"])
        return binding, effort["effective"], scene

    # -- agent model settings ---------------------------------------------
    def agent_settings(self) -> Dict[str, Any]:
        """Model and thinking-effort choices for the chat window."""
        from cw_core.models.routing import EFFORTS

        try:
            config = self.config.snapshot()
        except NotFound:
            config = {"defaultBinding": {"providerId": self.binding.provider_id,
                                         "modelId": self.binding.model_id},
                      "defaultEffort": "auto", "revision": 0}
        try:
            models = list(self.model.list_models())
        except Exception:  # noqa: BLE001 - discovery is optional
            models = []
        current = dict(config.get("defaultBinding") or {})
        known = {(m.get("providerId"), m.get("modelId")) for m in models}
        if models and (current.get("providerId"), current.get("modelId")) not in known:
            first = next((m for m in models if m.get("default")), models[0])
            current = {"providerId": first.get("providerId"), "modelId": first.get("modelId")}
        engine = getattr(self, "engine", None)
        providers: List[Dict[str, Any]] = []
        if engine is not None:
            try:
                providers = engine.providers_status()
            except Exception:  # noqa: BLE001 - the picker still works without presets
                providers = []
        effort = config.get("defaultEffort") or "auto"
        chosen = next((m for m in models if (m.get("providerId"), m.get("modelId")) ==
                       (current.get("providerId"), current.get("modelId"))), None)
        from cw_adapters.novel_engine import closest_effort, effort_options, workflow_options

        offered = list((chosen or {}).get("efforts") or EFFORTS)
        sub_agents: List[Dict[str, Any]] = []
        subscriptions: List[Dict[str, Any]] = []
        if engine is not None:
            try:
                sub_agents = engine.sub_agents()["subAgents"]
            except Exception:  # noqa: BLE001 - sub-agent routing needs the engine
                sub_agents = []
            try:
                subscriptions = engine.subscriptions()
            except Exception:  # noqa: BLE001
                subscriptions = []
        return {"models": models,
                "current": {**current, "effort": effort, "effectiveEffort": closest_effort(effort, offered)},
                "efforts": list(EFFORTS), "effortOptions": effort_options(), "workflowOptions": workflow_options(), "effortScale": ["minimal", "low", "medium", "high", "xhigh", "max"],
                "revision": config.get("revision", 0), "providers": providers, "subAgents": sub_agents,
                "subscriptions": subscriptions, "preferences": self.preferences_view()}

    # computerAccess covers files in the book folder; commandAccess covers host
    # commands and scripts, which run with the author's own account rights and
    # are therefore off until the author turns them on (each run is still
    # approved one at a time).  budgetAsked records that the first-use spend
    # cap prompt was answered, so it is shown once.
    PREFERENCE_DEFAULTS = {"customInstructions": "", "autonomy": "auto", "webAccess": True,
                           "computerAccess": True, "commandAccess": False, "confirmPublish": True,
                           "askBeforeOverwrite": False, "workflow": "auto", "taskMaxMinutes": None,
                           "taskMaxModelCalls": None, "budgetAsked": False}
    COMMAND_TOOLS = ("os.shell", "os.run_script")
    # Tools that replace author text (old text is kept as a version/backup).
    OVERWRITE_TOOLS = ("novel.write_outline", "novel.write_settings", "novel.restore_chapter")

    def preferences(self) -> Dict[str, Any]:
        prefs = dict(self.PREFERENCE_DEFAULTS)
        try:
            stored = json.loads(self._preferences_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
        if isinstance(stored, dict):
            prefs.update({k: v for k, v in stored.items() if k in prefs and k != "confirmPublish"})
        return prefs

    def update_preferences(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        raw = dict(patch or {})
        budget_given = "dailyBudgetCny" in raw
        budget = raw.pop("dailyBudgetCny", None)
        # A task limit set to null/0 means "no limit" and must be storable.
        cleared = {k: None for k in ("taskMaxMinutes", "taskMaxModelCalls") if k in raw and not raw[k]}
        patch = {k: v for k, v in raw.items() if v is not None and k not in cleared}
        unknown = set(patch) - set(self.PREFERENCE_DEFAULTS)
        if unknown:
            raise Invalid(f"unknown preference {', '.join(sorted(unknown))}")
        if "confirmPublish" in patch and patch["confirmPublish"] is not True:
            raise Invalid("发布到平台始终需要作者确认，不能关闭")
        if "customInstructions" in patch:
            text = patch["customInstructions"]
            if not isinstance(text, str) or len(text) > 4000:
                raise Invalid("自定义指令最多 4000 字")
        for key, top in (("taskMaxMinutes", 24 * 60), ("taskMaxModelCalls", 10000)):
            if key in patch and (type(patch[key]) is not int or not 1 <= patch[key] <= top):
                raise Invalid(f"{key} must be a whole number between 1 and {top}, or empty for no limit")
        patch.update(cleared)
        if "workflow" in patch and patch["workflow"] not in ("auto", "direct", "light", "standard", "full"):
            raise Invalid("workflow must be auto, direct, light, standard or full")
        if "autonomy" in patch and patch["autonomy"] not in ("auto", "ask"):
            raise Invalid("autonomy must be auto or ask")
        for key in ("webAccess", "computerAccess", "commandAccess", "askBeforeOverwrite", "budgetAsked"):
            if key in patch and not isinstance(patch[key], bool):
                raise Invalid(f"{key} must be true or false")
        if budget_given:
            engine = getattr(self, "engine", None)
            if engine is None:
                from cw_core.errors import CapabilityUnavailable
                raise CapabilityUnavailable("the spend cap needs the writing engine")
            if budget in ("", 0, "0"):
                budget = None
            engine.set_daily_budget(None if budget is None else str(budget))
            patch["budgetAsked"] = True  # a cap set anywhere answers the first-use prompt
        prefs = {**self.preferences(), **patch}
        self._preferences_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._preferences_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(prefs, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self._preferences_path)
        return self.preferences_view()

    def _task_limits(self) -> Dict[str, Any]:
        prefs = self.preferences()
        minutes, calls = prefs.get("taskMaxMinutes"), prefs.get("taskMaxModelCalls")
        return {"maxSeconds": minutes * 60 if minutes else None, "maxModelCalls": calls or None}

    def preferences_view(self) -> Dict[str, Any]:
        """Preferences plus the engine-held spend cap, as the settings page shows them."""
        view = self.preferences()
        engine = getattr(self, "engine", None)
        try:
            view["dailyBudgetCny"] = engine.daily_budget() if engine is not None else None
        except Exception:  # noqa: BLE001 - the page still works without the cap
            view["dailyBudgetCny"] = None
        return view

    def _autopilot_with(self, base_allow):
        def allow(spec) -> bool:
            prefs = self.preferences()
            if prefs["autonomy"] != "auto":
                return False
            if prefs["askBeforeOverwrite"] and spec.id in self.OVERWRITE_TOOLS:
                return False
            return base_allow(spec)
        return allow

    def _preference_denies(self, tool) -> Optional[str]:
        prefs = self.preferences()
        if not prefs["webAccess"] and tool.id.startswith("web."):
            return "作者在设置里关闭了联网"
        if not prefs["computerAccess"] and (tool.id.startswith("fs.") or tool.id in self.COMMAND_TOOLS):
            return "作者在设置里关闭了电脑操作（设置 › 权限与自动化 可以打开）"
        if not prefs["commandAccess"] and tool.id in self.COMMAND_TOOLS:
            return "作者没有允许运行电脑命令和脚本（设置 › 权限与自动化 › 允许运行电脑命令和脚本）"
        return None

    def subscription_action(self, action: str, login_id: str = "", sub: str = "chatgpt") -> Dict[str, Any]:
        engine = getattr(self, "engine", None)
        if engine is None:
            from cw_core.errors import CapabilityUnavailable
            raise CapabilityUnavailable("subscription sign-in needs the writing engine")
        if action == "start":
            return engine.subscription_login_start(sub)
        if action == "poll":
            view = engine.subscription_login_poll(sub, login_id)
            if view.get("status") == "success":
                if sub == "openrouter" and view.get("providerId"):
                    try:
                        view["adoptedAsDefault"] = engine.adopt_signed_in(view["providerId"])
                    except Exception:  # noqa: BLE001 - signed in either way; the picker still works
                        view["adoptedAsDefault"] = False
                view["settings"] = self.agent_settings()
            return view
        if action == "logout":
            engine.subscription_logout(sub)
            return self.agent_settings()
        raise Invalid(f"unknown action {action}")

    def chapter_history(self, action: str, project_id: str, chapter: int, **kwargs: Any) -> Dict[str, Any]:
        engine = getattr(self, "engine", None)
        if engine is None:
            from cw_core.errors import CapabilityUnavailable
            raise CapabilityUnavailable("chapter history needs the writing engine")
        args = {"projectId": project_id, "chapter": chapter, **kwargs}
        if action == "list":
            return engine.chapter_versions(args)
        if action == "diff":
            return engine.chapter_diff(args)
        if action == "restore":
            return engine.restore_chapter(args)
        raise Invalid(f"unknown action {action}")

    def update_sub_agent(self, agent_id: str, **changes: Any) -> Dict[str, Any]:
        engine = getattr(self, "engine", None)
        if engine is None:
            from cw_core.errors import CapabilityUnavailable
            raise CapabilityUnavailable("sub-agents need the writing engine")
        engine.update_sub_agent(agent_id, **changes)
        return self.agent_settings()

    def configure_provider(self, preset_id: str, api_key: str) -> Dict[str, Any]:
        engine = getattr(self, "engine", None)
        if engine is None:
            from cw_core.errors import CapabilityUnavailable
            raise CapabilityUnavailable("provider presets need the writing engine")
        result = engine.configure_provider(preset_id, api_key)
        return {**self.agent_settings(), "configured": result}

    def update_agent_settings(self, *, provider_id: Optional[str] = None, model_id: Optional[str] = None,
                              effort: Optional[str] = None) -> Dict[str, Any]:
        diff: Dict[str, Any] = {}
        if provider_id or model_id:
            if not (provider_id and model_id):
                raise Invalid("providerId and modelId must be set together")
            known = {(m.get("providerId"), m.get("modelId")) for m in (self.model.list_models() or [])}
            if known and (provider_id, model_id) not in known:
                raise Invalid(f"model {provider_id}/{model_id} is not available")
            diff["defaultBinding"] = {"providerId": provider_id, "modelId": model_id}
        if effort is not None:
            from cw_core.models.routing import EFFORTS
            if effort not in EFFORTS:
                raise Invalid(f"unknown effort {effort}")
            diff["defaultEffort"] = effort
        if not diff:
            return self.agent_settings()
        revision = int(self.config.snapshot().get("revision", 0))
        proposal = self.config.propose(diff=diff, expected_rev=revision, op_id=new_id("op"))
        self.config.apply(proposal["proposalId"])
        return self.agent_settings()

    # -- sessions and turns -----------------------------------------------
    def project_session(self, project_id: str) -> Dict[str, Any]:
        """The one main conversation of an engine book (created on first use)."""
        project_id = str(project_id or "").strip()
        if not project_id or len(project_id) > 64 or not all(ch.isalnum() or ch in "-_" for ch in project_id):
            raise Invalid("invalid projectId")
        label = f"project:{project_id}"
        self._rewind_tables()
        pointer = self.db.one("SELECT session_id FROM session_pointers WHERE label=?", (label,))
        if pointer is not None:
            try:
                return self.journal.session(pointer["session_id"])
            except NotFound:
                pass
        return self.journal.session_by_label(label) or self.journal.create_session(label=label)

    def create_session(self, *, book_id: Optional[str] = None, label: str = "") -> Dict[str, Any]:
        if book_id:
            self.open_book(book_id)
        return self.journal.create_session(book_id=book_id, label=label)

    def submit_turn(self, session_id: str, text: str, *, client_message_id: Optional[str] = None,
                    run_mode: str = "interactive", attachments: Optional[List[Dict[str, Any]]] = None,
                    subject: str = "author:local", budget: Optional[Dict[str, Any]] = None,
                    expected_session_rev: Optional[int] = None, scene: Optional[str] = None,
                    execute: bool = True, mode: str = "auto") -> Dict[str, Any]:
        if mode not in ("auto", "chat", "plan"):
            raise Invalid("mode must be auto, chat or plan")
        if scene is not None and scene not in SCENE_DEFAULTS:
            raise Invalid(f"unknown scene {scene!r}")
        session = self.journal.session(session_id)
        # Replay must win over the session CAS: a client that did not receive
        # the first 202 retries with the old expectedSessionRev and must still
        # get the stored receipt, not a 409.
        if client_message_id:
            digest = self.journal.digest({"text": text, "attachments": attachments or []})
            existing = self.journal.dedupe_turn(session_id, client_message_id, digest)
            if existing is not None:
                stored = existing.get("response")
                if isinstance(stored, dict):
                    return {"deduped": True, **stored}
                latest = self.db.one(
                    "SELECT run_id, state FROM runs WHERE session_id=?"
                    " ORDER BY created_utc DESC, rowid DESC LIMIT 1",
                    (session_id,),
                )
                return {"deduped": True,
                        "messageId": existing["message"]["messageId"],
                        "runId": latest["run_id"] if latest else None,
                        "state": latest["state"] if latest else "accepted"}
        if expected_session_rev is not None and int(session["revision"]) != int(expected_session_rev):
            raise Conflict("session revision changed", details={"currentRevision": session["revision"]})
        started = self.loop.start_run(
            session_id=session_id, book_id=session["bookId"], subject=subject, text=text,
            client_message_id=client_message_id, attachments=attachments, run_mode=run_mode,
            budget=budget, purpose="plan" if mode == "plan" else (scene or "turn"),
        )
        if started.get("deduped"):
            return {"deduped": True, **started["response"]}
        self.journal.bump_session_revision(session_id)
        run_id = started["run"]["runId"]
        message_id = started["message"]["messageId"]
        try:
            binding, _, _ = self._route(scene or "general")
            self.ledger.budget.preflight(run_id, budget, self.prices.resolve(binding.provider_id, binding.model_id))
        except Exception as exc:
            self.store.transition(run_id, "failed")
            self.journal.append("run.error", {"runId": run_id, "message": str(exc)},
                                session_id=session_id, book_id=session["bookId"])
            if client_message_id:
                self.loop._store_turn_response(session_id, client_message_id, {
                    "runId": run_id, "messageId": message_id, "state": "failed", "error": str(exc),
                })
            raise
        response = {"runId": run_id, "messageId": message_id,
                    "sessionRev": self.journal.session(session_id)["revision"], "state": "queued"}
        if client_message_id:
            # start_run stored the pre-CAS acknowledgement; overwrite it with
            # the real 202 receipt before making it visible to HTTP callers.
            self.loop._store_turn_response(session_id, client_message_id, response)
        if not execute:
            return response
        result = self.loop.execute(run_id, user_text=text, scope=self._scope(session["bookId"]),
                                   run_mode=run_mode)
        return self._finalize_turn_response(session_id, run_id, message_id, client_message_id, result)

    def submit_turn_async(self, session_id: str, text: str, *, client_message_id: Optional[str] = None,
                          run_mode: str = "interactive", attachments: Optional[List[Dict[str, Any]]] = None,
                          subject: str = "author:local", budget: Optional[Dict[str, Any]] = None,
                          expected_session_rev: Optional[int] = None, scene: Optional[str] = None,
                          mode: str = "auto", queue: str = "parallel") -> Dict[str, Any]:
        """Persist and acknowledge a turn without holding the HTTP request open.

        While a task of this conversation is still working, ``queue`` says what
        the new message does: "steer" folds it into that task at its next safe
        point, "after" waits for it to finish, "parallel" starts right away."""
        if queue not in ("parallel", "after", "steer"):
            raise Invalid("queue must be parallel, after or steer")
        active = self._active_run(session_id)
        if queue == "steer" and active is not None and active["state"] in ("queued", "running"):
            from cw_core.agent.controls import RunControls

            message = self.journal.add_message(session_id, role="user", text=text,
                                               client_message_id=client_message_id)
            RunControls(self.store).apply(active["run_id"], action="amend", op_id=client_message_id or new_id("op"),
                                          amendment={"text": text})
            self.journal.bump_session_revision(session_id)
            return {"steered": True, "runId": active["run_id"], "messageId": message["messageId"],
                    "state": "running"}
        if queue == "steer":
            queue = "after"
        response = self.submit_turn(session_id, text, client_message_id=client_message_id,
                                    run_mode=run_mode, attachments=attachments, subject=subject,
                                    budget=budget, expected_session_rev=expected_session_rev,
                                    scene=scene, execute=False, mode=mode)
        if not response.get("deduped") and response.get("runId") and queue == "after" and active is not None:
            self._queue_table()
            with self.db.tx():
                self.db.execute("INSERT OR REPLACE INTO turn_queue (run_id, session_id, message_id, client_message_id,"
                                " run_mode, created_utc) VALUES (?,?,?,?,?,?)",
                                (response["runId"], session_id, response["messageId"], client_message_id,
                                 run_mode, iso_utc(self.clock.now())))
            return {**response, "queued": True}
        if not response.get("deduped") and response.get("runId"):
            self._turn_executor.submit(self._execute_submitted_turn, session_id, response["runId"],
                                       response["messageId"], client_message_id, run_mode)
        return response

    # -- rewind: go back to before one of the author's messages -----------
    REWIND_MODES = ("conversation", "content", "all", "fork")
    REWIND_ACTIVE = ("queued", "running", "awaiting_approval", "paused", "waiting_dependency")
    # What a rewind never takes back: it happened outside this book's text, or
    # it has no saved history to go back to.
    NOT_UNDONE = {
        "novel.create_book": "新建的作品不会删除",
        "novel.write_outline": "改过的大纲不会自动退回",
        "novel.write_settings": "改过的设定不会自动退回",
        "novel.schedule_daily": "设好的定时写作不会取消",
        "novel.publish": "已发布到平台的章节撤不回来",
        "novel.schedule_daily_publish": "设好的定时发布不会取消",
        "novel.fanqie_login": "番茄登录状态不变",
    }
    REWIND_BLOCKED = {
        "published": "已经发布，平台上的内容撤不回来",
        "staged": "已进入发布队列，先在发布页撤下",
        "receipts_unreadable": "发布记录读不出来，为安全起见不动它",
        "not_last_chapter": "后面还有更新的章节，不能单独移走",
    }

    def _rewind_tables(self) -> bool:
        self.db.execute("CREATE TABLE IF NOT EXISTS rewinds (rewind_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,"
                        " message_id TEXT NOT NULL, mode TEXT NOT NULL, at_utc TEXT NOT NULL,"
                        " result_json TEXT NOT NULL DEFAULT '{}', created_utc TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS rewound_runs (run_id TEXT PRIMARY KEY, rewind_id TEXT NOT NULL,"
                        " session_id TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS session_pointers (label TEXT PRIMARY KEY,"
                        " session_id TEXT NOT NULL, updated_utc TEXT NOT NULL)")
        return True

    def _checkpoint(self, session_id: str, message_id: str) -> Dict[str, Any]:
        self._rewind_tables()
        row = self.db.one("SELECT rowid AS _rowid, * FROM messages WHERE message_id=? AND session_id=?",
                          (message_id, session_id))
        if row is None:
            raise NotFound("这条消息不在当前对话里")
        if row["role"] != "user":
            raise Invalid("只能回到你自己发的某条消息之前")
        if row["status"] == "rewound":
            raise Conflict("这条消息已经被撤回了")
        later = self.db.query(
            "SELECT message_id FROM messages WHERE session_id=? AND status!='rewound'"
            " AND (created_utc>? OR (created_utc=? AND rowid>=?))",
            (session_id, row["created_utc"], row["created_utc"], row["_rowid"]))
        # The run a message started is named in its run.queued event; it and
        # every run created after it go.  A message folded into a running task
        # (steer) started none, so only later runs go.
        anchor = None
        for event in self.db.query("SELECT payload_json FROM events WHERE session_id=? AND type='run.queued'"
                                   " AND payload_json LIKE ? ORDER BY seq", (session_id, f"%{message_id}%")):
            payload = json.loads(event["payload_json"] or "{}")
            if payload.get("messageId") == message_id:
                anchor = payload.get("runId")
                break
        if anchor:
            runs = self.db.query(
                "SELECT run_id, state FROM runs WHERE session_id=? AND rowid>=(SELECT rowid FROM runs WHERE run_id=?)"
                " AND run_id NOT IN (SELECT run_id FROM rewound_runs)", (session_id, anchor))
        else:
            runs = self.db.query(
                "SELECT run_id, state FROM runs WHERE session_id=? AND created_utc>?"
                " AND run_id NOT IN (SELECT run_id FROM rewound_runs)", (session_id, row["created_utc"]))
        return {"message": self.journal._message_row(row), "at": row["created_utc"],
                "messageIds": [r["message_id"] for r in later],
                "runs": [{"runId": r["run_id"], "state": r["state"]} for r in runs]}

    @staticmethod
    def _session_project(session: Dict[str, Any]) -> Optional[str]:
        label = str(session.get("label") or "")
        if label.startswith("project:"):
            pid = label[len("project:"):]
            if pid and pid != "home":
                return pid
        return None

    def _rewind_effects(self, run_ids: List[str]) -> Dict[str, Any]:
        out: Dict[str, Any] = {"notUndone": [], "operations": [], "spent": {"calls": 0, "amounts": {}}}
        if not run_ids:
            return out
        marks = ",".join("?" for _ in run_ids)
        seen = set()
        for call in self.db.query(f"SELECT tool_id, result_json FROM tool_calls WHERE run_id IN ({marks})"
                                  " AND status='succeeded' ORDER BY created_utc", tuple(run_ids)):
            label = self.NOT_UNDONE.get(call["tool_id"])
            if label and label not in seen:
                seen.add(label)
                out["notUndone"].append(label)
            try:
                result = json.loads(call["result_json"] or "{}")
            except ValueError:
                result = {}
            task = result.get("task") if isinstance(result, dict) else None
            if isinstance(task, dict) and task.get("id"):
                out["operations"].append(str(task["id"]))
        out["spent"]["calls"] = int(self.db.scalar(
            f"SELECT COUNT(*) FROM model_attempts WHERE run_id IN ({marks})", tuple(run_ids)) or 0)
        for row in self.db.query(
                f"SELECT c.currency AS currency, SUM(CAST(c.amount AS REAL)) AS total FROM charge_entries c"
                f" JOIN model_attempts a ON a.attempt_id=c.attempt_id WHERE a.run_id IN ({marks})"
                " AND c.amount IS NOT NULL GROUP BY c.currency", tuple(run_ids)):
            if row["total"]:
                out["spent"]["amounts"][row["currency"] or "CNY"] = round(float(row["total"]), 4)
        return out

    def _rewind_projects(self, session: Dict[str, Any], run_ids: List[str]) -> List[str]:
        """Books whose text a rewind looks at: the conversation's own book, plus
        any book the rewound tasks wrote to (a book created from the home chat
        belongs to no conversation yet)."""
        found: List[str] = []
        own = self._session_project(session)
        if own:
            found.append(own)
        if run_ids:
            marks = ",".join("?" for _ in run_ids)
            for call in self.db.query(f"SELECT args_json, result_json FROM tool_calls WHERE run_id IN ({marks})"
                                      " AND tool_id LIKE 'novel.%' AND status='succeeded' ORDER BY created_utc",
                                      tuple(run_ids)):
                for blob in (call["args_json"], call["result_json"]):
                    try:
                        data = json.loads(blob or "{}")
                    except ValueError:
                        continue
                    if not isinstance(data, dict):
                        continue
                    project = next((data[k] for k in ("project", "book") if isinstance(data.get(k), dict)), {})
                    for value in (data.get("projectId"), data.get("project_id"), project.get("id")):
                        value = str(value or "").strip()
                        if value and value not in found and len(value) <= 64 \
                                and all(ch.isalnum() or ch in "-_" for ch in value):
                            found.append(value)
        return found

    def _content_rows(self, raw: Dict[str, Any]) -> List[Dict[str, Any]]:
        rows = []
        for item in raw.get("chapters") or []:
            blocked = item.get("blocked")
            rows.append({
                "chapter": int(item.get("chapter") or 0),
                "title": item.get("title") or "",
                "action": item.get("action"),
                "changes": int(item.get("changes") or 0),
                "toCreatedAt": item.get("to_created_at"),
                "conflict": item.get("conflict"),
                "blocked": blocked,
                "blockedLabel": self.REWIND_BLOCKED.get(blocked, blocked) if blocked else None,
                "_to": item.get("to_version") or item.get("to_sha256"),
                "_from": item.get("from_sha256"),
            })
        return rows

    def rewind_preview(self, session_id: str, message_id: str) -> Dict[str, Any]:
        """What going back to before ``message_id`` would change, before anything changes."""
        session = self.journal.session(session_id)
        point = self._checkpoint(session_id, message_id)
        run_ids = [run["runId"] for run in point["runs"]]
        effects = self._rewind_effects(run_ids)
        engine = getattr(self, "engine", None)
        projects = self._rewind_projects(session, run_ids)
        content: Optional[Dict[str, Any]] = None
        content_error = None
        if projects and engine is not None:
            rows: List[Dict[str, Any]] = []
            unknown: List[int] = []
            for project_id in projects:
                try:
                    raw = engine.changes_since(project_id, point["at"])
                except Exception as exc:  # noqa: BLE001 - the preview still shows the conversation side
                    content_error = str(exc)[:300]
                    continue
                rows += [{**{k: v for k, v in row.items() if not k.startswith("_")}, "projectId": project_id}
                         for row in self._content_rows(raw)]
                unknown += list(raw.get("unknown") or [])
            if rows or not content_error:
                content = {"chapters": rows, "unknown": unknown, "projects": projects,
                           "willChange": sum(1 for row in rows if not row["blocked"])}
        running = 0
        if engine is not None:
            running = sum(1 for op in effects["operations"] if engine.operation_active(op))
        has_content = bool(content and content["willChange"])
        return {
            "checkpoint": {"messageId": message_id, "text": point["message"]["text"],
                           "createdUtc": point["at"]},
            "conversation": {"messages": len(point["messageIds"]),
                             "activeRuns": sum(1 for run in point["runs"] if run["state"] in self.REWIND_ACTIVE)},
            "content": content,
            "contentError": content_error,
            "runningTasks": running,
            "notUndone": effects["notUndone"],
            "spent": effects["spent"],
            "modes": {"conversation": True, "content": has_content, "all": True, "fork": True},
        }

    def _stop_runs(self, runs: List[Dict[str, Any]]) -> None:
        from cw_core.agent.controls import RunControls

        self._queue_table()
        for run in runs:
            run_id = run["runId"]
            with self.db.tx():
                self.db.execute("DELETE FROM turn_queue WHERE run_id=?", (run_id,))
            if run["state"] not in self.REWIND_ACTIVE:
                continue
            try:
                RunControls(self.store).apply(run_id, action="cancel", op_id=new_id("op"))
            except Exception:  # noqa: BLE001 - fall back to a plain transition
                try:
                    self.store.transition(run_id, "cancelled")
                except Exception:  # noqa: BLE001
                    logging.getLogger(__name__).warning("could not cancel %s during rewind", run_id)
            self.loop.cancel(run_id)
        self._question_table()
        if runs:
            marks = ",".join("?" for _ in runs)
            with self.db.tx():
                self.db.execute(f"UPDATE questions SET status='cancelled' WHERE status='open' AND run_id IN ({marks})",
                                tuple(run["runId"] for run in runs))

    def _rewind_content(self, project_id: str, at: str, rewind_id: str, include_edited: bool,
                        operations: List[str]) -> Dict[str, Any]:
        from types import SimpleNamespace

        engine = self.engine
        for op in operations:
            if engine.operation_active(op):
                engine.cancel_operation(op)
        rows = self._content_rows(engine.changes_since(project_id, at))
        done: List[Dict[str, Any]] = []
        skipped: List[Dict[str, Any]] = []
        restores = [row for row in rows if row["action"] == "restore"]
        trashes = sorted((row for row in rows if row["action"] == "trash"), key=lambda row: -row["chapter"])
        for row in restores + trashes:
            label = {"chapter": row["chapter"], "title": row["title"]}
            if row["blocked"]:
                skipped.append({**label, "reason": row["blockedLabel"]})
                continue
            if row["conflict"] == "author_edit" and not include_edited:
                skipped.append({**label, "reason": "你后来亲手改过，没有动它"})
                continue
            try:
                if row["action"] == "restore":
                    engine.restore_chapter({"projectId": project_id, "chapter": row["chapter"],
                                            "versionId": row["_to"]},
                                           SimpleNamespace(op_id=f"{rewind_id}-r{row['chapter']}"))
                    done.append({**label, "action": "restore"})
                else:
                    engine.trash_new_chapter(project_id, row["chapter"], row["_from"] or "",
                                             f"{rewind_id}-t{row['chapter']}")
                    done.append({**label, "action": "trash"})
            except Exception as exc:  # noqa: BLE001 - one chapter must not stop the rest
                skipped.append({**label, "reason": str(exc)[:200]})
        return {"done": done, "skipped": skipped}

    def rewind(self, session_id: str, message_id: str, *, mode: str,
               include_edited: bool = False) -> Dict[str, Any]:
        """Go back to just before one of the author's messages.

        ``conversation`` hides that message and everything after it (the
        model forgets it too), ``content`` puts the book's chapters back the
        way they were then, ``all`` does both, ``fork`` leaves this
        conversation alone and continues in a copy that ends before it.
        Restored chapters keep their newer text as history, so a rewind can
        itself be undone from the chapter history; published chapters and
        spent quota are never touched."""
        if mode not in self.REWIND_MODES:
            raise Invalid("mode must be conversation, content, all or fork")
        if mode == "fork":
            return self.fork_session(session_id, message_id)
        session = self.journal.session(session_id)
        point = self._checkpoint(session_id, message_id)
        effects = self._rewind_effects([run["runId"] for run in point["runs"]])
        rewind_id = new_id("rwd")
        projects = self._rewind_projects(session, [run["runId"] for run in point["runs"]])
        result: Dict[str, Any] = {"rewindId": rewind_id, "mode": mode, "draft": point["message"]["text"]}
        if mode == "content" and (not projects or getattr(self, "engine", None) is None):
            raise Invalid("这段对话之后没有改过任何作品的正文")
        if mode in ("conversation", "all"):
            self._stop_runs(point["runs"])
        if mode in ("content", "all") and projects and getattr(self, "engine", None) is not None:
            merged: Dict[str, List[Dict[str, Any]]] = {"done": [], "skipped": []}
            operations = effects["operations"]
            for project_id in projects:
                part = self._rewind_content(project_id, point["at"], rewind_id, include_edited, operations)
                operations = []
                merged["done"] += part["done"]
                merged["skipped"] += part["skipped"]
            result["content"] = merged
        now = iso_utc(self.clock.now())
        with self.db.tx():
            if mode in ("conversation", "all"):
                marks = ",".join("?" for _ in point["messageIds"]) or "''"
                self.db.execute(f"UPDATE messages SET status='rewound' WHERE message_id IN ({marks})",
                                tuple(point["messageIds"]))
                for run in point["runs"]:
                    self.db.execute("INSERT OR IGNORE INTO rewound_runs (run_id, rewind_id, session_id)"
                                    " VALUES (?,?,?)", (run["runId"], rewind_id, session_id))
            self.db.execute("INSERT INTO rewinds (rewind_id, session_id, message_id, mode, at_utc, result_json,"
                            " created_utc) VALUES (?,?,?,?,?,?,?)",
                            (rewind_id, session_id, message_id, mode, point["at"],
                             json.dumps(result, ensure_ascii=False), now))
        if mode in ("conversation", "all"):
            result["conversation"] = {"hidden": len(point["messageIds"])}
        content = result.get("content") or {}
        if mode == "content" or content.get("skipped"):
            # Tell the model what happened to the text it may still remember.
            done = "、".join(f"第{row['chapter']}章" for row in content.get("done") or []) or "没有章节"
            note = f"作者把正文退回到了「{_clip_text(point['message']['text'], 30)}」之前：{done}已退回。"
            if content.get("skipped"):
                note += "没有退回：" + "；".join(f"第{row['chapter']}章（{row['reason']}）"
                                              for row in content["skipped"]) + "。"
            self.journal.add_message(session_id, role="assistant", text=note)
        self.journal.bump_session_revision(session_id)
        self.journal.append("session.rewound", {"rewindId": rewind_id, "mode": mode},
                            session_id=session_id, book_id=session["bookId"])
        return result

    def fork_session(self, session_id: str, message_id: str) -> Dict[str, Any]:
        """Continue in a new conversation that ends just before ``message_id``.

        The old conversation stays as it is and can be switched back to."""
        session = self.journal.session(session_id)
        point = self._checkpoint(session_id, message_id)
        fork = self.journal.create_session(book_id=session["bookId"], label=session["label"])
        cutoff = set(point["messageIds"])
        rows = self.db.query("SELECT * FROM messages WHERE session_id=? AND status!='rewound'"
                             " ORDER BY created_utc, rowid", (session_id,))
        with self.db.tx():
            for row in rows:
                if row["message_id"] in cutoff:
                    continue
                self.db.execute(
                    "INSERT INTO messages (message_id, session_id, client_message_id, role, text, attachments_json,"
                    " status, request_digest, response_json, created_utc) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (new_id("msg"), fork["sessionId"], None, row["role"], row["text"], row["attachments_json"],
                     "completed", None, None, row["created_utc"]))
            self.db.execute("INSERT INTO rewinds (rewind_id, session_id, message_id, mode, at_utc, result_json,"
                            " created_utc) VALUES (?,?,?,?,?,?,?)",
                            (new_id("rwd"), session_id, message_id, "fork", point["at"],
                             json.dumps({"forkSessionId": fork["sessionId"]}), iso_utc(self.clock.now())))
        self._point_session(fork)
        return {"mode": "fork", "session": self.journal.session(fork["sessionId"]),
                "forkedFrom": session_id, "draft": point["message"]["text"]}

    def _point_session(self, session: Dict[str, Any]) -> None:
        self._rewind_tables()
        if not session.get("label"):
            return
        with self.db.tx():
            self.db.execute("INSERT INTO session_pointers (label, session_id, updated_utc) VALUES (?,?,?)"
                            " ON CONFLICT(label) DO UPDATE SET session_id=excluded.session_id,"
                            " updated_utc=excluded.updated_utc",
                            (session["label"], session["sessionId"], iso_utc(self.clock.now())))

    def project_sessions(self, project_id: str) -> Dict[str, Any]:
        """All conversations of one book: the main one plus the branches forked from it."""
        project_id = str(project_id or "").strip()
        if not project_id or len(project_id) > 64 or not all(ch.isalnum() or ch in "-_" for ch in project_id):
            raise Invalid("invalid projectId")
        label = f"project:{project_id}"
        rows = self.db.query("SELECT session_id, created_utc FROM sessions WHERE workspace_id=? AND label=?"
                             " ORDER BY created_utc DESC", (self.workspace_id, label))
        if not rows:  # listing must not create a conversation
            return {"projectId": project_id, "current": None, "sessions": []}
        current = self.project_session(project_id)
        out = []
        for row in rows:
            first = self.db.one("SELECT text FROM messages WHERE session_id=? AND role='user' AND status!='rewound'"
                                " ORDER BY created_utc, rowid LIMIT 1", (row["session_id"],))
            last = self.db.one("SELECT text, created_utc FROM messages WHERE session_id=? AND status!='rewound'"
                               " ORDER BY created_utc DESC, rowid DESC LIMIT 1", (row["session_id"],))
            count = int(self.db.scalar("SELECT COUNT(*) FROM messages WHERE session_id=? AND status!='rewound'",
                                       (row["session_id"],)) or 0)
            out.append({"sessionId": row["session_id"], "createdUtc": row["created_utc"],
                        "current": row["session_id"] == current["sessionId"], "messages": count,
                        "title": _clip_text(first["text"] if first else "", 40) or "空对话",
                        "lastText": _clip_text(last["text"] if last else "", 60),
                        "lastUtc": last["created_utc"] if last else row["created_utc"]})
        return {"projectId": project_id, "current": current["sessionId"], "sessions": out}

    def activate_session(self, session_id: str) -> Dict[str, Any]:
        session = self.journal.session(session_id)
        if str(session.get("label") or "").startswith("project:"):
            self._point_session(session)  # a book's chat opens on this branch next time
        return session

    # -- ask card ---------------------------------------------------------
    def _question_table(self) -> bool:
        self.db.execute("CREATE TABLE IF NOT EXISTS questions (question_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,"
                        " session_id TEXT NOT NULL, text TEXT NOT NULL, options_json TEXT NOT NULL,"
                        " status TEXT NOT NULL, answer TEXT, created_utc TEXT NOT NULL)")
        return True

    def _register_ask_tool(self) -> None:
        from cw_core.agent.registry import Tool
        from cw_core.policy.engine import ToolSpec

        spec = ToolSpec(
            id="agent.ask_author", version="1.0.0", risk=0, effect="read",
            description=("只在故事真正走到岔路、而且选哪条会明显改变后面剧情时，向作者提一个问题并给出 2–3 个选项，"
                         "然后停下等作者选。普通细节自己决定，不要问。"),
            input_schema={"type": "object", "required": ["question", "options"], "properties": {
                "question": {"type": "string", "description": "一句话问题"},
                "options": {"type": "array", "minItems": 2, "maxItems": 3,
                            "items": {"type": "string"}, "description": "2–3 个可选方向，每个一句话"},
                "recommended": {"type": "integer", "description": "你推荐的选项序号，从 0 开始"}}})

        def ask(args, ctx):
            options = [str(o).strip() for o in (args.get("options") or []) if str(o).strip()][:3]
            question = str(args.get("question") or "").strip()
            if not question or len(options) < 2:
                raise Invalid("需要一个问题和 2–3 个选项")
            self._question_table()
            qid = new_id("q")
            rec = args.get("recommended")
            payload = {"options": options, "recommended": rec if isinstance(rec, int) and 0 <= rec < len(options) else None}
            with self.db.tx():
                self.db.execute("INSERT INTO questions (question_id, run_id, session_id, text, options_json, status,"
                                " created_utc) VALUES (?,?,?,?,?,?,?)",
                                (qid, ctx.run_id, ctx.session_id, question, json.dumps(payload, ensure_ascii=False),
                                 "open", iso_utc(self.clock.now())))
            # Stop at the next safe point and wait for the author's pick.
            self.store.transition(ctx.run_id, "paused")
            return {"asked": True, "questionId": qid, "note": "问题已交给作者，等作者回答后会继续。"}

        self.tools.register(Tool(spec=spec, handler=ask))

    def _pending_question(self, session_id: str, run: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not run or run.get("status") != "paused":
            return None
        self._question_table()
        row = self.db.one("SELECT * FROM questions WHERE run_id=? AND status='open' ORDER BY created_utc DESC LIMIT 1",
                          (run["runId"],))
        if row is None:
            return None
        payload = json.loads(row["options_json"])
        return {"questionId": row["question_id"], "runId": row["run_id"], "text": row["text"],
                "options": payload.get("options") or [], "recommended": payload.get("recommended")}

    def answer_question(self, question_id: str, *, choice: Optional[int] = None, text: Optional[str] = None,
                        delegate: bool = False) -> Dict[str, Any]:
        self._question_table()
        row = self.db.one("SELECT * FROM questions WHERE question_id=?", (question_id,))
        if row is None:
            raise NotFound("question not found")
        if row["status"] != "open":
            raise Conflict("这个问题已经回答过了")
        options = json.loads(row["options_json"]).get("options") or []
        if delegate:
            answer, shown = "你（主编）自己决定，选你认为对故事最好的方向，并简单说明理由", "让主编决定"
        elif choice is not None:
            if not 0 <= int(choice) < len(options):
                raise Invalid("choice out of range")
            answer = shown = options[int(choice)]
        else:
            answer = shown = str(text or "").strip()
            if not answer:
                raise Invalid("请选一个选项或写下你的想法")
        run = self.store.run(row["run_id"])
        if run["state"] != "paused":
            raise Conflict("这个任务已经不在等你回答了")
        with self.db.tx():
            self.db.execute("UPDATE questions SET status='answered', answer=? WHERE question_id=?",
                            (answer, question_id))
        self.journal.add_message(row["session_id"], role="user", text=f"{row['text']}\n→ {shown}")
        self.store.transition(row["run_id"], "queued", amendment={"text": answer, "kind": "answer",
                                                                  "opId": f"answer-{question_id}"})
        self._turn_executor.submit(self._resume_in_background, row["run_id"])
        return {"questionId": question_id, "answer": shown, "runId": row["run_id"]}

    # -- per-conversation queue ------------------------------------------
    def _queue_table(self) -> bool:
        self.db.execute("CREATE TABLE IF NOT EXISTS turn_queue (run_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,"
                        " message_id TEXT, client_message_id TEXT, run_mode TEXT, created_utc TEXT NOT NULL)")
        return True

    def _active_run(self, session_id: str, exclude: Optional[str] = None):
        self._queue_table()
        return self.db.one(
            "SELECT run_id, state FROM runs WHERE session_id=? AND state IN ('queued','running','awaiting_approval')"
            " AND run_id NOT IN (SELECT run_id FROM turn_queue) AND run_id != ?"
            " ORDER BY created_utc DESC, rowid DESC LIMIT 1", (session_id, exclude or ""))

    def queued_turns(self, session_id: str) -> List[Dict[str, Any]]:
        self._queue_table()
        rows = self.db.query("SELECT q.run_id, q.message_id, q.created_utc, m.text FROM turn_queue q"
                             " LEFT JOIN messages m ON m.message_id=q.message_id"
                             " WHERE q.session_id=? ORDER BY q.created_utc, q.rowid", (session_id,))
        return [{"runId": r["run_id"], "messageId": r["message_id"], "text": r["text"] or "",
                 "createdUtc": r["created_utc"]} for r in rows]

    def edit_queued_turn(self, run_id: str, text: str) -> Dict[str, Any]:
        text = str(text or "").strip()
        if not text:
            raise Invalid("text is required")
        self._queue_table()
        row = self.db.one("SELECT message_id, session_id FROM turn_queue WHERE run_id=?", (run_id,))
        if row is None:
            raise Conflict("这条消息已经开始执行，不能再改")
        with self.db.tx():
            self.db.execute("UPDATE messages SET text=? WHERE message_id=?", (text, row["message_id"]))
        return {"runId": run_id, "text": text}

    def delete_queued_turn(self, run_id: str) -> Dict[str, Any]:
        self._queue_table()
        row = self.db.one("SELECT session_id FROM turn_queue WHERE run_id=?", (run_id,))
        if row is None:
            raise Conflict("这条消息已经开始执行，不能再删；可以停止它")
        with self.db.tx():
            self.db.execute("DELETE FROM turn_queue WHERE run_id=?", (run_id,))
        self.store.transition(run_id, "cancelled")
        return {"runId": run_id, "cancelled": True}

    def _drain_queue(self, session_id: str) -> None:
        """Start the next waiting message once the conversation is free."""
        try:
            self._queue_table()
            if self._active_run(session_id) is not None:
                return
            row = self.db.one("SELECT * FROM turn_queue WHERE session_id=? ORDER BY created_utc, rowid LIMIT 1",
                              (session_id,))
            if row is None:
                return
            with self.db.tx():
                cursor = self.db.execute("DELETE FROM turn_queue WHERE run_id=?", (row["run_id"],))
            if getattr(cursor, "rowcount", 1) == 0:
                return
            self._turn_executor.submit(self._execute_submitted_turn, session_id, row["run_id"],
                                       row["message_id"], row["client_message_id"], row["run_mode"] or "interactive")
        except Exception:  # noqa: BLE001 - a queue hiccup must not break the finished turn
            logging.getLogger(__name__).exception("could not start the next queued message")

    def _execute_submitted_turn(self, session_id: str, run_id: str, message_id: str,
                                client_message_id: Optional[str], run_mode: str) -> None:
        try:
            self._run_submitted_turn(session_id, run_id, message_id, client_message_id, run_mode)
        finally:
            self._drain_queue(session_id)

    def _run_submitted_turn(self, session_id: str, run_id: str, message_id: str,
                            client_message_id: Optional[str], run_mode: str) -> None:
        try:
            result = self.resume_run(run_id)
            self._finalize_turn_response(session_id, run_id, message_id, client_message_id, result)
        except Exception as exc:  # noqa: BLE001 - background failure must become an observable run/error
            logging.getLogger(__name__).exception("background turn failed: %s", run_id)
            try:
                run = self.store.run(run_id)
                if run["state"] not in ("completed", "failed", "cancelled", "needs_reconciliation"):
                    self.store.transition(run_id, "failed")
                self.journal.append("run.error", {"runId": run_id, "message": str(exc)},
                                    session_id=session_id, book_id=run["bookId"])
                if client_message_id:
                    self.loop._store_turn_response(session_id, client_message_id, {
                        "runId": run_id, "messageId": message_id,
                        "sessionRev": self.journal.session(session_id)["revision"],
                        "state": "failed", "error": str(exc),
                    })
            except Exception:  # noqa: BLE001 - preserve the original worker exception in logs
                logging.getLogger(__name__).exception("could not persist background failure: %s", run_id)

    def _finalize_turn_response(self, session_id: str, run_id: str, message_id: str,
                                client_message_id: Optional[str], result: Dict[str, Any]) -> Dict[str, Any]:
        run = self.store.run(run_id)
        response = {
            "runId": run_id,
            "messageId": message_id,
            "sessionRev": self.journal.session(session_id)["revision"],
            "state": result["run"]["state"],
            "finalText": result.get("finalText", ""),
        }
        if result.get("needsReconciliation"):
            response["needsReconciliation"] = True
        if result.get("awaiting"):
            pending = self.approvals.pending(run["subject"], run_id=run_id)
            if pending:
                full = self.approvals.get(pending["approvalId"])
                response["approval"] = self._approval_dto(full, message_id)
            response["card"] = {"kind": "approval", "runId": run_id}
        if client_message_id:
            self.loop._store_turn_response(session_id, client_message_id, response)
        return response

    def _scope(self, book_id: Optional[str]) -> Dict[str, Any]:
        scope: Dict[str, Any] = {"workspaceId": self.workspace_id, "workspacePath": str(self.root)}
        if book_id:
            row = self.db.one("SELECT root_path FROM books WHERE book_id=?", (book_id,))
            if row is None:
                raise NotFound(f"book {book_id} not found")
            if not self.host_policy.allows_root(row["root_path"]):
                raise Forbidden("book root is outside the host policy")
            scope["bookId"] = book_id
            scope["rootIds"] = [row["root_path"]]
        else:
            if not self.host_policy.allows_root(str(self.root)):
                raise Forbidden("workspace root is outside the host policy")
            scope["rootIds"] = [str(self.root)]
        return scope

    def decide_approval(self, approval_id: str, *, decision: str, nonce: Optional[str] = None,
                        scope_choice: str = "once", expected_policy_rev: Optional[int] = None,
                        author_channel: bool = False) -> Dict[str, Any]:
        if scope_choice not in ("once", "task", "book", "tool", "job", "session", "always"):
            raise Conflict("scopeChoice must be once, task, book, tool, job, session or always")
        approval = self.approvals.get(approval_id)
        if decision == "allow" and int(approval["risk"]) >= 3 and scope_choice != "once":
            raise Conflict("R3 approvals are single-use only; persistent script/shell grants are forbidden")
        if author_channel:
            # The bearer/X-Author-Channel token is the real boundary; the UI's
            # per-approval challenge is not the server nonce.  Use the stored
            # server nonce after the route has verified the author token.
            nonce = self.approvals.get(approval_id).get("nonce") or nonce
        if expected_policy_rev is not None and int(approval["policyRev"]) != int(expected_policy_rev):
            raise Conflict("policy revision changed", details={"currentRev": approval["policyRev"]})
        result = self.approvals.decide(approval_id, decision=decision, nonce=nonce, scope_choice=scope_choice)
        if decision == "allow":
            # An approval authorises this call; "session" keeps the grant for the
            # current book workflow but still expires instead of becoming a
            # forever write-anywhere permission.
            uses = 1 if scope_choice == "once" else ALWAYS_GRANT_USES if scope_choice == "always" \
                else PERSISTENT_GRANT_USES
            expires_at = (approval["expiresAt"] if scope_choice == "once"
                          else iso_utc(self.clock.now() + (ALWAYS_GRANT_TTL if scope_choice == "always"
                                                           else PERSISTENT_GRANT_TTL)))
            grant_constraints = dict(approval.get("constraints") or {})
            grant_scope = approval["scope"]
            if scope_choice == "always":
                # "总是允许": this tool in every book of the workspace, still bound
                # to a named target (account, provider) when the tool has one.
                spec = self.tools.get(approval["toolId"]).spec if self.tools.has(approval["toolId"]) else None
                keep = {"workspaceId", *(getattr(spec, "scope_fields", None) or ())}
                grant_scope = {k: v for k, v in (approval["scope"] or {}).items() if k in keep}
            if scope_choice == "task" and approval.get("runId"):
                # "本任务都允许": this tool for the rest of this run only.
                grant_constraints["runId"] = approval["runId"]
            if scope_choice == "session" and approval.get("runId"):
                # "本次对话都允许": bound to the conversation, not 15 minutes.
                grant_constraints["sessionId"] = self.store.run(approval["runId"])["sessionId"]
            if scope_choice in ("task", "session", "book", "tool", "job", "always"):
                # "此作品以后允许" authorises the tool+scope, not one exact
                # argument blob; keeping argsDigest made the button a 15-minute
                # single-argument grant in disguise.
                grant_constraints.pop("argsDigest", None)
                grant_constraints.pop("args", None)
            self.grants.add(subject=approval["subject"], tool_pattern=approval["toolId"],
                            risk_ceiling=approval["risk"], scope=grant_scope,
                            constraints=grant_constraints,
                            policy_rev=approval["policyRev"] + 1, uses_remaining=uses,
                            expires_at=expires_at, family="approval_once" if scope_choice == "once" else "")
        run_id = approval["runId"]
        if run_id and decision == "allow":
            self.resume_run(run_id)
        elif run_id and decision == "deny":
            # Deny is an author decision that must terminate the waiting call
            # and run; otherwise the card disappears and the run stays in
            # awaiting_approval forever with no UI path to recover it.
            for call in self.store.calls(run_id):
                if call["status"] == "planned" and call["toolId"] == approval["toolId"]:
                    self.store.mark_error(call["callId"], {
                        "code": "approval_denied",
                        "message": "the author denied this operation",
                    })
            run = self.store.run(run_id)
            if run["state"] in ("awaiting_approval", "running", "queued"):
                self.store.transition(run_id, "cancelled")
            self.journal.append("approval.resolved", {
                "approvalId": approval_id,
                "decision": "deny",
                "receipt": result,
            }, session_id=run["sessionId"], book_id=run["bookId"])
            self.journal.append("run.state", {"run": self._run_dto(run_id)},
                                session_id=run["sessionId"], book_id=run["bookId"])
            # Leave a line in the conversation: it tells the author the step was
            # dropped, and the next turn's context then knows it was refused
            # (the PC test had the agent talk as if nothing had been asked).
            what = DENIED_LABELS.get(approval["toolId"], approval["toolId"])
            self.journal.add_message(run["sessionId"], role="assistant",
                                     text=f"好的，你没有同意「{what}」，这一步没有执行，这一轮也停下了。需要的话换个做法告诉我。")
        if run_id:
            self._drain_queue(self.store.run(run_id)["sessionId"])
        return {**result, "runId": run_id}

    def control_run(self, run_id: str, *, action: str, op_id: str, expected_rev: Optional[int] = None,
                    amendment: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Pause / resume / cancel / amend.  Pause takes effect at the next safe
        point (before a model step or a tool call); resume continues from the
        persisted steps on a worker instead of leaving the run queued forever."""
        from cw_core.agent.controls import RunControls

        if action == "resume" and self.store.run(run_id)["state"] != "paused":
            raise Conflict("只有暂停中的任务可以继续；等待确认的任务请在确认卡片上操作")
        result = RunControls(self.store).apply(run_id, action=action, op_id=op_id,
                                               expected_rev=expected_rev, amendment=amendment)
        run = self.store.run(run_id)
        if action == "cancel":
            self.loop.cancel(run_id)
            self._drain_queue(run["sessionId"])
        self.journal.append("run.state", {"run": self._run_dto(run_id)},
                            session_id=run["sessionId"], book_id=run["bookId"])
        if action == "resume":
            self._turn_executor.submit(self._resume_in_background, run_id)
        return result

    def _resume_in_background(self, run_id: str) -> None:
        try:
            self._resume_until_free(run_id)
        finally:
            try:
                self._drain_queue(self.store.run(run_id)["sessionId"])
            except Exception:  # noqa: BLE001
                pass

    def _resume_until_free(self, run_id: str) -> None:
        import time as _time

        try:
            # The paused worker may still be finishing its current step and
            # holding the run; wait for it instead of leaving the run queued.
            for _ in range(600):
                result = self.resume_run(run_id)
                if not result.get("blocked") or self.store.run(run_id)["state"] != "queued":
                    break
                _time.sleep(0.1)
        except Exception as exc:  # noqa: BLE001 - must become an observable run state
            logging.getLogger(__name__).exception("resume failed: %s", run_id)
            try:
                run = self.store.run(run_id)
                if run["state"] not in ("completed", "failed", "cancelled", "needs_reconciliation", "paused"):
                    self.store.transition(run_id, "failed")
                self.journal.append("run.error", {"runId": run_id, "message": str(exc)},
                                    session_id=run["sessionId"], book_id=run["bookId"])
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).exception("could not record resume failure: %s", run_id)

    def resume_run(self, run_id: str) -> Dict[str, Any]:
        run = self.store.run(run_id)
        self.loop.recover(run_id)
        run = self.store.run(run_id)
        if run["state"] == "needs_reconciliation":
            return {"run": run, "events": [], "needsReconciliation": True}
        messages = self.journal.messages(run["sessionId"])
        bound = next(
            (m["text"] for m in reversed(messages)
             if m["role"] == "user" and isinstance(m.get("response"), dict)
             and m["response"].get("runId") == run_id),
            None,
        )
        # Fallback only for legacy rows written before the runId was stored in
        # the message ack; never let a newer turn become this run's instruction.
        user_text = bound if bound is not None else next(
            (m["text"] for m in reversed(messages) if m["role"] == "user"), ""
        )
        return self.loop.execute(run_id, user_text=user_text, scope=self._scope(run["bookId"]),
                                 run_mode=run.get("runMode") or "interactive")

    def recover_run(self, run_id: str) -> Dict[str, Any]:
        return self.loop.recover(run_id)

    def run_queued(self, limit: int = 1) -> List[Dict[str, Any]]:
        """Execute runs stranded after a process restart (queued, no worker)."""
        self._queue_table()
        # Messages waiting behind a busy conversation are not stranded; they
        # start when that conversation frees up.
        for row in self.db.query("SELECT DISTINCT session_id FROM turn_queue"):
            self._drain_queue(row["session_id"])
        rows = self.db.query(
            "SELECT run_id FROM runs WHERE state='queued' AND run_id NOT IN (SELECT run_id FROM turn_queue)"
            " ORDER BY created_utc LIMIT ?",
            (int(max(1, limit)),),
        )
        results: List[Dict[str, Any]] = []
        for row in rows:
            try:
                results.append(self.resume_run(row["run_id"]))
            except Exception as exc:  # noqa: BLE001 - one bad run must not stop the reaper
                results.append({"runId": row["run_id"], "error": f"{type(exc).__name__}: {exc}"})
        return results

    # -- costs ------------------------------------------------------------
    def costs(self, **filters) -> Dict[str, Any]:
        return self.ledger.costs(**filters)

    def upsert_price(self, provider_id: str, model_id: str, rate: Dict[str, Any], expected_rev: int) -> Dict[str, Any]:
        return self.prices.upsert(provider_id, model_id, expected_rev=expected_rev, rate=rate)

    def capabilities(self) -> Dict[str, Any]:
        return {
            "contractMajor": 1,
            "workspaceId": self.workspace_id,
            "generation": "G1",
            "available": {
                "agentLoop": "local",
                "models": self.model.__class__.__name__,
                "search": "unavailable" if self.services.get("search") is None else "configured",
                "fanqie": "fixture" if self.fanqie is not None else "unavailable",
            },
            "host": self.host.to_dict(),
        }

    def events(self, session_id: str, after: int = 0, limit: int = 500) -> List[Dict[str, Any]]:
        rows = self.journal.events_after(session_id, after, limit)
        messages = self.journal.messages(session_id)
        message_id = messages[-1]["messageId"] if messages else ""
        mapped: List[Dict[str, Any]] = []
        for event in rows:
            payload = event.get("payload") or {}
            kind = event.get("type")
            if kind == "approval.required":
                approval = payload.get("approval") or {}
                # Old journal rows may contain the server challenge. Redact even
                # if the approval record can no longer be resolved.
                event = {**event, "payload": {**payload, "approval": {k: v for k, v in approval.items() if k != "nonce"}}}
                approval_id = approval.get("approvalId")
                if approval_id:
                    try:
                        full = self.approvals.get(approval_id)
                    except Exception:
                        full = None
                    if full:
                        event = {**event, "type": "approval.requested",
                                 "payload": {"approval": self._approval_dto(full, message_id)}}
            elif kind in ("run.queued", "run.started", "run.completed", "run.error", "run.stalled"):
                run_id = payload.get("runId")
                if run_id:
                    try:
                        run = self._run_dto(run_id)
                    except Exception:
                        run = None
                    if run:
                        event = {**event, "type": "run.state", "payload": {"run": run}}
            elif kind == "text.delta":
                event = {**event, "type": "message.delta",
                         "payload": {"runId": payload.get("runId"), "text": payload.get("text", "")}}
            elif kind in ("tool.call", "tool.result", "tool.error"):
                step = self._step_dto(event)
                if step:
                    event = {**event, "type": "tool.result" if kind != "tool.call" else "tool.intent",
                             "payload": {"step": step}}
            mapped.append(event)
        return mapped

    def _run_dto(self, run_id: str) -> Optional[Dict[str, Any]]:
        try:
            raw = self.store.run(run_id)
        except NotFound:
            return None
        step_count = int(self.db.scalar(
            "SELECT COUNT(*) FROM tool_calls WHERE run_id=?", (raw["runId"],)
        ) or 0)
        return {
            "runId": raw["runId"],
            "status": raw["state"],
            "rev": raw["rev"],
            "phase": raw.get("purpose") or "",
            "planRev": raw["planRev"],
            "model": None,
            "startedAt": raw["createdUtc"],
            "updatedAt": raw["updatedUtc"],
            "stepCount": step_count,
        }

    def _step_dto(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        payload = event.get("payload") or {}
        call_id = payload.get("callId")
        if not call_id:
            return None
        row = self.db.one("SELECT * FROM tool_calls WHERE call_id=?", (call_id,))
        if row is None:
            return None
        status = {"succeeded": "completed", "failed": "failed"}.get(row["status"], "started")
        return {
            "stepId": call_id,
            "runId": row["run_id"],
            "toolId": row["tool_id"],
            "status": status,
            "summary": row["tool_id"],
        }

    def _approval_dto(self, full: Dict[str, Any], message_id: str) -> Dict[str, Any]:
        scope = full.get("scope") or {}
        roots = scope.get("rootIds") or []
        scope_label = ", ".join(str(item) for item in roots) if isinstance(roots, list) else str(scope)
        extras = [f"{key}={value}" for key, value in scope.items()
                  if key not in ("workspaceId", "workspacePath", "bookId", "rootIds", "domainIds")]
        if extras:
            scope_label = f"{scope_label} · " + ", ".join(extras) if scope_label else ", ".join(extras)
        state = full.get("state", "pending")
        pending = state == "pending"
        constraints = full.get("constraints") or {}
        args = constraints.get("args") if isinstance(constraints, dict) else None
        preview = ApprovalService._summarize(full["toolId"], args) if isinstance(args, dict) else ""
        return {
            "approvalId": full["approvalId"],
            "messageId": message_id,
            "opId": full["approvalId"],
            "operation": full.get("operation") or full["toolId"],
            "preview": preview,
            "scope": scope_label or "作品工作区",
            "destination": full["toolId"],
            "budget": None,
            "risk": f"R{int(full['risk'])}",
            "policyRev": full["policyRev"],
            "expiresAt": full.get("expiresAt"),
            "status": "pending" if pending else "resolved",
            "scopeChoice": full.get("scopeChoice"),
            "decision": None if pending else (
                "deny" if state == "deny"
                else "approve_once" if full.get("scopeChoice") in (None, "once")
                else "approve_always"
            ),
        }

    def snapshot(self, session_id: str) -> Dict[str, Any]:
        """Canonical workbench snapshot: session + messages + current run + pending approval."""
        session = self.journal.session(session_id)
        messages = self.journal.messages(session_id)
        message_id = messages[-1]["messageId"] if messages else ""
        self._queue_table()
        self._rewind_tables()
        # Messages waiting in the queue are listed under "queue", not as the run.
        row = self.db.one(
            "SELECT run_id FROM runs WHERE session_id=? AND run_id NOT IN (SELECT run_id FROM turn_queue)"
            " AND run_id NOT IN (SELECT run_id FROM rewound_runs)"
            " ORDER BY state IN ('queued','running','awaiting_approval','paused') DESC,"
            " created_utc DESC, rowid DESC LIMIT 1",
            (session_id,),
        )
        run = None
        approvals: List[Dict[str, Any]] = []
        if row is not None:
            run = self._run_dto(row["run_id"])
            pending_rows = self.db.query(
                "SELECT a.approval_id, a.run_id FROM approvals a"
                " JOIN runs r ON r.run_id=a.run_id"
                " WHERE r.session_id=? AND a.state='pending'"
                " AND a.run_id NOT IN (SELECT run_id FROM rewound_runs)"
                " AND (a.expires_at IS NULL OR a.expires_at > ?)"
                " ORDER BY a.created_utc, a.rowid",
                (session_id, iso_utc(self.clock.now())),
            )
            for pending in pending_rows:
                try:
                    full = self.approvals.get(pending["approval_id"])
                except Exception:
                    full = None
                if full:
                    target = message_id
                    for message in reversed(messages):
                        response = message.get("response")
                        if isinstance(response, dict) and response.get("runId") == pending["run_id"]:
                            target = message["messageId"]
                            break
                    approvals.append(self._approval_dto(full, target))
        traces = getattr(self.loop, "traces", None)
        if traces is not None:
            try:
                if run is not None:
                    run["trace"] = traces.for_run(run["runId"])
                found = traces.for_messages([m["messageId"] for m in messages if m.get("role") == "assistant"])
                for message in messages:
                    if message["messageId"] in found:
                        message["trace"] = found[message["messageId"]]
            except Exception:  # noqa: BLE001 - the thinking view is optional
                pass
        return {
            "session": session,
            "asOfSeq": self.journal.last_seq(session_id),
            "messages": messages,
            "run": run,
            "approvals": approvals,
            "plan": self._pending_plan(session_id, run, messages),
            "queue": self.queued_turns(session_id),
            "question": self._pending_question(session_id, run),
            "resources": {},
        }

    def _pending_plan(self, session_id: str, run: Optional[Dict[str, Any]],
                      messages: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """The latest plan-mode answer, until the author approves, edits or drops it."""
        if not run or run.get("phase") != "plan" or run.get("status") != "completed":
            return None
        decided = self.db.one("SELECT 1 FROM plan_decisions WHERE run_id=?", (run["runId"],)) \
            if self._plan_table() else None
        if decided:
            return None
        text = next((m.get("text") for m in reversed(messages) if m.get("role") == "assistant"), "")
        return {"planId": run["runId"], "text": text or "", "status": "pending"}

    def _plan_table(self) -> bool:
        self.db.execute("CREATE TABLE IF NOT EXISTS plan_decisions (run_id TEXT PRIMARY KEY, decision TEXT NOT NULL,"
                        " decided_utc TEXT NOT NULL)")
        return True

    def decide_plan(self, plan_id: str, *, decision: str, text: Optional[str] = None,
                    client_message_id: Optional[str] = None) -> Dict[str, Any]:
        if decision not in ("approve", "edit", "reject"):
            raise Invalid("decision must be approve, edit or reject")
        run = self.store.run(plan_id)
        if str(run.get("purpose") or "") != "plan" or run["state"] != "completed":
            raise Conflict("this run is not a finished plan")
        self._plan_table()
        if self.db.one("SELECT 1 FROM plan_decisions WHERE run_id=?", (plan_id,)):
            raise Conflict("this plan was already decided")
        messages = self.journal.messages(run["sessionId"])
        plan_text = text if decision == "edit" else next(
            (m.get("text") for m in reversed(messages) if m.get("role") == "assistant"), "")
        if decision == "edit" and not str(text or "").strip():
            raise Invalid("edit needs the revised plan text")
        with self.db.tx():
            self.db.execute("INSERT INTO plan_decisions (run_id, decision, decided_utc) VALUES (?,?,?)",
                            (plan_id, decision, iso_utc(self.clock.now())))
        self.journal.append("plan.decided", {"planId": plan_id, "decision": decision},
                            session_id=run["sessionId"], book_id=run["bookId"])
        if decision == "reject":
            return {"planId": plan_id, "decision": decision}
        prompt = ("作者已确认下面的计划，请按计划执行，遇到需要确认的步骤照常请作者确认：\n"
                  if decision == "approve" else "作者修改了计划，请按修改后的计划执行：\n") + str(plan_text or "")
        accepted = self.submit_turn_async(run["sessionId"], prompt,
                                          client_message_id=client_message_id or f"plan-{plan_id}-{decision}")
        return {"planId": plan_id, "decision": decision, "turn": accepted}

    def close(self) -> None:
        self._turn_executor.shutdown(wait=True, cancel_futures=False)
        for store in self._books.values():
            store.close()
        self.db.close()
