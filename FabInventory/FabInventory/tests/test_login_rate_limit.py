"""Tests de la limitation des tentatives de connexion (suite 9)."""
import ipaddress
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-login-rate-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "login-rate-secret-key-0123456789abcdef"
os.environ["ADMIN_PASSWORD"] = "login-rate-admin-password"
os.environ["TRUSTED_PROXIES"] = ""

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import reset_temp_db  # noqa: E402
from app import app, init_db  # noqa: E402
from fabsuite_core.auth import (  # noqa: E402
    LOGIN_MAX_FAILURES,
    LOGIN_WINDOW_SECONDS,
)

ADMIN_PASSWORD = "login-rate-admin-password"


class LoginRateLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        # Valeurs par defaut, avant les surcharges de chaque cas de test.
        cls._defaults = (
            app.config["LOGIN_MAX_ATTEMPTS"],
            app.config["LOGIN_WINDOW_SECONDS"],
            app.config["LOGIN_LOCKOUT_SECONDS"],
        )

    def test_les_valeurs_par_defaut_viennent_du_noyau(self):
        self.assertEqual(
            self._defaults,
            (LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS, LOGIN_WINDOW_SECONDS),
        )

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db, seed_password=ADMIN_PASSWORD)
        self._old_config = {
            key: app.config.get(key)
            for key in (
                "LOGIN_MAX_ATTEMPTS",
                "LOGIN_WINDOW_SECONDS",
                "LOGIN_LOCKOUT_SECONDS",
                "TRUSTED_PROXIES",
            )
        }
        self.addCleanup(self._restore_config)
        app.config.update(
            LOGIN_MAX_ATTEMPTS=5,
            LOGIN_WINDOW_SECONDS=15 * 60,
            LOGIN_LOCKOUT_SECONDS=15 * 60,
            TRUSTED_PROXIES=(),
        )

    def _restore_config(self):
        app.config.update(self._old_config)

    def _post(self, password, peer, forwarded=None):
        headers = {}
        if forwarded is not None:
            headers["X-Forwarded-For"] = forwarded
        return self.client.post(
            "/admin/login",
            data={"username": "admin", "password": password},
            headers=headers,
            environ_base={"REMOTE_ADDR": peer},
        )

    def test_cinquieme_echec_renvoie_429_et_bloque_meme_le_bon_mot_de_passe(self):
        peer = "198.51.100.10"
        for _ in range(4):
            response = self._post("mauvais-mot-de-passe", peer)
            self.assertEqual(response.status_code, 200)

        response = self._post("mauvais-mot-de-passe", peer)
        self.assertEqual(response.status_code, 429)
        self.assertGreaterEqual(int(response.headers["Retry-After"]), 1)

        # Le blocage s'applique avant la vérification des identifiants.
        response = self._post(ADMIN_PASSWORD, peer)
        self.assertEqual(response.status_code, 429)

    def test_x_forwarded_for_ignore_si_le_pair_n_est_pas_un_proxy_de_confiance(self):
        peer = "198.51.100.20"
        for index in range(4):
            response = self._post(
                "mauvais-mot-de-passe", peer, forwarded=f"203.0.113.{index}"
            )
            self.assertEqual(response.status_code, 200)

        # Changer X-Forwarded-For ne contourne pas la limitation du pair TCP.
        response = self._post(
            "mauvais-mot-de-passe", peer, forwarded="203.0.113.99"
        )
        self.assertEqual(response.status_code, 429)

    def test_proxy_de_confiance_utilise_l_adresse_forwardee(self):
        app.config["TRUSTED_PROXIES"] = (
            ipaddress.ip_network("198.51.100.30/32"),
        )
        proxy = "198.51.100.30"
        client_a = "203.0.113.10"
        client_b = "203.0.113.11"

        for _ in range(4):
            response = self._post("mauvais-mot-de-passe", proxy, forwarded=client_a)
            self.assertEqual(response.status_code, 200)

        self.assertEqual(
            self._post("mauvais-mot-de-passe", proxy, forwarded=client_a).status_code,
            429,
        )
        # Un autre client derrière le même proxy garde son propre compteur.
        self.assertEqual(
            self._post("mauvais-mot-de-passe", proxy, forwarded=client_b).status_code,
            200,
        )


if __name__ == "__main__":
    unittest.main()
