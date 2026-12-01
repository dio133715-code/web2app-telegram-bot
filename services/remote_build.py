"""Layanan remote iOS build melalui GitHub Actions macOS runner secara aman."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable, Optional

import httpx
from PIL import Image, ImageOps

from services.ios_builder import IOSBuildRequest

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str], Awaitable[None]]


@dataclass
class RemoteIOSBuildResult:
    success: bool
    ipa_path: Optional[Path] = None
    file_size_bytes: int = 0
    is_signed: bool = False
    signing_type: str = "unsigned"
    run_url: str = ""
    error_message: str = ""


def _encode_icon_for_dispatch(icon_png_path: Optional[Path], max_raw_bytes: int = 40_000) -> str:
    """Mengubah logo menjadi base64 dengan kompresi otomatis agar selalu muat di input GitHub Actions."""
    if not icon_png_path or not icon_png_path.exists():
        return ""

    raw_bytes = icon_png_path.read_bytes()
    if len(raw_bytes) <= max_raw_bytes:
        return base64.b64encode(raw_bytes).decode("ascii")

    try:
        with Image.open(icon_png_path) as img:
            img = ImageOps.exif_transpose(img).convert("RGBA")
            for dim in (256, 192, 128):
                resized = img.copy()
                resized.thumbnail((dim, dim), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                resized.save(buf, format="PNG", optimize=True)
                data = buf.getvalue()
                if len(data) <= max_raw_bytes:
                    return base64.b64encode(data).decode("ascii")

            # Fallback terakhir: JPEG kualitas 85 agar pasti muat di batas 64KB payload GitHub
            rgb = img.convert("RGB")
            rgb.thumbnail((192, 192), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=85, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as exc:
        logger.warning("Gagal mengompres logo untuk remote build: %s", exc)
        return ""


class RemoteIOSBuilder:
    """Mengorkestrasi build iOS IPA pada GitHub Actions macOS runner via GitHub REST API."""

    API_BASE = "https://api.github.com"

    def __init__(
        self,
        github_token: str,
        github_repository: str,
        workflow_file: str = "ios-build.yml",
        git_ref: str = "main",
        timeout_seconds: int = 1800,
    ) -> None:
        self.github_token = github_token.strip()
        self.github_repository = github_repository.strip()
        self.workflow_file = workflow_file.strip() or "ios-build.yml"
        self.git_ref = git_ref.strip() or "main"
        self.timeout_seconds = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self.github_token and self.github_repository and "/" in self.github_repository)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.github_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def trigger_and_wait(
        self,
        req: IOSBuildRequest,
        output_ipa_path: Path,
        icon_png_path: Optional[Path] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> RemoteIOSBuildResult:
        """Memicu workflow GitHub Actions macOS, memantau status, dan mengunduh IPA hasil build."""
        async def notify(msg: str) -> None:
            if on_progress:
                await on_progress(msg)

        if not self.is_configured:
            return RemoteIOSBuildResult(
                success=False,
                error_message=(
                    "Remote macOS build belum dikonfigurasi (GITHUB_TOKEN / GITHUB_REPOSITORY kosong)."
                ),
            )

        icon_b64 = _encode_icon_for_dispatch(icon_png_path)

        dispatch_url = (
            f"{self.API_BASE}/repos/{self.github_repository}"
            f"/actions/workflows/{self.workflow_file}/dispatches"
        )
        payload = {
            "ref": self.git_ref,
            "inputs": {
                "build_uuid": req.build_uuid,
                "website_url": req.website_url,
                "app_name": req.app_name,
                "bundle_identifier": req.bundle_identifier,
                "splash_color": req.splash_color,
                "orientation": req.orientation,
                "js_enabled": "true" if req.js_enabled else "false",
                "pull_to_refresh": "true" if req.pull_to_refresh else "false",
                "output_filename": req.output_filename,
                "icon_base64": icon_b64,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
                await notify("🍎 Mengirim konfigurasi ke macOS runner (GitHub Actions)...")
                started_at = time.time()
                resp = await client.post(dispatch_url, headers=self._headers(), json=payload)
                if resp.status_code not in {201, 204}:
                    logger.error("GitHub workflow dispatch gagal: HTTP %d", resp.status_code)
                    return RemoteIOSBuildResult(
                        success=False,
                        error_message=(
                            f"Gagal memicu GitHub Actions macOS runner (HTTP {resp.status_code}). "
                            "Pastikan token memiliki izin 'actions:write' dan workflow sudah ter-push."
                        ),
                    )

                await notify("🔨 Menunggu macOS runner menjalankan build Xcode...")
                run_id, run_url = await self._find_triggered_run(client, req.build_uuid, started_at)
                if not run_id:
                    return RemoteIOSBuildResult(
                        success=False,
                        error_message="Workflow run baru tidak ditemukan pada GitHub Actions.",
                    )

                deadline = started_at + self.timeout_seconds
                conclusion = None
                while time.time() < deadline:
                    await asyncio.sleep(15)
                    run_resp = await client.get(
                        f"{self.API_BASE}/repos/{self.github_repository}/actions/runs/{run_id}",
                        headers=self._headers(),
                    )
                    if run_resp.status_code != 200:
                        continue
                    data = run_resp.json()
                    status = data.get("status")
                    conclusion = data.get("conclusion")
                    if status == "completed":
                        break

                if conclusion != "success":
                    extra = f"\nDetail log: {run_url}" if run_url else ""
                    return RemoteIOSBuildResult(
                        success=False,
                        run_url=run_url,
                        error_message=(
                            f"Build iOS di macOS runner tidak berhasil (status: {conclusion or 'timeout'}).{extra}"
                        ),
                    )

                await notify("📦 Mengunduh artifact IPA dari macOS runner...")
                downloaded = await self._download_ipa_artifact(
                    client, run_id, req.build_uuid, output_ipa_path
                )
                if not downloaded:
                    return RemoteIOSBuildResult(
                        success=False,
                        run_url=run_url,
                        error_message="Artifact IPA tidak ditemukan pada hasil build GitHub Actions.",
                    )

                return RemoteIOSBuildResult(
                    success=True,
                    ipa_path=output_ipa_path,
                    file_size_bytes=output_ipa_path.stat().st_size,
                    run_url=run_url,
                )

        except httpx.HTTPError as exc:
            logger.error("Kesalahan jaringan ke GitHub Actions: %s", exc)
            return RemoteIOSBuildResult(
                success=False,
                error_message="Gagal terhubung ke layanan remote build GitHub Actions.",
            )

    @staticmethod
    def _parse_github_iso(ts: str) -> float:
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc).timestamp()
        except Exception:
            return 0.0

    async def _find_triggered_run(
        self,
        client: httpx.AsyncClient,
        build_uuid: str,
        started_at: float,
    ) -> tuple[Optional[int], str]:
        runs_url = (
            f"{self.API_BASE}/repos/{self.github_repository}"
            f"/actions/workflows/{self.workflow_file}/runs"
        )
        for _ in range(18):
            await asyncio.sleep(5)
            resp = await client.get(
                runs_url,
                headers=self._headers(),
                params={"event": "workflow_dispatch", "per_page": 10},
            )
            if resp.status_code != 200:
                continue
            runs = resp.json().get("workflow_runs", [])
            for run in runs:
                display = run.get("display_title", "") or ""
                if build_uuid in display:
                    return int(run["id"]), run.get("html_url", "")
            for run in runs:
                created_ts = self._parse_github_iso(run.get("created_at", ""))
                if created_ts >= (started_at - 10):
                    return int(run["id"]), run.get("html_url", "")
        return None, ""

    async def _download_ipa_artifact(
        self,
        client: httpx.AsyncClient,
        run_id: int,
        build_uuid: str,
        output_ipa_path: Path,
    ) -> bool:
        artifacts_url = (
            f"{self.API_BASE}/repos/{self.github_repository}"
            f"/actions/runs/{run_id}/artifacts"
        )
        resp = await client.get(artifacts_url, headers=self._headers())
        if resp.status_code != 200:
            return False

        artifacts = resp.json().get("artifacts", [])
        target = None
        for art in artifacts:
            if build_uuid in art.get("name", "") or "ipa" in art.get("name", "").lower():
                target = art
                break
        if not target and artifacts:
            target = artifacts[0]
        if not target:
            return False

        dl_url = target["archive_download_url"]
        dl_resp = await client.get(dl_url, headers=self._headers(), follow_redirects=True)
        if dl_resp.status_code != 200:
            return False

        output_ipa_path.parent.mkdir(parents=True, exist_ok=True)
        temp_zip = output_ipa_path.with_suffix(".artifact.zip")
        temp_zip.write_bytes(dl_resp.content)

        try:
            with zipfile.ZipFile(temp_zip, "r") as zf:
                ipa_members = [m for m in zf.namelist() if m.lower().endswith(".ipa")]
                if not ipa_members:
                    return False
                with zf.open(ipa_members[0]) as src, output_ipa_path.open("wb") as dst:
                    dst.write(src.read())
            return output_ipa_path.exists() and output_ipa_path.stat().st_size > 0
        finally:
            temp_zip.unlink(missing_ok=True)
