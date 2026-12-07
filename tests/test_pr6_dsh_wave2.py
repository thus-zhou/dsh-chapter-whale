import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_core.ports.model import Binding, ModelRequest  # noqa: E402
from integration.model_gateway import ModelGateway  # noqa: E402
from manager import agent_v1  # noqa: E402
from manager import app as manager_app  # noqa: E402


class FakeGateway:
    def __init__(self):
        self.calls = []

    def invoke_with_tools_sync(self, role, messages, *, tools, **kwargs):
        self.calls.append((role, messages, tools, kwargs))
        return {"content": "read requested", "tool_calls": [
            {"id": "call-1", "name": "fs__read", "arguments": {"path": "chapter.md"}}
        ], "usage": None}


class ToolService:
    model = "model-a"
    retry_count = 0
    last_usage = {"output_tokens": 4}

    def __init__(self):
        self.calls = []

    async def chat_with_tools(self, messages, *, tools, max_tokens, temperature, effort=None):
        self.calls.append({"messages": messages, "tools": tools, "max_tokens": max_tokens,
                           "temperature": temperature, "effort": effort})
        return {"content": "", "tool_calls": [{"id": "call-1", "name": "fs__read", "arguments": {}}]}


class DshWave2Tests(unittest.TestCase):
    def test_native_tool_calls_and_full_request_identity_cross_the_gateway(self):
        gateway = FakeGateway()
        port = agent_v1.GatewayModelPort(gateway)
        request = ModelRequest(
            binding=Binding("dsh", "dsh-model"), messages=[{"role": "user", "content": "read"}],
            tools=[{"type": "function", "function": {"name": "fs__read", "parameters": {"type": "object"}}}],
            effort="high", book_id="bk1", chapter_id="ch1", scene="draft",
            logical_call_id="lc-1", attempt_id="ma-1", config_rev=7, max_output_tokens=321,
            metadata={"trace": "kept"},
        )
        events = list(port.stream(request))
        tool_events = [event for event in events if event.type == "tool_call_delta"]
        self.assertEqual(1, len(tool_events))
        self.assertEqual("fs__read", tool_events[0].tool_call["name"])
        self.assertEqual('{"path": "chapter.md"}', tool_events[0].tool_call["arguments"])
        role, messages, tools, params = gateway.calls[0]
        self.assertEqual(request.messages, messages)
        self.assertEqual(request.tools, tools)
        self.assertEqual(321, params["max_tokens"])
        self.assertEqual("high", params["effort"])
        self.assertEqual("lc-1", params["op_id"])
        self.assertEqual("ma-1", params["attempt_id"])
        self.assertEqual(7, params["config_rev"])
        self.assertEqual("draft", params["scene"])
        self.assertEqual("bk1", params["book_id"])
        self.assertEqual("ch1", params["chapter_id"])
        self.assertEqual("kept", params["metadata"]["trace"])
        self.assertEqual("native", port.capabilities(request.binding)["toolMode"])

    def test_model_gateway_returns_native_tool_response_on_one_budget_path(self):
        service = ToolService()
        gateway = ModelGateway(config={
            "default_binding": {"provider_id": "p", "model_id": "model-a"},
            "providers": {"p": {"id": "p", "name": "fixture", "protocol": "openai", "base_url": "https://api.example.invalid"}},
        }, service_factory=lambda role, config: service, db_path=None)
        from integration.provider_client import ProviderClient
        gateway._service_factory = lambda role, config: ProviderClient(role, config, service, lambda binding: service)
        result = gateway.invoke_with_tools_sync(
            "B", [{"role": "user", "content": "read"}], op_id="lc-native",
            tools=[{"type": "function", "function": {"name": "fs__read"}}],
            max_tokens=123, effort="high", scene="draft", logical_call_id="lc-native",
            attempt_id="ma-native", config_rev=3,
        )
        self.assertEqual("call-1", result["tool_calls"][0]["id"])
        self.assertEqual("high", service.calls[0]["effort"])
        self.assertEqual(123, service.calls[0]["max_tokens"])
        self.assertEqual("ma-native", gateway.diagnostics[-1]["attemptId"])

    def test_text_calls_report_normalized_usage_without_inventing_counts(self):
        from unittest.mock import Mock
        gateway = Mock()
        port = agent_v1.GatewayModelPort(gateway)
        request = ModelRequest(binding=Binding("dsh", "default"), messages=[], logical_call_id="lc")
        gateway.invoke_sync.return_value = {"content": "ok", "usage": {"prompt_tokens": 12, "completion_tokens": 4}}
        events = list(port.stream(request))
        usage = next(e.usage for e in events if e.type == "usage")
        self.assertEqual((12, 4), (usage["uncachedInput"], usage["outputTotal"]))
        self.assertTrue(gateway.invoke_sync.call_args.kwargs["return_response"])
        gateway.invoke_sync.return_value = {"content": "ok", "usage": None}
        self.assertFalse(any(e.type == "usage" for e in port.stream(request)))

    def test_gateway_and_token_are_required_before_opening_a_workspace(self):
        from cw_core.errors import CapabilityUnavailable
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"CW_AUTHOR_TOKEN": "fixture"}):
            with self.assertRaises(CapabilityUnavailable):
                agent_v1.mount(None, workspace=Path(tmp), gateway=None)
            self.assertEqual([], list(Path(tmp).iterdir()))

    def test_enabled_is_case_insensitive(self):
        with patch.dict(os.environ, {"CW_AGENT_V1": "TrUe"}, clear=False):
            self.assertTrue(agent_v1.enabled())

    def test_manager_gateway_failure_is_logged_and_visible_in_health(self):
        with tempfile.TemporaryDirectory(prefix="cw-agent-health-") as tmp:
            root = Path(tmp)
            with patch.object(manager_app, "DATA", root), \
                    patch.object(manager_app, "AI_PATH", root / "ai.json"), \
                    patch.object(manager_app.secret_store, "codec", return_value=(
                        lambda raw: raw, lambda raw: raw)), \
                    patch.dict(os.environ, {"CW_AGENT_V1": "true", "CW_AUTHOR_TOKEN": "a" * 48}), \
                    patch("integration.model_gateway.ModelGateway", side_effect=RuntimeError("gateway boom")), \
                    patch.object(agent_v1, "mount", return_value=object()), \
                    self.assertLogs("manager.app", level="WARNING") as logs:
                app = manager_app.create_app(root / "manager.db", start_dispatcher=False)
            from fastapi.testclient import TestClient
            with TestClient(app) as client:
                health = client.get("/api/health").json()
            self.assertEqual("degraded", health["model_gateway"])
            self.assertEqual("degraded", health["agent_v1"]["status"])
            self.assertTrue(any("Traceback" in line for line in logs.output))


if __name__ == "__main__":
    unittest.main()
