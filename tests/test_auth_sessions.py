"""Tests de révocation des sessions du socle d'authentification commun.

`session_version` est additif : un fichier historique sans champ vaut 0. Un
reset CLI (ou un changement de mot de passe) incrémente la version et les
cookies plus anciens sont détruits au premier appel.
"""

import json
import os
import sys
import tempfile
import unittest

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

from flask import Flask  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
