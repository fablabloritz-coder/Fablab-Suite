"""Non-régression : le dashboard TV FabBoard reste public.

L'administration ne doit protéger que la configuration (slides, médias,
paramètres). L'affichage et le rendu des widgets restent accessibles sans
connexion, y compris pour un écran dédié.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


class PublicDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-public-usage-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()

        # Neutraliser le worker de synchronisation (threads) avant l'import
        # de l'application, comme les autres tests FabBoard.
        with mock.patch("sync_worker.start_sync_worker", return_value=None), \
             mock.patch("sync_worker.stop_sync_worker", return_value=None):
            import app as app_module
            from access_support import enable_auto_access
            enable_auto_access(app_module.app)
            app_module.app.config["TESTING"] = True
            app_module._db_initialized = True
            cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()

    def test_dashboard_et_ecran_dedie_publics(self):
        for path in ("/", "/ecran/2"):
            with self.subTest(path=path):
                reponse = self.client.get(path)
                self.assertEqual(reponse.status_code, 200)

    def test_rendu_des_widgets_public(self):
        reponse = self.client.post(
            "/api/widgets/compteurs/render", json={"config": {}}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertTrue(reponse.get_json()["success"])

    def test_lectures_d_affichage_publiques(self):
        for path in ("/api/display/config", "/api/display/slides",
                     "/api/display/override-status",
                     "/api/display/status-banner", "/api/theme",
                     "/api/server-time"):
            with self.subTest(path=path):
                reponse = self.client.get(path)
                self.assertEqual(reponse.status_code, 200, path)

    def test_lecture_des_reglages_fermee_sans_connexion(self):
        """Les API de configuration ne sont plus lisibles par un visiteur."""
        for path in ("/api/slides", "/api/slides/1", "/api/layouts",
                     "/api/widgets", "/api/parametres", "/api/medias",
                     "/api/sources", "/api/sources/by-type/fabtrack",
                     "/api/sources/types", "/api/worker/status",
                     "/api/cache/1", "/api/tenor/search"):
            with self.subTest(path=path):
                reponse = self.client.get(path)
                self.assertEqual(reponse.status_code, 401, path)
                self.assertIn("error", reponse.get_json())

    def test_parametres_lisibles_par_admin(self):
        admin = self.app.test_client()
        with admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
        for path in ("/api/slides", "/api/layouts", "/api/widgets",
                     "/api/parametres", "/api/medias", "/api/sources",
                     "/api/sources/types"):
            with self.subTest(path=path):
                reponse = admin.get(path)
                self.assertEqual(reponse.status_code, 200, path)

    def test_ecritures_de_slides_medias_et_config_refusees(self):
        """Aucune écriture de configuration n'est ouverte à un visiteur."""
        client = self.client
        writes = [
            ("post", "/api/slides", {"nom": "Visiteur", "layout_id": 1}),
            ("put", "/api/slides/1", {"nom": "Visiteur"}),
            ("delete", "/api/slides/1", None),
            ("patch", "/api/slides/reorder", {"order": []}),
            ("delete", "/api/slides/all", None),
            ("post", "/api/slides/demo/generate", {}),
            ("post", "/api/upload", None),
            ("post", "/api/upload-video", None),
            ("delete", "/api/medias/inconnu.png", None),
            ("put", "/api/parametres/titre", {"valeur": "Visiteur"}),
            ("put", "/api/theme", {"mode": "clair"}),
            ("post", "/api/sources", {"nom": "Visiteur"}),
            ("put", "/api/sources/1", {"nom": "Visiteur"}),
            ("delete", "/api/sources/1", None),
            ("post", "/api/sources/1/test", {}),
            ("post", "/api/sources/1/resync", {}),
            ("post", "/api/cache/1/refresh", {}),
            ("delete", "/api/cache", None),
        ]
        for method, path, payload in writes:
            with self.subTest(path=f"{method.upper()} {path}"):
                kwargs = {"json": payload} if payload is not None else {}
                reponse = getattr(client, method)(path, **kwargs)
                self.assertEqual(reponse.status_code, 401, path)

    def test_ecriture_refusee_ne_modifie_rien(self):
        db = models.get_db()
        try:
            avant = db.execute("SELECT COUNT(*) FROM slides").fetchone()[0]
        finally:
            db.close()
        self.client.post("/api/slides", json={"nom": "Visiteur", "layout_id": 1})
        db = models.get_db()
        try:
            apres = db.execute("SELECT COUNT(*) FROM slides").fetchone()[0]
        finally:
            db.close()
        self.assertEqual(apres, avant)

    def test_admin_peut_toujours_ecrire(self):
        admin = self.app.test_client()
        with admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
        reponse = admin.put("/api/theme", json={"mode": "clair"})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        reponse = admin.put(
            "/api/parametres/titre", json={"valeur": "Admin"})
        self.assertEqual(reponse.status_code, 200, reponse.data)

    def test_parametres_proteges_sans_connexion(self):
        reponse = self.client.get("/parametres")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])

    def test_ecriture_de_configuration_refusee_sans_connexion(self):
        reponse = self.client.post("/api/slides", json={})
        self.assertEqual(reponse.status_code, 401)
        self.assertIn("error", reponse.get_json())

    def test_role_non_admin_refuse_sur_les_reglages(self):
        """Une session authentifiée sans rôle admin ne lit ni ne modifie."""
        staff = self.app.test_client()
        with staff.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "staff"
            session["admin_role"] = "staff"
        for path in ("/slides", "/parametres", "/medias", "/test-api"):
            with self.subTest(page=path):
                reponse = staff.get(path)
                self.assertEqual(reponse.status_code, 403, path)
                self.assertIn("Accès refusé", reponse.get_data(as_text=True))
        for method, path, payload in (
            ("get", "/api/slides", None),
            ("get", "/api/parametres", None),
            ("get", "/api/sources", None),
            ("get", "/api/medias", None),
            ("put", "/api/parametres/titre", {"valeur": "staff"}),
            ("put", "/api/theme", {"mode": "clair"}),
            ("post", "/api/slides", {"nom": "staff", "layout_id": 1}),
            ("delete", "/api/slides/all", None),
        ):
            with self.subTest(route=f"{method.upper()} {path}"):
                kwargs = {"json": payload} if payload is not None else {}
                reponse = getattr(staff, method)(path, **kwargs)
                self.assertEqual(reponse.status_code, 403, path)
                self.assertIn("error", reponse.get_json())
        # L'affichage TV reste public même avec une session non admin.
        for path in ("/", "/api/display/config", "/api/display/slides",
                     "/api/theme"):
            with self.subTest(public=path):
                self.assertEqual(staff.get(path).status_code, 200, path)

    def test_session_sans_role_refusee_sur_les_reglages(self):
        """Fail-closed : une session sans rôle admin n'ouvre pas les réglages."""
        sans_role = self.app.test_client()
        with sans_role.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "inconnu"
        self.assertEqual(sans_role.get("/parametres").status_code, 403)
        self.assertEqual(sans_role.get("/api/parametres").status_code, 403)
        self.assertEqual(sans_role.get("/").status_code, 200)

    def test_connexion_utilise_le_logo_combo(self):
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn('src="/static/img/combo_fabboard.png"', html)
        self.assertNotIn("logo-fabboard.png", html)
        self.assertNotIn(">FL<", html)

    def test_entete_utilise_le_logo_combo(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
        html = client.get("/parametres").get_data(as_text=True)
        self.assertIn("/static/img/combo_fabboard.png", html)
        self.assertIn('class="fb-logo"', html)
        self.assertNotIn("navbar-logo", html)
        self.assertNotIn("fb-logo-repli", html)

    def test_tv_sans_en_tete_ni_pied(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("dashboard-tv", html)
        self.assertNotIn("<nav", html)
        self.assertNotIn("fb-pied", html)
        self.assertNotIn("fb-entete", html)


if __name__ == "__main__":
    unittest.main()
