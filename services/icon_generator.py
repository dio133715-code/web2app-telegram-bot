"""Pengolahan logo dan generator ikon Android (legacy + adaptive) serta iOS menggunakan Pillow."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_FORMATS = {"PNG", "JPEG", "JPG", "WEBP"}

ANDROID_MIPMAP_SIZES: Dict[str, int] = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}

ANDROID_ADAPTIVE_FOREGROUND_SIZES: Dict[str, int] = {
    "mipmap-mdpi": 108,
    "mipmap-hdpi": 162,
    "mipmap-xhdpi": 216,
    "mipmap-xxhdpi": 324,
    "mipmap-xxxhdpi": 432,
}

IOS_ICON_SPECS = [
    ("iphone", "20x20", "2x", 40, "icon-20@2x.png"),
    ("iphone", "20x20", "3x", 60, "icon-20@3x.png"),
    ("iphone", "29x29", "2x", 58, "icon-29@2x.png"),
    ("iphone", "29x29", "3x", 87, "icon-29@3x.png"),
    ("iphone", "40x40", "2x", 80, "icon-40@2x.png"),
    ("iphone", "40x40", "3x", 120, "icon-40@3x.png"),
    ("iphone", "60x60", "2x", 120, "icon-60@2x.png"),
    ("iphone", "60x60", "3x", 180, "icon-60@3x.png"),
    ("ipad", "20x20", "1x", 20, "icon-20.png"),
    ("ipad", "20x20", "2x", 40, "icon-20@2x-ipad.png"),
    ("ipad", "29x29", "1x", 29, "icon-29.png"),
    ("ipad", "29x29", "2x", 58, "icon-29@2x-ipad.png"),
    ("ipad", "40x40", "1x", 40, "icon-40.png"),
    ("ipad", "40x40", "2x", 80, "icon-40@2x-ipad.png"),
    ("ipad", "76x76", "1x", 76, "icon-76.png"),
    ("ipad", "76x76", "2x", 152, "icon-76@2x.png"),
    ("ipad", "83.5x83.5", "2x", 167, "icon-83.5@2x.png"),
    ("ios-marketing", "1024x1024", "1x", 1024, "icon-1024.png"),
]


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Konversi #RRGGBB menjadi tuple (R, G, B)."""
    cleaned = hex_color.lstrip("#")
    if len(cleaned) != 6:
        return (15, 23, 42)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _contrast_text_color(bg_rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    luminance = 0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2]
    return (15, 23, 42) if luminance > 160 else (255, 255, 255)


def validate_and_load_image(image_path: Path) -> Image.Image:
    """Memvalidasi format gambar (PNG, JPG, JPEG, WEBP) dan memuatnya dalam mode RGBA."""
    if not image_path.exists():
        raise FileNotFoundError(f"File logo tidak ditemukan: {image_path}")

    with Image.open(image_path) as img:
        img.verify()

    with Image.open(image_path) as img:
        fmt = (img.format or "").upper()
        if fmt not in SUPPORTED_IMAGE_FORMATS:
            raise ValueError(
                f"Format gambar '{fmt}' tidak didukung. Gunakan PNG, JPG, JPEG, atau WEBP."
            )
        normalized = ImageOps.exif_transpose(img)
        return normalized.convert("RGBA")


def _fit_with_padding(
    img: Image.Image,
    canvas_size: int,
    padding_ratio: float = 0.12,
    bg_color: Tuple[int, int, int] | None = None,
) -> Image.Image:
    """Menjaga proporsi logo dan menambahkan padding agar tidak terpotong."""
    inner_size = max(1, int(round(canvas_size * (1.0 - 2 * padding_ratio))))
    resized = ImageOps.contain(img, (inner_size, inner_size), method=Image.Resampling.LANCZOS)

    if bg_color is None:
        canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    else:
        canvas = Image.new("RGBA", (canvas_size, canvas_size), (*bg_color, 255))

    offset_x = (canvas_size - resized.width) // 2
    offset_y = (canvas_size - resized.height) // 2
    canvas.paste(resized, (offset_x, offset_y), resized)

    if bg_color is not None:
        return canvas.convert("RGB")
    return canvas


def generate_default_icon(
    app_name: str,
    bg_hex: str = "#0F172A",
    size: int = 1024,
) -> Image.Image:
    """Menghasilkan ikon default modern berbasis inisial nama aplikasi."""
    bg_rgb = hex_to_rgb(bg_hex)
    fg_rgb = _contrast_text_color(bg_rgb)

    canvas = Image.new("RGBA", (size, size), (*bg_rgb, 255))
    draw = ImageDraw.Draw(canvas)

    # Aksen lingkaran lembut di tengah
    accent_rgb = tuple(min(255, int(c + 24)) if c < 200 else max(0, int(c - 24)) for c in bg_rgb)
    margin = int(size * 0.12)
    draw.ellipse(
        [margin, margin, size - margin, size - margin],
        fill=(*accent_rgb, 255),
    )

    words = [w for w in app_name.strip().split() if w]
    if len(words) >= 2:
        initials = (words[0][0] + words[1][0]).upper()
    elif words:
        initials = words[0][:2].upper()
    else:
        initials = "WA"

    font_size = int(size * 0.36)
    font = None
    for candidate in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(candidate, font_size)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), initials, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    text_x = (size - text_w) // 2 - bbox[0]
    text_y = (size - text_h) // 2 - bbox[1]
    draw.text((text_x, text_y), initials, fill=(*fg_rgb, 255), font=font)

    return canvas


