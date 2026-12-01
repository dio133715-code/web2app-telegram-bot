"""Unit test untuk pengolahan gambar logo, adaptive icon Android, dan AppIcon iOS."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from services.icon_generator import (
    ANDROID_MIPMAP_SIZES,
    IOS_ICON_SPECS,
    create_preview_image,
    generate_android_icons,
    generate_ios_icons,
    validate_and_load_image,
)


class TestIconGenerator(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_custom_png_and_webp_android_icons(self) -> None:
        src_png = self.base / "logo.png"
        Image.new("RGBA", (600, 300), (30, 144, 255, 180)).save(src_png, format="PNG")

        res_dir = self.base / "android_res"
        generate_android_icons(src_png, res_dir, app_name="My Website", bg_hex="#0F172A")

        for folder, px in ANDROID_MIPMAP_SIZES.items():
            legacy = res_dir / folder / "ic_launcher.png"
            fg = res_dir / folder / "ic_launcher_foreground.png"
            self.assertTrue(legacy.exists(), f"Missing {legacy}")
            self.assertTrue(fg.exists(), f"Missing {fg}")
            with Image.open(legacy) as img:
                self.assertEqual(img.size, (px, px))
                self.assertEqual(img.mode, "RGB")  # Transparansi diratakan untuk legacy icon

        self.assertTrue((res_dir / "drawable" / "splash_logo.png").exists())

    def test_ios_icons_have_no_alpha_channel(self) -> None:
        src_png = self.base / "transparent.png"
        Image.new("RGBA", (512, 512), (255, 0, 128, 128)).save(src_png, format="PNG")

        appicon_dir = self.base / "AppIcon.appiconset"
        generate_ios_icons(src_png, appicon_dir, app_name="Test iOS", bg_hex="#FFFFFF")

        contents = json.loads((appicon_dir / "Contents.json").read_text(encoding="utf-8"))
        self.assertEqual(len(contents["images"]), len(IOS_ICON_SPECS))

        for _, _, _, px, filename in IOS_ICON_SPECS:
            icon_file = appicon_dir / filename
            self.assertTrue(icon_file.exists())
            with Image.open(icon_file) as img:
                self.assertEqual(img.size, (px, px))
                self.assertEqual(img.mode, "RGB")

    def test_default_icon_and_preview_generation(self) -> None:
        preview_path = self.base / "preview.png"
        create_preview_image(None, preview_path, app_name="Toko Saya", bg_hex="#1D4ED8")
        self.assertTrue(preview_path.exists())
        with Image.open(preview_path) as img:
            self.assertEqual(img.size, (512, 512))

    def test_invalid_image_rejected(self) -> None:
        bad_file = self.base / "fake.png"
        bad_file.write_text("bukan gambar", encoding="utf-8")
        with self.assertRaises(Exception):
            validate_and_load_image(bad_file)


if __name__ == "__main__":
    unittest.main()
