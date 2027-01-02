"""Tests ciblés des correctifs des widgets FabBoard (audit du 17/12/2026)."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

WIDGETS = APP / 'templates' / 'widgets'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
DASHBOARD_CSS = APP / 'static' / 'css' / 'dashboard.css'
THEME_CSS = APP / 'static' / 'css' / 'widgets-theme.css'


def bloc_definition(source, code):
    marqueur = f'\n    {code}: {{'
    debut = source.index(marqueur)
    fins = [
        p for p in (source.find('\n    },', debut), source.find('\n    }\n', debut))
        if p != -1
    ]
    return source[debut:min(fins)]


class WidgetsConfigThemeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.slides_js = SLIDES_JS.read_text(encoding='utf-8')
        cls.dashboard_js = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.dashboard_css = DASHBOARD_CSS.read_text(encoding='utf-8')
        cls.templates = {p.name: p.read_text(encoding='utf-8') for p in sorted(WIDGETS.glob('*.html'))}

    def test_tous_les_widgets_proposent_affichage_sombre_ou_clair(self):
        # Bloc commun : le thème par widget est défini une seule fois (clair par défaut).
        bloc = self.slides_js.split('const THEME_FIELD = {', 1)[1].split('};', 1)[0]
        self.assertIn("key: 'theme'", bloc)
        self.assertIn("label: 'Affichage'", bloc)
        self.assertIn("value: 'sombre'", bloc)
        self.assertIn("value: 'clair'", bloc)
        self.assertIn("default: 'clair'", bloc)
        self.assertIn('champsCommunsWidget(def)', self.slides_js)
        # Chaque widget canonique reçoit le bloc commun.
        for code in ('horloge', 'texte_libre', 'compteurs', 'activites', 'pretgo_menus',
                     'meteo', 'fabtrack_stats', 'fabtrack_conso', 'fabtrack_machines',
                     'fabtrack_missions', 'fabtrack_dependances', 'fabtrack_depassements',
                     'imprimantes', 'image', 'video', 'webpage', 'timer', 'gif'):
            self.assertIn(f'    {code}: {{', self.slides_js, code)
        self.assertNotIn('pretgo_tournee', self.slides_js)

    def test_tous_les_templates_posent_theme_et_classe(self):
        self.assertEqual(len(self.templates), 19)  # 18 widgets + macro _carte.html
        self.assertNotIn('missions.html', self.templates)
        self.assertNotIn('pretgo_tournee.html', self.templates)
        for nom, html in self.templates.items():
            if nom == '_carte.html':
                self.assertIn('fs-widget-theme-{{ theme }}', html)
                self.assertIn('data-widget-theme="{{ theme }}"', html)
                continue
            self.assertTrue(
                'fs-widget-theme-' in html or 'widgets/_carte.html' in html, nom
            )
            self.assertRegex(html, r"else 'clair'", nom)

    def test_filtre_urgence_activites_retire_de_la_config(self):
        self.assertNotIn('filtre_urgence', self.slides_js)
        for html in self.templates.values():
            self.assertNotIn('filtre_urgence', html)

    def test_config_depassements_complete(self):
        self.assertIn("    fabtrack_depassements: {\n        titre: 'Dépassements de seuil',\n        source_types: ['fabtrack']", self.slides_js)
        bloc = self.slides_js.split('    fabtrack_depassements: {', 1)[1].split('    },', 1)[0]
        self.assertIn("key: 'max_items'", bloc)
        self.assertIn('default: 8', bloc)
        # Source et thème viennent du bloc commun.
        self.assertIn("key: 'source_id'", self.slides_js.split('function champsCommunsWidget', 1)[1][:600])
        self.assertIn("key: 'theme'", self.slides_js.split('const THEME_FIELD', 1)[1][:400])

    def test_config_imprimantes_propose_prusalink(self):
        bloc = bloc_definition(self.slides_js, 'imprimantes')
        self.assertIn("source_types: ['repetier', 'prusalink']", bloc)
        self.assertIn("key: 'afficher_inactives'", bloc)
        self.assertIn('Repetier / PrusaLink', bloc)

    def test_api_sources_extrait_depassements(self):
        from routes import api_sources

        def fake(base_url, path, timeout=4):
            if path.startswith('/api/stats/depassements'):
                return True, {'rows': [{'type': 'Découpe laser', 'valeur': 12.5, 'unite': 'm²'}]}, ''
            if path.startswith('/api/stats/school-year-summary'):
                return True, {'total_interventions': 3}, ''
            if path.startswith('/api/consommations'):
                return True, {'data': []}, ''
            if path.startswith('/api/reference'):
                return True, {'machines': []}, ''
            if path.startswith('/missions/api/list'):
                return True, {'data': []}, ''
            return False, None, 'inutile'

        with mock.patch.object(api_sources, '_request_json', side_effect=fake):
            payload, erreur = api_sources._extract_fabtrack_payload('http://fabtrack.local')
        self.assertEqual(erreur, '')
        self.assertEqual(payload['depassements'][0]['type'], 'Découpe laser')

    def test_dashboard_data_expose_depassements(self):
        source = (APP / 'routes' / 'api_dashboard.py').read_text(encoding='utf-8')
        bloc = source.split("@bp.route('/api/dashboard/data')")[1].split("\n@bp.route(")[0]
        self.assertIn("'depassements': depassements", bloc)
        self.assertIn("'imprimantes': imprimantes", bloc)

    def test_normalisation_imprimantes_repetier_et_prusalink(self):
        import sync_worker

        repetier = sync_worker.normaliser_imprimante({
            'name': 'Raise3D Pro2', 'online': True, 'active': True,
            'job': {'progress': 0.42},
        }, 'repetier')
        self.assertEqual(repetier['nom'], 'Raise3D Pro2')
        self.assertEqual(repetier['statut'], 'En cours')
        self.assertEqual(repetier['progress'], 42)
        self.assertEqual(repetier['actif'], 1)

        prusa = sync_worker.normaliser_imprimante({
            'name': 'Prusa MK4', 'status': 'printing', 'progress': 42,
        }, 'prusalink')
        self.assertEqual(prusa['statut'], 'En cours')
        self.assertEqual(prusa['progress'], 42)
        prusa_1pct = sync_worker.normaliser_imprimante({'name': 'Prusa', 'status': 'printing', 'progress': 1}, 'prusalink')
        self.assertEqual(prusa_1pct['progress'], 1)

        idle = sync_worker.normaliser_imprimante({'name': 'Prusa Mini', 'status': 'idle'}, 'prusalink')
        self.assertEqual(idle['statut'], 'Prêt')
        self.assertIsNone(idle['progress'])

        offline = sync_worker.normaliser_imprimante({'name': 'Anycubic', 'online': False}, 'repetier')
        self.assertEqual(offline['statut'], 'Hors ligne')
        self.assertEqual(offline['actif'], 0)
        self.assertEqual(offline['online'], False)
        self.assertIsNone(offline['progress'])

    def test_meteo_casse_phrase_fahrenheit_source_et_brouillard(self):
        from routes import api_dashboard

        self.assertEqual(api_dashboard._phrase_case('BROUILLARD GIVRANT'), 'Brouillard givrant')
        self.assertEqual(api_dashboard._phrase_case('  brouillard '), 'Brouillard')
        self.assertEqual(api_dashboard._wmo_to_description(45), ('Brouillard', '🌫️'))
        self.assertEqual(api_dashboard._wmo_to_description(48), ('Brouillard givrant', '🌫️'))

        data = api_dashboard._owm_to_meteo_data({
            'name': 'Nancy', 'sys': {'country': 'FR'},
            'main': {'temp': 7.2, 'humidity': 78}, 'wind': {'speed': 4.2},
            'weather': [{'id': 741, 'description': 'brouillard', 'main': 'Fog'}],
        })
        self.assertEqual(data['description'], 'Brouillard')
        self.assertEqual(data['icon'], '🌫️')
        self.assertEqual(data['weather_code'], 45)

        fahrenheit = api_dashboard._appliquer_unite_meteo({'temperature': 7}, 'fahrenheit')
        self.assertEqual(fahrenheit['temperature'], 45)
        self.assertEqual(fahrenheit['unite'], 'fahrenheit')
        self.assertEqual(api_dashboard._appliquer_unite_meteo({'temperature': 0}, 'fahrenheit')['temperature'], 32)

        source = (APP / 'routes' / 'api_dashboard.py').read_text(encoding='utf-8')
        self.assertIn("request.args.get('source_id'", source)
        self.assertIn("unite == 'fahrenheit'", source)
        self.assertNotIn('text-transform: capitalize', self.templates['meteo.html'])
        self.assertIn('source_id', self.templates['meteo.html'])
        self.assertIn("config.unite==='fahrenheit'", self.templates['meteo.html'].replace(' ', ''))

    def test_source_indisponible_et_erreur_fabtrack(self):
        for nom in ('fabtrack_missions.html', 'fabtrack_machines.html', 'fabtrack_depassements.html',
                    'fabtrack_dependances.html', 'activites.html',
                    'fabtrack_conso.html', 'fabtrack_stats.html', 'compteurs.html'):
            html = self.templates[nom]
            self.assertIn('Source indisponible', html, nom)
            self.assertIn('FabTrack non connecté', html, nom)
        self.assertIn('Source indisponible', self.templates['imprimantes.html'])
        for nom in ('fabtrack_missions.html', 'fabtrack_machines.html', 'fabtrack_depassements.html',
                    'fabtrack_dependances.html', 'imprimantes.html'):
            self.assertIn('store.getSource(sourceId)', self.templates[nom], nom)
            source = self.templates[nom]
            bloc_source = source.split('if (sourceId)')[1]
            # Le repli store.data ne démarre qu'après la branche source_id.
            self.assertLess(bloc_source.index('Source indisponible'), bloc_source.index('store.data'), nom)
        self.assertIn('delete this.sourceData[sid]', self.dashboard_js)
        api_sources = (APP / 'routes' / 'api_sources.py').read_text(encoding='utf-8')
        self.assertIn("if source_id:\n        if not source_id.isdigit():\n            return ''", api_sources)
        self.assertGreaterEqual(api_sources.count("'Source indisponible'"), 2)

    def test_webpage_bandeau_replace_les_iframes(self):
        self.assertIn('placeVisibleWebpageFrames()', self.dashboard_js)
        bloc = self.dashboard_js.split('function renderStatusBanner(data)')[1].split('async function refreshStatusBanner')[0]
        self.assertGreaterEqual(bloc.count('placeVisibleWebpageFrames'), 2)
        resize = self.dashboard_js.split("window.addEventListener('resize'")[1].split('});', 1)[0] if False else self.dashboard_js.split("window.addEventListener('resize'")[1][:600]
        self.assertIn('placeVisibleWebpageFrames', resize)

    def test_timer_nettoyage_validation_et_classe_expiree(self):
        html = self.templates['timer.html']
        self.assertIn('function parseCible(value)', html)
        self.assertIn("Date cible invalide", html)
        self.assertIn("display.classList.remove('timer-expired')", html)
        self.assertIn('clearInterval(timerId)', html)
        self.assertIn("or 'Timer'", html)

    def test_compteurs_plafond_cqw_et_machines_imprimantes_adaptatifs(self):
        self.assertIn('font-size: min(1.7rem, 16cqw);', self.dashboard_css)
        self.assertIn('font-size: min(0.68rem, 8cqw);', self.dashboard_css)
        self.assertIn('font-size: min(0.6rem, 7.5cqw);', self.dashboard_css)
        # Refonte : une ligne par machine et par imprimante, dans la carte commune.
        machines = self.templates['fabtrack_machines.html']
        self.assertIn('fb-liste machines-grid', machines)
        self.assertIn('fb-pastille--', machines)
        imprimantes = self.templates['imprimantes.html']
        self.assertIn('fb-liste imprimantes-grid', imprimantes)
        self.assertIn('normaliser(p)', imprimantes)

    def test_texte_libre_dependances_et_etats_casses(self):
        refonte = (APP / 'static' / 'css' / 'refonte.css').read_text(encoding='utf-8')
        self.assertIn('.widget-texte-libre .texte-contenu { overflow-wrap: anywhere;', refonte)
        self.assertIn('--fit-scale', self.templates['texte_libre.html'])
        dependances = self.templates['fabtrack_dependances.html']
        self.assertIn('overflow-wrap: anywhere', dependances)
        for nom in ('image.html', 'gif.html'):
            html = self.templates[nom]
            self.assertIn('fb-vide', html, nom)
            self.assertIn("addEventListener('error'", html, nom)
        self.assertIn('Image introuvable', self.templates['image.html'])
        self.assertIn('GIF inaccessible', self.templates['gif.html'])

    def test_accents_et_themes_clairs(self):
        slides = self.slides_js
        for code in ('fabtrack_stats', 'fabtrack_depassements', 'pretgo_menus', 'image',
                     'compteurs', 'texte_libre', 'webpage', 'gif', 'video', 'horloge'):
            self.assertIn(f'    {code}: {{', slides, code)
        for valeur in ("value: 'production'", "value: 'planning'", "value: 'parc'",
                       "value: 'accueil'", "value: 'rouge'", "value: 'rose'",
                       "value: 'violet'", "value: 'orange'", "value: 'brun'",
                       "value: 'ardoise'", "value: 'neutre'"):
            self.assertIn(valeur, slides, valeur)
        palettes = (APP / 'static' / 'css' / 'refonte-palettes.css').read_text(encoding='utf-8')
        for fond, couleur in (('production', '#43b6e6'), ('planning', '#f7c64a'),
                              ('parc', '#2cb98a'), ('accueil', '#35c2b0'),
                              ('rouge', '#ee5b57'), ('rose', '#ef86b0'),
                              ('violet', '#a98bf2'), ('orange', '#f29a52'),
                              ('brun', '#bf8a63'), ('ardoise', '#8ea2b8')):
            marqueur = (
                f'body.dashboard-tv .dashboard-widget[data-fond="{fond}"].fs-widget-theme-clair,'
            )
            debut = palettes.index(marqueur)
            bloc = palettes[debut:palettes.index('}', debut)]
            self.assertIn(f'--fb-panneau: {couleur};', bloc, fond)
        for texte in ('Activités FabTrack', 'Consommations FabTrack', 'État machines', 'Timer',
                      'Stats FabTrack'):
            self.assertIn(texte, slides, texte)


if __name__ == '__main__':
    unittest.main()
