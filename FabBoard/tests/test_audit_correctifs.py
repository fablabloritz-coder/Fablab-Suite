"""Tests des correctifs de l'audit naïf/chaos FabBoard.

Couvre les URLs publiques (jamais host.docker.internal), la création
idempotente des slides, les JSON malformés, le nom nettoyé et l'état d'erreur
du dashboard.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402

with mock.patch('sync_worker.start_sync_worker', return_value=None), \
     mock.patch('sync_worker.stop_sync_worker', return_value=None):
    import app as app_module  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from access_support import enable_auto_access  # noqa: E402


class CorrectifsAuditFabBoardTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-audit-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()
        cls.app = app_module.app
        cls.app.config['TESTING'] = True
        app_module._db_initialized = True
        enable_auto_access(cls.app)
        cls.client = cls.app.test_client()
        with cls.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = models.get_db()
        try:
            conn.execute('DELETE FROM slide_widgets')
            conn.execute('DELETE FROM slides')
            conn.execute('DELETE FROM sources_cache')
            conn.execute('DELETE FROM sources')
            conn.execute('DELETE FROM idempotence_soumissions')
            conn.commit()
            self.layout_id = conn.execute(
                'SELECT id FROM layouts ORDER BY id LIMIT 1'
            ).fetchone()['id']
            self.source_id = conn.execute(
                "INSERT INTO sources (nom, type, url, credentials_json, sync_interval_sec, actif) "
                "VALUES ('FabTrack atelier', 'fabtrack', 'http://host.docker.internal:5655', '{}', 30, 1)"
            ).lastrowid
            expires = (datetime.datetime.now() + datetime.timedelta(days=1)).isoformat()
            payload = {
                'missions': [{
                    'id': 1,
                    'titre': 'Mission test',
                    'derniere_etape_auteur_image': '/static/uploads/ada.png',
                }],
                'source_url': 'http://host.docker.internal:5655',
            }
            conn.execute(
                'INSERT INTO sources_cache (source_id, data_json, expires_at) VALUES (?, ?, ?)',
                (self.source_id, json.dumps(payload), expires),
            )
            conn.commit()
        finally:
            conn.close()

    def _post_slide(self, payload, token=None):
        if token is not None:
            payload = dict(payload, request_token=token)
        return self.client.post('/api/slides', json=payload)

    def _nombre_slides(self, nom=None):
        conn = models.get_db()
        try:
            if nom is None:
                return conn.execute('SELECT COUNT(*) AS n FROM slides').fetchone()['n']
            return conn.execute(
                'SELECT COUNT(*) AS n FROM slides WHERE nom = ?', (nom,)
            ).fetchone()['n']
        finally:
            conn.close()

    # ── URLs publiques ────────────────────────────────────────

    def test_dashboard_data_ne_renvoie_jamais_host_docker_internal(self):
        env = {'FABSUITE_LOCAL_IP': '192.168.1.65', 'FABTRACK_PORT': '5655'}
        with mock.patch.dict(os.environ, env):
            reponse = self.client.get('/api/dashboard/data')
        self.assertEqual(reponse.status_code, 200)
        corps = reponse.get_data(as_text=True)
        self.assertNotIn('host.docker.internal', corps)
        self.assertEqual(
            reponse.get_json()['fabtrack_url'], 'http://192.168.1.65:5655'
        )

    def test_widget_data_remplace_source_url_interne(self):
        env = {'FABSUITE_LOCAL_IP': '192.168.1.65', 'FABTRACK_PORT': '5655'}
        with mock.patch.dict(os.environ, env):
            reponse = self.client.get(f'/api/widget-data/{self.source_id}')
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(
            reponse.get_json()['data']['source_url'],
            'http://192.168.1.65:5655',
        )
        self.assertNotIn('host.docker.internal', reponse.get_data(as_text=True))

    def test_sources_expose_url_publique_et_conserve_url_interne(self):
        env = {'FABSUITE_LOCAL_IP': '192.168.1.65', 'FABTRACK_PORT': '5655'}
        with mock.patch.dict(os.environ, env):
            liste = self.client.get('/api/sources')
            self.assertEqual(liste.status_code, 200)
            source = liste.get_json()['data'][0]
            self.assertEqual(source['url'], 'http://192.168.1.65:5655')
            self.assertNotIn('host.docker.internal', liste.get_data(as_text=True))

            # L'admin réenregistre l'URL publique affichée sans la modifier :
            # la base garde l'URL interne utile au conteneur Docker.
            modification = self.client.put(
                f'/api/sources/{self.source_id}',
                json={
                    'nom': 'FabTrack atelier',
                    'type': 'fabtrack',
                    'url': 'http://192.168.1.65:5655',
                    'sync_interval_sec': 30,
                    'actif': 1,
                },
            )
        self.assertEqual(modification.status_code, 200, modification.get_data(as_text=True))
        conn = models.get_db()
        try:
            url = conn.execute(
                'SELECT url FROM sources WHERE id = ?', (self.source_id,)
            ).fetchone()['url']
        finally:
            conn.close()
        self.assertEqual(url, 'http://host.docker.internal:5655')

    # ── Slides : JSON, nom, idempotence ───────────────────────

    def test_json_malforme_renvoie_400_json_sans_trace(self):
        reponse = self.client.post(
            '/api/slides', data='{bad', content_type='application/json'
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn('error', reponse.get_json())
        corps = reponse.get_data(as_text=True)
        self.assertNotIn('Traceback', corps)
        self.assertNotIn('BadRequest', corps)
        self.assertEqual(self._nombre_slides(), 0)

    def test_nom_compose_d_espaces_refuse(self):
        reponse = self._post_slide({'nom': '   ', 'layout_id': self.layout_id})
        self.assertEqual(reponse.status_code, 400)
        self.assertIn('nom', reponse.get_json()['error'].lower())
        self.assertEqual(self._nombre_slides(), 0)

    def test_double_clic_meme_jeton_ne_cree_qu_une_slide(self):
        payload = {'nom': 'Slide unique', 'layout_id': self.layout_id}
        token = 'audit-jeton-12345678'
        premier = self._post_slide(payload, token=token)
        second = self._post_slide(payload, token=token)
        self.assertEqual(premier.status_code, 201, premier.get_data(as_text=True))
        self.assertEqual(second.status_code, 200, second.get_data(as_text=True))
        self.assertEqual(premier.get_json()['data']['id'], second.get_json()['data']['id'])
        self.assertTrue(second.get_json().get('deja_creee'))
        self.assertEqual(self._nombre_slides('Slide unique'), 1)

    def test_jeton_invalide_refuse_sans_creation(self):
        reponse = self._post_slide(
            {'nom': 'Slide refusee', 'layout_id': self.layout_id}, token='x'
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn('Jeton', reponse.get_json()['error'])
        self.assertEqual(self._nombre_slides(), 0)

    def test_migration_ajoute_table_idempotence_sans_perte(self):
        ancien = tempfile.mkdtemp(prefix='fabboard-audit-migration-')
        orig = models.DB_PATH
        models.DB_PATH = os.path.join(ancien, 'ancien.db')
        try:
            models.init_db()
            models.migrate_db()
            conn = models.get_db()
            try:
                conn.execute('DROP TABLE idempotence_soumissions')
                conn.execute(
                    "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif) "
                    "VALUES ('Slide existante', ?, 42, 30, 1)",
                    (self.layout_id,),
                )
                conn.commit()
            finally:
                conn.close()

            models.migrate_db()
            conn = models.get_db()
            try:
                table = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name='idempotence_soumissions'"
                ).fetchone()
                noms = [r['nom'] for r in conn.execute('SELECT nom FROM slides')]
            finally:
                conn.close()
            self.assertIsNotNone(table)
            self.assertIn('Slide existante', noms)
        finally:
            models.DB_PATH = orig
            shutil.rmtree(ancien, ignore_errors=True)

    # ── Dashboard : état d'erreur explicite ───────────────────

    def test_dashboard_js_remplace_chargement_par_erreur_explicite(self):
        reponse = self.client.get('/static/js/dashboard.js')
        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertIn('afficherErreurChargementWidgets', texte)
        self.assertIn('Impossible de charger les données du tableau de bord', texte)
        self.assertIn('showDataUnavailable();', texte)
        self.assertIn('boutonReessayer.addEventListener', texte)
        self.assertIn('dashboardError', texte)


if __name__ == '__main__':
    unittest.main()
