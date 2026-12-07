"""Tests PWA de FabHome : manifeste, fenêtres nommées et page d'installation."""

import json
import os
import re
import shutil
import struct
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


def png_size(path):
    with open(path, 'rb') as handle:
        data = handle.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise AssertionError(f'{path} n\'est pas un PNG')
    return struct.unpack('>II', data[16:24])


class FabHomePwaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-pwa-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models

        cls._old_models_db = fabhome_models.DB_PATH
        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()

        import app as app_module

        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        import models as fabhome_models

        fabhome_models.DB_PATH = cls._old_models_db
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_manifeste_servi_en_200(self):
        response = self.client.get('/static/manifest.webmanifest')
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/manifest+json',
                      response.headers.get('Content-Type', ''))
        data = json.loads(response.data)
        self.assertEqual(data['display'], 'standalone')
        self.assertNotIn('fullscreen', response.get_data(as_text=True))
        self.assertEqual(
            {icon['sizes'] for icon in data['icons']},
            {'192x192', '512x512'})

    def test_icones_existent_aux_bonnes_dimensions(self):
        for size in (192, 512):
            path = os.path.join(
                _APP_DIR, 'static', 'img', f'icon-{size}.png')
            self.assertEqual(png_size(path), (size, size))

    def test_le_lanceur_nomme_les_fenetres(self):
        body = self.client.get('/').get_data(as_text=True)
        for app_id in ('pretgo', 'fabtrack', 'fabboard', 'fabinventory'):
            self.assertIn(f'target="fabsuite-{app_id}"', body)
        self.assertIn('data-lz-install', body)
        self.assertIn("Installer l'application", body)

    def test_page_installation_explique_le_repli_http(self):
        body = self.client.get('/installer').get_data(as_text=True)
        self.assertIn("Installer l'application", body)
        self.assertIn('id="repli"', body)
        self.assertIn('msedge --app=', body)
        self.assertIn('chrome --app=', body)
        self.assertIn('https://', body)
        self.assertIn('localhost', body)
        self.assertIn('http://', body)

    def test_raccourci_vers_une_app_reutilise_sa_fenetre(self):
        from routes.launcher import _window_targets
        import models as fabhome_models

        targets = _window_targets([
            {'app_id': 'pretgo', 'url': 'http://localhost:5000'},
        ])
        self.assertEqual(
            targets[('http', 'localhost', 5000)], 'fabsuite-pretgo')

        group = fabhome_models.get_shortcut_groups()[0]
        shortcut_id = fabhome_models.create_shortcut(
            'PretGo test', 'http://localhost:5000/raccourci', 'bi-clock', '',
            group['id'])
        try:
            body = self.client.get('/').get_data(as_text=True)
            lien = re.search(
                r'<a class="lz-shortcut[^>]*href="http://localhost:5000/raccourci"[^>]*>',
                body)
            self.assertIsNotNone(lien)
            self.assertIn('target="fabsuite-pretgo"', lien.group(0))
            self.assertNotIn('noopener', lien.group(0))
        finally:
            fabhome_models.delete_shortcut(shortcut_id)

    def test_filtre_de_fenetre_pour_les_raccourcis_du_tableau_de_bord(self):
        from routes.pages import window_target

        targets = {('http', 'localhost', 5000): 'fabsuite-pretgo'}
        self.assertEqual(
            window_target('http://localhost:5000/pret', targets),
            'fabsuite-pretgo')
        self.assertEqual(
            window_target('https://example.com/', targets), '_blank')


if __name__ == '__main__':
    unittest.main()
