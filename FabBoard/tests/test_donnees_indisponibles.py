"""Un JSON illisible doit afficher « Données indisponibles » sur le dashboard.

`loadSlides()` affichait seulement un toast (console), puis laissait l'écran sur
le spinner. Le bandeau global doit rester visible et proposer « Réessayer »
pour relancer le chargement sans recharger la page.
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


class DonneesIndisponiblesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-json-')
        cls._orig_db = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            app_module.app.config.update(TESTING=True)
            app_module._db_initialized = True
            cls.app = app_module.app
            cls.client = app_module.app.test_client()

        with cls.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db is not None:
            models.DB_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_dashboard_rend_le_bandeau_et_le_bouton(self):
        reponse = self.client.get('/')

        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('Données indisponibles', texte)
        self.assertIn('id="data-unavailable"', texte)
        self.assertIn('id="data-unavailable-retry"', texte)
        self.assertIn('Réessayer', texte)

    def test_dashboard_js_relance_le_chargement_sur_place(self):
        with self.app.test_request_context():
            from flask import url_for

            url = url_for('static', filename='js/dashboard.js')
        reponse = self.client.get(url)

        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('function showDataUnavailable', texte)
        self.assertIn('function retryDataUnavailable', texte)
        self.assertIn("boutonReessayer.addEventListener('click', retryDataUnavailable)", texte)
        self.assertNotIn('window.location.reload()', texte)
        self.assertNotIn("showToast('Impossible de charger les slides', 'error')", texte)


if __name__ == '__main__':
    unittest.main()
