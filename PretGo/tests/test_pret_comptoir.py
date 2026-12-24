"""Tests des postes de comptoir dans PretGo.

Un poste déclaré ne modifie ni ne prolonge un prêt : ces actions restent
réservées à l'administrateur. Le retour reste ouvert et sa trace garde la clé
stable (nom normalisé) et le nom tapé, tous les deux figés.
"""

import datetime
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
for _chemin in (_APP_DIR, _ROOT):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

os.environ['TESTING'] = '1'

import annuaire_personnes  # noqa: E402
import comptoir_admin  # noqa: E402
import comptoir_personnes  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import database  # noqa: E402
from fabsuite_core import poste as poste_module  # noqa: E402


class PretComptoirTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-comptoir-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()
        annuaire_personnes.reinitialiser_cache()
        cls.humains = [
            {
                'id': 'h-9001', 'nom': 'Dupont', 'prenom': 'Élodie',
                'type_code': 'personnel', 'type_libelle': 'Personnel',
                'profil_code': 'administrateur', 'classe': '',
                'statut': 'actif',
            },
        ]
        corr.ecrire_snapshot(
            corr.chemin_snapshot(database.DATA_DIR),
            corr.normaliser_fiches(cls.humains)[0],
            source='test',
        )

        cls.comptoir = os.path.join(cls._tmpdir, 'comptoir')

        import app as app_module
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY='test-comptoir')
        # Le poste lit le registre dans ce dossier, pas dans /tmp/comptoir.
        cls.app.config[poste_module.ENV_COMPTOIR] = cls.comptoir
        cls.client = cls.app.test_client()

        conn = database.get_db()
        try:
            cls.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie) "
                "VALUES ('Petit', 'Lina', 'lina.petit@example.org', 'eleve')"
            ).lastrowid
            cls.materiel_id = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, etat, actif) "
                "VALUES ('CPT-A', 'Informatique', 'disponible', 1)"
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
        os.makedirs(self.comptoir, exist_ok=True)
        try:
            os.remove(os.path.join(self.comptoir, poste_module.FICHIER_REGISTRE))
        except OSError:
            pass
        poste_module._CACHE.clear()
        self.poste = comptoir_admin.ajouter(self.comptoir, 'Comptoir prêts')

        with self.app.app_context():
            noms_cookies = (
                poste_module.nom_cookie_poste(),
                poste_module.nom_cookie_personne(),
            )
        for nom in noms_cookies:
            self.client.delete_cookie(nom)
        with self.client.session_transaction() as session:
            session.clear()

        annuaire_personnes.reinitialiser_cache()
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM poste_personnes_recentes')
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute("UPDATE inventaire SET etat = 'disponible'")
            conn.commit()
        finally:
            conn.close()

    # ── Helpers ──────────────────────────────────────────────

    def _activer(self):
        return self.client.get(
            poste_module.CHEMIN_ACTIVATION,
            query_string={'poste': self.poste['id'], 'code': self.poste['secret']},
        )

    def _declarer(self, fiche_id='h-9001'):
        return self.client.post(
            '/comptoir/je-suis', data={'fiche_id': fiche_id, 'next': '/'}
        )

    def _inserer_pret(self, jours=7):
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree, retour_confirme) "
                "VALUES (?, ?, ?, ?, 'jours', 0)",
                (
                    self.personne_id,
                    'Informatique (CPT-A)',
                    datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    jours,
                ),
            ).lastrowid
            conn.execute(
                'INSERT INTO pret_materiels (pret_id, materiel_id, description) '
                'VALUES (?, ?, ?)',
                (pret_id, self.materiel_id, 'Informatique (CPT-A)'),
            )
            conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (self.materiel_id,))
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

    def _modifier(self, pret_id, jours='7'):
        return self.client.post(
            f'/pret/modifier/{pret_id}',
            data={
                'personne_id': str(self.personne_id),
                'linked_items_description[]': 'Informatique (CPT-A)',
                'linked_items_materiel_id[]': str(self.materiel_id),
                'duree_type': 'jours',
                'duree_jours': jours,
            },
        )

    # ── Révocation ───────────────────────────────────────────

    def test_un_poste_declare_ne_modifie_pas_un_pret(self):
        """Même déclaré, un poste ne touche pas à la modification d'un prêt."""
        self._activer()
        self._declarer()
        pret_id = self._inserer_pret(jours=7)

        reponse = self._modifier(pret_id, jours='9')
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/admin/login', reponse.headers['Location'])
        self.assertEqual(self._pret(pret_id)['duree_pret_jours'], 7)

        comptoir_admin.revoquer(self.comptoir, self.poste['id'])
        reponse = self._modifier(pret_id, jours='30')
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/admin/login', reponse.headers['Location'])
        self.assertEqual(self._pret(pret_id)['duree_pret_jours'], 7)

    def test_creation_trace_le_poste_et_la_personne_declaree(self):
        self._activer()
        self._declarer()
        reponse = self.client.post(
            '/nouveau-pret',
            data={
                'personne_id': str(self.personne_id),
                'linked_items_description[]': 'Informatique (CPT-A)',
                'linked_items_materiel_id[]': str(self.materiel_id),
                'duree_type': 'jours',
                'duree_jours': '7',
            },
        )
        self.assertIn(reponse.status_code, (200, 302), reponse.get_data(as_text=True))
        conn = database.get_db()
        try:
            pret = conn.execute(
                'SELECT * FROM prets ORDER BY id DESC LIMIT 1'
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(pret)
        self.assertEqual(pret['modifie_par_cle'], 'fiche:h-9001')
        self.assertEqual(pret['modifie_par_nom'], 'Élodie Dupont')
        self.assertEqual(pret['modifie_sur_poste_id'], self.poste['id'])
        self.assertEqual(pret['modifie_sur_poste_nom'], 'Comptoir prêts')

    def test_retour_trace_cle_nom_et_poste(self):
        self._activer()
        self._declarer()
        pret_id = self._inserer_pret()

        reponse = self.client.post(f'/retour/{pret_id}', data={})
        self.assertEqual(reponse.status_code, 302)
        pret = self._pret(pret_id)
        self.assertEqual(pret['retour_confirme'], 1)
        self.assertEqual(pret['modifie_par_cle'], 'fiche:h-9001')
        self.assertEqual(pret['modifie_par_nom'], 'Élodie Dupont')
        self.assertEqual(pret['modifie_sur_poste_id'], self.poste['id'])
        self.assertEqual(pret['modifie_sur_poste_nom'], 'Comptoir prêts')

    def test_suppression_refusee_sur_un_poste(self):
        self._activer()
        pret_id = self._inserer_pret()
        reponse = self.client.post(f'/pret/supprimer/{pret_id}')
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/admin/login', reponse.headers['Location'])
        self.assertIsNotNone(self._pret(pret_id))

    # ── Modification et prolongation : administrateur seulement ──

    def _login_admin(self):
        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['must_change_password'] = False

    def test_un_admin_modifie_un_pret(self):
        self._login_admin()
        pret_id = self._inserer_pret(jours=7)

        self.assertEqual(self._modifier(pret_id, jours='10').status_code, 302)
        self.assertEqual(self._pret(pret_id)['duree_pret_jours'], 10)

    def test_un_admin_prolonge_un_pret(self):
        self._login_admin()
        pret_id = self._inserer_pret(jours=7)

        reponse = self.client.post(
            f'/pret/{pret_id}/prolonger',
            data={'prolongation_type': 'jours', 'prolongation_jours': '21'},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertNotIn('/admin/login', reponse.headers['Location'])
        self.assertIsNotNone(self._pret(pret_id)['date_retour_prevue'])

    def test_la_cle_reste_apres_nouveau_choix_de_la_meme_fiche(self):
        self._activer()
        self._declarer()
        premier = self._inserer_pret(jours=7)
        self.client.post(f'/retour/{premier}', data={})

        # Même fiche de l'Annuaire : même clé stable, nom figé identique.
        self._declarer()
        second = self._inserer_pret(jours=5)
        self.client.post(f'/retour/{second}', data={})

        self.assertEqual(self._pret(premier)['modifie_par_cle'], 'fiche:h-9001')
        self.assertEqual(self._pret(second)['modifie_par_cle'], 'fiche:h-9001')
        self.assertEqual(self._pret(premier)['modifie_par_nom'], 'Élodie Dupont')
        self.assertEqual(self._pret(second)['modifie_par_nom'], 'Élodie Dupont')

    # ── Jamais de session admin ──────────────────────────────

    def test_le_poste_n_ouvre_pas_de_session_admin(self):
        self._activer()
        self._declarer()
        pret_id = self._inserer_pret()

        reponse = self._modifier(pret_id, jours='9')
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/admin/login', reponse.headers['Location'])
        with self.client.session_transaction() as session:
            self.assertNotIn('admin_logged_in', session)
        self.assertEqual(self.client.get('/admin').status_code, 302)


class FichierNomsLibresNeutraliseTests(unittest.TestCase):
    """Le fichier local de noms libres reste en place, jamais lu ni modifié."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig = database.DATA_DIR
        database.DATA_DIR = self._tmp.name
        self.addCleanup(setattr, database, 'DATA_DIR', self._orig)
        self.fichier = os.path.join(self._tmp.name, comptoir_personnes.FICHIER)

    def test_fichier_existant_non_lu_et_inchange(self):
        contenu = '[{"cle": "elodie dupont", "nom": "Élodie Dupont"}]\n'
        with open(self.fichier, 'w', encoding='utf-8') as fichier:
            fichier.write(contenu)
        self.assertEqual(comptoir_personnes.lister(), [])
        comptoir_personnes.enregistrer('Alice')
        self.assertEqual(comptoir_personnes.lister(), [])
        with open(self.fichier, encoding='utf-8') as fichier:
            self.assertEqual(fichier.read(), contenu)

    def test_enregistrer_ne_cree_plus_de_fichier(self):
        comptoir_personnes.enregistrer('Alice')
        self.assertEqual(comptoir_personnes.lister(), [])
        self.assertFalse(os.path.exists(self.fichier))


if __name__ == '__main__':
    unittest.main()
