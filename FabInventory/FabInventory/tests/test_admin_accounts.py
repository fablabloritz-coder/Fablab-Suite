"""Tests de la gestion des comptes : création, mot de passe, désactivation.

La page `/admin/comptes` est la seule page de comptes. Elle est réservée aux
administrateurs et ne gère que des comptes administrateurs, jamais le compte
connecté. La page de connexion reste inchangée : un compte désactivé est refusé
comme un mauvais mot de passe.
"""
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-accounts-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.security import generate_password_hash  # noqa: E402

from tests.support import reset_temp_db  # noqa: E402
import app as app_module  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

from tests.access_support import enable_auto_access  # noqa: E402
enable_auto_access(
    app, {"admin_settings": "fabinventory.admin.space"}
)

ADMIN_USER = "admin-test"
ADMIN_PASSWORD = "admin-pass"


class AdminAccountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, 'admin')",
                (ADMIN_USER, generate_password_hash(ADMIN_PASSWORD)),
            )
            db.commit()
        self.client = app.test_client()

    # ── helpers ──────────────────────────────────────────────────────────────

    def _login(self, username, password):
        return self.client.post(
            "/admin/login", data={"username": username, "password": password}
        )

    def _login_admin(self):
        response = self._login(ADMIN_USER, ADMIN_PASSWORD)
        self.assertEqual(response.headers["Location"], "/admin/")

    def _logout(self):
        self.client.get("/admin/logout")

    def _create(self, username="admin-1", password="admin-pass-2"):
        response = self.client.post(
            "/admin/comptes/add",
            data={
                "username": username,
                "password": password,
                "confirm_password": password,
            },
        )
        self.assertEqual(response.status_code, 302)
        return username

    def _account(self, username):
        with app.app_context():
            return get_db().execute(
                "SELECT id, role, is_active FROM admin_users WHERE username = ?",
                (username,),
            ).fetchone()

    def _session(self):
        with self.client.session_transaction() as session:
            return dict(session)

    # ── compte de secours commun ─────────────────────────────────────────────

    def test_compte_de_secours_avec_identifiant_personnalise(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role, is_active) "
                "VALUES (?, ?, 'admin', 1)",
                ("secours.fablab", generate_password_hash("secours-pass")),
            )
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('suite_admin_username', 'secours.fablab')"
            )
            db.commit()

        response = self._login("secours.fablab", "secours-pass")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self._session().get("admin_logged_in"))
        self.assertEqual(self._session().get("admin_username"), "secours.fablab")

    def test_changement_local_efface_le_marqueur_suite(self):
        with app.test_request_context("/"):
            app_module.session["admin_username"] = ADMIN_USER
            db = get_db()
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('suite_admin_username', ?)",
                (ADMIN_USER,),
            )
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('suite_credential_id', 'marqueur-commun')"
            )
            db.commit()
            compte = db.execute(
                "SELECT id FROM admin_users WHERE username = ?", (ADMIN_USER,)
            ).fetchone()
            app_module._ecrire_mot_de_passe_local(
                db, compte["id"], ADMIN_USER, "nouveau-pass-solide", ""
            )
            db.commit()
            marqueur = db.execute(
                "SELECT value FROM app_meta WHERE key = 'suite_credential_id'"
            ).fetchone()
            self.assertIsNone(marqueur)

    # ── création ─────────────────────────────────────────────────────────────

    def test_admin_cree_un_administrateur_qui_peut_se_connecter(self):
        self._login_admin()
        self._create()

        account = self._account("admin-1")
        self.assertEqual(account["role"], "admin")
        self.assertEqual(account["is_active"], 1)

        self._logout()
        response = self._login("admin-1", "admin-pass-2")
        self.assertEqual(response.headers["Location"], "/admin/")
        self.assertTrue(self._session().get("admin_logged_in"))

    def test_creation_refusee_si_champs_invalides(self):
        self._login_admin()
        for data in (
            {"username": "", "password": "motdepasse", "confirm_password": "motdepasse"},
            {"username": "admin-2", "password": "court", "confirm_password": "court"},
            {"username": "admin-2", "password": "motdepasse", "confirm_password": "autre"},
        ):
            self.assertEqual(
                self.client.post("/admin/comptes/add", data=data).status_code, 302
            )
        self.assertIsNone(self._account("admin-2"))

        self._create("admin-3", "motdepasse")
        self.client.post(
            "/admin/comptes/add",
            data={
                "username": "admin-3",
                "password": "motdepasse",
                "confirm_password": "motdepasse",
            },
        )
        with app.app_context():
            self.assertEqual(
                get_db().execute(
                    "SELECT COUNT(*) AS c FROM admin_users WHERE username = 'admin-3'"
                ).fetchone()["c"],
                1,
            )

    # ── mot de passe ─────────────────────────────────────────────────────────

    def test_mot_de_passe_reinitialise(self):
        self._login_admin()
        self._create()
        account = self._account("admin-1")
        endpoint = f"/admin/comptes/{account['id']}/password"

        # Un mot de passe trop court est refusé et ne change rien.
        self.client.post(
            endpoint, data={"password": "court", "confirm_password": "court"}
        )
        self._logout()
        self.assertEqual(
            self._login("admin-1", "admin-pass-2").headers["Location"], "/admin/"
        )

        self._logout()
        self._login_admin()
        response = self.client.post(
            endpoint,
            data={"password": "nouveau-pass", "confirm_password": "nouveau-pass"},
        )
        self.assertEqual(response.status_code, 302)

        self._logout()
        self.assertEqual(self._login("admin-1", "admin-pass-2").status_code, 200)
        self.assertFalse(self._session().get("admin_logged_in"))
        self.assertEqual(
            self._login("admin-1", "nouveau-pass").headers["Location"], "/admin/"
        )

    # ── désactivation ────────────────────────────────────────────────────────

    def test_desactivation_bloque_la_connexion_puis_reactivation(self):
        self._login_admin()
        self._create()
        account = self._account("admin-1")

        response = self.client.post(f"/admin/comptes/{account['id']}/toggle")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._account("admin-1")["is_active"], 0)

        self._logout()
        self.assertEqual(self._login("admin-1", "admin-pass-2").status_code, 200)
        self.assertFalse(self._session().get("admin_logged_in"))

        self._login_admin()
        self.client.post(f"/admin/comptes/{account['id']}/toggle")
        self.assertEqual(self._account("admin-1")["is_active"], 1)
        self._logout()
        self.assertEqual(
            self._login("admin-1", "admin-pass-2").headers["Location"], "/admin/"
        )

    def test_admin_ne_se_desactive_pas_et_ne_se_reinitialise_pas_ici(self):
        self._login_admin()
        admin = self._account(ADMIN_USER)

        self.client.post(f"/admin/comptes/{admin['id']}/toggle")
        self.client.post(
            f"/admin/comptes/{admin['id']}/password",
            data={"password": "pirate-pass", "confirm_password": "pirate-pass"},
        )
        self.assertEqual(self._account(ADMIN_USER)["is_active"], 1)
        # Une action refusée n'écrit rien dans le journal non plus.
        with app.app_context():
            self.assertEqual(
                get_db().execute("SELECT COUNT(*) AS c FROM audit_log").fetchone()["c"],
                0,
            )

        self._logout()
        self.assertEqual(self._login(ADMIN_USER, "pirate-pass").status_code, 200)
        self.assertEqual(
            self._login(ADMIN_USER, ADMIN_PASSWORD).headers["Location"], "/admin/"
        )

    def test_compte_au_role_inconnu_refuse_puis_desactivable(self):
        """Un rôle inconnu ne connecte pas, mais reste gérable par un admin."""
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, '')",
                ("compte-legacy", generate_password_hash("legacy-pass")),
            )
            db.commit()

        self._logout()
        self.assertEqual(self._login("compte-legacy", "legacy-pass").status_code, 200)
        self.assertFalse(self._session().get("admin_logged_in"))

        self._login_admin()
        account = self._account("compte-legacy")
        self.client.post(f"/admin/comptes/{account['id']}/toggle")
        self.assertEqual(self._account("compte-legacy")["is_active"], 0)

    # ── matrice des rôles ────────────────────────────────────────────────────

    def test_session_non_admin_ne_gere_pas_les_comptes(self):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_role"] = "technicien"
            session["admin_user_id"] = 999
            session["auth_epoch"] = 0

        self.assertEqual(self.client.get("/admin/comptes").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/admin/comptes/add",
                data={
                    "username": "compte-x",
                    "password": "motdepasse",
                    "confirm_password": "motdepasse",
                },
            ).status_code,
            403,
        )
        self.assertIsNone(self._account("compte-x"))

    # ── page et journal ──────────────────────────────────────────────────────

    def test_page_comptes_liste_les_administrateurs(self):
        self._login_admin()
        self._create()

        body = self.client.get("/admin/comptes").get_data(as_text=True)
        self.assertIn(ADMIN_USER, body)
        self.assertIn("admin-1", body)
        self.assertIn("Administrateur", body)
        self.assertNotIn("Technicien", body)
        self.assertIn("Votre compte", body)
        self.assertIn("Désactiver", body)

    def test_actions_journalisees_sans_mot_de_passe(self):
        self._login_admin()
        self._create()
        account = self._account("admin-1")
        self.client.post(
            f"/admin/comptes/{account['id']}/password",
            data={"password": "nouveau-pass", "confirm_password": "nouveau-pass"},
        )
        self.client.post(f"/admin/comptes/{account['id']}/toggle")

        with app.app_context():
            rows = get_db().execute(
                "SELECT action, target_label, summary, username FROM audit_log "
                "ORDER BY id"
            ).fetchall()
        self.assertEqual(
            [row["action"] for row in rows],
            ["account_create", "account_password", "account_toggle"],
        )
        self.assertTrue(all(row["username"] == ADMIN_USER for row in rows))
        summaries = " ".join(row["summary"] for row in rows)
        self.assertNotIn("admin-pass-2", summaries)
        self.assertNotIn("nouveau-pass", summaries)


if __name__ == "__main__":
    unittest.main()
