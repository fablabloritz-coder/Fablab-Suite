"""Politique de session FabInventory : 2 h d'inactivité et verrou des réglages.

C'est exactement la règle des quatre autres applications, fournie par
`fabsuite_core.auth.init_session_policy` :

- `FABSUITE_SESSION_IDLE_MINUTES` (120 minutes par défaut, `0` désactive) ;
- `FABSUITE_ADMIN_UNLOCK_MINUTES` (30 minutes par défaut, `0` désactive) pour
  la seule zone `/admin/settings`.

Les pages courantes, les lectures d'API et les écritures normales ne demandent
rien. Le brouillon de saisie commun est servi sur les pages FabInventory.
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-session-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "session-policy-tests-0123456789abcdef"
os.environ["ADMIN_PASSWORD"] = "policy-password"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.security import generate_password_hash  # noqa: E402

from tests.support import reset_temp_db  # noqa: E402
from app import SESSION_IDLE_MESSAGE, app, get_db, init_db  # noqa: E402

IDLE_ENV = "FABSUITE_SESSION_IDLE_MINUTES"
UNLOCK_ENV = "FABSUITE_ADMIN_UNLOCK_MINUTES"
PASSWORD = "policy-password"


class SessionPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)
        self.client = app.test_client()
        self._login()

    def _login(self, password=PASSWORD):
        response = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": password},
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _age_session(self, seconds):
        """Recule l'heure de dernière activité du cookie de test."""
        with self.client.session_transaction() as session:
            session["last_activity"] = time.time() - seconds

    def _age_unlock(self, seconds):
        """Recule l'heure de déverrouillage des réglages."""
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - seconds

    # ── inactivité de la session normale ────────────────────────────────────

    def test_defaut_de_deux_heures(self):
        with mock.patch.dict(os.environ, {IDLE_ENV: ""}):
            self._age_session(90 * 60)
            self.assertEqual(self.client.get("/admin/").status_code, 200)

            self._age_session(121 * 60)
            response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/login", location)
        self.assertIn("session=expired", location)
        self.assertIn("next=/admin/", location)

        page = self.client.get(location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(SESSION_IDLE_MESSAGE, page.get_data(as_text=True))

    def test_variable_surcharge_la_duree(self):
        with mock.patch.dict(os.environ, {IDLE_ENV: "5"}):
            self._age_session(6 * 60)
            response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("session=expired", response.headers["Location"])

    def test_zero_desactive_l_expiration(self):
        with mock.patch.dict(os.environ, {IDLE_ENV: "0"}):
            self._age_session(12 * 3600)
            self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_page_courante_ne_redemande_rien(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/sante").status_code, 200)
        self.assertEqual(self.client.get("/master/new").status_code, 200)
        # Les réglages sont la seule page qui redemande le mot de passe.
        locked = self.client.get("/admin/settings")
        self.assertEqual(locked.status_code, 302)
        self.assertIn("/admin/unlock", locked.headers["Location"])

    # ── verrou court des réglages ───────────────────────────────────────────

    def test_entree_dans_les_reglages_redemande_le_mot_de_passe(self):
        response = self.client.get("/admin/settings")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/unlock", location)
        self.assertIn("next=/admin/settings", location)

        page = self.client.get(location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(
            "Paramètres d'administration", page.get_data(as_text=True)
        )

    def test_mot_de_passe_incorrect_laisse_la_zone_fermee(self):
        response = self.client.post(
            "/admin/unlock", data={"password": "faux", "next": "/admin/settings"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Mot de passe incorrect.", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/admin/settings").status_code, 302)

    def test_mot_de_passe_correct_ouvre_la_zone(self):
        response = self.client.post(
            "/admin/unlock",
            data={"password": PASSWORD, "next": "/admin/settings"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/settings", response.headers["Location"])
        self.assertEqual(self.client.get("/admin/settings").status_code, 200)

    def test_deverrouillage_expire_apres_30_minutes(self):
        self.client.post(
            "/admin/unlock",
            data={"password": PASSWORD, "next": "/admin/settings"},
        )
        with mock.patch.dict(os.environ, {UNLOCK_ENV: ""}):
            self._age_unlock(29 * 60)
            self.assertEqual(self.client.get("/admin/settings").status_code, 200)

            self._age_unlock(31 * 60)
            response = self.client.get("/admin/settings")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/unlock", response.headers["Location"])
        # La session normale reste ouverte après le reverrouillage.
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_valeur_zero_desactive_le_verrou(self):
        with mock.patch.dict(os.environ, {UNLOCK_ENV: "0"}):
            self.assertEqual(self.client.get("/admin/settings").status_code, 200)

    def test_technicien_ne_voit_pas_l_ecran_de_deverrouillage(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, 'technicien')",
                ("tech-session", generate_password_hash("tech-password")),
            )
            db.commit()

        client = app.test_client()
        client.post(
            "/admin/login",
            data={"username": "tech-session", "password": "tech-password"},
        )
        self.assertEqual(client.get("/admin/settings").status_code, 403)
        self.assertEqual(client.get("/admin/unlock").status_code, 403)

    # ── lectures et écritures normales ──────────────────────────────────────

    def test_lecture_api_normale_ouverte_apres_verrouillage(self):
        """Un écran courant qui lit son API reste utilisable."""
        self._age_unlock(31 * 60)

        self.assertEqual(self.client.get("/api/category-stats").status_code, 200)
        self.assertEqual(self.client.get("/api/software").status_code, 200)
        # Une écriture d'inventaire (hors zone) reste ouverte aussi.
        self.assertEqual(
            self.client.post(
                "/master/new", data={"pc_name": "PC-SESSION"}
            ).status_code,
            302,
        )
        with app.app_context():
            self.assertIsNotNone(
                get_db().execute(
                    "SELECT id FROM masters WHERE pc_name = 'PC-SESSION'"
                ).fetchone()
            )

    # ── brouillon de saisie partagé ─────────────────────────────────────────

    def test_le_script_de_brouillon_couvre_les_pages(self):
        for path in ("/admin/comptes", "/master/new"):
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIn("FabSuiteBrouillon", html)
                self.assertIn("fabsuite:brouillon:", html)
                # Les mots de passe, fichiers et champs cachés restent exclus.
                self.assertIn(
                    "['password', 'file', 'hidden'", html
                )
                self.assertIn("data-no-draft", html)
                self.assertIn("2 * 60 * 60 * 1000", html)

    def test_deconnexion_porte_le_marqueur_de_vidage(self):
        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertIn("deconnexion=1", response.headers["Location"])

    def test_deconnexion_expiree_reste_une_deconnexion(self):
        """Même après l'inactivité, la sortie vide les brouillons du poste."""
        self._age_session(121 * 60)

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertIn("deconnexion=1", response.headers["Location"])
        with self.client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))

    # ── marqueur d'écriture pleine page ─────────────────────────────────────

    def test_ecriture_reussie_marque_la_page_d_origine(self):
        """La clé est la page (Referer), même si l'action est une autre route."""
        response = self.client.post(
            "/roadmap/minimal-pack/add",
            data={"software_name": "Pack-Marque"},
            headers={"Referer": "http://localhost/roadmap/minimal-pack"},
        )

        self.assertEqual(response.status_code, 302)
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("fabsuite_brouillon_soumis=" + "/roadmap/minimal-pack", cookie)

    def test_marqueur_absent_sur_erreur_ou_connexion(self):
        from flask import Response
        from flask import session as flask_session

        from fabsuite_core.auth import mark_draft_saved

        cas = (
            ("erreur", [("error", "Nom obligatoire")], "/roadmap/minimal-pack"),
            ("connexion", [], "/admin/login?session=expired"),
        )
        for nom, flashes, location in cas:
            with self.subTest(cas=nom):
                with app.test_request_context(
                    "/roadmap/minimal-pack/add",
                    method="POST",
                    headers={"Referer": "http://localhost/roadmap/minimal-pack"},
                ):
                    flask_session["_flashes"] = flashes
                    response = mark_draft_saved(
                        Response(status=302, headers={"Location": location})
                    )
                    self.assertNotIn(
                        "fabsuite_brouillon_soumis",
                        response.headers.get("Set-Cookie", ""),
                    )

        with app.test_request_context(
            "/roadmap/minimal-pack/add", method="POST"
        ):
            reponse = mark_draft_saved(Response(status=200))
            self.assertNotIn(
                "fabsuite_brouillon_soumis", reponse.headers.get("Set-Cookie", "")
            )


if __name__ == "__main__":
    unittest.main()
