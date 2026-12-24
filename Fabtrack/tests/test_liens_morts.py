"""FabTrack : liens morts, hash Paramètres et routes retirées.

- Le lien /parametres#donnees_test ouvre réellement la section Données de test.
- Une route retirée ou inconnue répond proprement (404 JSON pour les API,
  page HTML sans trace technique pour les pages).
- Aucun gabarit ne référence une route morte.
"""

import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from werkzeug.test import EnvironBuilder

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _ROOT, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import app as app_module  # noqa: E402
import models  # noqa: E402
from auth_support import access_headers, login_admin  # noqa: E402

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
    '/api/template/classes',
    '/api/template/referents',
    '/api/template/preparateurs',
    '/api/import/classes',
    '/api/import/referents',
    '/api/import/preparateurs',
)


class LiensMortsFabTrackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-liens-morts-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        models.apply_starter_pack("empty")
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()
        login_admin(self.client)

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

    def test_lien_donnees_test_ouvre_la_bonne_section(self):
        export = self.client.get("/export").get_data(as_text=True)
        self.assertIn('href="/parametres#donnees_test"', export)
        parametres = self.client.get("/parametres").get_data(as_text=True)
        self.assertIn('id="section-donnees_test"', parametres)
        self.assertIn("'#donnees_test': 'donnees_test'", parametres)
        self.assertRegex(
            parametres,
            r"hashSections\[window\.location\.hash\][\s\S]{0,200}showSection\(section, btn\)",
        )
        self.assertIn("onclick=\"showSection('donnees_test',this)\"", parametres)

    def test_routes_retirees_repondent_proprement(self):
        for methode, chemin, action in (
            ("post", "/api/referents", None),
            ("post", "/api/preparateurs", None),
            ("get", "/api/template/classes", None),
            ("get", "/api/template/referents", None),
            ("post", "/api/import/classes", "fabtrack.import.csv"),
            ("post", "/api/import/preparateurs", "fabtrack.import.csv"),
        ):
            with self.subTest(methode=methode, chemin=chemin):
                entetes = access_headers(self.app, action) if action else None
                reponse = getattr(self.client, methode)(
                    chemin, json={}, headers=entetes
                )
                self.assertEqual(reponse.status_code, 404)
                self.assertEqual(
                    reponse.content_type.split(";")[0], "application/json"
                )
                corps = reponse.get_json()
                self.assertFalse(corps.get("success"))
                self.assertIn("error", corps)
                self.assertNotIn("Traceback", reponse.get_data(as_text=True))

        for chemin in (
            "/api/referents/mass-delete",
            "/api/preparateurs/mass-delete",
        ):
            with self.subTest(chemin=chemin):
                reponse = self.client.post(
                    chemin,
                    json={"ids": [1]},
                    headers=access_headers(self.app, "fabtrack.ref.bulk"),
                )
                self.assertEqual(reponse.status_code, 400)
                self.assertEqual(
                    reponse.content_type.split(";")[0], "application/json"
                )
                self.assertFalse(reponse.get_json().get("success"))
                self.assertNotIn("Traceback", reponse.get_data(as_text=True))

        for chemin in (
            "/admin/profs",
            "/prof/jeton",
            "/personnes/ajouter",
            "/personnes/modifier/1",
        ):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 404)
                self.assertEqual(
                    reponse.content_type.split(";")[0], "text/html"
                )
                texte = reponse.get_data(as_text=True)
                self.assertNotIn("Traceback", texte)

    def test_aucun_gabarit_ne_reference_une_route_morte(self):
        templates = Path(_APP_DIR) / "templates"
        for chemin in sorted(templates.rglob("*.html")):
            source = chemin.read_text(encoding="utf-8")
            for interdit in ROUTES_MORTES_INTERDITES:
                with self.subTest(gabarit=chemin.name, motif=interdit):
                    self.assertNotIn(interdit, source)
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
                     "/stock/static/", "/missions/static/")
                ) or cible.endswith("/"):
                    continue
                with self.subTest(gabarit=chemin.name, cible=cible):
                    self.assertTrue(
                        self._chemin_existe(cible),
                        f"{chemin.name} pointe vers {cible}",
                    )


if __name__ == "__main__":
    unittest.main()
