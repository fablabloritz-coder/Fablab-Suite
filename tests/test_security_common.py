"""Tests du socle HTTP commun : CSRF, en-têtes de sécurité et robots.txt."""

import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "FabHome") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "FabHome"))

from flask import Flask, jsonify, render_template_string  # noqa: E402

from fabsuite_core.auth import init_admin_auth  # noqa: E402


class SecurityCommonTests(unittest.TestCase):
    def _app(self, testing=False, exempt=()):
        app = Flask(__name__)
        app.secret_key = "common-security-test-secret-0123456789abcdef"
        app.config["TESTING"] = testing

        @app.route("/")
        def index():
            return "ok"

        @app.route("/form-page")
        def form_page():
            return render_template_string("{{ csrf_token() }}")

        @app.route("/form", methods=["POST"])
        def form():
            return "ok"

        @app.route("/api", methods=["POST"])
        def api():
            return jsonify(ok=True)

        @app.route("/exempt", methods=["POST"])
        def exempt_endpoint():
            return "ok"

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        init_admin_auth(
            app,
            data_dir=self._tmp.name,
            app_name="securitytest",
            csrf_exempt_endpoints=exempt,
        )
        return app

    def _client(self, **kwargs):
        client = self._app(**kwargs).test_client()
        return client

    def _token(self, client):
        page = client.get("/form-page")
        self.assertEqual(page.status_code, 200)
        match = re.search(r"([0-9a-f]{64})", page.get_data(as_text=True))
        self.assertIsNotNone(match, "jeton CSRF absent du rendu")
        return match.group(1)

    def test_robots_txt_interdit_l_indexation(self):
        client = self._client()
        response = client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/plain")
        self.assertIn("Disallow: /", response.get_data(as_text=True))

    def test_les_reponses_portent_les_entetes_communs(self):
        client = self._client()
        response = client.get("/")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(
            response.headers["Referrer-Policy"], "strict-origin-when-cross-origin"
        )
        self.assertIn("frame-ancestors 'self'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")

    def test_ecriture_sans_jeton_refusee_avec_cookie(self):
        client = self._client()
        self._token(client)
        response = client.post("/form")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Formulaire expiré", response.get_data(as_text=True))

    def test_ecriture_avec_jeton_de_formulaire_acceptee(self):
        client = self._client()
        token = self._token(client)
        response = client.post("/form", data={"_csrf_token": token})
        self.assertEqual(response.status_code, 200)

    def test_ecriture_avec_en_tete_csrf_acceptee(self):
        client = self._client()
        token = self._token(client)
        response = client.post("/form", headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)

    def test_api_refuse_le_jeton_manquant_en_json(self):
        client = self._client()
        self._token(client)
        response = client.post("/api")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json(), {"error": "Jeton CSRF manquant ou invalide"})

    def test_ecriture_sans_cookie_refusee(self):
        # Une ecriture publique ne doit pas etre declenchable depuis un autre
        # site : l'absence de cookie n'est pas une autorisation.
        client = self._client()
        response = client.post("/form")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Formulaire expiré", response.get_data(as_text=True))

    def test_mode_test_desactive_le_controle(self):
        client = self._client(testing=True)
        self._token(client)
        self.assertEqual(client.post("/form").status_code, 200)

    def test_endpoint_exempte_accepte_sans_jeton(self):
        # Seules les integrations techniques explicitement listees echappent
        # au controle, y compris sans cookie.
        client = self._client(exempt={"exempt_endpoint"})
        self.assertEqual(client.post("/exempt").status_code, 200)

    def test_origines_parentes_configurables(self):
        client = self._client()
        client.application.config["FRAME_ANCESTORS"] = (
            "http://127.0.0.1:5580",
        )
        response = client.get("/")
        self.assertIn(
            "http://127.0.0.1:5580",
            response.headers["Content-Security-Policy"],
        )
        self.assertNotIn("X-Frame-Options", response.headers)


if __name__ == "__main__":
    unittest.main()
