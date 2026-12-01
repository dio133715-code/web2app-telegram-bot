"""Manajemen signing key persisten untuk APK release Android secara aman."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class KeystoreConfig:
    keystore_path: Path
    store_password: str
    key_alias: str
    key_password: str


class APKSigner:
    """Mengelola keystore persisten per package name agar update aplikasi tetap kompatibel."""

    def __init__(
        self,
        keystores_dir: Path,
        java_home: str = "",
        android_home: str = "",
        default_store_password: str = "",
        default_key_alias: str = "web2app_release",
        default_key_password: str = "",
    ) -> None:
        self.keystores_dir = Path(keystores_dir)
        self.keystores_dir.mkdir(parents=True, exist_ok=True)
        self.java_home = java_home
        self.android_home = android_home
        self.default_store_password = default_store_password
        self.default_key_alias = default_key_alias or "web2app_release"
        self.default_key_password = default_key_password

    def _find_keytool(self) -> str:
        if self.java_home:
            for name in ("keytool.exe", "keytool"):
                candidate = Path(self.java_home) / "bin" / name
                if candidate.exists():
                    return str(candidate)
        found = shutil.which("keytool")
        if found:
            return found
        raise RuntimeError(
            "keytool tidak ditemukan. Pastikan Java JDK 17 terpasang dan JAVA_HOME dikonfigurasi."
        )

    def _find_apksigner(self) -> Optional[str]:
        if self.android_home:
            bt_root = Path(self.android_home) / "build-tools"
            if bt_root.exists():
                versions = sorted(bt_root.iterdir(), reverse=True)
                for ver_dir in versions:
                    for name in ("apksigner.bat", "apksigner"):
                        candidate = ver_dir / name
                        if candidate.exists():
                            return str(candidate)
        return shutil.which("apksigner")

    def _keystore_id(self, telegram_id: int, package_name: str) -> str:
        raw = f"{telegram_id}:{package_name.lower()}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    async def get_or_create_keystore(
        self,
        telegram_id: int,
        package_name: str,
        app_name: str,
    ) -> KeystoreConfig:
        """Mengembalikan keystore persisten untuk pasangan (user, package_name) atau membuatnya sekali."""
        ks_id = self._keystore_id(telegram_id, package_name)
        ks_dir = self.keystores_dir / ks_id
        ks_dir.mkdir(parents=True, exist_ok=True)

        ks_path = ks_dir / "release.jks"
        meta_path = ks_dir / "meta.json"

        # Jika keystore sudah ada, gunakan ulang agar APK baru bisa menimpa versi lama (update)
        if ks_path.exists() and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return KeystoreConfig(
                keystore_path=ks_path,
                store_password=meta["store_password"],
                key_alias=meta["key_alias"],
                key_password=meta["key_password"],
            )

        store_pass = self.default_store_password or secrets.token_urlsafe(18)
        key_pass = self.default_key_password or store_pass
        alias = self.default_key_alias

        safe_cn = "".join(ch for ch in app_name if ch.isalnum() or ch in " -")[:40] or "Web2App"
        dname = f"CN={safe_cn}, OU=Mobile, O=Web2App, L=Jakarta, S=ID, C=ID"

        keytool = self._find_keytool()
        cmd = [
            keytool,
            "-genkeypair",
            "-v",
            "-storetype", "PKCS12",
            "-keystore", str(ks_path),
            "-alias", alias,
            "-keyalg", "RSA",
            "-keysize", "2048",
            "-validity", "10000",
            "-storepass", store_pass,
            "-keypass", key_pass,
            "-dname", dname,
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
        if proc.returncode != 0:
            err_msg = stderr.decode("utf-8", errors="replace")
            logger.error("Gagal membuat keystore: %s", err_msg)
            raise RuntimeError("Gagal membuat signing key APK release.")

        meta_path.write_text(
            json.dumps(
                {
                    "telegram_id": telegram_id,
                    "package_name": package_name,
                    "key_alias": alias,
                    "store_password": store_pass,
                    "key_password": key_pass,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        try:
            os.chmod(meta_path, 0o600)
            os.chmod(ks_path, 0o600)
        except OSError:
            pass

        logger.info("Keystore persisten dibuat untuk package %s (id=%s)", package_name, ks_id)
        return KeystoreConfig(
            keystore_path=ks_path,
            store_password=store_pass,
            key_alias=alias,
            key_password=key_pass,
        )

    async def verify_apk_signature(self, apk_path: Path) -> bool:
        """Memverifikasi tanda tangan APK menggunakan apksigner jika tersedia."""
        apksigner = self._find_apksigner()
        if not apksigner:
            logger.warning("apksigner tidak ditemukan; verifikasi signature dilewati.")
            return True

        proc = await asyncio.create_subprocess_exec(
            apksigner,
            "verify",
            "--print-certs",
            str(apk_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=60)
        return proc.returncode == 0
