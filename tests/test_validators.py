"""Unit test untuk validasi URL, proteksi SSRF/DNS rebinding, package name, bundle ID, dan filename."""

from __future__ import annotations

import socket
import unittest
from unittest.mock import patch

from services.validators import (
    is_ip_blocked,
    mask_secrets,
    validate_app_name,
    validate_bundle_identifier,
    validate_filename,
    validate_hex_color,
    validate_orientation,
    validate_package_name,
    validate_url,
)


class TestValidators(unittest.TestCase):
    def test_url_blocks_localhost_and_private_ips(self) -> None:
        blocked = [
            "http://localhost:8080",
            "http://127.0.0.1/admin",
            "http://10.0.0.1",
            "http://192.168.1.1",
            "http://172.16.0.5",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://[::1]/secret",
            "ftp://example.com/file",
            "file:///etc/passwd",
            "https://user:pass@example.com",
        ]
        for url in blocked:
            res = validate_url(url, resolve_dns=False)
            self.assertFalse(res.valid, f"URL seharusnya diblokir: {url}")

    def test_dns_rebinding_blocks_private_resolution(self) -> None:
        fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with patch("socket.getaddrinfo", return_value=fake_addr):
            res = validate_url("https://rebind.attacker.example", resolve_dns=True)
            self.assertFalse(res.valid)
            self.assertIn("SSRF", res.error)

    def test_public_url_accepted(self) -> None:
        fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("socket.getaddrinfo", return_value=fake_addr):
            res = validate_url("example.com", resolve_dns=True)
            self.assertTrue(res.valid)
            self.assertEqual(res.value, "https://example.com")
            self.assertEqual(res.resolved_ips, ("93.184.216.34",))

    def test_ipv4_mapped_ipv6_blocked(self) -> None:
        self.assertTrue(is_ip_blocked("::ffff:127.0.0.1"))
        self.assertTrue(is_ip_blocked("::ffff:169.254.169.254"))
        self.assertFalse(is_ip_blocked("93.184.216.34"))

    def test_package_name_validation(self) -> None:
        self.assertTrue(validate_package_name("com.mywebsite.app").valid)
        self.assertTrue(validate_package_name("id.co.toko_online2").valid)
        self.assertFalse(validate_package_name("singleword").valid)
        self.assertFalse(validate_package_name("com.Example.App").valid)
        self.assertFalse(validate_package_name("com.class.app").valid)  # Java keyword
        self.assertFalse(validate_package_name("com.123.app").valid)

    def test_bundle_identifier_validation(self) -> None:
        self.assertTrue(validate_bundle_identifier("com.mywebsite.my-app").valid)
        self.assertTrue(validate_bundle_identifier("io.Company.App1").valid)
        self.assertFalse(validate_bundle_identifier("invalid").valid)
        self.assertFalse(validate_bundle_identifier("com.my_app.test").valid)
        self.assertFalse(validate_bundle_identifier("com..app").valid)

    def test_filename_windows_safety(self) -> None:
        res = validate_filename("MyWebsite", ".apk")
        self.assertTrue(res.valid)
        self.assertEqual(res.value, "MyWebsite.apk")

        self.assertFalse(validate_filename("../evil.apk", ".apk").valid)
        self.assertFalse(validate_filename("C:\\Windows\\cmd.apk", ".apk").valid)
        self.assertFalse(validate_filename("CON.apk", ".apk").valid)
        self.assertFalse(validate_filename("NUL", ".ipa").valid)

    def test_app_name_color_orientation_and_secret_masking(self) -> None:
        self.assertTrue(validate_app_name("My Website App").valid)
        self.assertFalse(validate_app_name("Bad<script>").valid)
        self.assertEqual(validate_hex_color("0f172a").value, "#0F172A")
        self.assertFalse(validate_hex_color("#ZZZZZZ").valid)
        self.assertTrue(validate_orientation("portrait").valid)
        self.assertFalse(validate_orientation("upside_down").valid)

        masked = mask_secrets(
            "Error token ghp_1234567890abcdef and mysecretpass",
            secrets=["mysecretpass"],
        )
        self.assertNotIn("ghp_1234567890abcdef", masked)
        self.assertNotIn("mysecretpass", masked)


if __name__ == "__main__":
    unittest.main()
