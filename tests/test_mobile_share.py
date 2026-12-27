"""回归手机扫码入口：局域网地址选择和页面入口。"""
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard import config
from dashboard.app import create_app
from dashboard.services.share import mobile_share


class MobileShareTargetTests(unittest.TestCase):
    def test_loopback_request_uses_first_lan_ipv4(self):
        result = mobile_share(
            "http://127.0.0.1:8765/", "0.0.0.0", 8765, ("192.168.1.20", "10.0.0.2"),
        )
        self.assertTrue(result["available"])
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["url"], "http://192.168.1.20:8765/")
        self.assertIn("Wi-Fi", result["message"])

    def test_existing_lan_host_is_kept(self):
        result = mobile_share(
            "http://192.168.1.20:8765/", "0.0.0.0", 8765, ("10.0.0.2",),
        )
        self.assertTrue(result["available"])
        self.assertEqual(result["url"], "http://192.168.1.20:8765/")

    def test_local_only_binding_explains_how_to_restart(self):
        for bind_host in ("127.0.0.1", "localhost"):
            with self.subTest(bind_host=bind_host):
                result = mobile_share(
                    "http://127.0.0.1:8765/", bind_host, 8765, ("192.168.1.20",),
                )
                self.assertFalse(result["available"])
                self.assertEqual(result["status"], "local_only")
                self.assertIsNone(result["url"])
                self.assertIn("--host 0.0.0.0", result["message"])

    def test_no_lan_address_is_not_turned_into_loopback_qr(self):
        result = mobile_share("http://localhost:8765/", "0.0.0.0", 8765, ())
        self.assertFalse(result["available"])
        self.assertEqual(result["status"], "no_lan_address")
        self.assertIsNone(result["url"])
        self.assertIn("IPv4", result["message"])

    def test_loopback_ipv6_request_uses_detected_lan_address(self):
        result = mobile_share("http://[::1]:8765/", "0.0.0.0", 8765, ("192.168.1.20",))
        self.assertEqual(result["url"], "http://192.168.1.20:8765/")


class MobileShareRouteTests(unittest.TestCase):
    def test_route_reports_ready_url_when_bound_to_all_interfaces(self):
        client = create_app(share_host="0.0.0.0", share_port=8765).test_client()
        with patch("dashboard.services.share.lan_ipv4_addresses",
                   return_value=("192.168.1.25",)):
            response = client.get("/api/v1/share/mobile")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["meta"]["rule_version"], config.RULE_VERSION)
        self.assertTrue(body["data"]["available"])
        self.assertEqual(body["data"]["url"], "http://192.168.1.25:8765/")

    def test_route_refuses_usable_qr_for_default_localhost_binding(self):
        client = create_app().test_client()
        with patch("dashboard.services.share.lan_ipv4_addresses",
                   side_effect=AssertionError("本机监听时不应探测并给出局域网地址")):
            data = client.get("/api/v1/share/mobile").get_json()["data"]
        self.assertFalse(data["available"])
        self.assertEqual(data["status"], "local_only")
        self.assertIsNone(data["url"])

    def test_page_exposes_one_mobile_dialog_and_loads_qr_vendor_before_app(self):
        page = create_app().test_client().get("/").get_data(as_text=True)
        self.assertEqual(page.count('id="mobile-share"'), 1)
        self.assertEqual(page.count('id="mobile-dialog"'), 1)
        self.assertEqual(page.count('id="mobile-qr"'), 1)
        self.assertEqual(page.count('id="mobile-url"'), 1)
        self.assertEqual(page.count('id="mobile-copy"'), 1)
        self.assertIn('aria-controls="mobile-dialog"', page)
        self.assertIn('aria-labelledby="mobile-title"', page)
        self.assertIn("手机需与电脑连接同一 Wi-Fi", page)
        self.assertLess(page.index("vendor/qrcode.js"), page.index("js/app.js"))

    def test_mobile_script_requests_share_target_and_renders_offline_svg(self):
        script = (Path(__file__).resolve().parent.parent
                  / "dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn('API.get("/api/v1/share/mobile")', script)
        self.assertIn('typeof qrcode !== "function"', script)
        self.assertIn('code.createSvgTag({ cellSize: 8, margin: 32, scalable: true })', script)

    def test_vendored_qr_library_keeps_mit_notice(self):
        vendor = (Path(__file__).resolve().parent.parent
                  / "dashboard/static/vendor/qrcode.js").read_text(encoding="utf-8")
        self.assertIn("MIT license", vendor)
        self.assertIn("var qrcode = function()", vendor)


if __name__ == "__main__":
    unittest.main()
