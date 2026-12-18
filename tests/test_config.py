import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from harness.config import Config, ConfigDraft, ConfigError, _replace


class ConfigTests(unittest.TestCase):
    def test_auto_feedback_default_turns(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(64, Config(root).get("max_turns"))

    def test_max_tool_calls_defaults_to_128(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(128, Config(root).get("max_tool_calls"))

    def test_workspace_storage_quotas_are_removed(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            self.assertIsNone(config.get("workspace_file_limit"))
            self.assertIsNone(config.get("workspace_total_limit"))
            self.assertIsNone(config.get("workspace_files_limit"))
            self.assertEqual(131072, config.get("workspace_read_limit"))
            self.assertEqual(100, config.get("workspace_list_limit"))

    def test_legacy_workspace_quota_keys_are_dropped(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "workspace_file_limit": 32768,
                "workspace_total_limit": 262144,
                "workspace_files_limit": 2,
                "workspace_read_limit": 16384,
            }), encoding="utf-8")
            config = Config(root)
            self.assertIsNone(config.get("workspace_file_limit"))
            self.assertIsNone(config.get("workspace_total_limit"))
            self.assertIsNone(config.get("workspace_files_limit"))
            self.assertEqual(131072, config.get("workspace_read_limit"))
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("workspace_file_limit", saved)
            self.assertNotIn("workspace_total_limit", saved)
            self.assertNotIn("workspace_files_limit", saved)
            path.write_text(json.dumps({
                "workspace_read_limit": 2048,
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual(2048, config.get("workspace_read_limit"))

    def test_wifi_txpower_defaults_to_10_dbm(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(10, Config(root).get("wifi_txpower_dbm"))

    def test_wifi_txpower_is_clamped_to_driver_range(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(
                json.dumps({"wifi_txpower_dbm": 40}), encoding="utf-8")
            self.assertEqual(20, Config(root).get("wifi_txpower_dbm"))
            path.write_text(
                json.dumps({"wifi_txpower_dbm": 1}), encoding="utf-8")
            self.assertEqual(2, Config(root).get("wifi_txpower_dbm"))
            path.write_text(
                json.dumps({"wifi_txpower_dbm": "high"}), encoding="utf-8")
            self.assertEqual(10, Config(root).get("wifi_txpower_dbm"))

    def test_numeric_config_values_are_normalized_and_clamped(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "max_tokens": "not-a-number",
                "web_port": 99999,
                "stream_content_limit": -5,
                "temperature": 9,
                "max_turns": "20",
                "web_login_max_ips": 0,
                "web_boot_timeout_s": 999,
                "wifi_maintain_timeout_s": 99,
                "web_turn_thread_stack_kb": 8,
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual(32768, config.get("max_tokens"))
            self.assertEqual(65535, config.get("web_port"))
            self.assertEqual(1024, config.get("stream_content_limit"))
            self.assertEqual(2.0, config.get("temperature"))
            self.assertEqual(20, config.get("max_turns"))
            self.assertEqual(1, config.get("web_login_max_ips"))
            self.assertEqual(120, config.get("web_boot_timeout_s"))
            self.assertEqual(30, config.get("wifi_maintain_timeout_s"))
            self.assertEqual(16, config.get("web_turn_thread_stack_kb"))

    def test_boolean_and_fractional_values_are_not_coerced(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "auto_run": 1,
                "stream": 0,
                "max_turns": 20.5,
                "max_tokens": 1000.0,
                "temperature": True,
                "http_tool_allowed_ports": [443, 80.5, True, 443],
            }), encoding="utf-8")
            config = Config(root)
            self.assertFalse(config.get("auto_run"))
            self.assertTrue(config.get("stream"))
            self.assertEqual(64, config.get("max_turns"))
            self.assertEqual(1000, config.get("max_tokens"))
            self.assertEqual(0.2, config.get("temperature"))
            self.assertEqual([443], config.get("http_tool_allowed_ports"))

    def test_string_and_list_defaults_are_normalized(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "base_url": 123,
                "http_tool_allowed_ports": "443",
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual("https://api.openai.com/v1",
                             config.get("base_url"))
            self.assertEqual([80, 443],
                             config.get("http_tool_allowed_ports"))
            path.write_text(json.dumps({
                "http_tool_allowed_ports": [443, "bad", 70000, 443],
            }), encoding="utf-8")
            self.assertEqual([443],
                             Config(root).get("http_tool_allowed_ports"))

    def test_tls_verify_fails_closed_for_non_boolean_values(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            for value in (None, 0, "", "false", "no"):
                path.write_text(
                    json.dumps({"tls_verify": value}), encoding="utf-8")
                self.assertTrue(
                    Config(root).get("tls_verify"), repr(value))
            path.write_text(
                json.dumps({"tls_verify": False}), encoding="utf-8")
            self.assertFalse(Config(root).get("tls_verify"))
            config = Config(root)
            config.set("tls_verify", 0, save=False)
            self.assertTrue(config.get("tls_verify"))
            config.set("tls_verify", False, save=False)
            self.assertFalse(config.get("tls_verify"))

    def test_corrupt_config_is_quarantined_and_defaults_are_used(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text("{not valid json", encoding="utf-8")
            config = Config(root)
            self.assertEqual(64, config.get("max_turns"))
            self.assertEqual(1, len(config.recovered))
            self.assertEqual("config.json", config.recovered[0][0])
            self.assertTrue(
                config.recovered[0][1].endswith("config.json.bad"))
            self.assertTrue(
                pathlib.Path(config.recovered[0][1]).exists())
            # A fresh default file is written so the next boot is clean.
            self.assertTrue(path.exists())
            self.assertTrue(json.loads(path.read_text(encoding="utf-8")))

    def test_non_object_config_is_quarantined(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
            config = Config(root)
            self.assertEqual(64, config.get("max_turns"))
            self.assertTrue(pathlib.Path(str(path) + ".bad").exists())

    def test_corrupt_secrets_are_quarantined(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "secrets.json"
            path.write_text("{broken", encoding="utf-8")
            config = Config(root)
            self.assertEqual("", config.secret("api_key"))
            self.assertEqual(1, len(config.recovered))
            self.assertEqual("secrets.json", config.recovered[0][0])
            self.assertTrue(
                config.recovered[0][1].endswith("secrets.json.bad"))
            self.assertTrue(
                pathlib.Path(config.recovered[0][1]).exists())

    def test_round_trip_and_secret_separation(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set("model", "demo")
            config.set_secret("api_key", "do-not-publish")
            loaded = Config(root)
            self.assertEqual("demo", loaded.get("model"))
            self.assertEqual("do-not-publish", loaded.secret("api_key"))
            self.assertNotIn("api_key", loaded.public_values())
            self.assertNotIn("do-not-publish", (pathlib.Path(root) / "config.json").read_text())
            self.assertIn("do-not-publish", (pathlib.Path(root) / "secrets.json").read_text())

    def test_model_validation_reports_missing_fields(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            with self.assertRaises(ConfigError) as caught:
                config.validate_model()
            self.assertIn("model", str(caught.exception))
            self.assertIn("api_key", str(caught.exception))

    def test_removed_tool_settings_are_dropped(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "auto_save_tools": True,
                "tools_in_prompt": 5,
                "tool_data_files": 8,
            }), encoding="utf-8")
            config = Config(root)
            self.assertNotIn("auto_save_tools", config.values)
            self.assertNotIn("tools_in_prompt", config.values)
            self.assertNotIn("tool_data_files", config.values)

    def test_removed_deepseek_search_settings_are_dropped_and_saved(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            secrets_path = pathlib.Path(root) / "secrets.json"
            path.write_text(json.dumps({
                "search_provider": "deepseek",
                "search_url": "https://api.deepseek.com/v1/tools/search",
                "search_content_limit": 2048,
                "search_include_content": True,
            }), encoding="utf-8")
            secrets_path.write_text(json.dumps({
                "search_api_key": "old-search-secret",
                "api_key": "model-secret",
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual("auto", config.get("search_provider"))
            for key in ("search_url", "search_content_limit",
                        "search_include_content"):
                self.assertNotIn(key, config.values)
                self.assertNotIn(key, json.loads(path.read_text()))
            self.assertNotIn("search_api_key", config.secrets)
            self.assertNotIn(
                "search_api_key", json.loads(secrets_path.read_text()))
            self.assertEqual("model-secret", config.secret("api_key"))

    def test_removed_peripheral_settings_are_dropped_and_saved(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "peripherals_enabled": True,
                "allowed_gpio_pins": [4],
                "spi_buses": [{"id": 1, "sck": 12, "mosi": 11}],
                "peripheral_max_transfer": 4096,
            }), encoding="utf-8")
            config = Config(root)
            for key in (
                "peripherals_enabled", "allowed_gpio_pins", "spi_buses",
                "peripheral_max_transfer",
            ):
                self.assertNotIn(key, config.values)
                self.assertNotIn(key, json.loads(path.read_text()))

    def test_thinking_level_persists_and_retired_levels_migrate(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            self.assertEqual("high", config.get("thinking_level"))
            config.set("thinking_level", "max")
            self.assertEqual("max", Config(root).get("thinking_level"))
            path = pathlib.Path(root) / "config.json"
            for retired, expected in (("medium", "high"),
                                      ("middle", "high"),
                                      ("default", "high"),
                                      ("nonsense", "high")):
                path.write_text(json.dumps({"thinking_level": retired}),
                                encoding="utf-8")
                self.assertEqual(expected, Config(root).get("thinking_level"))

    def test_legacy_stream_idle_timeout_is_migrated(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({"stream_idle_timeout": 120}),
                            encoding="utf-8")
            self.assertEqual(300, Config(root).get("stream_idle_timeout"))
            # Once the first-token key exists, an explicit 120 is respected.
            path.write_text(json.dumps({
                "stream_idle_timeout": 120,
                "stream_first_token_timeout": 600,
            }), encoding="utf-8")
            self.assertEqual(120, Config(root).get("stream_idle_timeout"))

    def test_legacy_web_history_window_is_migrated(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "web_history_limit": 50,
                "web_history_chars": 32768,
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual(200, config.get("web_history_limit"))
            self.assertEqual(131072, config.get("web_history_chars"))
            path.write_text(json.dumps({
                "web_history_limit": 50,
                "web_history_chars": 32768,
                "stream_first_token_timeout": 600,
            }), encoding="utf-8")
            # Still migrated: the marker key is unrelated to these two.
            self.assertEqual(200, Config(root).get("web_history_limit"))

    def test_legacy_feedback_and_tool_limits_are_migrated(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({
                "max_turns": 32,
                "max_tool_calls": 16,
                "memory_append_limit": 512,
                "memory_char_limit": 8192,
                "history_messages": 200,
                "conversation_max_messages": 120,
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual(64, config.get("max_turns"))
            self.assertEqual(128, config.get("max_tool_calls"))
            self.assertIsNone(config.get("memory_append_limit"))
            self.assertIsNone(config.get("memory_char_limit"))
            self.assertEqual(2000, config.get("history_messages"))
            self.assertEqual(400, config.get("conversation_max_messages"))
            path.write_text(json.dumps({
                "history_messages": 400,
            }), encoding="utf-8")
            self.assertEqual(2000, Config(root).get("history_messages"))
            path.write_text(json.dumps({
                "max_turns": 40,
                "max_tool_calls": 20,
                "memory_append_limit": 600,
                "history_messages": 300,
                "conversation_max_messages": 150,
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual(40, config.get("max_turns"))
            self.assertEqual(20, config.get("max_tool_calls"))
            self.assertIsNone(config.get("memory_append_limit"))
            self.assertEqual(300, config.get("history_messages"))
            self.assertEqual(150, config.get("conversation_max_messages"))
            path.write_text(json.dumps({
                "max_tool_calls": 64,
            }), encoding="utf-8")
            config = Config(root)
            self.assertEqual(128, config.get("max_tool_calls"))

    def test_thinking_text_is_visible_by_default(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            self.assertTrue(config.get("show_thinking"))

    def test_reset_memory_restores_defaults_without_writing(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set("model", "demo")
            config.set_secret("api_key", "secret")
            config.reset_memory()
            self.assertEqual("", config.get("model"))
            self.assertEqual("", config.secret("api_key"))
            loaded = Config(root)
            self.assertEqual("demo", loaded.get("model"))
            self.assertEqual("secret", loaded.secret("api_key"))

    def test_stale_secret_temp_files_are_removed_on_load(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set_secret("api_key", "published")
            secrets_path = pathlib.Path(root) / "secrets.json"
            temp_path = pathlib.Path(root) / "secrets.json.tmp"
            temp_path.write_text(
                json.dumps({"api_key": "must-not-leak"}), encoding="utf-8")
            loaded = Config(root)
            self.assertEqual("published", loaded.secret("api_key"))
            self.assertFalse(temp_path.exists())
            self.assertTrue(secrets_path.exists())

    def test_complete_secret_temp_is_promoted_when_base_is_missing(self):
        with tempfile.TemporaryDirectory() as root:
            temp_path = pathlib.Path(root) / "secrets.json.tmp"
            temp_path.write_text(
                json.dumps({"api_key": "recovered"}), encoding="utf-8")
            loaded = Config(root)
            self.assertEqual("recovered", loaded.secret("api_key"))
            self.assertFalse(temp_path.exists())
            self.assertTrue((pathlib.Path(root) / "secrets.json").exists())

    def test_invalid_secret_temp_is_removed_without_promotion(self):
        with tempfile.TemporaryDirectory() as root:
            temp_path = pathlib.Path(root) / "secrets.json.tmp"
            temp_path.write_text("{not valid", encoding="utf-8")
            loaded = Config(root)
            self.assertEqual("", loaded.secret("api_key"))
            self.assertFalse(temp_path.exists())
            self.assertFalse(
                (pathlib.Path(root) / "secrets.json").exists())

    def test_invalid_secret_temp_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as root:
            base = pathlib.Path(root) / "secrets.json"
            temp_path = pathlib.Path(root) / "secrets.json.tmp"
            backup_path = pathlib.Path(root) / "secrets.json.bak"
            temp_path.write_text("{not valid", encoding="utf-8")
            backup_path.write_text(
                json.dumps({"api_key": "from-backup"}), encoding="utf-8")
            loaded = Config(root)
            self.assertEqual("from-backup", loaded.secret("api_key"))
            self.assertTrue(base.exists())
            self.assertFalse(temp_path.exists())
            self.assertFalse(backup_path.exists())

    def test_stale_json_backups_are_removed_on_load(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set_secret("api_key", "current")
            backup = pathlib.Path(root) / "secrets.json.bak"
            backup.write_text(
                json.dumps({"api_key": "old"}), encoding="utf-8")
            loaded = Config(root)
            self.assertEqual("current", loaded.secret("api_key"))
            self.assertFalse(backup.exists())

    def test_atomic_replace_restores_old_file_when_swap_fails(self):
        with tempfile.TemporaryDirectory() as root:
            destination = pathlib.Path(root) / "config.json"
            source = pathlib.Path(root) / "config.json.tmp"
            destination.write_text("old", encoding="utf-8")
            source.write_text("new", encoding="utf-8")
            real_rename = os.rename
            calls = {"count": 0}

            def flaky(source_path, destination_path):
                calls["count"] += 1
                if calls["count"] in (1, 3):
                    raise OSError("simulated swap failure")
                return real_rename(source_path, destination_path)

            with mock.patch("harness.config.os.rename", side_effect=flaky):
                with self.assertRaises(OSError):
                    _replace(str(source), str(destination))
            self.assertEqual("old", destination.read_text(encoding="utf-8"))
            self.assertEqual("new", source.read_text(encoding="utf-8"))

    def test_ca_file_inside_workspace_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set("base_url", "https://api.example/v1", save=False)
            config.set("model", "demo", save=False)
            config.set("ca_file", "/workspace/ca.pem", save=False)
            config.set_secret("api_key", "test", save=False)
            with self.assertRaises(ConfigError) as caught:
                config.validate_model()
            self.assertIn("/workspace", str(caught.exception))

    def test_ca_file_aliases_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            for path in (
                    "/WORKSPACE/ca.pem",
                    "/./workspace/ca.pem",
                    "//workspace/ca.pem",
                    "workspace/ca.pem",
                    "/tmp/../workspace/ca.pem",
                    "/ca.crt"):
                config = Config(root)
                config.set("base_url", "https://api.example/v1", save=False)
                config.set("model", "demo", save=False)
                config.set("ca_file", path, save=False)
                config.set_secret("api_key", "test", save=False)
                with self.assertRaises(ConfigError):
                    config.validate_model()

    def test_ca_file_loading_normalizes_safe_paths_and_rejects_aliases(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "config.json"
            path.write_text(json.dumps({"ca_file": "/./ca.pem"}))
            config = Config(root)
            self.assertEqual("/ca.pem", config.get("ca_file"))
            path.write_text(json.dumps({"ca_file": "/WORKSPACE/ca.pem"}))
            config = Config(root)
            self.assertEqual("/ca.pem", config.get("ca_file"))

    def test_missing_ca_file_is_reported(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set("model", "demo", save=False)
            config.set("ca_file", "/missing-ca.pem", save=False)
            config.set_secret("api_key", "test", save=False)
            with self.assertRaises(ConfigError) as caught:
                config.validate_model()
            self.assertIn("CA file is missing", str(caught.exception))

    def test_save_all_restores_both_files_when_second_write_fails(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.set("model", "old-model")
            config.set_secret("api_key", "old-secret")
            config_path = pathlib.Path(root) / "config.json"
            secrets_path = pathlib.Path(root) / "secrets.json"
            old_config = config_path.read_text()
            old_secrets = secrets_path.read_text()
            config.values["model"] = "new-model"
            config.secrets["api_key"] = "new-secret"

            from harness import config as config_module
            original_write_json = config_module.write_json

            def fail_secrets(path, value):
                if path.endswith("secrets.json"):
                    raise OSError("disk full")
                return original_write_json(path, value)

            with mock.patch("harness.config.write_json", side_effect=fail_secrets):
                with self.assertRaises(OSError):
                    config.save_all()
            self.assertEqual(old_config, config_path.read_text())
            self.assertEqual(old_secrets, secrets_path.read_text())
            loaded = Config(root)
            self.assertEqual("old-model", loaded.get("model"))
            self.assertEqual("old-secret", loaded.secret("api_key"))


class ConfigDraftTests(unittest.TestCase):
    def test_draft_isolated_and_clone_preserves_effects(self):
        with tempfile.TemporaryDirectory() as root:
            config = Config(root)
            config.values["model"] = "live-model"
            config.secrets["api_key"] = "live-key"
            draft = ConfigDraft.from_config(config)
            draft.set("model", "staged-model")
            draft.set_secret("api_key", "staged-key")
            draft.model_changed = True
            self.assertEqual("live-model", config.get("model"))
            self.assertEqual("live-key", config.secret("api_key"))

            clone = draft.clone()
            clone.set("model", "second-model")
            self.assertEqual("staged-model", draft.get("model"))
            self.assertTrue(clone.model_changed)

    def test_unknown_secret_is_rejected(self):
        draft = ConfigDraft({}, {})
        with self.assertRaises(ConfigError):
            draft.set_secret("not_a_secret", "x")


if __name__ == "__main__":
    unittest.main()
