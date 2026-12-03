"""Tests du jeton CSRF, des pages d'erreur et des en-tetes HTTP FabInventory."""

import os
import re
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-csrf-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "csrf-tests-0123456789abcdef0123456789abcdef"
os.environ["ADMIN_PASSWORD"] = "csrf-test-password"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import reset_temp_db  # noqa: E402
from app import app, init_db  # noqa: E402


class CsrfProtectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Le controle CSRF est desactive en mode TESTING : ces tests doivent
        # l'exercer comme en production.
        app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)

    @classmethod
    def tearDownClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)

    def _token(self):
        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        match = re.search(
            r'name="_csrf_token" value="([0-9a-f]{64})"',
            page.get_data(as_text=True),
        )
        self.assertIsNotNone(match, "jeton CSRF absent du formulaire de connexion")
        return match.group(1)

    def test_le_formulaire_de_connexion_porte_un_jeton(self):
        token = self._token()
        self.assertEqual(len(token), 64)

    def test_connexion_sans_jeton_refusee(self):
        self.client.get("/admin/login")
        response = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "csrf-test-password"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("Formulaire expiré", response.get_data(as_text=True))

    def test_connexion_avec_jeton_acceptee(self):
        token = self._token()
        response = self.client.post(
            "/admin/login",
            data={
                "username": "admin",
                "password": "csrf-test-password",
                "_csrf_token": token,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/admin/")

    def test_ecriture_api_sans_jeton_refusee_en_json(self):
        self._token()
        response = self.client.post(
            "/api/flag", json={"master_id": 1, "name": "Firefox"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.get_json(), {"error": "Jeton CSRF manquant ou invalide"}
        )

    def test_les_entetes_et_robots_sont_presents(self):
        response = self.client.get("/")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")

        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        self.assertIn("Disallow: /", robots.get_data(as_text=True))

    def test_page_404_personnalisee(self):
        response = self.client.get("/cette-page-n-existe-pas")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Page introuvable", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
