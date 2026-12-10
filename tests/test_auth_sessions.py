"""Tests de révocation et d'expiration des sessions communes.

`session_version` est additif : un fichier historique sans champ vaut 0. Un
reset CLI (ou un changement de mot de passe) incrémente la version et les
cookies plus anciens sont détruits au premier appel.

L'expiration par inactivité (`FABSUITE_SESSION_IDLE_MINUTES`, 30 minutes par
defaut, 0 pour désactiver) ferme la session d'un poste resté sans activité.
"""

import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FABHOME = os.path.join(ROOT, "FabHome")
sys.path.insert(0, FABHOME)
try:
    from fabsuite_core.auth import admin_required, init_admin_auth  # noqa: E402
finally:
    # FabHome/tests est un paquet regulier : le laisser dans sys.path masquerait
    # le paquet `tests` racine importe par test_backup_states_js.
    try:
        sys.path.remove(FABHOME)
    except ValueError:
        pass

from flask import Flask, request  # noqa: E402


class SessionVersionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "session-version-test-secret-0123456789"
        self.app.config["TESTING"] = True

        @self.app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        init_admin_auth(
            self.app, data_dir=self._tmp.name, app_name="sessiontest"
        )
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["must_change_password"] = False
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _client(self):
        return self.app.test_client()

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _data_path(self):
        return os.path.join(self._tmp.name, "admin_auth.json")

    def _bump(self):
        with open(self._data_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = int(data.get("session_version", 0)) + 1
        with open(self._data_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _audit_events(self):
        with open(
            os.path.join(self._tmp.name, "audit.log"), encoding="utf-8"
        ) as handle:
            return [json.loads(line)["event"] for line in handle if line.strip()]

    def test_fichier_initial_porte_la_version_zero(self):
        self._login(self._client())
        with open(self._data_path(), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["session_version"], 0)

    def test_un_fichier_sans_version_reste_lisible(self):
        with open(self._data_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        data.pop("session_version")
        with open(self._data_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

        client = self._client()
        self._login(client)
        with client.session_transaction() as session:
            self.assertEqual(session["session_version"], 0)
        # Le changement de mot de passe incrémente depuis 0.
        response = client.post(
            "/admin/password",
            data={
                "current_password": "1234",
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(response.status_code, 302)
        with open(self._data_path(), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["session_version"], 1)

    def test_bump_externe_revoque_le_cookie_et_audite(self):
        client = self._client()
        self._login(client)
        self._bump()

        response = client.get("/secret")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        with client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))
        self.assertIn("session_revoked", self._audit_events())

    def test_changement_de_mot_de_passe_garde_la_session_courante(self):
        client = self._client()
        self._login(client)
        response = client.post(
            "/admin/password",
            data={
                "current_password": "1234",
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(response.status_code, 302)
        with client.session_transaction() as session:
            self.assertEqual(session["session_version"], 1)
        self.assertEqual(client.get("/secret").status_code, 200)
        with open(self._data_path(), encoding="utf-8") as handle:
            self.assertTrue(json.load(handle)["must_change_password"] is False)

    def test_changement_de_mot_de_passe_revoque_les_autres_navigateurs(self):
        premier = self._client()
        second = self._client()
        self._login(premier)
        self._login(second)
        self.assertEqual(second.get("/secret").status_code, 200)

        response = premier.post(
            "/admin/password",
            data={
                "current_password": "1234",
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(premier.get("/secret").status_code, 200)

        response = second.get("/secret")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        self.assertIn("session_revoked", self._audit_events())


class SessionIdleTests(unittest.TestCase):
    """Expiration après inactivité : refus, acceptation, désactivation."""

    ENV = "FABSUITE_SESSION_IDLE_MINUTES"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "session-idle-test-secret-0123456789"
        self.app.config["TESTING"] = True

        @self.app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        @self.app.route("/api/secret")
        @admin_required
        def api_secret():
            return "ok"

        init_admin_auth(self.app, data_dir=self._tmp.name, app_name="idletest")
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["must_change_password"] = False
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _age_session(self, client, seconds):
        """Recule l'heure de dernière activité du cookie de test."""
        with client.session_transaction() as session:
            session["last_activity"] = time.time() - seconds

    def _audit_events(self):
        path = os.path.join(self._tmp.name, "audit.log")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line)["event"] for line in handle if line.strip()]

    def test_session_inactive_est_refusee(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)

            response = client.get("/secret")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/login", location)
        self.assertIn("session=expired", location)
        self.assertIn("next=/secret", location)
        with client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))
        self.assertIn("session_expired_idle", self._audit_events())

        page = client.get(location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(
            "Session expirée après inactivité. Reconnectez-vous.",
            page.get_data(as_text=True),
        )

    def test_session_active_est_acceptee_et_ravivee(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 10 * 60)

            response = client.get("/secret")
            self.assertEqual(response.status_code, 200)
            with client.session_transaction() as session:
                self.assertGreater(session["last_activity"], time.time() - 60)

    def test_valeur_zero_desactive_l_expiration(self):
        with patch.dict(os.environ, {self.ENV: "0"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 12 * 3600)

            self.assertEqual(client.get("/secret").status_code, 200)

    def test_fichier_statique_ne_ravive_pas_la_session(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)
            self.assertIn(client.get("/static/absent.css").status_code, (404,))
            response = client.get("/secret")

        self.assertEqual(response.status_code, 302)
        self.assertIn("session=expired", response.headers["Location"])

    def test_api_expiree_repond_401_json(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)
            response = client.get("/api/secret")

        self.assertEqual(response.status_code, 401)
        payload = response.get_json()
        self.assertEqual(
            payload["error"], "Session expirée après inactivité. Reconnectez-vous."
        )
        self.assertIn("/admin/login", payload["login_url"])

    def test_next_externe_jamais_suivi(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)
            client.get("/secret")
            response = client.post(
                "/admin/login",
                data={
                    "username": "admin",
                    "password": "1234",
                    "next": "https://exemple.test/piege",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")


class ProxySupportTests(unittest.TestCase):
    """Reverse proxy de confiance : en-têtes X-Forwarded-* et cookie Secure."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def _app(self):
        app = Flask(__name__)
        app.secret_key = "proxy-test-secret-0123456789abcdef"
        app.config["TESTING"] = True

        @app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        @app.route("/scheme")
        def scheme():
            return "%s %s" % (request.is_secure, request.remote_addr)

        init_admin_auth(app, data_dir=self._tmp.name, app_name="proxytest")
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["must_change_password"] = False
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        return app

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(response.status_code, 302)

    def _get(self, client, path, peer, proto="https", forwarded="203.0.113.9"):
        return client.get(
            path,
            headers={"X-Forwarded-Proto": proto,
                     "X-Forwarded-For": forwarded},
            environ_overrides={"REMOTE_ADDR": peer},
        )

    def test_sans_proxy_declare_rien_ne_change(self):
        app = self._app()
        client = app.test_client()
        self._login(client)
        response = self._get(client, "/secret", "192.168.1.50")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Secure", response.headers.get("Set-Cookie", ""))
        self.assertEqual(self._get(client, "/scheme", "192.168.1.50").data,
                         b"False 192.168.1.50")

    def test_proxy_de_confiance_force_https_et_cookie_secure(self):
        with patch.dict(os.environ, {"TRUSTED_PROXIES": "172.28.0.0/16"}):
            app = self._app()
            client = app.test_client()
            self._login(client)
            response = self._get(client, "/secret", "172.28.0.2")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Secure", response.headers.get("Set-Cookie", ""))
            self.assertEqual(
                self._get(client, "/scheme", "172.28.0.2").data,
                b"True 203.0.113.9",
            )

    def test_pair_hors_reseau_de_confiance_non_cru(self):
        with patch.dict(os.environ, {"TRUSTED_PROXIES": "172.28.0.0/16"}):
            app = self._app()
            client = app.test_client()
            self._login(client)
            response = self._get(client, "/secret", "192.168.1.50")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("Secure", response.headers.get("Set-Cookie", ""))
            self.assertEqual(
                self._get(client, "/scheme", "192.168.1.50").data,
                b"False 192.168.1.50",
            )

    def test_entree_illisible_ignoree(self):
        with patch.dict(os.environ, {"TRUSTED_PROXIES": "pas-un-reseau"}):
            app = self._app()
            client = app.test_client()
            self._login(client)
            self.assertEqual(
                self._get(client, "/scheme", "172.28.0.2").data,
                b"False 172.28.0.2",
            )


if __name__ == "__main__":
    unittest.main()
