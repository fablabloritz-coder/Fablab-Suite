"""Tests du style Pundus v2 et du sélecteur global Pundus / Classique.

Vérifient les ressources locales (trois polices + licences, pictos, grain),
le câblage CSS/JS (plateau 1600×900 mis à l'échelle, échelle par widget --ws),
le sélecteur global (style + mode) côté API, la page Paramètres et le marquage
serveur, ainsi que la non-régression du style Classique (feuille Pundus
strictement limitée à body.dashboard-tv.pundus).
"""
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

CSS = APP / 'static' / 'css' / 'pundus.css'
PUNDUS = APP / 'static' / 'pundus'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
BASE_HTML = APP / 'templates' / 'base.html'
PARAMS_HTML = APP / 'templates' / 'parametres.html'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
PARAMS_JS = APP / 'static' / 'js' / 'parametres.js'

CODES = ('horloge', 'compteurs', 'timer', 'fabtrack_stats', 'fabtrack_missions',
         'imprimantes', 'meteo', 'pretgo_menus', 'activites')


class PundusRessourcesTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.css = CSS.read_text(encoding='utf-8')
        cls.missions_css = (APP / 'static' / 'css' / 'pundus-missions.css').read_text(encoding='utf-8')
        cls.dashboard_html = DASHBOARD_HTML.read_text(encoding='utf-8')
        cls.base_html = BASE_HTML.read_text(encoding='utf-8')
        cls.params_html = PARAMS_HTML.read_text(encoding='utf-8')
        cls.dashboard_js = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.params_js = PARAMS_JS.read_text(encoding='utf-8')

    def test_feuille_chargee_apres_verre_halo(self):
        self.assertIn('css/pundus.css', self.dashboard_html)
        self.assertLess(
            self.dashboard_html.index('css/verre-halo.css'),
            self.dashboard_html.index('css/pundus.css'),
        )

    def test_polices_locales_et_licences_dans_le_depot(self):
        for nom in ('luckiest-guy-400.woff2', 'shantell-sans-400.woff2',
                    'shantell-sans-700.woff2', 'shantell-sans-800.woff2',
                    'patrick-hand-400.woff2'):
            self.assertTrue((PUNDUS / 'fonts' / nom).is_file(), nom)
            self.assertIn(f'../pundus/fonts/{nom}', self.css)
        for famille in ('"Luckiest Guy"', '"Shantell Sans"', '"Patrick Hand"'):
            self.assertIn('font-family: ' + famille, self.css)
        licences = {
            'LICENSE-LuckiestGuy.txt': 'Apache License',
            'LICENSE-ShantellSans.txt': 'SIL Open Font License, Version 1.1',
            'LICENSE-PatrickHand.txt': 'SIL Open Font License, Version 1.1',
        }
        for nom, marque in licences.items():
            texte = (PUNDUS / 'fonts' / nom).read_text(encoding='utf-8')
            self.assertIn(marque, texte)
        # Aucun chargement de police ou ressource Pundus depuis internet.
        self.assertNotIn('fonts.googleapis', self.css)
        self.assertNotIn('fonts.gstatic', self.css)
        self.assertNotIn('http://', self.css)
        self.assertNotIn('https://', self.css)
        self.assertNotIn('/pundus-assets/', self.css)
        self.assertIn('../pundus/grain.png', self.css)
        self.assertIn('../pundus/icones/rule.svg', self.css)
        # Aucune police système ni générique : seules les trois polices locales
        # (et bootstrap-icons pour les éventuelles icônes de police) sont citées.
        for interdit in ('Bahnschrift', 'Segoe UI', 'Arial', 'sans-serif', 'cursive', 'monospace'):
            self.assertNotIn(interdit, self.css, interdit)
        autorisees = {'Luckiest Guy', 'Shantell Sans', 'Patrick Hand', 'bootstrap-icons'}
        for famille in re.findall(r'font-family:\s*([^;!}]+)', self.css):
            for nom in re.findall(r'"([^"]+)"', famille):
                self.assertIn(nom, autorisees, nom)

    def test_pictos_et_grain_presents(self):
        for icone in ('horloge', 'compteurs', 'timer', 'stats', 'missions',
                      'imprimantes', 'meteo', 'menu', 'activites',
                      'rule', 'spark'):
            self.assertTrue((PUNDUS / 'icones' / f'{icone}.svg').is_file(), icone)
        self.assertTrue((PUNDUS / 'grain.png').is_file())
        self.assertGreater((PUNDUS / 'grain.png').stat().st_size, 100)

    def test_feuille_strictement_limitee_au_style_pundus(self):
        sans_commentaires = re.sub(r'/\*.*?\*/', '', self.css, flags=re.S)
        selecteurs = re.findall(r'([^{}]+)\{', sans_commentaires)
        for bloc in selecteurs:
            for partie in bloc.split(','):
                sel = partie.strip()
                if not sel or sel.startswith('@') or sel in ('from', 'to', '0%', '50%', '100%'):
                    continue
                if 'body.dashboard-tv' in sel:
                    self.assertIn('body.dashboard-tv.pundus', sel,
                                  f'sélecteur non limité à Pundus : {sel[:120]}')
        # Tous les panneaux de la maquette v2.1 sont redessinés.
        for code in CODES:
            self.assertIn(f'[data-widget-code="{code}"]', self.css)
        self.assertIn('pundus-rough', self.css)
        self.assertIn('--p-grain', self.css)

    def test_plateau_1600x900_mis_a_l_echelle(self):
        self.assertIn('width: 1600px !important;', self.css)
        self.assertIn('height: 900px !important;', self.css)
        self.assertIn('transform: translate(var(--p-offx), var(--p-offy)) scale(var(--p-scale)) !important;', self.css)
        self.assertIn('transform-origin: top left !important;', self.css)
        self.assertIn('PUNDUS_LARGEUR = 1600', self.dashboard_js)
        self.assertIn('PUNDUS_HAUTEUR = 900', self.dashboard_js)
        self.assertIn('function appliquerEchellePundus()', self.dashboard_js)
        resize = self.dashboard_js.split("window.addEventListener('resize'", 1)[1][:300]
        self.assertIn('appliquerEchellePundus()', resize)
        self.assertIn('placeVisibleWebpageFrames()', resize)
        self.assertIn("styleBody.setProperty('--p-scale', String(echelle))", self.dashboard_js)
        self.assertIn("document.body.classList.toggle('pundus', stylePundus)", self.dashboard_js)

    def test_echelle_par_widget_composee_avec_le_plateau(self):
        self.assertIn('font-size: calc(', self.css)
        self.assertIn('var(--ws, 1)', self.css)
        self.assertIn('body.dashboard-tv.pundus { --ws: 1; }', self.css)
        self.assertIn("widgetElement.style.setProperty('--ws', echelle.ws)", self.dashboard_js)

    def test_filtres_svg_du_trait_de_feutre(self):
        self.assertIn('id="pundus-rough"', self.dashboard_html)
        self.assertIn('id="pundus-rough-strong"', self.dashboard_html)
        self.assertIn('feTurbulence', self.dashboard_html)
        self.assertIn('feDisplacementMap', self.dashboard_html)

    def test_marquage_serveur_et_polices_google(self):
        self.assertIn('{% if pundus_style %} pundus{% endif %}', self.dashboard_html)
        self.assertIn("{% if not (page == 'dashboard' and pundus_style) %}", self.base_html)
        self.assertIn("classList.toggle('vh-clair', theme.mode === 'light')", self.dashboard_js)
        self.assertIn("classList.toggle('light-mode', theme.mode === 'light')", self.dashboard_js)

    def test_selecteur_global_dans_parametres(self):
        self.assertIn('id="param-style"', self.params_html)
        self.assertIn('value="pundus"', self.params_html)
        self.assertIn('value="classique"', self.params_html)
        self.assertIn('id="param-theme"', self.params_html)
        self.assertIn("apiCall('/api/theme'", self.params_js)
        self.assertIn('style: params.style', self.params_js)
        self.assertIn("document.getElementById('param-style')", self.params_js)
        # Le sélecteur est global : aucun réglage de style dans la modale widget.
        slides_js = (APP / 'static' / 'js' / 'slides.js').read_text(encoding='utf-8')
        self.assertNotIn("key: 'style'", slides_js)

    @staticmethod
    def _contraste(a, b):
        def lum(col):
            col = col.lstrip('#')
            r, v, bl = (int(col[i:i + 2], 16) / 255 for i in (0, 2, 4))
            canaux = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                      for c in (r, v, bl)]
            return 0.2126 * canaux[0] + 0.7152 * canaux[1] + 0.0722 * canaux[2]
        ha, hb = sorted((lum(a), lum(b)), reverse=True)
        return (ha + 0.05) / (hb + 0.05)

    def _palette_missions(self, selecteur):
        bloc = self.css.split(selecteur, 1)[1].split('}', 1)[0]
        valeurs = dict(re.findall(r'--p-(panel|ink|tile|track):\s*(#[0-9a-fA-F]{6})', bloc))
        self.assertEqual(set(valeurs), {'panel', 'ink', 'tile', 'track'}, selecteur)
        return valeurs

    def test_missions_suivent_l_accent_de_categorie(self):
        base = 'body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
        clair = 'body.dashboard-tv.pundus.vh-clair .dashboard-grid .dashboard-widget'
        missions = base + '[data-widget-code="fabtrack_missions"]'
        missions_clair = clair + '[data-widget-code="fabtrack_missions"]'
        # Le panneau neutre ne reste que pour Missions sans accent ; les
        # palettes d'accent s'appliquent à tout widget Pundus (data-tone).
        self.assertIn(missions + ':not([data-tone])', self.css)
        self.assertIn(missions_clair + ':not([data-tone])', self.css)
        self.assertNotIn('[data-widget-code="fabtrack_missions"][data-tone="', self.css)
        tons = ('production', 'planning', 'parc', 'accueil',
                'rouge', 'rose', 'violet', 'orange', 'brun', 'ardoise')
        for mode, prefixe in (('sombre', base), ('clair', clair)):
            panneaux = {}
            for ton in tons:
                selecteur = f'{prefixe}[data-tone="{ton}"]'
                self.assertIn(selecteur, self.css)
                p = self._palette_missions(selecteur)
                panneaux[ton] = p['panel']
                # Texte encre sur le panneau et sur la bannière chaude (tuile).
                self.assertGreaterEqual(self._contraste(p['ink'], p['panel']), 4.5,
                                        f'{mode} {ton} encre/panneau')
                self.assertGreaterEqual(self._contraste(p['ink'], p['tile']), 4.5,
                                        f'{mode} {ton} encre/tuile')
                # Piste de barre (non textuelle) : reste distincte du panneau.
                self.assertNotEqual(p['ink'], p['panel'])
                self.assertNotEqual(p['track'], p['panel'], f'{mode} {ton} piste/panneau')
            neutre = self._palette_missions(
                (missions if mode == 'sombre' else missions_clair) + ':not([data-tone])')
            self.assertGreaterEqual(self._contraste(neutre['ink'], neutre['panel']), 4.5)
            self.assertGreaterEqual(self._contraste(neutre['ink'], neutre['tile']), 4.5)
            # Chaque accent donne une couleur de panneau distincte.
            self.assertEqual(len(set(panneaux.values())), len(tons), panneaux)
            self.assertNotIn(neutre['panel'], panneaux.values())
        # « Automatique » envoie data-tone="planning" pour Missions, comme en
        # Classique ; « Aucun » retire l'attribut et laisse le panneau neutre.
        self.assertIn("fabtrack_missions: 'planning'", self.dashboard_js)
        self.assertIn("if (teinte) cell.dataset.tone = teinte;", self.dashboard_js)
        self.assertIn('else delete cell.dataset.tone;', self.dashboard_js)
        # La pastille de catégorie prend le fond du panneau (accent).
        self.assertIn('.widget-fabtrack-missions .fs-pill.pill-cat {', self.css)
        # Variante plein écran : verre-halo.css peint libellés, descriptions et
        # tableau avec --vh-* (plus spécifique, !important). Chaque palette
        # Pundus ramène ces jetons sur encre/tuile pour garder le contraste.
        for selecteur in (
            [base + f'[data-tone="{ton}"]' for ton in tons]
            + [clair + f'[data-tone="{ton}"]' for ton in tons]
            + [missions + ':not([data-tone])', missions_clair + ':not([data-tone])']
        ):
            bloc = self.css.split(selecteur, 1)[1].split('}', 1)[0]
            for jeton in ('--vh-text: var(--p-ink)', '--vh-muted: var(--p-ink)',
                          '--vh-inset: var(--p-tile)', '--vh-accent: var(--p-ink)'):
                self.assertIn(jeton, bloc, f'{selecteur} : {jeton}')

    def test_missions_tuile_disposition_stable(self):
        base = ('body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
                '[data-widget-code="fabtrack_missions"]:not([data-vh-variant="plein"])')
        # Toutes les bannières chaudes sont affichées en tuile.
        self.assertIn(
            base + ' .mission-chaud-banniere,\n'
            + base + ' .mission-chaud-banniere.est-active {\n'
            '    display: flex !important;', self.css)
        # Le tableau « le reste » est visible sous les missions chaudes.
        bloc = self.css.split(base + ' .missions-section--reste {', 1)[1].split('}', 1)[0]
        self.assertIn('display: flex !important', bloc)
        self.assertIn('flex: 1 1 auto !important', bloc)
        self.assertIn(base + ' .missions-table-corps {', self.css)
        self.assertIn(base + ' .missions-table tbody {', self.css)
        # Pas de texte tronqué par ellipse sur les titres en Pundus.
        for selecteur in (
            ' .mission-titre {',
            ' .mission-desc {',
            ' .missions-table .titre {',
        ):
            bloc = ('body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
                    '[data-widget-code="fabtrack_missions"]' + selecteur)
            regle = self.css.split(bloc, 1)[1].split('}', 1)[0]
            self.assertIn('white-space: normal !important', regle, bloc)
            self.assertIn('text-overflow: clip !important', regle, bloc)
        # Tuile étroite : 2 ou 3 cartes chaudes sur une ligne (1 carte reste
        # pleine largeur) et lignes compactes.
        self.assertNotIn(base + ' .missions-etroit .missions-chaudes {\n    grid-template-columns',
                         self.css)
        bloc = (base + ' .missions-etroit .missions-chaudes--3 {')
        regle = self.css.split(bloc, 1)[1].split('}', 1)[0]
        self.assertIn('repeat(3, minmax(0, 1fr))', regle)
        # Les détails restent visibles en tuile étroite : description,
        # catégorie et dernière étape.
        bloc = base + ' .missions-etroit .missions-table .desc {'
        regle = self.css.split(bloc, 1)[1].split('}', 1)[0]
        self.assertIn('display: block !important', regle)
        bloc = (
            base + ' .missions-etroit .missions-table td:nth-child(3),\n'
            + base + ' .missions-etroit .missions-table td:nth-child(5) {'
        )
        regle = self.css.split(bloc, 1)[1].split('}', 1)[0]
        self.assertIn('display: block !important', regle)
        # Le plein écran garde sa grille de cartes et son tableau (hors :not).
        self.assertIn(
            'body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
            '[data-tone="planning"]',
            self.css,
        )

    def test_accent_fond_tous_les_widgets_pundus(self):
        # Toute cellule Pundus porteuse de data-tone prend la palette ;
        # sans data-tone, chaque widget garde sa couleur Pundus d'origine.
        base = 'body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
        self.assertIn(base + '[data-tone] {', self.css)
        # Les widgets à couleur figée dans leurs règles internes (barres des
        # stats et des imprimantes, jour PretGo) suivent aussi la palette.
        self.assertIn(base + '[data-tone] .widget-fabtrack-stats .fabtrack-repartition .type-bar',
                      self.css)
        self.assertIn(base + '[data-tone] .widget-imprimantes .printer-progress-bar', self.css)
        self.assertIn(base + '[data-tone] .widget-pretgo-menus .pm-day.is-today .pm-day-head',
                      self.css)
        # Dépendances externes : jetons propres, valeurs d'origine sans accent.
        for jeton, defaut in (
            ('--dep-ink', '#1c1b16'), ('--dep-line', 'rgba(28, 27, 22, 0.42)'),
            ('--dep-tile', '#efe2c4'), ('--dep-hot-bg', '#f8e4ad'),
        ):
            bloc_defaut = self.css.split(
                'body.dashboard-tv.pundus .dashboard-widget[data-widget-code="fabtrack_dependances"] {',
                1,
            )[1].split('}', 1)[0]
            self.assertIn(f'{jeton}: {defaut};', bloc_defaut)
            self.assertIn(f'{jeton}: var(--p-', self.css.split(base + '[data-tone] {', 1)[1].split('}', 1)[0])
        # Aucun widget Pundus sans accent ne reçoit la palette : les palettes
        # restent liées à la présence de data-tone.
        self.assertIn('if (teinte) cell.dataset.tone = teinte;', self.dashboard_js)
        self.assertIn('else delete cell.dataset.tone;', self.dashboard_js)
        # Le style Classique garde son accent limité à Missions.
        verre = (APP / 'static' / 'css' / 'verre-halo.css').read_text(encoding='utf-8')
        self.assertIn(
            'body.dashboard-tv:not(.pundus) .dashboard-widget[data-widget-code="fabtrack_missions"][data-tone] .widget {\n    --fs-w-accent: var(--vh-accent);',
            verre,
        )
        self.assertNotIn('body.dashboard-tv:not(.pundus) .dashboard-widget[data-tone="production"]',
                         verre)


    def test_timer_pundus_refonte_sur_la_charte(self):
        base = ('body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
                '[data-widget-code="timer"]')
        bloc = self.css.split(base + ' .widget-timer .timer-content {', 1)[1].split('}', 1)[0]
        self.assertIn('padding:', bloc)
        self.assertIn('overflow: hidden !important;', bloc)
        entete = self.css.split(base + ' .widget-timer h3 {', 1)[1].split('}', 1)[0]
        self.assertIn('"Luckiest Guy"', entete)
        self.assertIn('color: var(--p-ink) !important;', entete)
        # Chiffres proportionnés au cadre par requêtes de conteneur (cqw/cqh)
        # et non plus par une taille fixe en px.
        valeur = self.css.split(
            base + ' .widget-timer .timer-value,\n' + base
            + ' .widget-timer .timer-display.timer-display--compact .timer-value {',
            1,
        )[1].split('}', 1)[0]
        self.assertIn('font-size: calc(min(58cqw, 34cqh) * var(--ws, 1)) !important;', valeur)
        self.assertIn('color: var(--p-ink) !important;', valeur)
        # Le panneau reste en palette Pundus : jaune sans accent, palette
        # d'accent (--p-panel) quand data-tone est posé.
        self.assertIn(base + ' .widget-timer {', self.css)
        self.assertNotIn('background: #f7c64a', self.css)
        for ton in ('production', 'planning', 'parc', 'accueil', 'rouge',
                    'rose', 'violet', 'orange', 'brun', 'ardoise'):
            for prefixe in ('body.dashboard-tv.pundus .dashboard-grid .dashboard-widget',
                            'body.dashboard-tv.pundus.vh-clair .dashboard-grid .dashboard-widget'):
                self.assertIn(f'{prefixe}[data-tone="{ton}"]', self.css)
        # Automatique : aucun mapping par défaut pour Timer, il garde son jaune.
        self.assertNotIn("timer: '", self.dashboard_js)

    def test_missions_repli_fond_opaque_et_surfaces_solides(self):
        base = ('body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
                '[data-widget-code="fabtrack_missions"]\n'
                '    .widget.widget-fabtrack-missions.missions-repli')
        racine = self.missions_css.split(base + ' {', 1)[1].split('}', 1)[0]
        self.assertIn('background-color: var(--p-panel) !important;', racine)
        self.assertIn('background-image: var(--p-grain) !important;', racine)
        self.assertIn('color: var(--p-ink) !important;', racine)
        repli = self.missions_css.split(
            '.widget.widget-fabtrack-missions.missions-repli {', 1)[1]
        for morceau in (
            'missions-repli .missions-bandeau-compteurs {',
            'missions-repli .missions-table tr.js-mission-ligne {',
            'missions-repli .mission-chaud-banniere.est-active,',
        ):
            bloc = repli.split(morceau, 1)[1].split('}', 1)[0]
            self.assertIn('background: var(--p-tile) !important;', bloc, morceau)
            self.assertIn('color: var(--p-ink) !important;', bloc, morceau)
        # Bandeau et lignes : fond tuile opaque, encre sur tuile >= 4,5 pour
        # les dix accents, en thème clair comme en sombre.
        base_pal = 'body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
        clair_pal = 'body.dashboard-tv.pundus.vh-clair .dashboard-grid .dashboard-widget'
        for prefixe in (base_pal, clair_pal):
            for ton in ('production', 'planning', 'parc', 'accueil', 'rouge',
                        'rose', 'violet', 'orange', 'brun', 'ardoise'):
                p = self._palette_missions(f'{prefixe}[data-tone="{ton}"]')
                self.assertGreaterEqual(self._contraste(p['ink'], p['tile']), 4.5,
                                        f'repli {ton}')
        # Le repli ne laisse plus de surface translucide (color-mix ... transparent)
        # sur le bandeau, les cartes et les lignes.
        self.assertNotIn('transparent) !important;', repli)


class PundusApiTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import models
        cls.models = models
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-pundus-')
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

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            cls.models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        cls = type(self)
        conn = self.models.get_db()
        try:
            conn.execute("UPDATE theme SET mode = 'light', style = 'pundus' WHERE id = 1")
            conn.commit()
        finally:
            conn.close()
        self.anon = self.app.test_client()
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
            session['session_version'] = self.app.extensions[
                'fabsuite_auth'
            ].session_version()

    def test_theme_public_et_style_par_defaut(self):
        reponse = self.anon.get('/api/theme')
        self.assertEqual(reponse.status_code, 200)
        data = reponse.get_json()['data']
        self.assertEqual(data['style'], 'pundus')
        self.assertEqual(data['mode'], 'light')

    def test_ecriture_style_et_mode_reservee_admin(self):
        refus = self.anon.put('/api/theme', json={'style': 'classique'})
        self.assertEqual(refus.status_code, 401)
        accepte = self.admin.put('/api/theme', json={'style': 'classique', 'mode': 'light'})
        self.assertEqual(accepte.status_code, 200, accepte.data)
        self.assertEqual(accepte.get_json()['data']['style'], 'classique')
        self.assertEqual(accepte.get_json()['data']['mode'], 'light')
        accepte = self.admin.put('/api/theme', json={'style': 'pundus', 'mode': 'dark'})
        self.assertEqual(accepte.status_code, 200)
        self.assertEqual(accepte.get_json()['data']['style'], 'pundus')
        self.assertEqual(accepte.get_json()['data']['mode'], 'dark')

    def test_style_invalide_ignore_et_ancien_mode_accepte(self):
        avant = self.anon.get('/api/theme').get_json()['data']
        reponse = self.admin.put('/api/theme', json={'style': 'fluo', 'mode': 'clair'})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        data = reponse.get_json()['data']
        self.assertEqual(data['style'], avant['style'])
        self.assertEqual(data['mode'], 'light')

    def test_corps_non_objet_refuse_proprement(self):
        reponse = self.admin.put('/api/theme', json=['pundus'])
        self.assertEqual(reponse.status_code, 400)
        self.assertFalse(reponse.get_json()['success'])

    def test_page_dashboard_porte_le_style_serveur(self):
        html = self.anon.get('/').get_data(as_text=True)
        self.assertRegex(html, r'<body class="dashboard-tv pundus"')
        self.assertNotIn('fonts.googleapis.com', html)
        self.assertIn('/static/css/pundus.css', html)
        self.assertIn('id="pundus-rough"', html)
        self.admin.put('/api/theme', json={'style': 'classique'})
        html = self.anon.get('/').get_data(as_text=True)
        self.assertRegex(html, r'<body class="dashboard-tv"')
        self.assertIn('fonts.googleapis.com', html)
        self.assertIn('/static/css/pundus.css', html)

    def test_page_ecran_2_suit_le_style(self):
        self.admin.put('/api/theme', json={'style': 'pundus'})
        html = self.anon.get('/ecran/2').get_data(as_text=True)
        self.assertRegex(html, r'<body class="dashboard-tv pundus"')
        self.admin.put('/api/theme', json={'style': 'classique'})
        html = self.anon.get('/ecran/2').get_data(as_text=True)
        self.assertNotIn('dashboard-tv pundus', html)

    def test_parametres_page_contient_le_selecteur_global(self):
        html = self.admin.get('/parametres').get_data(as_text=True)
        self.assertIn('id="param-style"', html)
        self.assertIn('Style du tableau de bord', html)
        self.assertIn('Mode (thème du tableau de bord)', html)


