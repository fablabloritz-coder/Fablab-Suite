"""Tests de la direction « Verre & halo » dans FabBoard.

Vérifient le câblage : feuille chargée après widgets-theme.css, repli sans
flou (backdrop-filter absent et prefers-reduced-transparency), mapping des
catégories, héros figés Imprimantes et Missions, colonne Service du tableau
Missions, réglage d'accent en modale et conservation de l'existant (échelle,
thème par widget, rotation, filtre de dépendances).
"""
import json
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
CSS = APP / 'static' / 'css' / 'verre-halo.css'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
MISSIONS = APP / 'templates' / 'widgets' / 'fabtrack_missions.html'
IMPRIMANTES = APP / 'templates' / 'widgets' / 'imprimantes.html'


class VerreHaloRessourcesTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.css = CSS.read_text(encoding='utf-8')
        cls.dashboard_html = DASHBOARD_HTML.read_text(encoding='utf-8')
        cls.dashboard_js = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.slides_js = SLIDES_JS.read_text(encoding='utf-8')
        cls.missions = MISSIONS.read_text(encoding='utf-8')
        cls.imprimantes = IMPRIMANTES.read_text(encoding='utf-8')

    def test_feuille_chargee_apres_widgets_theme(self):
        self.assertIn('css/verre-halo.css', self.dashboard_html)
        self.assertLess(
            self.dashboard_html.index('css/widgets-theme.css'),
            self.dashboard_html.index('css/verre-halo.css'),
        )

    def test_cartes_verre_et_halos_ambients(self):
        self.assertIn('backdrop-filter: blur(26px) saturate(130%)', self.css)
        self.assertIn('--vh-card: rgba(13, 17, 22, 0.88)', self.css)
        self.assertIn('--vh-card: rgba(255, 255, 255, 0.72)', self.css)
        self.assertIn('.ambient--production', self.css)
        self.assertIn('.ambient--parc', self.css)
        self.assertIn('.ambient--planning', self.css)
        for ton in ('rouge', 'rose', 'violet', 'orange', 'brun', 'ardoise'):
            self.assertIn(f'.ambient--{ton}', self.css)
            self.assertIn(f'data-tone="{ton}"', self.css)
        self.assertIn('border-radius: 24px !important;', self.css)

    def test_repli_sans_flou_et_transparence_reduite(self):
        self.assertIn('@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px)))', self.css)
        self.assertIn('@media (prefers-reduced-transparency: reduce)', self.css)
        self.assertIn('--vh-card-solid: #0d1116', self.css)
        self.assertIn('--vh-card-solid: #ffffff', self.css)
        self.assertIn('backdrop-filter: none !important;', self.css)

    def test_repartition_adaptative_en_carte_etroite(self):
        self.assertIn('container-name: vh-stats;', self.css)
        self.assertIn('@container vh-stats (max-width: 620px)', self.css)
        self.assertIn('font-size: clamp(56px, 18cqw, 84px) !important;', self.css)
        self.assertIn('grid-template-columns: minmax(0, 1fr);', self.css)

    def test_compteurs_adaptatifs_en_carte_etroite(self):
        self.assertIn('container-name: vh-compteurs;', self.css)
        self.assertIn('@container vh-compteurs (max-width: 620px)', self.css)
        self.assertIn('font-size: clamp(56px, 18cqw, 84px) !important;', self.css)

    def test_mapping_et_reglages(self):
        for code in ('compteurs', 'fabtrack_stats'):
            self.assertIn(f"{code}: 'production'", self.dashboard_js)
        self.assertIn("imprimantes: 'parc'", self.dashboard_js)
        self.assertIn("fabtrack_missions: 'planning'", self.dashboard_js)
        self.assertIn('function resoudreTeinteWidget(widgetCode, cfg)', self.dashboard_js)
        self.assertIn('function poserAmbiantsVerreHalo(grid)', self.dashboard_js)
        self.assertIn('.slice(0, 3)', self.dashboard_js)
        self.assertIn("classList.toggle('vh-clair', theme.mode === 'light')", self.dashboard_js)

    def test_theme_par_widget_conserve(self):
        self.assertIn('fs-widget-theme-clair', self.dashboard_js)
        self.assertIn('fs-widget-theme-sombre', self.dashboard_js)
        self.assertIn('.dashboard-widget.fs-widget-theme-clair', self.css)
        self.assertIn('function appliquerEchelleWidget(widgetElement, cfg)', self.dashboard_js)
        self.assertIn('attributsEchelleWidget(cfg && cfg.echelle)', self.dashboard_js)

    def test_heros_imprimantes_et_missions(self):
        self.assertIn('hero hero--imprimantes', self.imprimantes)
        self.assertIn('function majHero(visibles)', self.imprimantes)
        self.assertIn('imprimantes suivies', self.imprimantes)
        self.assertIn('hero hero--missions', self.missions)
        self.assertIn('function heroHtml(retenues)', self.missions)
        self.assertIn('missions à faire', self.missions)
        self.assertIn('data-vh-variant="${plein ? \'plein\' : \'carte\'}"', self.dashboard_js)

    def test_missions_colonne_service_et_attributs(self):
        self.assertIn('<th scope="col" class="service-head">Service</th>', self.missions)
        self.assertIn('data-service-nom="', self.missions)
        self.assertIn('data-service-couleur="', self.missions)
        self.assertIn('service-chip', self.missions)
        self.assertIn('service-cell', self.missions)
        self.assertIn('.service-chip', self.css)
        self.assertIn('.missions-table td.service-cell', self.css)

    def test_reglage_accent_simple_dans_la_modale(self):
        self.assertIn("key: 'accent', label: 'Accent de catégorie'", self.slides_js)
        self.assertIn("{ value: 'auto', label: 'Automatique (selon le widget)' }", self.slides_js)
        self.assertIn("value: 'aucun'", self.slides_js)
        self.assertIn('WIDGET_CONFIG_DEFINITIONS[code]', self.slides_js)
        # Liste ordonnée et courte : existants puis nouvelles teintes, Aucun en fin.
        bloc = self.slides_js.split('const ACCENT_FIELD = {', 1)[1].split('};', 1)[0]
        valeurs = re.findall(r"value: '([^']+)'", bloc)
        self.assertEqual(valeurs, [
            'auto', 'production', 'planning', 'parc', 'accueil',
            'rouge', 'rose', 'violet', 'orange', 'brun', 'ardoise', 'aucun',
        ])
        self.assertLessEqual(len(valeurs), 12)

    def test_nouvelles_teintes_et_jetons_d_accent(self):
        self.assertIn(
            'body.dashboard-tv:not(.pundus) .dashboard-widget[data-widget-code="fabtrack_missions"][data-tone] .widget {\n    --fs-w-accent: var(--vh-accent);',
            self.css,
        )
        for ton in ('rouge', 'rose', 'violet', 'orange', 'brun', 'ardoise'):
            self.assertIn(f"'{ton}'", self.dashboard_js)
            self.assertIn(
                f'.dashboard-widget.fs-widget-theme-clair[data-tone="{ton}"]',
                self.css,
            )
        # Pas de curseur de halo.
        self.assertNotIn('halo_intensite', self.slides_js)
        self.assertNotIn('curseur de halo', self.slides_js.lower())

    def test_rotation_filtres_et_statuts_conserves(self):
        self.assertIn('configurerBanniere()', self.missions)
        self.assertIn("filtre_dependances", self.slides_js)
        self.assertIn('showTodo', self.missions)
        self.assertIn('showDoing', self.missions)
        self.assertIn('root.dataset.missionsMode', self.missions)
        self.assertIn('[data-missions-mode="groupes"]', self.css)


if __name__ == '__main__':
    unittest.main()
