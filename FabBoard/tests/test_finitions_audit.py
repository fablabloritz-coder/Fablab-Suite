"""Tests FabBoard des finitions de l'audit global (FB-1, FB-4)."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import models  # noqa: E402

with mock.patch("sync_worker.start_sync_worker", return_value=None), \
     mock.patch("sync_worker.stop_sync_worker", return_value=None):
    import app as app_module  # noqa: E402

from access_support import enable_auto_access  # noqa: E402


class FinitionsAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-finitions-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()
        cls.app = app_module.app
        cls.app.config['TESTING'] = True
        app_module._db_initialized = True
        enable_auto_access(cls.app)
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO sources (nom, type, url, actif, derniere_erreur) "
                "VALUES ('Source Secrète', 'fabtrack', 'http://x', 1, "
                "'Erreur interne token=secret')"
            )
            db.commit()
        finally:
            db.close()

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _client(self, admin=False):
        client = self.app.test_client()
        if admin:
            with client.session_transaction() as session:
                session['admin_logged_in'] = True
                session['admin_username'] = 'admin'
                session['admin_role'] = 'admin'
        return client

    def test_notifications_publiques_generiques_sans_detail(self):
        reponse = self._client().get('/api/fabsuite/notifications')
        self.assertEqual(reponse.status_code, 200)
        texte = reponse.get_data(as_text=True)
        self.assertNotIn('Source Secrète', texte)
        self.assertNotIn('token=secret', texte)
        data = json.loads(texte)
        self.assertEqual(len(data['notifications']), 1)
        notif = data['notifications'][0]
        self.assertEqual(notif['title'], 'Source en erreur')
        self.assertEqual(notif['link'], '/parametres')
        for champ in ('id', 'type', 'title', 'message'):
            self.assertIn(champ, notif)

    def test_detail_notifications_reserve_admin(self):
        self.assertEqual(
            self._client().get('/api/notifications/details').status_code, 401
        )
        reponse = self._client(admin=True).get('/api/notifications/details')
        self.assertEqual(reponse.status_code, 200)
        data = reponse.get_json()
        self.assertTrue(data['success'])
        self.assertEqual(data['sources'][0]['nom'], 'Source Secrète')
        self.assertIn('token=secret', data['sources'][0]['derniere_erreur'])

    def test_readme_documente_put_parametre_par_cle(self):
        chemin = os.path.join(_APP_DIR, 'README.md')
        with open(chemin, encoding='utf-8') as fichier:
            contenu = fichier.read()
        self.assertIn('| `PUT` | `/api/parametres/<cle>` |', contenu)


if __name__ == '__main__':
    unittest.main()
