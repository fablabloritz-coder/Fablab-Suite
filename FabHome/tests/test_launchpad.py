"""Tests FabHome : launchpad FabSuite et flag home_mode."""

import html
import io
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


PNG_BYTES = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32


class FabHomeLaunchpadTests(unittest.TestCase):
    MANIFESTS = [
        {
            'app': 'fabhome',
            'name': 'FabHome',
            'version': '1.7.4',
            'description': 'Hub de la suite',
            'icon': 'bi-house-heart',
            'color': '#38BDF8',
            'status': 'running',
        },
        {
            'app': 'fabtrack',
            'name': 'Fabtrack',
            'version': '2.14.0',
            'description': 'Machines et production',
            'icon': 'bi-activity',
            'color': '#F59E0B',
            'status': 'degraded',
        },
        {
            'app': 'pretgo',
            'name': 'PretGo',
            'version': '1.11.4',
            'description': 'Prêts de matériel',
            'icon': 'bi-calendar-check',
            'color': '#F472B6',
            'status': 'running',
        },
        {
            'app': 'fabboard',
            'name': 'FabBoard',
            'version': '3.9.1',
            'description': 'Affichage atelier',
            'icon': 'bi-display',
            'color': '#A78BFA',
            'status': 'running',
        },
        {
            'app': 'fabinventory',
            'name': 'FabInventory',
            'version': '2.1.4',
            'description': 'Inventaire IT',
            'icon': 'bi-database',
            'color': '#34D399',
            'status': 'running',
        },
    ]

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-launchpad-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome_launchpad.db')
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
        cls.client = app_module.app.test_client()

        # Créer dans le désordre pour vérifier que l'ordre ne vient pas de la BD.
        for manifest in reversed(cls.MANIFESTS):
            cls.models.create_suite_app(
                f"http://{manifest['app']}.test", manifest)

    @classmethod
    def tearDownClass(cls):
        for app in cls.models.get_launchpad_apps():
            cls.models.delete_suite_app(app['id'])
        shutil.rmtree(cls._tmpdir, ignore_errors=True)
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def tearDown(self):
        self.models.update_setting('home_mode', 'grid', 1)
        self.models.update_setting('launchpad_vignette', '80', 1)
        self.models.update_setting('launchpad_blur', '3', 1)
        self.models.update_setting('launchpad_tint', '30', 1)

    def _html(self):
        response = self.client.get('/tableau-de-bord')
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def _app(self, app_id):
        return next(
            app for app in self.models.get_suite_apps()
            if app['app_id'] == app_id)

    def _set_background(self, app_id, url, opacity=20):
        app = self._app(app_id)
        self.models.update_suite_app_background(app['id'], url, opacity)
        self.addCleanup(
            self.models.update_suite_app_background, app['id'], '', 20)

    def _admin_client(self):
        """Client authentifié : les écritures /api exigent la session admin."""
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
        return client

    def test_launchpad_apps_are_ordered_by_product(self):
        apps = self.models.get_launchpad_apps()
        self.assertEqual(
            [app['app_id'] for app in apps],
            [
                app_id for app_id in self.models.LAUNCHPAD_APP_ORDER
                if app_id != self.models.LAUNCHPAD_SELF_APP_ID
            ],
        )
        self.assertEqual(
            sum(1 for app in apps if app['status'] == 'running'),
            3,
        )

    def test_launchpad_status_is_normalized(self):
        apps = {app['app_id']: app for app in self.models.get_launchpad_apps()}
        self.assertEqual(apps['fabtrack']['status_label'], 'Attention')
        self.assertEqual(apps['fabtrack']['status_tone'], 'warning')

    def test_disabled_app_is_excluded(self):
        app = next(
            app for app in self.models.get_launchpad_apps()
            if app['app_id'] == 'fabboard'
        )
        conn = self.models.get_db()
        try:
            conn.execute('UPDATE suite_apps SET enabled=0 WHERE id=?', (app['id'],))
            conn.commit()
        finally:
            conn.close()
        try:
            apps = self.models.get_launchpad_apps()
            self.assertEqual(
                [item['app_id'] for item in apps],
                ['fabtrack', 'pretgo', 'fabinventory'],
            )
        finally:
            conn = self.models.get_db()
            conn.execute('UPDATE suite_apps SET enabled=1 WHERE id=?', (app['id'],))
            conn.commit()
            conn.close()

    def test_missing_manifest_fields_have_fallbacks(self):
        app_id = self.models.create_suite_app(
            'http://custom.test',
            {
                'app': 'custom',
                'name': '',
                'version': '',
                'description': '',
                'icon': '',
                'color': '',
                'status': 'inconnu',
            },
        )
        try:
            app = next(
                item for item in self.models.get_launchpad_apps()
                if item['id'] == app_id
            )
            self.assertEqual(app['name'], 'custom')
            self.assertEqual(app['version'], '—')
            self.assertEqual(app['icon'], 'bi-app')
            self.assertEqual(app['color'], '#6c757d')
            self.assertEqual(app['status_label'], 'Inconnu')
            self.assertEqual(app['status_tone'], 'neutral')
        finally:
            self.models.delete_suite_app(app_id)

    def test_grid_is_the_default_home_mode(self):
        html = self._html()
        self.assertIn('<div class="homepage"', html)
        self.assertNotIn('homepage--launchpad', html)
        self.assertNotIn('launchpad-apps', html)

    def test_templates_compile(self):
        with self.app.app_context():
            for name in self.app.jinja_env.list_templates():
                self.app.jinja_env.get_template(name)

    def test_static_assets_are_versioned(self):
        html = self._html()
        self.assertRegex(html, r'/static/css/style\.css\?v=[0-9a-f]{12}')
        self.assertRegex(
            html, r'/static/css/suite-controls\.css\?v=[0-9a-f]{12}')
        self.assertRegex(html, r'/static/js/app\.js\?v=[0-9a-f]{12}')

    def test_static_asset_version_changes_with_content(self):
        import app as app_module

        with tempfile.TemporaryDirectory() as tmp:
            asset = os.path.join(tmp, 'theme.css')
            with open(asset, 'w', encoding='utf-8') as handle:
                handle.write('body { color: red; }')
            old_folder = app_module.app.static_folder
            app_module.app.static_folder = tmp
            try:
                with app_module.app.test_request_context():
                    first = app_module.static_asset('theme.css')
                    with open(asset, 'w', encoding='utf-8') as handle:
                        handle.write('body { color: blue; }')
                    second = app_module.static_asset('theme.css')
            finally:
                app_module.app.static_folder = old_folder
        self.assertNotEqual(first, second)

    def test_settings_modal_drops_the_removed_controls(self):
        page = self._html()
        self.assertIn('id="settingsModal"', page)
        self.assertNotIn('name="home_mode"', page)
        self.assertNotIn('name="refresh_interval"', page)
        self.assertNotIn('name="title"', page)
        self.assertNotIn('id="serviceModal"', page)
        self.assertNotIn('data-bs-target="#stWidgets"', page)
        self.assertNotIn('data-bs-target="#stServices"', page)
        self.assertNotIn('data-bs-target="#stIcons"', page)

    def test_home_mode_can_be_changed_from_settings(self):
        with self.app.test_client() as client:
            with client.session_transaction() as session:
                session['admin_logged_in'] = True
                session['admin_username'] = 'admin'
                session['admin_role'] = 'admin'
            response = client.put('/api/settings', json={'home_mode': 'launchpad'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('homepage--launchpad', self._html())

        with self.app.test_client() as client:
            with client.session_transaction() as session:
                session['admin_logged_in'] = True
                session['admin_username'] = 'admin'
                session['admin_role'] = 'admin'
            invalid = client.put('/api/settings', json={'home_mode': 'autre'})
        self.assertEqual(invalid.status_code, 400)

    def test_launchpad_mode_renders_native_apps(self):
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('class="homepage homepage--launchpad"', html)
        self.assertIn('class="launchpad-apps"', html)
        self.assertIn('class="launchpad-app-media"', html)
        self.assertIn('data-suite-app-id=', html)
        self.assertIn('class="launchpad-summary"', html)
        self.assertIn('data-launchpad-refresh', html)
        self.assertIn('data-launchpad-updated', html)
        self.assertIn('launchpad-app-status-label', html)
        self.assertIn('data-launchpad-update-bar', html)
        self.assertIn('data-launchpad-check-updates', html)
        self.assertIn('data-launchpad-command', html)
        self.assertIn('Sélectionne le texte puis copie-le avec Ctrl+C.', html)
        self.assertNotIn('data-launchpad-copy-command', html)
        self.assertIn('data-launchpad-favicon', html)
        self.assertIn('<i class="bi bi-activity"></i>', html)
        self.assertIn('data-launchpad-update-badge', html)
        self.assertIn('/api/suite/updates/gui', html)
        self.assertIn('Télécharger le lanceur GUI', html)
        self.assertIn(
            'Le navigateur ne peut pas démarrer le GUI à distance', html)
        self.assertIn('En ligne', html)
        self.assertIn('data-launchpad-version', html)
        self.assertEqual(html.count('launchpad-app-settings'), 1)
        self.assertIn('http://fabboard.test/parametres', html)
        self.assertIn('Paramètres', html)
        self.assertNotIn('gw-fabsuite', html)
        fabhome_id = next(
            app['id'] for app in self.models.get_suite_apps()
            if app['app_id'] == self.models.LAUNCHPAD_SELF_APP_ID
        )
        self.assertNotIn(f'data-suite-app-id="{fabhome_id}"', html)
        positions = [html.index(name) for name in (
            'Fabtrack', 'PretGo', 'FabBoard', 'FabInventory')]
        self.assertEqual(positions, sorted(positions))

    def test_launchpad_exposes_default_illustrations(self):
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('--launchpad-app-bg: url(', html)
        for app_id in ('fabtrack', 'pretgo', 'fabboard', 'fabinventory'):
            self.assertIn(f'/static/img/apps/{app_id}.webp', html)
            self.assertTrue(os.path.isfile(os.path.join(
                os.path.dirname(__file__), '..', 'static', 'img', 'apps',
                f'{app_id}.webp')))
        self.assertIn('--launchpad-app-bg-opacity: 0.2', html)
        self.assertIn('data-suite-app-key="pretgo"', html)
        self.assertIn('data-suite-app-custom="0"', html)
        self.assertIn('launchpad-app-media-image', html)

    def test_launchpad_exposes_default_vignette(self):
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('--launchpad-app-vignette: 0.8', html)

    def test_launchpad_vignette_follows_the_setting(self):
        self.models.update_setting('launchpad_vignette', '60', 1)
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('--launchpad-app-vignette: 0.6', html)

    def test_launchpad_exposes_default_visual_effects(self):
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('--launchpad-app-blur: 3px', html)
        self.assertIn('--launchpad-app-tint: 0.3', html)

    def test_launchpad_visual_effects_follow_the_settings(self):
        self.models.update_setting('launchpad_blur', '6', 1)
        self.models.update_setting('launchpad_tint', '22', 1)
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('--launchpad-app-blur: 6px', html)
        self.assertIn('--launchpad-app-tint: 0.22', html)

    def test_visual_effect_settings_are_clamped(self):
        self.assertEqual(self.models.clamp_suite_blur(99), 10)
        self.assertEqual(self.models.clamp_suite_blur(-1), 0)
        self.assertEqual(self.models.clamp_suite_blur('x'), 3)
        self.assertEqual(self.models.clamp_suite_tint(80), 50)
        self.assertEqual(self.models.clamp_suite_tint(-1), 0)
        self.assertEqual(self.models.clamp_suite_tint('x'), 30)

    def test_visual_effect_settings_are_saved_with_bounds_via_api(self):
        with self.app.test_client() as client:
            with client.session_transaction() as session:
                session['admin_logged_in'] = True
                session['admin_username'] = 'admin'
                session['admin_role'] = 'admin'
            response = client.put('/api/settings', json={
                'launchpad_blur': 99,
                'launchpad_tint': -4,
            })
        self.assertEqual(response.status_code, 200)
        settings = self.models.get_settings(1)
        self.assertEqual(settings['launchpad_blur'], '10')
        self.assertEqual(settings['launchpad_tint'], '0')

    def test_card_does_not_override_the_shared_media_effects(self):
        css_path = os.path.join(
            os.path.dirname(__file__), '..', 'static', 'css', 'style.css')
        with open(css_path, encoding='utf-8') as handle:
            css = handle.read().replace('\r\n', '\n')
        card_rule = css.split('.launchpad-app {', 1)[1].split('}', 1)[0]
        self.assertNotIn('--launchpad-app-blur', card_rule)
        self.assertNotIn('--launchpad-app-tint', card_rule)

    def test_mobile_layout_hides_the_illustration(self):
        css_path = os.path.join(
            os.path.dirname(__file__), '..', 'static', 'css', 'style.css')
        with open(css_path, encoding='utf-8') as handle:
            css = handle.read().replace('\r\n', '\n')
        mobile = css.rsplit('@media (max-width: 768px)', 1)[1]
        media_rule = mobile.split('.launchpad-app-media {', 1)[1].split('}', 1)[0]
        self.assertIn('display: none', media_rule)

    def test_vignette_is_clamped(self):
        self.assertEqual(self.models.clamp_suite_vignette(120), 80)
        self.assertEqual(self.models.clamp_suite_vignette(-5), 0)
        self.assertEqual(self.models.clamp_suite_vignette('x'), 80)

    def test_custom_background_and_opacity_are_rendered(self):
        self._set_background(
            'fabtrack', '/uploads/suite-bg/capture.png', 30)
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertIn('/uploads/suite-bg/capture.png', html)
        self.assertIn('--launchpad-app-bg-opacity: 0.3', html)
        self.assertIn('data-suite-app-custom="1"', html)

    def test_unsafe_background_path_falls_back_to_the_default(self):
        self._set_background(
            'fabtrack', '/uploads/suite-bg/../secret.png', 20)
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        self.assertNotIn('secret.png', html)
        self.assertIn('/static/img/apps/fabtrack.webp', html)

    def test_background_columns_exist_with_defaults(self):
        app = self._app('pretgo')
        self.assertEqual(app['background_url'], '')
        self.assertEqual(app['background_opacity'], 20)

    def test_background_columns_migrate_an_old_suite_apps_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old.db')
            conn = sqlite3.connect(path)
            conn.execute('''
                CREATE TABLE suite_apps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL UNIQUE,
                    app_id TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL DEFAULT '',
                    version TEXT NOT NULL DEFAULT '',
                    suite_version TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    icon TEXT NOT NULL DEFAULT 'bi-app',
                    color TEXT NOT NULL DEFAULT '#6c757d',
                    status TEXT NOT NULL DEFAULT 'unknown',
                    capabilities TEXT NOT NULL DEFAULT '[]',
                    widgets_json TEXT NOT NULL DEFAULT '[]',
                    notifications_endpoint TEXT NOT NULL DEFAULT '',
                    last_seen TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1
                )
            ''')
            conn.execute(
                "INSERT INTO suite_apps (url, app_id) VALUES ('http://old.test', 'old')")
            conn.commit()
            conn.close()

            old_path = self.models.DB_PATH
            self.models.DB_PATH = path
            try:
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                columns = [
                    row[1] for row in
                    conn.execute('PRAGMA table_info(suite_apps)')]
                migrated = conn.execute(
                    "SELECT background_url, background_opacity "
                    "FROM suite_apps WHERE app_id='old'").fetchone()
                conn.close()
            finally:
                self.models.DB_PATH = old_path

        self.assertIn('background_url', columns)
        self.assertIn('background_opacity', columns)
        self.assertEqual(migrated['background_url'], '')
        self.assertEqual(migrated['background_opacity'], 20)

    def test_existing_default_opacity_is_bumped_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old-1.11.db')
            old_path = self.models.DB_PATH
            self.models.DB_PATH = path
            try:
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.execute(
                    "INSERT INTO suite_apps (url, app_id, background_opacity) "
                    "VALUES ('http://default.test', 'default', 15)")
                conn.execute(
                    "INSERT INTO suite_apps (url, app_id, background_opacity) "
                    "VALUES ('http://custom.test', 'custom', 30)")
                conn.execute('PRAGMA user_version = 2026042801')
                conn.commit()
                conn.close()

                self.models.init_db()
                conn = sqlite3.connect(path)
                migrated = dict(conn.execute(
                    "SELECT app_id, background_opacity FROM suite_apps"))
                conn.execute(
                    "UPDATE suite_apps SET background_opacity=15 "
                    "WHERE app_id='custom'")
                conn.commit()
                conn.close()

                self.models.init_db()
                conn = sqlite3.connect(path)
                refreshed = dict(conn.execute(
                    "SELECT app_id, background_opacity FROM suite_apps"))
                conn.close()
            finally:
                self.models.DB_PATH = old_path

        self.assertEqual(migrated['default'], 20)
        self.assertEqual(migrated['custom'], 30)
        # La migration ne s'applique qu'une fois : un 15 % choisi ensuite
        # n'est plus réaligné.
        self.assertEqual(refreshed['custom'], 15)

    def test_existing_default_media_settings_are_realigned_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old-1.17.db')
            old_path = self.models.DB_PATH
            self.models.DB_PATH = path
            try:
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.execute(
                    "UPDATE settings SET value='45' "
                    "WHERE profile_id=1 AND key='launchpad_vignette'")
                conn.execute(
                    "UPDATE settings SET value='2' "
                    "WHERE profile_id=1 AND key='launchpad_blur'")
                # Voile déjà personnalisé : il doit survivre à l'alignement.
                conn.execute(
                    "UPDATE settings SET value='25' "
                    "WHERE profile_id=1 AND key='launchpad_tint'")
                conn.execute('PRAGMA user_version = 2026120301')
                conn.commit()
                conn.close()

                self.models.init_db()
                conn = sqlite3.connect(path)
                migrated = dict(conn.execute(
                    'SELECT key, value FROM settings WHERE profile_id=1'))
                conn.execute(
                    "UPDATE settings SET value='14' "
                    "WHERE profile_id=1 AND key='launchpad_tint'")
                conn.commit()
                conn.close()

                self.models.init_db()
                conn = sqlite3.connect(path)
                refreshed = dict(conn.execute(
                    'SELECT key, value FROM settings WHERE profile_id=1'))
                conn.close()
            finally:
                self.models.DB_PATH = old_path

        self.assertEqual(migrated['launchpad_vignette'], '80')
        self.assertEqual(migrated['launchpad_blur'], '3')
        self.assertEqual(migrated['launchpad_tint'], '25')
        # L'alignement ne s'applique qu'une fois : un 14 % choisi ensuite
        # reste en place.
        self.assertEqual(refreshed['launchpad_tint'], '14')
        self.assertEqual(refreshed['launchpad_vignette'], '80')

    def test_registering_again_keeps_the_custom_background(self):
        app = self._app('fabtrack')
        self.models.update_suite_app_background(
            app['id'], '/uploads/suite-bg/keep.png', 25)
        manifest = next(
            item for item in self.MANIFESTS if item['app'] == 'fabtrack')
        self.models.create_suite_app('http://fabtrack.test', manifest)
        refreshed = self._app('fabtrack')
        self.assertEqual(
            refreshed['background_url'], '/uploads/suite-bg/keep.png')
        self.assertEqual(refreshed['background_opacity'], 25)
        self.models.update_suite_app_background(refreshed['id'], '', 20)

    def test_settings_modal_drops_background_and_visual_controls(self):
        page = self._html()
        self.assertNotIn('data-app-bg-row', page)
        self.assertNotIn('data-app-bg-file', page)
        self.assertNotIn('data-app-bg-opacity', page)
        self.assertNotIn('name="launchpad_blur"', page)
        self.assertNotIn('data-launchpad-blur', page)
        self.assertNotIn('name="launchpad_tint"', page)
        self.assertNotIn('data-launchpad-tint', page)
        self.assertNotIn('name="launchpad_vignette"', page)

    def test_background_upload_requires_admin(self):
        app = self._app('fabtrack')
        response = self.client.post(
            f'/api/suite/apps/{app["id"]}/background',
            data={'file': (io.BytesIO(PNG_BYTES), 'capture.png')},
            content_type='multipart/form-data')
        self.assertEqual(response.status_code, 401)

    def test_background_upload_validates_the_file(self):
        app = self._app('fabtrack')
        client = self._admin_client()
        url = f'/api/suite/apps/{app["id"]}/background'

        wrong_format = client.post(
            url,
            data={'file': (io.BytesIO(b'<svg/>'), 'capture.svg')},
            content_type='multipart/form-data')
        self.assertEqual(wrong_format.status_code, 400)

        wrong_content = client.post(
            url,
            data={'file': (io.BytesIO(b'<svg/>'), 'capture.png')},
            content_type='multipart/form-data')
        self.assertEqual(wrong_content.status_code, 400)

        too_big = client.post(
            url,
            data={'file': (io.BytesIO(PNG_BYTES + b'0' * (2 * 1024 * 1024)),
                           'capture.png')},
            content_type='multipart/form-data')
        self.assertEqual(too_big.status_code, 413)

    def test_background_upload_and_delete_round_trip(self):
        app = self._app('pretgo')
        self.addCleanup(
            self.models.update_suite_app_background, app['id'], '', 20)
        client = self._admin_client()
        response = client.post(
            f'/api/suite/apps/{app["id"]}/background',
            data={'file': (io.BytesIO(PNG_BYTES), 'capture.png'),
                  'opacity': '25'},
            content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertTrue(payload['background_custom'])
        self.assertEqual(payload['background_opacity'], 25)
        self.assertTrue(
            payload['background_url'].startswith('/uploads/suite-bg/'))
        path = os.path.join(
            self._tmpdir, 'uploads', 'suite-bg',
            os.path.basename(payload['background_url']))
        self.assertTrue(os.path.isfile(path))

        clamped = client.put(
            f'/api/suite/apps/{app["id"]}/background',
            json={'opacity': 90})
        self.assertEqual(clamped.status_code, 200)
        self.assertEqual(clamped.get_json()['background_opacity'], 50)

        removed = client.delete(
            f'/api/suite/apps/{app["id"]}/background')
        self.assertEqual(removed.status_code, 200)
        removed_payload = removed.get_json()
        self.assertFalse(removed_payload['background_custom'])
        self.assertIn(
            '/static/img/apps/pretgo.webp', removed_payload['background_url'])
        self.assertFalse(os.path.isfile(path))

    def test_background_opacity_validation(self):
        app = self._app('fabboard')
        client = self._admin_client()
        url = f'/api/suite/apps/{app["id"]}/background'

        missing = client.put(url, json={})
        self.assertEqual(missing.status_code, 400)
        invalid = client.put(url, json={'opacity': 'nope'})
        self.assertEqual(invalid.status_code, 400)
        low = client.put(url, json={'opacity': -8})
        self.assertEqual(low.status_code, 200)
        self.assertEqual(low.get_json()['background_opacity'], 0)
        self.models.update_suite_app_background(app['id'], '', 20)

    def test_settings_modal_has_no_legacy_suite_tab(self):
        page = self._html()
        self.assertNotIn('data-bs-target="#stSuite"', page)
        self.assertNotIn('id="stSuite"', page)
        self.assertNotIn('id="suiteModal"', page)

    def test_settings_modal_has_no_fabboard_tab(self):
        page = self._html()
        self.assertNotIn('data-bs-target="#stFabBoard"', page)
        self.assertNotIn('id="stFabBoard"', page)
        self.assertNotIn('name="fabboard_url"', page)
        self.assertNotIn('name="fabboard_default_widget"', page)
        self.assertNotIn('id="addFabBoardShortcut"', page)
        self.assertNotIn('id="openFabBoardFullscreen"', page)

    def test_favicon_candidates_reads_declared_icon(self):
        import routes.favicon as favicon

        payload = (
            b'<link rel="icon" href="/static/img/favicon.png" sizes="32x32">'
            b'<link rel="apple-touch-icon" href="https://cdn.test/icon.png">'
        )
        response = MagicMock()
        response.__enter__.return_value.geturl.return_value = 'http://fabboard.test/'
        response.__enter__.return_value.read.return_value = payload
        with patch.object(favicon, 'urlopen', return_value=response):
            urls = favicon.favicon_urls('http://fabboard.test')

        self.assertEqual(urls, [
            'https://cdn.test/icon.png',
            'http://fabboard.test/static/img/favicon.png',
            'http://fabboard.test/favicon.ico',
            'http://fabboard.test/apple-touch-icon.png',
        ])

    def test_favicon_candidates_reject_non_http_urls(self):
        import routes.favicon as favicon

        payload = (
            b'<link rel="icon" href="file:///etc/passwd">'
            b'<link rel="icon" href="data:image/png;base64,AAAA">'
        )
        response = MagicMock()
        response.__enter__.return_value.geturl.return_value = 'http://fabboard.test/'
        response.__enter__.return_value.read.return_value = payload
        with patch.object(favicon, 'urlopen', return_value=response):
            urls = favicon.favicon_urls(
                'http://fabboard.test', include_fallbacks=False)

        self.assertEqual(urls, [])
        self.assertEqual(favicon.favicon_urls('file:///etc/passwd'), [])
        self.assertIsNone(favicon.fetch_image('file:///etc/passwd'))

    def test_app_favicon_is_proxied_and_cached(self):
        import routes.api_suite as api_suite

        api_suite._reset_favicon_cache()
        self.addCleanup(api_suite._reset_favicon_cache)
        app = next(
            app for app in self.models.get_suite_apps()
            if app['app_id'] == 'fabboard'
        )
        image = (b'\x89PNG\r\n\x1a\nfavicon', 'image/png')
        with patch.object(
            api_suite, '_load_app_favicon', return_value=image
        ) as load:
            first = self.client.get(f'/api/suite/apps/{app["id"]}/favicon')
            second = self.client.get(f'/api/suite/apps/{app["id"]}/favicon')

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.mimetype, 'image/png')
        self.assertEqual(first.data, image[0])
        self.assertEqual(first.headers['Cache-Control'], 'private, max-age=300')
        self.assertEqual(second.status_code, 200)
        self.assertEqual(load.call_count, 1)

    def test_app_favicon_returns_404_without_icon(self):
        import routes.api_suite as api_suite

        api_suite._reset_favicon_cache()
        self.addCleanup(api_suite._reset_favicon_cache)
        app = next(
            app for app in self.models.get_suite_apps()
            if app['app_id'] == 'fabtrack'
        )
        with patch.object(api_suite, '_load_app_favicon', return_value=None):
            response = self.client.get(f'/api/suite/apps/{app["id"]}/favicon')

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers['Cache-Control'], 'private, max-age=300')

    def test_command_is_plain_text_matching_gui_launcher(self):
        import routes.api_suite as api_suite

        self.models.update_setting('home_mode', 'launchpad', 1)
        page = self._html()
        match = re.search(
            r'<pre class="launchpad-command-text"[^>]*>(.*?)</pre>',
            page,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        self.assertEqual(
            html.unescape(match.group(1)),
            api_suite.gui_launcher_command(),
        )
        # La commande reste du texte : aucun bouton de copie automatique.
        self.assertNotIn('data-launchpad-copy-command', page)

    def _releases(self, overrides=None, bodies=None, html_urls=None):
        versions = {
            manifest['app']: manifest['version']
            for manifest in self.MANIFESTS
        }
        versions.update(overrides or {})
        releases = []
        for app, version in versions.items():
            release = {
                'tag_name': f"{app}-v{version}",
                'draft': False,
                'prerelease': False,
            }
            if bodies and app in bodies:
                release['body'] = bodies[app]
            if html_urls and app in html_urls:
                release['html_url'] = html_urls[app]
            releases.append(release)
        return releases

    def test_release_url_uses_github_html_url(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        html_url = (
            'https://github.com/fablabloritz-coder/Fablab-Suite/'
            'releases/tag/fabtrack-v2.15.0?source=github'
        )
        releases = self._releases(
            {'fabtrack': '2.15.0'}, html_urls={'fabtrack': html_url})
        with patch.object(
            api_suite, '_fetch_github_releases', return_value=releases
        ) as fetch:
            response = self.client.get('/api/suite/updates?refresh=1')

        self.assertEqual(response.status_code, 200)
        apps = {app['app_id']: app for app in response.get_json()['apps']}
        self.assertEqual(apps['fabtrack']['release_url'], html_url)
        self.assertEqual(fetch.call_count, 1)

    def test_unknown_release_metadata_is_empty(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        with patch.object(
            api_suite, '_fetch_github_releases', return_value=[]
        ):
            response = self.client.get('/api/suite/updates?refresh=1')

        self.assertEqual(response.status_code, 200)
        apps = {app['app_id']: app for app in response.get_json()['apps']}
        self.assertEqual(apps['fabtrack']['release_url'], '')
        self.assertEqual(apps['fabtrack']['release_excerpt'], '')

    def test_launchpad_release_panel_is_hidden_without_updates(self):
        self.models.update_setting('home_mode', 'launchpad', 1)
        html = self._html()
        panel = re.search(
            r'<section class="launchpad-releases".*?</section>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(panel)
        panel_html = panel.group(0)
        self.assertIn('data-launchpad-release-notes hidden', panel_html)
        self.assertNotIn('data-launchpad-command', panel_html)
        self.assertEqual(len(re.findall(r'data-launchpad-command', html)), 1)

    def test_release_links_and_excerpt_are_safe(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        body = (
            '<p>' + ('Alerte de stock. ' * 24)
            + '</p><script>alert(1)</script>'
        )
        releases = self._releases(
            {'fabtrack': '2.15.0'}, bodies={'fabtrack': body})
        with patch.object(
            api_suite, '_fetch_github_releases', return_value=releases
        ):
            response = self.client.get('/api/suite/updates?refresh=1')

        apps = {app['app_id']: app for app in response.get_json()['apps']}
        excerpt = apps['fabtrack']['release_excerpt']
        self.assertLessEqual(len(excerpt), 240)
        self.assertTrue(excerpt.endswith('…'))
        self.assertNotRegex(excerpt, r'<[^>]+>')
        self.assertNotIn('alert(1)', excerpt)

        self.models.update_setting('home_mode', 'launchpad', 1)
        panel = re.search(
            r'<section class="launchpad-releases".*?</section>',
            self._html(),
            re.DOTALL,
        )
        self.assertIsNotNone(panel)
        panel_html = panel.group(0)
        self.assertIn('target="_blank"', panel_html)
        self.assertIn('rel="noopener noreferrer"', panel_html)

    def test_updates_are_compared_to_github_releases(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        releases = self._releases({'fabtrack': '2.15.0', 'pretgo': '1.12.0'})
        # L'API GitHub ne trie pas les releases par version : la plus haute
        # version publiée doit gagner, pas la première rencontrée.
        releases = [
            {'tag_name': 'fabtrack-v2.9.4', 'draft': False, 'prerelease': False},
        ] + releases

        with patch.object(api_suite, '_fetch_github_releases', return_value=releases):
            response = self.client.get('/api/suite/updates?refresh=1')

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['status'], 'update_available')
        self.assertEqual(payload['label'], '2 mises à jour disponibles')
        apps = {app['app_id']: app for app in payload['apps']}
        self.assertEqual(apps['fabtrack']['latest'], '2.15.0')
        self.assertEqual(apps['fabtrack']['status'], 'update_available')
        self.assertEqual(apps['pretgo']['status'], 'update_available')
        self.assertIn('fabhome', apps)
        self.assertEqual(apps['fabhome']['status'], 'up_to_date')
        self.assertEqual(apps['fabhome']['installed'], api_suite.APP_VERSION)
        self.assertEqual(response.headers.get('Cache-Control'), 'no-store')

    def test_fabhome_release_is_shown_without_a_launchpad_card(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        parts = [int(part) for part in api_suite.APP_VERSION.split('.')]
        latest = f'{parts[0]}.{parts[1] + 1}.0'
        release_url = (
            'https://github.com/fablabloritz-coder/Fablab-Suite/'
            f'releases/tag/fabhome-v{latest}'
        )
        releases = self._releases(
            {'fabhome': latest},
            bodies={'fabhome': '<p>Mise à jour de FabHome.</p>'},
            html_urls={'fabhome': release_url},
        )
        with patch.object(
            api_suite, '_fetch_github_releases', return_value=releases
        ):
            response = self.client.get('/api/suite/updates?refresh=1')

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        apps = {app['app_id']: app for app in payload['apps']}
        self.assertEqual(payload['label'], '1 mise à jour disponible')
        self.assertEqual(apps['fabhome']['installed'], api_suite.APP_VERSION)
        self.assertEqual(apps['fabhome']['latest'], latest)
        self.assertEqual(apps['fabhome']['status'], 'update_available')
        self.assertEqual(apps['fabhome']['release_url'], release_url)
        self.assertIn('FabHome', apps['fabhome']['release_excerpt'])

        self.models.update_setting('home_mode', 'launchpad', 1)
        page = self._html()
        self.assertNotIn(
            f'data-suite-app-id="{apps["fabhome"]["id"]}"', page)

    def test_updates_report_suite_up_to_date(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        with patch.object(
            api_suite, '_fetch_github_releases', return_value=self._releases()
        ):
            response = self.client.get('/api/suite/updates?refresh=1')

        payload = response.get_json()
        self.assertEqual(payload['status'], 'up_to_date')
        self.assertEqual(payload['label'], 'Suite à jour')
        self.assertTrue(all(
            app['status'] == 'up_to_date' for app in payload['apps']))

    def test_update_cache_keeps_the_github_check_time(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        with patch.object(
            api_suite, '_fetch_github_releases', return_value=self._releases()
        ) as fetch:
            first = self.client.get('/api/suite/updates?refresh=1').get_json()
            second = self.client.get('/api/suite/updates').get_json()

        self.assertEqual(fetch.call_count, 1)
        self.assertTrue(first['checked_at'])
        self.assertEqual(first['checked_at'], second['checked_at'])

    def test_updates_network_failure_is_reported_without_http_error(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        with patch.object(
            api_suite, '_fetch_github_releases', side_effect=OSError('offline')
        ):
            response = self.client.get('/api/suite/updates?refresh=1')

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['status'], 'unknown')
        self.assertEqual(payload['label'], 'Vérification impossible')
        self.assertTrue(payload['error'])
        self.assertTrue(all(
            app['status'] == 'unknown' for app in payload['apps']))

    def test_version_key_compares_numbers_not_strings(self):
        import routes.api_suite as api_suite

        self.assertGreater(
            api_suite._version_key('2.14.0'),
            api_suite._version_key('2.9.4'),
        )
        self.assertEqual(api_suite._version_key('v1.7.4'), (1, 7, 4))

    def test_gui_download_forces_latest_version(self):
        import routes.api_suite as api_suite

        response = self.client.get('/api/suite/updates/gui')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'application/octet-stream')
        self.assertIn(
            'filename="FabSuite-GUI-Update.cmd"',
            response.headers.get('Content-Disposition', ''),
        )
        script = response.get_data(as_text=True)
        self.assertIn(api_suite.gui_launcher_command(), script)
        self.assertIn('run_fabsuite_ssh.ps1', script)
        self.assertIn('-Update', script)
        self.assertIn(
            f'raw.githubusercontent.com/{api_suite.GITHUB_REPOSITORY}/main/',
            script,
        )
        self.assertEqual(response.headers.get('Cache-Control'), 'no-store')

    def test_fabsuite_widget_is_no_longer_offered(self):
        html = self._html()
        self.assertNotIn('<option value="fabsuite"', html)
        self.assertNotIn('widgetConfigFabsuite', html)

    def test_legacy_fabsuite_widget_still_renders_and_updates(self):
        wid = self.models.create_grid_widget(1, 'fabsuite', grid_row=0, grid_col=0)
        try:
            self.assertIn('gw-fabsuite', self._html())
            with self.app.test_client() as client:
                with client.session_transaction() as session:
                    session['admin_logged_in'] = True
                    session['admin_username'] = 'admin'
                    session['admin_role'] = 'admin'
                response = client.put(
                    f'/api/grid-widgets/{wid}', json={'type': 'fabsuite'})
            self.assertEqual(response.status_code, 200)
        finally:
            self.models.delete_grid_widget(wid)

    def test_launchpad_hides_legacy_suite_widget_and_single_page_tab(self):
        wid = self.models.create_grid_widget(1, 'fabsuite', grid_row=0, grid_col=0)
        try:
            self.models.update_setting('home_mode', 'launchpad', 1)
            html = self._html()
            self.assertNotIn('gw-fabsuite', html)
            self.assertNotIn('class="page-tabs"', html)
            self.assertIn('launchpad-section-head', html)
            # Les deux titres remplacent le slogan « Ta FabSuite. ».
            self.assertNotIn('Ta FabSuite.', html)
            self.assertIn('Applications FabSuite</h2>', html)
            self.assertIn('<span>Mon tableau de bord</span>', html)
        finally:
            self.models.update_setting('home_mode', 'grid', 1)
            self.models.delete_grid_widget(wid)

    def _suite_slot(self):
        """Ancien widget FabSuite en (2,0) et une note juste au-dessus."""
        suite = self.models.create_grid_widget(
            1, 'fabsuite', grid_row=2, grid_col=0)
        note = self.models.create_grid_widget(
            1, 'note', {'text': 'Invité'}, grid_row=1, grid_col=0)
        self.addCleanup(self.models.delete_grid_widget, suite)
        self.addCleanup(self.models.delete_grid_widget, note)
        return suite, note

    def _overlapping_cells(self, widget_ids):
        """Cases de la page 1 occupées par plusieurs des cartes données."""
        owners = {}
        for widget in self.models.get_grid_widgets(1):
            if widget['id'] not in widget_ids or widget['grid_row'] < 0:
                continue
            for row in range(widget['grid_row'],
                             widget['grid_row'] + (widget.get('row_span') or 1)):
                for col in range(widget['grid_col'],
                                 widget['grid_col'] + (widget.get('col_span') or 1)):
                    owners.setdefault((row, col), []).append(widget['id'])
        return {cell: ids for cell, ids in owners.items() if len(ids) > 1}

    def test_launchpad_frees_the_hidden_suite_widget_slot(self):
        # L'ancien widget FabSuite n'est pas rendu en launchpad : sa place doit
        # accueillir une autre carte sans jamais superposer deux cartes.
        suite, note = self._suite_slot()
        self.models.update_setting('home_mode', 'launchpad', 1)
        response = self._admin_client().post(
            f'/api/grid-widgets/{note}/move',
            json={'grid_row': 2, 'grid_col': 0})
        self.assertEqual(response.status_code, 200,
                         response.get_data(as_text=True))
        self.assertEqual(self.models.get_grid_widget(note)['grid_row'], 2)
        self.assertEqual(self.models.get_grid_widget(suite)['grid_row'], -1)
        self.assertEqual(self._overlapping_cells({suite, note}), {})

    def test_grid_mode_keeps_the_suite_widget_slot_reserved(self):
        # En mode grille le widget est rendu : sa place reste réservée.
        suite, note = self._suite_slot()
        response = self._admin_client().post(
            f'/api/grid-widgets/{note}/move',
            json={'grid_row': 2, 'grid_col': 0})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.models.get_grid_widget(suite)['grid_row'], 2)
        self.assertEqual(self.models.get_grid_widget(note)['grid_row'], 1)
        self.assertEqual(self._overlapping_cells({suite, note}), {})

    def test_other_cards_keep_the_suite_widget_placed(self):
        # Une autre carte occupe aussi la place demandée : on refuse sans
        # déplacer l'ancien widget, qui garde sa position.
        suite, note = self._suite_slot()
        other = self.models.create_grid_widget(
            1, 'note', {'text': 'Voisin'}, grid_row=2, grid_col=1)
        self.addCleanup(self.models.delete_grid_widget, other)
        self.models.update_setting('home_mode', 'launchpad', 1)
        response = self._admin_client().put(
            f'/api/grid-widgets/{note}',
            json={'grid_row': 2, 'grid_col': 0, 'col_span': 2})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.models.get_grid_widget(suite)['grid_row'], 2)
        self.assertEqual(self.models.get_grid_widget(note)['grid_row'], 1)
        self.assertEqual(self._overlapping_cells({suite, note, other}), {})

    def test_manifest_refresh_keeps_registered_app_id(self):
        app_id = self.models.create_suite_app(
            'http://custom.test',
            {
                'app': 'custom',
                'name': 'Custom',
                'version': '1.0.0',
                'status': 'running',
            },
        )
        try:
            self.models.update_suite_app_manifest(app_id, {
                'app': 'fabhome',
                'name': 'Custom',
                'version': '1.2.3',
                'status': 'running',
            })
            app = self.models.get_suite_app(app_id)
            self.assertEqual(app['app_id'], 'custom')
            self.assertEqual(app['version'], '1.2.3')
        finally:
            self.models.delete_suite_app(app_id)

    def test_manifest_refresh_updates_installed_version(self):
        import routes.api_suite as api_suite

        original = next(
            manifest for manifest in self.MANIFESTS
            if manifest['app'] == 'fabtrack')
        fabtrack = next(
            app for app in self.models.get_suite_apps()
            if app['app_id'] == 'fabtrack')

        def fake_manifest(url):
            manifest = dict(next(
                item for item in self.MANIFESTS
                if url.rstrip('/').endswith(item['app'] + '.test')))
            if manifest['app'] == 'fabtrack':
                manifest['version'] = '9.9.9'
            return manifest

        try:
            with patch.object(
                api_suite, '_fetch_manifest', side_effect=fake_manifest
            ):
                response = self.client.post('/api/suite/apps/refresh')
            self.assertEqual(response.status_code, 200)
            refreshed = next(
                app for app in self.models.get_suite_apps()
                if app['app_id'] == 'fabtrack')
            self.assertEqual(refreshed['version'], '9.9.9')
        finally:
            self.models.update_suite_app_manifest(fabtrack['id'], original)

    def test_manifest_refresh_skips_fabhome_self_app(self):
        import routes.api_suite as api_suite

        self_app = next(
            app for app in self.models.get_suite_apps()
            if app['app_id'] == self.models.LAUNCHPAD_SELF_APP_ID)
        called = []

        def fake_manifest(url):
            called.append(url)
            return next(
                item for item in self.MANIFESTS
                if url.rstrip('/').endswith(item['app'] + '.test'))

        with patch.object(
            api_suite, '_fetch_manifest', side_effect=fake_manifest
        ):
            response = self.client.post('/api/suite/apps/refresh')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(called)
        self.assertNotIn(self_app['url'], called)

    def test_invalid_home_mode_falls_back_to_grid(self):
        self.models.update_setting('home_mode', 'autre', 1)
        html = self._html()
        self.assertIn('<div class="homepage"', html)
        self.assertNotIn('homepage--launchpad', html)

    def test_verification_manuelle_bypass_le_cache_de_cinq_minutes(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        with patch.object(
            api_suite, '_fetch_github_releases',
            return_value=self._releases(),
        ) as fetch:
            first = self.client.get(
                '/api/suite/updates?refresh=1').get_json()
            second = self.client.get(
                '/api/suite/updates?refresh=1').get_json()

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(first['label'], 'Suite à jour')
        self.assertEqual(second['label'], 'Suite à jour')

    def test_relecture_des_manifestes_leve_le_faux_positif_apres_maj(self):
        import routes.api_suite as api_suite

        api_suite._reset_updates_cache()
        self.addCleanup(api_suite._reset_updates_cache)
        app = self._app('fabtrack')
        original = dict(app)
        # Après une mise à jour par le GUI, les apps tournent en 2.99.0 mais
        # FabHome garde la version de la dernière annonce (2.x installée).
        new_version = '2.99.0'
        refreshed_manifest = {
            'app': 'fabtrack',
            'name': original['name'],
            'version': new_version,
            'suite_version': original['suite_version'],
            'description': original['description'],
            'icon': original['icon'],
            'color': original['color'],
            'status': 'running',
        }

        def fake_manifest(url):
            if url.rstrip('/').endswith('fabtrack.test'):
                return refreshed_manifest
            raise OSError('hors ligne')

        try:
            with patch.object(
                api_suite, '_fetch_github_releases',
                return_value=self._releases({'fabtrack': new_version}),
            ):
                before = self.client.get(
                    '/api/suite/updates?refresh=1').get_json()
                before_apps = {
                    item['app_id']: item for item in before['apps']}
                self.assertEqual(
                    before_apps['fabtrack']['status'], 'update_available')

                with patch.object(
                    api_suite, '_fetch_manifest',
                    side_effect=fake_manifest,
                ):
                    response = self.client.post('/api/suite/apps/refresh')
                self.assertEqual(response.status_code, 200)

                after = self.client.get(
                    '/api/suite/updates?refresh=1').get_json()
                after_apps = {
                    item['app_id']: item for item in after['apps']}
                self.assertEqual(
                    after_apps['fabtrack']['installed'], new_version)
                self.assertEqual(
                    after_apps['fabtrack']['status'], 'up_to_date')
        finally:
            self.models.create_suite_app(
                original['url'], {
                    'app': original['app_id'],
                    'name': original['name'],
                    'version': original['version'],
                    'suite_version': original['suite_version'],
                    'description': original['description'],
                    'icon': original['icon'],
                    'color': original['color'],
                    'status': 'running',
                })


if __name__ == '__main__':
    unittest.main()
