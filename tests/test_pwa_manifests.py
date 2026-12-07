"""Garde-fous PWA des cinq applications FabSuite.

Chaque app sert un manifeste ``manifest.webmanifest`` avec un affichage
``standalone`` (jamais ``fullscreen``) et deux icônes PNG aux dimensions
annoncées. FabHome nomme aussi les fenêtres des apps pour qu'un second clic
réutilise l'onglet existant.
"""

import json
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

APPS = {
    'fabhome': ROOT / 'FabHome',
    'fabtrack': ROOT / 'Fabtrack',
    'pretgo': ROOT / 'PretGo',
    'fabboard': ROOT / 'FabBoard',
    'fabinventory': ROOT / 'FabInventory' / 'FabInventory',
}
MANIFESTS = {name: folder / 'static' / 'manifest.webmanifest'
             for name, folder in APPS.items()}
BASE_TEMPLATES = {
    'fabhome': [APPS['fabhome'] / 'templates' / 'base.html',
                APPS['fabhome'] / 'templates' / 'launcher.html'],
    'fabtrack': [APPS['fabtrack'] / 'templates' / 'base.html'],
    'pretgo': [APPS['pretgo'] / 'templates' / 'base.html'],
    'fabboard': [APPS['fabboard'] / 'templates' / 'base.html'],
    'fabinventory': [APPS['fabinventory'] / 'templates' / 'base.html'],
}
REQUIRED_FIELDS = ('name', 'short_name', 'start_url', 'scope',
                   'display', 'theme_color', 'background_color', 'icons')
REQUIRED_SIZES = {'192x192', '512x512'}


def png_size(path):
    """Dimensions d'un PNG sans dépendance externe."""
    data = Path(path).read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise AssertionError(f'{path} n\'est pas un PNG')
    width, height = struct.unpack('>II', data[16:24])
    return width, height


class PwaManifestTests(unittest.TestCase):
    def test_les_cinq_manifestes_existent(self):
        for name, path in MANIFESTS.items():
            with self.subTest(app=name):
                self.assertTrue(path.is_file(), f'manifeste absent : {path}')

    def test_les_champs_attendus_sont_presents(self):
        for name, path in MANIFESTS.items():
            with self.subTest(app=name):
                data = json.loads(path.read_text(encoding='utf-8'))
                for field in REQUIRED_FIELDS:
                    self.assertIn(field, data, f'{name}: champ {field} absent')
                self.assertEqual(data['start_url'], '/')
                self.assertEqual(data['scope'], '/')
                self.assertTrue(data['name'].strip())
                self.assertTrue(data['short_name'].strip())

    def test_display_standalone_et_jamais_fullscreen(self):
        for name, path in MANIFESTS.items():
            with self.subTest(app=name):
                texte = path.read_text(encoding='utf-8')
                data = json.loads(texte)
                self.assertEqual(data['display'], 'standalone')
                self.assertNotIn('fullscreen', texte)

    def test_icones_192_et_512_presentes_et_au_bon_format(self):
        for name, path in MANIFESTS.items():
            with self.subTest(app=name):
                data = json.loads(path.read_text(encoding='utf-8'))
                par_taille = {icon.get('sizes'): icon for icon in data['icons']}
                self.assertTrue(
                    REQUIRED_SIZES.issubset(par_taille),
                    f'{name}: icônes manquantes {REQUIRED_SIZES - set(par_taille)}')
                for taille in REQUIRED_SIZES:
                    icon = par_taille[taille]
                    self.assertEqual(icon.get('type'), 'image/png')
                    src = icon['src'].lstrip('/')
                    fichier = APPS[name] / src
                    self.assertTrue(fichier.is_file(), f'icône absente : {fichier}')
                    self.assertEqual(
                        png_size(fichier),
                        tuple(int(part) for part in taille.split('x')),
                        f'{name}: {fichier.name} ne fait pas {taille}')

    def test_chaque_gabarit_lie_le_manifeste_et_theme_color(self):
        for name, templates in BASE_TEMPLATES.items():
            for template in templates:
                with self.subTest(app=name, template=template.name):
                    texte = template.read_text(encoding='utf-8')
                    self.assertIn('rel="manifest"', texte)
                    self.assertIn('manifest.webmanifest', texte)
                    self.assertIn('name="theme-color"', texte)

    def test_fabhome_nomme_les_fenetres_des_apps(self):
        card = (APPS['fabhome'] / 'templates' / '_tool_card.html').read_text(
            encoding='utf-8')
        lien = re.search(
            r'<a class="launchpad-app-link".*?</a>', card, re.S).group(0)
        self.assertIn('target="fabsuite-{{ tool.app_id }}"', lien)
        self.assertNotIn('noopener', lien)

        launcher = (APPS['fabhome'] / 'templates' / 'launcher.html').read_text(
            encoding='utf-8')
        self.assertIn('target="fabsuite-pretgo"', launcher)
        self.assertIn('shortcut.window_target', launcher)

        dashboard = (APPS['fabhome'] / 'templates' / 'index.html').read_text(
            encoding='utf-8')
        self.assertIn('window_target(suite_window_targets)', dashboard)
        self.assertIn('target="fabsuite-{{ sa.app_id }}"', dashboard)

    def test_fabhome_propose_installation_et_repli(self):
        install = (APPS['fabhome'] / 'templates' / 'installer.html').read_text(
            encoding='utf-8')
        self.assertIn("Installer l'application", install)
        self.assertIn('id="repli"', install)
        self.assertIn('msedge --app=', install)
        self.assertIn('chrome --app=', install)
        self.assertIn('https://', install)
        self.assertIn('localhost', install)
        self.assertIn('http://', install)
        self.assertTrue(
            (APPS['fabhome'] / 'static' / 'js' / 'install.js').is_file())

    def test_fabboard_ne_garde_pas_l_ancien_manifest_json(self):
        self.assertFalse(
            (APPS['fabboard'] / 'static' / 'manifest.json').exists(),
            'manifest.json ne doit pas doubler manifest.webmanifest')


if __name__ == '__main__':
    unittest.main()
