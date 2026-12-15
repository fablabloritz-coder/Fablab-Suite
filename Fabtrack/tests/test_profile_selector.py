"""Sélecteur de profil dans Fabtrack (pièce 3, P54).

Le composant vient de `fabsuite_core` ; ces tests vérifient qu'il est bien
branché dans l'en-tête, qu'il n'ajoute aucune exigence de connexion et que
l'avatar déposé à la main prend le pas sur les initiales.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import app as app_module
import models
from auth_support import login_admin

OIDC_VARS = (
    "FABSUITE_OIDC_ENABLED",
    "FABSUITE_OIDC_ISSUER",
    "FABSUITE_OIDC_CLIENT_ID",
    "FABSUITE_OIDC_REDIRECT_URL",
)


class ProfileSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-profil-")

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        models.apply_starter_pack("empty")

        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app
        cls._orig_static = cls.app.static_folder

    @classmethod
    def tearDownClass(cls):
        cls.app.static_folder = cls._orig_static
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()
        for cle in OIDC_VARS:
            os.environ.pop(cle, None)

    def tearDown(self):
        self.app.static_folder = self._orig_static
        for cle in OIDC_VARS:
            os.environ.pop(cle, None)

    def test_non_connecte_discret_sans_sso(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-fs-profil", html)
        self.assertIn("Se connecter", html)
        self.assertNotIn("Quitter le poste", html)
        self.assertNotIn("Se connecter avec FabDesk", html)
        self.assertIn("fs-profil-silhouette", html)

    def test_les_pages_publiques_ne_demandent_pas_de_connexion(self):
        for chemin in (
            "/",
            "/historique",
            "/statistiques",
            "/calculateur",
            "/etat-machines",
            "/export",
            "/stock/",
            "/missions/",
        ):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 200)

    def test_connecte_affiche_le_nom_et_les_actions(self):
        login_admin(self.client)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Compte local", html)
        self.assertIn("Quitter le poste", html)
        self.assertIn("data-fs-quitter-poste", html)
        self.assertIn('href="/admin/logout"', html)
        self.assertIn("Changer de profil", html)
        # Compte local sans nom affiché : repli documenté « admin » → « A ».
        self.assertIn(">A<", html)

    def test_avatar_depose_prend_le_pas_sur_les_initiales(self):
        dossier = tempfile.mkdtemp(prefix="fabtrack-static-")
        try:
            (Path(dossier) / "avatars").mkdir()
            (Path(dossier) / "avatars" / "admin.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            self.app.static_folder = dossier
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

    def test_changer_de_profil_ferme_la_session(self):
        login_admin(self.client)
        reponse = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])
        with self.client.session_transaction() as sess:
            self.assertNotIn("admin_logged_in", sess)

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
