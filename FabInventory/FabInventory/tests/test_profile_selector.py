"""Controle d'acces unique dans l'en-tete FabInventory (coquille commune).

Le selecteur de profil qui vivait en haut a gauche du contenu a ete retire :
seul l'en-tete montre « Connexion » hors session, ou l'avatar et le nom en
session. Ces tests verifient ce contrat et gardent les routes historiques de
deconnexion et de changement de profil.
"""

import os
import shutil
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-profil-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests-profil-selecteur-cle-longue-0123456789abcdef"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import app, init_db  # noqa: E402

OIDC_VARS = (
    "FABSUITE_OIDC_ENABLED",
    "FABSUITE_OIDC_ISSUER",
    "FABSUITE_OIDC_CLIENT_ID",
    "FABSUITE_OIDC_REDIRECT_URL",
)


class ProfileSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        cls._orig_static = app.static_folder
        with app.app_context():
            init_db()

    @classmethod
    def tearDownClass(cls):
        app.static_folder = cls._orig_static
        shutil.rmtree(_MODULE_TMP, ignore_errors=True)

    def setUp(self):
        # Client neuf a chaque cas : une session ouverte ne fuit pas d'un test
        # a l'autre.
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
        for cle in OIDC_VARS:
            os.environ.pop(cle, None)

    def tearDown(self):
        app.static_folder = self._orig_static
        for cle in OIDC_VARS:
            os.environ.pop(cle, None)

    def test_entete_seul_controle_hors_session(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertEqual(html.count('class="navbar-nav ms-auto fi-compte"'), 1)
        self.assertNotIn("data-fs-profil", html)
        self.assertIn("fi-btn-connexion", html)
        self.assertIn('href="/admin/login"', html)
        self.assertNotIn("Quitter le poste", html)

    def test_les_pages_publiques_ne_demandent_pas_de_connexion(self):
        for chemin in ("/", "/roadmaps", "/search", "/compare"):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 200)

    def test_entete_connecte_avatar_et_nom(self):
        login_admin(self.client)
        html = self.client.get("/").get_data(as_text=True)
        self.assertEqual(html.count('class="navbar-nav ms-auto fi-compte"'), 1)
        self.assertNotIn("data-fs-profil", html)
        self.assertIn('class="fi-avatar"', html)
        self.assertIn(">A</span>", html)
        self.assertIn('class="fi-nom"', html)
        self.assertIn("Quitter le poste", html)
        self.assertIn("data-fs-quitter-poste", html)
        self.assertIn('href="/admin/logout"', html)

    def test_deconnexion_passe_par_la_route_historique(self):
        login_admin(self.client)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/admin/logout"', html)
        alias = self.client.get("/fabsuite/deconnexion")
        self.assertEqual(alias.status_code, 302)
        self.assertEqual(alias.headers["Location"], "/admin/logout")
        sortie = self.client.get(alias.headers["Location"])
        self.assertEqual(sortie.status_code, 302)
        self.assertIn("/admin/login", sortie.headers["Location"])
        with self.client.session_transaction() as sess:
            self.assertNotIn("admin_logged_in", sess)

    def test_changer_de_profil_ferme_la_session(self):
        login_admin(self.client)
        reponse = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])
        with self.client.session_transaction() as sess:
            self.assertNotIn("admin_logged_in", sess)

    def test_page_hors_gabarit_sans_controle_dans_le_corps(self):
        # La page de connexion garde sa propre logique d'administration : pas
        # de controle d'acces du gabarit commun dans son corps.
        reponse = self.client.get("/admin/login")
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertNotIn("data-fs-profil", html)
        self.assertNotIn('class="navbar-nav ms-auto fi-compte"', html)

    def test_css_et_js_servis(self):
        css = self.client.get("/fabsuite/profil/profil.css")
        js = self.client.get("/fabsuite/profil/profil.js")
        self.assertEqual(css.status_code, 200)
        self.assertEqual(js.status_code, 200)
        self.assertIn(b".fs-profil", css.data)
        self.assertIn(b"data-fs-profil", js.data)
        css.close()
        js.close()


if __name__ == "__main__":
    unittest.main()
