"""Sign in with ChatGPT: use the author's ChatGPT plan for model calls.

Follows OpenAI's official open-source flow
(developers.openai.com/siwc/token-sharing-open-source):

* OAuth 2 + OIDC with PKCE (S256), no client secret.  The first sign-in
  registers with ``client_id=dynamic_agent_client``; OpenAI answers with an
  issued client id (``oaiapp_...``) in the callback, used from then on.
* Loopback redirect ``http://127.0.0.1:<port>/auth/callback`` (never
  ``localhost``), listener started before the browser opens.
* Inference goes to ``POST https://api.openai.com/v1/responses`` with
  ``store=false`` and ``stream=true`` (see ``chatgpt_service``); never to
  ChatGPT's private ``backend-api``.

Tokens are kept per machine in ``integration_data/chatgpt_auth.json``:
protected with Windows DPAPI where available, otherwise owner-only (0600).
Nothing here ever logs or returns a token.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

AUTH_BASE = "https://auth.openai.com"
AUTHORIZE_URL = AUTH_BASE + "/api/accounts/authorize"
TOKEN_URL = AUTH_BASE + "/api/accounts/oauth/token"
DISCOVERY_URL = AUTH_BASE + "/.well-known/openid-configuration"
API_BASE = "https://api.openai.com/v1"
RESOURCE = API_BASE
REGISTER_CLIENT = "dynamic_agent_client"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = "openid profile email offline_access resource.invoke " + PLAN_SCOPE
CALLBACK_PATH = "/auth/callback"
DEFAULT_PORT = 1455
APP_NAME = "码章鲸 ChapterWhale"
# A provider whose key is this marker routes through the plan client; the
# marker is not a secret and never leaves this process.
PLAN_KEY = "chatgpt-plan:oauth"
TERMINAL_REFRESH = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                    "refresh_token_invalidated", "refresh_token_reused"}
LOGIN_TTL = 600

Opener = Callable[..., Any]


class LoginRequired(RuntimeError):
    """The plan sign-in is missing, revoked or expired; sign in again."""


class LoginError(RuntimeError):
    pass


# --------------------------------------------------------------------- store
def store_path(root: Path) -> Path:
    return Path(root) / "chatgpt_auth.json"


def _codec():
    try:
        from .secret_store import codec
        return codec()
    except Exception:  # noqa: BLE001 - plain 0600 file is the fallback
        return None


def load(root: Path) -> Dict[str, Any]:
    path = store_path(root)
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("protected"):
        pair = _codec()
        if pair is None:
            raise LoginRequired("本机无法解开已保存的 ChatGPT 登录，请重新登录")
        return json.loads(pair[1](base64.b64decode(doc["protected"])).decode("utf-8"))
    return doc.get("plain") or {}


def save(root: Path, record: Dict[str, Any]) -> None:
    path = store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(record, ensure_ascii=False).encode("utf-8")
    pair = _codec()
    doc = {"version": 1, "protected": base64.b64encode(pair[0](raw)).decode("ascii")} if pair \
        else {"version": 1, "plain": record}
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(doc, handle)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def clear_tokens(root: Path) -> None:
    """Forget tokens but keep the issued client id and host id (per the spec)."""
    record = load(root)
    keep = {k: record[k] for k in ("hostId", "clientId") if k in record}
    save(root, keep)


def status(root: Path) -> Dict[str, Any]:
    try:
        record = load(root)
    except (LoginRequired, ValueError, OSError):
        return {"signedIn": False, "planUsage": False, "needsLogin": True}
    signed = bool(record.get("refreshToken"))
    return {"signedIn": signed, "planUsage": bool(record.get("planUsage")) if signed else False,
            "email": record.get("email") if signed else None, "name": record.get("name") if signed else None,
            "needsLogin": not signed}


# ------------------------------------------------------------------ helpers
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def pkce_pair() -> tuple:
    verifier = _b64url(secrets.token_bytes(48))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def _http(opener: Optional[Opener], request: urllib.request.Request, timeout: float = 30):
    return (opener or urllib.request.urlopen)(request, timeout=timeout)


def _json_request(opener, url, *, data: Optional[Dict[str, str]] = None, headers=None) -> Dict[str, Any]:
    body = urllib.parse.urlencode(data).encode("ascii") if data is not None else None
    request = urllib.request.Request(url, data=body, method="POST" if body is not None else "GET")
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", "ChapterWhale")
    if body is not None:
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with _http(opener, request) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8") or "{}")
        except (ValueError, OSError):
            payload = {}
        error = payload.get("error")
        code = error.get("code") if isinstance(error, dict) else error
        raise LoginError(str(code or f"HTTP {exc.code}")) from None
    except urllib.error.URLError as exc:
        raise LoginError("无法连接 OpenAI 登录服务，请检查网络或代理") from exc


# --------------------------------------------------------- id token (RS256)
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _rsa_verify(message: bytes, signature: bytes, n: int, e: int) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256, pure Python (the pinned runtime has no crypto lib)."""
    size = (n.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    em = pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big")
    digest = _SHA256_PREFIX + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return secrets.compare_digest(em, expected)


def verify_id_token(token: str, *, client_id: str, nonce: str, jwks: Dict[str, Any],
                    now: Optional[float] = None) -> Dict[str, Any]:
    try:
        head_b64, body_b64, sig_b64 = token.split(".")
        header = json.loads(_b64url_decode(head_b64))
        claims = json.loads(_b64url_decode(body_b64))
        signature = _b64url_decode(sig_b64)
    except (ValueError, AttributeError) as exc:
        raise LoginError("登录凭据格式不正确") from exc
    if header.get("alg") != "RS256":
        raise LoginError("登录凭据签名算法不受支持")
    keys = [k for k in jwks.get("keys") or [] if k.get("kty") == "RSA" and
            (not header.get("kid") or k.get("kid") == header.get("kid"))]
    message = (head_b64 + "." + body_b64).encode("ascii")
    if not any(_rsa_verify(message, signature, int.from_bytes(_b64url_decode(k["n"]), "big"),
                           int.from_bytes(_b64url_decode(k["e"]), "big")) for k in keys):
        raise LoginError("登录凭据签名无效")
    now = time.time() if now is None else now
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if claims.get("iss") != AUTH_BASE:
        raise LoginError("登录凭据签发方不正确")
    if client_id not in audiences:
        raise LoginError("登录凭据不属于本应用")
    if float(claims.get("exp") or 0) < now - 60:
        raise LoginError("登录凭据已过期")
    if claims.get("nonce") != nonce:
        raise LoginError("登录凭据与本次登录不匹配")
    if not claims.get("sub"):
        raise LoginError("登录凭据缺少账号标识")
    return claims


def fetch_jwks(opener: Optional[Opener] = None) -> Dict[str, Any]:
    config = _json_request(opener, DISCOVERY_URL)
    uri = config.get("jwks_uri")
    if not isinstance(uri, str) or not uri.startswith(AUTH_BASE + "/"):
        raise LoginError("OpenAI 登录配置异常")
    return _json_request(opener, uri)


# ------------------------------------------------------------------- tokens
def _apply_tokens(record: Dict[str, Any], tokens: Dict[str, Any], now: float) -> Dict[str, Any]:
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise LoginError("OpenAI 没有返回可用的登录凭据")
    granted = str(tokens.get("scope") or "").split()
    record.update(accessToken=tokens["access_token"], refreshToken=tokens["refresh_token"],
                  expiresAt=now + float(tokens.get("expires_in") or 3600),
                  scopes=granted, planUsage=PLAN_SCOPE in granted)
    return record


def access_token(root: Path, *, opener: Optional[Opener] = None, now: Optional[float] = None) -> str:
    """A valid access token, refreshed when it is about to expire."""
    with _LOCK:
        record = load(root)
        if not record.get("refreshToken"):
            raise LoginRequired("还没有登录 ChatGPT，请在模型设置里点“用 ChatGPT 登录”")
        if not record.get("planUsage"):
            raise LoginRequired("这个 ChatGPT 账号没有开启“在其他应用中使用套餐额度”，请登录时允许或换用 API Key")
        now = time.time() if now is None else now
        if float(record.get("expiresAt") or 0) - now > 120:
            return record["accessToken"]
        try:
            tokens = _json_request(opener, TOKEN_URL, data={
                "grant_type": "refresh_token", "client_id": record["clientId"],
                "refresh_token": record["refreshToken"], "resource": RESOURCE})
        except LoginError as exc:
            if str(exc) in TERMINAL_REFRESH:
                clear_tokens(root)
                raise LoginRequired("ChatGPT 登录已失效，请重新登录") from None
            raise
        save(root, _apply_tokens(record, tokens, now))
        return record["accessToken"]


def list_models(root: Path, *, opener: Optional[Opener] = None) -> List[str]:
    token = access_token(root, opener=opener)
    data = _json_request(opener, API_BASE + "/models", headers={"Authorization": f"Bearer {token}"})
    rows = data.get("models") if isinstance(data.get("models"), list) else data.get("data") or []
    out = []
    for row in rows:
        if isinstance(row, dict) and row.get("visibility", "list") == "list":
            slug = row.get("slug") or row.get("id")
            if isinstance(slug, str) and slug.strip() and slug not in out:
                out.append(slug.strip())
    return out


# -------------------------------------------------------------- login flow
_LOCK = threading.RLock()
_FLOWS: Dict[str, Dict[str, Any]] = {}

_PAGE = ("<!doctype html><meta charset=utf-8><title>码章鲸</title>"
         "<body style='font-family:system-ui;text-align:center;padding:64px'>"
         "<h2>{title}</h2><p>{text}</p></body>")


class LoginFlow:
    """One sign-in attempt: loopback listener + PKCE state, finished by the callback."""

    def __init__(self, root: Path, *, opener: Optional[Opener] = None, port: int = DEFAULT_PORT,
                 jwks_loader: Optional[Callable[[], Dict[str, Any]]] = None,
                 on_success: Optional[Callable[[], Any]] = None) -> None:
        self.root = Path(root)
        self.on_success = on_success
        self.provider_id: Optional[str] = None
        self.opener = opener
        self.jwks_loader = jwks_loader or (lambda: fetch_jwks(opener))
        self.id = uuid.uuid4().hex
        self.state = _b64url(secrets.token_bytes(24))
        self.nonce = _b64url(secrets.token_bytes(24))
        self.verifier, self.challenge = pkce_pair()
        record = load(self.root)
        self.host_id = record.get("hostId") or f"urn:uuid:{uuid.uuid4()}"
        self.known_client = record.get("clientId")
        self.status = "pending"
        self.error: Optional[str] = None
        self.created = time.time()
        self.server = self._listen(port)
        self.redirect_uri = f"http://127.0.0.1:{self.server.server_address[1]}{CALLBACK_PATH}"

    def _listen(self, port: int) -> HTTPServer:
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
                                    text="可以关掉这个页面，回到 DSH 继续。" if ok else (flow.error or "请回到 DSH 重试。"))
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                threading.Thread(target=flow.stop, daemon=True).start()

        for candidate in (port, 0):
            try:
                server = HTTPServer(("127.0.0.1", candidate), Handler)
                break
            except OSError:
                continue
        else:  # pragma: no cover - port 0 always binds
            raise LoginError("无法在本机开启登录回调")
        server.timeout = 1
        threading.Thread(target=self._serve, args=(server,), daemon=True).start()
        return server

    def _serve(self, server: HTTPServer) -> None:
        while self.status == "pending" and time.time() - self.created < LOGIN_TTL:
            server.handle_request()
        if self.status == "pending":
            self.status, self.error = "expired", "登录超时，请重新开始"
        server.server_close()

    def stop(self) -> None:
        if self.status == "pending":
            self.status, self.error = "cancelled", "已取消登录"

    @property
    def authorize_url(self) -> str:
        query = {"response_type": "code", "client_id": self.known_client or REGISTER_CLIENT,
                 "redirect_uri": self.redirect_uri, "scope": SCOPES, "resource": RESOURCE,
                 "state": self.state, "nonce": self.nonce, "code_challenge": self.challenge,
                 "code_challenge_method": "S256", "ext_agent_host_id": self.host_id}
        if not self.known_client:
            query["agent_name_hint"] = APP_NAME
        return AUTHORIZE_URL + "?" + urllib.parse.urlencode(query)

    def complete(self, params: Dict[str, str]) -> bool:
        with _LOCK:
            if self.status != "pending":
                return False
            if not secrets.compare_digest(str(params.get("state") or ""), self.state):
                self.error = "登录状态不匹配，请重新开始"
                return False  # keep waiting: a stray request must not end the flow
            if params.get("error"):
                self.status = "error"
                self.error = "你取消了授权" if params["error"] == "access_denied" else "OpenAI 拒绝了这次登录"
                return False
            client_id = params.get("client_id") or self.known_client
            if self.known_client and client_id != self.known_client:
                self.status, self.error = "error", "回调里的应用标识与本应用不一致，已拒绝"
                return False
            if not client_id or client_id == REGISTER_CLIENT or not params.get("code"):
                self.status, self.error = "error", "OpenAI 没有返回应用标识"
                return False
            try:
                tokens = _json_request(self.opener, TOKEN_URL, data={
                    "grant_type": "authorization_code", "client_id": client_id, "code": params["code"],
                    "code_verifier": self.verifier, "redirect_uri": self.redirect_uri, "resource": RESOURCE})
                claims = verify_id_token(str(tokens.get("id_token") or ""), client_id=client_id,
                                         nonce=self.nonce, jwks=self.jwks_loader())
                record = {"hostId": self.host_id, "clientId": client_id, "sub": claims["sub"],
                          "email": claims.get("email"), "name": claims.get("name")}
                save(self.root, _apply_tokens(record, tokens, time.time()))
            except LoginError as exc:
                self.status = "error"
                self.error = "登录码已失效，请重新登录" if str(exc) == "invalid_grant" else f"登录失败：{exc}"
                return False
            if self.on_success is not None:
                try:
                    self.provider_id = self.on_success()
                except Exception:  # noqa: BLE001 - sign-in stands; the picker can retry
                    self.provider_id = None
            self.status = "success"
            return True

    def view(self) -> Dict[str, Any]:
        out = {"loginId": self.id, "status": self.status, "error": self.error}
        if self.status == "pending":
            out["authorizeUrl"] = self.authorize_url
        if self.status == "success":
            out.update(status(self.root))
            out["providerId"] = self.provider_id
        return out


def start(root: Path, **kwargs: Any) -> Dict[str, Any]:
    with _LOCK:
        for flow in list(_FLOWS.values()):
            flow.stop()
        flow = LoginFlow(root, **kwargs)
        _FLOWS.clear()
        _FLOWS[flow.id] = flow
        return flow.view()


def poll(login_id: str) -> Dict[str, Any]:
    flow = _FLOWS.get(str(login_id or ""))
    if flow is None:
        raise KeyError("登录已过期，请重新开始")
    return flow.view()


def logout(root: Path) -> None:
    with _LOCK:
        for flow in list(_FLOWS.values()):
            flow.stop()
        clear_tokens(root)
