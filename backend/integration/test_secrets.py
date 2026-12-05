"""凭据存储适配层：用可注入的假保护器验证迁移、降级与恢复（不依赖 Windows DPAPI）。"""
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integration import model_roles, ofm_runtime, secret_store


def fake_pair():
    key = b"novel"

    def flip(raw):
        return bytes(byte ^ key[index % len(key)] for index, byte in enumerate(raw))

    return flip, flip


def broken_pair():
    def protect(raw):
        return b"x"

    def unprotect(raw):
        raise RuntimeError("cannot decrypt")

    return protect, unprotect


class SecretStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-secrets-")
        self.root = Path(self.temp.name)
        self.written = []

    def tearDown(self):
        self.temp.cleanup()

    def write(self, config):
        self.written.append(json.loads(json.dumps(config)))
        (self.root / "ai.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    def test_round_trip_moves_keys_out_of_the_config(self):
        config = {"base_url": "https://api.example.com/v1", "api_key": "sk-secret-one",
                  "roles": {"D": {"model": "d-model", "api_key": "sk-secret-two"}}}
        result = secret_store.save(self.root, config, self.write, codec_pair=fake_pair())
        self.assertTrue(result["migrated"])
        self.assertEqual(result["stored"], 2)
        stored = (self.root / "ai.json").read_text(encoding="utf-8")
        self.assertNotIn("sk-secret-one", stored)
        self.assertNotIn("sk-secret-two", stored)
        blob = (self.root / secret_store.STORE_NAME).read_text(encoding="utf-8")
        self.assertNotIn("sk-secret-one", blob)
        loaded = secret_store.load(self.root, json.loads(stored), codec_pair=fake_pair())
        self.assertEqual(loaded["api_key"], "sk-secret-one")
        self.assertEqual(loaded["roles"]["D"]["api_key"], "sk-secret-two")

    def test_ofm_port_move_keeps_protected_credentials_and_previous_generation(self):
        old_url = "http://127.0.0.1:18000/v1"
        live_url = "http://127.0.0.1:18001/v1"
        config = {"providers": {
            "ofm": {"protocol": "ofm_standalone", "base_url": old_url, "api_key": "fixture-ofm"},
            "free": {"protocol": "free_pool", "base_url": old_url, "api_key": "fixture-free"},
            "other": {"protocol": "openai_compatible", "base_url": "https://fixture.invalid/v1",
                      "api_key": "fixture-other"},
        }}
        pair = fake_pair()
        secret_store.save(self.root, config, self.write, codec_pair=pair)
        app_config = self.root / "ai.json"
        original = json.loads(app_config.read_text(encoding="utf-8"))
        with patch.object(model_roles, "config_path", return_value=app_config):
            with patch.object(ofm_runtime.bridge, "write_json_atomic", side_effect=OSError("fixture")):
                self.assertFalse(ofm_runtime.persist_service_url(live_url))
            before_retry = json.loads(app_config.read_text(encoding="utf-8"))
            self.assertEqual(before_retry, original)
            self.assertEqual(secret_store.load(self.root, before_retry, pair)["providers"]["ofm"]["api_key"],
                             "fixture-ofm")
            self.assertTrue(ofm_runtime.persist_service_url(live_url))
        current = json.loads(app_config.read_text(encoding="utf-8"))
        self.assertNotEqual(current[secret_store.GENERATION], original[secret_store.GENERATION])
        self.assertTrue(all(not item["api_key"] for item in current["providers"].values()))
        loaded = secret_store.load(self.root, current, pair)["providers"]
        self.assertEqual(loaded["ofm"]["base_url"], live_url)
        self.assertEqual(loaded["free"]["base_url"], live_url)
        self.assertEqual(loaded["other"]["base_url"], "https://fixture.invalid/v1")
        self.assertEqual({key: item["api_key"] for key, item in loaded.items()},
                         {"ofm": "fixture-ofm", "free": "fixture-free", "other": "fixture-other"})
        previous = secret_store.load(self.root, original, pair)["providers"]
        self.assertEqual(previous["free"]["api_key"], "fixture-free")

    def test_unavailable_protection_keeps_plaintext_and_says_so(self):
        config = {"api_key": "sk-keep-me"}
        result = secret_store.save(self.root, config, self.write, codec_pair=None)
        self.assertFalse(result["migrated"])
        self.assertEqual(result["mode"], "plaintext-acl")
        self.assertEqual(result["detail"], secret_store.status(self.root, None)["detail"])
        self.assertEqual(self.written[-1]["api_key"], "sk-keep-me")
        self.assertEqual(secret_store.load(self.root, config, codec_pair=None)["api_key"], "sk-keep-me")

    def test_failed_write_verification_keeps_the_old_plaintext(self):
        config = {"api_key": "sk-safe"}
        result = secret_store.save(self.root, config, self.write, codec_pair=broken_pair())
        self.assertFalse(result["migrated"])
        self.assertEqual(self.written[-1]["api_key"], "sk-safe")
        self.assertEqual(secret_store.load(self.root, config, codec_pair=fake_pair())["api_key"], "sk-safe")

    def test_corrupt_store_does_not_break_loading(self):
        (self.root / secret_store.STORE_NAME).write_text("{not json", encoding="utf-8")
        config = {"api_key": "sk-plain"}
        self.assertEqual(secret_store.load(self.root, config, codec_pair=fake_pair())["api_key"], "sk-plain")

    def test_backup_is_encrypted_and_restorable(self):
        config = {"api_key": "sk-backup"}
        secret_store.save(self.root, config, self.write, codec_pair=fake_pair())
        backup = secret_store.backup(self.root, fake_pair())
        self.assertIsNotNone(backup)
        text = Path(backup).read_text(encoding="utf-8")
        self.assertNotIn("sk-backup", text)
        (self.root / secret_store.STORE_NAME).unlink()
        outcome = secret_store.restore_backup(self.root, self.write, codec_pair=fake_pair())
        self.assertEqual(outcome["restored"], ["root"])
        self.assertEqual(secret_store.load(self.root, self.written[-1], codec_pair=fake_pair())["api_key"], "sk-backup")

    def test_status_reports_unavailable_without_protection(self):
        self.assertEqual(secret_store.status(self.root, None)["mode"], "plaintext-acl")
        self.assertFalse(secret_store.status(self.root, None)["available"])
        self.assertEqual(secret_store.status(self.root, fake_pair())["mode"], "dpapi")

    def test_clearing_credentials_cannot_restore_old_values(self):
        pair = fake_pair()
        initial = {"api_key": "root-test-key", "roles": {"D": {"api_key": "role-test-key"}}}
        secret_store.save(self.root, initial, self.write, codec_pair=pair)
        config = secret_store.load(self.root, self.written[-1], codec_pair=pair)
        config["api_key"] = ""
        secret_store.save(self.root, config, self.write, codec_pair=pair)
        current = secret_store.load(self.root, self.written[-1], codec_pair=pair)
        self.assertEqual(current["api_key"], "")
        self.assertEqual(current["roles"]["D"]["api_key"], "role-test-key")
        current["roles"]["D"]["api_key"] = ""
        secret_store.save(self.root, current, self.write, codec_pair=None)
        recovered = secret_store.load(self.root, self.written[-1], codec_pair=pair)
        self.assertEqual(recovered["roles"]["D"]["api_key"], "")
        secret_store.save(self.root, recovered, self.write, codec_pair=pair)
        self.assertEqual(secret_store._decrypt(self.root, pair), {})

    def test_corrupt_backup_cannot_overwrite_active_credentials(self):
        pair = fake_pair()
        secret_store.save(self.root, {"api_key": "active-test-key"}, self.write, codec_pair=pair)
        active = secret_store.store_path(self.root)
        before = active.read_bytes()
        (self.root / secret_store.BACKUP_NAME).write_text(
            '{"schema_version":1,"secrets":{"root":"invalid base64"}}', encoding="utf-8")
        with self.assertRaises(secret_store.SecretCorrupt):
            secret_store.restore_backup(self.root, self.write, codec_pair=pair)
        self.assertEqual(active.read_bytes(), before)
        self.assertEqual(secret_store.load(self.root, self.written[-1], codec_pair=pair)["api_key"], "active-test-key")

    def test_interrupted_config_write_retains_the_old_connection_credentials(self):
        pair = fake_pair()
        secret_store.save(self.root, {"base_url": "https://old.example.invalid", "api_key": "old-key"},
                          self.write, codec_pair=pair)
        old_config = dict(self.written[-1])

        def fail(config):
            during = secret_store.load(self.root, dict(old_config), codec_pair=pair)
            self.assertEqual(during["api_key"], "old-key")
            raise OSError("simulated config write failure")

        replacement = {**old_config, "base_url": "https://new.example.invalid", "api_key": "new-key"}
        with self.assertRaises(OSError):
            secret_store.save(self.root, replacement, fail, codec_pair=pair)
        self.assertEqual(secret_store.load(self.root, dict(old_config), codec_pair=pair)["api_key"], "old-key")
        secret_store.save(self.root, replacement, self.write, codec_pair=pair)
        self.assertEqual(secret_store.load(self.root, self.written[-1], codec_pair=pair)["api_key"], "new-key")

    def test_first_generation_preserves_a_legacy_unversioned_store(self):
        pair = fake_pair()
        secret_store._write_atomic(secret_store.store_path(self.root), {
            "schema_version": 1, "secrets": {"root": base64.b64encode(pair[0](b"legacy-key")).decode("ascii")},
        })
        legacy = {"secret_store": "dpapi", "api_key": ""}
        def check(config):
            during = secret_store.load(self.root, dict(legacy), codec_pair=pair)
            self.assertEqual(during["api_key"], "legacy-key")
            self.write(config)
        secret_store.save(self.root, {**legacy, "api_key": "replacement"}, check, codec_pair=pair)
        self.assertEqual(secret_store.load(self.root, self.written[-1], codec_pair=pair)["api_key"], "replacement")

    def test_explicit_backup_restore_keeps_the_unmatched_active_generation(self):
        pair = fake_pair()
        secret_store.save(self.root, {"api_key": "fixture-backup"}, self.write, codec_pair=pair)
        secret_store.save(self.root, {**self.written[-1], "api_key": "fixture-active"},
                          self.write, codec_pair=pair)
        active_config = self.written[-1].copy()
        repaired = secret_store.restore_backup(self.root, self.write, codec_pair=pair,
                                               existing_config={"model": "preserved"})
        self.assertEqual(repaired["restored"], ["root"])
        self.assertEqual(self.written[-1]["model"], "preserved")
        self.assertEqual(secret_store.load(self.root, self.written[-1], codec_pair=pair)["api_key"],
                         "fixture-backup")
        self.assertEqual(secret_store.load(self.root, active_config, codec_pair=pair)["api_key"],
                         "fixture-active")

    def test_old_config_generation_does_not_overwrite_active_ciphertext(self):
        pair = fake_pair()
        secret_store.save(self.root, {"api_key": "fixture-original"}, self.write, codec_pair=pair)
        old = dict(self.written[-1])
        for key in ("fixture-second", "fixture-active"):
            secret_store.save(self.root, {**self.written[-1], "api_key": key}, self.write, codec_pair=pair)
        active = dict(self.written[-1])
        protected = self.root / secret_store.STORE_NAME
        backup = self.root / secret_store.BACKUP_NAME
        recorded = protected.read_bytes(), backup.read_bytes()

        restored = secret_store.load(self.root, old.copy(), codec_pair=pair)
        self.assertFalse(secret_store.status(self.root, pair, config=restored)["available"])
        restored["model"] = "unrelated"
        result = secret_store.save(self.root, restored, self.write, codec_pair=pair)
        self.assertEqual((result["mode"], result["migrated"]), ("dpapi", False))
        self.assertEqual(self.written[-1]["model"], "unrelated")
        self.assertEqual((protected.read_bytes(), backup.read_bytes()), recorded)
        self.assertEqual(secret_store.load(self.root, active, codec_pair=pair)["api_key"], "fixture-active")
        with self.assertRaises(secret_store.SecretCorrupt):
            secret_store.save(self.root, {**old, "api_key": "fixture-new"}, self.write, codec_pair=pair)
        self.assertEqual((protected.read_bytes(), backup.read_bytes()), recorded)

    def test_unrelated_settings_save_preserves_unavailable_protected_credentials(self):
        pair = fake_pair()
        secret_store.save(self.root, {"base_url": "https://original.example.invalid", "api_key": "protected-key"},
                          self.write, codec_pair=pair)
        json_config = dict(self.written[-1])
        for unavailable in (None, broken_pair()):
            with self.subTest(codec=unavailable):
                loaded = secret_store.load(self.root, dict(json_config), codec_pair=unavailable)
                self.assertEqual(loaded["api_key"], "")
                loaded["model"] = "new-model"
                result = secret_store.save(self.root, loaded, self.write, codec_pair=unavailable)
                self.assertEqual(result["mode"], "dpapi")
                self.assertNotIn(secret_store._UNAVAILABLE, self.written[-1])
                recovered = secret_store.load(self.root, self.written[-1], codec_pair=pair)
                self.assertEqual((recovered["model"], recovered["api_key"]), ("new-model", "protected-key"))
                with self.assertRaises(secret_store.SecretUnavailable):
                    secret_store.save(self.root, {**loaded, "base_url": "https://different.example.invalid"},
                                      self.write, codec_pair=unavailable)

    def test_unavailable_protection_does_not_write_a_replacement_in_plaintext(self):
        pair = fake_pair()
        secret_store.save(self.root, {"api_key": "active-key"}, self.write, codec_pair=pair)
        config = dict(self.written[-1])
        original = secret_store.store_path(self.root).read_bytes()
        for unavailable in (None, broken_pair()):
            with self.subTest(codec=unavailable):
                loaded = secret_store.load(self.root, dict(config), codec_pair=unavailable)
                reported = secret_store.status(self.root, unavailable, config=loaded)
                self.assertFalse(reported["available"])
                self.assertTrue(reported["store"])
                loaded["api_key"] = "replacement"
                with self.assertRaises(secret_store.SecretUnavailable):
                    secret_store.save(self.root, loaded, self.write, codec_pair=unavailable)
                self.assertEqual(self.written[-1], config)
                self.assertEqual(secret_store.store_path(self.root).read_bytes(), original)

    def test_backup_cannot_move_credentials_to_a_different_endpoint(self):
        pair = fake_pair()
        original = {"base_url": "https://original.example.invalid", "api_key": "old-key"}
        secret_store.save(self.root, original, self.write, codec_pair=pair)
        previous = dict(self.written[-1])
        secret_store.save(self.root, {**previous, "base_url": "https://different.example.invalid", "api_key": "new-key"},
                          self.write, codec_pair=pair)
        current = dict(self.written[-1])
        path = secret_store.store_path(self.root)
        before = path.read_bytes()
        with self.assertRaises(secret_store.SecretUnavailable):
            secret_store.restore_backup(self.root, self.write, codec_pair=pair, existing_config=current)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(secret_store.load(self.root, dict(current), codec_pair=pair)["api_key"], "new-key")
        mismatched = {**current, "base_url": original["base_url"]}
        self.assertEqual(secret_store.load(self.root, mismatched, codec_pair=pair)["api_key"], "")

    def test_unbound_legacy_backup_leaves_the_current_config_untouched(self):
        pair = fake_pair()
        protected = base64.b64encode(pair[0](b"legacy-key")).decode("ascii")
        backup = self.root / secret_store.BACKUP_NAME
        secret_store._write_atomic(backup, {"schema_version": 1, "secrets": {"root": protected}})
        with self.assertRaises(secret_store.SecretUnavailable):
            secret_store.restore_backup(self.root, self.write, codec_pair=pair, existing_config={"model": "current"})
        self.assertEqual(self.written, [])
        self.assertTrue(backup.is_file())

    def test_restore_only_changes_slots_present_in_the_backup(self):
        pair = fake_pair()
        secret_store.save(self.root, {"api_key": "old-key"}, self.write, codec_pair=pair)
        config = {**self.written[-1], "api_key": "current-key", "roles": {"D": {"api_key": "new-role-key"}}}
        secret_store.save(self.root, config, self.write, codec_pair=pair)
        result = secret_store.restore_backup(self.root, self.write, codec_pair=pair, existing_config=self.written[-1])
        loaded = secret_store.load(self.root, self.written[-1], codec_pair=pair)
        self.assertEqual(result["restored"], ["root"])
        self.assertEqual(loaded["api_key"], "old-key")
        self.assertEqual(loaded["roles"]["D"]["api_key"], "new-role-key")


if __name__ == "__main__":
    unittest.main()
