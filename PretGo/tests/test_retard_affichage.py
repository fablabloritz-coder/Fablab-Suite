"""Tests : le retard affiché est le retard réel, jamais l'ancienneté du prêt.

Cas de référence : prêt #423, emprunté le 24/11/2026 à 14:30, retour prévu le
11/12/2026 à 17:45. Le 12/12 à 00:14, il est en retard de quelques heures.
L'accueil affichait « 17j » — le nombre de jours depuis l'emprunt — en rouge.

`retard_pret()` calcule le retard sur l'échéance (date de retour prévue, durée
en heures ou en jours). Les prêts sans échéance (longue durée, type « aucune »)
ne sont jamais en retard.
"""
import datetime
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
from utils import format_retard, retard_pret  # noqa: E402


def _il_y_a(**delta):
    """Date d'emprunt relative à maintenant, au format de la base."""
    return (datetime.datetime.now() - datetime.timedelta(**delta)).strftime(
        '%Y-%m-%d %H:%M:%S')


def _dans(**delta):
    """Date de retour prévue relative à maintenant (jour seul)."""
    return (datetime.datetime.now() + datetime.timedelta(**delta)).strftime('%Y-%m-%d')


def _pret(**champs):
    """Ligne de prêt minimale, comme sqlite3.Row la rend aux templates."""
    base = {
        'type_duree': 'defaut',
        'date_emprunt': _il_y_a(days=1),
        'duree_pret_heures': None,
        'duree_pret_jours': None,
        'date_retour_prevue': None,
    }
    base.update(champs)
    return base


class RetardPretTests(unittest.TestCase):
    """Calcul du retard : échéance, pas ancienneté."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-retard-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    # ── retard réel ──────────────────────────────────────────
    def test_retard_de_quelques_heures(self):
        """Prêt de 4 h emprunté il y a 10 h : 6 h de retard."""
        depasse, heures = retard_pret(_pret(
            type_duree='heures', date_emprunt=_il_y_a(hours=10),
            duree_pret_heures=4))
        self.assertTrue(depasse)
        self.assertAlmostEqual(heures, 6, delta=0.1)

    def test_retard_de_plusieurs_jours(self):
        """Prêt de 3 jours emprunté il y a 10 jours : 7 jours de retard."""
        depasse, heures = retard_pret(_pret(
            type_duree='jours', date_emprunt=_il_y_a(days=10),
            duree_pret_jours=3))
        self.assertTrue(depasse)
        self.assertAlmostEqual(heures, 7 * 24, delta=1)

    def test_date_de_retour_prevue_depassee(self):
        depasse, heures = retard_pret(_pret(
            type_duree='date_precise', date_emprunt=_il_y_a(days=20),
            date_retour_prevue=_dans(days=-2)))
        self.assertTrue(depasse)
        self.assertGreater(heures, 24)

    # ── ancien mais pas en retard (cas #423) ─────────────────
    def test_ancien_mais_non_echu(self):
        """17 jours d'ancienneté, retour prévu demain : pas de retard."""
        depasse, heures = retard_pret(_pret(
            type_duree='date_precise', date_emprunt=_il_y_a(days=17),
            date_retour_prevue=_dans(days=1)))
        self.assertFalse(depasse)
        self.assertEqual(heures, 0)

    def test_ancien_avec_duree_longue_non_echue(self):
        depasse, heures = retard_pret(_pret(
            type_duree='jours', date_emprunt=_il_y_a(days=17),
            duree_pret_jours=30))
        self.assertFalse(depasse)
        self.assertEqual(heures, 0)

    # ── prêts sans échéance ──────────────────────────────────
    def test_longue_duree_jamais_en_retard(self):
        depasse, heures = retard_pret(_pret(
            type_duree='longue_duree', date_emprunt=_il_y_a(days=400),
            date_retour_prevue='2999-12-31'))
        self.assertFalse(depasse)
        self.assertEqual(heures, 0)

    def test_type_aucune_jamais_en_retard(self):
        depasse, heures = retard_pret(_pret(
            type_duree='aucune', date_emprunt=_il_y_a(days=40)))
        self.assertFalse(depasse)
        self.assertEqual(heures, 0)

    def test_ligne_incomplete_jamais_en_retard(self):
        self.assertEqual(retard_pret(None), (False, 0.0))
        self.assertEqual(retard_pret({}), (False, 0.0))
        self.assertEqual(retard_pret(_pret(date_emprunt=None)), (False, 0.0))
        self.assertEqual(retard_pret(_pret(date_emprunt='pas une date')), (False, 0.0))

    # ── durée par défaut (réglage admin) ─────────────────────
    def test_duree_par_defaut_suit_le_reglage_admin(self):
        """Type « defaut » sans durée : la durée d'alerte admin s'applique."""
        depasse, heures = retard_pret(_pret(
            type_duree='defaut', date_emprunt=_il_y_a(days=10)))
        self.assertTrue(depasse)
        self.assertGreater(heures, 0)


