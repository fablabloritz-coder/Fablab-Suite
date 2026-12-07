"""FabBoard — le résolveur de GIF ne doit pas servir de proxy interne (SSRF).

Une URL fournie par l'interface ne doit jamais joindre le loopback, le LAN ou
les métadonnées cloud, et une redirection ne doit pas contourner ce refus.
L'adresse validée est épinglée pour la connexion réelle : un domaine public qui
résout vers le LAN au second appel ne peut pas être joint (DNS rebinding).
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

PUBLIC = ipaddress.ip_address("93.184.216.34")


class _FakeResponse:
    def __init__(self, status=200, headers=None, body=b"GIF89a",
                 redirect=False, location=None):
        self.status_code = status
        self.headers = dict(headers or {})
        if location:
            self.headers["Location"] = location
        self.is_redirect = redirect
        self._body = body

    def iter_content(self, size):
        for start in range(0, len(self._body), size):
            yield self._body[start:start + size]

    def close(self):
        return None


class _FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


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

    def test_invalid_port_refused(self):
        self.assertEqual(
            outbound.url_error("http://example.com:abc/anim.gif"),
            "URL HTTP(S) invalide")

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
            return_value={PUBLIC},
        ):
            self.assertIsNone(outbound.url_error("https://example.com/anim.gif"))

    def test_private_host_is_refused_without_request(self):
        with mock.patch.object(
            outbound, "_resolved_addresses",
            return_value={ipaddress.ip_address("192.168.1.20")},
        ), mock.patch.object(
            outbound, "_perform",
            side_effect=AssertionError("ne doit pas être appelé"),
        ):
            with self.assertRaises(ValueError):
                outbound.checked_get("http://nas.local/anim.gif")

    def test_public_name_resolving_to_internal_is_refused(self):
        """Un domaine public qui résout vers le LAN/loopback/métadonnées."""
        for target in (
            "127.0.0.1", "169.254.169.254", "10.1.2.3",
            # CGNAT (dont métadonnées Alibaba) et site-local IPv6 : ni
            # ``is_private`` ni ``is_reserved`` ne les couvrent.
            "100.100.100.200", "100.64.0.1", "fec0::1",
        ):
            with self.subTest(target=target), \
                 mock.patch.object(
                     outbound, "_resolved_addresses",
                     return_value={ipaddress.ip_address(target)},
                 ), \
                 mock.patch.object(
                     outbound, "_perform",
                     side_effect=AssertionError("la requête interne est partie"),
                 ):
                with self.assertRaises(ValueError):
                    outbound.checked_get("http://public.example/anim.gif")

    def test_resolution_is_done_once_and_the_address_is_pinned(self):
        """DNS rebinding : la seconde résolution renverrait 127.0.0.1."""
        calls = []

        def resolving(host):
            calls.append(host)
            if len(calls) == 1:
                return {PUBLIC}
            return {ipaddress.ip_address("127.0.0.1")}

        seen = []

        def perform(method, parsed, address, headers, timeout):
            seen.append(address)
            return _FakeResponse(), _FakeSession()

        with mock.patch.object(
            outbound, "_resolved_addresses", side_effect=resolving,
        ), mock.patch.object(outbound, "_perform", side_effect=perform):
            response = outbound.checked_get("http://example.com/anim.gif")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, ["example.com"], "résolution faite deux fois")
        self.assertEqual(seen, [PUBLIC], "connexion hors adresse validée")

    def test_redirect_to_internal_is_refused(self):
        def resolving(host):
            if host == "example.com":
                return {PUBLIC}
            return {ipaddress.ip_address("127.0.0.1")}

        seen = []

        def perform(method, parsed, address, headers, timeout):
            seen.append((parsed.hostname, address))
            return _FakeResponse(
                status=302, redirect=True,
                location="http://internal.test/secret.gif"), _FakeSession()

        with mock.patch.object(
            outbound, "_resolved_addresses", side_effect=resolving,
        ), mock.patch.object(outbound, "_perform", side_effect=perform):
            with self.assertRaises(ValueError):
                outbound.checked_get("http://example.com/anim.gif")

        self.assertEqual(seen, [("example.com", PUBLIC)])

    def test_redirect_to_public_is_followed(self):
        def resolving(host):
            if host == "example.com":
                return {PUBLIC}
            return {ipaddress.ip_address("93.184.216.35")}

        seen = []

        def perform(method, parsed, address, headers, timeout):
            seen.append((parsed.hostname, address))
            if len(seen) == 1:
                return _FakeResponse(
                    status=302, redirect=True,
                    location="http://cdn.example/anim.gif"), _FakeSession()
            return _FakeResponse(
                headers={"Content-Type": "image/gif"}), _FakeSession()

        with mock.patch.object(
            outbound, "_resolved_addresses", side_effect=resolving,
        ), mock.patch.object(outbound, "_perform", side_effect=perform):
            response = outbound.checked_get("http://example.com/anim.gif")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.url, "http://cdn.example/anim.gif")
        self.assertEqual(
            seen,
            [("example.com", PUBLIC),
             ("cdn.example", ipaddress.ip_address("93.184.216.35"))])

    def test_pinned_netloc_keeps_ipv6_brackets_and_port(self):
        parsed = outbound.normalize_http_url("https://example.com:8443/a.gif")
        self.assertEqual(
            outbound._pinned_netloc(parsed, ipaddress.ip_address("2001:db8::1")),
            "[2001:db8::1]:8443")
        plain = outbound.normalize_http_url("https://example.com/a.gif")
        self.assertEqual(
            outbound._pinned_netloc(plain, ipaddress.ip_address("2001:db8::1")),
            "[2001:db8::1]")

    def test_pinned_adapter_keeps_tls_hostname(self):
        adapter = outbound._PinnedAdapter("example.com", tls=True)
        pool = adapter.poolmanager.connection_from_url(
            "https://93.184.216.34/anim.gif")
        self.assertEqual(pool.conn_kw.get("server_hostname"), "example.com")
        self.assertEqual(pool.assert_hostname, "example.com")

    def test_request_reaches_pinned_address_with_original_host(self):
        """La connexion part vers l'IP validée, le Host reste le domaine."""
        handler = _HostHandler
        handler.hosts = []
        server = HTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.object(
                outbound, "_resolved_addresses",
                return_value={ipaddress.ip_address("127.0.0.1")},
            ):
                response = outbound.checked_get(
                    f"http://public.example:{port}/anim.gif",
                    allow_loopback=True,
                )
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.url, f"http://public.example:{port}/anim.gif")
        self.assertEqual(handler.hosts, [f"public.example:{port}"])


class _HostHandler(BaseHTTPRequestHandler):
    hosts = []

    def do_GET(self):  # pragma: no cover - appelé par le test d'épinglage
        type(self).hosts.append(self.headers.get("Host"))
        self.send_response(200)
        self.send_header("Content-Type", "image/gif")
        self.end_headers()
        self.wfile.write(b"GIF89a")

    def log_message(self, *args):
        return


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
