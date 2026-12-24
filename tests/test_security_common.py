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
from werkzeug.security import generate_password_hash  # noqa: E402

from fabsuite_core.auth import (  # noqa: E402
    AdminAuth,
    empreinte_reprise,
    init_admin_auth,
    reprise_correspond,
)

TEST_PASSWORD = "Test-Local-2026!"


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

        @app.route("/script-page")
        def script_page():
            return render_template_string("{{ csrf_script }}")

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
        ok, message = app.extensions["fabsuite_auth"].reset_password(
            TEST_PASSWORD
        )
        self.assertTrue(ok, message)
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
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
                "password": TEST_PASSWORD,
            },
        )
        self.assertEqual(success.status_code, 302)
        self.assertEqual(success.headers["Location"], "/")

        # Mode SSO : changement local sans l'agent des cinq applications.
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        self.addCleanup(os.environ.pop, "FABSUITE_OIDC_ENABLED", None)
        password_token = self._page_token(client, "/admin/password")
        changed = client.post(
            "/admin/password",
            data={
                "_csrf_token": password_token,
                "current_password": TEST_PASSWORD,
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
        for secret in ("mauvais-secret", TEST_PASSWORD, "nouveaupass"):
            self.assertNotIn(secret, raw)
        if os.name == "posix":
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_jeton_csrf_frais_apres_expiration_de_session(self):
        # Page restee ouverte : le cookie de session expire, l'ancien jeton de
        # page est refuse, un jeton frais permet de rejouer l'ecriture.
        client = self._client()
        ancien = self._token(client)
        client.delete_cookie("fabsuite_securitytest_session")
        refuse = client.post("/api", headers={"X-CSRF-Token": ancien})
        self.assertEqual(refuse.status_code, 403)
        self.assertEqual(
            refuse.get_json(), {"error": "Jeton CSRF manquant ou invalide"}
        )

        frais = client.get("/admin/csrf-token")
        self.assertEqual(frais.status_code, 200)
        self.assertEqual(frais.headers.get("Cache-Control"), "no-store")
        jeton = frais.get_json()["csrf_token"]
        self.assertRegex(jeton, r"^[0-9a-f]{64}$")
        self.assertNotEqual(jeton, ancien)
        self.assertIn("Set-Cookie", frais.headers)

        # L'ancien jeton reste refuse sur la nouvelle session.
        encore = client.post("/api", headers={"X-CSRF-Token": ancien})
        self.assertEqual(encore.status_code, 403)
        accepte = client.post("/api", headers={"X-CSRF-Token": jeton})
        self.assertEqual(accepte.status_code, 200)

    def test_pages_de_connexion_et_script_renouvellent_le_jeton(self):
        client = self._client()
        script = client.get("/script-page").get_data(as_text=True)
        self.assertIn("/admin/csrf-token", script)
        self.assertIn("X-CSRF-Token", script)
        page = client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("name=\"_csrf_token\"", html)
        self.assertIn("/admin/csrf-token", html)
        for path, session_data in (
            ("/admin/password", {"admin_logged_in": True, "must_change_password": True}),
            ("/admin/unlock", {"admin_logged_in": True}),
        ):
            with self.subTest(path=path):
                authed = self._client()
                with authed.session_transaction() as session:
                    session.update(session_data)
                page = authed.get(path)
                self.assertEqual(page.status_code, 200)
                html = page.get_data(as_text=True)
                self.assertIn("name=\"_csrf_token\"", html)
                self.assertIn("/admin/csrf-token", html)

    def test_jeton_frais_servi_meme_si_changement_de_mot_de_passe_requis(self):
        client = self._client()
        with client.session_transaction() as session:
            session["must_change_password"] = True
        response = client.get(
            "/admin/csrf-token", headers={"Accept": "application/json"}
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertRegex(response.get_json()["csrf_token"], r"^[0-9a-f]{64}$")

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


class MotDePasseHachageTests(unittest.TestCase):
    """Hachage des mots de passe : reprise et migration d'ancien format."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = AdminAuth(self._tmp.name)
        ok, message = self.store.reset_password(TEST_PASSWORD)
        self.assertTrue(ok, message)
        with open(self.store.path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(self.store.path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _donnees(self):
        with open(self.store.path, encoding="utf-8") as handle:
            return json.load(handle)

    def _remplacer_empreinte(self, empreinte):
        donnees = self._donnees()
        donnees["password_hash"] = empreinte
        with open(self.store.path, "w", encoding="utf-8") as handle:
            json.dump(donnees, handle)

    def test_empreinte_de_reprise_est_un_vrai_hachage(self):
        empreinte = empreinte_reprise("nouveaupass")
        self.assertTrue(empreinte.startswith("scrypt:"))
        self.assertNotIn("nouveaupass", empreinte)
        self.assertTrue(reprise_correspond({"hash": empreinte}, "nouveaupass"))
        self.assertFalse(reprise_correspond({"hash": empreinte}, "autre"))

    def test_ancien_format_de_reprise_refuse(self):
        # L'ancien SHA-256 sans sel ne peut plus etre verifie : la reprise est
        # refusee et la personne recommence le changement.
        self.assertFalse(reprise_correspond({"hash": "a" * 64}, "nouveaupass"))
        self.assertFalse(reprise_correspond({"hash": ""}, "nouveaupass"))
        self.assertFalse(reprise_correspond({}, "nouveaupass"))

    def test_ancienne_methode_acceptee_puis_reenregistree(self):
        self._remplacer_empreinte(
            generate_password_hash("ancien-pass", method="pbkdf2:sha256")
        )
        self.assertTrue(self._donnees()["password_hash"].startswith("pbkdf2:"))
        self.assertTrue(self.store.verify("admin", "ancien-pass"))
        self.assertTrue(self._donnees()["password_hash"].startswith("scrypt:"))
        self.assertTrue(self.store.verify("admin", "ancien-pass"))
        self.assertEqual(self.store.session_version(), 0)

    def test_mauvais_mot_de_passe_ne_reecrit_pas_l_empreinte(self):
        ancienne = generate_password_hash("ancien-pass", method="pbkdf2:sha256")
        self._remplacer_empreinte(ancienne)
        self.assertFalse(self.store.verify("admin", "faux"))
        self.assertEqual(self._donnees()["password_hash"], ancienne)


if __name__ == "__main__":
    unittest.main()
