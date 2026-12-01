"""Unit test untuk persiapan project Android, export ZIP iOS, verifikasi APK, dan inspeksi IPA."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from services.android_builder import AndroidBuilder, AndroidBuildRequest
from services.apk_signer import APKSigner
from services.ios_builder import IOSBuilder, IOSBuildRequest
from services.ipa_signer import inspect_ipa

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestBuilders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_android_project_preparation_injects_all_fields(self) -> None:
        signer = APKSigner(self.work / "keystores")
        builder = AndroidBuilder(
            template_dir=ROOT_DIR / "templates" / "android",
            signer=signer,
            android_home=str(self.work / "fake_sdk"),
        )
        req = AndroidBuildRequest(
            telegram_id=99,
            build_uuid="abc123",
            website_url="https://example.com",
            app_name="My Website",
            package_name="com.mywebsite.app",
            output_filename="MyWebsite.apk",
            splash_color="#1D4ED8",
            orientation="landscape",
            js_enabled=True,
            pull_to_refresh=False,
        )
        proj = builder.prepare_project(self.work, req)

        gradle = (proj / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        self.assertIn('applicationId = "com.mywebsite.app"', gradle)
        self.assertIn('https://example.com', gradle)
        self.assertIn('#1D4ED8', gradle)

        strings = (proj / "app" / "src" / "main" / "res" / "values" / "strings.xml").read_text(encoding="utf-8")
        self.assertIn("My Website", strings)

        manifest = (proj / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn("sensorLandscape", manifest)
        self.assertTrue((proj / "app" / "src" / "main" / "res" / "mipmap-xxxhdpi" / "ic_launcher.png").exists())

    def test_ios_source_zip_export_and_contents(self) -> None:
        builder = IOSBuilder(ROOT_DIR / "templates" / "ios")
        req = IOSBuildRequest(
            telegram_id=99,
            build_uuid="ios123",
            website_url="https://example.com",
            app_name="My iOS App",
            bundle_identifier="com.myios.app",
            output_filename="MyiOSApp.zip",
            splash_color="#047857",
            orientation="auto",
        )
        zip_out = self.work / "out" / "MyiOSApp.zip"
        res = builder.export_source_zip(self.work, zip_out, req)

        self.assertTrue(res.success)
        self.assertTrue(zip_out.exists())
        with zipfile.ZipFile(zip_out, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("project.yml", names)
            self.assertIn("Info.plist", names)
            self.assertIn("Sources/WebViewController.swift", names)
            app_cfg = zf.read("Sources/AppConfig.swift").decode("utf-8")
            self.assertIn("https://example.com", app_cfg)
            self.assertIn("com.myios.app", app_cfg)

    def test_apk_and_ipa_verification(self) -> None:
        fake_apk = self.work / "valid.apk"
        with zipfile.ZipFile(fake_apk, "w") as zf:
            zf.writestr("AndroidManifest.xml", b"x" * 6000)
            zf.writestr("classes.dex", b"y" * 6000)
        self.assertTrue(AndroidBuilder.verify_apk_file(fake_apk))

        unsigned_ipa = self.work / "unsigned.ipa"
        with zipfile.ZipFile(unsigned_ipa, "w") as zf:
            zf.writestr("Payload/Web2AppIOS.app/Info.plist", b"x" * 2048)
        status = inspect_ipa(unsigned_ipa)
        self.assertTrue(status.valid_ipa)
        self.assertFalse(status.is_signed)

        signed_ipa = self.work / "signed.ipa"
        with zipfile.ZipFile(signed_ipa, "w") as zf:
            zf.writestr("Payload/Web2AppIOS.app/Info.plist", b"x" * 2048)
            zf.writestr("Payload/Web2AppIOS.app/_CodeSignature/CodeResources", b"sig")
            zf.writestr("Payload/Web2AppIOS.app/embedded.mobileprovision", b"prov")
        status_signed = inspect_ipa(signed_ipa)
        self.assertTrue(status_signed.valid_ipa)
        self.assertTrue(status_signed.is_signed)
        self.assertTrue(status_signed.has_provisioning_profile)


if __name__ == "__main__":
    unittest.main()
