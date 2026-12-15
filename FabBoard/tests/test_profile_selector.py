"""Sélecteur de profil sur FabBoard (pièce 3, P55).

L'affichage public de FabBoard (le dashboard TV, routes `/` et `/ecran/<n>`)
ne montre aucune plaque « Se connecter » tant que personne n'est connecté ;
dès qu'un compte local est ouvert, le sélecteur apparaît. Les pages
d'administration l'affichent dans leur barre.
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


class ProfileSelectorTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-profil-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            app_module.app.config['TESTING'] = True
            app_module._db_initialized = True
            cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()

    def _connecte(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
        return client

    def test_la_tv_publique_ne_montre_rien_sans_session(self):
        for chemin in ('/', '/ecran/2'):
            with self.subTest(chemin=chemin):
                html = self.client.get(chemin).get_data(as_text=True)
                self.assertNotIn('data-fs-profil', html)
                self.assertNotIn('Se connecter', html)

    def test_la_tv_ne_montre_aucun_compte_meme_connecte(self):
        # B1 : la pastille d'initiales restait collée sous le bandeau beta.
        # Le compte reste dans la barre des pages d'administration.
        client = self._connecte()
        for chemin in ('/', '/ecran/2'):
            with self.subTest(chemin=chemin):
                html = client.get(chemin).get_data(as_text=True)
                self.assertNotIn('data-fs-profil', html)
                self.assertNotIn('fs-profil-initiales', html)
                self.assertNotIn('Quitter le poste', html)

    def test_les_pages_d_administration_affichent_le_selecteur(self):
        # Ces pages étaient déjà réservées à l'administration (302 vers
        # /admin/login) : P55 ne change rien à ces protections.
        client = self._connecte()
        for chemin in ('/parametres', '/slides', '/medias'):
            with self.subTest(chemin=chemin):
                html = client.get(chemin).get_data(as_text=True)
                self.assertIn('data-fs-profil', html)
                self.assertIn('Quitter le poste', html)

    def test_les_pages_publiques_ne_demandent_pas_de_connexion(self):
        for chemin in ('/', '/ecran/2'):
            with self.subTest(chemin=chemin):
                self.assertEqual(self.client.get(chemin).status_code, 200)
        for chemin in ('/parametres', '/slides', '/medias'):
            with self.subTest(chemin=chemin):
                self.assertEqual(self.client.get(chemin).status_code, 302)

    def test_css_et_js_servis(self):
        css = self.client.get('/fabsuite/profil/profil.css')
        js = self.client.get('/fabsuite/profil/profil.js')
        self.assertEqual(css.status_code, 200)
        self.assertEqual(js.status_code, 200)
        self.assertIn(b'.fs-profil', css.data)
        self.assertIn(b'data-fs-profil', js.data)
        css.close()
        js.close()


if __name__ == '__main__':
    unittest.main()
