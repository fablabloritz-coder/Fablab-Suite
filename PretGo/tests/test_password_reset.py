"""Récupération du mot de passe admin PretGo par jeton et par email.

La voie email ne doit jamais révéler si le compte existe, ne stocker que
l'empreinte du jeton, invalider les sessions et retomber proprement sur la
commande de secours quand le SMTP manque.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from werkzeug.security import generate_password_hash

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import database  # noqa: E402
import password_reset  # noqa: E402
from fabsuite_core.auth import AdminAuth, admin_required, init_admin_auth  # noqa: E402
from flask import Flask  # noqa: E402
from routes.password_reset import bp as password_reset_bp  # noqa: E402


class PasswordResetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-password-reset-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        cls.app = Flask(
            __name__,
            template_folder=os.path.join(_APP_DIR, "templates"),
        )
        cls.app.secret_key = "password-reset-test-secret-0123456789"
        cls.app.config["TESTING"] = True

        @cls.app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        def forgot_url():
            conn = database.get_db()
            try:
                if password_reset.smtp_configured(conn):
                    return "/mot-de-passe-oublie"
                return None
            finally:
                conn.close()

        init_admin_auth(
            cls.app,
            data_dir=cls._tmpdir,
            app_name="pretgo-reset-test",
            brand="PretGo",
            forgot_password_url=forgot_url,
        )
        ok, message = cls.app.extensions["fabsuite_auth"].reset_password(
            "ancien-pass"
        )
        if not ok:
            raise RuntimeError(message)
        cls.app.register_blueprint(password_reset_bp)

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        password_reset.reset_rate_limits()
        conn = database.get_db()
        try:
            conn.execute("DELETE FROM password_reset_tokens")
            conn.execute("DELETE FROM parametres WHERE cle LIKE 'rappel_email_%'")
            conn.commit()
        finally:
            conn.close()
        self._write_auth("ancien-pass", version=0)
        self.client = self.app.test_client()

    def _write_auth(self, password, version=0):
        path = os.path.join(self._tmpdir, "admin_auth.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["password_hash"] = generate_password_hash(password)
        data["must_change_password"] = False
        data["session_version"] = version
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _configure_smtp(self, reference="secret-admin@example.test"):
        values = {
            "rappel_email_smtp_host": "smtp.example.test",
            "rappel_email_smtp_port": "587",
            "rappel_email_smtp_user": "mailer@example.test",
            "rappel_email_smtp_password": "smtp-secret",
            "rappel_email_use_tls": "1",
            "rappel_email_use_ssl": "0",
            "rappel_email_from": "pretgo@example.test",
            "rappel_email_reference_email": reference,
        }
        conn = database.get_db()
        try:
            for key, value in values.items():
                database.set_setting(key, value, conn=conn)
            conn.commit()
        finally:
            conn.close()

    def _create_token(self):
        conn = database.get_db()
        try:
            return password_reset.create_reset_token(conn)
        finally:
            conn.close()

    def _token_row(self, token):
        conn = database.get_db()
        try:
            return conn.execute(
                "SELECT * FROM password_reset_tokens WHERE token_hash = ?",
                (hashlib.sha256(token.encode("utf-8")).hexdigest(),),
            ).fetchone()
        finally:
            conn.close()

    def _login_page(self):
        return self.client.get("/admin/login").get_data(as_text=True)

    # ── Affichage conditionnel du lien ──────────────────────────────────────

    def test_les_pages_de_reinitialisation_utilisent_le_logo_combo(self):
        request = self.client.get("/mot-de-passe-oublie")
        self.assertEqual(request.status_code, 200)
        body = request.get_data(as_text=True)
        self.assertIn("combo_pretgo.png", body)
        self.assertNotIn(">FL<", body)

        token = self._create_token()
        form = self.client.get(f"/reinitialiser-mot-de-passe/{token}")
        self.assertEqual(form.status_code, 200)
        body = form.get_data(as_text=True)
        self.assertIn("combo_pretgo.png", body)
        self.assertNotIn(">FL<", body)

    def test_sans_smtp_le_lien_est_absent_et_la_commande_est_affichee(self):
        page = self._login_page()
        self.assertNotIn("Mot de passe oublié", page)

        response = self.client.get("/mot-de-passe-oublie")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("reset-password --confirm", body)
        self.assertNotIn("Envoyer le lien par email", body)
        self.assertEqual(response.headers["Cache-Control"], "no-store, max-age=0")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")

    def test_smtp_configure_affiche_le_lien_sur_la_connexion(self):
        self._configure_smtp()
        page = self._login_page()
        self.assertIn("Mot de passe oublié", page)
        self.assertIn('href="/mot-de-passe-oublie"', page)

    # ── Demande neutre et stockage du jeton ─────────────────────────────────

    def test_la_demande_reste_neutre_et_ne_stocke_que_l_empreinte(self):
        self._configure_smtp(reference="secret-admin@example.test")
        captured = {}

        def fake_send(conn, token):
            captured["token"] = token
            return True, "ok"

        with mock.patch.object(password_reset, "send_reset_email", side_effect=fake_send):
            response = self.client.post("/mot-de-passe-oublie")

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Si un compte administrateur est configuré", body)
        self.assertNotIn("secret-admin@example.test", body)
        self.assertNotIn(captured["token"], body)

        row = self._token_row(captured["token"])
        self.assertIsNotNone(row)
        self.assertNotEqual(row["token_hash"], captured["token"])
        self.assertEqual(row["username"], "admin")
        self.assertIsNone(row["used_at"])
        conn = database.get_db()
        try:
            dump = "\n".join(
                str(value)
                for line in conn.execute("SELECT * FROM password_reset_tokens")
                for value in tuple(line)
            )
        finally:
            conn.close()
        self.assertNotIn(captured["token"], dump)

    def test_echec_smtp_reste_neutre_et_propose_la_commande(self):
        self._configure_smtp()
        with mock.patch.object(
            password_reset, "send_reset_email", return_value=(False, "échec")
        ):
            response = self.client.post("/mot-de-passe-oublie")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Si un compte administrateur est configuré", body)
        self.assertIn("La commande de secours ci-dessous reste disponible", body)
        self.assertIn("reset-password --confirm", body)
        conn = database.get_db()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM password_reset_tokens"
                ).fetchone()[0],
                0,
            )
        finally:
            conn.close()

    # ── Jetons valides, expirés, utilisés, inconnus ────────────────────────

    def test_jeton_valide_change_le_mot_de_passe_et_revoque_les_sessions(self):
        token = self._create_token()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False
            session["session_version"] = 0
        self.assertEqual(self.client.get("/secret").status_code, 200)

        response = self.client.post(
            f"/reinitialiser-mot-de-passe/{token}",
            data={
                "new_password": "nouveau-pass-solide",
                "confirm_password": "nouveau-pass-solide",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mot de passe réinitialisé", response.get_data(as_text=True))

        store = AdminAuth(self._tmpdir)
        self.assertTrue(store.verify("admin", "nouveau-pass-solide"))
        self.assertFalse(store.verify("admin", "ancien-pass"))
        self.assertEqual(store.session_version(), 1)
        self.assertIsNotNone(self._token_row(token)["used_at"])

        response = self.client.get("/secret")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_jeton_deja_utilise_refuse(self):
        token = self._create_token()
        self.client.post(
            f"/reinitialiser-mot-de-passe/{token}",
            data={
                "new_password": "nouveau-pass-solide",
                "confirm_password": "nouveau-pass-solide",
            },
        )
        response = self.client.post(
            f"/reinitialiser-mot-de-passe/{token}",
            data={
                "new_password": "encore-un-autre-pass",
                "confirm_password": "encore-un-autre-pass",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("invalide ou a expiré", response.get_data(as_text=True))
        self.assertFalse(AdminAuth(self._tmpdir).verify("admin", "encore-un-autre-pass"))

    def test_jeton_expire_refuse_sans_changer_le_mot_de_passe(self):
        token = self._create_token()
        conn = database.get_db()
        try:
            conn.execute(
                "UPDATE password_reset_tokens SET expires_at = ?",
                (
                    (
                        datetime.now(timezone.utc)
                        - timedelta(minutes=1)
                    ).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        page = self.client.get(f"/reinitialiser-mot-de-passe/{token}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("invalide ou a expiré", page.get_data(as_text=True))

        self.client.post(
            f"/reinitialiser-mot-de-passe/{token}",
            data={
                "new_password": "nouveau-pass-solide",
                "confirm_password": "nouveau-pass-solide",
            },
        )
        self.assertTrue(AdminAuth(self._tmpdir).verify("admin", "ancien-pass"))
        self.assertFalse(AdminAuth(self._tmpdir).verify("admin", "nouveau-pass-solide"))

    def test_jeton_inconnu_refuse(self):
        response = self.client.get("/reinitialiser-mot-de-passe/jeton-inconnu")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("invalide ou a expiré", body)
        self.assertNotIn("jeton-inconnu", body)

    def test_un_nouveau_jeton_invalide_l_ancien(self):
        premier = self._create_token()
        second = self._create_token()
        self.assertEqual(
            self.client.get(f"/reinitialiser-mot-de-passe/{premier}").status_code,
            200,
        )
        body = self.client.get(
            f"/reinitialiser-mot-de-passe/{premier}"
        ).get_data(as_text=True)
        self.assertIn("invalide ou a expiré", body)
        self.assertIsNotNone(self._token_row(second))

    # ── Limitation ─────────────────────────────────────────────────────────

    def test_limite_les_demandes_de_lien(self):
        self._configure_smtp()
        with mock.patch.object(
            password_reset, "send_reset_email", return_value=(True, "ok")
        ) as envoi:
            for _ in range(password_reset.REQUEST_MAX_ATTEMPTS):
                self.assertEqual(
                    self.client.post("/mot-de-passe-oublie").status_code, 200
                )
            response = self.client.post("/mot-de-passe-oublie")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(envoi.call_count, password_reset.REQUEST_MAX_ATTEMPTS)

    def test_limite_les_tentatives_sur_un_jeton(self):
        token = self._create_token()
        for _ in range(password_reset.TOKEN_MAX_FAILURES):
            response = self.client.post(
                f"/reinitialiser-mot-de-passe/{token}",
                data={"new_password": "court", "confirm_password": "court"},
            )
            self.assertEqual(response.status_code, 200)
        response = self.client.post(
            f"/reinitialiser-mot-de-passe/{token}",
            data={"new_password": "court", "confirm_password": "court"},
        )
        self.assertEqual(response.status_code, 429)
        self.assertIn("Trop de tentatives", response.get_data(as_text=True))

    def test_refuse_le_mot_de_passe_par_defaut(self):
        token = self._create_token()
        response = self.client.post(
            f"/reinitialiser-mot-de-passe/{token}",
            data={"new_password": "1234", "confirm_password": "1234"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("différent de 1234", response.get_data(as_text=True))
        self.assertTrue(AdminAuth(self._tmpdir).verify("admin", "ancien-pass"))


if __name__ == "__main__":
    unittest.main()
