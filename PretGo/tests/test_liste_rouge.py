"""Liste rouge : signalement, confirmation admin et continuité à la rentrée."""
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import database  # noqa: E402


class ListeRougeTests(unittest.TestCase):
    ADMIN_PASSWORD = 'PretGo-Test-Admin-2026!'

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-liste-rouge-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-liste-rouge')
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
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute('DELETE FROM liste_rouge')
            conn.execute('DELETE FROM liste_rouge_tentatives')
            conn.execute('DELETE FROM personnes')
            self.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, classe, actif, annuaire_id) "
                "VALUES ('DUPONT', 'Alice', 'eleve', '6A', 1, 'h-9001')"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        self.client = self.app.test_client()
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['must_change_password'] = False

    # ── helpers ─────────────────────────────────────────────

    def _ajouter(self, raison='Matériel non restitué', personne_id=None):
        pid = personne_id or self.personne_id
        fiche = {
            'personne_id': pid,
            'annuaire_id': 'h-9001',
            'nom': 'DUPONT Alice',
        }
        with mock.patch(
            'routes.liste_rouge.annuaire.fiche_liste_rouge', return_value=fiche
        ):
            return self.admin.post(
                '/admin/liste-rouge/ajouter',
                data={'personne_id': str(pid), 'raison': raison},
                follow_redirects=True,
            )

    def _entree(self):
        conn = database.get_db()
        try:
            return conn.execute(
                'SELECT * FROM liste_rouge WHERE personne_id = ?',
                (self.personne_id,),
            ).fetchone()
        finally:
            conn.close()

    def _personne(self, personne_id=None):
        conn = database.get_db()
        try:
            return conn.execute(
                'SELECT * FROM personnes WHERE id = ?',
                (personne_id or self.personne_id,),
            ).fetchone()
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
            return conn.execute(
                'SELECT * FROM prets ORDER BY id DESC LIMIT 1'
            ).fetchone()
        finally:
            conn.close()

    def _cle_ip(self, ip='127.0.0.1'):
        from routes import prets as prets_module

        with self.app.app_context():
            return prets_module._ip_key(ip)

    def _creer_pret(self, mot_de_passe=None):
        donnees = {
            'personne_id': str(self.personne_id),
            'linked_items_description[]': '',
            'linked_items_materiel_id[]': '',
            'free_text_items[]': 'Câble HDMI',
            'duree_type': 'jours',
            'duree_jours': '7',
        }
        if mot_de_passe is not None:
            donnees['admin_password'] = mot_de_passe
        return self.client.post('/nouveau-pret', data=donnees)

    def _maj_personne(self, **champs):
        conn = database.get_db()
        try:
            sets = ', '.join(f'{cle} = ?' for cle in champs)
            conn.execute(
                f'UPDATE personnes SET {sets} WHERE id = ?',
                (*champs.values(), self.personne_id),
            )
            conn.commit()
        finally:
            conn.close()

    # ── gestion admin ───────────────────────────────────────

    def test_page_admin_protegee(self):
        reponse = self.client.get('/admin/liste-rouge')
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('/admin/login', reponse.headers['Location'])

    def test_page_admin_ne_contient_plus_le_lien_mort(self):
        with mock.patch.dict(
            os.environ, {'FABHOME_URL': 'http://fabhome.exemple:3101'}
        ):
            page = self.admin.get('/admin/liste-rouge')
        self.assertEqual(page.status_code, 200)
        texte = page.get_data(as_text=True)
        self.assertNotIn('/personnes/ajouter', texte)
        self.assertIn('http://fabhome.exemple:3101/annuaire/ajouter', texte)
        self.assertIn('Ajouter une fiche dans', texte)

    def test_page_admin_sans_adresse_fabhome_garde_un_message_clair(self):
        with mock.patch.dict(os.environ, {'FABHOME_URL': ''}):
            page = self.admin.get('/admin/liste-rouge')
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('/personnes/ajouter', texte)
        self.assertIn('Aucune fiche existante.', texte)

    def test_ajout_affiche_nom_et_motif(self):
        reponse = self._ajouter('Dégradation constatée')
        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('DUPONT Alice', texte)
        self.assertIn('Dégradation constatée', texte)

        entree = self._entree()
        self.assertIsNotNone(entree)
        self.assertEqual(entree['raison'], 'Dégradation constatée')

    def test_motif_obligatoire(self):
        reponse = self._ajouter('   ')
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('motif du signalement est obligatoire', reponse.get_data(as_text=True))
        self.assertIsNone(self._entree())

    def test_ajout_remplace_le_motif_existant(self):
        self._ajouter('Premier motif')
        self._ajouter('Motif corrigé')

        entree = self._entree()
        self.assertEqual(entree['raison'], 'Motif corrigé')

        conn = database.get_db()
        try:
            total = conn.execute('SELECT COUNT(*) FROM liste_rouge').fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(total, 1)

    def test_retrait(self):
        self._ajouter()
        entree = self._entree()
        reponse = self.admin.post(
            f"/admin/liste-rouge/retirer/{entree['id']}", follow_redirects=True
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIsNone(self._entree())
        self.assertIn('retiré(e) de la liste rouge', reponse.get_data(as_text=True))

    # ── confirmation au prêt ────────────────────────────────

    def test_pret_liste_rouge_sans_mot_de_passe_refuse(self):
        self._ajouter()
        avant = self._compter_prets()
        reponse = self._creer_pret()

        self.assertEqual(reponse.status_code, 200)
        self.assertIn('Emprunteur sur liste rouge', reponse.get_data(as_text=True))
        self.assertEqual(self._compter_prets(), avant)

    def test_pret_liste_rouge_mauvais_mot_de_passe_refuse(self):
        self._ajouter()
        avant = self._compter_prets()
        reponse = self._creer_pret('mauvais-mot-de-passe')

        self.assertEqual(reponse.status_code, 200)
        self.assertIn(
            'Mot de passe administrateur incorrect',
            reponse.get_data(as_text=True),
        )
        self.assertEqual(self._compter_prets(), avant)

    def test_pret_liste_rouge_confirme_avec_le_bon_mot_de_passe(self):
        self._ajouter('Dégradation constatée')
        reponse = self._creer_pret(self.ADMIN_PASSWORD)

        self.assertEqual(reponse.status_code, 302)
        pret = self._dernier_pret()
        self.assertIsNotNone(pret)
        self.assertEqual(pret['liste_rouge_override'], 1)
        self.assertEqual(pret['liste_rouge_raison'], 'Dégradation constatée')

        detail = self.client.get(f"/pret/{pret['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(
            'Prêt confirmé par mot de passe administrateur',
            detail.get_data(as_text=True),
        )

    def test_trop_de_tentatives_bloque_meme_le_bon_mot_de_passe(self):
        self._ajouter()
        for _ in range(5):
            self._creer_pret('mauvais-mot-de-passe')

        avant = self._compter_prets()
        reponse = self._creer_pret(self.ADMIN_PASSWORD)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn(
            'Trop de tentatives de confirmation',
            reponse.get_data(as_text=True),
        )
        self.assertEqual(self._compter_prets(), avant)

    def test_limite_persiste_apres_reouverture_de_la_base(self):
        """Un redémarrage ne remet pas le compteur à zéro."""
        self._ajouter()
        for _ in range(5):
            self._creer_pret('mauvais-mot-de-passe')

        conn = database.get_db()
        try:
            total = conn.execute(
                'SELECT COUNT(*) FROM liste_rouge_tentatives'
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(total, 5)

        # Simule le redémarrage : la base est rouverte et réinitialisée de
        # façon idempotente, sans vider la table des tentatives.
        database.init_db()
        avant = self._compter_prets()
        reponse = self._creer_pret(self.ADMIN_PASSWORD)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn(
            'Trop de tentatives de confirmation',
            reponse.get_data(as_text=True),
        )
        self.assertEqual(self._compter_prets(), avant)

    def test_echecs_expires_ne_bloquent_plus(self):
        self._ajouter()
        conn = database.get_db()
        try:
            conn.executemany(
                'INSERT INTO liste_rouge_tentatives (ip, echec_at) '
                'VALUES (?, ?)',
                [(self._cle_ip(), time.time() - 120) for _ in range(5)],
            )
            conn.commit()
        finally:
            conn.close()

        reponse = self._creer_pret(self.ADMIN_PASSWORD)
        self.assertEqual(reponse.status_code, 302)
        self.assertIsNotNone(self._dernier_pret())

    def test_bon_mot_de_passe_efface_les_echecs(self):
        self._ajouter()
        for _ in range(4):
            self._creer_pret('mauvais-mot-de-passe')

        reponse = self._creer_pret(self.ADMIN_PASSWORD)
        self.assertEqual(reponse.status_code, 302)
        conn = database.get_db()
        try:
            total = conn.execute(
                'SELECT COUNT(*) FROM liste_rouge_tentatives'
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(total, 0)

    def test_ip_stockee_sous_forme_empreinte(self):
        self._ajouter()
        self._creer_pret('mauvais-mot-de-passe')

        conn = database.get_db()
        try:
            ip_stockee = conn.execute(
                'SELECT ip FROM liste_rouge_tentatives'
            ).fetchone()[0]
        finally:
            conn.close()

        self.assertNotEqual(ip_stockee, '127.0.0.1')
        self.assertRegex(ip_stockee, r'^[0-9a-f]{64}$')

    def test_echecs_expires_purges_pour_toutes_les_ips(self):
        self._ajouter()
        conn = database.get_db()
        try:
            conn.execute(
                'INSERT INTO liste_rouge_tentatives (ip, echec_at) '
                'VALUES (?, ?)',
                ('empreinte-expiree', time.time() - 120),
            )
            conn.commit()
        finally:
            conn.close()

        self._creer_pret('mauvais-mot-de-passe')

        conn = database.get_db()
        try:
            total = conn.execute(
                'SELECT COUNT(*) FROM liste_rouge_tentatives'
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(total, 1)

    def test_pret_sans_signalement_non_impacte(self):
        reponse = self._creer_pret()
        self.assertEqual(reponse.status_code, 302)
        pret = self._dernier_pret()
        self.assertIsNotNone(pret)
        self.assertEqual(pret['liste_rouge_override'], 0)

    def test_api_personnes_expose_le_signalement(self):
        reponse = self.client.get('/api/personnes?q=Alice')
        self.assertEqual(reponse.status_code, 200)
        personne = reponse.get_json()[0]
        self.assertFalse(personne['liste_rouge'])
        self.assertNotIn('raison', personne)

        self._ajouter('Motif privé')
        reponse = self.client.get('/api/personnes?q=Alice')
        personne = reponse.get_json()[0]
        self.assertTrue(personne['liste_rouge'])
        self.assertNotIn('Motif privé', reponse.get_data(as_text=True))

    # ── continuité d'une année scolaire à l'autre ──────────

    def test_rentree_conserve_le_signalement(self):
        self._ajouter('Suivi disciplinaire')
        identifiant = self.personne_id

        # L'import CSV ne modifie plus les personnes : la désactivation puis la
        # réactivation se font sur la même fiche, sans perdre le signalement.
        self._maj_personne(classe='5A')
        personne = self._personne()
        self.assertEqual(personne['id'], identifiant)
        self.assertEqual(personne['classe'], '5A')
        self.assertEqual(personne['actif'], 1)
        self.assertIsNotNone(self._entree())

        self._maj_personne(actif=0)
        personne = self._personne()
        self.assertEqual(personne['actif'], 0)
        self.assertIsNotNone(self._entree())
        page = self.admin.get('/admin/liste-rouge')
        self.assertIn('Inactif', page.get_data(as_text=True))

        self._maj_personne(actif=1, classe='4A')
        personne = self._personne()
        self.assertEqual(personne['id'], identifiant)
        self.assertEqual(personne['actif'], 1)
        self.assertEqual(personne['classe'], '4A')
        self.assertEqual(self._entree()['raison'], 'Suivi disciplinaire')

    def test_suppression_dune_personne_efface_son_signalement(self):
        self._ajouter()
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM personnes WHERE id = ?', (self.personne_id,))
            conn.commit()
            restant = conn.execute('SELECT COUNT(*) FROM liste_rouge').fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(restant, 0)


if __name__ == '__main__':
    unittest.main()
