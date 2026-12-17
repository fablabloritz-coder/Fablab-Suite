"""Rendu réel du widget Missions FabBoard : classe de thème clair/sombre.

Le template reçoit la configuration via `/api/widgets/fabtrack_missions/render`
et pose sur sa racine `fs-widget-theme-clair` ou `fs-widget-theme-sombre`. Le
défaut (`sombre`) reprend le thème actuel du tableau de bord TV ; une valeur
inconnue retombe aussi sur `sombre`. Ce test passe par Flask pour vérifier le
vrai rendu Jinja et l'échappement de la configuration dans le script.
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

CODE = 'fabtrack_missions'


class MissionsWidgetRenduThemeTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-missions-theme-')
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
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _render(self, config):
        response = self.client.post(
            f'/api/widgets/{CODE}/render',
            json={'config': config, 'widget_id': 'theme-test'},
        )
        self.assertEqual(response.status_code, 200, response.data)
        result = response.get_json()
        self.assertTrue(result['success'])
        return result['html']

    @staticmethod
    def _racine(html):
        return html.split('>', 1)[0]

    def test_defaut_sombre_sans_theme(self):
        racine = self._racine(self._render({}))
        self.assertIn('fs-widget-theme-sombre', racine)
        self.assertIn('data-widget-theme="sombre"', racine)
        self.assertNotIn('fs-widget-theme-clair', racine)

    def test_theme_clair(self):
        racine = self._racine(self._render({'theme': 'clair'}))
        self.assertIn('fs-widget-theme-clair', racine)
        self.assertIn('data-widget-theme="clair"', racine)
        self.assertNotIn('fs-widget-theme-sombre', racine)

    def test_alias_light_accepte(self):
        racine = self._racine(self._render({'theme': 'light'}))
        self.assertIn('fs-widget-theme-clair', racine)

    def test_theme_inconnu_retombe_sur_sombre(self):
        racine = self._racine(self._render({'theme': 'fluo'}))
        self.assertIn('fs-widget-theme-sombre', racine)

    def test_config_echappee_dans_le_script(self):
        charge = 'clair</script><script>alert(1)</script>'
        html = self._render({'theme': charge})
        self.assertIn('fs-widget-theme-sombre', self._racine(html))
        self.assertNotIn('</script><script>alert(1)', html)


if __name__ == '__main__':
    unittest.main()
