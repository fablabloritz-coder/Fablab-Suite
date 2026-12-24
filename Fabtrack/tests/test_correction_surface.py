"""Corriger la surface depuis les statistiques met le stock à jour.

Bouton « Corriger » du tableau des plus grosses saisies : quand la surface
saisie vaut 100 fois longueur x largeur, la correction remet la surface
deduite des dimensions. Pour un article de stock en m², cette surface est la
quantite consommee : la correction applique donc l'ecart au stock, avec la
meme regle que la modification d'une consommation (PR #307).
"""

import os
import shutil
import tempfile
import unittest

import app as app_module
import models
from auth_support import access_headers, login_admin
from auth_support import annuaire_preparateurs_disponibles


class CorrectionSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-surface-")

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
                "VALUES ('Découpe Laser', 1, 'm²')").lastrowid
            self.machine_id = db.execute(
                "INSERT INTO machines (nom, type_activite_id, actif) "
                "VALUES ('Laser 60W', ?, 1)", (self.type_id,)).lastrowid
            self.mat_m2 = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) "
                "VALUES ('Plexiglas', 'm²', 1)").lastrowid
            self.mat_cm2 = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) "
                "VALUES ('Contreplaqué', 'cm²', 1)").lastrowid
            self.mat_sans_stock = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) "
                "VALUES ('Liège', 'm²', 1)").lastrowid
            db.execute(
                "INSERT INTO machine_type_activite (machine_id, type_activite_id) "
                "VALUES (?, ?)", (self.machine_id, self.type_id))
            for materiau_id in (self.mat_m2, self.mat_cm2, self.mat_sans_stock):
                db.execute(
                    "INSERT INTO machine_type_materiau "
                    "(machine_id, type_activite_id, materiau_id) "
                    "VALUES (?, ?, ?)",
                    (self.machine_id, self.type_id, materiau_id))
            self.article_m2 = db.execute(
                "INSERT INTO stock_articles "
                "(nom, materiau_id, unite, quantite_actuelle, actif) "
                "VALUES ('Plexi 3 mm', ?, 'm²', 10, 1)",
                (self.mat_m2,)).lastrowid
            self.article_cm2 = db.execute(
                "INSERT INTO stock_articles "
                "(nom, materiau_id, unite, quantite_actuelle, actif) "
                "VALUES ('CP 5 mm', ?, 'cm²', 100000, 1)",
                (self.mat_cm2,)).lastrowid
            db.commit()
        finally:
            db.close()

    # ── outils ───────────────────────────────────────────────

    def _creer(self, surface, matiere=None):
        """Saisie de 1000 x 1000 mm avec la surface demandee (en m²)."""
        reponse = self.client.post(
            '/api/consommations/batch',
            json={
                'date_saisie': '2026-12-12 09:00',
                'preparateur_id': self.prep_id,
                'confirmer_alertes': 1,
                'confirmer_doublon': 1,
                'actions': [{
                    'type_activite_id': self.type_id,
                    'machine_id': self.machine_id,
                    'materiau_id': matiere or self.mat_m2,
                    'longueur_mm': 1000,
                    'largeur_mm': 1000,
                    'surface_m2': surface,
                    'quantite': surface,
                    'unite': 'm²',
                    'commentaire': 'saisie en cm2',
                }],
            },
        )
        self.assertEqual(reponse.status_code, 201, reponse.data)
        return int(reponse.get_json()['ids'][0])

    def _corriger(self, conso_id, surface):
        return self.client.put(
            f'/api/consommations/{conso_id}/surface',
            json={'surface_m2': surface},
            headers=access_headers(app_module.app, "fabtrack.consumption.edit"),
        )

    def _corriger_ok(self, conso_id, surface):
        reponse = self._corriger(conso_id, surface)
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.get_json()['surface_m2'], round(surface, 4))

    def _stock(self, article_id=None):
        db = models.get_db()
        try:
            return db.execute(
                'SELECT quantite_actuelle FROM stock_articles WHERE id=?',
                (article_id or self.article_m2,)).fetchone()[0]
        finally:
            db.close()

    def _mouvements(self, article_id=None):
        db = models.get_db()
        try:
            return [
                (row['type'], row['quantite'])
                for row in db.execute(
                    'SELECT type, quantite FROM stock_mouvements '
                    'WHERE article_id=? ORDER BY id',
                    (article_id or self.article_m2,)).fetchall()
            ]
        finally:
            db.close()

    def _conso(self, conso_id):
        db = models.get_db()
        try:
            return dict(db.execute(
                'SELECT * FROM consommations WHERE id=?',
                (conso_id,)).fetchone())
        finally:
            db.close()

    def _total_decoupe(self):
        reponse = self.client.get(
            '/api/stats/summary',
            query_string={'date_debut': '2026-01-01', 'date_fin': '2026-12-31'})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.get_json()['total_decoupe_m2']

    def _plus_grosses_saisies(self):
        reponse = self.client.get(
            '/api/stats/surfaces',
            query_string={'date_debut': '2026-01-01', 'date_fin': '2026-12-31'})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.get_json()['rows']

    # ── tests ────────────────────────────────────────────────

    def test_creation_retire_la_surface_saisie(self):
        self._creer(100)
        self.assertEqual(self._stock(), -90.0)
        self.assertEqual(self._mouvements(), [('sortie', 100)])

    def test_correction_qui_reduit_rend_l_ecart(self):
        conso_id = self._creer(100)

        self._corriger_ok(conso_id, 1.0)

        self.assertEqual(self._conso(conso_id)['surface_m2'], 1.0)
        self.assertEqual(self._stock(), 9.0)
        self.assertEqual(self._mouvements(), [('sortie', 100), ('entree', 99)])

    def test_correction_qui_augmente_retire_l_ecart(self):
        conso_id = self._creer(1.0)

        self._corriger_ok(conso_id, 2.5)

        self.assertEqual(self._stock(), 7.5)
        self.assertEqual(self._mouvements(), [('sortie', 1), ('sortie', 1.5)])

    def test_corrections_successives_restent_coherentes(self):
        conso_id = self._creer(100)
        for surface in (1.0, 2.0, 1.5):
            self._corriger_ok(conso_id, surface)

        self.assertEqual(self._conso(conso_id)['surface_m2'], 1.5)
        self.assertEqual(self._stock(), 8.5)
        # Les mouvements expliquent le stock : 1000 - 1,5 = 8,5.
        total = sum(
            quantite if mouvement == 'sortie' else -quantite
            for mouvement, quantite in self._mouvements())
        self.assertEqual(total, 1.5)

    def test_correction_sans_changement_ne_bouge_pas_le_stock(self):
        conso_id = self._creer(1.0)

        self._corriger_ok(conso_id, 1.0)

        self.assertEqual(self._stock(), 9.0)
        self.assertEqual(self._mouvements(), [('sortie', 1)])

    def test_statistiques_et_historique_d_accord(self):
        conso_id = self._creer(100)
        self.assertEqual(self._total_decoupe(), 100.0)

        self._corriger_ok(conso_id, 1.0)

        self.assertEqual(self._total_decoupe(), 1.0)
        self.assertEqual(self._conso(conso_id)['surface_m2'], 1.0)

        reponse = self.client.get(
            '/api/consommations',
            query_string={'date_debut': '2026-01-01', 'date_fin': '2026-12-31'})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        lignes = reponse.get_json()['data']
        self.assertEqual([ligne['surface_m2'] for ligne in lignes], [1.0])

    def test_correction_visible_dans_les_plus_grosses_saisies(self):
        conso_id = self._creer(100)
        self.assertEqual(self._plus_grosses_saisies()[0]['valeur'], 100.0)

        self._corriger_ok(conso_id, 1.0)

        lignes = self._plus_grosses_saisies()
        self.assertEqual(lignes[0]['valeur'], 1.0)
        self.assertNotEqual(lignes[0].get('alerte'), 'unite')

    def test_article_en_unite_non_convertible_est_signale_sans_deduction(self):
        # cm² est hors référentiel des consommations (m²) : l'article inséré
        # directement après migration n'est pas déduit au lieu d'être mal
        # converti, et la correction remonte un avertissement explicite.
        conso_id = self._creer(1.0, matiere=self.mat_cm2)
        self.assertEqual(self._stock(self.article_cm2), 100000.0)

        reponse = self._corriger(conso_id, 0.5)
        self.assertEqual(reponse.status_code, 200, reponse.data)
        corps = reponse.get_json()
        self.assertTrue(corps.get('avertissements_stock'))
        self.assertIn('cm²', ' '.join(corps['avertissements_stock']))
        self.assertEqual(self._stock(self.article_cm2), 100000.0)
        self.assertEqual(self._mouvements(self.article_cm2), [])

    def test_matiere_sans_article_de_stock_ne_casse_rien(self):
        conso_id = self._creer(100, matiere=self.mat_sans_stock)

        self._corriger_ok(conso_id, 1.0)

        self.assertEqual(self._conso(conso_id)['surface_m2'], 1.0)
        self.assertEqual(self._mouvements(), [])

    def test_correction_d_une_saisie_inconnue_repond_404(self):
        reponse = self._corriger(9999, 1.0)
        self.assertEqual(reponse.status_code, 404, reponse.data)

    def test_surface_invalide_refusee_sans_toucher_au_stock(self):
        conso_id = self._creer(100)
        for surface in (-1, 'abc', None):
            with self.subTest(surface=surface):
                reponse = self._corriger(conso_id, surface)
                self.assertEqual(reponse.status_code, 400, reponse.data)

        self.assertEqual(self._conso(conso_id)['surface_m2'], 100.0)
        self.assertEqual(self._stock(), -90.0)
        self.assertEqual(self._mouvements(), [('sortie', 100)])


if __name__ == '__main__':
    unittest.main()
