"""Manajemen folder isolasi build sementara, output aman, batas ukuran file, dan cleanup otomatis."""

from __future__ import annotations

import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import Tuple

logger = logging.getLogger(__name__)


class FileManager:
    """Mengelola folder temp, output, isolasi build, dan pembersihan berkala."""

    def __init__(
        self,
        temp_dir: Path,
        output_dir: Path,
        max_file_size_mb: int = 45,
        retention_hours: int = 72,
    ) -> None:
        self.temp_dir = Path(temp_dir)
        self.output_dir = Path(output_dir)
        self.max_file_size_mb = max_file_size_mb
        self.retention_hours = retention_hours
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def create_isolated_build_dir(self, telegram_id: int, prefix: str = "build") -> Tuple[str, Path]:
        """Membuat direktori build unik dan terisolasi per user dan per job."""
        build_uuid = uuid.uuid4().hex[:12]
        folder = self.temp_dir / f"{prefix}_{telegram_id}_{build_uuid}"
        folder.mkdir(parents=True, exist_ok=False)
        return build_uuid, folder

    def get_user_output_path(self, telegram_id: int, build_uuid: str, safe_filename: str) -> Path:
        """Menghasilkan path output terisolasi per user."""
        user_dir = self.output_dir / str(telegram_id) / build_uuid
        user_dir.mkdir(parents=True, exist_ok=True)
        # Pastikan hanya basename yang dipakai
        clean_name = Path(safe_filename).name
        return user_dir / clean_name

    def check_file_size_limit(self, file_path: Path, max_mb: int | None = None) -> Tuple[bool, int]:
        """Memeriksa apakah file berada dalam batas ukuran Telegram Bot."""
        limit_mb = max_mb if max_mb is not None else self.max_file_size_mb
        size_bytes = file_path.stat().st_size
        return size_bytes <= limit_mb * 1024 * 1024, size_bytes

    def cleanup_directory(self, path: Path) -> None:
        """Menghapus direktori sementara secara aman."""
        try:
            resolved = path.resolve()
            temp_root = self.temp_dir.resolve()
            if temp_root in resolved.parents and resolved.exists():
                shutil.rmtree(resolved, ignore_errors=True)
        except OSError as exc:
            logger.warning("Gagal membersihkan folder %s: %s", path, exc)

    def cleanup_expired_files(self) -> int:
        """Menghapus folder temp lama dan output yang melewati masa retensi."""
        removed = 0
        now = time.time()
        temp_cutoff = now - 3600  # Folder temp > 1 jam
        output_cutoff = now - (self.retention_hours * 3600)

        for entry in self.temp_dir.iterdir():
            if entry.name == ".gitkeep":
                continue
            try:
                if entry.stat().st_mtime < temp_cutoff:
                    if entry.is_dir():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue

        for user_dir in self.output_dir.iterdir():
            if user_dir.name == ".gitkeep" or not user_dir.is_dir():
                continue
            for job_dir in user_dir.iterdir():
                try:
                    if job_dir.stat().st_mtime < output_cutoff:
                        shutil.rmtree(job_dir, ignore_errors=True)
                        removed += 1
                except OSError:
                    continue

        if removed:
            logger.info("Cleanup otomatis menghapus %d item kedaluwarsa.", removed)
        return removed
