"""Garde-fous du retour discret vers FabHome depuis les applications.

Chaque barre de navigation expose un lien nommé vers la fenêtre FabHome, et
FabHome publie son nom de fenêtre et son origine aux applications de la suite.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = {
    'fabtrack': ROOT / 'Fabtrack',
    'pretgo': ROOT / 'PretGo',
    'fabboard': ROOT / 'FabBoard',
    'fabinventory': ROOT / 'FabInventory' / 'FabInventory',
}


class FabSuiteHomeLinkTests(unittest.TestCase):
    def test_chaque_application_expose_un_retour_discret(self):
        for name, folder in APPS.items():
            with self.subTest(app=name):
                body = (folder / 'templates' / 'base.html').read_text(
                    encoding='utf-8')
                self.assertIn('id="fabsuiteHomeLink"', body)
                self.assertIn('target="fabsuite-fabhome"', body)
                self.assertIn('data-fabsuite-home-port=', body)
                self.assertIn('title="Retour au lanceur FabHome"', body)
                self.assertIn('aria-label="Retour au lanceur FabHome"', body)
                self.assertIn('bi-house-door-fill', body)
                self.assertIn('js/fabsuite-home-link.js', body)

    def test_le_script_est_identique_dans_les_quatre_applications(self):
        scripts = {
            name: (folder / 'static' / 'js' /
                   'fabsuite-home-link.js').read_text(encoding='utf-8')
            for name, folder in APPS.items()
        }
        self.assertEqual(len(set(scripts.values())), 1)
        script = next(iter(scripts.values()))
        self.assertIn("var HOME_WINDOW = 'fabsuite-fabhome';", script)
        self.assertIn('window.open(link.href, HOME_WINDOW', script)
        self.assertIn("window.opener.location.href = link.href", script)
        self.assertIn("window.sessionStorage.setItem(OPENED_KEY, '1')", script)
        self.assertIn("window.sessionStorage.getItem(OPENED_KEY)", script)
        self.assertNotIn("document.referrer", script)
        self.assertIn("document.cookie", script)
        self.assertIn("var port = link.getAttribute('data-fabsuite-home-port')",
                      script)

    def test_le_retour_ne_recouvre_pas_le_nom_et_reste_focusable(self):
        for name, folder in APPS.items():
            with self.subTest(app=name):
                css = (folder / 'static' / 'css' / 'style.css').read_text(
                    encoding='utf-8')
                self.assertNotIn('inset: 0 -4px', css)
                self.assertIn('outline: 2px solid currentColor', css)

    def test_fabhome_nomme_sa_fenetre_et_publie_son_origine(self):
        include = (ROOT / 'FabHome' / 'templates' /
                   '_suite_window.html').read_text(encoding='utf-8')
        self.assertIn("window.name = 'fabsuite-fabhome'", include)
        self.assertIn("document.cookie = 'fabsuite_home='", include)
        for template in ('base.html', 'launcher.html'):
            body = (ROOT / 'FabHome' / 'templates' / template).read_text(
                encoding='utf-8')
            self.assertIn("{% include '_suite_window.html' %}", body)

    def test_les_compose_autonomes_connaissent_le_port_fabhome(self):
        for name, folder in APPS.items():
            with self.subTest(app=name):
                compose = (folder / 'docker-compose.yml').read_text(
                    encoding='utf-8')
                self.assertIn('FABHOME_PORT', compose)

    def test_le_dashboard_fabboard_garde_un_acces_sans_navbar(self):
        dashboard = (APPS['fabboard'] / 'templates' /
                     'dashboard.html').read_text(encoding='utf-8')
        self.assertIn('class="btn btn-sm btn-outline-light '
                      'dashboard-home-link"', dashboard)
        self.assertIn('id="fabsuiteHomeLink"', dashboard)
        css = (APPS['fabboard'] / 'static' / 'css' /
               'dashboard.css').read_text(encoding='utf-8')
        self.assertIn('.dashboard-home-link', css)
        self.assertIn('z-index: 900;', css)
        self.assertIn('outline: 2px solid #f8f9fa', css)


if __name__ == '__main__':
    unittest.main()
