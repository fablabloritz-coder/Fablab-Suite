"""Tests : échelle d'affichage fine des widgets FabBoard.

L'échelle TV passe d'une liste fixe (1, 1.25, 1.5, 2, 2.5, 3, 4) à un réglage
fin de 0,50 à 4 par pas de 0,05. Les anciennes valeurs restent valables, une
valeur invalide retombe sur 1×, et le défaut 1× ne change pas le rendu.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

WIDGETS_JS = APP / 'tests' / 'js' / 'echelle_widget_check.js'
UTILS_JS = APP / 'static' / 'js' / 'utils.js'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
DASHBOARD_CSS = APP / 'static' / 'css' / 'dashboard.css'
SLIDES_CSS = APP / 'static' / 'css' / 'slides.css'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
SLIDES_HTML = APP / 'templates' / 'slides.html'
BASE_HTML = APP / 'templates' / 'base.html'
NODE = shutil.which('node')


class EchelleServeurTest(unittest.TestCase):
    """Normalisation et nettoyage côté serveur (routes.api_slides)."""

    @classmethod
    def setUpClass(cls):
        from routes import api_slides
        cls.api = api_slides

    def test_anciennes_valeurs_conservees(self):
        for valeur in ('1', '1.25', '1.5', '2', '2.5', '3', '4', 1, 1.25, 4):
            self.assertEqual(
                self.api.normaliser_echelle(valeur),
                str(valeur),
                f'la valeur existante {valeur!r} doit être conservée',
            )

    def test_valeur_fine_et_formats_texte(self):
        self.assertEqual(self.api.normaliser_echelle('1.1'), '1.1')
        self.assertEqual(self.api.normaliser_echelle(1.1), '1.1')
        self.assertEqual(self.api.normaliser_echelle(' 1,10× '), '1.1')
        self.assertEqual(self.api.normaliser_echelle('1.15x'), '1.15')

    def test_grammaire_et_arrondi_alignes_avec_le_client(self):
        self.assertEqual(self.api.normaliser_echelle('1_5'), '1')
        self.assertEqual(self.api.normaliser_echelle('0x10'), '1')
        self.assertEqual(self.api.normaliser_echelle('-1'), '0.5')
        self.assertEqual(self.api.normaliser_echelle('0.505'), '0.51')
        # Suffixe précédé de nombreux espaces : retrait linéaire, pas de regex.
        self.assertEqual(self.api.normaliser_echelle(' ' * 10000 + '×'), '1')

    def test_valeurs_invalides_retombent_sur_1(self):
        for valeur in ('abc', '', None, True, False, float('nan'), float('inf')):
            self.assertEqual(
                self.api.normaliser_echelle(valeur), '1',
                f'la valeur invalide {valeur!r} doit retomber sur 1',
            )

    def test_bornes_0_5_a_4(self):
        self.assertEqual(self.api.normaliser_echelle(0.2), '0.5')
        self.assertEqual(self.api.normaliser_echelle(0.5), '0.5')
        self.assertEqual(self.api.normaliser_echelle(9), '4')
        self.assertEqual(self.api.normaliser_echelle(4), '4')

    def test_nettoyer_config_preserve_les_autres_cles(self):
        propre = self.api.nettoyer_config_widget(
            {'theme': 'clair', 'echelle': '1,15x', 'nombre_max': 5}
        )
        self.assertEqual(propre, {
            'theme': 'clair', 'echelle': '1.15', 'nombre_max': 5
        })
        # Sans clé echelle, rien n'est ajouté : le contrat existant est inchangé.
        self.assertEqual(
            self.api.nettoyer_config_widget({'theme': 'sombre'}),
            {'theme': 'sombre'},
        )
        self.assertEqual(self.api.nettoyer_config_widget(None), {})


class EchelleJsTest(unittest.TestCase):
    """Helper partagé et application réelle de l'échelle (pilote Node)."""

    @classmethod
    def setUpClass(cls):
        cls.utils = UTILS_JS.read_text(encoding='utf-8')
        cls.dashboard = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.slides = SLIDES_JS.read_text(encoding='utf-8')
        cls.dashboard_css = DASHBOARD_CSS.read_text(encoding='utf-8')
        cls.slides_css = SLIDES_CSS.read_text(encoding='utf-8')

    @unittest.skipUnless(NODE, 'node introuvable : pilote JS échelle ignoré')
    def test_normalisation_et_application_dans_le_rendu(self):
        proc = subprocess.run(
            [NODE, str(WIDGETS_JS)],
            cwd=str(APP),
            capture_output=True,
            encoding='utf-8',
            timeout=30,
        )
        self.assertEqual(
            proc.returncode, 0,
            f'le pilote JS a échoué :\n{proc.stdout}\n{proc.stderr}',
        )
        resultats = json.loads(proc.stdout)
        self.assertEqual(
            resultats['legacy'], [1, 1.25, 1.5, 2, 2.5, 3, 4, 1, 1.25, 4]
        )
        self.assertEqual(resultats['fin_1_1'], 1.1)
        self.assertEqual(resultats['invalides'], [1] * 8)
        self.assertEqual(resultats['bornes'], [0.5, 4])
        self.assertEqual(resultats['grammaire'], {
            'underscore': 1, 'hexa': 1, 'negatif': 0.5, 'arrondi': 0.51
        })
        self.assertEqual(resultats['attributs'], {
            'normal': {'echelle': 1, 'classe': '', 'ws': ''},
            'fin': {'echelle': 1.15, 'classe': 'widget-scale-1-15', 'ws': '1.15'}
        })
        self.assertEqual(
            resultats['widgets']['defaut'], {'classes': [], 'ws': None}
        )
        self.assertEqual(
            resultats['widgets']['fine'],
            {'classes': ['widget-scale-1-1'], 'ws': '1.1'},
        )
        self.assertEqual(
            resultats['widgets']['legacy'],
            {'classes': ['widget-scale-1-25'], 'ws': '1.25'},
        )

    def test_dashboard_applique_la_valeur_fine_et_garde_le_selecteur(self):
        self.assertIn('function appliquerEchelleWidget(widgetElement, cfg)', self.dashboard)
        self.assertIn('attributsEchelleWidget(cfg && cfg.echelle)', self.dashboard)
        self.assertIn("style.setProperty('--ws', echelle.ws)", self.dashboard)
        self.assertIn('classList.add(echelle.classe)', self.dashboard)
        # Le sélecteur qui déclenche les règles de tailles reste en place.
        self.assertIn('.dashboard-widget[class*="widget-scale-"] .horloge-heure', self.dashboard_css)
        self.assertIn('.dashboard-widget.widget-scale-1-25 { --ws: 1.25; }', self.dashboard_css)
        self.assertIn('widget-scale-4', self.dashboard_css)

    def test_helper_charge_avant_dashboard_et_slides(self):
        base = BASE_HTML.read_text(encoding='utf-8')
        self.assertIn('js/utils.js', base)
        self.assertLess(
            base.index('js/utils.js'),
            base.index('{% block extra_js %}'),
        )
        self.assertIn('js/dashboard.js', DASHBOARD_HTML.read_text(encoding='utf-8'))
        self.assertIn('js/slides.js', SLIDES_HTML.read_text(encoding='utf-8'))
        self.assertIn('ECHELLE_WIDGET_MIN = 0.5', self.utils)
        self.assertIn('ECHELLE_WIDGET_MAX = 4', self.utils)
        self.assertIn('ECHELLE_WIDGET_PAS = 0.05', self.utils)

    def test_editeur_propose_un_curseur_fin(self):
        self.assertIn("type: 'echelle'", self.slides)
        self.assertIn('min: ECHELLE_WIDGET_MIN, max: ECHELLE_WIDGET_MAX', self.slides)
        self.assertIn('step: ECHELLE_WIDGET_PAS', self.slides)
        self.assertIn('formaterEchelle(min)', self.slides)
        self.assertIn('formaterEchelle(max)', self.slides)
        self.assertIn("case 'echelle':", self.slides)
        self.assertIn('type="range"', self.slides)
        self.assertIn('pasEchelle(this, -', self.slides)
        self.assertIn('majChampEchelle(this, this.value)', self.slides)
        self.assertIn('formaterEchelle(echelle)', self.slides)
        self.assertIn("newConfig[field.key] = String(normaliserEchelle(input.value));", self.slides)
        # Aucun ancien menu déroulant d'échelle ne subsiste.
        self.assertNotIn('1.25× — Légèrement agrandi', self.slides)

    def test_apercu_slides_reflete_l_echelle(self):
        self.assertIn('preview-widget-echelle', self.slides)
        self.assertIn('attributsEchelleWidget(JSON.parse(widget.config_json', self.slides)
        self.assertIn('preview-widget${echelleClasse}', self.slides)
        self.assertIn('--ws: ${echelleInfo.ws};', self.slides)
        self.assertIn('.preview-widget[class*="widget-scale-"] .preview-widget-icon', self.slides_css)
        self.assertIn('.preview-widget-echelle', self.slides_css)


