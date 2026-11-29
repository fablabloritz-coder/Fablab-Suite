"""Isolation des sessions entre applications.

Même quand toutes les applications partagent ``FLASK_SECRET_KEY``, chacune
signe ses cookies avec une clé dérivée de ce secret et de son nom. Un cookie
PretGo rejoué sous le nom de cookie FabInventory doit être refusé : la
signature est invalide, la session n'est jamais lue.
"""
import os
import sys
import tempfile
import unittest

from flask import Flask

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-session-isolation-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
BASE_SECRET = "fabinventory-isolation-base-secret-0123456789abcdef"
os.environ["SECRET_KEY"] = BASE_SECRET
os.environ["ADMIN_PASSWORD"] = ""
os.environ["TRUSTED_PROXIES"] = ""

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from app import (  # noqa: E402
    _BASE_SECRET_KEY,
    _derive_session_secret,
    app,
    init_db,
)
from tests.support import reset_temp_db  # noqa: E402

PAYLOAD = {
    "admin_logged_in": True,
    "admin_username": "admin",
    "admin_user_id": 1,
    "admin_role": "admin",
}


class SessionIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)

    def _cookie(self, secret, payload=None):
        probe = Flask("probe")
        probe.secret_key = secret
        serializer = probe.session_interface.get_signing_serializer(probe)
        return serializer.dumps(dict(payload or PAYLOAD))

    def _get_with(self, value, path="/admin/logiciels"):
        client = app.test_client()
        client.set_cookie(app.config["SESSION_COOKIE_NAME"], value)
        return client.get(path)

    def test_la_cle_de_session_est_derivee_du_secret_partage(self):
        self.assertEqual(_BASE_SECRET_KEY, BASE_SECRET)
        self.assertNotEqual(app.secret_key, BASE_SECRET)
        self.assertEqual(
            app.secret_key, _derive_session_secret(BASE_SECRET, "fabinventory")
        )

    def test_cookie_pretgo_refuse(self):
        pretgo_secret = _derive_session_secret(BASE_SECRET, "pretgo")
        response = self._get_with(self._cookie(pretgo_secret))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_signe_avec_le_secret_partage_refuse(self):
        response = self._get_with(self._cookie(BASE_SECRET))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_fabinventory_valide_accepte(self):
        value = self._cookie(_derive_session_secret(BASE_SECRET, "fabinventory"))
        response = self._get_with(value)
        self.assertEqual(response.status_code, 200)

    def test_cookie_pretgo_ne_laisse_aucune_session(self):
        pretgo_secret = _derive_session_secret(BASE_SECRET, "pretgo")
        client = app.test_client()
        client.set_cookie(
            app.config["SESSION_COOKIE_NAME"], self._cookie(pretgo_secret)
        )
        client.get("/admin/logiciels")
        with client.session_transaction() as session:
            self.assertNotIn("admin_logged_in", session)


if __name__ == "__main__":
    unittest.main()
