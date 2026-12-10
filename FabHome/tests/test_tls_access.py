"""Tests FabHome : panneau « Accès sécurisé » (trois niveaux TLS).

Le panneau enregistre le niveau choisi mais ne redémarre rien : les tests
vérifient le contenu affiché, la validation des champs et le fichier écrit.
"""

import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class TlsAccessPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-tls-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome_tls.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module

        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
        cls.anon = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        path = os.path.join(self._tmpdir, 'tls_access.json')
        if os.path.exists(path):
            os.remove(path)

    def _body(self, client=None, **kwargs):
        response = (client or self.admin).get('/acces-securise', **kwargs)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_panneau_demande_la_connexion(self):
        response = self.anon.get('/acces-securise')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login', response.headers['Location'])

    def test_panneau_montre_les_trois_niveaux(self):
        body = self._body()
        for libelle in ('1 · Simple', '2 · Chiffré sans domaine',
                        '3 · Domaine + certificat public'):
            self.assertIn(libelle, body)
        self.assertIn('docker compose --profile tls down caddy', body)
        self.assertIn('Docker installé par snap', body)
        self.assertIn('docs/ACCES_TLS.md', body)

    def test_niveau_interne_enregistre_et_affiche_les_commandes(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': '192.168.1.20'})
        self.assertEqual(response.status_code, 302)

        body = self._body()
        self.assertIn('TLS_HOST=192.168.1.20', body)
        self.assertIn('TRUSTED_PROXIES=172.16.0.0/12', body)
        self.assertIn('docker compose --profile tls up -d caddy', body)
        self.assertIn('https://192.168.1.20:3443', body)
        self.assertIn('https://192.168.1.20:3447', body)
        self.assertIn('fabsuite-ca.crt', body)

        path = os.path.join(self._tmpdir, 'tls_access.json')
        self.assertTrue(os.path.isfile(path))
        if os.name == 'posix':
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_niveau_domaine_ecrit_le_caddyfile_acme(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': 'exemple.org',
            'email': 'admin@exemple.org'})
        self.assertEqual(response.status_code, 302)

        body = self._body()
        self.assertIn('TLS_DOMAIN=exemple.org', body)
        self.assertIn('TLS_EMAIL=admin@exemple.org', body)
        self.assertIn('TLS_CADDYFILE=Caddyfile.acme', body)
        self.assertIn('https://fabhome.exemple.org', body)

    def test_niveau_domaine_exige_le_domaine(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': '', 'email': 'admin@exemple.org'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('nom de domaine', response.get_data(as_text=True))
        self.assertNotIn('TLS_DOMAIN=',
                         response.get_data(as_text=True))

    def test_niveau_interne_exige_l_adresse(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': ''})
        self.assertEqual(response.status_code, 200)
        self.assertIn('adresse ou l&#39;IP', response.get_data(as_text=True))

    def test_niveau_inconnu_refuse(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'pirate', 'host': '192.168.1.20'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Niveau inconnu', response.get_data(as_text=True))

    def test_adresse_avec_port_refusee(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': '192.168.1.20:3443'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('sans port', response.get_data(as_text=True))

    def test_adresse_par_defaut_reprend_l_hote_de_la_requete(self):
        from routes.tls_access import _default_host

        with self.app.test_request_context(
                '/', base_url='http://192.168.1.30:3001'):
            self.assertEqual(_default_host(), '192.168.1.30')
        with self.app.test_request_context('/', base_url='http://localhost:3001'):
            self.assertEqual(_default_host(), '')

    def test_copie_du_certificat_presente_au_niveau_interne(self):
        self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': 'fabhome.lan'})
        body = self._body()
        self.assertIn('pki/authorities/local/root.crt', body)
        self.assertIn('Autorités de certification racines de confiance', body)


if __name__ == '__main__':
    unittest.main()
