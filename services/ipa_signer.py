"""Inspeksi status signing IPA iOS dan panduan distribusi Apple Developer."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class IPASigningStatus:
    valid_ipa: bool
    is_signed: bool
    has_provisioning_profile: bool
    summary: str


def inspect_ipa(ipa_path: Path) -> IPASigningStatus:
    """Memeriksa struktur file IPA (Payload/*.app, _CodeSignature, embedded.mobileprovision)."""
    if not ipa_path.exists() or ipa_path.stat().st_size < 1024:
        return IPASigningStatus(
            valid_ipa=False,
            is_signed=False,
            has_provisioning_profile=False,
            summary="File IPA tidak valid atau kosong.",
        )

    try:
        with zipfile.ZipFile(ipa_path, "r") as zf:
            names = zf.namelist()
            has_payload_app = any(
                n.startswith("Payload/") and ".app/" in n for n in names
            )
            if not has_payload_app:
                return IPASigningStatus(
                    valid_ipa=False,
                    is_signed=False,
                    has_provisioning_profile=False,
                    summary="Struktur Payload/*.app tidak ditemukan di dalam arsip IPA.",
                )

            has_code_sig = any("_CodeSignature/CodeResources" in n for n in names)
            has_profile = any(n.endswith("embedded.mobileprovision") for n in names)

            if has_code_sig and has_profile:
                summary = "Signed IPA (terdapat _CodeSignature dan embedded.mobileprovision)."
            elif has_code_sig:
                summary = "Signed IPA tanpa provisioning profile tersemat."
            else:
                summary = (
                    "Unsigned IPA — belum ditandatangani dengan sertifikat Apple Developer. "
                    "Perlu di-sign ulang (Xcode/AltStore/Sideloadly/Apple Developer) sebelum dipasang di iPhone."
                )

            return IPASigningStatus(
                valid_ipa=True,
                is_signed=has_code_sig,
                has_provisioning_profile=has_profile,
                summary=summary,
            )
    except zipfile.BadZipFile:
        return IPASigningStatus(
            valid_ipa=False,
            is_signed=False,
            has_provisioning_profile=False,
            summary="Arsip IPA rusak (bukan format ZIP yang valid).",
        )


def get_ios_distribution_guide() -> str:
    """Penjelasan transparan mengenai jenis signing dan distribusi IPA iOS."""
    return (
        "ℹ️ *Informasi Signing & Distribusi iOS IPA*\n\n"
        "Sistem Windows tidak dapat melakukan kompilasi dan code-signing IPA iOS secara native tanpa macOS & Xcode. "
        "Bot ini mendukung *Mode A (Remote macOS via GitHub Actions)* dan *Mode B (Export Source Project iOS ZIP)*.\n\n"
        "Perbedaan jenis IPA:\n"
        "• *Unsigned IPA*: Dibangun tanpa sertifikat Apple Developer. Tidak bisa langsung dipasang di iPhone standar tanpa re-signing.\n"
        "• *Development Signed IPA*: Ditandatangani untuk perangkat iPhone tertentu yang UDID-nya terdaftar di akun Apple Developer.\n"
        "• *Ad Hoc IPA*: Untuk distribusi pengujian terbatas (maks. 100 perangkat terdaftar per tahun per tipe perangkat).\n"
        "• *TestFlight*: Distribusi beta resmi melalui App Store Connect tanpa perlu mendaftarkan UDID pengguna satu per satu.\n"
        "• *App Store Distribution*: Distribusi publik resmi melalui review Apple App Store."
    )
