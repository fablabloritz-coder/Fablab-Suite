"""Tests : limites des durées de prêt (création et modification).

Une durée nulle, négative, non finie ou démesurée doit être refusée sans
création ni modification du prêt, et sans erreur 500.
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


class LimitesDureePretTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-limites-duree-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-limites-duree')
        cls.client = app_module.app.test_client()

        conn = database.get_db()
        try:
            cls.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie) "
                "VALUES ('Martin', 'Zoé', 'eleve')"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.commit()
        finally:
            conn.close()

    def _donnees(self, **overrides):
        data = {
            'personne_id': str(self.personne_id),
            'free_text_items[]': 'Cable HDMI',
        }
        data.update(overrides)
        return data

    def _compter_prets(self):
        conn = database.get_db()
        try:
            return conn.execute('SELECT COUNT(*) FROM prets').fetchone()[0]
        finally:
            conn.close()

    def _creer(self, **overrides):
        return self.client.post('/nouveau-pret', data=self._donnees(**overrides))

    def test_duree_jours_negative_refusee_sans_creation(self):
        reponse = self._creer(duree_type='jours', duree_jours='-3')
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('supérieure à zéro', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

    def test_duree_jours_nulle_refusee_sans_creation(self):
        reponse = self._creer(duree_type='jours', duree_jours='0')
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('supérieure à zéro', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

    def test_duree_jours_demesuree_refusee_sans_creation(self):
        reponse = self._creer(
            duree_type='jours', duree_jours='999999999999999999999'
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('trop grande', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

    def test_duree_heures_negative_refusee_sans_creation(self):
        reponse = self._creer(duree_type='heures', duree_heures='-2')
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('supérieure à zéro', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

    def test_duree_heures_non_finie_refusee_sans_creation(self):
        for valeur in ('nan', 'inf', '1e309'):
            with self.subTest(valeur=valeur):
                reponse = self._creer(duree_type='heures', duree_heures=valeur)
                self.assertEqual(reponse.status_code, 200)
                self.assertIn(
                    'supérieure à zéro',
                    reponse.get_data(as_text=True),
                )
                self.assertEqual(self._compter_prets(), 0)

    def test_duree_heures_demesuree_refusee_sans_creation(self):
        reponse = self._creer(duree_type='heures', duree_heures='1e300')
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('trop grande', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

    def test_modification_duree_negative_refusee_et_conserve_l_ancienne(self):
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree, retour_confirme) "
                "VALUES (?, 'Cable HDMI', '2026-12-01 10:00:00', 7, 'jours', 0)",
                (self.personne_id,),
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        reponse = self.client.post(
            f'/pret/modifier/{pret_id}',
            data=self._donnees(duree_type='jours', duree_jours='-4'),
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('supérieure à zéro', reponse.get_data(as_text=True))

        conn = database.get_db()
        try:
            pret = conn.execute(
                'SELECT duree_pret_jours, type_duree FROM prets WHERE id = ?',
                (pret_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(pret['duree_pret_jours'], 7)
        self.assertEqual(pret['type_duree'], 'jours')


if __name__ == '__main__':
    unittest.main()
