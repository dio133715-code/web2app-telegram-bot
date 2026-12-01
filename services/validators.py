"""Validasi input dan proteksi keamanan (SSRF, DNS rebinding, filename, package, bundle ID)."""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from typing import List, Tuple
from urllib.parse import urlparse

# Kata kunci Java/Kotlin yang tidak boleh menjadi segmen package name Android
JAVA_KEYWORDS = {
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "final", "finally", "float", "for", "goto", "if", "implements",
    "import", "instanceof", "int", "interface", "long", "native", "new",
    "package", "private", "protected", "public", "return", "short", "static",
    "strictfp", "super", "switch", "synchronized", "this", "throw", "throws",
    "transient", "try", "void", "volatile", "while", "true", "false", "null",
}

# Nama file terlarang di Windows
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

# Hostname terlarang (localhost, cloud metadata, internal)
BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

# Rentang IP tambahan yang harus diblokir (termasuk cloud metadata 169.254.169.254 & CGNAT)
EXTRA_BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),      # CGNAT / shared address space
    ipaddress.ip_network("169.254.0.0/16"),     # Link-local & AWS/GCP/Azure metadata
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),        # Multicast
    ipaddress.ip_network("240.0.0.0/4"),        # Reserved
    ipaddress.ip_network("fc00::/7"),           # IPv6 Unique Local
    ipaddress.ip_network("fe80::/10"),          # IPv6 Link-Local
    ipaddress.ip_network("::1/128"),            # IPv6 Loopback
    ipaddress.ip_network("::/128"),
]

ANDROID_PACKAGE_SEGMENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
IOS_BUNDLE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SAFE_FILENAME_CHARS_RE = re.compile(r"[^A-Za-z0-9._ -]")


@dataclass
class ValidationResult:
    valid: bool
    value: str = ""
    error: str = ""
    resolved_ips: Tuple[str, ...] = ()


