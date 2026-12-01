"""Lapisan database SQLite untuk pengguna, riwayat build, pengaturan, dan konfigurasi admin."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    last_name TEXT,
    is_banned INTEGER NOT NULL DEFAULT 0,
    default_splash_color TEXT NOT NULL DEFAULT '#0F172A',
    default_orientation TEXT NOT NULL DEFAULT 'portrait',
    default_js_enabled INTEGER NOT NULL DEFAULT 1,
    default_pull_to_refresh INTEGER NOT NULL DEFAULT 1,
    default_build_type TEXT NOT NULL DEFAULT 'release',
    created_at TEXT NOT NULL,
    last_active_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS builds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    build_uuid TEXT NOT NULL UNIQUE,
    telegram_id INTEGER NOT NULL,
    website_url TEXT NOT NULL,
    app_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    package_name TEXT,
    bundle_identifier TEXT,
    output_filename TEXT NOT NULL,
    output_filepath TEXT,
    splash_color TEXT NOT NULL DEFAULT '#0F172A',
    orientation TEXT NOT NULL DEFAULT 'portrait',
    build_type TEXT NOT NULL DEFAULT 'release',
    status TEXT NOT NULL DEFAULT 'queued',
    file_size_bytes INTEGER DEFAULT 0,
    error_message TEXT,
    admin_log TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rate_limits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL,
    requested_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_builds_telegram_id ON builds(telegram_id);
CREATE INDEX IF NOT EXISTS idx_builds_status ON builds(status);
CREATE INDEX IF NOT EXISTS idx_builds_platform ON builds(platform);
CREATE INDEX IF NOT EXISTS idx_rate_limits_user_time ON rate_limits(telegram_id, requested_at);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Database:
    """Manajer SQLite thread-safe untuk Web2App Telegram Bot."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.executescript(SCHEMA_SQL)
                conn.commit()

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def upsert_user(
        self,
        telegram_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO users (telegram_id, username, first_name, last_name, created_at, last_active_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(telegram_id) DO UPDATE SET
                        username = excluded.username,
                        first_name = excluded.first_name,
                        last_name = excluded.last_name,
                        last_active_at = excluded.last_active_at
                    """,
                    (telegram_id, username, first_name, last_name, now, now),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
                ).fetchone()
                return dict(row)

    def get_user(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
                ).fetchone()
                return dict(row) if row else None

    def update_user_preferences(self, telegram_id: int, **kwargs: Any) -> None:
        allowed = {
            "default_splash_color",
            "default_orientation",
            "default_js_enabled",
            "default_pull_to_refresh",
            "default_build_type",
        }
        fields = {k: v for k, v in kwargs.items() if k in allowed}
        if not fields:
            return
        set_clause = ", ".join(f"{col} = ?" for col in fields)
        values = list(fields.values()) + [telegram_id]
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    f"UPDATE users SET {set_clause} WHERE telegram_id = ?",
                    values,
                )
                conn.commit()

    def list_users(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM users ORDER BY last_active_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
                return [dict(r) for r in rows]

    def get_all_user_ids(self) -> List[int]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT telegram_id FROM users WHERE is_banned = 0"
                ).fetchall()
                return [int(r["telegram_id"]) for r in rows]

    # ------------------------------------------------------------------
    # Builds
    # ------------------------------------------------------------------
    def create_build(
        self,
        build_uuid: str,
        telegram_id: int,
        website_url: str,
        app_name: str,
        platform: str,
        output_filename: str,
        package_name: Optional[str] = None,
        bundle_identifier: Optional[str] = None,
        splash_color: str = "#0F172A",
        orientation: str = "portrait",
        build_type: str = "release",
    ) -> int:
        now = _utc_now()
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO builds (
                        build_uuid, telegram_id, website_url, app_name, platform,
                        package_name, bundle_identifier, output_filename,
                        splash_color, orientation, build_type, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?)
                    """,
                    (
                        build_uuid,
                        telegram_id,
                        website_url,
                        app_name,
                        platform,
                        package_name,
                        bundle_identifier,
                        output_filename,
                        splash_color,
                        orientation,
                        build_type,
                        now,
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)

    def update_build_status(
        self,
        build_id: int,
        status: str,
        output_filepath: Optional[str] = None,
        file_size_bytes: Optional[int] = None,
        error_message: Optional[str] = None,
        admin_log: Optional[str] = None,
    ) -> None:
        completed_at = _utc_now() if status in {"success", "failed", "source_exported"} else None
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE builds
                    SET status = ?,
                        output_filepath = COALESCE(?, output_filepath),
                        file_size_bytes = COALESCE(?, file_size_bytes),
                        error_message = COALESCE(?, error_message),
                        admin_log = COALESCE(?, admin_log),
                        completed_at = COALESCE(?, completed_at)
                    WHERE id = ?
                    """,
                    (
                        status,
                        output_filepath,
                        file_size_bytes,
                        error_message,
                        admin_log,
                        completed_at,
                        build_id,
                    ),
                )
                conn.commit()

    def get_build(self, build_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM builds WHERE id = ?", (build_id,)
                ).fetchone()
                return dict(row) if row else None

    def get_user_builds(
        self, telegram_id: int, limit: int = 10, offset: int = 0
    ) -> List[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM builds
                    WHERE telegram_id = ?
                    ORDER BY id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (telegram_id, limit, offset),
                ).fetchall()
                return [dict(r) for r in rows]

    def get_recent_failed_builds(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM builds
                    WHERE status = 'failed'
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
                return [dict(r) for r in rows]

    def get_statistics(self) -> Dict[str, int]:
        with self._lock:
            with self._connect() as conn:
                total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                total_builds = conn.execute("SELECT COUNT(*) FROM builds").fetchone()[0]
                apk_builds = conn.execute(
                    "SELECT COUNT(*) FROM builds WHERE platform IN ('android', 'apk')"
                ).fetchone()[0]
                ipa_builds = conn.execute(
                    "SELECT COUNT(*) FROM builds WHERE platform IN ('ios', 'ipa')"
                ).fetchone()[0]
                success_builds = conn.execute(
                    "SELECT COUNT(*) FROM builds WHERE status IN ('success', 'source_exported')"
                ).fetchone()[0]
                failed_builds = conn.execute(
                    "SELECT COUNT(*) FROM builds WHERE status = 'failed'"
                ).fetchone()[0]
                return {
                    "total_users": int(total_users),
                    "total_builds": int(total_builds),
                    "apk_builds": int(apk_builds),
                    "ipa_builds": int(ipa_builds),
                    "success_builds": int(success_builds),
                    "failed_builds": int(failed_builds),
                }

    # ------------------------------------------------------------------
    # Dynamic App Settings (Admin Panel)
    # ------------------------------------------------------------------
    def set_setting(self, key: str, value: Any) -> None:
        now = _utc_now()
        serialized = json.dumps(value)
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = excluded.updated_at
                    """,
                    (key, serialized, now),
                )
                conn.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT value FROM app_settings WHERE key = ?", (key,)
                ).fetchone()
                if not row:
                    return default
                try:
                    return json.loads(row["value"])
                except json.JSONDecodeError:
                    return default

    # ------------------------------------------------------------------
    # Rate Limiting
    # ------------------------------------------------------------------
    def record_rate_limit_hit(self, telegram_id: int, timestamp: int) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO rate_limits (telegram_id, requested_at) VALUES (?, ?)",
                    (telegram_id, timestamp),
                )
                conn.commit()

    def count_recent_requests(self, telegram_id: int, since_timestamp: int) -> int:
        with self._lock:
            with self._connect() as conn:
                # Bersihkan catatan lama sekaligus hitung
                conn.execute(
                    "DELETE FROM rate_limits WHERE requested_at < ?",
                    (since_timestamp,),
                )
                count = conn.execute(
                    "SELECT COUNT(*) FROM rate_limits WHERE telegram_id = ? AND requested_at >= ?",
                    (telegram_id, since_timestamp),
                ).fetchone()[0]
                conn.commit()
                return int(count)
