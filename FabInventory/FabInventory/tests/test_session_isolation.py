"""Isolation des sessions entre applications.

Même quand toutes les applications partagent ``FLASK_SECRET_KEY``, chacune
signe ses cookies avec une clé dérivée de ce secret et de son nom. Un cookie
PretGo rejoué sous le nom de cookie FabInventory doit être refusé : la
signature est invalide, la session n'est jamais lue.
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

from flask import Flask

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-session-isolation-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
BASE_SECRET = "fabinventory-isolation-base-secret-0123456789abcdef"
os.environ["SECRET_KEY"] = BASE_SECRET
# Session admin partagée de la suite : activée pour vérifier que FabInventory
# accepte le cookie commun et le révoque sur une version périmée.
os.environ["FABSUITE_SESSION_SECRET"] = "secret-partage-suite-isolation-0123456789"
os.environ["ADMIN_PASSWORD"] = ""
os.environ["TRUSTED_PROXIES"] = ""

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import app as app_module  # noqa: E402
from app import (  # noqa: E402
    _BASE_SECRET_KEY,
    _auth_epoch,
    _derive_session_secret,
    app,
    get_db,
    init_db,
)
from fabsuite_core.auth import (  # noqa: E402
    decode_shared_session,
    encode_shared_session,
    shared_session_cookie_name,
)
from tests.support import LOCAL_PASSWORD, reset_temp_db, seed_admin  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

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

    # ── Session admin partagée de la suite ────────────────────────────────

    def _mot_de_passe_choisi(self):
        """Le compte admin n'est plus sur le mot de passe par défaut."""
        with app.app_context():
            seed_admin(get_db())

    def _compte_1234(self):
        """Compte historique encore sur 1234 (empreinte, sans drapeau)."""
        with app.app_context():
            db = get_db()
            seed_admin(db, password="1234")
            db.execute(
                "UPDATE admin_users SET password_hash = ? WHERE username = 'admin'",
                (generate_password_hash("1234"),),
            )
            db.commit()

    def _suite_cookie(self, version=None):
        with app.app_context():
            epoch = _auth_epoch(get_db()) if version is None else version
        return encode_shared_session(
            {
                "u": "admin",
                "v": {"fabinventory": epoch},
                "iat": time.time(),
                "l": time.time(),
                "n": "test",
            }
        )

    def test_cookie_commun_ouvre_l_administration(self):
        self._mot_de_passe_choisi()
        client = app.test_client()
        client.set_cookie(shared_session_cookie_name(), self._suite_cookie())
        response = client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 200)
        with client.session_transaction() as session:
            self.assertEqual(session["admin_role"], "admin")
            self.assertTrue(session["fabsuite_shared_admin"])

    def test_cookie_commun_impose_le_changement_du_mot_de_passe(self):
        """Le compte admin encore sur 1234 impose le changement, même ici."""
        self._compte_1234()
        client = app.test_client()
        client.set_cookie(shared_session_cookie_name(), self._suite_cookie())
        response = client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/settings", response.headers["Location"])

    def test_changement_du_mot_de_passe_depuis_le_cookie_commun(self):
        self._compte_1234()

        def ecrire_cinq(**_kwargs):
            """Agent simule : l'ecriture porte sur le compte admin local."""
            with app.app_context():
                db = get_db()
                db.execute(
                    "UPDATE admin_users SET password_hash=? WHERE username=?",
                    (generate_password_hash("nouveaupass"), "admin"),
                )
                db.commit()
            return {"ok": True, "results": [{"app": "fabinventory", "ok": True}]}

        client = app.test_client()
        client.set_cookie(shared_session_cookie_name(), self._suite_cookie())
        with mock.patch.object(
            app_module.suite_password, "change_admin_password", ecrire_cinq
        ):
            response = client.post(
                "/admin/settings",
                data={
                    "old_password": "1234",
                    "new_password": "nouveaupass",
                    "confirm_password": "nouveaupass",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("/admin/settings", response.headers["Location"])
        self.assertEqual(client.get("/admin/logiciels").status_code, 200)
        # Le cookie réémis porte la nouvelle version : pas de révocation.
        payload = decode_shared_session(
            client.get_cookie(shared_session_cookie_name()).value
        )
        with app.app_context():
            self.assertEqual(payload["v"]["fabinventory"], _auth_epoch(get_db()))

    def test_cookie_commun_1234_compte_renomme_impose_changement(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('suite_admin_username', 'chef')"
            )
            seed_admin(db, username="chef", password="1234")
            db.execute(
                "UPDATE admin_users SET password_hash = ? WHERE username = 'chef'",
                (generate_password_hash("1234"),),
            )
            db.commit()
            epoch = _auth_epoch(db)
        cookie = encode_shared_session({
            "u": "chef",
            "v": {"fabinventory": epoch},
            "iat": time.time(),
            "l": time.time(),
            "n": "test",
        })
        client = app.test_client()
        client.set_cookie(shared_session_cookie_name(), cookie)
        response = client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/settings", response.headers["Location"])

    def test_connexion_locale_1234_avec_sso_active_impose_changement(self):
        """Même avec l'indicateur SSO actif, un compte local sur 1234 change."""
        self._compte_1234()
        with mock.patch.dict(os.environ, {"FABSUITE_OIDC_ENABLED": "1"}):
            client = app.test_client()
            response = client.post(
                "/admin/login",
                data={"username": "admin", "password": "1234"},
            )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/settings", response.headers["Location"])
        with client.session_transaction() as session:
            self.assertTrue(session.get("force_password_change"))

    def test_cookie_commun_version_perimee_revoque(self):
        client = app.test_client()
        client.set_cookie(
            shared_session_cookie_name(), self._suite_cookie(version=99)
        )
        response = client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        with client.session_transaction() as session:
            self.assertNotIn("admin_logged_in", session)

    def test_connexion_admin_pose_le_cookie_commun(self):
        self._mot_de_passe_choisi()
        client = app.test_client()
        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(response.status_code, 302)
        cookie = client.get_cookie(shared_session_cookie_name())
        self.assertIsNotNone(cookie)
        payload = decode_shared_session(cookie.value)
        self.assertEqual(payload["u"], "admin")
        self.assertIn("fabinventory", payload["v"])

    def test_deconnexion_supprime_le_cookie_commun(self):
        self._mot_de_passe_choisi()
        client = app.test_client()
        client.set_cookie(shared_session_cookie_name(), self._suite_cookie())
        self.assertEqual(client.get("/admin/logiciels").status_code, 200)
        response = client.get("/admin/logout")
        self.assertEqual(response.status_code, 302)
        entetes = [
            header
            for header in response.headers.getlist("Set-Cookie")
            if header.startswith(shared_session_cookie_name())
        ]
        self.assertTrue(entetes)
        self.assertTrue("=;" in entetes[0] or "Max-Age=0" in entetes[0])

    def _cookie_commun_sans_entree(self, issued):
        return encode_shared_session(
            {
                "u": "admin",
                "v": {"fabtrack": 1},
                "iat": issued,
                "l": time.time(),
                "n": "test",
            }
        )

    def _bump_et_date(self):
        with app.app_context():
            db = get_db()
            app_module._bump_auth_epoch(db)
            db.commit()
            return app_module._auth_epoch_changed_at(db)

    def test_cookie_commun_sans_entree_accepte_si_emis_apres_le_reset(self):
        """Un reset des cinq apps suivi d'une connexion en ouvre une autre."""
        self._mot_de_passe_choisi()
        change = self._bump_et_date()
        self.assertGreater(change, 0)
        client = app.test_client()
        client.set_cookie(
            shared_session_cookie_name(), self._cookie_commun_sans_entree(change + 1)
        )
        response = client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 200)
        payload = decode_shared_session(
            client.get_cookie(shared_session_cookie_name()).value
        )
        with app.app_context():
            self.assertEqual(payload["v"]["fabinventory"], _auth_epoch(get_db()))

    def test_cookie_commun_sans_entree_refuse_si_emis_avant_le_reset(self):
        self._mot_de_passe_choisi()
        change = self._bump_et_date()
        client = app.test_client()
        client.set_cookie(
            shared_session_cookie_name(),
            self._cookie_commun_sans_entree(change - 5),
        )
        response = client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        with client.session_transaction() as session:
            self.assertNotIn("admin_logged_in", session)

    def test_migration_19_pose_l_horodatage_du_reset(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('auth_epoch', '1')"
            )
            db.execute(
                "DELETE FROM app_meta WHERE key = 'auth_epoch_changed_at'"
            )
            db.execute("DELETE FROM schema_version WHERE version = 19")
            db.commit()
            init_db()
            self.assertGreater(app_module._auth_epoch_changed_at(db), 0)
            versions = {
                row["version"]
                for row in db.execute("SELECT version FROM schema_version")
            }
            self.assertEqual(versions, set(range(1, app_module.SCHEMA_VERSION + 1)))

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
