"""Test PWA FabBoard : manifeste servi et icônes aux bonnes dimensions."""

import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


def png_size(path):
    with open(path, 'rb') as handle:
        data = handle.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise AssertionError(f'{path} n\'est pas un PNG')
    return struct.unpack('>II', data[16:24])


class FabBoardPwaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-pwa-')
        cls._old_db = models.DB_PATH
        models.DB_PATH = os.path.join(cls._tmpdir, 'test.db')
        models.init_db()
        models.migrate_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            app_module.app.config['TESTING'] = True
            app_module._db_initialized = True
            cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        models.DB_PATH = cls._old_db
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

    def test_retour_fabhome_present_sur_accueil(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('id="fabsuiteHomeLink"', page)
        self.assertIn('target="fabsuite-fabhome"', page)
        self.assertIn('js/fabsuite-home-link.js', page)

    def test_icones_existent_aux_bonnes_dimensions(self):
        for size in (192, 512):
            path = os.path.join(
                _APP_DIR, 'static', 'img', f'icon-{size}.png')
            self.assertEqual(png_size(path), (size, size))

    def test_ancien_manifest_json_redirige(self):
        self.assertFalse(
            os.path.exists(os.path.join(_APP_DIR, 'static', 'manifest.json')))
        response = self.client.get('/static/manifest.json')
        self.assertIn(response.status_code, (301, 308))
        self.assertTrue(
            response.headers['Location'].endswith('manifest.webmanifest'))


if __name__ == '__main__':
    unittest.main()
