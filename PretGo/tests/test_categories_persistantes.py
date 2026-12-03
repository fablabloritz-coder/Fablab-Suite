"""Les données de référence supprimées ne reviennent pas au redémarrage.

`init_db()` est appelé à chaque démarrage. Il ne doit semer les catégories et
les lieux par défaut qu'à la création de la base : une catégorie « Livres »
supprimée par l'administrateur doit rester absente après une mise à jour.
"""
import os
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import database  # noqa: E402


class DonneesReferencePersistantesTests(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(prefix='pretgo-categories-')
        self.addCleanup(self._tmpdir.cleanup)
        self._orig_db = database.DATABASE_PATH
        self._orig_data = database.DATA_DIR
        database.DATA_DIR = self._tmpdir.name
        database.DATABASE_PATH = os.path.join(self._tmpdir.name, 'test.db')
        self.addCleanup(self._restaurer_chemins)
        database.init_db()

    def _restaurer_chemins(self):
        database.DATABASE_PATH = self._orig_db
        database.DATA_DIR = self._orig_data

    def _valeurs(self, table, colonne='nom'):
        conn = database.get_db()
        try:
            return {
                row[0]
                for row in conn.execute(f'SELECT {colonne} FROM {table}')
            }
        finally:
            conn.close()

    def _executer(self, sql, parametres=()):
        conn = database.get_db()
        try:
            conn.execute(sql, parametres)
            conn.commit()
        finally:
            conn.close()

    def test_base_neuve_recoit_les_valeurs_par_defaut(self):
        categories = self._valeurs('categories_materiel')
        self.assertIn('Informatique', categories)
        self.assertIn('Livres', categories)
        self.assertGreaterEqual(len(categories), 8)
        self.assertIn('eleve', self._valeurs('categories_personnes', 'cle'))
        self.assertIn('CDI', self._valeurs('lieux'))

    def test_categorie_materiel_supprimee_ne_revient_pas(self):
        self._executer("DELETE FROM categories_materiel WHERE nom = 'Livres'")
        database.init_db()
        self.assertNotIn('Livres', self._valeurs('categories_materiel'))
        self.assertIn('Informatique', self._valeurs('categories_materiel'))

    def test_categorie_materiel_ajoutee_est_conservee(self):
        self._executer(
            "INSERT INTO categories_materiel (nom, prefixe_inventaire) "
            "VALUES ('Livre', 'LIV')"
        )
        database.init_db()
        self.assertIn('Livre', self._valeurs('categories_materiel'))

    def test_categorie_personne_supprimee_ne_revient_pas(self):
        self._executer("DELETE FROM categories_personnes WHERE cle = 'agent'")
        database.init_db()
        self.assertNotIn('agent', self._valeurs('categories_personnes', 'cle'))
        self.assertIn('eleve', self._valeurs('categories_personnes', 'cle'))

    def test_lieu_supprime_ne_revient_pas(self):
        self._executer("DELETE FROM lieux WHERE nom = 'CDI'")
        database.init_db()
        self.assertNotIn('CDI', self._valeurs('lieux'))
        self.assertIn('Salle informatique', self._valeurs('lieux'))

    def test_base_existante_videe_ne_resseme_pas(self):
        self._executer("DELETE FROM categories_materiel")
        database.init_db()
        self.assertEqual(self._valeurs('categories_materiel'), set())

    def test_premier_demarrage_interrompu_est_complete(self):
        # Tables créées, seed non terminé : user_version vaut encore 0 et les
        # catégories sont vides. Le démarrage suivant doit les recréer.
        self._executer("DELETE FROM categories_materiel")
        self._executer("PRAGMA user_version = 0")
        database.init_db()
        self.assertIn('Livres', self._valeurs('categories_materiel'))


if __name__ == '__main__':
    unittest.main()
