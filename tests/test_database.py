"""Unit test untuk operasi database SQLite (users, builds, statistics, settings, rate limits)."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from database import Database


class TestDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_user_upsert_and_preferences(self) -> None:
        user = self.db.upsert_user(1001, "budi", "Budi", "Santoso")
        self.assertEqual(user["telegram_id"], 1001)
        self.assertEqual(user["default_orientation"], "portrait")

        self.db.update_user_preferences(1001, default_orientation="landscape", default_js_enabled=0)
        updated = self.db.get_user(1001)
        self.assertEqual(updated["default_orientation"], "landscape")
        self.assertEqual(updated["default_js_enabled"], 0)

    def test_build_lifecycle_and_statistics(self) -> None:
        self.db.upsert_user(2001, "ani", "Ani", None)
        b1 = self.db.create_build(
            build_uuid="uuid1",
            telegram_id=2001,
            website_url="https://example.com",
            app_name="My Site",
            platform="android",
            package_name="com.mysite.app",
            output_filename="MySite.apk",
        )
        self.db.update_build_status(b1, "success", output_filepath="/tmp/MySite.apk", file_size_bytes=5_000_000)

        b2 = self.db.create_build(
            build_uuid="uuid2",
            telegram_id=2001,
            website_url="https://example.org",
            app_name="iOS App",
            platform="ios",
            bundle_identifier="com.ios.app",
            output_filename="iOSApp.ipa",
        )
        self.db.update_build_status(b2, "failed", error_message="Timeout", admin_log="detail log")

        history = self.db.get_user_builds(2001)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["id"], b2)

        stats = self.db.get_statistics()
        self.assertEqual(stats["total_users"], 1)
        self.assertEqual(stats["apk_builds"], 1)
        self.assertEqual(stats["ipa_builds"], 1)
        self.assertEqual(stats["success_builds"], 1)
        self.assertEqual(stats["failed_builds"], 1)

    def test_app_settings_and_rate_limits(self) -> None:
        self.db.set_setting("maintenance_mode", True)
        self.assertTrue(self.db.get_setting("maintenance_mode"))
        self.assertEqual(self.db.get_setting("missing_key", 42), 42)

        now = int(time.time())
        self.db.record_rate_limit_hit(3001, now - 10)
        self.db.record_rate_limit_hit(3001, now - 5)
        self.assertEqual(self.db.count_recent_requests(3001, now - 60), 2)


if __name__ == "__main__":
    unittest.main()
