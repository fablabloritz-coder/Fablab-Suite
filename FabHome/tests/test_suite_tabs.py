"""Tests P52 : les pages FabHome chargent le partage d'onglets des applications.

Le script `static/js/suite-tabs.js` est commun a toutes les pages qui affichent
une application de la suite ; les tuiles gardent leur `target` (repli du
navigateur) et recoivent `data-suite-tab`, qui ne change rien a l'apparence.
"""

import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class FabHomeSuiteTabsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-onglets-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models

        cls._old_models_db = fabhome_models.DB_PATH
        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()

        import app as app_module

        app_module.app.config['TESTING'] = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        import models as fabhome_models

        fabhome_models.DB_PATH = cls._old_models_db
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def page(self, chemin):
        response = self.client.get(chemin)
        self.assertEqual(response.status_code, 200, chemin)
        return response.get_data(as_text=True)

    def test_le_script_partage_est_charge_sur_les_pages_de_la_suite(self):
        for chemin in ('/', '/tableau-de-bord'):
            body = self.page(chemin)
            self.assertIn('js/suite-tabs.js', body, chemin)

    def test_la_page_outils_charge_le_script_partage(self):
        # /outils est reserve aux administrateurs : on verifie le gabarit,
        # qui est la seule page de la suite a ne pas deriver de base.html.
        gabarit = os.path.join(_APP_DIR, 'templates', 'launcher_tools.html')
        with open(gabarit, encoding='utf-8') as handle:
            self.assertIn('js/suite-tabs.js', handle.read())

    def test_les_tuiles_gardent_le_target_et_portent_la_cle_de_l_app(self):
        body = self.page('/')
        self.assertIn('target="fabsuite-pretgo"', body)
        self.assertIn('data-suite-tab="pretgo"', body)
        self.assertIn('data-suite-tab="fabtrack"', body)



    def test_les_raccourcis_gardent_leur_comportement(self):
        import models as fabhome_models

        groupe = fabhome_models.get_shortcut_groups()[0]
        raccourci_id = fabhome_models.create_shortcut(
            'PretGo raccourci', 'http://127.0.0.1:5000/raccourci', 'bi-clock', '',
            groupe['id'])
        try:
            body = self.page('/')
            debut = body.index('href="http://127.0.0.1:5000/raccourci"')
            lien = body[body.rindex('<a ', 0, debut):body.index('>', debut) + 1]
            self.assertNotIn('data-suite-tab', lien)
        finally:
            fabhome_models.delete_shortcut(raccourci_id)


if __name__ == '__main__':
    unittest.main()
