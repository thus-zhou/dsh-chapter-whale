"""Sign in with ChatGPT: OAuth flow, token store and the Responses-API plan client."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

from integration import chatgpt_login
from integration.chatgpt_service import PlanRequestError, make_service, responses_input, responses_tools

# Test-only 1024-bit RSA key (never used outside these tests).
N = 0xc2884ab9a4706714f16f38b828de2e043186548237583834fda995899a9214437e23687820243dcaf75e477d61329768a7c696948f61e1a5bddb5e63ced2e36b15177dff0c50a80e45cf62fb9a6a805f81fd0f461389479994886886157293648283e6ac2a34f6ddc05317f2dd11df299b11702e0ac7dec52219d418133d03a1
D = 0x290d25e7c321cd3f082c16661689bc603a2b44ce2debba00c4bef2c5950edaa3db8c915138472d9b155499f5857b6da43233a0373d82c4617b8d3d8006774e723df1e2c6ea14f0df3cc2735d998cda3ae7be5bf823d979bf2dc3c906c3f78293f15002c9b0b0f143e761dbac352b6396e3211aae27ea6e972de04c0822c36481
E = 65537


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _int_b64(value: int) -> str:
    return _b64(value.to_bytes((value.bit_length() + 7) // 8, "big"))


JWKS = {"keys": [{"kty": "RSA", "kid": "k1", "n": _int_b64(N), "e": _int_b64(E)}]}


def sign(claims, kid="k1"):
    head = _b64(json.dumps({"alg": "RS256", "kid": kid}).encode())
    body = _b64(json.dumps(claims).encode())
    size = (N.bit_length() + 7) // 8
    digest = chatgpt_login._SHA256_PREFIX + hashlib.sha256(f"{head}.{body}".encode()).digest()
    em = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    sig = pow(int.from_bytes(em, "big"), D, N).to_bytes(size, "big")
    return f"{head}.{body}.{_b64(sig)}"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TokenServer:
    """Fake auth.openai.com token endpoint."""

    def __init__(self, nonce_box, scope=chatgpt_login.SCOPES):
        self.nonce_box = nonce_box
        self.scope = scope
        self.calls = []
        self.refresh_error = None

    def __call__(self, request, timeout=None):
        form = dict(urllib.parse.parse_qsl(request.data.decode())) if request.data else {}
        self.calls.append((request.full_url, form))
        if request.full_url == chatgpt_login.TOKEN_URL and form.get("grant_type") == "refresh_token" and self.refresh_error:
            raise urllib.error.HTTPError(request.full_url, 400, "bad", {},
                                         io.BytesIO(json.dumps({"error": self.refresh_error}).encode()))
        if request.full_url == chatgpt_login.TOKEN_URL:
            claims = {"iss": chatgpt_login.AUTH_BASE, "aud": form["client_id"], "exp": time.time() + 600,
                      "nonce": self.nonce_box[0], "sub": "user-1", "email": "a@example.com"}
            return _Resp(json.dumps({"access_token": "at-" + form["grant_type"], "refresh_token": "rt-new",
                                     "id_token": sign(claims), "expires_in": 3600, "scope": self.scope}).encode())
        raise AssertionError(request.full_url)


class LoginTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def flow(self, server, **kwargs):
        flow = chatgpt_login.LoginFlow(self.root, opener=server, port=0, jwks_loader=lambda: JWKS, **kwargs)
        self.addCleanup(flow.stop)
        server.nonce_box[0] = flow.nonce
        return flow

    def test_first_sign_in_registers_and_saves_plan_tokens(self):
        server = TokenServer([None])
        registered = []
        flow = self.flow(server, on_success=lambda: registered.append(1) or "prov-cg")
        url = urllib.parse.urlsplit(flow.authorize_url)
        query = dict(urllib.parse.parse_qsl(url.query))
        self.assertEqual(f"{url.scheme}://{url.netloc}{url.path}", chatgpt_login.AUTHORIZE_URL)
        self.assertEqual(query["client_id"], "dynamic_agent_client")
        self.assertEqual(query["code_challenge_method"], "S256")
        self.assertTrue(query["redirect_uri"].startswith("http://127.0.0.1:"))
        self.assertTrue(query["redirect_uri"].endswith("/auth/callback"))
        self.assertEqual(query["resource"], "https://api.openai.com/v1")
        self.assertIn("chatgpt.tokens.use.direct", query["scope"])
        self.assertTrue(query["ext_agent_host_id"].startswith("urn:uuid:"))
        self.assertIn("agent_name_hint", query)
        # a stray request with the wrong state does not end the flow
        self.assertFalse(flow.complete({"state": "nope", "code": "c"}))
        self.assertEqual(flow.status, "pending")
        self.assertTrue(flow.complete({"state": flow.state, "code": "c1", "client_id": "oaiapp_123"}))
        exchange = server.calls[-1][1]
        self.assertEqual(exchange["client_id"], "oaiapp_123")
        self.assertEqual(exchange["code_verifier"], flow.verifier)
        view = flow.view()
        self.assertEqual(view["status"], "success")
        self.assertTrue(view["planUsage"])
        self.assertEqual(view["providerId"], "prov-cg")
        self.assertNotIn("accessToken", json.dumps(view))
        self.assertEqual(chatgpt_login.access_token(self.root), "at-authorization_code")
        # the next sign-in reuses the issued client id and no registration hint
        again = self.flow(TokenServer([None]))
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(again.authorize_url).query))
        self.assertEqual(query["client_id"], "oaiapp_123")
        self.assertNotIn("agent_name_hint", query)
        self.assertFalse(again.complete({"state": again.state, "code": "c", "client_id": "oaiapp_other"}))
        self.assertEqual(again.status, "error")

    def test_tampered_or_foreign_tokens_are_rejected(self):
        claims = {"iss": chatgpt_login.AUTH_BASE, "aud": "oaiapp_1", "exp": time.time() + 60, "nonce": "n", "sub": "s"}
        token = sign(claims)
        chatgpt_login.verify_id_token(token, client_id="oaiapp_1", nonce="n", jwks=JWKS)
        with self.assertRaises(chatgpt_login.LoginError):
            chatgpt_login.verify_id_token(token, client_id="oaiapp_2", nonce="n", jwks=JWKS)
        with self.assertRaises(chatgpt_login.LoginError):
            chatgpt_login.verify_id_token(token, client_id="oaiapp_1", nonce="other", jwks=JWKS)
        head, body, sig = token.split(".")
        forged = _b64(json.dumps({**claims, "sub": "evil"}).encode())
        with self.assertRaises(chatgpt_login.LoginError):
            chatgpt_login.verify_id_token(f"{head}.{forged}.{sig}", client_id="oaiapp_1", nonce="n", jwks=JWKS)

    def test_refresh_and_terminal_refresh_errors(self):
        server = TokenServer([None])
        flow = self.flow(server)
        flow.complete({"state": flow.state, "code": "c1", "client_id": "oaiapp_9"})
        later = time.time() + 3590
        self.assertEqual(chatgpt_login.access_token(self.root, opener=server, now=later), "at-refresh_token")
        self.assertEqual(server.calls[-1][1]["refresh_token"], "rt-new")
        server.refresh_error = "refresh_token_expired"
        with self.assertRaises(chatgpt_login.LoginRequired):
            chatgpt_login.access_token(self.root, opener=server, now=later + 7200)
        self.assertFalse(chatgpt_login.status(self.root)["signedIn"])
        # the issued client id survives so the next sign-in is a returning client
        self.assertEqual(chatgpt_login.load(self.root)["clientId"], "oaiapp_9")

    def test_account_without_plan_scope_is_signed_in_but_not_billable(self):
        server = TokenServer([None], scope="openid profile email offline_access")
        flow = self.flow(server)
        self.assertTrue(flow.complete({"state": flow.state, "code": "c", "client_id": "oaiapp_7"}))
        self.assertFalse(chatgpt_login.status(self.root)["planUsage"])
        with self.assertRaises(chatgpt_login.LoginRequired):
            chatgpt_login.access_token(self.root)


class PlanServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        chatgpt_login.save(self.root, {"clientId": "oaiapp_1", "accessToken": "tok", "refreshToken": "r",
                                       "expiresAt": time.time() + 3600, "planUsage": True})

    def test_messages_and_tools_become_responses_items(self):
        instructions, items = responses_input([
            {"role": "system", "content": "你是主编"},
            {"role": "user", "content": "写第一章"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "function": {"name": "novel.write_chapters", "arguments": "{\"count\": 1}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "{\"ok\": true}"},
        ])
        self.assertEqual(instructions, "你是主编")
        self.assertEqual(items[0], {"role": "user", "content": "写第一章"})
        self.assertEqual(items[1]["type"], "function_call")
        self.assertEqual(items[2], {"type": "function_call_output", "call_id": "c1", "output": "{\"ok\": true}"})
        tools = responses_tools([{"type": "function", "function": {"name": "a", "parameters": {"type": "object"}}}])
        self.assertEqual(tools[0]["name"], "a")

    def test_tool_call_round_trip_and_effort(self):
        seen = {}

        async def transport(payload, headers):
            seen.update(payload=payload, headers=headers)
            for event in ({"type": "response.output_text.delta", "delta": "好的"},
                          {"type": "response.output_item.done", "item": {
                              "type": "function_call", "call_id": "c9", "name": "novel.list_books", "arguments": "{}"}},
                          {"type": "response.completed", "response": {"usage": {"input_tokens": 5, "output_tokens": 3}}}):
                yield event

        service = make_service(self.root, "gpt-6.2-sol", transport=transport)
        result = asyncio.run(service.chat_with_tools([{"role": "user", "content": "hi"}],
                                                     [{"type": "function", "function": {"name": "novel.list_books"}}],
                                                     effort="max"))
        self.assertEqual(result["content"], "好的")
        self.assertEqual(result["tool_calls"], [{"id": "c9", "name": "novel.list_books", "arguments": {}}])
        self.assertEqual(result["usage"]["total_tokens"], 8)
        payload = seen["payload"]
        self.assertFalse(payload["store"])
        self.assertTrue(payload["stream"])
        self.assertEqual(payload["reasoning"], {"effort": "xhigh"})
        self.assertEqual(seen["headers"]["Authorization"], "Bearer tok")

    def test_quota_exhausted_is_not_retried(self):
        calls = []

        async def transport(payload, headers):
            calls.append(1)
            yield {"type": "response.failed", "response": {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}}

        service = make_service(self.root, "gpt-6.2-sol", transport=transport)
        service.max_retries = 3
        with self.assertRaises(PlanRequestError) as caught:
            asyncio.run(service.chat([{"role": "user", "content": "hi"}]))
        self.assertIn("额度", str(caught.exception))
        self.assertEqual(len(calls), 1)


class RoutingTests(unittest.TestCase):
    def test_a_plan_provider_builds_the_plan_client(self):
        import os
        from integration import model_roles, providers

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        doc, identity = providers.save({"provider_schema": 1, "providers": {}}, None, {
            "name": "ChatGPT 套餐", "base_url": chatgpt_login.API_BASE, "protocol": "chatgpt_plan"})
        self.assertEqual(doc["providers"][identity]["api_key"], chatgpt_login.PLAN_KEY)
        with self.assertRaises(ValueError):
            providers.save(doc, None, {"name": "x", "base_url": "https://evil.example/v1", "protocol": "chatgpt_plan"})
        doc["default_binding"] = {"provider_id": identity, "model_id": "gpt-6.2-sol"}
        with model_roles.config_root(tmp.name):
            client = model_roles.service("B", doc)
        inner = getattr(client, "primary", None) or getattr(client, "client", None) or client
        self.assertTrue(getattr(inner, "plan", False) or any(
            getattr(v, "plan", False) for v in vars(client).values()))


if __name__ == "__main__":
    unittest.main()
