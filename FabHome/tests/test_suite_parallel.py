"""Tests : les apps de la suite sont interrogées en parallèle.

Une app lente ne doit pas retarder les autres. Le faux client réseau compte
les appels simultanés : sans exécution parallèle, ce maximum reste à 1 et
chaque app injoignable ajoute son délai d'attente au précédent.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

# La base doit être redirigée avant l'import de models puis de app.
_TMPDIR = tempfile.mkdtemp(prefix='fabhome-parallel-')
os.environ['FABHOME_DB'] = os.path.join(_TMPDIR, 'fabhome_test.db')
os.environ['FABHOME_DATA'] = _TMPDIR

import models  # noqa: E402
import app as app_module  # noqa: E402
import routes.api_suite as suite_module  # noqa: E402

DELAY = 0.05


class _Probe:
    """Faux client : lent, compté, et en échec pour les URLs « fail ». """

    def __init__(self):
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.calls = []

    def __call__(self, base_url, endpoint):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.calls.append((base_url, endpoint))
        try:
            time.sleep(DELAY)
        finally:
            with self.lock:
                self.active -= 1
        if 'fail' in base_url:
            raise RuntimeError('application injoignable')
        return {'notifications': [
            {'created_at': '2026-12-07T10:00:00', 'text': base_url},
        ]}


class SuiteParallelTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        models.DB_PATH = os.environ['FABHOME_DB']
        models.init_db()
        app_module.app.config['TESTING'] = True
        cls.client = app_module.app.test_client()
        cls._original_fetch = suite_module._fetch_widget_data

        widgets = [
            {'id': 'w1', 'label': 'Premier', 'type': 'note',
             'endpoint': '/api/fabsuite/widgets/1'},
            {'id': 'w2', 'label': 'Second', 'type': 'note',
             'endpoint': '/api/fabsuite/widgets/2'},
        ]
        conn = models.get_db()
        try:
            conn.execute('DELETE FROM suite_apps')
            specs = [
                ('http://alpha.local:5000', 'alpha', 'Alpha', widgets, 1),
                ('http://bravo.local:5000', 'bravo', 'Bravo', widgets[:1], 1),
                ('http://charlie.local:5000', 'charlie', 'Charlie', [], 1),
                ('http://fail.local:5000', 'delta', 'Delta', [], 1),
                # Désactivée : elle ne doit jamais être interrogée.
                ('http://zulu.local:5000', 'zulu', 'Zulu', widgets, 0),
            ]
            for url, app_id, name, app_widgets, enabled in specs:
                conn.execute(
                    'INSERT INTO suite_apps '
                    '(url, app_id, name, version, widgets_json, enabled) '
                    'VALUES (?,?,?,?,?,?)',
                    (url, app_id, name, '1.0', json.dumps(app_widgets), enabled))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        suite_module._fetch_widget_data = cls._original_fetch
        shutil.rmtree(_TMPDIR, ignore_errors=True)

    def setUp(self):
        self.probe = _Probe()
        suite_module._fetch_widget_data = self.probe

    def tearDown(self):
        suite_module._fetch_widget_data = self._original_fetch

    def test_notifications_interrogent_les_apps_en_parallele(self):
        response = self.client.get('/api/suite/notifications')

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(
            self.probe.max_active, 2,
            f"{self.probe.max_active} appel(s) simultané(s) : les apps sont "
            f"interrogées l'une après l'autre")
        urls = {call[0] for call in self.probe.calls}
        self.assertNotIn('http://zulu.local:5000', urls)

    def test_notifications_gardent_les_apps_atteignables(self):
        payload = self.client.get('/api/suite/notifications').get_json()

        sources = [n['source_app'] for n in payload['notifications']]
        self.assertEqual(sources, ['alpha', 'bravo', 'charlie'])
        self.assertNotIn('delta', sources)

    def test_tableau_de_bord_conserve_l_ordre_des_widgets(self):
        apps = {a['app_id']: a
                for a in self.client.get('/api/suite/dashboard').get_json()}

        self.assertEqual([w['_meta']['id'] for w in apps['alpha']['widgets']],
                         ['w1', 'w2'])
        self.assertEqual([w['_meta']['id'] for w in apps['bravo']['widgets']],
                         ['w1'])
        self.assertEqual(apps['charlie']['widgets'], [])
        self.assertNotIn('zulu', apps)

    def test_un_widget_injoignable_ne_bloque_pas_les_autres(self):
        apps = {a['app_id']: a
                for a in self.client.get('/api/suite/dashboard').get_json()}

        self.assertTrue(apps['alpha']['widgets'][0].get('content', True))
        self.assertNotIn('error', apps['alpha']['widgets'][0])
        self.assertEqual(apps['alpha']['widgets'][0]['_meta']['label'],
                         'Premier')


if __name__ == '__main__':
    unittest.main()
