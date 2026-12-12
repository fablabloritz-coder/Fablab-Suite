"""Compteurs de /personnes et fraicheur des parametres du theme.

La page calculait un `COUNT(*)` par categorie, plus un pour « autres » et un
pour le total. Elle lit desormais une seule requete groupee et la liste des
categories une seule fois. Ces tests protegent l'exactitude des nombres
affiches et prouvent que les parametres lus en bloc ne sont pas mis en cache.
"""
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import database  # noqa: E402

# Categories par defaut (voir `database.init_db`) et une categorie inconnue
# saisie a la main, comme le permet l'import de personnes.
PERSONNES = (
    [('EleveA', 'eleve'), ('EleveB', 'eleve'), ('EleveC', 'eleve')]
    + [('ProfA', 'enseignant'), ('ProfB', 'enseignant')]
    + [('AgentA', 'non_enseignant')]
    + [(f'Visiteur{i}', 'visiteur') for i in range(4)]
)


class PersonnesCompteursTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-compteurs-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        conn = database.get_db()
        try:
            for index, (nom, categorie) in enumerate(PERSONNES):
                conn.execute(
                    "INSERT INTO personnes (nom, prenom, classe, categorie, "
                    "email, actif) VALUES (?, 'Prenom', 'T1', ?, ?, 1)",
                    (nom, categorie, f'p{index}@example.com'),
                )
            # Une categorie connue mais vide : `agent` ne recoit personne.
            conn.commit()
        finally:
            conn.close()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-compteurs')
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        # /personnes est reserve a l'administrateur : session ouverte.
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'

    def _restaurer_visiteurs(self):
        conn = database.get_db()
        try:
            for index, (nom, categorie) in enumerate(PERSONNES):
                if categorie != 'visiteur':
                    continue
                conn.execute(
                    "INSERT OR IGNORE INTO personnes (nom, prenom, classe, "
                    "categorie, email, actif) VALUES (?, 'Prenom', 'T1', ?, ?, 1)",
                    (nom, categorie, f'p{index}@example.com'),
                )
            conn.commit()
        finally:
            conn.close()

    def _html(self, chemin):
        reponse = self.client.get(chemin)
        self.assertEqual(reponse.status_code, 200, chemin)
        return reponse.get_data(as_text=True)

    def _lignes(self, html):
        """Chaque ligne du tableau porte un lien « Historique d'emprunts »."""
        return html.count('title="Historique d\'emprunts"')

    def test_compteurs_par_categorie_exacts(self):
        html = self._html('/personnes')
        self.assertIn('Tous (10)', html)
        self.assertIn('Élève (3)', html)
        self.assertIn('Enseignant (2)', html)
        self.assertIn('Agent (0)', html)
        self.assertIn('Non enseignant (1)', html)
        self.assertIn('Autres (4)', html)

    def test_autres_masque_sans_categorie_inconnue(self):
        self.addCleanup(self._restaurer_visiteurs)
        conn = database.get_db()
        try:
            conn.execute("DELETE FROM personnes WHERE categorie = 'visiteur'")
            conn.commit()
        finally:
            conn.close()

        html = self._html('/personnes')
        self.assertNotIn('Autres (', html)
        self.assertIn('Tous (6)', html)
        self.assertIn('Élève (3)', html)

    def test_filtre_par_categorie_liste_les_bonnes_personnes(self):
        self.assertEqual(self._lignes(self._html('/personnes?categorie=eleve')), 3)
        self.assertEqual(
            self._lignes(self._html('/personnes?categorie=enseignant')), 2)
        self.assertEqual(
            self._lignes(self._html('/personnes?categorie=_autres')), 4)
        self.assertEqual(self._lignes(self._html('/personnes')), 10)

    def test_categorie_connue_vide_ne_liste_personne(self):
        self.assertEqual(self._lignes(self._html('/personnes?categorie=agent')), 0)

    def test_couleur_du_theme_lue_a_chaque_page(self):
        """Aucun cache : une valeur enregistree s'applique au rendu suivant."""
        database.set_setting('theme_couleur_primaire', '#123456')
        self.addCleanup(database.set_setting, 'theme_couleur_primaire', '#1a73e8')
        self.assertIn('--primary: #123456', self._html('/personnes'))

        database.set_setting('theme_couleur_primaire', '#abcdef')
        self.assertIn('--primary: #abcdef', self._html('/personnes'))

    def test_mode_sombre_suit_le_parametre(self):
        database.set_setting('theme_mode_sombre', '1')
        self.addCleanup(database.set_setting, 'theme_mode_sombre', '0')
        self.assertIn('data-bs-theme="dark"', self._html('/personnes'))

        database.set_setting('theme_mode_sombre', '0')
        self.assertIn('data-bs-theme="light"', self._html('/personnes'))


if __name__ == '__main__':
    unittest.main()
