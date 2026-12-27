"""Trace d'auteur de la liste rouge PretGo (contrat docs/IDENTITY.md §3).

Le signalement enregistre désormais l'identifiant stable de la session (``sub``
en SSO, ``admin`` en local) et le nom affiché au moment de l'action. Les
signalements antérieurs, qui ne portaient que ``ajoute_par``, restent lisibles.
"""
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

import database  # noqa: E402


class AuteurListeRougeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-p59-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        from fabsuite_core.access_policy import catalogue
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-p59')
        cls.app = app_module.app
        config = cls.app.extensions.setdefault('fabsuite_droits', {})
        cls._orig_resolver = config.get('resolver')
        config['resolver'] = lambda sub, username, session=None: {
            'droits': [item['id'] for item in catalogue()],
            'profil_code': 'administrateur',
            'profil_nom': 'Administrateur',
            'source': 'annuaire',
        }

    @classmethod
    def tearDownClass(cls):
        config = cls.app.extensions.get('fabsuite_droits', {})
        if cls._orig_resolver is None:
            config.pop('resolver', None)
        else:
            config['resolver'] = cls._orig_resolver
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = database.get_db()
        try:
            conn.execute('DELETE FROM liste_rouge')
            conn.execute('DELETE FROM personnes')
            self.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie, classe, actif, annuaire_id) "
                "VALUES ('DUPONT', 'Alice', 'eleve', '6A', 1, 'h-9001')"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'Alice Fablab'
            session['admin_role'] = 'admin'
            session['auth_epoch'] = 0
            session['oidc_sub'] = 'sub-123'
            session['oidc_email'] = 'alice@example.org'
            session['must_change_password'] = False

    def _ajouter(self, raison='Matériel non restitué'):
        fiche = {
            'personne_id': self.personne_id,
            'annuaire_id': 'h-9001',
            'nom': 'DUPONT Alice',
        }
        with mock.patch(
            'routes.liste_rouge.annuaire.fiche_liste_rouge', return_value=fiche
        ):
            return self.admin.post(
                '/admin/liste-rouge/ajouter',
                data={'personne_id': str(self.personne_id), 'raison': raison},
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

    def test_signalement_en_session_sso_porte_le_sub(self):
        response = self._ajouter()
        self.assertEqual(response.status_code, 200)
        entree = self._entree()
        self.assertEqual(entree['ajoute_par_identifiant'], 'sub-123')
        self.assertEqual(entree['ajoute_par'], 'Alice Fablab')

    def test_mise_a_jour_du_motif_actualise_lidentifiant(self):
        self._ajouter('Premier motif')
        conn = database.get_db()
        try:
            conn.execute(
                "UPDATE liste_rouge SET ajoute_par_identifiant = '' "
                "WHERE personne_id = ?",
                (self.personne_id,),
            )
            conn.commit()
        finally:
            conn.close()
        self._ajouter('Second motif')
        entree = self._entree()
        self.assertEqual(entree['raison'], 'Second motif')
        self.assertEqual(entree['ajoute_par_identifiant'], 'sub-123')

    def test_ancien_signalement_sans_identifiant_reste_lisible(self):
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO liste_rouge (personne_id, raison, ajoute_par) "
                "VALUES (?, 'avant P59', 'admin')",
                (self.personne_id,),
            )
            conn.commit()
        finally:
            conn.close()
        response = self.admin.get('/admin/liste-rouge')
        self.assertEqual(response.status_code, 200)
        entree = self._entree()
        self.assertEqual(entree['ajoute_par'], 'admin')
        self.assertEqual(entree['ajoute_par_identifiant'], '')


if __name__ == '__main__':
    unittest.main()
