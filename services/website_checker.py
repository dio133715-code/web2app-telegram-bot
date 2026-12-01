"""Pemeriksaan aksesibilitas website dengan proteksi SSRF dan DNS rebinding di setiap redirect."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin

import httpx

from services.validators import validate_url

logger = logging.getLogger(__name__)

MAX_REDIRECTS = 5
REQUEST_TIMEOUT = 15.0


@dataclass
class WebsiteCheckResult:
    reachable: bool
    final_url: str = ""
    status_code: Optional[int] = None
    title: str = ""
    error: str = ""


async def check_website(url: str) -> WebsiteCheckResult:
    """Memvalidasi URL dan memastikan website dapat diakses secara aman."""
    validation = validate_url(url, resolve_dns=True)
    if not validation.valid:
        return WebsiteCheckResult(reachable=False, error=validation.error)

    current_url = validation.value
    headers = {
        "User-Agent": "Web2AppBot/1.0 (+https://telegram.org)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(REQUEST_TIMEOUT),
            follow_redirects=False,
            verify=True,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                # Validasi ulang setiap hop redirect untuk mencegah SSRF redirect bypass
                hop_check = validate_url(current_url, resolve_dns=True)
                if not hop_check.valid:
                    return WebsiteCheckResult(
                        reachable=False,
                        error=f"Redirect diblokir: {hop_check.error}",
                    )

                response = await client.get(current_url, headers=headers)

                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        break
                    current_url = urljoin(current_url, location)
                    continue

                if response.status_code >= 400:
                    return WebsiteCheckResult(
                        reachable=False,
                        final_url=current_url,
                        status_code=response.status_code,
                        error=f"Website merespons dengan kode HTTP {response.status_code}.",
                    )

                return WebsiteCheckResult(
                    reachable=True,
                    final_url=current_url,
                    status_code=response.status_code,
                )

            return WebsiteCheckResult(
                reachable=False,
                error="Terlalu banyak redirect pada URL website.",
            )
    except httpx.TimeoutException:
        return WebsiteCheckResult(
            reachable=False,
            error="Waktu koneksi ke website habis (timeout). Pastikan website aktif.",
        )
    except httpx.SSLError:
        return WebsiteCheckResult(
            reachable=False,
            error="Sertifikat SSL/HTTPS website tidak valid atau bermasalah.",
        )
    except httpx.HTTPError as exc:
        logger.warning("Website check HTTP error for %s: %s", current_url, exc)
        return WebsiteCheckResult(
            reachable=False,
            error="Website tidak dapat dijangkau. Periksa kembali URL yang dimasukkan.",
        )