def is_ip_blocked(ip_str: str) -> bool:
    """Memeriksa apakah alamat IP termasuk private, loopback, link-local, atau metadata."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True

    # Unwrap IPv4-mapped IPv6 (contoh ::ffff:127.0.0.1)
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return True

    for net in EXTRA_BLOCKED_NETWORKS:
        if ip_obj.version == net.version and ip_obj in net:
            return True

    return False


def validate_url(url: str, resolve_dns: bool = True) -> ValidationResult:
    """Validasi URL dengan proteksi SSRF dan DNS rebinding."""
    if not url or not isinstance(url, str):
        return ValidationResult(False, error="URL tidak boleh kosong.")

    cleaned = url.strip()
    if len(cleaned) > 2048:
        return ValidationResult(False, error="URL terlalu panjang (maksimal 2048 karakter).")

    # Tambahkan https:// otomatis hanya jika pengguna tidak menulis skema sama sekali
    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        return ValidationResult(
            False,
            error="Skema URL tidak didukung. Gunakan http:// atau https://.",
        )

    if parsed.username or parsed.password:
        return ValidationResult(
            False,
            error="URL tidak boleh mengandung kredensial (username/password).",
        )

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        return ValidationResult(False, error="Hostname URL tidak valid.")

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
        return ValidationResult(
            False,
            error="Akses ke host lokal atau internal diblokir demi keamanan.",
        )

    # Cek jika hostname adalah literal IP
    try:
        ipaddress.ip_address(hostname)
        if is_ip_blocked(hostname):
            return ValidationResult(
                False,
                error="Alamat IP private, loopback, atau cloud metadata diblokir.",
            )
        return ValidationResult(True, value=cleaned, resolved_ips=(hostname,))
    except ValueError:
        pass

    # Pastikan domain memiliki minimal satu titik
    if "." not in hostname:
        return ValidationResult(
            False,
            error="Domain tidak valid. Contoh yang benar: https://example.com",
        )

    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        return ValidationResult(False, error="Port URL tidak valid.")

    resolved_ips: List[str] = []
    if resolve_dns:
        try:
            addr_infos = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror:
            return ValidationResult(
                False,
                error=f"Domain '{hostname}' tidak dapat di-resolve melalui DNS.",
            )

        for info in addr_infos:
            ip_addr = info[4][0]
            if is_ip_blocked(ip_addr):
                return ValidationResult(
                    False,
                    error="Domain mengarah ke alamat IP lokal/private yang diblokir (proteksi SSRF/DNS rebinding).",
                )
            if ip_addr not in resolved_ips:
                resolved_ips.append(ip_addr)

        if not resolved_ips:
            return ValidationResult(False, error="Tidak ada alamat IP publik yang ditemukan untuk domain ini.")

    return ValidationResult(True, value=cleaned, resolved_ips=tuple(resolved_ips))


def validate_app_name(app_name: str) -> ValidationResult:
    """Validasi nama aplikasi (mendukung spasi, huruf, angka, dan tanda hubung umum)."""
    if not app_name or not isinstance(app_name, str):
        return ValidationResult(False, error="Nama aplikasi tidak boleh kosong.")

    cleaned = " ".join(app_name.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 40:
        return ValidationResult(
            False,
            error="Panjang nama aplikasi harus antara 2 hingga 40 karakter.",
        )

    if re.search(r"[<>\"'&\\/\n\r\t;`$]", cleaned):
        return ValidationResult(
            False,
            error="Nama aplikasi mengandung karakter terlarang (< > \" ' & / \\ ; ` $).",
        )

    return ValidationResult(True, value=cleaned)


def validate_package_name(package_name: str) -> ValidationResult:
    """Validasi Android package name (contoh: com.example.myapp)."""
    if not package_name or not isinstance(package_name, str):
        return ValidationResult(False, error="Package name tidak boleh kosong.")

    cleaned = package_name.strip()
    if len(cleaned) > 120:
        return ValidationResult(False, error="Package name terlalu panjang.")

    segments = cleaned.split(".")
    if len(segments) < 2:
        return ValidationResult(
            False,
            error="Package name harus memiliki minimal 2 segmen dipisahkan titik (contoh: com.perusahaan.app).",
        )

    for seg in segments:
        if not ANDROID_PACKAGE_SEGMENT_RE.match(seg):
            return ValidationResult(
                False,
                error=(
                    f"Segmen '{seg}' tidak valid. Gunakan huruf kecil, angka, atau underscore, "
                    "dan harus diawali huruf kecil."
                ),
            )
        if seg in JAVA_KEYWORDS:
            return ValidationResult(
                False,
                error=f"Segmen '{seg}' merupakan kata kunci Java/Kotlin yang tidak diperbolehkan.",
            )

    return ValidationResult(True, value=cleaned)


def validate_bundle_identifier(bundle_id: str) -> ValidationResult:
    """Validasi iOS bundle identifier (contoh: com.example.my-app)."""
    if not bundle_id or not isinstance(bundle_id, str):
        return ValidationResult(False, error="Bundle identifier tidak boleh kosong.")

    cleaned = bundle_id.strip()
    if len(cleaned) > 120:
        return ValidationResult(False, error="Bundle identifier terlalu panjang.")

    segments = cleaned.split(".")
    if len(segments) < 2:
        return ValidationResult(
            False,
            error="Bundle identifier harus memiliki minimal 2 segmen (contoh: com.perusahaan.myapp).",
        )

    for seg in segments:
        if not IOS_BUNDLE_SEGMENT_RE.match(seg):
            return ValidationResult(
                False,
                error=(
                    f"Segmen '{seg}' tidak valid. Hanya huruf (A-Z, a-z), angka (0-9), "
                    "dan tanda hubung (-) yang diizinkan."
                ),
            )

    return ValidationResult(True, value=cleaned)


def validate_filename(filename: str, expected_ext: str = "") -> ValidationResult:
    """Validasi dan sanitasi nama file agar aman di Windows filesystem."""
    if not filename or not isinstance(filename, str):
        return ValidationResult(False, error="Nama file tidak boleh kosong.")

    cleaned = filename.strip()
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        return ValidationResult(
            False,
            error="Nama file tidak boleh mengandung path traversal (/, \\, atau ..).",
        )

    cleaned = SAFE_FILENAME_CHARS_RE.sub("", cleaned).strip(" .")
    if not cleaned:
        return ValidationResult(False, error="Nama file tidak memiliki karakter yang valid.")

    # Pisahkan stem untuk pengecekan nama terlarang Windows
    stem = cleaned.rsplit(".", 1)[0] if "." in cleaned else cleaned
    if stem.upper() in WINDOWS_RESERVED_NAMES:
        return ValidationResult(
            False,
            error=f"Nama file '{stem}' adalah nama terlarang di sistem Windows.",
        )

    if len(stem) > 64:
        stem = stem[:64].strip(" .")

    if expected_ext:
        ext = expected_ext if expected_ext.startswith(".") else f".{expected_ext}"
        if not cleaned.lower().endswith(ext.lower()):
            cleaned = f"{stem}{ext}"
        else:
            cleaned = f"{stem}{ext}"

    return ValidationResult(True, value=cleaned)


def validate_hex_color(color: str) -> ValidationResult:
    """Validasi warna hex RGB (#RRGGBB)."""
    if not color or not isinstance(color, str):
        return ValidationResult(False, error="Kode warna tidak boleh kosong.")

    cleaned = color.strip()
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"

    if not HEX_COLOR_RE.match(cleaned):
        return ValidationResult(
            False,
            error="Format warna harus hex 6 digit, contoh: #0F172A atau #FFFFFF.",
        )

    return ValidationResult(True, value=cleaned.upper())


def validate_orientation(orientation: str) -> ValidationResult:
    """Validasi orientasi layar aplikasi."""
    allowed = {"portrait", "landscape", "auto"}
    cleaned = (orientation or "").strip().lower()
    if cleaned not in allowed:
        return ValidationResult(
            False,
            error="Orientasi tidak valid. Pilih: portrait, landscape, atau auto.",
        )
    return ValidationResult(True, value=cleaned)


def mask_secrets(text: str, secrets: List[str] | None = None) -> str:
    """Menyamarkan informasi sensitif dari pesan error atau log."""
    result = text or ""
    for secret in secrets or []:
        if secret and len(secret) >= 4 and secret in result:
            result = result.replace(secret, "***REDACTED***")
    result = re.sub(r"ghp_[A-Za-z0-9_]{10,}", "***REDACTED***", result)
    result = re.sub(r"github_pat_[A-Za-z0-9_]{10,}", "***REDACTED***", result)
    result = re.sub(r"\d{8,12}:[A-Za-z0-9_-]{30,}", "***REDACTED***", result)
    return result
