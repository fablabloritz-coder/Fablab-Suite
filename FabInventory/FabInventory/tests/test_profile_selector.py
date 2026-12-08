"""Sélecteur de profil dans FabInventory (pièce 3, P56).

Le composant vient de `fabsuite_core.profile` ; ces tests vérifient qu'il est
branché en haut à gauche du contenu, qu'il n'ajoute aucune exigence de connexion
et que la déconnexion passe bien par la route historique `/admin/logout`.
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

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
        # Client neuf à chaque cas : une session ouverte ne fuit pas d'un test
        # à l'autre (le compte connecté n'a pas de bouton FabDesk).
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
        for cle in OIDC_VARS:
            os.environ.pop(cle, None)

    def tearDown(self):
        app.static_folder = self._orig_static
        for cle in OIDC_VARS:
            os.environ.pop(cle, None)

    def test_non_connecte_discret_sans_sso(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-fs-profil", html)
        self.assertIn("Se connecter", html)
        self.assertNotIn("Se déconnecter", html)
        self.assertNotIn("Se connecter avec FabDesk", html)
        self.assertIn("fs-profil-silhouette", html)
        # Sans SSO, « Se connecter » mène au formulaire local existant.
        self.assertIn("href=\"/admin/login?next=", html)

    def test_les_pages_publiques_ne_demandent_pas_de_connexion(self):
        for chemin in ("/", "/roadmaps", "/search", "/compare"):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 200)

    def test_connecte_affiche_le_nom_et_les_actions(self):
        login_admin(self.client)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Compte local", html)
        self.assertIn("Se déconnecter", html)
        self.assertIn("Changer de profil", html)
        # Compte local sans nom affiché : repli documenté « admin » → « A ».
        self.assertIn(">A<", html)

    def test_deconnexion_passe_par_la_route_historique(self):
        login_admin(self.client)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/fabsuite/deconnexion"', html)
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

    def test_avatar_depose_prend_le_pas_sur_les_initiales(self):
        dossier = tempfile.mkdtemp(prefix="fabinventory-static-")
        try:
            (Path(dossier) / "avatars").mkdir()
            (Path(dossier) / "avatars" / "admin.png").write_bytes(
                b"\x89PNG\r\n\x1a\n"
            )
            app.static_folder = dossier
            login_admin(self.client)
            html = self.client.get("/").get_data(as_text=True)
            self.assertIn("fs-profil-image", html)
            self.assertIn("/static/avatars/admin.png", html)
            self.assertNotIn("fs-profil-initiales", html)
            image = self.client.get("/static/avatars/admin.png")
            self.assertEqual(image.status_code, 200)
            image.close()
        finally:
            shutil.rmtree(dossier, ignore_errors=True)

    def test_sans_avatar_les_initiales_reviennent(self):
        login_admin(self.client)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("fs-profil-initiales", html)
        self.assertNotIn("fs-profil-image", html)

    def test_bouton_fabdesk_masque_sans_configuration(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("FabDesk", html)
        self.assertNotIn("/oidc/login", html)

    def test_bouton_fabdesk_visible_avec_un_sso_complet(self):
        os.environ.update(
            {
                "FABSUITE_OIDC_ENABLED": "1",
                "FABSUITE_OIDC_ISSUER": "https://auth.example/realms/test",
                "FABSUITE_OIDC_CLIENT_ID": "fabsuite",
                "FABSUITE_OIDC_REDIRECT_URL": "https://app.example/oidc/callback",
            }
        )
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Se connecter avec FabDesk", html)
        self.assertIn("/oidc/login", html)

    def test_page_hors_gabarit_sans_selecteur(self):
        # La page de connexion n'hérite pas de `base.html` : elle n'affiche pas
        # le sélecteur, et c'est voulu (pas de pastille dans le formulaire).
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertEqual(self.client.get("/admin/login").status_code, 200)
        self.assertNotIn("data-fs-profil", html)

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
