"""Retrait définitif de CalDAV et du widget calendrier.

La migration doit nettoyer une base existante sans déplacer les autres
widgets ni toucher aux autres sources et paramètres. Le type de source ne doit
plus pouvoir être recréé par l'API.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


class RetraitCalDAVTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-caldav-')
        cls._orig_db_path = models.DB_PATH
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            from access_support import enable_auto_access
            enable_auto_access(app_module.app)
            app_module.app.config['TESTING'] = True
            app_module._db_initialized = True
            cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        # Repartir d'une base neuve pour chaque scénario.
        for suffix in ('', '-wal', '-shm'):
            try:
                os.remove(models.DB_PATH + suffix)
            except FileNotFoundError:
                pass
        models.init_db()
        self._creer_etat_ancien()

    def _creer_etat_ancien(self):
        conn = models.get_db()
        try:
            conn.executescript('''
                CREATE TABLE evenements_calendrier (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER NOT NULL,
                    uid TEXT NOT NULL,
                    titre TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    lieu TEXT DEFAULT '',
                    date_debut TEXT NOT NULL,
                    date_fin TEXT DEFAULT '',
                    recurrence INTEGER DEFAULT 0,
                    dernier_refresh TEXT DEFAULT (datetime('now','localtime')),
                    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
                    UNIQUE(source_id, uid)
                );
            ''')
            caldav_id = conn.execute(
                "INSERT INTO sources (nom, type, url, derniere_erreur) "
                "VALUES ('Calendrier Fablab', 'nextcloud_caldav', "
                "'https://cloud.test/caldav', 'CalDAV: réponse non-iCal')"
            ).lastrowid
            conn.execute(
                "INSERT INTO sources_cache (source_id, data_json, expires_at) "
                "VALUES (?, '{}', '2099-01-01 00:00:00')",
                (caldav_id,),
            )
            conn.execute(
                "INSERT INTO evenements_calendrier "
                "(source_id, uid, titre, date_debut) "
                "VALUES (?, 'uid-1', 'Événement test', '2026-12-10')",
                (caldav_id,),
            )

            other_source_id = conn.execute(
                "INSERT INTO sources (nom, type, url) "
                "VALUES ('FabTrack conservé', 'fabtrack', 'http://fabtrack.test')"
            ).lastrowid
            conn.execute(
                "INSERT INTO sources_cache (source_id, data_json, expires_at) "
                "VALUES (?, '{\"ok\": true}', '2099-01-01 00:00:00')",
                (other_source_id,),
            )

            cal_widget_id = conn.execute(
                "INSERT INTO widgets_disponibles "
                "(code, nom, description, icone, categorie) "
                "VALUES ('calendrier', 'Événements calendrier', "
                "'Prochains événements CalDAV', '📅', 'calendrier')"
            ).lastrowid
            slide_id = conn.execute(
                "SELECT id FROM slides ORDER BY id LIMIT 1"
            ).fetchone()['id']
            compteurs_id = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'compteurs'"
            ).fetchone()['id']
            # La slide par défaut des nouvelles installations est le gabarit
            # mural (Missions, Horloge, Météo, Dépendances) : ce scénario vérifie
            # qu'une migration CalDAV conserve les autres widgets, on ajoute donc
            # un widget Compteurs témoin si la slide n'en a pas.
            occupees = {r['position'] for r in conn.execute(
                "SELECT position FROM slide_widgets WHERE slide_id = ?", (slide_id,)
            )}
            if not conn.execute(
                "SELECT 1 FROM slide_widgets WHERE slide_id = ? AND widget_id = ?",
                (slide_id, compteurs_id),
            ).fetchone():
                pos_compteurs = 0
                while pos_compteurs in occupees:
                    pos_compteurs += 1
                occupees.add(pos_compteurs)
                conn.execute(
                    "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
                    "VALUES (?, ?, ?, '{}')",
                    (slide_id, compteurs_id, pos_compteurs),
                )
            pos_caldav = 5
            while pos_caldav in occupees:
                pos_caldav += 1
            conn.execute(
                "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
                "VALUES (?, ?, ?, '{\"max_events\": 5}')",
                (slide_id, cal_widget_id, pos_caldav),
            )
            conn.execute(
                "INSERT INTO parametres (cle, valeur) VALUES ('show_calendar', '1')"
            )
            conn.execute(
                "INSERT INTO parametres (cle, valeur) "
                "VALUES ('max_evenements_dashboard', '5')"
            )
            conn.execute(
                "INSERT INTO parametres (cle, valeur) "
                "VALUES ('parametre_conserve', 'oui')"
            )
            conn.commit()

            self.caldav_id = caldav_id
            self.other_source_id = other_source_id
            self.cal_widget_id = cal_widget_id
            self.compteurs_id = compteurs_id
            self.slide_id = slide_id
            self.compteurs_placement = tuple(conn.execute(
                "SELECT slide_id, widget_id, position, config_json "
                "FROM slide_widgets WHERE slide_id = ? AND widget_id = ?",
                (slide_id, compteurs_id),
            ).fetchone())
        finally:
            conn.close()

    def _snapshot(self):
        conn = models.get_db()
        try:
            return {
                'sources': [tuple(r) for r in conn.execute(
                    "SELECT id, nom, type, url FROM sources ORDER BY id")],
                'cache': [tuple(r) for r in conn.execute(
                    "SELECT source_id, data_json FROM sources_cache ORDER BY source_id")],
                'compteurs_placement': tuple(conn.execute(
                    "SELECT slide_id, widget_id, position, config_json "
                    "FROM slide_widgets WHERE slide_id = ? AND widget_id = ?",
                    (self.slide_id, self.compteurs_id),
                ).fetchone()),
                'param_conserve': conn.execute(
                    "SELECT valeur FROM parametres WHERE cle = 'parametre_conserve'"
                ).fetchone()['valeur'],
            }
        finally:
            conn.close()

    def test_migration_supprime_caldav_et_conserve_le_reste(self):
        avant = self._snapshot()

        models.migrate_db()

        conn = models.get_db()
        try:
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sources WHERE id = ?", (self.caldav_id,)
            ).fetchone())
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM sources WHERE id = ?", (self.other_source_id,)
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sources_cache WHERE source_id = ?", (self.caldav_id,)
            ).fetchone())
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM sources_cache WHERE source_id = ?", (self.other_source_id,)
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM widgets_disponibles WHERE code = 'calendrier'"
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM slide_widgets WHERE widget_id = ?", (self.cal_widget_id,)
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM parametres WHERE cle IN "
                "('show_calendar', 'max_evenements_dashboard')"
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = 'evenements_calendrier'"
            ).fetchone())
        finally:
            conn.close()

        apres = self._snapshot()
        self.assertEqual(apres['sources'], [s for s in avant['sources'] if s[0] != self.caldav_id])
        self.assertEqual(apres['cache'], [c for c in avant['cache'] if c[0] != self.caldav_id])
        self.assertEqual(apres['compteurs_placement'], avant['compteurs_placement'])
        self.assertEqual(apres['param_conserve'], 'oui')

    def test_migration_rejouable(self):
        models.migrate_db()
        premier = self._snapshot()
        with self.assertRaises(sqlite3.OperationalError):
            conn = models.get_db()
            try:
                conn.execute('SELECT 1 FROM evenements_calendrier').fetchone()
            finally:
                conn.close()

        models.migrate_db()

        self.assertEqual(self._snapshot(), premier)

    def test_schema_neuf_ne_contient_plus_calendrier(self):
        for suffix in ('', '-wal', '-shm'):
            try:
                os.remove(models.DB_PATH + suffix)
            except FileNotFoundError:
                pass
        models.init_db()

        conn = models.get_db()
        try:
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = 'evenements_calendrier'"
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM widgets_disponibles WHERE code = 'calendrier'"
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM parametres WHERE cle IN "
                "('show_calendar', 'max_evenements_dashboard')"
            ).fetchone())
            self.assertIsNone(conn.execute(
                "SELECT sw.id FROM slide_widgets sw "
                "JOIN widgets_disponibles w ON w.id = sw.widget_id "
                "WHERE w.code = 'calendrier'"
            ).fetchone())
        finally:
            conn.close()

    def test_post_source_refuse_nextcloud_caldav(self):
        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

        response = self.client.post('/api/sources', json={
            'nom': 'Calendrier interdit',
            'type': 'nextcloud_caldav',
            'url': 'https://cloud.test/caldav',
        })

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('Type invalide', response.get_json()['error'])
        conn = models.get_db()
        try:
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sources WHERE nom = 'Calendrier interdit'"
            ).fetchone())
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
