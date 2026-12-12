"""Un JSON illisible doit afficher « Données indisponibles », pas une page vide.

Le chargement de l'historique et des données de référence passait l'erreur en
console et laissait la page sans explication. Le bandeau global doit être rendu
et proposer un bouton « Réessayer » qui relance le chargement sur place.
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


class DonneesIndisponiblesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabtrack-json-')
        cls._orig_data = models.DATA_DIR
        cls._orig_db = models.DB_PATH
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabtrack.db')
        models.init_db()
        # Sortir de l'assistant d'installation : la page /historique redirige
        # vers /setup tant que la base est vide.
        db = models.get_db()
        models._set_param(db, models.SETUP_STATE_KEY, models.SETUP_STATE_COMPLETED)
        db.commit()
        db.close()

        import app as app_module
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data
        models.DB_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_historique_rend_le_bandeau_et_le_bouton(self):
        reponse = self.client.get('/historique')

        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('Données indisponibles', texte)
        self.assertIn('id="dataUnavailable"', texte)
        self.assertIn('id="dataUnavailableRetry"', texte)
        self.assertIn('Réessayer', texte)
        self.assertIn('function showDataUnavailable', texte)
        self.assertIn('function retryDataUnavailable', texte)

    def test_historique_utilise_le_bandeau_au_lieu_du_toast(self):
        reponse = self.client.get('/historique')
        texte = reponse.get_data(as_text=True)

        self.assertIn("showDataUnavailable(() => loadHistorique(currentPage)", texte)
        self.assertNotIn("showToast('Erreur de chargement', 'error')", texte)

    def test_donnees_de_reference_utilisent_le_bandeau(self):
        reponse = self.client.get('/historique')
        texte = reponse.get_data(as_text=True)

        self.assertIn("showDataUnavailable(loadReferenceData", texte)


if __name__ == '__main__':
    unittest.main()
