"""Retrait définitif de CalDAV dans FabHome.

Les anciens réglages CalDAV et les widgets calendrier sont purgés à
l'initialisation ; la route et le type de widget ne doivent plus exister.
"""
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class RetraitCalDAVFabHomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-caldav-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models
        models.DB_PATH = os.environ['FABHOME_DB']
        models.init_db()

        conn = models.get_db()
        try:
            conn.execute(
                "INSERT INTO settings (profile_id, key, value) "
                "VALUES (1, 'caldav_url', 'https://cloud.test/caldav')")
            conn.execute(
                "INSERT INTO settings (profile_id, key, value) "
                "VALUES (1, 'caldav_username', 'ancien-nom')")
            conn.execute(
                "INSERT INTO settings (profile_id, key, value) "
                "VALUES (1, 'caldav_password', 'ancien-secret')")
            conn.execute(
                "INSERT INTO settings (profile_id, key, value) "
                "VALUES (1, 'parametre_conserve', 'oui')")
            conn.execute(
                "INSERT INTO widgets (profile_id, type, config, enabled, sort_order) "
                "VALUES (1, 'calendar', '{}', 1, 4)")
            conn.execute(
                "INSERT INTO widgets (profile_id, type, config, enabled, sort_order) "
                "VALUES (1, 'note', '{}', 1, 5)")
            conn.execute(
                "INSERT INTO group_widgets (page_id, type, config, grid_col, grid_row) "
                "VALUES (1, 'calendar', '{}', 1, 1)")
            conn.execute(
                "INSERT INTO group_widgets (page_id, type, config, grid_col, grid_row) "
                "VALUES (1, 'note', '{}', 2, 1)")
            conn.commit()
        finally:
            conn.close()

        # Deuxième initialisation : le nettoyage idempotent doit purger
        # uniquement les données CalDAV et calendrier.
        models.init_db()
        cls.models = models

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config['TESTING'] = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_cleanup_purge_caldav_et_conserve_le_reste(self):
        conn = self.models.get_db()
        try:
            keys = {
                row['key'] for row in conn.execute(
                    "SELECT key FROM settings WHERE key LIKE 'caldav_%'")
            }
            self.assertEqual(keys, set())
            self.assertEqual(
                conn.execute(
                    "SELECT value FROM settings WHERE key='parametre_conserve'"
                ).fetchone()['value'],
                'oui',
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM widgets WHERE type='calendar'"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM group_widgets WHERE type='calendar'"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM widgets WHERE type='note'"
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM group_widgets WHERE type='note'"
                ).fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_route_calendrier_supprimee(self):
        response = self.client.get('/api/calendar/events')
        self.assertEqual(response.status_code, 404)

    def test_widget_calendrier_refuse(self):
        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
        response = self.client.post(
            '/api/grid-widgets',
            json={'type': 'calendar', 'page_id': 1, 'grid_row': -1},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('Type invalide', response.get_json()['error'])


if __name__ == '__main__':
    unittest.main()
