"""Konfigurasi terpusat untuk Web2App Telegram Bot."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Set

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _parse_int(env_key: str, default: int, min_val: int = 1) -> int:
    raw = os.getenv(env_key, str(default)).strip()
    try:
        value = int(raw)
        return max(min_val, value)
    except ValueError:
        return default


def _parse_bool(env_key: str, default: bool) -> bool:
    raw = os.getenv(env_key, str(default)).strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _parse_admin_ids(raw: str) -> Set[int]:
    ids: Set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


@dataclass
class Settings:
    """Konfigurasi runtime aplikasi yang dibaca dari environment (.env)."""

    base_dir: Path = BASE_DIR
    telegram_bot_token: str = field(
        default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    )
    admin_ids: Set[int] = field(
        default_factory=lambda: _parse_admin_ids(os.getenv("ADMIN_IDS", ""))
    )

    # Toolchain paths
    android_home: str = field(
        default_factory=lambda: os.getenv("ANDROID_HOME", "").strip()
        or os.getenv("ANDROID_SDK_ROOT", "").strip()
    )
    java_home: str = field(default_factory=lambda: os.getenv("JAVA_HOME", "").strip())

    # Remote iOS build (GitHub Actions)
    github_token: str = field(
        default_factory=lambda: os.getenv("GITHUB_TOKEN", "").strip()
    )
    github_repository: str = field(
        default_factory=lambda: os.getenv("GITHUB_REPOSITORY", "").strip()
    )
    github_workflow_file: str = field(
        default_factory=lambda: os.getenv("GITHUB_WORKFLOW_FILE", "ios-build.yml").strip()
    )
    github_ref: str = field(
        default_factory=lambda: os.getenv("GITHUB_REF", "main").strip()
    )
    ios_build_mode: str = field(
        default_factory=lambda: os.getenv("IOS_BUILD_MODE", "remote").strip().lower()
    )

    # Limits & timeouts
    build_timeout: int = field(
        default_factory=lambda: _parse_int("BUILD_TIMEOUT", 1800, 60)
    )
    max_file_size_mb: int = field(
        default_factory=lambda: _parse_int("MAX_FILE_SIZE_MB", 45, 5)
    )
    max_concurrent_builds: int = field(
        default_factory=lambda: _parse_int("MAX_CONCURRENT_BUILDS", 2, 1)
    )
    max_user_concurrent_builds: int = field(
        default_factory=lambda: _parse_int("MAX_USER_CONCURRENT_BUILDS", 1, 1)
    )
    rate_limit_max_requests: int = field(
        default_factory=lambda: _parse_int("RATE_LIMIT_MAX_REQUESTS", 5, 1)
    )
    rate_limit_window_seconds: int = field(
        default_factory=lambda: _parse_int("RATE_LIMIT_WINDOW_SECONDS", 3600, 60)
    )
    file_retention_hours: int = field(
        default_factory=lambda: _parse_int("FILE_RETENTION_HOURS", 72, 1)
    )

    # Android signing & build defaults
    keystore_password: str = field(
        default_factory=lambda: os.getenv("KEYSTORE_PASSWORD", "").strip()
    )
    key_alias: str = field(
        default_factory=lambda: os.getenv("KEY_ALIAS", "web2app_release").strip()
    )
    key_password: str = field(
        default_factory=lambda: os.getenv("KEY_PASSWORD", "").strip()
    )
    android_default_build_type: str = field(
        default_factory=lambda: os.getenv("ANDROID_DEFAULT_BUILD_TYPE", "release").strip().lower()
    )
    android_universal_apk: bool = field(
        default_factory=lambda: _parse_bool("ANDROID_UNIVERSAL_APK", True)
    )

    log_level: str = field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").strip().upper()
    )

    @property
    def db_path(self) -> Path:
        return self.base_dir / "web2app.db"

    @property
    def temp_dir(self) -> Path:
        return self.base_dir / "temp"

    @property
    def output_dir(self) -> Path:
        return self.base_dir / "output"

    @property
    def logs_dir(self) -> Path:
        return self.base_dir / "logs"

    @property
    def keystores_dir(self) -> Path:
        return self.base_dir / "keystores"

    @property
    def android_template_dir(self) -> Path:
        return self.base_dir / "templates" / "android"

    @property
    def ios_template_dir(self) -> Path:
        return self.base_dir / "templates" / "ios"

    @property
    def is_remote_ios_configured(self) -> bool:
        return bool(
            self.ios_build_mode == "remote"
            and self.github_token
            and self.github_repository
            and "/" in self.github_repository
        )

    def ensure_directories(self) -> None:
        for directory in (
            self.temp_dir,
            self.output_dir,
            self.logs_dir,
            self.keystores_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def get_sensitive_values(self) -> list[str]:
        """Mengembalikan daftar nilai rahasia untuk masking log."""
        secrets = [
            self.telegram_bot_token,
            self.github_token,
            self.keystore_password,
            self.key_password,
        ]
        return [s for s in secrets if s and len(s) >= 4]


class SecretMaskingFilter(logging.Filter):
    """Filter logging untuk menyamarkan token dan password sebelum ditulis ke log."""

    PATTERNS = [
        re.compile(r"(ghp_[A-Za-z0-9_]{10,})"),
        re.compile(r"(github_pat_[A-Za-z0-9_]{10,})"),
        re.compile(r"(\d{8,12}:[A-Za-z0-9_-]{30,})"),
        re.compile(r"(?i)(password|token|secret|keypass|storepass)\s*[:=]\s*([^\s,'\"]+)"),
    ]

    def __init__(self, secrets: list[str] | None = None) -> None:
        super().__init__()
        self._secrets = secrets or []

    def mask(self, text: str) -> str:
        masked = text
        for secret in self._secrets:
            if secret in masked:
                masked = masked.replace(secret, "***REDACTED***")
        for pattern in self.PATTERNS:
            if pattern.groups == 2:
                masked = pattern.sub(r"\1=***REDACTED***", masked)
            else:
                masked = pattern.sub("***REDACTED***", masked)
        return masked

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.mask(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.mask(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: self.mask(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def setup_logging(settings: Settings) -> logging.Logger:
    """Mengonfigurasi logging ke console dan file berotasi dengan masking secret."""
    settings.ensure_directories()
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, settings.log_level, logging.INFO))

    if root_logger.handlers:
        root_logger.handlers.clear()

    secret_filter = SecretMaskingFilter(settings.get_sensitive_values())
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(secret_filter)

    file_handler = RotatingFileHandler(
        settings.logs_dir / "web2app_bot.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(secret_filter)

    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Kurangi noise dari library eksternal
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)

    return logging.getLogger("web2app")


settings = Settings()
