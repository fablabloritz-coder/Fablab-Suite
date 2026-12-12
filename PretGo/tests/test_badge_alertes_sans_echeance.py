"""Tests : le badge d'alertes ignore les prêts sans échéance.

Décision de Steven après la PR #305 : un prêt sans échéance (type « aucune »)
n'est plus considéré comme en retard, donc il ne doit plus compter dans le
badge. Il reste visible dans `/alertes` avec son propre type « Sans échéance »,
car il faut pouvoir le relancer. Un prêt réellement en retard continue de
compter.

Avant le correctif, le badge appelait `calcul_depassement_heures()` sans tenir
compte du type de durée : un prêt « aucune » emprunté il y a 40 jours tombait
sur la durée par défaut (7 jours) et gonflait le compteur.
"""
import datetime
import os
import re
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import database  # noqa: E402


def _il_y_a(**delta):
    return (datetime.datetime.now() - datetime.timedelta(**delta)).strftime(
        '%Y-%m-%d %H:%M:%S')


class BadgeSansEcheanceTests(unittest.TestCase):
    """Rendu réel du badge et de `/alertes` sur une base neuve."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-badge-sans-echeance-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-badge')
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute('DELETE FROM personnes')
            self.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, actif) "
                "VALUES ('Badge', 'Camille', 'eleve', 1)"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

    # ── helpers ──────────────────────────────────────────────
    def _pret(self, nom, date_emprunt, type_duree, duree_heures=None,
              date_retour_prevue=None):
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_heures, date_retour_prevue, type_duree, "
                "retour_confirme) VALUES (?, ?, ?, ?, ?, ?, 0)",
                (self.personne_id, nom, date_emprunt, duree_heures,
                 date_retour_prevue, type_duree),
            ).lastrowid
            conn.commit()
            return pret_id
        finally:
            conn.close()

    def _badge(self, html):
        """Valeur du badge de la barre, ou None s'il n'est pas affiché."""
        trouve = re.search(r'badge-alerte-nav">(\d+)\+?<', html)
        return int(trouve.group(1)) if trouve else None

    def _carte(self, html, nom):
        for morceau in html.split('alerte-card'):
            if nom in morceau:
                return morceau
        return None

    # ── badge ────────────────────────────────────────────────
    def test_badge_ignore_un_pret_sans_echeance(self):
        self._pret('RetardSixHeures', _il_y_a(hours=10), 'heures',
                   duree_heures=4)
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        badge = self._badge(self.client.get('/').get_data(as_text=True))
        self.assertEqual(badge, 1, "seul le prêt en retard doit compter")

    def test_badge_absent_quand_seul_un_pret_sans_echeance_existe(self):
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        html = self.client.get('/').get_data(as_text=True)
        self.assertIsNone(self._badge(html),
                          "aucun badge ne doit s'afficher sans retard réel")

    def test_badge_compte_toujours_les_retards(self):
        self._pret('RetardSixHeures', _il_y_a(hours=10), 'heures',
                   duree_heures=4)
        self._pret('RetardDeuxJours', _il_y_a(days=5), 'date_precise',
                   date_retour_prevue=(
                       datetime.date.today() - datetime.timedelta(days=2)
                   ).strftime('%Y-%m-%d'))
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        badge = self._badge(self.client.get('/').get_data(as_text=True))
        self.assertEqual(badge, 2)

    def test_longue_duree_ne_compte_pas_dans_le_badge(self):
        self._pret('LongueDuree', _il_y_a(days=40), 'longue_duree',
                   date_retour_prevue='2999-12-31')

        html = self.client.get('/').get_data(as_text=True)
        self.assertIsNone(self._badge(html))

    def test_pret_sans_echeance_avec_une_date_ne_compte_pas(self):
        """Même avec une date de retour parasite, le type « aucune » gagne."""
        hier = (datetime.date.today() - datetime.timedelta(days=1)).strftime(
            '%Y-%m-%d')
        self._pret('SansDureeDate', _il_y_a(days=40), 'aucune',
                   date_retour_prevue=hier)

        html = self.client.get('/').get_data(as_text=True)
        self.assertIsNone(self._badge(html))

    def test_plafond_avec_des_prets_sans_echeance(self):
        for index in range(99):
            self._pret(f'Retard{index}', _il_y_a(hours=10), 'heures',
                       duree_heures=4)
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        html = self.client.get('/').get_data(as_text=True)
        self.assertEqual(self._badge(html), 99)
        self.assertIn(f'{99}+', html)

    # ── page Alertes ─────────────────────────────────────────
    def test_page_alertes_liste_les_deux_types(self):
        self._pret('RetardSixHeures', _il_y_a(hours=10), 'heures',
                   duree_heures=4)
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        html = self.client.get('/alertes').get_data(as_text=True)

        retard = self._carte(html, 'RetardSixHeures')
        self.assertIsNotNone(retard)
        self.assertIn('dépassement', retard)

        sans_echeance = self._carte(html, 'SansDuree')
        self.assertIsNotNone(sans_echeance)
        self.assertIn('Sans échéance', sans_echeance)
        self.assertNotIn('dépassement', sans_echeance)

    def test_badge_et_page_alertes_d_accord(self):
        """Le badge compte exactement les cartes en retard de la page."""
        self._pret('RetardSixHeures', _il_y_a(hours=10), 'heures',
                   duree_heures=4)
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        page = self.client.get('/alertes').get_data(as_text=True)
        cartes_en_retard = sum(
            1 for morceau in page.split('alerte-card')
            if ' de dépassement' in morceau
        )
        self.assertEqual(cartes_en_retard, 1)
        self.assertEqual(self._badge(page), cartes_en_retard)

    def test_badge_entete_alertes_suit_le_badge_de_la_barre(self):
        self._pret('RetardSixHeures', _il_y_a(hours=10), 'heures',
                   duree_heures=4)
        self._pret('SansDuree', _il_y_a(days=40), 'aucune')

        page = self.client.get('/alertes').get_data(as_text=True)
        self.assertIn('<span class="badge bg-danger ms-2">1</span>', page)
        self.assertEqual(page.count('alerte-card--sans-echeance'), 1)


if __name__ == '__main__':
    unittest.main()
