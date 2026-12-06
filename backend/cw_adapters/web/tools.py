"""Web search/fetch tools.

``web.fetch`` is default-deny: the call scope must carry an explicit
``domainIds`` allowlist, every host is resolved and rejected unless every
resolved address is globally routable, the socket is pinned to the address
that was validated (defeating DNS rebinding), and each redirect hop is
validated again before it is followed.
"""

from __future__ import annotations

import html
import http.client
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Sequence

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid
from cw_core.policy.engine import ToolSpec
from cw_core.timeutil import iso_utc

from ..os_tools.args import valid_args

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
DEFAULT_PORTS = {"http": 80, "https": 443}
REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        elif address.is_site_local:
            return False
    return address.is_global and not address.is_multicast


def _resolve_addresses(host: str, port: int) -> List[str]:
    """Resolve ``host`` once and refuse private, loopback, link-local or reserved peers."""

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise Invalid(f"cannot resolve host {host!r}") from exc
    addresses: List[str] = []
    for _family, _type, _proto, _canonical, sockaddr in infos:
        literal = str(sockaddr[0]).split("%", 1)[0]
        address = ipaddress.ip_address(literal)
        if not _is_public(address):
            raise Forbidden(
                "web.fetch target resolves to a non-public address",
                details={"host": host, "address": str(address)},
            )
        text = str(address)
        if text not in addresses:
            addresses.append(text)
    if not addresses:
        raise Invalid(f"cannot resolve host {host!r}")
    return addresses


def _allowed_domains(raw: Any) -> List[str]:
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, (list, tuple, set, frozenset)):
        return [str(item) for item in raw if str(item).strip()]
    return []


def _domain_allowed(parsed: urllib.parse.ParseResult, allowed: Sequence[str]) -> bool:
    host = (parsed.hostname or "").strip().rstrip(".").lower()
    if not host:
        return False
    port = parsed.port or DEFAULT_PORTS.get(parsed.scheme)
    for entry in allowed:
        value = str(entry).strip().lower().rstrip(".")
        if not value:
            continue
        if value == host or value == f"{host}:{port}":
            return True
        if value.startswith("[") and value.strip("[]") == host:  # bracketed IPv6 literal
            return True
    return False


def _validate_target(url: str, allowed: Sequence[str]) -> Dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise Invalid("only public http(s) URLs are allowed")
    if parsed.username or parsed.password:
        raise Forbidden("URLs with embedded credentials are not allowed")
    host = (parsed.hostname or "").strip()
    if not host:
        raise Invalid("only public http(s) URLs are allowed")
    if "%" in host:
        raise Forbidden("scoped IPv6 addresses are not allowed", details={"host": host})
    try:
        port = parsed.port or DEFAULT_PORTS[parsed.scheme]
    except ValueError as exc:
        raise Invalid(f"invalid port in URL: {exc}") from exc
    if not _domain_allowed(parsed, allowed):
        raise Forbidden("domain is outside the authorized scope", details={"domain": parsed.netloc})
    return {"host": host, "port": port, "addresses": _resolve_addresses(host, port), "url": url}


class _Redirect(Exception):
    def __init__(self, location: str, status: int) -> None:
        super().__init__(location)
        self.location = location
        self.status = status


class _BlockRedirect(urllib.request.HTTPRedirectHandler):
    """Turn redirects into ``HTTPError``s so ``_fetch`` can validate every hop."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib signature
        return None


def _pinned_connection(base, address: str):
    class _Pinned(base):
        def __init__(self, host, *, pinned_ip=address, **kwargs):
            super().__init__(host, **kwargs)

        def connect(self) -> None:
            sock = socket.create_connection((address, self.port), self.timeout, self.source_address)
            if isinstance(self, http.client.HTTPSConnection):
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            else:
                self.sock = sock

    return _Pinned


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, address: str) -> None:
        super().__init__()
        self._address = address

    def http_open(self, req):
        return self.do_open(_pinned_connection(http.client.HTTPConnection, self._address), req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, address: str) -> None:
        super().__init__()
        self._address = address

    def https_open(self, req):
        return self.do_open(_pinned_connection(http.client.HTTPSConnection, self._address), req,
                            context=self._context)


def _request_once(url: str, host: str, port: int, addresses: List[str], timeout: float) -> Dict[str, Any]:
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),  # never route through an environment proxy
        _BlockRedirect(),
        _PinnedHTTPHandler(addresses[0]),
        _PinnedHTTPSHandler(addresses[0]),
    )
    request = urllib.request.Request(url, headers={"User-Agent": "ChapterWhale/1.0"})
    try:
        with opener.open(request, timeout=timeout) as response:
            return {"status": int(response.status), "body": response.read(MAX_BYTES), "url": response.geturl()}
    except urllib.error.HTTPError as exc:
        location = str(exc.headers.get("Location") or "") if exc.headers is not None else ""
        code = int(exc.code)
        exc.close()  # release the response socket before we either redirect or fail
        if code in REDIRECT_CODES:
            raise _Redirect(location, code) from None
        raise CapabilityUnavailable(f"fetch failed: HTTP {code}") from exc
    except urllib.error.URLError as exc:
        raise CapabilityUnavailable(f"fetch failed: {exc}") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise CapabilityUnavailable(f"fetch failed: {exc}") from exc


@valid_args
def _search(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    provider = ctx.services.get("search")
    if provider is None:
        raise CapabilityUnavailable("no search capability: host search is unavailable and no provider is configured")
    query = str(args.get("query") or "").strip()
    if not query:
        raise Invalid("query is required")
    limit = max(1, min(int(args.get("limit") or 5), 20))
    result = provider.search(query, limit)
    return {"query": query, "results": result["results"], "source": result.get("source", "provider"),
            "fetchedAt": iso_utc(ctx.clock.now())}


@valid_args
def _fetch(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    url = args.get("url")
    if not isinstance(url, str) or not url:
        raise Invalid("url is required")
    allowed = _allowed_domains(ctx.scope.get("domainIds"))
    if not allowed:
        raise Forbidden("web.fetch requires an explicit domain allowlist in the call scope")
    try:
        timeout = float(args.get("timeoutSeconds") or 15)
    except (TypeError, ValueError):
        raise Invalid("timeoutSeconds must be a number") from None
    timeout = min(max(timeout, 1.0), 30.0)

    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        target = _validate_target(current, allowed)
        try:
            result = _request_once(current, target["host"], target["port"], target["addresses"], timeout)
        except _Redirect as exc:
            if not exc.location:
                raise CapabilityUnavailable("redirect without a Location header") from None
            current = urllib.parse.urljoin(current, exc.location)
            continue
        break
    else:
        raise CapabilityUnavailable(f"more than {MAX_REDIRECTS} redirects")

    text = result["body"].decode("utf-8", "replace")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    title = html.unescape(title_match.group(1)).strip() if title_match else ""
    body = _TAG.sub(" ", _SCRIPT.sub(" ", text))
    body = html.unescape(re.sub(r"\s+", " ", body)).strip()
    return {"url": result["url"], "status": result["status"], "title": title, "text": body[:20000],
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
        scope_fields=("domainIds",),
        description="读取公开网页正文（必须显式 domainIds 允许列表；拒绝私网/回环/元数据地址与越权重定向）",
        input_schema={"type": "object", "properties": {"url": {"type": "string"},
                                                       "timeoutSeconds": {"type": "integer"}},
                      "required": ["url"]},
    ), _fetch))
