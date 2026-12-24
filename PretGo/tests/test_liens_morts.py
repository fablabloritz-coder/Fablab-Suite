"""PretGo : liens morts et routes retirées.

Une route retirée doit répondre par une page propre (404 lisible, sans trace
technique) et aucun gabarit ne doit référencer une route morte.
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
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import database  # noqa: E402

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


class LiensMortsTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-liens-morts-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-liens-morts')
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['must_change_password'] = False

    def _chemin_existe(self, chemin):
        adapter = self.app.url_map.bind_to_environ(
            EnvironBuilder().get_environ()
        )
        for methode in ('GET', 'POST', 'PUT', 'DELETE'):
            try:
                adapter.match(chemin, method=methode)
                return True
            except Exception:
                continue
        return False

    def test_routes_retirees_repondent_une_404_propre(self):
        for methode, chemin in (
            ('get', '/personnes/ajouter'),
            ('post', '/personnes/ajouter'),
            ('get', '/personnes/modifier/1'),
            ('post', '/personnes/supprimer/1'),
            ('get', '/admin/profs'),
            ('get', '/prof/jeton'),
            ('post', '/api/prof/jeton/demandes'),
        ):
            with self.subTest(methode=methode, chemin=chemin):
                client = self.admin if methode == 'get' else self.admin
                reponse = client.open(chemin, method=methode.upper())
                self.assertEqual(reponse.status_code, 404)
                self.assertEqual(
                    reponse.content_type.split(';')[0], 'text/html'
                )
                texte = reponse.get_data(as_text=True)
                self.assertIn('Page introuvable', texte)
                self.assertNotIn('Traceback', texte)

    def test_aucun_gabarit_ne_reference_une_route_morte(self):
        templates = Path(_APP_DIR) / 'templates'
        for chemin in sorted(templates.rglob('*.html')):
            source = chemin.read_text(encoding='utf-8')
            for interdit in ROUTES_MORTES_INTERDITES:
                with self.subTest(gabarit=chemin.name, motif=interdit):
                    self.assertNotIn(interdit, source)
            for cible in re.findall(
                r'(?:href|action)=["\'](/[^"\'{}%#?\s]+)', source
            ):
                if cible.startswith(
                    ('/static/', '/uploads/', '/api/fabsuite/', '/fabsuite/')
                ) or cible.endswith('/'):
                    continue
                with self.subTest(gabarit=chemin.name, cible=cible):
                    self.assertTrue(
                        self._chemin_existe(cible),
                        f"{chemin.name} pointe vers {cible}",
                    )


if __name__ == '__main__':
    unittest.main()
