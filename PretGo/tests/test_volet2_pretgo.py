"""Volet 2 PretGo : liste rouge Annuaire (PT-2), écrans personnes retirés
(PT-5) et liste filtrée des actifs sans fiche (PT-8)."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

os.environ['TESTING'] = '1'

import annuaire_personnes  # noqa: E402
import database  # noqa: E402


class Volet2PretGoTests(unittest.TestCase):
    ADMIN_PASSWORD = 'PretGo-Test-Admin-2026!'

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-volet2-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()
        annuaire_personnes.reinitialiser_cache()

        import app as app_module
        from access_support import enable_auto_access

        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-volet2-pretgo')
        cls.app = app_module.app
        store = cls.app.extensions['fabsuite_auth']
        cls._orig_store = (store.data_dir, store.path)
        store.data_dir = cls._tmpdir
        store.path = os.path.join(cls._tmpdir, 'admin_auth.json')
        ok, message = store.reset_password(cls.ADMIN_PASSWORD)
        if not ok:
            raise RuntimeError(message)
        with open(store.path, encoding='utf-8') as handle:
            data = json.load(handle)
        data['session_version'] = 0
        data.pop('password_changed_at', None)
        with open(store.path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions['fabsuite_auth']
        store.data_dir, store.path = cls._orig_store
        database.DATABASE_PATH = cls._orig_db
        database.DATA_DIR = cls._orig_data
        annuaire_personnes.reinitialiser_cache()
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        annuaire_personnes.reinitialiser_cache()
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM liste_rouge')
            conn.execute('DELETE FROM liste_rouge_tentatives')
            conn.execute('DELETE FROM valeurs_champs_personnalises')
            conn.execute('DELETE FROM champs_personnalises')
            conn.execute('DELETE FROM personnes')
            conn.execute("UPDATE inventaire SET etat = 'disponible'")
            conn.commit()
        finally:
            conn.close()
        self.client = self.app.test_client()
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
            session['auth_epoch'] = 0
            session['must_change_password'] = False

    def _regle_liste_rouge(self, mode='tout', valeurs=None):
        return {
            'cle': 'pretgo.liste_rouge.personne',
            'source': {'mode': mode, 'valeurs': valeurs or []},
            'texte_libre': False,
            'choix_multiple': False,
        }

    def _humains(self):
        return [
            {
                'id': 'h-0042', 'nom': 'Durand', 'prenom': 'Alice',
                'type_code': 'eleve', 'type_libelle': 'Élève',
                'profil_code': 'eleve', 'classe': '6A', 'statut': 'actif',
            },
            {
                'id': 'h-0043', 'nom': 'Martin', 'prenom': 'Paul',
                'type_code': 'enseignant', 'type_libelle': 'Enseignant',
                'profil_code': 'enseignant', 'classe': '', 'statut': 'actif',
            },
        ]

    def _personne(self, nom='DUPONT', prenom='Alice', annuaire_id=''):
        conn = database.get_db()
        try:
            pid = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, classe, actif, annuaire_id) "
                "VALUES (?, ?, 'eleve', '6A', 1, ?)",
                (nom, prenom, annuaire_id),
            ).lastrowid
            conn.commit()
            return pid
        finally:
            conn.close()

    # ── PT-2 : liste rouge depuis l'Annuaire ──────────────────

    def test_regle_liste_rouge_filtre_et_marque_les_fiches(self):
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO liste_rouge (annuaire_id, raison) VALUES ('h-0042', 'Motif')"
            )
            conn.commit()
            regle = self._regle_liste_rouge('types', ['eleve'])
            choix = annuaire_personnes.choix_liste_rouge(
                db=conn, humains=self._humains(), regle=regle
            )
            self.assertEqual([c['fiche_id'] for c in choix], ['h-0042'])
            self.assertTrue(choix[0]['liste_rouge'])
            with mock.patch.object(
                annuaire_personnes.champs_lies, 'regle_champ', return_value=regle
            ) as appel:
                self.assertEqual(
                    annuaire_personnes.regle_liste_rouge()['cle'],
                    'pretgo.liste_rouge.personne',
                )
                appel.assert_called_once_with(
                    'pretgo.liste_rouge.personne', env=None, forcer=False
                )
        finally:
            conn.close()

    def test_admin_ajoute_par_fiche_sans_miroir_et_suit_le_nom_courant(self):
        fiche = {
            'fiche_id': 'h-0077', 'personne_id': '', 'nom': 'Paul Martin',
            'classe': '6A', 'type_libelle': 'Élève', 'liste_rouge': False,
        }
        with mock.patch.object(
            annuaire_personnes, 'fiche_liste_rouge', return_value=fiche
        ):
            reponse = self.admin.post(
                '/admin/liste-rouge/ajouter',
                data={'annuaire_id': 'h-0077', 'raison': 'Dégradation constatée'},
            )
        self.assertEqual(reponse.status_code, 302)
        conn = database.get_db()
        try:
            row = conn.execute(
                "SELECT * FROM liste_rouge WHERE annuaire_id = 'h-0077'"
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row)
        self.assertIsNone(row['personne_id'])
        self.assertEqual(row['raison'], 'Dégradation constatée')

        with mock.patch.object(
            annuaire_personnes, 'noms_courants',
            return_value={'h-0077': {'nom': 'Martin', 'prenom': 'Paul',
                                    'nom_complet': 'Paul Martin'}},
        ):
            page = self.admin.get('/admin/liste-rouge').get_data(as_text=True)
        self.assertIn('Paul Martin', page)
        self.assertIn('Annuaire h-0077', page)
        self.assertIn('Dégradation constatée', page)

        # Renommage dans l'Annuaire : visible sans réécrire le signalement.
        with mock.patch.object(
            annuaire_personnes, 'noms_courants',
            return_value={'h-0077': {'nom': 'Martin', 'prenom': 'Paul',
                                    'nom_complet': 'Paul Martin-Nouveau'}},
        ):
            renomme = self.admin.get('/admin/liste-rouge').get_data(as_text=True)
        self.assertIn('Paul Martin-Nouveau', renomme)

    def test_api_recherche_liste_rouge_et_pas_ancien_endpoint(self):
        resultats = [{
            'fiche_id': 'h-0077', 'nom': 'Paul Martin', 'classe': '6A',
            'type_libelle': 'Élève', 'liste_rouge': True,
        }]
        with mock.patch.object(
            annuaire_personnes, 'rechercher_liste_rouge', return_value=resultats
        ) as recherche:
            reponse = self.admin.get('/api/annuaire/liste-rouge?q=Paul')
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.get_json()[0]['fiche_id'], 'h-0077')
        recherche.assert_called_once()
        self.assertEqual(self.client.get('/api/annuaire/liste-rouge?q=Paul').status_code, 401)
        html = self.admin.get('/admin/liste-rouge').get_data(as_text=True)
        self.assertIn('/api/annuaire/liste-rouge?q=', html)
        self.assertNotIn('/api/personnes?q=', html)

    def test_signalement_fiche_sans_miroir_bloque_le_pret(self):
        pid = self._personne('DUPONT', 'Alice', annuaire_id='h-0042')
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO liste_rouge (annuaire_id, raison) "
                "VALUES ('h-0042', 'Matériel non rendu')"
            )
            conn.commit()
        finally:
            conn.close()

        # Le POST local historique met à jour la fiche existante sans doublon.
        self.admin.post(
            '/admin/liste-rouge/ajouter',
            data={'personne_id': str(pid), 'raison': 'Motif actualisé'},
        )
        conn = database.get_db()
        try:
            total = conn.execute('SELECT COUNT(*) FROM liste_rouge').fetchone()[0]
            row = conn.execute('SELECT * FROM liste_rouge').fetchone()
        finally:
            conn.close()
        self.assertEqual(total, 1)
        self.assertEqual(row['annuaire_id'], 'h-0042')
        self.assertEqual(row['raison'], 'Motif actualisé')

        donnees = {
            'personne_id': str(pid),
            'linked_items_description[]': '',
            'linked_items_materiel_id[]': '',
            'free_text_items[]': 'Câble HDMI',
            'duree_type': 'jours',
            'duree_jours': '7',
        }
        refuse = self.client.post('/nouveau-pret', data=donnees)
        self.assertEqual(refuse.status_code, 200)
        self.assertIn('Emprunteur sur liste rouge', refuse.get_data(as_text=True))
        donnees['admin_password'] = self.ADMIN_PASSWORD
        confirme = self.client.post('/nouveau-pret', data=donnees)
        self.assertEqual(confirme.status_code, 302)
        conn = database.get_db()
        try:
            pret = conn.execute('SELECT * FROM prets ORDER BY id DESC LIMIT 1').fetchone()
        finally:
            conn.close()
        self.assertEqual(pret['personne_id'], pid)
        self.assertEqual(pret['liste_rouge_override'], 1)
        self.assertEqual(pret['liste_rouge_raison'], 'Motif actualisé')

    def test_ajout_local_sans_fiche_refuse_et_legacy_modifiable(self):
        pid = self._personne('DUPONT', 'Alice')
        refus = self.admin.post(
            '/admin/liste-rouge/ajouter',
            data={'personne_id': str(pid), 'raison': 'Nouveau local'},
            follow_redirects=True,
        )
        self.assertIn(
            "Aucune fiche Annuaire", refus.get_data(as_text=True)
        )
        conn = database.get_db()
        try:
            self.assertEqual(
                conn.execute('SELECT COUNT(*) FROM liste_rouge').fetchone()[0], 0
            )
            conn.execute(
                "INSERT INTO liste_rouge (personne_id, raison) "
                "VALUES (?, 'Ancien motif')",
                (pid,),
            )
            conn.commit()
        finally:
            conn.close()
        self.admin.post(
            '/admin/liste-rouge/ajouter',
            data={'personne_id': str(pid), 'raison': 'Motif corrigé'},
        )
        conn = database.get_db()
        try:
            lignes = conn.execute('SELECT * FROM liste_rouge').fetchall()
        finally:
            conn.close()
        self.assertEqual(len(lignes), 1)
        self.assertEqual(lignes[0]['raison'], 'Motif corrigé')
        self.assertIsNone(lignes[0]['annuaire_id'] or None)

    def test_badge_liste_rouge_fiche_sans_miroir_sur_liste_personnes(self):
        self._personne('DUPONT', 'Alice', annuaire_id='h-0042')
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO liste_rouge (annuaire_id, raison) "
                "VALUES ('h-0042', 'Fiche seule')"
            )
            conn.commit()
        finally:
            conn.close()
        page = self.admin.get('/personnes?q=DUPONT')
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn('DUPONT', texte)
        self.assertIn('Alice', texte)
        self.assertIn('Liste rouge', texte)

    def test_fiche_sans_miroir_et_legacy_lisibles_et_retirables(self):
        pid = self._personne('DUPONT', 'Alice')
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO liste_rouge (personne_id, raison) VALUES (?, 'Ancien motif')",
                (pid,),
            )
            conn.execute(
                "INSERT INTO liste_rouge (annuaire_id, raison) VALUES ('h-0088', 'Fiche seule')"
            )
            conn.commit()
        finally:
            conn.close()

        with mock.patch.object(annuaire_personnes, 'noms_courants', return_value={}):
            page = self.admin.get('/admin/liste-rouge')
            texte = page.get_data(as_text=True)
            self.assertIn('DUPONT Alice', texte)
            self.assertIn('signalement local historique', texte)
            self.assertIn('Fiche h-0088', texte)
            ligne_fiche = conn_fiche = None
            conn_fiche = database.get_db()
            try:
                ligne_fiche = conn_fiche.execute(
                    "SELECT id FROM liste_rouge WHERE annuaire_id = 'h-0088'"
                ).fetchone()
            finally:
                conn_fiche.close()
            retrait = self.admin.post(
                f"/admin/liste-rouge/retirer/{ligne_fiche['id']}",
                follow_redirects=True,
            )
        self.assertIn('Fiche h-0088 a été retiré(e) de la liste rouge',
                      retrait.get_data(as_text=True))
        conn = database.get_db()
        try:
            restant = conn.execute('SELECT * FROM liste_rouge').fetchall()
        finally:
            conn.close()
        self.assertEqual(len(restant), 1)
        self.assertEqual(restant[0]['personne_id'], pid)
        self.assertIsNone(restant[0]['annuaire_id'] or None)

    # ── PT-5 : champs et catégories de personne retirés ───────

    def test_champs_materiel_seuls_et_personnes_conservees(self):
        conn = database.get_db()
        try:
            hist = conn.execute(
                "INSERT INTO champs_personnalises "
                "(entite, nom_champ, label, type_champ, options, obligatoire, ordre) "
                "VALUES ('personne', 'hist', 'Champ hist', 'texte', '', 0, 1)"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        # Ajout d'un champ personne refusé, ajout matériel accepté.
        self.admin.post(
            '/admin/champs-personnalises/ajouter',
            data={'entite': 'personne', 'label': 'Nouveau champ personne'},
        )
        self.admin.post(
            '/admin/champs-personnalises/ajouter',
            data={'entite': 'materiel', 'label': 'Système'},
        )
        # Modification/suppression d'un champ personne refusées.
        self.admin.post(
            f'/admin/champs-personnalises/modifier/{hist}',
            data={'label': 'Modifié', 'type_champ': 'texte'},
        )
        self.admin.post(f'/admin/champs-personnalises/supprimer/{hist}')
        conn = database.get_db()
        try:
            personne = conn.execute(
                "SELECT label FROM champs_personnalises WHERE entite = 'personne'"
            ).fetchall()
            materiel = conn.execute(
                "SELECT label FROM champs_personnalises WHERE entite = 'materiel'"
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual([r['label'] for r in personne], ['Champ hist'])
        self.assertEqual([r['label'] for r in materiel], ['Système'])

        page = self.admin.get('/admin/champs-personnalises')
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('Champs matériel', html)
        self.assertIn("Annuaire FabHome", html)
        self.assertNotIn('Fiches Personnes', html)
        self.assertNotIn('Champs &amp; Fiches', html)
        self.assertNotIn('Champs & Fiches', html)

    def test_categories_personnes_et_liens_retires(self):
        conn = database.get_db()
        try:
            avant = conn.execute('SELECT COUNT(*) FROM categories_personnes').fetchone()[0]
        finally:
            conn.close()
        reponse = self.admin.get('/categories-personnes')
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/personnes', reponse.headers['Location'])
        self.admin.post('/categories-personnes', data={'libelle': 'Catégorie test'})
        conn = database.get_db()
        try:
            apres = conn.execute('SELECT COUNT(*) FROM categories_personnes').fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(avant, apres)

        for url in ('/personnes', '/admin/reglages'):
            html = self.admin.get(url).get_data(as_text=True)
            self.assertNotIn('Catégories personnes', html)
            self.assertNotIn('Champs & Fiches', html)
            self.assertNotIn('Champs &amp; Fiches', html)
            self.assertNotIn('value="cat_personnes"', html)
            self.assertNotIn('value="champs_personnes"', html)
            self.assertNotIn('Champs personnalisés personnes', html)

    def test_comptoir_personnes_json_intact(self):
        chemin = os.path.join(database.DATA_DIR, 'comptoir_personnes.json')
        with open(chemin, 'w', encoding='utf-8') as handle:
            handle.write('{"personnes": ["Poste 1"]}')
        self.admin.post('/categories-personnes', data={'libelle': 'Test'})
        self.admin.get('/admin/champs-personnalises')
        self.admin.get('/admin/liste-rouge')
        with open(chemin, encoding='utf-8') as handle:
            self.assertEqual(handle.read(), '{"personnes": ["Poste 1"]}')


class MigrationListeRougeTests(unittest.TestCase):
    def test_migration_ancienne_table_et_backfill(self):
        tmpdir = tempfile.mkdtemp(prefix='pretgo-migration-lr-')
        orig_db = database.DATABASE_PATH
        orig_data = database.DATA_DIR
        try:
            database.DATA_DIR = tmpdir
            database.DATABASE_PATH = os.path.join(tmpdir, 'test.db')
            database.init_db()
            conn = sqlite3.connect(database.DATABASE_PATH)
            conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, annuaire_id) "
                "VALUES ('Durand', 'Alice', 'eleve', 'h-0055')"
            )
            pid = conn.execute("SELECT id FROM personnes").fetchone()[0]
            conn.commit()
            conn.execute("DROP TABLE liste_rouge")
            conn.execute(
                """CREATE TABLE liste_rouge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    personne_id INTEGER NOT NULL UNIQUE,
                    raison TEXT NOT NULL,
                    ajoute_le DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    ajoute_par TEXT NOT NULL DEFAULT 'admin',
                    ajoute_par_identifiant TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (personne_id) REFERENCES personnes(id) ON DELETE CASCADE
                )"""
            )
            conn.execute(
                "INSERT INTO liste_rouge (personne_id, raison, ajoute_par_identifiant) "
                "VALUES (?, 'Avant PT-2', 'sub-1')",
                (pid,),
            )
            conn.commit()
            conn.close()

            database.init_db()
            conn = sqlite3.connect(database.DATABASE_PATH)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            colonnes = {
                r['name']: r for r in conn.execute("PRAGMA table_info(liste_rouge)")
            }
            self.assertIn('annuaire_id', colonnes)
            self.assertEqual(colonnes['personne_id']['notnull'], 0)
            ligne = conn.execute("SELECT * FROM liste_rouge").fetchone()
            self.assertEqual(ligne['raison'], 'Avant PT-2')
            self.assertEqual(ligne['annuaire_id'], 'h-0055')
            self.assertEqual(ligne['ajoute_par_identifiant'], 'sub-1')
            conn.execute(
                "INSERT INTO liste_rouge (annuaire_id, raison) "
                "VALUES ('h-0066', 'Fiche sans miroir')"
            )
            conn.commit()
            conn.execute("DELETE FROM personnes WHERE id = ?", (pid,))
            conn.commit()
            restant = conn.execute("SELECT annuaire_id FROM liste_rouge").fetchall()
            self.assertEqual([r['annuaire_id'] for r in restant], ['h-0066'])
            conn.close()
        finally:
            database.DATABASE_PATH = orig_db
            database.DATA_DIR = orig_data
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
