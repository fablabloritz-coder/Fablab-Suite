"""Tests FabHome : garde-fous des requêtes HTTP sortantes."""

import os
import shutil
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class _FakeResponse:
    def __init__(self, body=b"{}"):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        if size is None or size < 0:
            return self.body
        return self.body[:size]


class FabHomeOutboundSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-outbound-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(
            cls._tmpdir, "fabhome_outbound.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

        from routes import outbound

        cls.outbound = outbound

    @classmethod
    def tearDownClass(cls):
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_tls_verifie_par_defaut(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FABHOME_ALLOW_INSECURE_TLS", None)
            context = self.outbound.ssl_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_tls_non_verifie_sur_opt_in(self):
        with patch.dict(os.environ, {"FABHOME_ALLOW_INSECURE_TLS": "1"}):
            context = self.outbound.ssl_context()
        self.assertEqual(context.verify_mode, ssl.CERT_NONE)
        self.assertFalse(context.check_hostname)

    def test_metadonnees_cloud_refusees(self):
        error = self.outbound.url_error("http://169.254.169.254/latest/meta-data")
        self.assertIn("métadonnées", error)

    def test_loopback_refuse_par_defaut(self):
        self.assertIn(
            "loopback", self.outbound.url_error("http://127.0.0.1:3001"))

    def test_plage_privee_autorisee(self):
        self.assertIsNone(self.outbound.url_error("http://192.168.1.10:3001"))

    def test_plage_privee_refusee_si_desactivee(self):
        self.assertIn(
            "privée",
            self.outbound.url_error(
                "http://10.0.0.5", allow_private=False))

    def test_schemas_non_http_refuses(self):
        for url in ("file:///etc/passwd", "gopher://example.test/",
                    "ftp://example.test/"):
            with self.subTest(url=url):
                self.assertEqual(
                    self.outbound.url_error(url), "URL HTTP(S) invalide")

    def test_test_url_accepte_un_401_comme_app_qui_repond(self):
        from urllib.error import HTTPError

        erreur = HTTPError(
            "http://appli.test:5590/api/fabsuite/health",
            401, "Unauthorized", {}, None)
        with patch("routes.api_suite.outbound.url_error", return_value=None), \
                patch("routes.api_suite.outbound.open_checked",
                      side_effect=erreur):
            response = self.admin.post(
                "/api/suite/test-url",
                json={"url": "http://appli.test:5590"})
        self.assertEqual(response.status_code, 200,
                         response.get_data(as_text=True))
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["endpoint"], "/api/fabsuite/health")

    def test_test_url_refuse_metadata_sans_appel(self):
        with patch("routes.api_suite._check_health_endpoint") as check:
            response = self.admin.post(
                "/api/suite/test-url",
                json={"url": "http://169.254.169.254/"})
        self.assertEqual(response.status_code, 400)
        check.assert_not_called()

    def test_enregistrement_refuse_metadata_sans_appel(self):
        with patch("routes.api_suite._fetch_manifest") as fetch:
            response = self.admin.post(
                "/api/suite/apps",
                json={"url": "http://169.254.169.254/"})
        self.assertEqual(response.status_code, 400)
        fetch.assert_not_called()

    def test_favicon_refuse_metadata_sans_appel(self):
        with patch("routes.favicon.urlopen") as fetch:
            response = self.app.test_client().get(
                "/api/favicon?url=http://169.254.169.254/")
        self.assertEqual(response.status_code, 400)
        fetch.assert_not_called()

    def test_proxy_service_refuse_metadata_sans_appel(self):
        service_id = self.models.create_service(
            "Metadata", "generic", "http://169.254.169.254/")
        try:
            with patch("routes.api_services.urlopen") as fetch:
                response = self.app.test_client().get(
                    f"/api/services/{service_id}/proxy")
            self.assertEqual(response.status_code, 400)
            fetch.assert_not_called()
        finally:
            self.models.delete_service(service_id)

    def test_reponse_trop_volumineuse_refusee(self):
        with self.assertRaises(ValueError):
            self.outbound.read_limited(_FakeResponse(b"x" * 11), 10)

    def test_cert_none_seulement_dans_outbound(self):
        routes_dir = os.path.join(_APP_DIR, "routes")
        offenders = []
        for name in sorted(os.listdir(routes_dir)):
            if not name.endswith(".py") or name == "outbound.py":
                continue
            with open(os.path.join(routes_dir, name), encoding="utf-8") as handle:
                if "CERT_NONE" in handle.read():
                    offenders.append(name)
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
