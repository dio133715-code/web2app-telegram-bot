"""Builder project iOS (Swift + WKWebView + XcodeGen) untuk Mode A (Remote) & Mode B (Local ZIP)."""

from __future__ import annotations

import logging
import shutil
import xml.sax.saxutils as saxutils
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from services.icon_generator import generate_ios_icons

logger = logging.getLogger(__name__)


@dataclass
class IOSBuildRequest:
    telegram_id: int
    build_uuid: str
    website_url: str
    app_name: str
    bundle_identifier: str
    output_filename: str
    splash_color: str = "#0F172A"
    orientation: str = "portrait"  # portrait | landscape | auto
    js_enabled: bool = True
    pull_to_refresh: bool = True
    logo_path: Optional[Path] = None


@dataclass
class IOSProjectResult:
    success: bool
    project_dir: Optional[Path] = None
    zip_path: Optional[Path] = None
    file_size_bytes: int = 0
    error_message: str = ""


class IOSBuilder:
    """Menyiapkan source project iOS lengkap dengan WKWebView dan XcodeGen spec."""

    def __init__(self, template_dir: Path) -> None:
        self.template_dir = Path(template_dir)

    @staticmethod
    def _escape_swift(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

    @staticmethod
    def _escape_xml(value: str) -> str:
        return saxutils.escape(value)

    @staticmethod
    def _ios_orientations_xml(orientation: str) -> str:
        if orientation == "landscape":
            values = [
                "UIInterfaceOrientationLandscapeLeft",
                "UIInterfaceOrientationLandscapeRight",
            ]
        elif orientation == "auto":
            values = [
                "UIInterfaceOrientationPortrait",
                "UIInterfaceOrientationLandscapeLeft",
                "UIInterfaceOrientationLandscapeRight",
            ]
        else:
            values = ["UIInterfaceOrientationPortrait"]
        return "\n".join(f"        <string>{v}</string>" for v in values)

    def prepare_project(self, work_dir: Path, req: IOSBuildRequest) -> Path:
        """Menyalin template iOS dan menyuntikkan konfigurasi aplikasi serta ikon."""
        project_dir = work_dir / "ios_project"
        if project_dir.exists():
            shutil.rmtree(project_dir)
        shutil.copytree(self.template_dir, project_dir)

        # 1. Inject AppConfig.swift
        app_config_path = project_dir / "Sources" / "AppConfig.swift"
        swift_text = app_config_path.read_text(encoding="utf-8")
        swift_replacements = {
            "__WEBSITE_URL__": self._escape_swift(req.website_url),
            "__APP_NAME__": self._escape_swift(req.app_name),
            "__BUNDLE_IDENTIFIER__": self._escape_swift(req.bundle_identifier),
            "__SPLASH_COLOR__": self._escape_swift(req.splash_color),
            "__ORIENTATION__": self._escape_swift(req.orientation),
            "__JS_ENABLED__": "true" if req.js_enabled else "false",
            "__PULL_TO_REFRESH__": "true" if req.pull_to_refresh else "false",
        }
        for token, val in swift_replacements.items():
            swift_text = swift_text.replace(token, val)
        app_config_path.write_text(swift_text, encoding="utf-8")

        # 2. Inject project.yml (XcodeGen)
        project_yml = project_dir / "project.yml"
        yml_text = project_yml.read_text(encoding="utf-8")
        yml_text = yml_text.replace("__APP_NAME__", req.app_name.replace('"', ""))
        yml_text = yml_text.replace("__BUNDLE_IDENTIFIER__", req.bundle_identifier)
        project_yml.write_text(yml_text, encoding="utf-8")

        # 3. Inject Info.plist
        info_plist = project_dir / "Info.plist"
        plist_text = info_plist.read_text(encoding="utf-8")
        plist_text = plist_text.replace("__APP_NAME__", self._escape_xml(req.app_name))
        plist_text = plist_text.replace(
            "__BUNDLE_IDENTIFIER__", self._escape_xml(req.bundle_identifier)
        )
        plist_text = plist_text.replace(
            "__ORIENTATIONS_XML__", self._ios_orientations_xml(req.orientation)
        )
        info_plist.write_text(plist_text, encoding="utf-8")

        # 4. Generate AppIcon.appiconset (tanpa alpha channel)
        appicon_dir = project_dir / "Assets.xcassets" / "AppIcon.appiconset"
        generate_ios_icons(
            source_path=req.logo_path,
            appiconset_dir=appicon_dir,
            app_name=req.app_name,
            bg_hex=req.splash_color,
        )

        return project_dir

    def export_source_zip(
        self,
        work_dir: Path,
        output_zip_path: Path,
        req: IOSBuildRequest,
    ) -> IOSProjectResult:
        """Mode B: Menghasilkan arsip ZIP berisi source project iOS yang siap di-build di macOS/Xcode."""
        try:
            project_dir = self.prepare_project(work_dir, req)
            output_zip_path.parent.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(output_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for file_path in sorted(project_dir.rglob("*")):
                    if file_path.is_file():
                        arcname = file_path.relative_to(project_dir)
                        zf.write(file_path, arcname=str(arcname))

            return IOSProjectResult(
                success=True,
                project_dir=project_dir,
                zip_path=output_zip_path,
                file_size_bytes=output_zip_path.stat().st_size,
            )
        except Exception as exc:
            logger.exception("Gagal mengekspor source project iOS: %s", exc)
            return IOSProjectResult(
                success=False,
                error_message="Gagal membuat source project iOS.",
            )
