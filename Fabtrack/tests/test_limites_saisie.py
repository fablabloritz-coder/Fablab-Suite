"""Tests : limites et atomicité des saisies de consommations Fabtrack.

Couvre les quantités négatives ou non finies, le lot vide, l'annulation
complète d'un lot contenant une action invalide, la date non textuelle et
les textes longs accentués.
"""
import os
import shutil
import tempfile
import unittest

import app as app_module
import models
from auth_support import login_admin
from auth_support import annuaire_preparateurs_disponibles


class LimitesSaisieConsommationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix='fabtrack-limites-')

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabtrack_test.db')
        models.init_db()

        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()
        login_admin(cls.client)

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        annuaire_preparateurs_disponibles(self)
        db = models.get_db()
        try:
            db.execute('DELETE FROM consommation_referents')
            db.execute('DELETE FROM consommations')
            db.execute('DELETE FROM machine_type_materiau')
            db.execute('DELETE FROM machine_type_activite')
            db.execute('DELETE FROM materiaux')
            db.execute('DELETE FROM machines')
            db.execute('DELETE FROM preparateurs')
            db.execute('DELETE FROM types_activite')
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Prep Limites', 1)")
            db.execute(
                "INSERT INTO types_activite (nom, actif, unite_defaut) "
                "VALUES ('Impression 3D', 1, 'g')"
            )
            db.commit()
            self.prep_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Prep Limites'"
            ).fetchone()['id']
            self.type_id = db.execute(
                "SELECT id FROM types_activite WHERE nom='Impression 3D'"
            ).fetchone()['id']
        finally:
            db.close()

    def _payload(self, **overrides):
        data = {
            'date_saisie': '2026-11-14 09:15',
            'preparateur_id': self.prep_id,
            'type_activite_id': self.type_id,
            'quantite': 2,
            'projet_nom': 'Projet limites',
        }
        data.update(overrides)
        return data

    def _count(self):
        db = models.get_db()
        try:
            return db.execute('SELECT COUNT(*) AS total FROM consommations').fetchone()['total']
        finally:
            db.close()

    def test_quantite_negative_refusee_sans_ecriture(self):
        reponse = self.client.post('/api/consommations', json=self._payload(quantite=-1))
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn('négative interdite', reponse.get_json()['error'])
        self.assertEqual(self._count(), 0)

    def test_quantite_non_finie_refusee_sans_ecriture(self):
        for valeur in ('1e309', 'Infinity', 'NaN'):
            with self.subTest(valeur=valeur):
                reponse = self.client.post(
                    '/api/consommations', json=self._payload(quantite=valeur)
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertIn('invalide', reponse.get_json()['error'])
                self.assertEqual(self._count(), 0)

    def test_date_saisie_non_textuelle_refusee_sans_ecriture(self):
        reponse = self.client.post(
            '/api/consommations', json=self._payload(date_saisie=20261230)
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn('invalide', reponse.get_json()['error'])
        self.assertEqual(self._count(), 0)

    def test_batch_vide_refuse_sans_ecriture(self):
        reponse = self.client.post(
            '/api/consommations/batch',
            json={
                'date_saisie': '2026-11-14 09:15',
                'preparateur_id': self.prep_id,
                'projet_nom': 'Lot vide',
                'actions': [],
            },
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertEqual(self._count(), 0)

    def test_batch_invalide_annule_toutes_les_actions(self):
        reponse = self.client.post(
            '/api/consommations/batch',
            json={
                'date_saisie': '2026-11-14 09:15',
                'preparateur_id': self.prep_id,
                'projet_nom': 'Lot partiel',
                'actions': [
                    {'type_activite_id': self.type_id, 'quantite': 2},
                    {'type_activite_id': self.type_id, 'quantite': -5},
                ],
            },
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn('Action 2', reponse.get_json()['error'])
        self.assertEqual(self._count(), 0, 'aucune ligne du lot ne doit rester')

    def test_commentaire_tres_long_accentue_conserve(self):
        commentaire = ('éàçù ' * 600) + '中文'
        reponse = self.client.post(
            '/api/consommations',
            json=self._payload(commentaire=commentaire, projet_nom='Projet été 2026'),
        )
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.assertEqual(self._count(), 1)
        db = models.get_db()
        try:
            ligne = db.execute(
                'SELECT commentaire, projet_nom, quantite FROM consommations'
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne['commentaire'], commentaire)
        self.assertEqual(ligne['projet_nom'], 'Projet été 2026')
        self.assertEqual(ligne['quantite'], 2)


if __name__ == '__main__':
    unittest.main()
