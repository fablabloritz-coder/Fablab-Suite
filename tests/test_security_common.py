"""Tests du socle HTTP commun : CSRF, en-têtes de sécurité et robots.txt."""

import json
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

        @app.route("/admin/settings", methods=["POST"])
        def admin_settings():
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

    def _page_token(self, client, path):
        page = client.get(path)
        self.assertEqual(page.status_code, 200)
        match = re.search(
            r'name="_csrf_token" value="([0-9a-f]{64})"',
            page.get_data(as_text=True),
        )
        self.assertIsNotNone(match, "jeton CSRF absent de la page")
        return match.group(1)

    def _audit_entries(self, client):
        path = client.application.extensions["fabsuite_audit"].path
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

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

    def test_journal_audit_login_mot_de_passe_et_ecriture_admin(self):
        client = self._client()
        login_token = self._page_token(client, "/admin/login")

        wrong = client.post(
            "/admin/login",
            data={
                "_csrf_token": login_token,
                "username": "admin",
                "password": "mauvais-secret",
            },
        )
        self.assertEqual(wrong.status_code, 200)

        success = client.post(
            "/admin/login",
            data={
                "_csrf_token": login_token,
                "username": "admin",
                "password": "1234",
            },
        )
        self.assertEqual(success.status_code, 302)
        self.assertIn("/admin/password", success.headers["Location"])

        # Mode SSO : changement local sans l'agent des cinq applications.
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        self.addCleanup(os.environ.pop, "FABSUITE_OIDC_ENABLED", None)
        password_token = self._page_token(client, "/admin/password")
        changed = client.post(
            "/admin/password",
            data={
                "_csrf_token": password_token,
                "current_password": "1234",
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(changed.status_code, 200)
        self.assertIn("Mot de passe enregistré", changed.get_data(as_text=True))

        settings_token = self._token(client)
        settings = client.post(
            "/admin/settings",
            data={"_csrf_token": settings_token},
        )
        self.assertEqual(settings.status_code, 200)
        client.get("/admin/logout")

        entries = self._audit_entries(client)
        self.assertEqual(
            [entry["event"] for entry in entries],
            [
                "login_failure",
                "login_success",
                "password_change",
                "admin_write",
                "logout",
            ],
        )
        self.assertTrue(all(entry["app"] == "securitytest" for entry in entries))
        self.assertTrue(all(entry["ip"] for entry in entries))

        path = client.application.extensions["fabsuite_audit"].path
        with open(path, encoding="utf-8") as handle:
            raw = handle.read()
        for secret in ("mauvais-secret", "1234", "nouveaupass"):
            self.assertNotIn(secret, raw)
        if os.name == "posix":
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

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
