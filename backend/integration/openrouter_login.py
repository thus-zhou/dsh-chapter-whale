"""Sign in with OpenRouter: the author approves in the browser, we get a key.

Follows OpenRouter's official OAuth PKCE flow
(openrouter.ai/docs/guides/overview/auth/oauth):

* send the browser to ``https://openrouter.ai/auth`` with ``callback_url``,
  ``code_challenge`` (S256) and ``state``;
* OpenRouter redirects to the loopback ``callback_url`` with ``code`` (and
  our ``state`` back);
* ``POST https://openrouter.ai/api/v1/auth/keys`` with the code and the
  verifier returns a normal OpenRouter API key owned by the author.

The key is then saved like any pasted key (see ``provider_api``), so model
calls, pricing and the picker work unchanged.  The author can set a credit
limit or an expiry on OpenRouter's own consent page.  Nothing here ever logs
or returns the key or the code.
"""
from __future__ import annotations

import html
import json
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Callable, Dict, List, Optional

from .chatgpt_login import pkce_pair

AUTH_URL = "https://openrouter.ai/auth"
KEY_URL = "https://openrouter.ai/api/v1/auth/keys"
API_BASE = "https://openrouter.ai/api/v1"
CALLBACK_PATH = "/openrouter/callback"
DEFAULT_PORT = 0  # any free port; OpenRouter accepts localhost on any port
KEY_LABEL = "码章鲸 ChapterWhale"
LOGIN_TTL = 600  # OpenRouter codes expire 10 minutes after issuance

Opener = Callable[..., Any]


class LoginError(RuntimeError):
    pass


_LOCK = threading.RLock()
_FLOWS: Dict[str, "LoginFlow"] = {}

_PAGE = ("<!doctype html><meta charset=utf-8><title>码章鲸</title>"
         "<body style='font-family:system-ui;text-align:center;padding:64px'>"
         "<h2>{title}</h2><p>{text}</p></body>")


