"""Tests PretGo des finitions de l'audit global (PT-6, PT-7, PT-9)."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _ROOT, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

os.environ['TESTING'] = '1'

import annuaire_personnes  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import database  # noqa: E402


HUMAINS = [
    {
        'id': 'h-7001', 'nom': 'NOUVEAU', 'prenom': 'Paul',
        'type_code': 'enseignant', 'type_libelle': 'Enseignant',
        'profil_code': 'enseignant', 'classe': '', 'statut': 'actif',
    },
    {
        'id': 'h-7002', 'nom': 'ARCHIVE', 'prenom': 'Claire',
        'type_code': 'enseignant', 'type_libelle': 'Enseignant',
        'profil_code': 'enseignant', 'classe': '', 'statut': 'archive',
    },
]


class FinitionsAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-finitions-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        cls._env = mock.patch.dict(os.environ, {
            'FABHOME_URL': '',
            'PRETGO_API_TOKEN': '',
            'FABSUITE_ACCESS_POLICY_FILE': os.path.join(
                cls._tmpdir, 'access_policy.json'
            ),
        })
        cls._env.start()
        database.init_db()
        annuaire_personnes.reinitialiser_cache()
        corr.ecrire_snapshot(
            corr.chemin_snapshot(database.DATA_DIR),
            corr.normaliser_fiches(HUMAINS)[0],
            source='test',
        )

        import app as app_module
        from access_support import enable_auto_access
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-finitions')
        enable_auto_access(app_module.app)
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        cls._env.stop()
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        annuaire_personnes.reinitialiser_cache()
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM prets')
            conn.execute('DELETE FROM personnes')
            conn.execute('DELETE FROM inventaire')
            if not conn.execute('SELECT COUNT(*) FROM categories_materiel').fetchone()[0]:
                conn.execute(
                    "INSERT INTO categories_materiel (nom, prefixe_inventaire) "
                    "VALUES ('Informatique', 'PC')"
                )
            conn.commit()
        finally:
            conn.close()
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['must_change_password'] = False

    def _personne(self, nom, prenom, annuaire_id='', annuaire_nom=''):
        conn = database.get_db()
        try:
            cur = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, actif, "
                "annuaire_id, annuaire_nom) VALUES (?, ?, 'enseignant', 1, ?, ?)",
                (nom, prenom, annuaire_id, annuaire_nom),
            )
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()

    def test_demo_nutile_aucune_personne_locale(self):
        conn = database.get_db()
        try:
            avant = conn.execute('SELECT COUNT(*) FROM personnes').fetchone()[0]
        finally:
            conn.close()
        reponse = self.client.post('/admin/generer-demo')
        self.assertEqual(reponse.status_code, 302)
        conn = database.get_db()
        try:
            apres = conn.execute('SELECT COUNT(*) FROM personnes').fetchone()[0]
            materiels = conn.execute('SELECT COUNT(*) FROM inventaire').fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(apres, avant)
        self.assertGreater(materiels, 0)

    def test_personnes_affiche_le_nom_courant_et_rafraichit_le_nom_fige(self):
        self._personne('AncienLocalXYZ', 'Local', 'h-7001', 'Ancien Nom')
        self._personne('AncienArchive', 'Local', 'h-7002', 'Ancien Archive')
        self._personne('SansFiche', 'Local', 'h-7999', 'Nom Fige')
        reponse = self.client.get('/personnes')
        self.assertEqual(reponse.status_code, 200)
        page = reponse.get_data(as_text=True)
        self.assertIn('<strong>NOUVEAU</strong>', page)
        self.assertIn('<strong>ARCHIVE</strong>', page)
        self.assertNotIn('<strong>AncienLocalXYZ</strong>', page)
        self.assertIn('<strong>Nom Fige</strong>', page)
        conn = database.get_db()
        try:
            noms = {
                row['annuaire_id']: row['annuaire_nom']
                for row in conn.execute(
                    "SELECT annuaire_id, annuaire_nom FROM personnes"
                ).fetchall()
            }
        finally:
            conn.close()
        self.assertEqual(noms['h-7001'], 'Paul NOUVEAU')
        self.assertEqual(noms['h-7002'], 'Claire ARCHIVE')
        self.assertEqual(noms['h-7999'], 'Nom Fige')

    def test_reliaison_rafraichit_annuaire_nom_existant(self):
        pid = self._personne('Ancien', 'Nom', 'h-7001', 'Ancien Nom')
        conn = database.get_db()
        try:
            annuaire_personnes.resoudre_emprunteur(
                {'emprunteur_fiche_id': 'h-7001'},
                conn,
                humains=[{
                    'id': 'h-7001', 'nom': 'DURAND', 'prenom': 'Paul',
                    'type_code': 'enseignant', 'type_libelle': 'Enseignant',
                    'statut': 'actif',
                }],
                regle={'cle': 'pretgo.emprunteur', 'source': {'mode': 'tout', 'valeurs': []},
                       'texte_libre': False, 'choix_multiple': False},
            )
            nom = conn.execute(
                "SELECT annuaire_nom FROM personnes WHERE id = ?", (pid,)
            ).fetchone()['annuaire_nom']
        finally:
            conn.close()
        self.assertEqual(nom, 'Paul DURAND')

    def test_texte_libre_ne_cree_plus_de_personne_locale(self):
        pid = self._personne('Existante', 'Locale')
        conn = database.get_db()
        try:
            with self.assertRaises(ValueError):
                annuaire_personnes.resoudre_emprunteur(
                    {'emprunteur_libre': 'Personne Libre'},
                    conn,
                    humains=HUMAINS,
                    regle={'cle': 'pretgo.emprunteur',
                           'source': {'mode': 'tout', 'valeurs': []},
                           'texte_libre': True, 'choix_multiple': False},
                )
            lignes = conn.execute('SELECT id FROM personnes').fetchall()
        finally:
            conn.close()
        self.assertEqual([row['id'] for row in lignes], [pid])


if __name__ == '__main__':
    unittest.main()
