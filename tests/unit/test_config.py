# Copyright (C) 2026 Genius Dynamics
# SPDX-License-Identifier: GPL-3.0-or-later

import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

IMAGEROOT = Path(__file__).resolve().parents[2] / "imageroot"
sys.path.insert(0, str(IMAGEROOT / "pypkg"))
import webmail_config as config


class SettingsTest(unittest.TestCase):
    def test_cookie_settings_reject_subscription_push_and_insecure_cookies(self):
        settings = {"host": "replica.example.test", "session_backend": "cookie"}
        for field, value, error in (
            ("push_url", "https://webmail.example.test", "cookie_requires_relay"),
            ("secure_cookies", "0", "cookie_requires_https"),
            ("public_host", "https://webmail.example.test", "host_format"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(config.InvalidSetting, error):
                config.merge_settings(config.DEFAULTS, {**settings, field: value})

    def test_partial_update_keeps_settings(self):
        previous = config.merge_settings(config.DEFAULTS, {
            "host": "Webmail.Example.Test.",
            "server_mode": "manual",
            "mail_server_url": "https://mail.example.test/",
        })
        merged = config.merge_settings(previous, {"administration": False})
        self.assertEqual(merged["host"], "webmail.example.test")
        self.assertEqual(merged["mail_server_url"], "https://mail.example.test")
        self.assertFalse(merged["administration"])
        self.assertTrue(previous["administration"])

    def test_policy_requires_unique_versions(self):
        with self.assertRaisesRegex(config.InvalidSetting, "invalid_policy"):
            config.normalize_policy({"changes": [
                {"version": "1", "settings": {}},
                {"version": " 1 ", "settings": {}},
            ]})

    def test_normalizes_routes(self):
        self.assertEqual(config.mail_routes([
            {"domain": "_comment", "url": "ignored"},
            {"domain": " Example.Com. ", "url": "https://one.example.com///"},
            {"domain": "other.example", "url": "http://two.example:8080", "adminUrl": "https://admin.example/"},
        ]), {
            "example.com": "https://one.example.com",
            "other.example": {"url": "http://two.example:8080", "adminUrl": "https://admin.example"},
        })

    def test_rejects_duplicate_domain_and_invalid_urls(self):
        with self.assertRaisesRegex(config.InvalidSetting, "duplicate_domain"):
            config.mail_routes([
                {"domain": "Example.Com", "url": "https://one.example.com"},
                {"domain": " example.com. ", "url": "https://two.example.com"},
            ])
        for url in ("//example.com", "imap://example.com", "https://", "https://example.com:invalid"):
            with self.subTest(url=url), self.assertRaisesRegex(config.InvalidSetting, "invalid_url"):
                config.mail_routes([{"domain": "example.com", "url": url}])


class RenderTest(unittest.TestCase):
    def test_cookie_mode_renders_shared_public_origin_and_relay(self):
        settings = config.merge_settings(config.DEFAULTS, {
            "host": "replica.example.test",
            "session_backend": "cookie",
            "public_host": " Webmail.Example.Test. ",
        })
        config.render(settings, {})
        env = Path("webmail.env").read_text()
        for line in ("PUBLIC_URL=https://webmail.example.test", "SESSION_BACKEND=cookie",
                     "PUSH_MODE=relay", "SECURE_COOKIES=1", "SESSION_FILE="):
            self.assertIn(line, env.splitlines())

    def test_app_rotation_survives_oauth_provisioning_and_can_retire_old_key(self):
        config.ensure_secrets()
        original = config.load_secrets()
        current, previous = "a" * 48, original["APP_SECRET"]
        config.set_app_secrets(current, previous)
        self.assertEqual(config.load_secrets()["OAUTH_CLIENT_SECRET"], original["OAUTH_CLIENT_SECRET"])
        config.ensure_secrets("replacement-oauth")
        self.assertEqual(config.load_secrets()["APP_SECRET_PREVIOUS"], previous)
        config.set_app_secrets(current)
        self.assertNotIn("APP_SECRET_PREVIOUS", config.load_secrets())
        self.assertEqual(config.load_secrets()["OAUTH_CLIENT_SECRET"], "replacement-oauth")

    def setUp(self):
        current = Path.cwd()
        with_dir = tempfile.TemporaryDirectory(dir=current)
        self.addCleanup(with_dir.cleanup)
        self.addCleanup(os.chdir, current)
        os.chdir(with_dir.name)
        Path("webmail-config").mkdir(mode=0o700)

    def test_private_render_prefers_manual_domain_override(self):
        settings = config.merge_settings(config.DEFAULTS, {
            "host": "webmail.example.test",
            "mail_servers": [{"domain": "example.test", "url": "https://explicit.example.test"}],
        })
        provider = {"url": "https://mail.example.test", "domains": ["example.test", "second.test"]}
        self.assertTrue(config.render(settings, provider))
        self.assertFalse(config.render(settings, provider))
        routes = Path("webmail-config/mail-servers.json")
        self.assertEqual(routes.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(routes.read_text()), {
            "example.test": "https://explicit.example.test",
            "second.test": "https://mail.example.test",
        })
        self.assertIn("PUBLIC_URL=https://webmail.example.test\n", Path("webmail.env").read_text())
        self.assertIn("SESSION_FILE=\n", Path("webmail.env").read_text())

    def test_credentials_are_private_stable_and_replaceable(self):
        config.ensure_secrets()
        saved = config.load_secrets()
        config.ensure_secrets()
        self.assertEqual(saved, config.load_secrets())
        self.assertEqual(config.SECRET_FILE.stat().st_mode & 0o777, 0o600)
        config.ensure_secrets("unit-test-placeholder=")
        self.assertEqual(config.load_secrets()["OAUTH_CLIENT_SECRET"], "unit-test-placeholder=")
        self.assertEqual(config.load_secrets()["APP_SECRET"], saved["APP_SECRET"])
        with self.assertRaisesRegex(config.InvalidSetting, "invalid_secret"):
            config.ensure_secrets("first\nsecond")

    def test_provisioning_command_reads_stdin_without_echoing(self):
        config.ensure_secrets()
        saved = config.load_secrets()
        service = Mock()
        output = io.StringIO()
        with patch.dict(sys.modules, {"webmail_ns8": SimpleNamespace(service=service)}), \
                patch("sys.stdin", io.StringIO("unit-test-provisioned-value\n")), \
                redirect_stdout(output), redirect_stderr(output):
            runpy.run_path(str(IMAGEROOT / "bin" / "set-webmail-oauth-secret"))
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(config.load_secrets()["OAUTH_CLIENT_SECRET"], "unit-test-provisioned-value")
        self.assertEqual(config.load_secrets()["APP_SECRET"], saved["APP_SECRET"])
        service.assert_called_once_with("try-restart", "inbuxa-webmail-app.service")