def exchange(code: str, verifier: str, *, opener: Optional[Opener] = None) -> str:
    """Trade the one-time code for the author's API key."""
    body = json.dumps({"code": code, "code_verifier": verifier, "code_challenge_method": "S256"}).encode("utf-8")
    request = urllib.request.Request(KEY_URL, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", "ChapterWhale")
    try:
        with (opener or urllib.request.urlopen)(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise LoginError("授权码无效或已过期（10 分钟内有效），请重新登录") from None
        raise LoginError(f"OpenRouter 返回 HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise LoginError("无法连接 OpenRouter，请检查网络或代理") from exc
    key = payload.get("key") if isinstance(payload, dict) else None
    if not isinstance(key, str) or not key.strip() or len(key) > 4096 or any(ch.isspace() for ch in key.strip()):
        raise LoginError("OpenRouter 没有返回可用的 Key")
    return key.strip()


class _Server(HTTPServer):
    allow_reuse_address = False


class _Server6(_Server):
    address_family = socket.AF_INET6


class LoginFlow:
    """One sign-in attempt: loopback listener + PKCE state, finished by the callback."""

    def __init__(self, *, on_key: Callable[[str], Any], opener: Optional[Opener] = None,
                 port: int = DEFAULT_PORT) -> None:
        self.on_key = on_key
        self.opener = opener
        self.id = uuid.uuid4().hex
        self.state = secrets.token_urlsafe(24)
        self.verifier, self.challenge = pkce_pair()
        self.status = "pending"
        self.error: Optional[str] = None
        self.provider_id: Optional[str] = None
        self.created = time.time()
        self.servers = self._listen(port)
        self.redirect_uri = f"http://localhost:{self.servers[0].server_address[1]}{CALLBACK_PATH}"

    def _handler(self):
        flow = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # never log query strings (they hold the code)
                pass

            def do_GET(self):  # noqa: N802
                parts = urllib.parse.urlsplit(self.path)
                if parts.path != CALLBACK_PATH:
                    self.send_response(404)
                    self.end_headers()
                    return
                ok = flow.complete(dict(urllib.parse.parse_qsl(parts.query)))
                body = _PAGE.format(title="登录成功" if ok else "登录没有完成",
                                    text="可以关掉这个页面，回到 DSH 继续。" if ok
                                    else html.escape(flow.error or "请回到 DSH 重试。"))
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        return Handler

    def _listen(self, port: int) -> List[HTTPServer]:
        """Bind 127.0.0.1 (and ::1 on the same port when possible): the
        callback says ``localhost``, which a browser may resolve either way."""
        handler = self._handler()
        first: Optional[HTTPServer] = None
        for candidate in (port, 0):
            try:
                first = _Server(("127.0.0.1", candidate), handler)
                break
            except OSError:
                continue
        if first is None:  # pragma: no cover - port 0 always binds
            raise LoginError("无法在本机开启登录回调")
        servers = [first]
        try:
            servers.append(_Server6(("::1", first.server_address[1]), handler))
        except OSError:
            pass  # no IPv6 loopback, or the port is taken there
        for server in servers:
            server.timeout = 1
            threading.Thread(target=self._serve, args=(server,), daemon=True).start()
        return servers

    def _serve(self, server: HTTPServer) -> None:
        while self.status == "pending" and time.time() - self.created < LOGIN_TTL:
            server.handle_request()
        with _LOCK:
            if self.status == "pending":
                self.status, self.error = "expired", "登录超时，请重新开始"
        server.server_close()

    def stop(self) -> None:
        with _LOCK:
            if self.status == "pending":
                self.status, self.error = "cancelled", "已取消登录"

    @property
    def authorize_url(self) -> str:
        query = {"callback_url": self.redirect_uri, "code_challenge": self.challenge,
                 "code_challenge_method": "S256", "state": self.state, "key_label": KEY_LABEL}
        return AUTH_URL + "?" + urllib.parse.urlencode(query)

    def complete(self, params: Dict[str, str]) -> bool:
        with _LOCK:
            if self.status != "pending":
                return False
            if not secrets.compare_digest(str(params.get("state") or ""), self.state):
                self.error = "登录状态不匹配，请重新开始"
                return False  # keep waiting: a stray request must not end the flow
            code = str(params.get("code") or "")
            if not code:
                self.status, self.error = "error", "你取消了授权，或 OpenRouter 没有返回授权码"
                return False
            self.status = "exchanging"
        try:
            key = exchange(code, self.verifier, opener=self.opener)
            self.provider_id = self.on_key(key)
        except LoginError as exc:
            with _LOCK:
                self.status, self.error = "error", str(exc)
            return False
        except Exception as exc:  # noqa: BLE001 - saving the key failed; say so without the key
            with _LOCK:
                self.status, self.error = "error", f"保存 Key 失败：{type(exc).__name__}"
            return False
        with _LOCK:
            self.status = "success"
        return True

    def view(self) -> Dict[str, Any]:
        status = "pending" if self.status == "exchanging" else self.status
        out: Dict[str, Any] = {"loginId": self.id, "status": status, "error": self.error}
        if status == "pending":
            out["authorizeUrl"] = self.authorize_url
        if status == "success":
            out["providerId"] = self.provider_id
        return out


def start(**kwargs: Any) -> Dict[str, Any]:
    with _LOCK:
        for flow in list(_FLOWS.values()):
            flow.stop()
        _FLOWS.clear()
        flow = LoginFlow(**kwargs)
        _FLOWS[flow.id] = flow
        return flow.view()


def poll(login_id: str) -> Dict[str, Any]:
    flow = _FLOWS.get(str(login_id or ""))
    if flow is None:
        raise KeyError("登录已过期，请重新开始")
    return flow.view()


def cancel_all() -> None:
    with _LOCK:
        for flow in list(_FLOWS.values()):
            flow.stop()
