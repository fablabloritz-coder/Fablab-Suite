"""FabBoard — le résolveur de GIF ne doit pas servir de proxy interne (SSRF).

Une URL fournie par l'interface ne doit jamais joindre le loopback, le LAN ou
les métadonnées cloud, et une redirection ne doit pas contourner ce refus.
"""

import ipaddress
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import outbound  # noqa: E402


class OutboundGuardTests(unittest.TestCase):
    def test_loopback_refused(self):
        error = outbound.url_error("http://127.0.0.1:8080/secret.gif")
        self.assertIn("loopback", error)

    def test_metadata_refused(self):
        error = outbound.url_error("http://169.254.169.254/latest/meta-data/")
        self.assertIsNotNone(error)

    def test_other_schemes_refused(self):
        self.assertIsNotNone(outbound.url_error("file:///etc/passwd"))
        self.assertIsNotNone(outbound.url_error("gopher://example.com/"))

    def test_private_network_refused(self):
        with mock.patch.object(
            outbound, "_resolved_addresses",
            return_value={ipaddress.ip_address("10.1.2.3")},
        ):
            error = outbound.url_error("http://intranet.local/anim.gif")
        self.assertIn("privée", error)

    def test_public_address_allowed(self):
        with mock.patch.object(
            outbound, "_resolved_addresses",
            return_value={ipaddress.ip_address("93.184.216.34")},
        ):
            self.assertIsNone(outbound.url_error("https://example.com/anim.gif"))

    def test_private_host_is_refused_without_request(self):
        with mock.patch.object(
            outbound, "_resolved_addresses",
            return_value={ipaddress.ip_address("192.168.1.20")},
        ), mock.patch.object(
            outbound.requests, "request",
            side_effect=AssertionError("ne doit pas être appelé"),
        ):
            with self.assertRaises(ValueError):
                outbound.checked_get("http://nas.local/anim.gif")

    def test_redirect_to_internal_is_refused(self):
        class _Redirect:
            is_redirect = True
            headers = {"Location": "http://127.0.0.1:9/secret.gif"}
            url = "http://example.com/anim.gif"

            def close(self):
                return None

        def _resolve(host):
            if host == "example.com":
                return {ipaddress.ip_address("93.184.216.34")}
            return {ipaddress.ip_address("127.0.0.1")}

        with mock.patch.object(outbound, "_resolved_addresses", side_effect=_resolve), \
             mock.patch.object(outbound.requests, "request", return_value=_Redirect()):
            with self.assertRaises(ValueError):
                outbound.checked_get("http://example.com/anim.gif")


class _GifHandler(BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):  # pragma: no cover - appelé seulement si la garde échoue
        type(self).hits += 1
        self.send_response(200)
        self.send_header("Content-Type", "image/gif")
        self.end_headers()
        self.wfile.write(b"GIF89a")

    def log_message(self, *args):
        return


class GifResolverRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-outbound-")
        cls._orig_db_path = getattr(__import__("models"), "DB_PATH", None)
        import models

        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()
        with mock.patch("sync_worker.start_sync_worker", return_value=None), \
             mock.patch("sync_worker.stop_sync_worker", return_value=None):
            import app as app_module

            app_module.app.config["TESTING"] = True
            app_module._db_initialized = True
            cls.client = app_module.app.test_client()

    def setUp(self):
        _GifHandler.hits = 0
        self.server = HTTPServer(("127.0.0.1", 0), _GifHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_local_url_is_refused_without_request(self):
        response = self.client.get(
            f"/api/gif/resolve?url=http://127.0.0.1:{self.port}/anim.gif"
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(_GifHandler.hits, 0, "la requête interne a été émise")


if __name__ == "__main__":
    unittest.main()
