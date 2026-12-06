import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.errors import CapabilityUnavailable  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.host import HostCapabilities  # noqa: E402


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(self.tmp.name, clock=FixedClock(), model=FakeModel([{"text": "ok"}]))

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def test_capabilities_expose_contract_and_degrades(self):
        caps = self.app.capabilities()
        self.assertEqual(1, caps["contractMajor"])
        self.assertIn("available", caps)
        self.assertIn("host", caps)
        self.assertEqual("unavailable", caps["available"]["fanqie"])

    def test_missing_host_capability_is_typed(self):
        host = HostCapabilities.from_probe("fake", "1", {"models": "host-llm"})
        self.assertTrue(host.has("models"))
        self.assertFalse(host.has("search"))
        with self.assertRaises(CapabilityUnavailable):
            host.require("search")
        self.assertIn("search", host.missing)


if __name__ == "__main__":
    unittest.main()
