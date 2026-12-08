"""Test PWA FabInventory : manifeste servi et icônes aux bonnes dimensions."""

import json
import os
import shutil
import struct
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix='fabinventory-pwa-')
os.environ['DB_PATH'] = os.path.join(_MODULE_TMP, 'test.db')
os.environ['UPLOAD_FOLDER'] = os.path.join(_MODULE_TMP, 'uploads')
os.environ['SECRET_KEY'] = 'tests'

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from app import app, init_db  # noqa: E402


def png_size(path):
    with open(path, 'rb') as handle:
        data = handle.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise AssertionError(f'{path} n\'est pas un PNG')
    return struct.unpack('>II', data[16:24])


class FabInventoryPwaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        with app.app_context():
            init_db()
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_MODULE_TMP, ignore_errors=True)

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


if __name__ == '__main__':
    unittest.main()
