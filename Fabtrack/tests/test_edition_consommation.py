"""Modifier ou supprimer une consommation garde la quantité et le stock d'accord.

Un bug signalé par le chasseur : le formulaire d'édition envoyait toujours
`quantite: 0`, donc la quantité enregistrée était effacée, et le stock ne
suivait ni la modification ni la suppression. La règle est maintenant la même
partout : ce qui est consommé sort du stock, et un écart rend ou retire la
différence.
"""

import os
import shutil
import tempfile
import unittest

import app as app_module
import models
from auth_support import access_headers, login_admin
from auth_support import annuaire_preparateurs_disponibles


class EditionConsommationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-edition-")

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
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
            db.execute('DELETE FROM stock_mouvements')
            db.execute('DELETE FROM stock_articles')
            db.execute('DELETE FROM machine_type_materiau')
            db.execute('DELETE FROM machine_type_activite')
            db.execute('DELETE FROM materiaux')
            db.execute('DELETE FROM machines')
            db.execute('DELETE FROM preparateurs')
            db.execute('DELETE FROM types_activite')

            self.prep_id = db.execute(
                "INSERT INTO preparateurs (nom, actif) "
                "VALUES ('Prep Test', 1)").lastrowid
            self.type_id = db.execute(
                "INSERT INTO types_activite (nom, actif, unite_defaut) "
                "VALUES ('Impression 3D', 1, 'g')").lastrowid
            self.machine_id = db.execute(
                "INSERT INTO machines (nom, type_activite_id, actif) "
                "VALUES ('Bambu A1', ?, 1)", (self.type_id,)).lastrowid
            self.mat_g = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) "
                "VALUES ('PLA', 'g', 1)").lastrowid
            self.mat_piece = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) "
                "VALUES ('Bobine vide', 'pièce', 1)").lastrowid
            db.execute(
                "INSERT INTO machine_type_activite (machine_id, type_activite_id) "
                "VALUES (?, ?)", (self.machine_id, self.type_id))
            for materiau_id in (self.mat_g, self.mat_piece):
                db.execute(
                    "INSERT INTO machine_type_materiau "
                    "(machine_id, type_activite_id, materiau_id) "
                    "VALUES (?, ?, ?)",
                    (self.machine_id, self.type_id, materiau_id))
            self.article_g = db.execute(
                "INSERT INTO stock_articles "
                "(nom, materiau_id, unite, quantite_actuelle, actif) "
                "VALUES ('Bobine PLA', ?, 'g', 1000, 1)",
                (self.mat_g,)).lastrowid
            self.article_piece = db.execute(
                "INSERT INTO stock_articles "
                "(nom, materiau_id, unite, quantite_actuelle, actif) "
                "VALUES ('Bobines', ?, 'pièce', 1000, 1)",
                (self.mat_piece,)).lastrowid
            db.commit()
        finally:
            db.close()

    # ── outils ───────────────────────────────────────────────
    def _creer(self, materiau_id=None, poids=None, quantite=None, unite=''):
        action = {
            'type_activite_id': self.type_id,
            'machine_id': self.machine_id,
            'materiau_id': materiau_id or self.mat_g,
            'commentaire': 'ligne de test',
        }
        if poids is not None:
            action['poids_grammes'] = poids
        if quantite is not None:
            action['quantite'] = quantite
            action['unite'] = unite
        reponse = self.client.post(
            '/api/consommations/batch',
            json={
                'date_saisie': '2026-12-12 09:00',
                'preparateur_id': self.prep_id,
                'actions': [action],
            },
        )
        self.assertEqual(reponse.status_code, 201, reponse.data)
        return int(reponse.get_json()['ids'][0])

    def _modifier(self, conso_id, materiau_id=None, poids=None, quantite=None,
                  unite=''):
        payload = {
            'date_saisie': '2026-12-12 09:00',
            'preparateur_id': self.prep_id,
            'type_activite_id': self.type_id,
            'machine_id': self.machine_id,
            'materiau_id': materiau_id or self.mat_g,
            'commentaire': 'ligne de test',
            'quantite': quantite if quantite is not None else 0,
            'unite': unite,
        }
        if poids is not None:
            payload['poids_grammes'] = poids
        reponse = self.client.put(
            f'/api/consommations/{conso_id}', json=payload,
            headers=access_headers(
                app_module.app, 'fabtrack.consumption.edit'
            ),
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse

    def _stock(self, article_id=None):
        article_id = article_id or self.article_g
        db = models.get_db()
        try:
            return db.execute(
                'SELECT quantite_actuelle FROM stock_articles WHERE id=?',
                (article_id,)).fetchone()[0]
        finally:
            db.close()

    def _conso(self, conso_id):
        db = models.get_db()
        try:
            return dict(db.execute(
                'SELECT * FROM consommations WHERE id=?', (conso_id,)).fetchone())
        finally:
            db.close()

    def _mouvements(self, article_id=None):
        article_id = article_id or self.article_g
        db = models.get_db()
        try:
            return [
                (row['type'], row['quantite'])
                for row in db.execute(
                    'SELECT type, quantite FROM stock_mouvements '
                    'WHERE article_id=? ORDER BY id', (article_id,)).fetchall()
            ]
        finally:
            db.close()

    # ── tests ────────────────────────────────────────────────
    def test_creation_retire_la_quantite_consommee(self):
        self._creer(poids=5)
        self.assertEqual(self._stock(), 995)
        self.assertEqual(self._mouvements(), [('sortie', 5)])

    def test_modification_sans_changement_garde_quantite_et_stock(self):
        conso_id = self._creer(materiau_id=self.mat_piece, quantite=5,
                               unite='pièce')
        self.assertEqual(self._stock(article_id=self.article_piece), 995)

        self._modifier(conso_id, materiau_id=self.mat_piece, quantite=5,
                       unite='pièce')

        self.assertEqual(self._conso(conso_id)['quantite'], 5)
        self.assertEqual(self._conso(conso_id)['unite'], 'pièce')
        self.assertEqual(self._stock(article_id=self.article_piece), 995)
        self.assertEqual(self._mouvements(article_id=self.article_piece),
                         [('sortie', 5)])

    def test_augmentation_retire_l_ecart(self):
        conso_id = self._creer(poids=5)
        self._modifier(conso_id, poids=7)

        self.assertEqual(self._conso(conso_id)['poids_grammes'], 7)
        self.assertEqual(self._stock(), 993)
        self.assertEqual(self._mouvements(), [('sortie', 5), ('sortie', 2)])

    def test_diminution_rend_l_ecart(self):
        conso_id = self._creer(poids=5)
        self._modifier(conso_id, poids=3)

        self.assertEqual(self._conso(conso_id)['poids_grammes'], 3)
        self.assertEqual(self._stock(), 997)
        self.assertEqual(self._mouvements(), [('sortie', 5), ('entree', 2)])

    def test_changement_de_matiere_transfere_le_stock(self):
        conso_id = self._creer(poids=5)
        self._modifier(conso_id, materiau_id=self.mat_piece, quantite=5,
                       unite='pièce')

        self.assertEqual(self._stock(article_id=self.article_g), 1000)
        self.assertEqual(self._stock(article_id=self.article_piece), 995)
        self.assertEqual(self._mouvements(article_id=self.article_g),
                         [('sortie', 5), ('entree', 5)])
        self.assertEqual(self._mouvements(article_id=self.article_piece),
                         [('sortie', 5)])

    def test_modifications_successives_restent_coherentes(self):
        conso_id = self._creer(poids=5)
        for poids in (7, 2, 9):
            self._modifier(conso_id, poids=poids)

        self.assertEqual(self._conso(conso_id)['poids_grammes'], 9)
        self.assertEqual(self._stock(), 991)
        # L'historique des mouvements explique le stock : 1000 - 9 = 991.
        total = sum(
            quantite if mouvement == 'sortie' else -quantite
            for mouvement, quantite in self._mouvements())
        self.assertEqual(total, 9)

    def test_suppression_rend_le_stock(self):
        conso_id = self._creer(poids=5)
        reponse = self.client.delete(
            f'/api/consommations/{conso_id}',
            headers=access_headers(
                app_module.app, 'fabtrack.consumption.edit'
            ),
        )

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(self._stock(), 1000)
        self.assertEqual(self._mouvements(), [('sortie', 5), ('entree', 5)])

    def test_quantite_en_pieces_suit_le_stock(self):
        conso_id = self._creer(materiau_id=self.mat_piece, quantite=5,
                               unite='pièce')
        self._modifier(conso_id, materiau_id=self.mat_piece, quantite=3,
                       unite='pièce')

        self.assertEqual(self._conso(conso_id)['quantite'], 3)
        self.assertEqual(self._stock(article_id=self.article_piece), 997)
        self.assertEqual(self._mouvements(article_id=self.article_piece),
                         [('sortie', 5), ('entree', 2)])

    def test_modification_d_une_saisie_inconnue_repond_404(self):
        reponse = self.client.put(
            '/api/consommations/9999',
            json={
                'date_saisie': '2026-12-12 09:00',
                'preparateur_id': self.prep_id,
                'type_activite_id': self.type_id,
                'materiau_id': self.mat_g,
                'poids_grammes': 5,
            },
            headers=access_headers(
                app_module.app, 'fabtrack.consumption.edit'
            ),
        )
        self.assertEqual(reponse.status_code, 404, reponse.data)


if __name__ == '__main__':
    unittest.main()
