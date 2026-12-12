"""Tests : historique, fiche de prêt et recherche suivent le retard réel.

Depuis la 1.33.10, seul `retard_pret()` décide du retard. Trois pages
appelaient encore `calcul_depassement_heures()` directement et affichaient
« EN RETARD » pour un prêt sans échéance ou en longue durée. Ces tests
couvrent les trois cas sur `/historique`, `/pret/<id>`, `/recherche` et
`/personnes/historique/<id>` : un vrai retard, un prêt sans échéance, un prêt
longue durée.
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


class RetardPagesTests(unittest.TestCase):
    """Rendu réel des quatre pages, sur une base neuve."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-retard-pages-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-pages')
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
                "VALUES ('Desvalois', 'Edwina', 'eleve', 1)"
            ).lastrowid
            self.prets = {}
            for nom, champs in (
                ('RetardSixHeures', dict(
                    date_emprunt=_il_y_a(hours=10), type_duree='heures',
                    duree_pret_heures=4)),
                ('SansDuree', dict(
                    date_emprunt=_il_y_a(days=40), type_duree='aucune')),
                ('LongueDuree', dict(
                    date_emprunt=_il_y_a(days=40), type_duree='longue_duree',
                    date_retour_prevue='2999-12-31')),
            ):
                self.prets[nom] = conn.execute(
                    "INSERT INTO prets (personne_id, descriptif_objets, "
                    "date_emprunt, duree_pret_heures, date_retour_prevue, "
                    "type_duree, retour_confirme) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0)",
                    (self.personne_id, nom, champs['date_emprunt'],
                     champs.get('duree_pret_heures'),
                     champs.get('date_retour_prevue'), champs['type_duree']),
                ).lastrowid
            conn.commit()
        finally:
            conn.close()

    # ── helpers ──────────────────────────────────────────────
    def _ligne(self, html, nom):
        """Fragment de tableau qui contient ce nom."""
        for morceau in html.split('<tr'):
            if nom in morceau:
                return morceau
        self.fail(f'{nom} absent de la page')

    def _verifier_lignes(self, html):
        self.assertIn('badge-urgent', self._ligne(html, 'RetardSixHeures'))
        for nom in ('SansDuree', 'LongueDuree'):
            ligne = self._ligne(html, nom)
            self.assertNotIn('badge-urgent', ligne, nom)
            self.assertNotIn('En retard', ligne, nom)
            self.assertIn('En cours', ligne, nom)

    # ── pages ────────────────────────────────────────────────
    def test_historique_suit_le_retard_reel(self):
        html = self.client.get('/historique').get_data(as_text=True)
        self.assertIn('En retard', self._ligne(html, 'RetardSixHeures'))
        self._verifier_lignes(html)

    def test_fiche_pret_suit_le_retard_reel(self):
        html = self.client.get(
            f"/pret/{self.prets['RetardSixHeures']}").get_data(as_text=True)
        self.assertIn('EN RETARD', html)
        self.assertNotIn('EN COURS', html)

        for nom in ('SansDuree', 'LongueDuree'):
            page = self.client.get(
                f"/pret/{self.prets[nom]}").get_data(as_text=True)
            self.assertNotIn('EN RETARD', page, nom)
            self.assertIn('EN COURS', page, nom)

    def test_recherche_suit_le_retard_reel(self):
        html = self.client.get(
            '/recherche?q=Desvalois').get_data(as_text=True)
        self.assertIn('En retard', self._ligne(html, 'RetardSixHeures'))
        self._verifier_lignes(html)

    def test_rappels_email_ignorent_un_pret_sans_echeance(self):
        import utils

        conn = database.get_db()
        try:
            candidats = utils.lister_prets_pour_rappel_mail(conn)
        finally:
            conn.close()

        noms = [c['descriptif_objets'] for c in candidats]
        self.assertIn('RetardSixHeures', noms)
        self.assertNotIn('SansDuree', noms)
        self.assertNotIn('LongueDuree', noms)

    def test_rappels_email_gardent_le_retour_sous_24h(self):
        import utils

        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, "
                "date_emprunt, duree_pret_heures, type_duree, retour_confirme) "
                "VALUES (?, 'RetourProche', ?, 24, 'heures', 0)",
                (self.personne_id, _il_y_a(hours=12)),
            )
            conn.commit()
            candidats = utils.lister_prets_pour_rappel_mail(
                conn, inclure_retour_24h=True)
        finally:
            conn.close()

        labels = {c['descriptif_objets']: c['reminder_label'] for c in candidats}
        self.assertEqual(labels.get('RetourProche'), 'Retour < 24h')

    def test_historique_personne_suit_le_retard_reel(self):
        html = self.client.get(
            f'/personnes/historique/{self.personne_id}').get_data(as_text=True)
        self.assertIn('En retard', self._ligne(html, 'RetardSixHeures'))
        self._verifier_lignes(html)


if __name__ == '__main__':
    unittest.main()
