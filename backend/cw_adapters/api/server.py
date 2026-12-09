"""FastAPI v1 surface.  The author channel token is required for approvals."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, Literal, Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from cw_core.errors import CwError

AUTHOR_HEADER = "x-author-channel"
BOOTSTRAP_HEADER = "X-ChapterWhale-Bootstrap"


class BookBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ChapterBody(BaseModel):
    number: int = Field(ge=1, le=100000)
    title: Optional[str] = Field(default=None, max_length=200)
    text: str = ""


class SessionBody(BaseModel):
    bookId: Optional[str] = None
    label: str = ""


class TurnBody(BaseModel):
    clientMessageId: str = Field(min_length=1)
    text: str = Field(min_length=1)
    attachmentRefs: list = Field(default_factory=list)
    expectedSessionRev: Optional[int] = None
    budget: Optional[Dict[str, Any]] = None
    scene: Optional[str] = None
    mode: Literal["auto", "chat", "plan"] = "auto"
    queue: Literal["parallel", "after", "steer"] = "parallel"


class RewindBody(BaseModel):
    messageId: str
    mode: str
    includeEdited: bool = False


class AnswerBody(BaseModel):
    choice: Optional[int] = None
    text: Optional[str] = Field(default=None, max_length=4000)
    delegate: bool = False


class QueueEditBody(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class PlanDecisionBody(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    text: Optional[str] = None
    clientMessageId: Optional[str] = None


class DecisionBody(BaseModel):
    decision: Literal["allow", "deny"]
    nonce: Optional[str] = None
    scopeChoice: Literal["once", "task", "book", "tool", "job", "session", "always"] = "once"
    expectedPolicyRev: Optional[int] = None


class ControlBody(BaseModel):
    opId: str
    action: str
    expectedRev: Optional[int] = None
    amendment: Optional[Dict[str, Any]] = None


class AgentSettingsBody(BaseModel):
    providerId: Optional[str] = None
    modelId: Optional[str] = None
    effort: Optional[str] = None


class SubAgentBody(BaseModel):
    mode: Optional[str] = None          # "inherit" (follow DSH) or "custom"
    providerId: Optional[str] = None
    modelId: Optional[str] = None
    effort: Optional[str] = None
    option: Optional[str] = None        # polisher: key/all/none; reviewer: strict/e_decides


class ProviderKeyBody(BaseModel):
    presetId: str
    apiKey: str


class PriceBody(BaseModel):
    opId: str = ""
    modelId: str
    expectedRev: Optional[int] = None
    currency: str = "CNY"
    effectiveFromUtc: Optional[str] = None
    input: str
    output: str
    cacheRead: Optional[str] = None
    cacheWrite: Optional[str] = None
    reasoning: Optional[str] = None


class CommitBody(BaseModel):
    opId: str
    expectedVersionId: Optional[str] = None
    draftEpoch: int = 0
    text: Optional[str] = None
    patch: Optional[Dict[str, Any]] = None


class AuthorPublishBody(BaseModel):
    versionId: str
    accountId: str
    remoteBookId: str
    remoteChapterSlot: str
    mode: str = "now"
    scheduledUtc: Optional[str] = None
    policyRev: int = 0


def _error(exc: CwError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.to_dict())


def create_app(
    application,
    author_token: Optional[str] = None,
    prefix: str = "/api/v1",
    bootstrap_ttl_seconds: float = 60.0,
) -> FastAPI:
    app = FastAPI(title="ChapterWhale Agent v1", version="1.0.0",
                  docs_url=None, redoc_url=None, openapi_url=None)
    PREFIX = prefix.rstrip("/")
    if not author_token:
        raise ValueError("an explicit author_token is required; implicit token bootstrap is disabled")
    token = author_token
    bootstrap_lock = threading.Lock()
    bootstrap_codes: Dict[str, float] = {}

    def issue_bootstrap_code(ttl_seconds: Optional[float] = None) -> str:
        ttl = float(bootstrap_ttl_seconds if ttl_seconds is None else ttl_seconds)
        code = secrets.token_urlsafe(32)
        now = time.monotonic()
        with bootstrap_lock:
            expired = [key for key, exp in bootstrap_codes.items() if exp <= now]
            for key in expired:
                bootstrap_codes.pop(key, None)
            bootstrap_codes[code] = now + ttl
        return code

    app.state.application = application
    app.state.author_token = token
    app.state.issue_bootstrap_code = issue_bootstrap_code
    app.state.bootstrap_code = issue_bootstrap_code()
    allowed_hosts = {
        item.strip().lower()
        for item in os.environ.get("CW_ALLOWED_HOSTS", "127.0.0.1,localhost,::1").split(",")
        if item.strip()
    }

    def _authorized(request: Request) -> bool:
        channel = request.headers.get(AUTHOR_HEADER)
        if channel and secrets.compare_digest(channel, token):
            return True
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return secrets.compare_digest(auth[7:].strip(), token)
        return False

    @app.middleware("http")
    async def _guard(request: Request, call_next):
        host = urlsplit(f"//{request.headers.get('host', '')}").hostname or ""
        if not host or host.lower() not in allowed_hosts:
            return JSONResponse(status_code=403, content={"code": "forbidden",
                                                          "message": "host is not allowed", "retryable": False,
                                                          "details": {}, "opId": None})
        path = request.url.path.rstrip("/") or "/"
        public = path.endswith("/capabilities") or path.endswith("/health")
        has_bootstrap = path.endswith("/auth/session") and bool(request.headers.get(BOOTSTRAP_HEADER))
        if path.startswith(PREFIX or "/") and not public and not has_bootstrap and not _authorized(request):
            return JSONResponse(status_code=403, content={"code": "forbidden",
                                                          "message": "author channel required", "retryable": False,
                                                          "details": {}, "opId": None})
        response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(CwError)
    async def _cw_error(request: Request, exc: CwError):
        return _error(exc)

    def _require_author(channel: Optional[str]) -> None:
        if not channel or not secrets.compare_digest(channel, token):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})

    @app.get(PREFIX + "/capabilities")
    def capabilities():
        return application.capabilities()

    @app.get(PREFIX + "/auth/session")
    def auth_session(request: Request):
        # Loopback and X-Novel-Helper are not identities: model-driven local
        # requests can set both.  Bootstrap requires a one-time code or an
        # already-verified author credential (which never echoes the token).
        peer = request.client.host if request.client is not None else ""
        if peer not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(status_code=403, detail={"code": "forbidden",
                                                         "message": "author bootstrap is loopback-only"})
        provided = (request.headers.get(BOOTSTRAP_HEADER) or "").strip()
        if provided:
            now = time.monotonic()
            with bootstrap_lock:
                expired = [key for key, exp in bootstrap_codes.items() if exp <= now]
                for key in expired:
                    bootstrap_codes.pop(key, None)
                exp = bootstrap_codes.pop(provided, None)
            if exp is None or exp <= now:
                raise HTTPException(
                    status_code=403,
                    detail={"code": "forbidden", "message": "bootstrap code is invalid, expired, or already used"},
                )
            return {"token": token, "header": AUTHOR_HEADER, "bootstrapMode": "one_time"}
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden",
                                                         "message": "author channel required"})
        return {"authenticated": True, "header": AUTHOR_HEADER, "bootstrapMode": "verified"}

    @app.get(PREFIX + "/books")
    def books():
        return {"books": application.list_titles()}

    @app.post(PREFIX + "/books")
    def create_book(body: BookBody):
        return application.create_book(body.title)

    @app.get(PREFIX + "/books/{book_id}/chapters")
    def list_chapters(book_id: str):
        return {"chapters": application.open_book(book_id).chapters()}

    @app.post(PREFIX + "/books/{book_id}/chapters")
    def create_chapter(book_id: str, body: ChapterBody):
        store = application.open_book(book_id)
        try:
            return store.add_chapter(number=body.number, title=body.title or f"第{body.number}章",
                                     text=body.text)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail={"code": "conflict",
                                                          "message": f"chapter {body.number} already exists"}) from exc

    @app.get(PREFIX + "/models")
    def models():
        return {"models": application.model.list_models()}

    @app.get(PREFIX + "/tasks")
    def tasks(projectId: str = "", active: bool = False):
        engine = getattr(application, "engine", None)
        if engine is None:
            return {"tasks": []}
        return engine.tasks(project_id=projectId, active=active)

    @app.get(PREFIX + "/settings/agent")
    def agent_settings():
        return application.agent_settings()

    @app.put(PREFIX + "/settings/agent")
    def update_agent_settings(body: AgentSettingsBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.update_agent_settings(provider_id=body.providerId, model_id=body.modelId,
                                                 effort=body.effort)

    @app.put(PREFIX + "/settings/sub-agents/{agent_id}")
    def update_sub_agent(agent_id: str, body: SubAgentBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.update_sub_agent(agent_id, mode=body.mode, provider_id=body.providerId,
                                            model_id=body.modelId, effort=body.effort, option=body.option)

    @app.get(PREFIX + "/projects/{project_id}/chapters/{chapter}/versions")
    def chapter_versions(project_id: str, chapter: int):
        return application.chapter_history("list", project_id, chapter)

    @app.get(PREFIX + "/projects/{project_id}/chapters/{chapter}/diff")
    def chapter_diff(project_id: str, chapter: int, request: Request):
        params = request.query_params
        return application.chapter_history("diff", project_id, chapter, **{
            "from": params.get("from") or "", "to": params.get("to") or "current"})

    @app.post(PREFIX + "/projects/{project_id}/chapters/{chapter}/restore")
    def chapter_restore(project_id: str, chapter: int, body: Dict[str, Any], request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.chapter_history("restore", project_id, chapter,
                                           versionId=str(body.get("versionId") or ""))

    @app.get(PREFIX + "/settings/preferences")
    def preferences():
        return application.preferences_view()

    @app.put(PREFIX + "/settings/preferences")
    def update_preferences(body: Dict[str, Any], request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.update_preferences(body)

    @app.post(PREFIX + "/settings/subscriptions/{sub}/login")
    def subscription_login(sub: Literal["chatgpt", "openrouter"], request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.subscription_action("start", sub=sub)

    @app.get(PREFIX + "/settings/subscriptions/{sub}/login/{login_id}")
    def subscription_login_poll(sub: Literal["chatgpt", "openrouter"], login_id: str, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.subscription_action("poll", login_id, sub=sub)

    @app.delete(PREFIX + "/settings/subscriptions/{sub}")
    def subscription_logout(sub: Literal["chatgpt", "openrouter"], request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.subscription_action("logout", sub=sub)

    @app.post(PREFIX + "/settings/providers")
    def configure_provider(body: ProviderKeyBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.configure_provider(body.presetId, body.apiKey)

    @app.post(PREFIX + "/projects/{project_id}/session")
    def project_session(project_id: str):
        return application.project_session(project_id)

    @app.post(PREFIX + "/sessions")
    def create_session(body: SessionBody):
        return application.create_session(book_id=body.bookId, label=body.label)

    @app.post(PREFIX + "/books/{book_id}/sessions")
    def create_book_session(book_id: str, body: SessionBody):
        return application.create_session(book_id=book_id, label=body.label)

    @app.get(PREFIX + "/sessions/{session_id}/snapshot")
    def snapshot(session_id: str):
        return application.snapshot(session_id)

    @app.post(PREFIX + "/sessions/{session_id}/turns", status_code=202)
    def submit_turn(session_id: str, body: TurnBody):
        return application.submit_turn_async(session_id, body.text, client_message_id=body.clientMessageId,
                                             attachments=body.attachmentRefs,
                                             expected_session_rev=body.expectedSessionRev,
                                             budget=body.budget, scene=body.scene, mode=body.mode,
                                             queue=body.queue)

    @app.post(PREFIX + "/questions/{question_id}/answer")
    def answer_question(question_id: str, body: AnswerBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.answer_question(question_id, choice=body.choice, text=body.text, delegate=body.delegate)

    @app.get(PREFIX + "/sessions/{session_id}/rewind")
    def rewind_preview(session_id: str, request: Request):
        return application.rewind_preview(session_id, str(request.query_params.get("messageId") or ""))

    @app.post(PREFIX + "/sessions/{session_id}/rewind")
    def rewind(session_id: str, body: RewindBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.rewind(session_id, body.messageId, mode=body.mode, include_edited=body.includeEdited)

    @app.get(PREFIX + "/projects/{project_id}/sessions")
    def project_sessions(project_id: str):
        return application.project_sessions(project_id)

    @app.post(PREFIX + "/sessions/{session_id}/activate")
    def activate_session(session_id: str, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.activate_session(session_id)

    @app.get(PREFIX + "/sessions/{session_id}/queue")
    def session_queue(session_id: str):
        return {"queue": application.queued_turns(session_id)}

    @app.put(PREFIX + "/queue/{run_id}")
    def edit_queued(run_id: str, body: QueueEditBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.edit_queued_turn(run_id, body.text)

    @app.delete(PREFIX + "/queue/{run_id}")
    def delete_queued(run_id: str, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.delete_queued_turn(run_id)

    @app.post(PREFIX + "/plans/{plan_id}/decision")
    def decide_plan(plan_id: str, body: PlanDecisionBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.decide_plan(plan_id, decision=body.decision, text=body.text,
                                       client_message_id=body.clientMessageId)

    @app.get(PREFIX + "/sessions/{session_id}/events")
    async def events(session_id: str, after: int = Query(0, ge=0),
                     last_event_id: Optional[str] = Header(None, alias="Last-Event-ID")):
        cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else after

        # SSE has already sent 200 by the time stream() runs; a pruned cursor
        # would then look like a clean close and the client would reconnect
        # forever.  Probe the cursor before committing the response.
        try:
            application.events(session_id, cursor, limit=1)
        except CwError as exc:
            return JSONResponse(status_code=409, content={"code": "resync_required",
                                                          "message": exc.message,
                                                          "retryable": True,
                                                          "details": {}})

        async def stream():
            nonlocal cursor
            idle = 0
            while idle < 60:
                batch = application.events(session_id, cursor, limit=200)
                if batch:
                    idle = 0
                    for event in batch:
                        cursor = event["seq"]
                        payload = json.dumps(event, ensure_ascii=False)
                        yield f"id: {event['seq']}\ndata: {payload}\n\n"
                else:
                    idle += 1
                await asyncio.sleep(0.5)
            yield "event: heartbeat\ndata: {}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post(PREFIX + "/runs/{run_id}/controls")
    def controls(run_id: str, body: ControlBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.control_run(run_id, action=body.action, op_id=body.opId,
                                       expected_rev=body.expectedRev, amendment=body.amendment)

    @app.post(PREFIX + "/runs/{run_id}/recover")
    def recover(run_id: str, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.recover_run(run_id)

    @app.post(PREFIX + "/approvals/{approval_id}/decision")
    def decide(approval_id: str, body: DecisionBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        return application.decide_approval(approval_id, decision=body.decision, nonce=body.nonce,
                                           scope_choice=body.scopeChoice,
                                           expected_policy_rev=body.expectedPolicyRev,
                                           author_channel=True)

    @app.get(PREFIX + "/costs")
    def costs(bookId: Optional[str] = None, chapterId: Optional[str] = None,
              fromUtc: Optional[str] = None, toUtc: Optional[str] = None,
              from_: Optional[str] = Query(None, alias="from"),
              to: Optional[str] = Query(None, alias="to"),
              tz: Optional[str] = None,
              limit: int = 5000, cursor: Optional[str] = None,
              groupBy: str = "day"):
        return application.costs(book_id=bookId, chapter_id=chapterId,
                                 from_utc=fromUtc or from_, to_utc=toUtc or to,
                                 group_by=groupBy, limit=limit, cursor=cursor)

    @app.put(PREFIX + "/providers/{provider_id}/prices")
    def price(provider_id: str, body: PriceBody):
        return application.prices.upsert(
            provider_id, body.modelId, expected_rev=int(body.expectedRev or 0),
            rate={"currency": body.currency, "input": body.input, "output": body.output,
                  "cacheRead": body.cacheRead, "cacheWrite": body.cacheWrite,
                  "reasoning": body.reasoning, "effectiveFromUtc": body.effectiveFromUtc},
            op_id=body.opId,
        )

    @app.post(PREFIX + "/books/{book_id}/chapters/{chapter_id}/commits")
    def commit(book_id: str, chapter_id: str, body: CommitBody):
        store = application.open_book(book_id)
        patch = body.patch
        if patch is not None:
            from cw_domain.books.patches import Patch

            patch = Patch(base_version_id=patch.get("baseVersionId"), hunks=patch.get("hunks") or [],
                          anchor=patch.get("anchor"), op_id=body.opId)
        return store.commit(chapter_id, expected_version_id=body.expectedVersionId, draft_epoch=body.draftEpoch,
                            text=body.text, patch=patch, op_id=body.opId)

    @app.post(PREFIX + "/books/{book_id}/publications/author-approve")
    def author_approve_publish(book_id: str, body: AuthorPublishBody, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        store = application.open_book(book_id)
        version = store.version(body.versionId)
        return application.publication.create_intent(
            book_id=book_id, account_id=body.accountId, remote_book_id=body.remoteBookId,
            remote_chapter_slot=str(body.remoteChapterSlot), version_id=body.versionId,
            body_sha256=version["bodySha256"], policy_rev=body.policyRev,
            mode=body.mode, scheduled_utc=body.scheduledUtc, op_id=f"author-{body.versionId}",
            author_approved=True,
        )

    @app.post(PREFIX + "/books/{book_id}/jobs")
    def create_job(book_id: str, body: Dict[str, Any]):
        spec = dict(body)
        spec.pop("principalId", None)
        missing = [key for key in ("kind", "schedule", "tz") if key not in spec]
        if missing:
            raise HTTPException(status_code=422, detail={"code": "invalid_request",
                                                          "message": f"missing job field(s): {', '.join(missing)}"})
        spec["bookId"] = book_id
        return application.jobs.create(spec)

    @app.get(PREFIX + "/books/{book_id}/briefs")
    def briefs(book_id: str):
        rows = application.db.query("SELECT brief_id FROM briefs WHERE book_id=? ORDER BY created_utc DESC",
                                    (book_id,))
        return {"briefs": [application.readers.brief(row["brief_id"]) for row in rows]}

    @app.post(PREFIX + "/briefs/{brief_id}/adoptions")
    def adopt(brief_id: str, body: Dict[str, Any]):
        return application.readers.adopt(body["suggestionId"], op_id=body["opId"],
                                         expected_version_id=body.get("expectedVersionId"))

    @app.get(PREFIX + "/grants")
    def grants(subject: str = "author:local"):
        return {"grants": application.grants.for_subject(subject)}

    @app.post(PREFIX + "/grants/{grant_id}/revoke")
    def revoke(grant_id: str, request: Request):
        if not _authorized(request):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "author channel required"})
        application.grants.revoke(grant_id)
        return {"grantId": grant_id, "revoked": True}

    return app
