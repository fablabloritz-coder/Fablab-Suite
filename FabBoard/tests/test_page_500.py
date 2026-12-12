"""La page 500 de FabBoard doit afficher un message, pas une coquille vide.

Le gestionnaire 500 rendait `base.html` sans contenu : l'écran gardait le
bandeau et le pied de page, avec une zone principale vide. La page d'erreur
doit rester lisible même quand la base est illisible.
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


class Page500Tests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-500-')
        cls._orig_db = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            app_module.app.config.update(TESTING=False)
            app_module._db_initialized = True
            cls.app = app_module.app
            cls.client = app_module.app.test_client()

        # Route de test : elle leve une erreur pour verifier le gestionnaire
        # 500 sans dependre d'une base illisible (les pages FabBoard lisent
        # leurs donnees par API, pas au rendu).
        @cls.app.route('/_test_erreur_500')
        def _test_erreur_500():
            raise RuntimeError('panne simulee')

        with cls.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db is not None:
            models.DB_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_page_500_en_francais(self):
        reponse = self.client.get('/_test_erreur_500')

        self.assertEqual(reponse.status_code, 500)
        texte = reponse.get_data(as_text=True)
        self.assertIn('Erreur interne', texte)
        self.assertIn('réessayer', texte.lower())
        self.assertIn('Retour à l\'accueil', texte)
        self.assertNotIn('Traceback', texte)


if __name__ == '__main__':
    unittest.main()
