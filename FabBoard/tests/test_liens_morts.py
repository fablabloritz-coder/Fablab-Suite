"""FabBoard : fichiers orphelins retirés, routes mortes et gabarits propres.

- L'ancien gabarit widgets/missions.html, le script dashboard_legacy.js, le
  script test_api.py et create_demo_slide.py sont absents.
- /api/missions, qui n'existe plus, répond une 404 JSON propre.
- Aucun gabarit ne référence une route morte ni un endpoint url_for absent.
"""

import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from werkzeug.test import EnvironBuilder

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import models  # noqa: E402

with mock.patch("sync_worker.start_sync_worker", return_value=None), \
     mock.patch("sync_worker.stop_sync_worker", return_value=None):
    import app as app_module  # noqa: E402

from access_support import enable_auto_access  # noqa: E402

APP = Path(_APP_DIR)

ROUTES_MORTES_INTERDITES = (
    '/personnes/ajouter',
    '/personnes/modifier',
    '/personnes/supprimer',
    'mode=ajouter',
    '/admin/profs',
    '/prof/',
    '/api/prof/',
    '/api/missions',
    '/api/referents',
    '/api/preparateurs',
)


class LiensMortsFabBoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-liens-morts-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()
        cls.app = app_module.app
        cls.app.config["TESTING"] = True
        app_module._db_initialized = True
        enable_auto_access(cls.app)

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    def _chemin_existe(self, chemin):
        adapter = self.app.url_map.bind_to_environ(
            EnvironBuilder().get_environ()
        )
        for methode in ("GET", "POST", "PUT", "DELETE"):
            try:
                adapter.match(chemin, method=methode)
                return True
            except Exception:
                continue
        return False

    def test_fichiers_orphelins_supprimes(self):
        for relatif in (
            "templates/widgets/missions.html",
            "static/js/dashboard_legacy.js",
            "test_api.py",
            "create_demo_slide.py",
        ):
            with self.subTest(fichier=relatif):
                self.assertFalse((APP / relatif).exists())

    def test_api_missions_retiree_repond_404_json_propre(self):
        reponse = self.admin.get("/api/missions")
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(
            reponse.content_type.split(";")[0], "application/json"
        )
        self.assertEqual(
            reponse.get_json(), {"error": "Ressource introuvable"}
        )
        self.assertNotIn("Traceback", reponse.get_data(as_text=True))

    def test_routes_retirees_repondent_proprement(self):
        for chemin in (
            "/admin/profs",
            "/prof/jeton",
            "/personnes/ajouter",
        ):
            with self.subTest(chemin=chemin):
                reponse = self.admin.get(chemin)
                self.assertIn(reponse.status_code, (302, 404))
                texte = reponse.get_data(as_text=True)
                self.assertNotIn("Traceback", texte)

    def test_aucun_gabarit_ne_reference_une_route_morte(self):
        templates = APP / "templates"
        for chemin in sorted(templates.rglob("*.html")):
            source = chemin.read_text(encoding="utf-8")
            for interdit in ROUTES_MORTES_INTERDITES:
                with self.subTest(gabarit=chemin.name, motif=interdit):
                    self.assertNotIn(interdit, source)
            self.assertNotIn("widgets/missions.html", source)
            for endpoint in re.findall(
                r"url_for\(\s*['\"]([^'\"]+)['\"]", source
            ):
                with self.subTest(gabarit=chemin.name, endpoint=endpoint):
                    self.assertIn(endpoint, self.app.view_functions)
            for cible in re.findall(
                r"(?:href|action)=[\"'](/[^\"'{}%#?\s]+)", source
            ):
                if cible.startswith(
                    ("/static/", "/uploads/", "/api/fabsuite/", "/fabsuite/",
                     "/media/", "/widgets/static/")
                ) or cible.endswith("/"):
                    continue
                with self.subTest(gabarit=chemin.name, cible=cible):
                    self.assertTrue(
                        self._chemin_existe(cible),
                        f"{chemin.name} pointe vers {cible}",
                    )


if __name__ == "__main__":
    unittest.main()
