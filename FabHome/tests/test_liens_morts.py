"""FabHome : fiche absente propre et gabarits sans route morte.

Un lien vers une fiche supprimée (par exemple depuis FabTrack ou PretGo) doit
afficher une page « Fiche absente » lisible, jamais une erreur technique ni une
redirection silencieuse.
"""

import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from werkzeug.test import EnvironBuilder

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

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


class LiensMortsFabHomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-liens-morts-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models
        cls._old_models_db = fabhome_models.DB_PATH
        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
            session['admin_unlocked_at'] = time.time()

    @classmethod
    def tearDownClass(cls):
        cls.models.DB_PATH = cls._old_models_db
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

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

    def test_fiche_absente_affiche_une_page_propre(self):
        for chemin in (
            '/annuaire/personne/h-9999',
            '/annuaire/personne/h-9999/modifier',
        ):
            with self.subTest(chemin=chemin):
                reponse = self.admin.get(chemin)
                self.assertEqual(reponse.status_code, 404)
                self.assertEqual(
                    reponse.content_type.split(';')[0], 'text/html'
                )
                texte = reponse.get_data(as_text=True)
                self.assertIn('Fiche absente', texte)
                self.assertIn('h-9999', texte)
                self.assertIn('href="/annuaire"', texte)
                self.assertIn('href="/annuaire/ajouter"', texte)
                self.assertNotIn('Traceback', texte)
                self.assertNotIn('{"error"', texte)

    def test_modification_fiche_absente_reste_une_page_propre(self):
        reponse = self.admin.post(
            '/annuaire/personne/h-9999/modifier',
            data={'nom': 'Fantome', 'prenom': 'Test', 'type': 'externe'},
        )
        self.assertEqual(reponse.status_code, 404)
        self.assertIn('Fiche absente', reponse.get_data(as_text=True))

    def test_compte_keycloak_fiche_absente_message_clair(self):
        reponse = self.admin.post(
            '/annuaire/personne/h-9999/compte-keycloak',
            data={'action': 'detacher', 'next': '/annuaire'},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/annuaire?err=', reponse.headers['Location'])
        page = self.admin.get(reponse.headers['Location'])
        self.assertEqual(page.status_code, 200)
        texte = page.get_data(as_text=True)
        self.assertIn('Fiche absente', texte)
        self.assertNotIn('Traceback', texte)

    def test_aucun_gabarit_ne_reference_une_route_morte(self):
        templates = Path(_APP_DIR) / 'templates'
        for chemin in sorted(templates.rglob('*.html')):
            source = chemin.read_text(encoding='utf-8')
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
