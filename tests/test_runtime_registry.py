import unittest

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_core.errors import PluginRejected  # noqa: E402
from cw_core.runtime.context import RuntimeContext  # noqa: E402
from cw_core.runtime.registry import Plugin, PluginSpec, Registry  # noqa: E402


def plugin(pid, *, requires=(), optional=(), provides=(), start=None, stop=None, platforms=("portable",)):
    spec = PluginSpec(id=pid, version="1.0.0", apiMajor=1, requires=requires,
                      optional=optional, provides=provides, platforms=platforms)
    return Plugin(spec=spec, start=start or (lambda ctx: None), stop=stop or (lambda ctx: None))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.ctx = RuntimeContext(workspace_id="ws_1", generation="g1")

    def test_topological_start_and_reverse_stop(self):
        order = []
        registry = Registry()
        registry.register(plugin("db", provides=("db",), start=lambda c: order.append("db:start"),
                                 stop=lambda c: order.append("db:stop")))
        registry.register(plugin("books", requires=("db",), provides=("books",),
                                 start=lambda c: order.append("books:start"),
                                 stop=lambda c: order.append("books:stop")))
        result = registry.start_all(self.ctx)
        self.assertTrue(result.ok)
        self.assertEqual(["db:start", "books:start"], order)
        registry.stop_all(self.ctx)
        self.assertEqual(["db:start", "books:start", "books:stop", "db:stop"], order)

    def test_duplicate_capability_rejected(self):
        registry = Registry()
        registry.register(plugin("a", provides=("store",)))
        with self.assertRaises(PluginRejected):
            registry.register(plugin("b", provides=("store",)))

    def test_dependency_cycle_rejected(self):
        registry = Registry()
        registry.register(plugin("a", requires=("b",)))
        registry.register(plugin("b", requires=("a",)))
        result = registry.start_all(self.ctx)
        self.assertFalse(result.ok)
        self.assertIn("cycle", result.failed["*"])

    def test_missing_required_dependency_rejected(self):
        registry = Registry()
        registry.register(plugin("a", requires=("nope",)))
        result = registry.start_all(self.ctx)
        self.assertFalse(result.ok)
        self.assertIn("missing required plugin", result.failed["*"])

    def test_failed_plugin_releases_earlier_resources(self):
        stopped = []
        registry = Registry()
        registry.register(plugin("a", provides=("a",), stop=lambda c: stopped.append("a")))

        def boom(ctx):
            raise RuntimeError("boom")

        registry.register(plugin("b", requires=("a",), start=boom, stop=lambda c: stopped.append("b")))
        result = registry.start_all(self.ctx)
        self.assertFalse(result.ok)
        self.assertEqual(["a"], stopped)
        self.assertEqual("failed", registry.state("b").state)

    def test_optional_missing_is_reported_not_fatal(self):
        registry = Registry()
        registry.register(plugin("a", optional=("web",)))
        result = registry.start_all(self.ctx)
        self.assertTrue(result.ok)
        self.assertEqual("started", registry.state("a").state)
        self.assertIn("optional missing: web", registry.state("a").reason)

    def test_platform_skips_plugin(self):
        registry = Registry(platform="portable")
        registry.register(plugin("winonly", platforms=("win32-x64",)))
        result = registry.start_all(self.ctx)
        self.assertIn("winonly", result.skipped)

    def test_incompatible_major_rejected(self):
        registry = Registry()
        spec = PluginSpec(id="x", version="1", apiMajor=2)
        with self.assertRaises(PluginRejected):
            registry.register(Plugin(spec=spec, start=lambda c: None))

    def test_capabilities_snapshot(self):
        registry = Registry()
        registry.register(plugin("a", provides=("a",)))
        registry.start_all(self.ctx)
        caps = registry.capabilities()
        self.assertEqual(1, caps["contractMajor"])
        self.assertEqual("started", caps["plugins"][0]["state"])


if __name__ == "__main__":
    unittest.main()
