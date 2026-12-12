"""La page 500 doit expliquer la panne, pas afficher une coquille vide.

Le gestionnaire 500 rendait `base.html` avec `page='erreur'`, mais aucun bloc
de contenu ne traitait cette valeur : l'écran montrait l'en-tête et le pied de
page, sans message. La base illisible ne doit pas non plus empêcher la page de
s'afficher.
"""

import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


class Page500Tests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabtrack-500-')
        cls._orig_data = models.DATA_DIR
        cls._orig_db = models.DB_PATH
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabtrack.db')
        models.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=False)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data
        models.DB_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_page_500_en_francais_sans_base(self):
        os.chmod(models.DB_PATH, 0o000)
        try:
            reponse = self.client.get('/historique')
        finally:
            os.chmod(models.DB_PATH, 0o644)

        self.assertEqual(reponse.status_code, 500)
        texte = reponse.get_data(as_text=True)
        self.assertIn('Erreur interne', texte)
        self.assertIn('réessayer', texte.lower())
        self.assertIn('Retour à l\'accueil', texte)
        self.assertNotIn('Traceback', texte)


if __name__ == '__main__':
    unittest.main()
