"""Tests : champ emprunteur PretGo (règle Annuaire, fiche et nom figé)."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import annuaire_personnes  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import database  # noqa: E402


class EmprunteurAnnuaireTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-emprunteur-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()
        annuaire_personnes.reinitialiser_cache()

        import app as app_module
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-emprunteur')
        cls.app = app_module.app
        cls.client = app_module.app.test_client()

        cls.humains = [
            {
                'id': 'h-0001', 'nom': 'Durand', 'prenom': 'Alice',
                'type_code': 'enseignant', 'type_libelle': 'Enseignant',
                'profil_code': 'enseignant', 'classe': '', 'statut': 'actif',
            },
            {
                'id': 'h-0002', 'nom': 'Martin', 'prenom': 'Paul',
                'type_code': 'eleve', 'type_libelle': 'Élève',
                'profil_code': 'lecteur', 'classe': '6e A', 'statut': 'actif',
            },
            {
                'id': 'h-0003', 'nom': 'Prof', 'prenom': 'Test',
                'type_code': 'enseignant', 'type_libelle': 'Enseignant',
                'profil_code': 'enseignant', 'classe': '', 'statut': 'actif',
            },
        ]
        corr.ecrire_snapshot(
            corr.chemin_snapshot(database.DATA_DIR),
            corr.normaliser_fiches(cls.humains)[0],
            source='test',
        )

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        annuaire_personnes.reinitialiser_cache()
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM personnes')
            conn.execute("UPDATE inventaire SET etat = 'disponible'")
            conn.commit()
        finally:
            conn.close()

    def _regle(self, mode='tout', valeurs=None, texte_libre=False):
        return {
            'cle': 'pretgo.emprunteur',
            'source': {'mode': mode, 'valeurs': valeurs or []},
            'texte_libre': texte_libre,
            'choix_multiple': False,
        }

    def test_choix_suit_la_regle_tout_types_et_profils(self):
        conn = database.get_db()
        try:
            tout = annuaire_personnes.choix_emprunteurs(
                db=conn, humains=self.humains, regle=self._regle()
            )
            self.assertEqual(
                {c['fiche_id'] for c in tout}, {'h-0001', 'h-0002'}
            )
            eleves = annuaire_personnes.choix_emprunteurs(
                db=conn, humains=self.humains,
                regle=self._regle('types', ['eleve']),
            )
            self.assertEqual([c['fiche_id'] for c in eleves], ['h-0002'])
            self.assertEqual(eleves[0]['classe'], '6e A')
            self.assertEqual(eleves[0]['type_libelle'], 'Élève')
            profils = annuaire_personnes.choix_emprunteurs(
                db=conn, humains=self.humains,
                regle=self._regle('profils', ['lecteur']),
            )
            self.assertEqual([c['fiche_id'] for c in profils], ['h-0002'])
        finally:
            conn.close()

    def test_resolution_fiche_cree_le_miroir_et_fige_le_nom(self):
        conn = database.get_db()
        try:
            resultat = annuaire_personnes.resoudre_emprunteur(
                {
                    'emprunteur_fiche_id': 'h-0002',
                    'personne_id': '',
                    'emprunteur_libre': '',
                },
                conn,
                humains=self.humains,
                regle=self._regle(),
            )
            self.assertEqual(resultat['fiche_id'], 'h-0002')
            self.assertEqual(resultat['nom'], 'Paul Martin')
            row = conn.execute(
                'SELECT * FROM personnes WHERE id = ?',
                (resultat['personne_id'],),
            ).fetchone()
            self.assertEqual(row['annuaire_id'], 'h-0002')
            self.assertEqual(row['annuaire_nom'], 'Paul Martin')
            self.assertEqual(row['nom'], 'Martin')
            self.assertEqual(row['prenom'], 'Paul')
            self.assertEqual(row['classe'], '6e A')
        finally:
            conn.close()

    def test_personne_existante_garde_son_nom_et_son_historique(self):
        conn = database.get_db()
        try:
            pid = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, classe) "
                "VALUES ('Durand', 'Alice', 'enseignant', '2nde B')"
            ).lastrowid
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt) "
                "VALUES (?, 'Ancien prêt', datetime('now'))",
                (pid,),
            ).lastrowid
            conn.commit()

            resultat = annuaire_personnes.resoudre_emprunteur(
                {'emprunteur_fiche_id': 'h-0001'},
                conn,
                humains=self.humains,
                regle=self._regle(),
            )
            self.assertEqual(resultat['personne_id'], pid)
            row = conn.execute(
                'SELECT nom, prenom, classe, annuaire_id, annuaire_nom '
                'FROM personnes WHERE id = ?', (pid,),
            ).fetchone()
            self.assertEqual(row['nom'], 'Durand')
            self.assertEqual(row['prenom'], 'Alice')
            self.assertEqual(row['classe'], '2nde B')
            self.assertEqual(row['annuaire_id'], 'h-0001')
            self.assertEqual(row['annuaire_nom'], 'Alice Durand')
            ancien = conn.execute(
                'SELECT personne_id, descriptif_objets FROM prets WHERE id = ?',
                (pret_id,),
            ).fetchone()
            self.assertEqual(ancien['personne_id'], pid)
            self.assertEqual(ancien['descriptif_objets'], 'Ancien prêt')
            self.assertEqual(
                conn.execute('SELECT COUNT(*) FROM personnes').fetchone()[0], 1
            )
        finally:
            conn.close()

    def test_texte_libre_seulement_si_regle_cochee(self):
        conn = database.get_db()
        try:
            with self.assertRaises(ValueError):
                annuaire_personnes.resoudre_emprunteur(
                    {'emprunteur_libre': 'Personne Libre'},
                    conn,
                    humains=self.humains,
                    regle=self._regle(texte_libre=False),
                )
            avant = conn.execute('SELECT COUNT(*) FROM personnes').fetchone()[0]
            with self.assertRaises(ValueError) as ctx:
                annuaire_personnes.resoudre_emprunteur(
                    {'emprunteur_libre': 'Personne Libre'},
                    conn,
                    humains=self.humains,
                    regle=self._regle(texte_libre=True),
                )
            self.assertIn("créez la fiche dans l'Annuaire", str(ctx.exception))
            self.assertEqual(
                conn.execute('SELECT COUNT(*) FROM personnes').fetchone()[0],
                avant,
            )
        finally:
            conn.close()

    def test_adresse_ajout_calculee_depuis_fabhome_url(self):
        url = annuaire_personnes.url_ajout_fiche(
            env={'FABHOME_URL': 'http://fabhome.exemple:3101/'}
        )
        self.assertEqual(url, 'http://fabhome.exemple:3101/annuaire/ajouter')
        self.assertEqual(annuaire_personnes.url_ajout_fiche(env={}), '')

    def test_emprunteur_par_fiche_retrouve_le_nom_et_refuse_une_fiche_absente(self):
        conn = database.get_db()
        try:
            fiche = annuaire_personnes.emprunteur_par_fiche(
                conn, 'h-0002', humains=self.humains, regle=self._regle()
            )
            self.assertEqual(fiche['fiche_id'], 'h-0002')
            self.assertIn('Martin', fiche['nom'])
            self.assertIn('Paul', fiche['nom'])
            self.assertIsNone(annuaire_personnes.emprunteur_par_fiche(
                conn, 'h-9999', humains=self.humains, regle=self._regle()
            ))
        finally:
            conn.close()

    def test_api_emprunteurs_retrouve_une_fiche_par_id_et_signale_absente(self):
        with mock.patch.object(
            annuaire_personnes, 'fiches_annuaire', return_value=self.humains
        ):
            trouve = self.client.get('/api/annuaire/emprunteurs?fiche_id=h-0002')
            self.assertEqual(trouve.status_code, 200)
            fiches = trouve.get_json()
            self.assertEqual(len(fiches), 1)
            self.assertEqual(fiches[0]['fiche_id'], 'h-0002')
            self.assertIn('Martin', fiches[0]['nom'])

            absent = self.client.get('/api/annuaire/emprunteurs?fiche_id=h-9999')
            self.assertEqual(absent.status_code, 200)
            self.assertEqual(absent.get_json(), [])

    def test_brouillon_restaure_ne_plus_afficher_de_libelle_brut(self):
        source = os.path.join(_APP_DIR, 'templates', 'nouveau_pret.html')
        with open(source, encoding='utf-8') as handle:
            gabarit = handle.read()
        self.assertNotIn("'Fiche ' + fid : ('Personne #' + pid)", gabarit)
        self.assertNotIn("Personne #", gabarit)
        self.assertIn('Fiche absente', gabarit)
        self.assertIn('Fiche indisponible', gabarit)
        self.assertIn('/api/annuaire/emprunteurs?fiche_id=', gabarit)

    def test_creation_pret_enregistre_fiche_et_nom_fige(self):
        conn = database.get_db()
        try:
            mat_id = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, etat, actif) "
                "VALUES ('EMP-1', 'PC portable', 'disponible', 1)"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()
        resp = self.client.post(
            '/nouveau-pret',
            data={
                'emprunteur_fiche_id': 'h-0002',
                'personne_id': '',
                'linked_items_description[]': 'PC portable (EMP-1)',
                'linked_items_materiel_id[]': str(mat_id),
                'duree_type': 'jours',
                'duree_jours': '7',
            },
        )
        self.assertIn(resp.status_code, (200, 302), resp.data[:300])
        conn = database.get_db()
        try:
            pret = conn.execute(
                'SELECT * FROM prets ORDER BY id DESC LIMIT 1'
            ).fetchone()
            self.assertIsNotNone(pret)
            self.assertEqual(pret['emprunteur_fiche_id'], 'h-0002')
            self.assertEqual(pret['emprunteur_nom'], 'Paul Martin')
            personne = conn.execute(
                'SELECT * FROM personnes WHERE id = ?',
                (pret['personne_id'],),
            ).fetchone()
            self.assertEqual(personne['annuaire_id'], 'h-0002')
        finally:
            conn.close()

    def test_reservation_enregistre_fiche_et_nom_fige(self):
        conn = database.get_db()
        try:
            mat_id = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, etat, actif) "
                "VALUES ('EMP-2', 'Videoprojecteur', 'disponible', 1)"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()
        resp = self.client.post(
            '/reservations',
            data={
                'emprunteur_fiche_id': 'h-0002',
                'personne_id': '',
                'date_reservation': '2030-01-10T09:00',
                'date_fin_reservation': '2030-01-10T17:00',
                'statut': 'confirmee',
                'res_items_description[]': 'Videoprojecteur (EMP-2)',
                'res_items_materiel_id[]': str(mat_id),
            },
        )
        self.assertIn(resp.status_code, (200, 302), resp.data[:300])
        conn = database.get_db()
        try:
            reservation = conn.execute(
                'SELECT * FROM reservations ORDER BY id DESC LIMIT 1'
            ).fetchone()
            self.assertIsNotNone(reservation)
            self.assertEqual(reservation['emprunteur_fiche_id'], 'h-0002')
            self.assertEqual(reservation['emprunteur_nom'], 'Paul Martin')
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
