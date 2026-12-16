"""FabHome — une erreur interne ne renvoie pas son détail au navigateur.

Le message technique (chemin, SQL, valeur de réglage) reste dans le journal
du serveur ; la réponse HTTP reste générique.
"""

import glob
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class ErrorMessageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-errors-")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    def test_profile_creation_error_hides_details(self):
        marker = "LEAK-/srv/fablab/secret-db.sqlite"
        with patch("models.create_profile", side_effect=RuntimeError(marker)):
            response = self.client.post("/api/profiles", json={"name": "Test"})
        self.assertEqual(response.status_code, 500)
        body = response.get_data(as_text=True)
        self.assertNotIn(marker, body)
        self.assertNotIn("secret-db.sqlite", body)
        self.assertIn("Erreur interne", body)

    def test_refresh_error_hides_details_and_logs_them(self):
        import models as fabhome_models

        app_id = fabhome_models.create_suite_app(
            "http://appli-test.local:5000",
            {"app": "appli-test", "name": "Appli test", "version": "1.0.0"})
        marker = "LEAK-connection-refused-10.1.2.3"
        try:
            with patch(
                "routes.api_suite._fetch_manifest",
                side_effect=RuntimeError(marker),
            ), self.assertLogs("routes.api_suite", level="WARNING") as logs:
                response = self.client.post("/api/suite/apps/refresh")
        finally:
            fabhome_models.delete_suite_app(app_id)

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertNotIn(marker, body)
        self.assertNotIn("10.1.2.3", body)
        self.assertIn("Application injoignable", body)
        self.assertTrue(
            any(marker in line for line in logs.output),
            "le détail technique doit rester dans le journal serveur")

    def test_register_and_test_url_hide_details(self):
        marker = "LEAK-socket-timeout-192.168.77.9"

        with patch(
            "routes.api_suite.outbound.url_error", return_value=None,
        ), patch(
            "routes.api_suite._fetch_manifest",
            side_effect=RuntimeError(marker),
        ), self.assertLogs("routes.api_suite", level="WARNING") as logs:
            registered = self.client.post(
                "/api/suite/apps", json={"url": "http://appli-test.local:5000"})
        self.assertEqual(registered.status_code, 400)
        body = registered.get_data(as_text=True)
        self.assertNotIn(marker, body)
        self.assertIn("Application injoignable", body)
        self.assertTrue(any(marker in line for line in logs.output))

        with patch(
            "routes.api_suite.outbound.url_error", return_value=None,
        ), patch(
            "routes.api_suite._check_health_endpoint",
            side_effect=RuntimeError(marker),
        ), self.assertLogs("routes.api_suite", level="WARNING") as logs:
            tested = self.client.post(
                "/api/suite/test-url", json={"url": "http://appli-test.local:5000"})
        self.assertEqual(tested.status_code, 502)
        body = tested.get_data(as_text=True)
        self.assertNotIn(marker, body)
        self.assertIn("Application injoignable", body)
        self.assertTrue(any(marker in line for line in logs.output))

    def test_api_405_and_400_are_json(self):
        refused = self.client.get("/api/suite/apps/refresh")
        self.assertEqual(refused.status_code, 405)
        self.assertEqual(
            refused.get_json(), {"error": "Méthode non autorisée"})

        invalid = self.client.post(
            "/api/suite/apps", data="{pas du json",
            content_type="application/json")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.get_json(), {"error": "Requête invalide"})

    def test_no_route_echoes_exception_text(self):
        offenders = []
        for path in glob.glob(os.path.join(_APP_DIR, "routes", "*.py")):
            with open(path, encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    if "Erreur: {str(e)}" in line or "error=str(e)), 500" in line:
                        offenders.append(f"{os.path.basename(path)}:{number}")
        self.assertEqual(offenders, [], "détail d'exception renvoyé au client")


if __name__ == "__main__":
    unittest.main()
