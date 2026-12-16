"""Tests FabHome : panneau « Accès sécurisé » (trois niveaux TLS).

Le panneau enregistre le niveau choisi mais ne redémarre rien : les tests
vérifient le contenu affiché, la validation des champs, les ports et le
fichier écrit.
"""

import os
import shutil
import socket
import sys
import tempfile
import unittest
from unittest import mock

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
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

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
        # Ports : champs modifiables et rappel de la commande de contrôle.
        self.assertIn('name="port_base"', body)
        self.assertIn('name="port_http"', body)
        self.assertIn('name="port_https"', body)

    def test_niveau_interne_enregistre_et_affiche_les_commandes(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': '192.168.1.20'})
        self.assertEqual(response.status_code, 302)

        body = self._body()
        self.assertIn('TLS_HOST=192.168.1.20', body)
        self.assertIn('docker-compose.tls-interne.yml', body)
        self.assertIn('--profile tls up -d caddy', body)
        self.assertIn('https://192.168.1.20:3443', body)
        self.assertIn('https://192.168.1.20:3447', body)
        self.assertIn('fabsuite-ca.crt', body)
        self.assertIn('Ports publiés par ce niveau', body)
        self.assertIn('ss -ltnp', body)
        self.assertIn('renvoie 3', body)

        path = os.path.join(self._tmpdir, 'tls_access.json')
        self.assertTrue(os.path.isfile(path))
        if os.name == 'posix':
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_niveau_domaine_utilise_le_fichier_acme(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': 'exemple.org',
            'email': 'admin@exemple.org'})
        self.assertEqual(response.status_code, 302)

        body = self._body()
        self.assertIn('TLS_DOMAIN=exemple.org', body)
        self.assertIn('TLS_EMAIL=admin@exemple.org', body)
        self.assertIn('https://fabhome.exemple.org', body)
        self.assertIn('docker-compose.tls-acme.yml', body)
        self.assertNotIn('TLS_CADDYFILE', body)

    def test_niveau_domaine_exige_le_domaine(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': '', 'email': 'admin@exemple.org'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('nom de domaine', response.get_data(as_text=True))
        self.assertNotIn('TLS_DOMAIN=',
                         response.get_data(as_text=True))

    def test_niveau_domaine_refuse_une_ip(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': '192.168.1.20',
            'email': 'admin@exemple.org'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('sans http:// ni chemin',
                      response.get_data(as_text=True))

        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': 'fabhome.local',
            'email': 'admin@exemple.org'})
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn('ne peut pas recevoir de certificat', body)
        self.assertIn('niveau 2', body)

    def test_avertit_si_trusted_proxies_ne_couvre_pas_le_reseau_fixe(self):
        with mock.patch.dict(os.environ, {
                'TRUSTED_PROXIES': '172.16.0.0/12,192.168.0.0/16'}):
            self.admin.post('/acces-securise', data={
                'mode': 'interne', 'host': 'servlefchr.local'})
            body = self._body()
        self.assertIn('ne couvre pas 10.83.0.1', body)
        self.assertIn('fabsuite-ubuntu.env', body)

        with mock.patch.dict(os.environ, {'TRUSTED_PROXIES': '10.83.0.0/16'}):
            body = self._body()
        self.assertNotIn('ne couvre pas', body)

        # Un seul /24 ne couvre pas les passerelles de la bêta : avertir.
        with mock.patch.dict(os.environ, {'TRUSTED_PROXIES': '10.83.5.0/24'}):
            body = self._body()
        self.assertIn('ne couvre pas 10.83.0.1', body)

    def test_niveau_interne_avertit_pour_une_ip(self):
        self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': '192.168.1.20'})
        body = self._body()
        self.assertIn('default_sni', body)
        self.assertIn('servlefchr.local', body)

        self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': 'servlefchr.local'})
        self.assertNotIn('default_sni', self._body())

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

    def test_ports_du_niveau_2_reglables(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': '192.168.1.20', 'port_base': '8443'})
        self.assertEqual(response.status_code, 302)

        body = self._body()
        for var, port in (('FABHOME', 8443), ('FABTRACK', 8444),
                          ('PRETGO', 8445), ('FABBOARD', 8446),
                          ('FABINVENTORY', 8447)):
            self.assertIn('TLS_PORT_%s=%d' % (var, port), body)
        self.assertIn('https://192.168.1.20:8443', body)
        self.assertIn('https://192.168.1.20:8447', body)

    def test_ports_80_et_443_reglables(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': 'exemple.org',
            'email': 'admin@exemple.org',
            'port_http': '18080', 'port_https': '18443'})
        self.assertEqual(response.status_code, 302)

        body = self._body()
        self.assertIn('TLS_HTTP_PORT=18080', body)
        self.assertIn('TLS_HTTPS_PORT=18443', body)

    def test_ports_invalides_refuses(self):
        for champ, valeur, message in (
                ('port_base', '0', 'premier port du niveau 2'),
                ('port_base', 'text', 'premier port du niveau 2'),
                ('port_http', '70000', 'port HTTP du niveau 3'),
                ('port_https', 'abc', 'port HTTPS du niveau 3')):
            with self.subTest(champ=champ, valeur=valeur):
                response = self.admin.post('/acces-securise', data={
                    'mode': 'domaine', 'domain': 'exemple.org',
                    'email': 'admin@exemple.org', champ: valeur})
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, response.get_data(as_text=True))

    def test_valeurs_saisies_conservees_apres_erreur(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'interne', 'host': '10.0.0.5',
            'port_base': 'abc', 'port_http': '18080', 'port_https': '18443'})
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn('value="10.0.0.5"', body)
        self.assertIn('value="abc"', body)
        self.assertIn('value="18080"', body)
        # Rien n'est enregistré : l'ancien fichier reste absent.
        self.assertFalse(os.path.exists(
            os.path.join(self._tmpdir, 'tls_access.json')))
        # Pas de commande à appliquer tant que la saisie est invalide.
        self.assertNotIn('docker-compose.tls-interne.yml', body)

    def test_ports_identiques_refuses(self):
        response = self.admin.post('/acces-securise', data={
            'mode': 'domaine', 'domain': 'exemple.org',
            'email': 'admin@exemple.org',
            'port_http': '8443', 'port_https': '8443'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('doivent être différents',
                      response.get_data(as_text=True))

    def test_port_occupe_est_signale(self):
        from routes import tls_access

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
            # Port ephemere tenu pour le test, sur le modele de Docker
            # (0.0.0.0). Sonde seule, aucun service ni donnee.
            # codeql[py/bind-socket-all-network-interfaces]
            taken.bind(('', 0))
            taken.listen(1)
            port = taken.getsockname()[1]
            with mock.patch.object(tls_access, '_runs_in_container',
                                   return_value=False):
                self.assertEqual(tls_access.port_state(port), 'occupe')

    def test_port_libre_est_signale(self):
        from routes import tls_access

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            # Port ephemere libre, sur le modele de Docker (0.0.0.0).
            # codeql[py/bind-socket-all-network-interfaces]
            probe.bind(('', 0))
            port = probe.getsockname()[1]
        with mock.patch.object(tls_access, '_runs_in_container',
                               return_value=False):
            self.assertEqual(tls_access.port_state(port), 'libre')

    def test_dans_un_conteneur_l_etat_reste_inconnu(self):
        from routes import tls_access

        with mock.patch.object(tls_access, '_runs_in_container',
                               return_value=True):
            self.assertEqual(tls_access.port_state(3443), 'inconnu')
        with mock.patch.object(tls_access, '_runs_in_container',
                               return_value=True):
            rows = tls_access.port_rows({'mode': 'interne',
                                         'ports': {'base': '3443'}})
        self.assertEqual(len(rows), 5)
        self.assertEqual({row['state'] for row in rows}, {'inconnu'})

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
