"""Builder APK Android lokal menggunakan Gradle Command Line tanpa Android Studio."""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import shutil
import xml.sax.saxutils as saxutils
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Optional

from services.apk_signer import APKSigner
from services.icon_generator import generate_android_icons

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str], Awaitable[None]]


@dataclass
class AndroidBuildRequest:
    telegram_id: int
    build_uuid: str
    website_url: str
    app_name: str
    package_name: str
    output_filename: str
    splash_color: str = "#0F172A"
    orientation: str = "portrait"  # portrait | landscape | auto
    js_enabled: bool = True
    pull_to_refresh: bool = True
    build_type: str = "release"  # release | debug
    universal_apk: bool = True
    logo_path: Optional[Path] = None


@dataclass
class AndroidBuildResult:
    success: bool
    apk_path: Optional[Path] = None
    file_size_bytes: int = 0
    error_message: str = ""
    build_log: str = ""


class AndroidBuilder:
    """Menyiapkan project Android Kotlin WebView dan menjalankan build Gradle CLI."""

    def __init__(
        self,
        template_dir: Path,
        signer: APKSigner,
        android_home: str = "",
        java_home: str = "",
        build_timeout: int = 1800,
    ) -> None:
        self.template_dir = Path(template_dir)
        self.signer = signer
        self.android_home = android_home or os.getenv("ANDROID_HOME", "")
        self.java_home = java_home or os.getenv("JAVA_HOME", "")
        self.build_timeout = build_timeout

    @staticmethod
    def _escape_xml(value: str) -> str:
        escaped = saxutils.escape(value, {'"': "&quot;", "'": "\\'"})
        return escaped

    @staticmethod
    def _escape_gradle_string(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    @staticmethod
    def _android_orientation_attr(orientation: str) -> str:
        mapping = {
            "portrait": "portrait",
            "landscape": "sensorLandscape",
            "auto": "fullSensor",
        }
        return mapping.get(orientation, "portrait")

    def prepare_project(self, work_dir: Path, req: AndroidBuildRequest) -> Path:
        """Menyalin template Android dan menyuntikkan seluruh konfigurasi aplikasi."""
        project_dir = work_dir / "android_project"
        if project_dir.exists():
            shutil.rmtree(project_dir)
        shutil.copytree(self.template_dir, project_dir)

        # 1. Buat local.properties jika ANDROID_HOME tersedia
        if self.android_home:
            sdk_escaped = self.android_home.replace("\\", "\\\\").replace(":", "\\:")
            (project_dir / "local.properties").write_text(
                f"sdk.dir={sdk_escaped}\n", encoding="utf-8"
            )

        # 2. Update app/build.gradle.kts
        app_gradle = project_dir / "app" / "build.gradle.kts"
        gradle_text = app_gradle.read_text(encoding="utf-8")
        replacements = {
            "__PACKAGE_NAME__": self._escape_gradle_string(req.package_name),
            "__WEBSITE_URL__": self._escape_gradle_string(req.website_url),
            "__APP_NAME__": self._escape_gradle_string(req.app_name),
            "__SPLASH_COLOR__": self._escape_gradle_string(req.splash_color),
            "__JS_ENABLED__": "true" if req.js_enabled else "false",
            "__PULL_TO_REFRESH__": "true" if req.pull_to_refresh else "false",
            "__UNIVERSAL_APK__": "true" if req.universal_apk else "false",
        }
        for token, val in replacements.items():
            gradle_text = gradle_text.replace(token, val)
        app_gradle.write_text(gradle_text, encoding="utf-8")

        # 3. Update strings.xml & colors.xml
        res_dir = project_dir / "app" / "src" / "main" / "res"
        strings_xml = res_dir / "values" / "strings.xml"
        strings_text = strings_xml.read_text(encoding="utf-8")
        strings_text = strings_text.replace("__APP_NAME__", self._escape_xml(req.app_name))
        strings_xml.write_text(strings_text, encoding="utf-8")

        colors_xml = res_dir / "values" / "colors.xml"
        colors_text = colors_xml.read_text(encoding="utf-8")
        colors_text = colors_text.replace("__SPLASH_COLOR__", req.splash_color)
        colors_xml.write_text(colors_text, encoding="utf-8")

        # 4. Update AndroidManifest.xml (orientasi & authority)
        manifest_path = project_dir / "app" / "src" / "main" / "AndroidManifest.xml"
        manifest_text = manifest_path.read_text(encoding="utf-8")
        manifest_text = manifest_text.replace(
            "__SCREEN_ORIENTATION__", self._android_orientation_attr(req.orientation)
        )
        manifest_path.write_text(manifest_text, encoding="utf-8")

        # 5. Generate launcher icons & adaptive icons
        generate_android_icons(
            source_path=req.logo_path,
            res_dir=res_dir,
            app_name=req.app_name,
            bg_hex=req.splash_color,
        )

        return project_dir

    def _resolve_gradle_executable(self, project_dir: Path) -> list[str]:
        is_windows = platform.system().lower() == "windows"
        wrapper_name = "gradlew.bat" if is_windows else "gradlew"
        wrapper_path = project_dir / wrapper_name
        wrapper_jar = project_dir / "gradle" / "wrapper" / "gradle-wrapper.jar"

        # Gunakan gradlew jika wrapper jar tersedia; jika tidak, fallback ke gradle di PATH
        if wrapper_path.exists() and wrapper_jar.exists():
            if not is_windows:
                os.chmod(wrapper_path, 0o755)
            return [str(wrapper_path)]

        system_gradle = shutil.which("gradle.bat" if is_windows else "gradle")
        if system_gradle:
            return [system_gradle]

        if wrapper_path.exists():
            return [str(wrapper_path)]

        raise RuntimeError(
            "Gradle tidak ditemukan. Jalankan setup.bat untuk menginstal Gradle dan Android SDK."
        )

    @staticmethod
    def verify_apk_file(apk_path: Path) -> bool:
        """Memverifikasi integritas file APK (ZIP valid dengan AndroidManifest.xml & classes.dex)."""
        if not apk_path.exists() or apk_path.stat().st_size < 10_000:
            return False
        try:
            with zipfile.ZipFile(apk_path, "r") as zf:
                names = set(zf.namelist())
                if "AndroidManifest.xml" not in names:
                    return False
                if not any(name.endswith(".dex") for name in names):
                    return False
                return zf.testzip() is None
        except zipfile.BadZipFile:
            return False

    async def build_apk(
        self,
        work_dir: Path,
        output_path: Path,
        req: AndroidBuildRequest,
        on_progress: Optional[ProgressCallback] = None,
    ) -> AndroidBuildResult:
        """Menjalankan seluruh pipeline build APK Android secara otomatis."""
        async def notify(msg: str) -> None:
            if on_progress:
                await on_progress(msg)

        try:
            if not self.android_home or not Path(self.android_home).exists():
                return AndroidBuildResult(
                    success=False,
                    error_message=(
                        "Android SDK belum terkonfigurasi di server lokal. "
                        "Jalankan setup.bat atau periksa ANDROID_HOME di .env."
                    ),
                )

            await notify("📱 Membuat konfigurasi Android...")
            project_dir = await asyncio.to_thread(self.prepare_project, work_dir, req)

            gradle_cmd = self._resolve_gradle_executable(project_dir)
            is_release = req.build_type == "release"
            task = "assembleRelease" if is_release else "assembleDebug"

            env = os.environ.copy()
            env["ANDROID_HOME"] = self.android_home
            env["ANDROID_SDK_ROOT"] = self.android_home
            if self.java_home:
                env["JAVA_HOME"] = self.java_home
                env["PATH"] = f"{Path(self.java_home) / 'bin'}{os.pathsep}{env.get('PATH', '')}"

            if is_release:
                await notify("🔐 Menyiapkan signing key release...")
                ks = await self.signer.get_or_create_keystore(
                    telegram_id=req.telegram_id,
                    package_name=req.package_name,
                    app_name=req.app_name,
                )
                env["WEB2APP_STORE_FILE"] = str(ks.keystore_path.resolve())
                env["WEB2APP_STORE_PASSWORD"] = ks.store_password
                env["WEB2APP_KEY_ALIAS"] = ks.key_alias
                env["WEB2APP_KEY_PASSWORD"] = ks.key_password

            await notify("🔨 Menjalankan build Gradle Android...")
            full_cmd = [
                *gradle_cmd,
                task,
                "--no-daemon",
                "--stacktrace",
            ]

            proc = await asyncio.create_subprocess_exec(
                *full_cmd,
                cwd=str(project_dir),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=self.build_timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                return AndroidBuildResult(
                    success=False,
                    error_message=(
                        f"Proses build APK melebihi batas waktu ({self.build_timeout // 60} menit)."
                    ),
                )

            build_log = (
                stdout.decode("utf-8", errors="replace")
                + "\n"
                + stderr.decode("utf-8", errors="replace")
            )

            if proc.returncode != 0:
                logger.error("Gradle build gagal (exit=%d)", proc.returncode)
                return AndroidBuildResult(
                    success=False,
                    error_message=(
                        "Build Android Gradle gagal. Periksa log admin atau jalankan "
                        "check_environment.bat untuk memastikan Android SDK & JDK siap."
                    ),
                    build_log=build_log[-8000:],
                )

            await notify("📦 Memverifikasi file APK...")
            variant = "release" if is_release else "debug"
            apk_dir = project_dir / "app" / "build" / "outputs" / "apk" / variant
            candidates = sorted(apk_dir.glob("*.apk"))
            if not candidates:
                return AndroidBuildResult(
                    success=False,
                    error_message="Build selesai tetapi file APK tidak ditemukan di direktori output.",
                    build_log=build_log[-8000:],
                )

            built_apk = candidates[0]
            if not self.verify_apk_file(built_apk):
                return AndroidBuildResult(
                    success=False,
                    error_message="File APK hasil build gagal melewati verifikasi integritas.",
                    build_log=build_log[-8000:],
                )

            if is_release:
                sig_ok = await self.signer.verify_apk_signature(built_apk)
                if not sig_ok:
                    return AndroidBuildResult(
                        success=False,
                        error_message="Verifikasi tanda tangan digital APK release gagal.",
                        build_log=build_log[-8000:],
                    )

            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(built_apk, output_path)
            size_bytes = output_path.stat().st_size

            return AndroidBuildResult(
                success=True,
                apk_path=output_path,
                file_size_bytes=size_bytes,
                build_log=build_log[-4000:],
            )

        except Exception as exc:
            logger.exception("Kesalahan tak terduga saat build Android: %s", exc)
            return AndroidBuildResult(
                success=False,
                error_message="Terjadi kesalahan internal saat menyiapkan build Android.",
                build_log=str(exc),
            )
