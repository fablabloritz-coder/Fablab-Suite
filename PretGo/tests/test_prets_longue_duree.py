"""Tests : prêts longue durée (sans date de fin), DB SQLite temporaire."""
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


class PretsLongueDureeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-longue-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-longue')
        enable_auto_access(app_module.app)
        cls.client = app_module.app.test_client()

        conn = database.get_db()
        try:
            cur = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie) VALUES ('Durand', 'Alice', 'enseignant')")
            cls.personne_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _create(self, objet, duree_type):
        resp = self.client.post('/nouveau-pret', data={
            'personne_id': str(self.personne_id),
            'items_description[]': objet,
            'items_materiel_id[]': '',
            'duree_type': duree_type,
        })
        self.assertIn(resp.status_code, (200, 302), resp.data[:300])
        conn = database.get_db()
        try:
            return conn.execute(
                'SELECT * FROM prets WHERE descriptif_objets = ?', (objet,)).fetchone()
        finally:
            conn.close()

    def test_creation_longue_duree(self):
        pret = self._create('PC portable prof', 'longue_duree')
        self.assertIsNotNone(pret)
        self.assertEqual(pret['type_duree'], 'longue_duree')
        self.assertEqual(pret['date_retour_prevue'], '2999-12-31')

    def test_jamais_en_retard(self):
        from utils import calcul_depassement_heures
        pret = self._create('Tablette prof', 'longue_duree')
        depasse, _ = calcul_depassement_heures(
            '2000-01-01 08:00:00', None, None, date_retour_prevue=pret['date_retour_prevue'])
        self.assertFalse(depasse)

    def test_onglet_et_alertes(self):
        self._create('Casque audio', 'longue_duree')
        self._create('Livre normal', 'jours')
        page = self.client.get('/prets-longue-duree')
        self.assertEqual(page.status_code, 200)
        html = page.data.decode('utf-8')
        self.assertIn('Casque audio', html)
        self.assertNotIn('Livre normal', html)
        self.assertEqual(self.client.get('/alertes').status_code, 200)

    def _compter_prets_classiques(self):
        conn = database.get_db()
        try:
            return conn.execute(
                "SELECT COUNT(*) FROM prets WHERE retour_confirme = 0 "
                "AND IFNULL(type_duree, '') != 'longue_duree'"
            ).fetchone()[0]
        finally:
            conn.close()

    def test_accueil_exclut_les_prets_longue_duree(self):
        """La liste et le compteur de l'accueil ne comptent que les prêts classiques."""
        self._create('Imprimante longue', 'longue_duree')
        self._create('Manuel normal', 'jours')

        html = self.client.get('/').data.decode('utf-8')
        self.assertIn('Manuel normal', html)
        self.assertNotIn('Imprimante longue', html)

        attendu = self._compter_prets_classiques()
        self.assertIn(f'Prêts en cours ({attendu})', html)

    def test_compteur_fabhome_exclut_les_prets_longue_duree(self):
        """Le compteur FabSuite suit la même règle que l'accueil."""
        from routes import _widget_active_loans

        self._create('Video projecteur longue', 'longue_duree')
        self._create('Roman normal', 'jours')

        import app as app_module
        with app_module.app.app_context():
            valeur = _widget_active_loans()['value']
        self.assertEqual(valeur, self._compter_prets_classiques())

    def test_compteur_admin_exclut_les_prets_longue_duree(self):
        """Le tableau de bord admin affiche le même « Prêts en cours » que l'accueil."""
        self._create('Ecran longue duree', 'longue_duree')
        self._create('Classeur normal', 'jours')

        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True
        html = self.client.get('/admin').data.decode('utf-8')

        attendu = self._compter_prets_classiques()
        self.assertIn(
            f'<div class="number text-warning">{attendu}</div>\n            <div class="label">Prêts en cours</div>',
            html,
        )

    def test_aucun_ecran_n_affiche_la_date_sentinelle(self):
        """31/12/2999 est un stockage interne : aucun écran ne doit le montrer."""
        pret = self._create('Station longue duree', 'longue_duree')
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True

        pages = [
            '/',
            '/prets-longue-duree',
            f"/pret/{pret['id']}",
            f"/pret/modifier/{pret['id']}",
            f"/retour/{pret['id']}",
            f"/historique/personne/{self.personne_id}",
            f"/api/personnes/{self.personne_id}/prets-actifs",
            '/reservations',
        ]
        for url in pages:
            body = self.client.get(url).get_data(as_text=True)
            self.assertNotIn('2999', body, f"{url} affiche la date sentinelle")

    def test_rappels_email_ignorent_les_prets_longue_duree(self):
        """Ni la liste automatique ni un envoi ciblé ne retiennent un prêt sans échéance."""
        pret = self._create('Serveur longue duree', 'longue_duree')

        import app as app_module
        import utils
        with app_module.app.app_context():
            conn = database.get_db()
            try:
                automatique = utils.lister_prets_pour_rappel_mail(conn)
                cible = utils.lister_prets_pour_rappel_mail(conn, pret_ids=[pret['id']])
            finally:
                conn.close()

        self.assertNotIn('Serveur longue duree', [p['descriptif_objets'] for p in automatique])
        self.assertNotIn('Serveur longue duree', [p['descriptif_objets'] for p in cible])

    def test_exports_csv_sans_date_sentinelle(self):
        """Aucun export CSV ne contient 31/12/2999."""
        self._create('Imprimante longue', 'longue_duree')
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True

        for url in ('/export-prets', '/export-prets-en-cours', '/export-alertes',
                    '/export-personnes', '/export-inventaire', '/export-reservations'):
            body = self.client.get(url).get_data(as_text=True)
            self.assertNotIn('2999', body, f"{url} contient la date sentinelle")

    def _ligne(self, html, nom):
        for morceau in html.split('<tr'):
            if nom in morceau:
                return morceau
        self.fail(f'{nom} absent de la page')

    def test_historique_affiche_le_badge_longue_duree(self):
        """Les deux historiques montrent la categorie, sans la masquer."""
        self._create('Badge longue duree', 'longue_duree')
        self._create('Badge pret normal', 'jours')

        for url in ('/historique',
                    f'/personnes/historique/{self.personne_id}'):
            html = self.client.get(url).get_data(as_text=True)
            longues = self._ligne(html, 'Badge longue duree')
            self.assertIn('Longue durée', longues, url)
            self.assertIn('class="badge bg-primary"', longues, url)
            self.assertNotIn(
                'Longue durée', self._ligne(html, 'Badge pret normal'), url)

    def test_historique_badge_sur_un_pret_longue_duree_retourne(self):
        """Un prêt longue durée rendu garde son badge dans les historiques."""
        pret = self._create('Badge longue rendu', 'longue_duree')
        conn = database.get_db()
        try:
            conn.execute(
                "UPDATE prets SET retour_confirme = 1, "
                "date_retour = '2026-12-12 10:00:00' WHERE id = ?",
                (pret['id'],),
            )
            conn.commit()
        finally:
            conn.close()

        for url in ('/historique',
                    f'/personnes/historique/{self.personne_id}'):
            ligne = self._ligne(
                self.client.get(url).get_data(as_text=True),
                'Badge longue rendu')
            self.assertIn('Longue durée', ligne, url)

    def test_pages_detail_et_modification(self):
        pret = self._create('Clavier', 'longue_duree')
        detail = self.client.get(f"/pret/{pret['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn('sans date de fin', detail.data.decode('utf-8'))
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True
        self.assertEqual(self.client.get(f"/pret/modifier/{pret['id']}").status_code, 200)


if __name__ == '__main__':
    unittest.main()
