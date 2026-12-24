"""Politique de session FabInventory : 24 h d'inactivité, sans verrou par page.

C'est la règle commune fournie par `fabsuite_core.auth.init_session_policy` :

- `FABSUITE_SESSION_IDLE_MINUTES` (1440 minutes par défaut, `0` désactive) ;
- le cookie est persistant : fermer le navigateur ne déconnecte pas ;
- une seule connexion administrateur ouvre toutes les pages `/admin`, y
  compris `/admin/settings` : aucun mot de passe n'est redemandé en route.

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
PASSWORD = "policy-password"


class SessionPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db, seed_password="policy-password")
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

    # ── inactivité de la session normale ────────────────────────────────────

    def test_defaut_de_24_heures(self):
        with mock.patch.dict(os.environ, {IDLE_ENV: ""}):
            self._age_session(2 * 3600)
            self.assertEqual(self.client.get("/admin/").status_code, 200)

            self._age_session(23 * 3600)
            self.assertEqual(self.client.get("/admin/").status_code, 200)

            self._age_session(24 * 3600 + 60)
            response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/login", location)
        self.assertIn("session=expired", location)
        self.assertIn("next=/admin/", location)

        page = self.client.get(location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(SESSION_IDLE_MESSAGE, page.get_data(as_text=True))

    def test_session_survit_a_la_fermeture_du_navigateur(self):
        client = app.test_client()
        with mock.patch.dict(os.environ, {IDLE_ENV: ""}):
            response = client.post(
                "/admin/login",
                data={"username": "admin", "password": PASSWORD},
            )
            self.assertEqual(response.status_code, 302)
            entetes = "; ".join(response.headers.getlist("Set-Cookie"))
            self.assertIn("Expires=", entetes)
            self.assertEqual(app.config["SESSION_PERMANENT"], True)
            self.assertAlmostEqual(
                app.config["PERMANENT_SESSION_LIFETIME"].total_seconds(),
                24 * 3600,
                delta=2,
            )
            cookie = client.get_cookie(app.config["SESSION_COOKIE_NAME"])
            self.assertIsNotNone(cookie)
            nouveau = app.test_client()
            nouveau.set_cookie(cookie.key, cookie.value)
            self.assertEqual(nouveau.get("/admin/").status_code, 200)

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
        # Les réglages s'ouvrent avec la même connexion que le reste.
        self.assertEqual(self.client.get("/admin/settings").status_code, 200)

    # ── toutes les pages admin ouvertes après une seule connexion ───────────

    def test_parametres_ouverts_apres_une_seule_connexion(self):
        response = self.client.get("/admin/settings")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Changer le mot de passe", response.get_data(as_text=True))

    def test_ancien_lien_deverrouillage_ouvre_les_parametres(self):
        response = self.client.get("/admin/unlock")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/admin/settings")
        page = self.client.get(response.headers["Location"])
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("Mot de passe incorrect.", page.get_data(as_text=True))

    def test_aucune_page_admin_ne_renvoie_au_deverrouillage(self):
        for path in (
            "/admin/",
            "/admin/masters",
            "/admin/demandes",
            "/admin/logiciels",
            "/admin/wiki",
            "/admin/settings",
            "/admin/journal",
            "/admin/export-pdf",
            "/admin/backup",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertNotIn(
                    "/admin/unlock", response.headers.get("Location", "")
                )

    def test_session_au_role_inconnu_ne_voit_pas_les_parametres(self):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "inconnu"
            session["admin_role"] = "inconnu"
            session["auth_epoch"] = 0

        self.assertEqual(self.client.get("/admin/settings").status_code, 403)
        self.assertEqual(self.client.get("/admin/unlock").status_code, 403)

    # ── lectures et écritures normales ──────────────────────────────────────

    def test_lecture_api_normale_reste_ouverte(self):
        """Un écran courant qui lit son API reste utilisable."""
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