def create_preview_image(
    source_path: Path | None,
    output_preview_path: Path,
    app_name: str = "Web2App",
    bg_hex: str = "#0F172A",
) -> Path:
    """Membuat gambar preview ikon (512x512) dengan sudut membulat untuk ditampilkan di Telegram."""
    bg_rgb = hex_to_rgb(bg_hex)
    if source_path and source_path.exists():
        src = validate_and_load_image(source_path)
        square = _fit_with_padding(src, 512, padding_ratio=0.12, bg_color=bg_rgb).convert("RGBA")
    else:
        square = generate_default_icon(app_name, bg_hex=bg_hex, size=512)

    # Mask sudut membulat seperti launcher modern
    mask = Image.new("L", (512, 512), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([0, 0, 511, 511], radius=104, fill=255)

    preview = Image.new("RGBA", (512, 512), (245, 247, 250, 255))
    preview.paste(square, (0, 0), mask)

    output_preview_path.parent.mkdir(parents=True, exist_ok=True)
    preview.convert("RGB").save(output_preview_path, format="PNG")
    return output_preview_path


def generate_android_icons(
    source_path: Path | None,
    res_dir: Path,
    app_name: str = "Web2App",
    bg_hex: str = "#0F172A",
) -> None:
    """Menghasilkan ikon launcher Android (legacy, round, dan adaptive icon foreground)."""
    bg_rgb = hex_to_rgb(bg_hex)
    if source_path and source_path.exists():
        src = validate_and_load_image(source_path)
    else:
        src = generate_default_icon(app_name, bg_hex=bg_hex, size=1024)

    # 1. Legacy launcher icons (ic_launcher.png & ic_launcher_round.png)
    for folder, px in ANDROID_MIPMAP_SIZES.items():
        target_dir = res_dir / folder
        target_dir.mkdir(parents=True, exist_ok=True)

        flat_icon = _fit_with_padding(src, px, padding_ratio=0.10, bg_color=bg_rgb)
        flat_icon.save(target_dir / "ic_launcher.png", format="PNG")

        # Round variant
        round_rgba = flat_icon.convert("RGBA")
        mask = Image.new("L", (px, px), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, px - 1, px - 1], fill=255)
        round_out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        round_out.paste(round_rgba, (0, 0), mask)
        round_out.save(target_dir / "ic_launcher_round.png", format="PNG")

    # 2. Adaptive icon foreground (safe zone 66/108 -> padding ~20% di tiap sisi)
    for folder, px in ANDROID_ADAPTIVE_FOREGROUND_SIZES.items():
        target_dir = res_dir / folder
        target_dir.mkdir(parents=True, exist_ok=True)
        fg = _fit_with_padding(src, px, padding_ratio=0.22, bg_color=None)
        fg.save(target_dir / "ic_launcher_foreground.png", format="PNG")

    # 3. Splash logo drawable
    drawable_dir = res_dir / "drawable"
    drawable_dir.mkdir(parents=True, exist_ok=True)
    splash_logo = _fit_with_padding(src, 384, padding_ratio=0.08, bg_color=None)
    splash_logo.save(drawable_dir / "splash_logo.png", format="PNG")


def generate_ios_icons(
    source_path: Path | None,
    appiconset_dir: Path,
    app_name: str = "Web2App",
    bg_hex: str = "#0F172A",
) -> None:
    """Menghasilkan seluruh ukuran ikon iOS AppIcon (tanpa alpha channel sesuai syarat Apple)."""
    bg_rgb = hex_to_rgb(bg_hex)
    if source_path and source_path.exists():
        src = validate_and_load_image(source_path)
    else:
        src = generate_default_icon(app_name, bg_hex=bg_hex, size=1024)

    appiconset_dir.mkdir(parents=True, exist_ok=True)
    images_manifest = []

    for idiom, size_label, scale, px, filename in IOS_ICON_SPECS:
        # Apple melarang transparansi/alpha pada AppIcon — selalu flatten ke RGB
        icon_rgb = _fit_with_padding(src, px, padding_ratio=0.10, bg_color=bg_rgb)
        icon_rgb.save(appiconset_dir / filename, format="PNG")
        images_manifest.append(
            {
                "filename": filename,
                "idiom": idiom,
                "scale": scale,
                "size": size_label,
            }
        )

    contents = {
        "images": images_manifest,
        "info": {"author": "xcode", "version": 1},
    }
    (appiconset_dir / "Contents.json").write_text(
        json.dumps(contents, indent=2), encoding="utf-8"
    )
