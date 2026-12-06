import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "contracts" / "v1"))

import validate  # noqa: E402


class ContractFixtureTests(unittest.TestCase):
    def test_every_fixture_matches_named_definition(self):
        fixtures = sorted((ROOT / "contracts" / "v1" / "fixtures").glob("*.json"))
        self.assertGreaterEqual(len(fixtures), 9)
        globals_ = {
            "plugin_spec.json": "PluginSpec",
            "tool_spec.json": "ToolSpec",
            "grant.json": "Grant",
            "price_version.json": "PriceVersion",
            "model_attempt.json": "ModelAttempt",
            "usage_parts.json": "UsageParts",
            "charge_entry.json": "ChargeEntry",
            "job_spec.json": "JobSpec",
            "publication_intent.json": "PublicationIntent",
            "routing_config.json": "RoutingConfig",
        }
        for path in fixtures:
            with self.subTest(fixture=path.name):
                payload = json.loads(path.read_text(encoding="utf-8"))
                problems = validate.validate_named(globals_[path.name], payload)
                self.assertEqual([], problems)

    def test_rejects_unexpected_property_and_bad_enum(self):
        payload = json.loads((ROOT / "contracts" / "v1" / "fixtures" / "grant.json").read_text())
        payload["extra"] = True
        self.assertTrue(validate.validate_named("Grant", payload))
        payload.pop("extra")
        payload["riskCeiling"] = "R9"
        self.assertTrue(validate.validate_named("Grant", payload))

    def test_scheduled_intent_requires_scheduled_utc(self):
        payload = json.loads((ROOT / "contracts" / "v1" / "fixtures" / "publication_intent.json").read_text())
        payload["mode"] = "scheduled"
        self.assertTrue(validate.validate_named("PublicationIntent", payload))
        payload["scheduledUtc"] = "2026-01-01T00:00:00Z"
        self.assertEqual([], validate.validate_named("PublicationIntent", payload))

    def test_unknown_charge_must_have_null_amount(self):
        payload = json.loads((ROOT / "contracts" / "v1" / "fixtures" / "charge_entry.json").read_text())
        payload["chargeKind"] = "unknown"
        payload["amount"] = "0"
        self.assertTrue(validate.validate_named("ChargeEntry", payload))
        payload["amount"] = None
        self.assertEqual([], validate.validate_named("ChargeEntry", payload))


if __name__ == "__main__":
    unittest.main()
