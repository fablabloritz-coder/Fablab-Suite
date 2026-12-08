"""Garde-fous : l'icône maison de P39 a été retirée et ne doit pas revenir.

Ces tests échouent si la barre de navigation, le tableau de bord TV ou le nom
de fenêtre FabHome réintroduisent le retour ajouté puis retiré.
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


class SuiteHomeIconRemovedTests(unittest.TestCase):
    def test_aucune_icone_maison_dans_les_quatre_applications(self):
        for name, folder in APPS.items():
            with self.subTest(app=name):
                body = (folder / 'templates' / 'base.html').read_text(
                    encoding='utf-8')
                for marqueur in (
                    'fabsuite-home-link',
                    'fabsuiteHomeLink',
                    'FABSUITE_HOME_URL',
                ):
                    self.assertNotIn(marqueur, body)
                css = (folder / 'static' / 'css' / 'style.css').read_text(
                    encoding='utf-8')
                self.assertNotIn('fabsuite-home-link', css)
                self.assertFalse(
                    (folder / 'static' / 'js' /
                     'fabsuite-home-link.js').exists(),
                    'le script du retour ne doit plus être livré')

    def test_le_dashboard_tv_n_a_plus_de_bouton_flottant(self):
        dashboard = (APPS['fabboard'] / 'templates' /
                     'dashboard.html').read_text(encoding='utf-8')
        self.assertNotIn('dashboard-home-link', dashboard)
        self.assertNotIn('fabsuiteHomeLink', dashboard)
        css = (APPS['fabboard'] / 'static' / 'css' /
               'dashboard.css').read_text(encoding='utf-8')
        self.assertNotIn('.dashboard-home-link', css)

    def test_fabhome_ne_nomme_plus_sa_fenetre(self):
        for template in ('base.html', 'launcher.html'):
            body = (ROOT / 'FabHome' / 'templates' / template).read_text(
                encoding='utf-8')
            self.assertNotIn('_suite_window', body)
        self.assertFalse(
            (ROOT / 'FabHome' / 'templates' / '_suite_window.html').exists())

    def test_aucun_port_fabhome_injecte_dans_les_applications(self):
        for name, folder in APPS.items():
            with self.subTest(app=name):
                compose = (folder / 'docker-compose.yml').read_text(
                    encoding='utf-8')
                self.assertNotIn('FABHOME_PORT', compose)
                app_py = (folder / 'app.py').read_text(encoding='utf-8')
                self.assertNotIn('FABHOME_PORT', app_py)
        racine = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertNotIn('FABHOME_PORT: ${', racine)
        self.assertEqual(racine.count('FABHOME_PORT'), 1)


if __name__ == '__main__':
    unittest.main()
