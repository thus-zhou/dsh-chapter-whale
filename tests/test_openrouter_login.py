"""Sign in with OpenRouter (OAuth PKCE), offline: no real network."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from integration import openrouter_login  # noqa: E402


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class KeyServer:
    """Fake https://openrouter.ai/api/v1/auth/keys."""

    def __init__(self, status=200):
        self.status = status
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append((request.full_url, request.get_method(), json.loads(request.data.decode())))
        if self.status != 200:
            raise urllib.error.HTTPError(request.full_url, self.status, "no", {}, io.BytesIO(b"{}"))
        return _Resp(json.dumps({"key": "sk-or-v1-fixture", "user_id": "u1"}).encode())


class OpenRouterLoginTests(unittest.TestCase):
    def flow(self, server, saved):
        flow = openrouter_login.LoginFlow(on_key=lambda key: saved.append(key) or "provider-or", opener=server)
        self.addCleanup(flow.stop)
        return flow

    def test_authorize_url_is_pkce_s256_with_a_loopback_callback(self):
        flow = self.flow(KeyServer(), [])
        url = urllib.parse.urlsplit(flow.authorize_url)
        query = dict(urllib.parse.parse_qsl(url.query))
        self.assertEqual("https://openrouter.ai/auth", f"{url.scheme}://{url.netloc}{url.path}")
        self.assertEqual("S256", query["code_challenge_method"])
        expected = base64.urlsafe_b64encode(hashlib.sha256(flow.verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(expected, query["code_challenge"])
        self.assertTrue(query["callback_url"].startswith("http://localhost:"))
        self.assertTrue(query["callback_url"].endswith("/openrouter/callback"))
        self.assertEqual(flow.state, query["state"])

    def test_browser_callback_exchanges_the_code_and_saves_the_key(self):
        server, saved = KeyServer(), []
        flow = self.flow(server, saved)
        port = flow.servers[0].server_address[1]
        stray = urllib.request.urlopen(f"http://127.0.0.1:{port}/openrouter/callback?code=x&state=wrong", timeout=5)
        self.assertIn("没有完成", stray.read().decode("utf-8"))
        self.assertEqual("pending", flow.view()["status"])
        page = urllib.request.urlopen(
            f"http://127.0.0.1:{port}/openrouter/callback?code=c1&state={urllib.parse.quote(flow.state)}", timeout=5)
        self.assertIn("登录成功", page.read().decode("utf-8"))
        url, method, body = server.calls[-1]
        self.assertEqual(("https://openrouter.ai/api/v1/auth/keys", "POST"), (url, method))
        self.assertEqual({"code": "c1", "code_verifier": flow.verifier, "code_challenge_method": "S256"}, body)
        self.assertEqual(["sk-or-v1-fixture"], saved)
        view = flow.view()
        self.assertEqual(("success", "provider-or"), (view["status"], view["providerId"]))
        self.assertNotIn("sk-or", json.dumps(view))
        self.assertFalse(flow.complete({"state": flow.state, "code": "again"}))

    def test_expired_code_and_denial_end_with_a_readable_error(self):
        flow = self.flow(KeyServer(status=403), [])
        self.assertFalse(flow.complete({"state": flow.state, "code": "old"}))
        self.assertIn("过期", flow.view()["error"])
        denied = self.flow(KeyServer(), [])
        self.assertFalse(denied.complete({"state": denied.state}))
        self.assertEqual("error", denied.view()["status"])

    def test_start_replaces_the_previous_attempt_and_poll_finds_it(self):
        first = openrouter_login.start(on_key=lambda key: None, opener=KeyServer())
        second = openrouter_login.start(on_key=lambda key: None, opener=KeyServer())
        self.addCleanup(openrouter_login.cancel_all)
        self.assertEqual("pending", openrouter_login.poll(second["loginId"])["status"])
        with self.assertRaises(KeyError):
            openrouter_login.poll(first["loginId"])


if __name__ == "__main__":
    unittest.main()
