"""La page 500 doit rester lisible quand la base elle-même est illisible.

Le modèle 500.html étend base.html, qui lit les réglages en base. Une panne de
base faisait donc échouer le gestionnaire d'erreur et Flask renvoyait sa page
anglaise « Internal Server Error ». La page de secours ne touche ni la base ni
les réglages.
"""

import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import database  # noqa: E402


class Erreur500SansBaseTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-500-')
        cls._orig_data = database.DATA_DIR
        cls._orig_db = database.DATABASE_PATH
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=False)
        cls.app = app_module.app
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_page_500_en_francais_sans_base(self):
        os.chmod(database.DATABASE_PATH, 0o000)
        try:
            reponse = self.client.get('/historique')
        finally:
            os.chmod(database.DATABASE_PATH, 0o644)

        self.assertEqual(reponse.status_code, 500)
        texte = reponse.get_data(as_text=True)
        self.assertNotIn('Internal Server Error', texte)
        self.assertIn('Erreur interne', texte)
        self.assertIn('réessayer', texte.lower())
        self.assertIn('Retour à l\'accueil', texte)


if __name__ == '__main__':
    unittest.main()