class EchelleApiTest(unittest.TestCase):
    """L'API enregistre une échelle normalisée sans toucher au reste de la config."""

    @classmethod
    def setUpClass(cls):
        import models
        cls.models = models
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-echelle-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            from access_support import enable_auto_access
            enable_auto_access(app_module.app)
            app_module.app.config['TESTING'] = True
            app_module._db_initialized = True
            cls.app = app_module.app
            cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            cls.models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = self.models.get_db()
        try:
            conn.execute('DELETE FROM slide_widgets')
            conn.execute('DELETE FROM slides')
            conn.commit()
            self.layout_id = conn.execute(
                'SELECT id FROM layouts ORDER BY id LIMIT 1'
            ).fetchone()['id']
            ligne = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'horloge' LIMIT 1"
            ).fetchone()
            if not ligne:
                ligne = conn.execute(
                    "SELECT id FROM widgets_disponibles WHERE code NOT LIKE 'pretgo_%' "
                    "ORDER BY id LIMIT 1"
                ).fetchone()
            self.widget_id = ligne['id']
        finally:
            conn.close()

    def _creer_slide(self, config):
        reponse = self.client.post('/api/slides', json={
            'nom': 'Slide échelle',
            'layout_id': self.layout_id,
            'temps_affichage': 20,
            'widgets': [{
                'widget_id': self.widget_id,
                'position': 0,
                'config': config,
            }],
        })
        self.assertEqual(reponse.status_code, 201, reponse.data)
        slide = reponse.get_json()['data']
        return slide['id'], json.loads(slide['widgets'][0]['config_json'])

    def test_creation_normalise_1_1_et_preserve_les_autres_reglages(self):
        _, config = self._creer_slide({
            'theme': 'clair', 'echelle': '1,10×', 'nombre_max': 7
        })
        self.assertEqual(config['echelle'], '1.1')
        self.assertEqual(config['theme'], 'clair')
        self.assertEqual(config['nombre_max'], 7)

    def test_creation_ancienne_valeur_et_sans_echelle(self):
        _, config = self._creer_slide({'echelle': '1.25'})
        self.assertEqual(config['echelle'], '1.25')
        _, config = self._creer_slide({'theme': 'sombre'})
        self.assertNotIn('echelle', config)

    def test_creation_valeur_invalide_retombe_sur_1(self):
        _, config = self._creer_slide({'echelle': 'beaucoup trop grand'})
        self.assertEqual(config['echelle'], '1')

    def test_mise_a_jour_normalise_l_echelle(self):
        slide_id, _ = self._creer_slide({'echelle': '2'})
        reponse = self.client.put(f'/api/slides/{slide_id}', json={
            'nom': 'Slide échelle',
            'layout_id': self.layout_id,
            'temps_affichage': 20,
            'widgets': [{
                'widget_id': self.widget_id,
                'position': 0,
                'config': {'echelle': '1.15'},
            }],
        })
        self.assertEqual(reponse.status_code, 200, reponse.data)
        slide = reponse.get_json()['data']
        config = json.loads(slide['widgets'][0]['config_json'])
        self.assertEqual(config['echelle'], '1.15')


if __name__ == '__main__':
    unittest.main()
