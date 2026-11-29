"""Tests FabHome : launchpad FabSuite et flag home_mode."""

import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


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

    def _html(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_launchpad_apps_are_ordered_by_product(self):
        apps = self.models.get_launchpad_apps()
        self.assertEqual(
            [app['app_id'] for app in apps],
            list(self.models.LAUNCHPAD_APP_ORDER),
        )
        self.assertEqual(
            sum(1 for app in apps if app['status'] == 'running'),
            4,
        )

    def test_launchpad_status_is_normalized(self):
        apps = {app['app_id']: app for app in self.models.get_launchpad_apps()}
        self.assertEqual(apps['fabtrack']['status_label'], 'Attention')
        self.assertEqual(apps['fabtrack']['status_tone'], 'warning')
        self.assertEqual(apps['fabhome']['status_label'], 'En ligne')
        self.assertEqual(apps['fabhome']['status_tone'], 'success')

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
                ['fabhome', 'fabtrack', 'pretgo', 'fabinventory'],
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

    def test_home_mode_selector_renders(self):
        html = self._html()
        self.assertIn('name="home_mode"', html)
        self.assertIn('value="grid" selected', html)
        self.assertIn('value="launchpad"', html)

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
        self.assertIn('data-suite-app-id=', html)
        self.assertIn('class="launchpad-summary"', html)
        self.assertIn('data-launchpad-refresh', html)
        self.assertIn('data-launchpad-updated', html)
        self.assertIn('launchpad-app-status-label', html)
        self.assertIn('En ligne', html)
        self.assertNotIn('gw-fabsuite', html)
        positions = [html.index(name) for name in (
            'FabHome', 'Fabtrack', 'PretGo', 'FabBoard', 'FabInventory')]
        self.assertEqual(positions, sorted(positions))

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

    def test_invalid_home_mode_falls_back_to_grid(self):
        self.models.update_setting('home_mode', 'autre', 1)
        html = self._html()
        self.assertIn('<div class="homepage"', html)
        self.assertNotIn('homepage--launchpad', html)


if __name__ == '__main__':
    unittest.main()
