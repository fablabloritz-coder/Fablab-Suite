"""Sélecteur de profil dans FabHome (pièce 3, P55).

Même composant que Fabtrack : il est présent sur le lanceur, les réglages, les
raccourcis et le tableau de bord, il n'ajoute aucune exigence de connexion et
il reste discret sans session.
"""
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys  # noqa: E402

if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class ProfileSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-profil-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()

        import app as app_module

        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _get(self, chemin, client=None):
        """GET sans appel réseau vers PretGo (le lanceur le sonde)."""
        from fabsuite_core.pretgo_client import PretGoClient

        with patch('routes.launcher.get_pretgo_client',
                   return_value=PretGoClient('', '')):
            reponse = (client or self.client).get(chemin)
        return reponse

    def test_non_connecte_un_seul_bouton_connexion(self):
        """Depuis la coquille commune, le lanceur n'a qu'un bouton."""
        html = self._get('/').get_data(as_text=True)
        self.assertIn('lz-connexion', html)
        self.assertIn('Connexion', html)
        # Le sélecteur de profil ne figure plus dans le corps du lanceur.
        self.assertNotIn('fs-profil-barre', html)
        self.assertNotIn('Quitter le poste', html)
        self.assertNotIn('Se connecter avec FabDesk', html)

    def test_les_pages_publiques_ne_demandent_pas_de_connexion(self):
        # `/outils` et `/raccourcis` étaient déjà réservés à l'administration :
        # la pièce P55 ne change rien à ces protections.
        for chemin in ('/', '/tableau-de-bord'):
            with self.subTest(chemin=chemin):
                reponse = self._get(chemin)
                self.assertEqual(reponse.status_code, 200)
        # Le tableau de bord garde le sélecteur dans son en-tête.
        self.assertIn('data-fs-profil',
                      self._get('/tableau-de-bord').get_data(as_text=True))

    def test_les_pages_d_administration_affichent_le_selecteur(self):
        for chemin in ('/outils', '/raccourcis'):
            with self.subTest(chemin=chemin):
                html = self._get(chemin, client=self.admin).get_data(as_text=True)
                self.assertIn('data-fs-profil', html)
                self.assertIn('Quitter le poste', html)

    def test_connecte_affiche_le_nom_et_les_actions(self):
        html = self._get('/', client=self.admin).get_data(as_text=True)
        self.assertIn('Compte local', html)
        self.assertIn('Quitter le poste', html)
        self.assertIn('data-fs-quitter-poste', html)
        self.assertIn('Changer de profil', html)
        # Compte local sans nom affiché : repli documenté « admin » → « A ».
        self.assertIn('>A<', html)

    def test_css_et_js_servis(self):
        css = self.client.get('/fabsuite/profil/profil.css')
        js = self.client.get('/fabsuite/profil/profil.js')
        self.assertEqual(css.status_code, 200)
        self.assertEqual(js.status_code, 200)
        self.assertIn(b'.fs-profil', css.data)
        self.assertIn(b'data-fs-profil', js.data)
        css.close()
        js.close()


if __name__ == '__main__':
    unittest.main()