class FormatRetardTests(unittest.TestCase):
    """Libellé court de la pastille."""

    def test_libelles(self):
        self.assertEqual(format_retard(0.5), '30min')
        self.assertEqual(format_retard(6.5), '6h')
        self.assertEqual(format_retard(23.9), '23h')
        self.assertEqual(format_retard(24), '1j')
        self.assertEqual(format_retard(72), '3j')

    def test_valeurs_vides(self):
        for valeur in (None, 0, -1, '', 'x'):
            self.assertEqual(format_retard(valeur), '', valeur)


class AffichageRetardTests(unittest.TestCase):
    """Rendu réel de l'accueil et de la page des retours."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-retard-vue-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-retard')
        cls.client = app_module.app.test_client()

        conn = database.get_db()
        try:
            personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, actif) "
                "VALUES ('Desvalois', 'Edwina', 'eleve', 1)"
            ).lastrowid
            cls.prets = {}
            for nom, champs in (
                ('AncienNonEchu', dict(
                    date_emprunt=_il_y_a(days=17), type_duree='date_precise',
                    date_retour_prevue=_dans(days=1))),
                ('RetardSixHeures', dict(
                    date_emprunt=_il_y_a(hours=10), type_duree='heures',
                    duree_pret_heures=4)),
                ('SansDuree', dict(
                    date_emprunt=_il_y_a(days=40), type_duree='aucune')),
                ('LongueDuree', dict(
                    date_emprunt=_il_y_a(days=40), type_duree='longue_duree',
                    date_retour_prevue='2999-12-31')),
            ):
                cls.prets[nom] = conn.execute(
                    "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                    "duree_pret_heures, duree_pret_jours, date_retour_prevue, "
                    "type_duree, retour_confirme) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                    (personne_id, nom, champs['date_emprunt'],
                     champs.get('duree_pret_heures'), champs.get('duree_pret_jours'),
                     champs.get('date_retour_prevue'), champs['type_duree']),
                ).lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _bloc(self, html, nom, debut='<tr', fin='</tr>'):
        """Fragment HTML de la ligne qui contient ce nom."""
        for morceau in html.split(debut):
            if nom in morceau:
                return morceau.split(fin)[0]
        self.fail(f'{nom} absent de la page')

    def test_accueil_affiche_le_retard_reel(self):
        html = self.client.get('/').get_data(as_text=True)

        retard = self._bloc(html, 'RetardSixHeures')
        self.assertIn('badge-urgent', retard)
        self.assertIn('6h', retard)
        self.assertNotIn('10j', retard)

        ancien = self._bloc(html, 'AncienNonEchu')
        self.assertNotIn('badge-urgent', ancien)
        self.assertNotIn('badge-actif', ancien)
        self.assertIn('17j', ancien)

        sans_duree = self._bloc(html, 'SansDuree')
        self.assertNotIn('badge-urgent', sans_duree)
        self.assertIn('40j', sans_duree)

        # Les prêts longue durée ont leur propre onglet : absents de l'accueil.
        self.assertNotIn('LongueDuree', html)

    def test_page_retours_suit_le_retard_reel(self):
        html = self.client.get('/retour').get_data(as_text=True)

        retard = self._bloc(html, 'RetardSixHeures', debut='pret-card', fin='</div>\n</div>')
        self.assertIn('border-warning', retard)
        self.assertNotIn('border-danger', retard)
        self.assertIn('En retard', retard)

        ancien = self._bloc(html, 'AncienNonEchu', debut='pret-card', fin='</div>\n</div>')
        self.assertNotIn('border-danger', ancien)
        self.assertNotIn('border-warning', ancien)
        self.assertIn('En cours', ancien)

        sans_duree = self._bloc(html, 'SansDuree', debut='pret-card', fin='</div>\n</div>')
        self.assertNotIn('border-danger', sans_duree)
        self.assertNotIn('border-warning', sans_duree)
        self.assertIn('En cours', sans_duree)


if __name__ == '__main__':
    unittest.main()
