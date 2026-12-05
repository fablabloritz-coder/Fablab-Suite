"""Tests : prolongation rapide d'un prêt depuis sa fiche.

Couvre les durées rapides (+N jours), la fin de journée, la date précise,
les bornes (date passée), le conflit de réservation, le prêt retourné et le
prêt longue durée.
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
from utils import LONGUE_DUREE_DATE, lister_prets_pour_rappel_mail  # noqa: E402


class ProlongationPretTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-prolongation-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-prolongation')
        cls.client = app_module.app.test_client()

        conn = database.get_db()
        try:
            cls.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie) "
                "VALUES ('Petit', 'Lina', 'lina.petit@example.org', 'eleve')"
            ).lastrowid
            cls.materiel_a = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, etat, actif) "
                "VALUES ('PRO-A', 'Informatique', 'disponible', 1)"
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
            conn.execute("UPDATE inventaire SET etat = 'disponible'")
            conn.commit()
            database.set_setting('reservation_buffer_hours', '24', conn=conn)
            database.set_setting('reservation_lock_window_hours', '48', conn=conn)
            database.set_setting('heure_fin_journee', '17:45', conn=conn)
            conn.commit()
        finally:
            conn.close()

    # ── Helpers ──────────────────────────────────────────────
    def _inserer_pret(self, objets, debut, jours=7, type_duree='jours',
                      date_retour_prevue=None):
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree, date_retour_prevue, retour_confirme) "
                "VALUES (?, ?, ?, ?, ?, ?, 0)",
                (self.personne_id,
                 ' + '.join(f'Informatique ({numero})' for numero, _ in objets),
                 debut.strftime('%Y-%m-%d %H:%M:%S'), jours, type_duree,
                 date_retour_prevue),
            ).lastrowid
            for numero, materiel_id in objets:
                conn.execute(
                    'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                    (pret_id, materiel_id, f'Informatique ({numero})'),
                )
                if materiel_id:
                    conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (materiel_id,))
            conn.commit()
            return pret_id
        finally:
            conn.close()

    def _pret(self, pret_id):
        conn = database.get_db()
        try:
            return conn.execute('SELECT * FROM prets WHERE id = ?', (pret_id,)).fetchone()
        finally:
            conn.close()

    def _prolonger(self, pret_id, **data):
        return self.client.post(
            f'/pret/{pret_id}/prolonger', data=data, follow_redirects=True
        ).get_data(as_text=True)

    def _reserver_objet(self, heures):
        debut = datetime.datetime.now() + datetime.timedelta(hours=heures)
        fin = debut + datetime.timedelta(hours=2)
        self.client.post('/reservations', data={
            'personne_id': str(self.personne_id),
            'date_reservation': debut.strftime('%Y-%m-%dT%H:%M'),
            'date_fin_reservation': fin.strftime('%Y-%m-%dT%H:%M'),
            'statut': 'confirmee',
            'res_items_description[]': 'Informatique (PRO-A)',
            'res_items_materiel_id[]': str(self.materiel_a),
        }, follow_redirects=True)

    # ── Durées rapides ───────────────────────────────────────
    def test_plus_un_jour_repousse_l_echeance(self):
        debut = datetime.datetime.now() - datetime.timedelta(days=2)
        pret_id = self._inserer_pret([('PRO-A', self.materiel_a)], debut, jours=7)

        texte = self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='1')

        self.assertIn('Prêt prolongé', texte)
        pret = self._pret(pret_id)
        self.assertEqual(
            pret['date_retour_prevue'],
            (debut + datetime.timedelta(days=8)).strftime('%Y-%m-%d'),
        )
        self.assertEqual(pret['type_duree'], 'date_precise')
        self.assertIsNone(pret['duree_pret_jours'])
        self.assertIsNone(pret['duree_pret_heures'])
        self.assertIsNotNone(pret['date_modification'])

    def test_pret_en_retard_part_de_maintenant(self):
        debut = datetime.datetime.now() - datetime.timedelta(days=10)
        pret_id = self._inserer_pret([('PRO-A', self.materiel_a)], debut, jours=7)
        demain = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime('%Y-%m-%d')

        texte = self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='1')

        self.assertIn('Prêt prolongé', texte)
        self.assertEqual(self._pret(pret_id)['date_retour_prevue'], demain)

    def test_prolongation_sort_du_rappel_de_retard(self):
        debut = datetime.datetime.now() - datetime.timedelta(days=10)
        pret_id = self._inserer_pret([('PRO-A', self.materiel_a)], debut, jours=7)

        self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='7')

        conn = database.get_db()
        try:
            candidats = lister_prets_pour_rappel_mail(conn, pret_ids=[pret_id])
        finally:
            conn.close()
        self.assertEqual(candidats, [])

    def test_fin_de_journee(self):
        conn = database.get_db()
        try:
            database.set_setting('heure_fin_journee', '23:59', conn=conn)
            conn.commit()
        finally:
            conn.close()
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)], datetime.datetime.now(), jours=7
        )
        maintenant = datetime.datetime.now()
        fin = maintenant.replace(hour=23, minute=59, second=0, microsecond=0)
        if fin <= maintenant:
            fin += datetime.timedelta(days=1)

        texte = self._prolonger(pret_id, prolongation_type='fin_journee')

        self.assertIn('Prêt prolongé', texte)
        self.assertEqual(self._pret(pret_id)['date_retour_prevue'], fin.strftime('%Y-%m-%d'))

    # ── Date précise et bornes ───────────────────────────────
    def test_date_precise_acceptee(self):
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)], datetime.datetime.now(), jours=7
        )
        demain = datetime.datetime.now() + datetime.timedelta(days=1)

        texte = self._prolonger(
            pret_id,
            prolongation_type='date_precise',
            date_retour_prevue=demain.strftime('%Y-%m-%d'),
        )

        self.assertIn('Prêt prolongé', texte)
        self.assertEqual(
            self._pret(pret_id)['date_retour_prevue'], demain.strftime('%Y-%m-%d')
        )

    def test_date_passee_refusee(self):
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)], datetime.datetime.now(), jours=7
        )
        hier = datetime.datetime.now() - datetime.timedelta(days=1)

        texte = self._prolonger(
            pret_id,
            prolongation_type='date_precise',
            date_retour_prevue=hier.strftime('%Y-%m-%d'),
        )

        self.assertIn('postérieure à maintenant', texte)
        pret = self._pret(pret_id)
        self.assertIsNone(pret['date_retour_prevue'])
        self.assertEqual(pret['duree_pret_jours'], 7)

    def test_duree_invalide_refusee(self):
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)], datetime.datetime.now(), jours=7
        )

        texte = self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='0')

        self.assertIn('comprise entre 1 et 365 jours', texte)
        self.assertEqual(self._pret(pret_id)['duree_pret_jours'], 7)

    # ── Conflits et prêts non prolongeables ──────────────────
    def test_conflit_de_reservation_refuse(self):
        self._reserver_objet(heures=120)
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)], datetime.datetime.now(), jours=2
        )

        texte = self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='7')

        self.assertIn('conflit avec une réservation future', texte)
        pret = self._pret(pret_id)
        self.assertIsNone(pret['date_retour_prevue'])
        self.assertEqual(pret['type_duree'], 'jours')

    def test_pret_retourne_refuse(self):
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)], datetime.datetime.now(), jours=7
        )
        conn = database.get_db()
        try:
            conn.execute('UPDATE prets SET retour_confirme = 1 WHERE id = ?', (pret_id,))
            conn.commit()
        finally:
            conn.close()

        texte = self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='7')

        self.assertIn('déjà retourné', texte)
        self.assertIsNone(self._pret(pret_id)['date_retour_prevue'])

    def test_pret_longue_duree_refuse(self):
        pret_id = self._inserer_pret(
            [('PRO-A', self.materiel_a)],
            datetime.datetime.now(),
            jours=None,
            type_duree='longue_duree',
            date_retour_prevue=LONGUE_DUREE_DATE,
        )

        texte = self._prolonger(pret_id, prolongation_type='jours', prolongation_jours='7')

        self.assertIn('longue durée', texte)
        self.assertEqual(self._pret(pret_id)['date_retour_prevue'], LONGUE_DUREE_DATE)


if __name__ == '__main__':
    unittest.main()
