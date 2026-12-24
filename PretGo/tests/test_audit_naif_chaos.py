"""Tests des correctifs de l'audit naif/chaos PretGo."""

import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import annuaire_personnes  # noqa: E402
import database  # noqa: E402


class AuditNaifChaosPretGoTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-audit-chaos-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()
        annuaire_personnes.reinitialiser_cache()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-audit-chaos')
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        conn = database.get_db()
        try:
            cls.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, actif) "
                "VALUES ('Durand', 'Alice', 'enseignant', 1)"
            ).lastrowid
            cls.materiel_id = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, marque, etat, actif) "
                "VALUES ('AUD-01', 'PC portable', 'Dell', 'disponible', 1)"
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
        annuaire_personnes.reinitialiser_cache()
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM soumissions_idempotence')
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute("UPDATE inventaire SET etat = 'disponible'")
            conn.commit()
        finally:
            conn.close()

    def _compter_prets(self):
        conn = database.get_db()
        try:
            return conn.execute('SELECT COUNT(*) FROM prets').fetchone()[0]
        finally:
            conn.close()

    def _dernier_pret(self):
        conn = database.get_db()
        try:
            return conn.execute('SELECT * FROM prets ORDER BY id DESC LIMIT 1').fetchone()
        finally:
            conn.close()

    def _donnees_pret(self, **extra):
        donnees = {
            'personne_id': str(self.personne_id),
            'linked_items_description[]': '',
            'linked_items_materiel_id[]': '',
            'free_text_items[]': 'Cable HDMI',
            'duree_type': 'jours',
            'duree_jours': '7',
        }
        donnees.update(extra)
        return donnees

    # ── Autocompletion : index O(n) et equivalence ─────────────
    def _reference_choix(self, fiches, locaux):
        resultat = []
        for fiche in fiches:
            fiche_id = str(fiche.get('id') or '').strip()
            if not fiche_id:
                continue
            base = {
                'fiche_id': fiche_id,
                'nom': annuaire_personnes._libelle(fiche.get('nom'), fiche.get('prenom')),
                'nom_famille': str(fiche.get('nom') or '').strip(),
                'prenom': str(fiche.get('prenom') or '').strip(),
                'classe': str(fiche.get('classe') or '').strip(),
                'type_code': str(fiche.get('type_code') or '').strip(),
                'type_libelle': str(fiche.get('type_libelle') or '').strip(),
                'profil_code': str(fiche.get('profil_code') or '').strip(),
            }
            local = annuaire_personnes._local_pour_fiche(base, locaux)
            resultat.append(
                annuaire_personnes._presentation(base, local=local, source='annuaire')
            )
        return resultat

    def test_index_autocompletion_equivaut_au_comportement_existant(self):
        fiches = [
            {'id': 'h-1', 'nom': 'Durand', 'prenom': 'Alice', 'type_code': 'enseignant',
             'type_libelle': 'Enseignant', 'profil_code': 'enseignant', 'classe': ''},
            {'id': 'h-2', 'nom': 'Martin', 'prenom': 'Paul', 'type_code': 'eleve',
             'type_libelle': 'Élève', 'profil_code': 'lecteur', 'classe': '6e A'},
            {'id': 'h-3', 'nom': 'SansLien', 'prenom': 'Zoé', 'type_code': 'eleve',
             'type_libelle': 'Élève', 'profil_code': 'lecteur', 'classe': '5e B'},
            {'id': 'h-4', 'nom': 'Doublon', 'prenom': 'Identique', 'type_code': 'eleve',
             'type_libelle': 'Élève', 'profil_code': 'lecteur', 'classe': ''},
        ]
        locaux = [
            {'id': 1, 'nom': 'Durand', 'prenom': 'Alice', 'categorie': 'enseignant',
             'classe': '', 'actif': True, 'annuaire_id': 'h-1',
             'annuaire_nom': 'Alice Durand', 'liste_rouge': True},
            {'id': 2, 'nom': 'Autre', 'prenom': 'Nom', 'categorie': 'eleve',
             'classe': '', 'actif': True, 'annuaire_id': '', 'annuaire_nom': '',
             'liste_rouge': False},
            {'id': 3, 'nom': 'Martin', 'prenom': 'Paul', 'categorie': 'eleve',
             'classe': '6e A', 'actif': True, 'annuaire_id': '',
             'annuaire_nom': '', 'liste_rouge': False},
            {'id': 4, 'nom': 'Doublon', 'prenom': 'Identique', 'categorie': 'eleve',
             'classe': '', 'actif': True, 'annuaire_id': '',
             'annuaire_nom': '', 'liste_rouge': False},
            {'id': 5, 'nom': 'Doublon', 'prenom': 'Identique', 'categorie': 'eleve',
             'classe': '', 'actif': True, 'annuaire_id': '',
             'annuaire_nom': '', 'liste_rouge': False},
        ]
        self.assertEqual(
            annuaire_personnes._choix_depuis_fiches(fiches, locaux),
            self._reference_choix(fiches, locaux),
        )

    def test_index_autocompletion_2955_fiches_3781_locaux_borne(self):
        fiches = [
            {'id': f'h-{i:05d}', 'nom': f'NomFamille{i:04d}',
             'prenom': f'Prenom{i:04d}', 'classe': '6e A',
             'type_code': 'eleve', 'type_libelle': 'Élève',
             'profil_code': 'lecteur'}
            for i in range(1, 2956)
        ]
        locaux = [
            {'id': i, 'nom': f'NomFamille{i:04d}', 'prenom': f'Prenom{i:04d}',
             'categorie': 'eleve', 'classe': '6e A', 'actif': True,
             'annuaire_id': '', 'annuaire_nom': '', 'liste_rouge': False}
            for i in range(1, 3782)
        ]
        debut = time.perf_counter()
        entrees = annuaire_personnes._choix_depuis_fiches(fiches, locaux)
        duree = time.perf_counter() - debut
        self.assertEqual(len(entrees), 2955)
        # Avant indexation, ce cas mettait plusieurs secondes (O(n^2)).
        self.assertLess(duree, 1.5, f'indexation trop lente : {duree:.3f}s')

    # ── Lien public FabHome ────────────────────────────────────
    def test_url_ajout_fiche_ne_jamais_host_docker_internal(self):
        env = {
            'FABHOME_URL': 'http://host.docker.internal:3101',
            'FABHOME_PORT': '3101',
            'FABSUITE_LOCAL_IP': '192.168.1.65',
        }
        self.assertEqual(
            annuaire_personnes.url_ajout_fiche(env=env),
            'http://192.168.1.65:3101/annuaire/ajouter',
        )
        self.assertEqual(
            annuaire_personnes.url_ajout_fiche(
                env={'FABHOME_URL': 'http://host.docker.internal:3101'}
            ),
            '',
        )
        self.assertEqual(
            annuaire_personnes.url_ajout_fiche(
                env={'FABHOME_URL': 'http://fabhome.exemple:3101/'}
            ),
            'http://fabhome.exemple:3101/annuaire/ajouter',
        )

    def test_page_nouveau_pret_n_expose_pas_host_docker_internal(self):
        env = {
            'FABHOME_URL': 'http://host.docker.internal:3101',
            'FABHOME_PORT': '3101',
            'FABSUITE_LOCAL_IP': '192.168.1.65',
        }
        with mock.patch.dict(os.environ, env):
            page = self.client.get('/nouveau-pret')
        self.assertEqual(page.status_code, 200)
        texte = page.get_data(as_text=True)
        self.assertIn('http://192.168.1.65:3101/annuaire/ajouter', texte)
        self.assertNotIn('host.docker.internal', texte)
        self.assertIn('name="jeton_soumission"', texte)

    # ── Double soumission d'un pret ────────────────────────────
    def test_double_soumission_avec_jeton_cree_un_seul_pret(self):
        page = self.client.get('/nouveau-pret').get_data(as_text=True)
        jeton = re.search(
            r'name="jeton_soumission" value="([^"]+)"', page
        ).group(1)
        donnees = self._donnees_pret(jeton_soumission=jeton)

        premier = self.client.post('/nouveau-pret', data=donnees)
        second = self.client.post('/nouveau-pret', data=donnees, follow_redirects=True)

        self.assertEqual(premier.status_code, 302)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self._compter_prets(), 1)
        texte = second.get_data(as_text=True)
        self.assertIn('déjà été enregistré', texte)
        self.assertIn('aucun doublon', texte)
        self.assertIn('Cable HDMI', texte)

    def test_double_soumission_sans_jeton_evite_un_doublon_recent(self):
        donnees = self._donnees_pret()
        premier = self.client.post('/nouveau-pret', data=donnees)
        second = self.client.post('/nouveau-pret', data=donnees, follow_redirects=True)

        self.assertEqual(premier.status_code, 302)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self._compter_prets(), 1)
        self.assertIn('doublon', second.get_data(as_text=True))

    # ── Dates invalides ────────────────────────────────────────
    def test_date_retour_au_passe_ou_invalide_refusee(self):
        passe = self._donnees_pret(
            duree_type='date_precise', date_retour_prevue='2020-01-01'
        )
        reponse = self.client.post('/nouveau-pret', data=passe)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('ne peut pas être dans le passé', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

        invalide = self._donnees_pret(
            duree_type='date_precise', date_retour_prevue='pas-une-date'
        )
        reponse = self.client.post('/nouveau-pret', data=invalide)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('Date de retour invalide', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

        demain = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
        valide = self._donnees_pret(
            duree_type='date_precise', date_retour_prevue=demain
        )
        reponse = self.client.post('/nouveau-pret', data=valide)
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(self._dernier_pret()['date_retour_prevue'], demain)

    def test_emprunteur_ou_materiel_invalide_sans_500(self):
        reponse = self.client.post(
            '/nouveau-pret',
            data=self._donnees_pret(personne_id='999999'),
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('Emprunteur introuvable ou invalide', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), 0)

        reponse = self.client.post(
            '/nouveau-pret',
            data=self._donnees_pret(
                **{
                    'linked_items_description[]': 'Objet inconnu',
                    'linked_items_materiel_id[]': '999999',
                    'free_text_items[]': '',
                }
            ),
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn(
            'un emprunteur ou un objet est introuvable',
            reponse.get_data(as_text=True),
        )
        self.assertEqual(self._compter_prets(), 0)

    # ── Retours : inexistant et double retour ──────────────────
    def _inserer_pret_actif(self):
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree, retour_confirme) "
                "VALUES (?, 'PC portable (AUD-01)', datetime('now'), 7, 'jours', 0)",
                (self.personne_id,),
            ).lastrowid
            conn.execute(
                'INSERT INTO pret_materiels (pret_id, materiel_id, description) '
                "VALUES (?, ?, 'PC portable (AUD-01)')",
                (pret_id, self.materiel_id),
            )
            conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (self.materiel_id,))
            conn.commit()
            return pret_id
        finally:
            conn.close()

    def test_retour_inexistant_ne_renvoie_pas_un_faux_succes(self):
        reponse = self.client.post('/retour/999999', data={}, follow_redirects=True)
        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('Prêt non trouvé', texte)
        self.assertNotIn('Retour confirmé avec succès', texte)

    def test_double_retour_refuse_sans_ecraser_date_ni_signature(self):
        pret_id = self._inserer_pret_actif()
        premier = self.client.post(
            f'/retour/{pret_id}', data={'signature': 'Alice Durand'},
            follow_redirects=True,
        )
        self.assertEqual(premier.status_code, 200)
        self.assertIn('Retour confirmé avec succès', premier.get_data(as_text=True))
        conn = database.get_db()
        try:
            avant = conn.execute(
                'SELECT date_retour, signature_retour FROM prets WHERE id = ?', (pret_id,)
            ).fetchone()
        finally:
            conn.close()

        second = self.client.post(
            f'/retour/{pret_id}', data={'signature': 'Signature differente'},
            follow_redirects=True,
        )
        self.assertEqual(second.status_code, 200)
        self.assertIn('déjà rendu', second.get_data(as_text=True))
        self.assertNotIn('Retour confirmé avec succès', second.get_data(as_text=True))
        conn = database.get_db()
        try:
            apres = conn.execute(
                'SELECT date_retour, signature_retour FROM prets WHERE id = ?', (pret_id,)
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(apres['date_retour'], avant['date_retour'])
        self.assertEqual(apres['signature_retour'], 'Alice Durand')

    # ── JSON malforme et migration ─────────────────────────────
    def test_json_malforme_admin_renvoie_400_json_francais(self):
        admin = self.app.test_client()
        with admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['must_change_password'] = False
            session['admin_role'] = 'admin'
            session['admin_username'] = 'Admin'
        reponse = admin.post(
            '/admin/champs-personnalises/ordre',
            data='{bad',
            content_type='application/json',
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn('application/json', reponse.content_type)
        payload = reponse.get_json()
        self.assertTrue(payload and payload.get('error'))
        self.assertNotIn('Internal Server Error', reponse.get_data(as_text=True))
        self.assertIn('Données manquantes', payload['error'])

        reponse_image = admin.post(
            '/api/supprimer-image-materiel',
            data='{bad',
            content_type='application/json',
        )
        self.assertEqual(reponse_image.status_code, 400)
        self.assertIn('Fichier invalide', reponse_image.get_json()['error'])

    def test_migration_table_idempotence_sans_perte(self):
        conn = database.get_db()
        try:
            self.assertIsNotNone(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name='soumissions_idempotence'"
                ).fetchone()
            )
            conn.execute('DROP TABLE soumissions_idempotence')
            conn.commit()
        finally:
            conn.close()
        database.init_db()
        conn = database.get_db()
        try:
            self.assertIsNotNone(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name='soumissions_idempotence'"
                ).fetchone()
            )
            self.assertIsNotNone(
                conn.execute('SELECT 1 FROM personnes WHERE id = ?', (self.personne_id,)).fetchone()
            )
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