class PundusMigrationTest(unittest.TestCase):

    def test_base_existante_sans_colonne_style(self):
        import models
        tmp = tempfile.mkdtemp(prefix='fabboard-pundus-migr-')
        orig = getattr(models, 'DB_PATH', None)
        try:
            models.DB_PATH = os.path.join(tmp, 'fabboard.db')
            models.init_db()
            conn = sqlite3.connect(models.DB_PATH)
            conn.executescript('''
                DROP TABLE theme;
                CREATE TABLE theme (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    mode TEXT DEFAULT 'light',
                    couleur_primaire TEXT DEFAULT '#ff6b35',
                    couleur_secondaire TEXT DEFAULT '#004e89',
                    couleur_succes TEXT DEFAULT '#28a745',
                    couleur_danger TEXT DEFAULT '#dc3545',
                    couleur_warning TEXT DEFAULT '#ffc107',
                    couleur_info TEXT DEFAULT '#17a2b8',
                    transition_speed INTEGER DEFAULT 1000
                );
                INSERT INTO theme (id, mode) VALUES (1, 'dark');
            ''')
            conn.commit()
            conn.close()
            models.migrate_db()
            theme = models.get_theme()
            self.assertEqual(theme['style'], 'pundus')
            self.assertEqual(theme['mode'], 'dark')
            # Idempotence : rejouer migrate_db ne casse rien.
            models.migrate_db()
            self.assertEqual(models.get_theme()['style'], 'pundus')
        finally:
            if orig is not None:
                models.DB_PATH = orig
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
