"""Un JSON illisible doit afficher « Données indisponibles » dans FabInventory.

`initCategoryChart()` avalait l'erreur en console : les cartes de statistiques
restaient vides sans explication. Le bandeau global doit être rendu et son
bouton « Réessayer » doit relancer le chargement sans recharger la page.
"""

import os
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin  # noqa: E402

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-json-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"


class DonneesIndisponiblesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import app as fabinventory_app  # pylint: disable=import-outside-toplevel

        fabinventory_app.DB_PATH = os.environ["DB_PATH"]
        fabinventory_app.UPLOAD_FOLDER = os.environ["UPLOAD_FOLDER"]
        os.makedirs(fabinventory_app.UPLOAD_FOLDER, exist_ok=True)
        fabinventory_app.init_db()
        cls.app = fabinventory_app.app
        cls.app.config.update(TESTING=True)
        cls.client = cls.app.test_client()
        login_admin(cls.client)

        # Le bloc du graphique n'est rendu que si au moins un master existe.
        import sqlite3  # pylint: disable=import-outside-toplevel

        db = sqlite3.connect(os.environ["DB_PATH"])
        db.execute("INSERT INTO masters (pc_name, label) VALUES (?, ?)", ("PC-TEST", "Bureau"))
        db.commit()
        db.close()

    def test_tableau_de_bord_rend_le_bandeau_et_le_bouton(self):
        reponse = self.client.get('/')

        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('Données indisponibles', texte)
        self.assertIn('id="dataUnavailable"', texte)
        self.assertIn('id="dataUnavailableRetry"', texte)
        self.assertIn('Réessayer', texte)
        self.assertIn('function showDataUnavailable', texte)
        self.assertIn('function retryDataUnavailable', texte)

    def test_statistiques_utilisent_le_bandeau_et_non_la_console(self):
        reponse = self.client.get('/')
        texte = reponse.get_data(as_text=True)

        self.assertIn("showDataUnavailable(initCategoryChart", texte)
        self.assertNotIn("console.error('Failed to load category stats:', error)", texte)


if __name__ == '__main__':
    unittest.main()
