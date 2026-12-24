"""Non-regression : jeton CSRF autonome sur une page restee ouverte.

Un ecran TV FabBoard reste allume des jours : le cookie de session expire
pendant que la page est ouverte, l'ancien jeton CSRF ne correspond plus et les
rendus de widgets en POST prennent 403. La page demande alors un jeton frais a
``/admin/csrf-token`` et rejoue ses appels. Meme socle pour /slides, la
connexion et le deverrouillage.
"""
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402

SESSION_COOKIE = "fabsuite_fabboard_session"
TOKEN_RE = re.compile(r'name="csrf-token" content="([0-9a-f]{64})"')
FORM_TOKEN_RE = re.compile(r'name="_csrf_token" value="([0-9a-f]{64})"')


class CsrfAutonomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-csrf-autonome-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()
        with mock.patch("sync_worker.start_sync_worker", return_value=None), \
             mock.patch("sync_worker.stop_sync_worker", return_value=None):
            import app as app_module
            from access_support import enable_auto_access
            enable_auto_access(app_module.app)
            app_module._db_initialized = True
            cls.app = app_module.app
            store = cls.app.extensions["fabsuite_auth"]
            cls._orig_store = (store.data_dir, store.path)
            store.data_dir = cls._tmpdir
            store.path = os.path.join(cls._tmpdir, "admin_auth.json")
            ok, message = store.reset_password("FabBoard-Test-Admin-2026!")
            if not ok:
                raise RuntimeError(message)

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions["fabsuite_auth"]
        store.data_dir, store.path = cls._orig_store
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self._testing = self.app.config.get("TESTING", False)
        self._csrf = self.app.config.get("CSRF_ENABLED", True)
        self.app.config["TESTING"] = False
        self.app.config["CSRF_ENABLED"] = True
        self.addCleanup(self._restore_config)

    def _restore_config(self):
        self.app.config["TESTING"] = self._testing
        self.app.config["CSRF_ENABLED"] = self._csrf
        # Le test de connexion en echec ne doit pas compter pour les autres.
        from fabsuite_core import auth as shared_auth
        with shared_auth._FAILED_LOCK:
            shared_auth._FAILED_LOGINS.clear()

    def _page_token(self, client, path):
        page = client.get(path)
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        match = TOKEN_RE.search(html) or FORM_TOKEN_RE.search(html)
        self.assertIsNotNone(match, "jeton csrf absent de %s" % path)
        return match.group(1), html

    def _fresh_token(self, client):
        response = client.get(
            "/admin/csrf-token", headers={"Accept": "application/json"}
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertIn("Set-Cookie", response.headers)
        return response.get_json()["csrf_token"]

    def test_dashboard_tv_porte_le_script_de_reprise(self):
        _, html = self._page_token(self.app.test_client(), "/")
        self.assertIn("/admin/csrf-token", html)
        self.assertIn("X-CSRF-Token", html)

    def test_rendu_widget_403_puis_reprise_avec_jeton_frais(self):
        client = self.app.test_client()
        ancien, _ = self._page_token(client, "/")
        # Session expiree pendant que la page reste ouverte.
        client.delete_cookie(SESSION_COOKIE)
        refuse = client.post(
            "/api/widgets/compteurs/render",
            json={"config": {}},
            headers={"X-CSRF-Token": ancien},
        )
        self.assertEqual(refuse.status_code, 403)
        self.assertEqual(
            refuse.get_json(), {"error": "Jeton CSRF manquant ou invalide"}
        )

        frais = self._fresh_token(client)
        self.assertNotEqual(frais, ancien)
        accepte = client.post(
            "/api/widgets/compteurs/render",
            json={"config": {}},
            headers={"X-CSRF-Token": frais},
        )
        self.assertEqual(accepte.status_code, 200, accepte.data)
        self.assertTrue(accepte.get_json()["success"])

    def test_slides_jeton_frais_mene_a_la_demande_de_connexion(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
        ancien, html = self._page_token(client, "/slides")
        self.assertIn("/admin/csrf-token", html)
        client.delete_cookie(SESSION_COOKIE)
        refuse = client.put(
            "/api/theme",
            json={"mode": "dark"},
            headers={"X-CSRF-Token": ancien},
        )
        self.assertEqual(refuse.status_code, 403)
        frais = self._fresh_token(client)
        rejoue = client.put(
            "/api/theme",
            json={"mode": "dark"},
            headers={"X-CSRF-Token": frais},
        )
        # Plus de faux refus CSRF : la connexion admin est redemandee.
        self.assertEqual(rejoue.status_code, 401, rejoue.data)
        self.assertIn("Authentification", rejoue.get_json()["error"])

    def test_connexion_jeton_frais_evite_le_formulaire_expire(self):
        client = self.app.test_client()
        page_token, html = self._page_token(client, "/admin/login")
        self.assertIn("/admin/csrf-token", html)
        client.delete_cookie(SESSION_COOKIE)
        expire = client.post(
            "/admin/login",
            data={
                "_csrf_token": page_token,
                "username": "admin",
                "password": "mauvais",
            },
        )
        self.assertEqual(expire.status_code, 403)
        self.assertIn("Formulaire expiré", expire.get_data(as_text=True))

        frais = self._fresh_token(client)
        rejoue = client.post(
            "/admin/login",
            data={
                "_csrf_token": frais,
                "username": "admin",
                "password": "mauvais",
            },
        )
        # Le formulaire est accepte : erreur de mot de passe, plus de 403 CSRF.
        self.assertEqual(rejoue.status_code, 200)
        self.assertNotIn("Formulaire expiré", rejoue.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
