"""Tests : la page des alertes suit le retard réel, comme l'accueil.

Cas de référence (bug B1 du chasseur de bugs) : un prêt de type « aucune »,
emprunté il y a 40 jours, apparaissait dans `/alertes` avec « +33 jour(s) de
dépassement » et « Retour prévu : — ». Un prêt sans échéance ne peut pas être
en retard : l'accueil ne le signale pas, la page des alertes ne doit pas le
signaler non plus.

La décision « en retard » vient de `utils.retard_pret()`, la même fonction que
l'accueil et la page des retours. La page garde une ligne neutre « sans
échéance » pour ces prêts, sans jamais parler de dépassement.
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


def _il_y_a(**delta):
    return (datetime.datetime.now() - datetime.timedelta(**delta)).strftime(
        '%Y-%m-%d %H:%M:%S')


def _dans(**delta):
    return (datetime.datetime.now() + datetime.timedelta(**delta)).strftime(
        '%Y-%m-%d')


class AlertesSansEcheanceTests(unittest.TestCase):
    """Rendu réel de `/` et `/alertes` sur une base neuve."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-alertes-echeance-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-alertes')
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
            personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, actif) "
                "VALUES ('Desvalois', 'Edwina', 'eleve', 1)"
            ).lastrowid
            for nom, champs in (
                ('RetardSixHeures', dict(
                    date_emprunt=_il_y_a(hours=10), type_duree='heures',
                    duree_pret_heures=4)),
                ('SansDuree', dict(
                    date_emprunt=_il_y_a(days=40), type_duree='aucune')),
                ('LongueDuree', dict(
                    date_emprunt=_il_y_a(days=40), type_duree='longue_duree',
                    date_retour_prevue='2999-12-31')),
                ('AncienNonEchu', dict(
                    date_emprunt=_il_y_a(days=17), type_duree='date_precise',
                    date_retour_prevue=_dans(days=1))),
            ):
                conn.execute(
                    "INSERT INTO prets (personne_id, descriptif_objets, "
                    "date_emprunt, duree_pret_heures, duree_pret_jours, "
                    "date_retour_prevue, type_duree, retour_confirme) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                    (personne_id, nom, champs['date_emprunt'],
                     champs.get('duree_pret_heures'),
                     champs.get('duree_pret_jours'),
                     champs.get('date_retour_prevue'), champs['type_duree']),
                )
            conn.commit()
        finally:
            conn.close()

    # ── helpers ──────────────────────────────────────────────
    def _carte(self, html, nom):
        """Fragment de la carte qui contient ce nom, ou None."""
        for morceau in html.split('alerte-card'):
            if nom in morceau:
                return morceau
        return None

    def _en_depassement(self, html, nom):
        """La carte de ce prêt porte-t-elle la mention « dépassement » ?"""
        carte = self._carte(html, nom)
        return bool(carte) and 'dépassement' in carte

    def _ligne(self, html, nom):
        """Fragment de la ligne d'accueil qui contient ce nom."""
        for morceau in html.split('<tr'):
            if nom in morceau:
                return morceau
        self.fail(f'{nom} absent de l\'accueil')

    def _noms_en_depassement(self, html):
        """Noms des cartes qui portent la mention « dépassement »."""
        return {nom for nom in ('RetardSixHeures', 'SansDuree', 'LongueDuree',
                                'AncienNonEchu')
                if self._en_depassement(html, nom)}

    def _noms_en_retard_accueil(self, html):
        """Noms des lignes d'accueil qui portent la pastille rouge."""
        noms = set()
        for nom in ('RetardSixHeures', 'SansDuree', 'AncienNonEchu'):
            if 'badge-urgent' in self._ligne(html, nom):
                noms.add(nom)
        return noms

    # ── non-régression ───────────────────────────────────────
    def test_pret_en_retard_toujours_signale(self):
        html = self.client.get('/alertes').get_data(as_text=True)
        carte = self._carte(html, 'RetardSixHeures')
        self.assertIsNotNone(carte)
        self.assertIn('dépassement', carte)
        self.assertIn('6h', carte)

    def test_pret_sans_echeance_jamais_en_depassement(self):
        html = self.client.get('/alertes').get_data(as_text=True)
        self.assertFalse(self._en_depassement(html, 'SansDuree'))
        self.assertNotIn('+33', html)

    def test_longue_duree_jamais_en_depassement(self):
        html = self.client.get('/alertes').get_data(as_text=True)
        self.assertFalse(self._en_depassement(html, 'LongueDuree'))

    def test_ancien_non_echu_jamais_en_depassement(self):
        html = self.client.get('/alertes').get_data(as_text=True)
        self.assertFalse(self._en_depassement(html, 'AncienNonEchu'))

    def test_accueil_et_alertes_d_accord(self):
        accueil = self.client.get('/').get_data(as_text=True)
        alertes = self.client.get('/alertes').get_data(as_text=True)
        self.assertEqual(
            self._noms_en_retard_accueil(accueil),
            self._noms_en_depassement(alertes),
        )

    def test_pret_sans_echeance_reste_visible_sans_rouge(self):
        """La ligne neutre garde le prêt visible, comme le compte du badge."""
        html = self.client.get('/alertes').get_data(as_text=True)
        carte = self._carte(html, 'SansDuree')
        self.assertIsNotNone(carte)
        self.assertIn('Sans échéance', carte)
        self.assertNotIn('text-danger', carte)
        self.assertNotIn('alert-danger', carte)


if __name__ == '__main__':
    unittest.main()
