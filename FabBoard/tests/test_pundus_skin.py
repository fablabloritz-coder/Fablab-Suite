"""Contrats du skin Pundus FabBoard 3.51.2.

Variables à trois niveaux (thème global, skin, widget), thèmes clair et sombre
sur les mêmes jetons, tailles tuile/large/plein/murale, accents de catégorie,
skin Classique toujours sélectionnable et isolé, contrastes WCAG AA calculés
sur les jetons réels, aucune valeur couleur en dur dans les composants Pundus.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))
import models  # noqa: E402

TOKENS = APP / 'static' / 'css' / 'fabboard-tokens.css'
PUNDUS = APP / 'static' / 'css' / 'pundus.css'
REFONTE = APP / 'static' / 'css' / 'refonte.css'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
SLIDES_HTML = APP / 'templates' / 'slides.html'
PARAMETRES_HTML = APP / 'templates' / 'parametres.html'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
PARAMETRES_JS = APP / 'static' / 'js' / 'parametres.js'
API = APP / 'routes' / 'api_dashboard.py'
MODELS = APP / 'models.py'
VERSION = APP / 'routes' / '__init__.py'
NOTES = APP / 'static' / 'release-notes.json'

CATEGORIES = ('cream', 'ochre', 'lav', 'brown', 'blue', 'green', 'coral', 'orange', 'rose', 'slate')
TAILLES = ('tuile', 'large', 'plein', 'murale')


def luminance(hexa):
    hexa = hexa.lstrip('#')
    canaux = [int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canaux]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contraste(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def variables(css):
    return dict(re.findall(r'(--fb-[a-z0-9-]+):\s*([^;]+);', css))


class PundusTokensTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tokens = TOKENS.read_text(encoding='utf-8')
        cls.pundus = PUNDUS.read_text(encoding='utf-8')
        cls.refonte = REFONTE.read_text(encoding='utf-8')
        cls.vars = variables(cls.tokens)

    def test_feuilles_chargees_dans_l_ordre(self):
        for page in (DASHBOARD_HTML.read_text(encoding='utf-8'),
                     SLIDES_HTML.read_text(encoding='utf-8')):
            self.assertLess(page.index('css/refonte.css'), page.index('css/fabboard-tokens.css'))
            self.assertLess(page.index('css/fabboard-tokens.css'), page.index('css/pundus.css'))
            self.assertIn("css/fabboard-tokens.css') }}?v={{ app_version }}", page)
            self.assertIn("css/pundus.css') }}?v={{ app_version }}", page)

    def test_trois_niveaux_de_variables(self):
        # Niveau 1 (global/thème), niveau 2 (app/skin), niveau 3 (widget).
        for marqueur in (
            'NIVEAU GLOBAL / THÈME',
            'NIVEAU APP / SKIN',
            'NIVEAU WIDGET',
            ':root {',
            'body.dashboard-tv[data-fb-skin="pundus"] {',
            '.dashboard-widget[data-taille="tuile"]',
            '.dashboard-widget[data-taille="large"]',
            '.dashboard-widget[data-taille="plein"]',
            '.dashboard-widget[data-taille="murale"]',
            '.dashboard-widget[data-fond]',
            '.dashboard-widget.fs-widget-theme-clair',
            '.dashboard-widget.fs-widget-theme-sombre',
        ):
            self.assertIn(marqueur, self.tokens, marqueur)

    def test_variables_visuelles_couleurs_typo_traits_rayons_espacements_ombres_z_durees_grain(self):
        attendus = (
            '--fb-space-1', '--fb-space-4', '--fb-stroke-3', '--fb-stroke-4',
            '--fb-radius-a', '--fb-radius-ribbon', '--fb-radius-badge',
            '--fb-shadow-card-clair', '--fb-shadow-card-sombre',
            '--fb-size-6', '--fb-size-12', '--fb-font-display',
            '--fb-font-title', '--fb-font-body', '--fb-dur-fast',
            '--fb-dur-base', '--fb-dur-slide', '--fb-dur-progress',
            '--fb-z-grain', '--fb-z-content', '--fb-z-ribbon', '--fb-z-top',
            '--fb-grain-image', '--fb-grain-size', '--fb-grain-opacity-clair',
            '--fb-grain-opacity-sombre', '--fb-mascot-image',
            '--fb-mascot-opacity-clair', '--fb-mascot-opacity-sombre',
            '--fb-skin-page-bg', '--fb-skin-ribbon-bg', '--fb-skin-badge-bg',
            '--fb-skin-font-title', '--fb-skin-font-number',
            '--fb-font-hand', '--fb-skin-font-hand',
            '--fb-c-outline', '--fb-c-outline-d',
            '--fb-z-mascot', '--fb-w-row-title-size',
            '--fb-ribbon-notch-size', '--fb-ribbon-pad-right',
        )
        for jeton in attendus:
            self.assertIn(jeton, self.vars, jeton)

    def test_deux_themes_complets_sur_les_memes_variables(self):
        for cat in CATEGORIES:
            for suffixe in ('', '-d'):
                for role in ('bg', 'ink', 'muted', 'inner'):
                    jeton = f'--fb-cat-{cat}-{role}{suffixe}'
                    self.assertRegex(self.vars.get(jeton, ''), r'^#[0-9a-fA-F]{6}$', jeton)
        # Le thème du widget bascule les rôles sémantiques vers la rampe sombre.
        sombre = self.tokens.split('.dashboard-widget.fs-widget-theme-sombre {', 1)[1].split('}', 1)[0]
        self.assertIn('--fb-p-card: var(--fb-cat-cream-bg-d);', sombre)
        self.assertIn('--fb-p-grain-opacity: var(--fb-grain-opacity-sombre);', sombre)
        self.assertIn('--fb-p-mascot-opacity: var(--fb-mascot-opacity-sombre);', sombre)
        self.assertIn('[data-fb-theme="sombre"]', self.tokens)

    def test_contrastes_des_categories_et_de_leurs_panneaux(self):
        for cat in CATEGORIES:
            for suffixe, mode in (('', 'clair'), ('-d', 'sombre')):
                fond = self.vars[f'--fb-cat-{cat}-bg{suffixe}']
                encre = self.vars[f'--fb-cat-{cat}-ink{suffixe}']
                attenue = self.vars[f'--fb-cat-{cat}-muted{suffixe}']
                panneau = self.vars[f'--fb-cat-{cat}-inner{suffixe}']
                for texte, nom in ((encre, 'encre'), (attenue, 'atténué')):
                    self.assertGreaterEqual(contraste(texte, fond), 4.5, f'{cat} {mode} {nom}/fond')
                if suffixe:
                    # En sombre, le panneau clair porte ses propres encres.
                    encre_p = self.vars[f'--fb-cat-{cat}-inner-ink-d']
                    attenue_p = self.vars[f'--fb-cat-{cat}-inner-muted-d']
                    self.assertRegex(encre_p, r'^#[0-9a-fA-F]{6}$')
                    self.assertRegex(attenue_p, r'^#[0-9a-fA-F]{6}$')
                else:
                    encre_p, attenue_p = encre, attenue
                for texte, nom in ((encre_p, 'encre'), (attenue_p, 'atténué')):
                    self.assertGreaterEqual(contraste(texte, panneau), 4.5, f'{cat} {mode} {nom}/panneau')
        # Textes secondaires vraiment lisibles de loin : un cran plus contrastés
        # qu'avant (5,14 mini en clair, 5,16 sur fond sombre, 9,17 sur panneau sombre).
        for cat in CATEGORIES:
            self.assertGreaterEqual(
                contraste(self.vars[f'--fb-cat-{cat}-muted'], self.vars[f'--fb-cat-{cat}-bg']),
                5.0, f'{cat} clair atténué/fond renforcé')
            self.assertGreaterEqual(
                contraste(self.vars[f'--fb-cat-{cat}-muted-d'], self.vars[f'--fb-cat-{cat}-bg-d']),
                5.0, f'{cat} sombre atténué/fond renforcé')
            self.assertGreaterEqual(
                contraste(self.vars[f'--fb-cat-{cat}-inner-muted-d'], self.vars[f'--fb-cat-{cat}-inner-d']),
                8.5, f'{cat} sombre atténué/panneau renforcé')
        ruban = self.vars['--fb-c-ribbon']
        encre_ruban = self.vars['--fb-c-ribbon-ink']
        self.assertGreaterEqual(contraste(encre_ruban, ruban), 4.5)
        self.assertGreaterEqual(contraste(self.vars['--fb-c-badge-ink'], self.vars['--fb-c-badge']), 4.5)

    def test_accents_par_categorie_et_data_fond(self):
        for code in ('fabtrack_missions', 'horloge', 'fabtrack_dependances',
                     'meteo', 'fabtrack_stats', 'fabtrack_depassements',
                     'imprimantes', 'activites', 'timer', 'compteurs'):
            self.assertIn(f'[data-widget-code="{code}"]', self.tokens, code)
        self.assertIn(':not([data-fond])', self.tokens)
        bloc = self.tokens.split('.dashboard-widget[data-fond]', 1)[1].split('}', 1)[0]
        for jeton in ('--fb-p-card: var(--fb-panneau);', '--fb-p-inner: var(--fb-tuile);',
                      '--fb-p-ink: var(--fb-encre);', '--fb-p-muted: var(--fb-attenue);'):
            self.assertIn(jeton, bloc)

    def test_quatre_tailles_sans_conflit(self):
        for taille in TAILLES:
            self.assertIn(f'[data-taille="{taille}"]', self.tokens, taille)
        # Chaque taille redéfinit les mêmes variables, jamais les composants.
        for jeton in ('--fb-w-pad', '--fb-w-gap', '--fb-w-header-h',
                      '--fb-w-title-size', '--fb-w-badge-size',
                      '--fb-w-body-size', '--fb-w-meta-size',
                      '--fb-w-number-size', '--fb-w-border', '--fb-w-shadow'):
            self.assertGreaterEqual(self.tokens.count(jeton + ':'), 4, jeton)
        js = DASHBOARD_JS.read_text(encoding='utf-8')
        self.assertIn("taille = estMural ? 'murale'", js)
        self.assertIn("dataset.layoutCode === 'mural_pundus'", js)

    def test_pundus_aucune_couleur_en_dur_et_aucun_px_de_composant(self):
        css = re.sub(r'/\*.*?\*/', '', self.pundus, flags=re.S)
        self.assertNotRegex(css, r'#[0-9a-fA-F]{3,8}\b')
        self.assertNotRegex(css, r'\brgba?\s*\(')
        self.assertNotRegex(css, r'\bhsla?\s*\(')
        # Les seuls px sont les seuils de requêtes de conteneur (non paramétrables).
        hors_requetes = '\n'.join(l for l in css.splitlines() if '@container' not in l)
        self.assertNotRegex(hors_requetes, r'\b\d+(?:\.\d+)?px\b')
        self.assertIn('var(--fb-skin-ribbon-bg)', css)
        self.assertIn('var(--fb-w-pad)', css)
        self.assertIn('var(--fb-w-shadow)', css)
        self.assertIn('var(--fb-p-grain-opacity)', css)

    def test_widgets_et_classique_sans_valeur_brute_hors_jetons(self):
        # Toute valeur visuelle des widgets et de refonte.css passe par un
        # jeton ; seuls restent : définitions de jetons et seuils de requête.
        widgets = sorted((APP / 'templates' / 'widgets').glob('*.html'))
        for chemin in widgets:
            texte = chemin.read_text(encoding='utf-8')
            self.assertNotRegex(texte, r'#[0-9a-fA-F]{3,8}\b', chemin.name)
            hors_requetes = '\n'.join(
                l for l in texte.splitlines()
                if '@container' not in l and '@media' not in l
            )
            self.assertNotRegex(hors_requetes, r'\b\d+(?:\.\d+)?px\b', chemin.name)
        hors_jetons = '\n'.join(
            l for l in self.refonte.splitlines()
            if not re.match(r'^\s*--[a-z0-9-]+\s*:', l)
            and '@container' not in l and '@media' not in l
        )
        self.assertNotRegex(hors_jetons, r'#[0-9a-fA-F]{3,8}\b')
        self.assertNotRegex(hors_jetons, r'\b\d+(?:\.\d+)?px\b')
        # La page pose le skin Pundus par défaut dès le HTML serveur.
        base = (APP / 'templates' / 'base.html').read_text(encoding='utf-8')
        self.assertIn('data-fb-skin="pundus"', base)
        self.assertIn('data-fb-theme="clair"', base)

    def test_pundus_isole_le_skin_classique(self):
        # Toutes les règles de composants Pundus sont préfixées par le skin :
        # avec data-fb-skin="classique", seule refonte.css s'applique.
        for ligne in self.pundus.splitlines():
            if ' {' not in ligne:
                continue
            selecteur = ligne.split('{', 1)[0].strip()
            if selecteur.startswith('@'):
                continue
            self.assertTrue(selecteur.startswith('body.dashboard-tv[data-fb-skin="pundus"]'),
                            selecteur)
        self.assertNotIn('data-fb-skin', self.refonte)
        js = DASHBOARD_JS.read_text(encoding='utf-8')
        self.assertIn("document.body.dataset.fbSkin = skin;", js)
        self.assertIn("theme.style === 'classique'", js)

    def test_degradation_etroite_et_basse(self):
        for extrait in (
            '@container fb-carte (max-width: 420px)',
            '@container fb-carte (max-height: 220px)',
            'overflow: hidden !important;',
            'min-width: 0;',
            'text-overflow: ellipsis;',
            'display: none !important;',
        ):
            self.assertIn(extrait, self.pundus, extrait)
        # Le thème classique garde ses règles de dégradation d'origine.
        self.assertIn('@container fb-carte (max-height: 220px)', self.refonte)

    def test_polices_embarquees_et_grains_attendus(self):
        fonts = (APP / 'static' / 'fonts' / 'fonts.css').read_text(encoding='utf-8')
        for police in ('Luckiest Guy', 'Kalam', 'Inter Tight', 'Inter'):
            self.assertIn(police, fonts)
        self.assertNotIn('http', fonts)
        self.assertIn("url('./Kalam-Bold-latin.woff2')", fonts)
        self.assertTrue((APP / 'static' / 'fonts' / 'Kalam-Bold-latin.woff2').is_file())
        self.assertTrue((APP / 'static' / 'fonts' / 'LICENSE-Kalam.txt').is_file())
        self.assertIn("'Luckiest Guy'", self.vars['--fb-font-display'])
        self.assertIn("'Kalam'", self.vars['--fb-font-hand'])
        self.assertIn("'Inter Tight'", self.vars['--fb-font-title'])
        self.assertIn("'Inter'", self.vars['--fb-font-body'])
        self.assertIn("url('../img/fb-grain.png')", self.vars['--fb-grain-image'])
        self.assertIn("url('../img/pundus-mascotte.svg')", self.vars['--fb-mascot-image'])
        self.assertTrue((APP / 'static' / 'img' / 'pundus-mascotte.svg').is_file())
        # La mascotte doit rester un SVG XML valide (pas de « -- » dans un commentaire).
        mascotte = (APP / 'static' / 'img' / 'pundus-mascotte.svg').read_text(encoding='utf-8')
        ET.fromstring(mascotte)
        for commentaire in re.findall(r'<!--(.*?)-->', mascotte, re.S):
            self.assertNotIn('--', commentaire)
        # Filigrane visible : encre sombre sur carte sombre et claire, jamais inversé.
        self.assertEqual(self.vars['--fb-mascot-filter-clair'], 'none')
        self.assertEqual(self.vars['--fb-mascot-filter-sombre'], 'none')
        self.assertGreaterEqual(float(self.vars['--fb-mascot-opacity-clair']), 0.16)
        self.assertGreaterEqual(float(self.vars['--fb-mascot-opacity-sombre']), 0.20)
        # Calque de référence : grain discret mais présent (ni absent, ni envahissant).
        self.assertGreaterEqual(float(self.vars['--fb-grain-opacity-clair']), 0.18)
        self.assertLessEqual(float(self.vars['--fb-grain-opacity-clair']), 0.35)
        self.assertGreaterEqual(float(self.vars['--fb-grain-opacity-sombre']), 0.20)
        self.assertLessEqual(float(self.vars['--fb-grain-opacity-sombre']), 0.35)
        self.assertEqual(self.vars['--fb-grain-blend-sombre'], 'multiply')
        self.assertGreater(int(self.vars['--fb-z-grain']), int(self.vars['--fb-z-mascot']))
        self.assertIn('filter: var(--fb-p-mascot-filter);', self.pundus)

    def test_pundus_contours_titres_manuscrits_et_liste_dense(self):
        # Contours : l'encre de contour, pas l'encre de texte (crème en sombre).
        self.assertIn('solid var(--fb-p-outline)', self.pundus)
        self.assertNotIn('solid var(--fb-p-ink)', self.pundus)
        self.assertIn('--fb-p-outline: var(--fb-c-outline);', self.tokens)
        self.assertIn('--fb-p-outline: var(--fb-c-outline-d);', self.tokens)
        # Bandeau de mission chaude : classe au singulier, réellement stylée.
        self.assertIn('.mission-chaud-banniere', self.pundus)
        self.assertNotIn('.missions-chaud-banniere', self.pundus)
        # Titres manuscrits Kalam, casse naturelle pour les missions.
        self.assertIn('font-family: var(--fb-skin-font-hand) !important;', self.pundus)
        self.assertIn('.missions-detail-titre {', self.pundus)
        self.assertIn('text-transform: uppercase !important;', self.pundus)
        # Liste large dense : ni tirets vides, ni descriptions redondantes.
        self.assertIn('.missions-vide', self.pundus)
        self.assertIn('td:has(> .missions-vide)', self.pundus)
        self.assertIn('grid-template-areas: "titre titre titre" "cat etat retard";', self.pundus)
        self.assertIn('.missions-avec-detail .missions-table .desc', self.pundus)
        # Panneaux intérieurs en sombre : dépendances, dépassements et
        # tableaux à lignes alternées portent les encres du papier clair.
        dep = self.pundus.split('/* ========== DÉPENDANCES ========== */', 1)[1]
        dep = dep.split('/* ========== DÉPASSEMENTS', 1)[0]
        self.assertIn('color: var(--fb-p-inner-muted) !important;', dep)
        self.assertIn('.dep-sous-titre {\n    color: var(--fb-p-muted) !important;', dep)
        self.assertIn('background: var(--fb-p-outline) !important;\n    color: var(--fb-p-inner) !important;', dep)
        depass = self.pundus.split('/* ========== DÉPASSEMENTS', 1)[1]
        depass = depass.split('/* ========== TEXTES', 1)[0]
        self.assertIn('color: var(--fb-p-inner-muted) !important;', depass)
        self.assertNotIn('color: var(--fb-p-muted) !important;', depass)
        self.assertIn('color: var(--fb-p-inner-ink) !important;', self.pundus.split('.fb-table tbody tr:nth-child(even)', 1)[1].split('}', 1)[0])
        # Ruban court, bord écorné et ombre.
        self.assertIn('width: fit-content;', self.pundus)
        self.assertIn('align-self: flex-start;', self.pundus)
        self.assertIn('header.missions-widget-entete::after', self.pundus)
        self.assertIn('box-shadow: var(--fb-shadow-ribbon) !important;', self.pundus)


    def test_en_tetes_sans_ruban_ni_coin_ecorne(self):
        # Calque de référence : les rubans crème à coin écorné sont neutralisés
        # en Pundus (surcharges en fin de feuille) ; l'en-tête redevient un
        # simple titre noir en gras avec une pastille d'icône sombre.
        bloc = self.pundus.split('CALQUE DE RÉFÉRENCE', 1)[1]
        after = bloc.split('header.missions-widget-entete::after {', 1)[1].split('}', 1)[0]
        self.assertIn('content: none !important;', after)
        self.assertIn('display: none !important;', after)
        entete = bloc.split('body.dashboard-tv[data-fb-skin="pundus"] .fb-entete,', 1)[1].split('}', 1)[0]
        self.assertIn('padding: 0 !important;', entete)
        self.assertIn('background: transparent !important;', entete)
        self.assertIn('border: 0 !important;', entete)
        # Plus de bandeau crème de compteurs sur grand écran ni de badge d'en-tête.
        self.assertIn('.fb-badge {\n    display: none !important;', self.pundus)
        self.assertIn('@container fb-carte (min-height: 1041px)', self.pundus)
        self.assertIn('.missions-compteurs-zone {\n        display: none !important;', self.pundus)

    def test_calque_de_reference_palette_et_structure(self):
        # Teintes relevées sur la capture de référence, posées en jetons.
        attendus = {
            '--fb-ref-navy': '#0d1a2b', '--fb-ref-ochre': '#f0b54a',
            '--fb-ref-lavender': '#b59ee7', '--fb-ref-terracotta': '#b97a5d',
            '--fb-ref-cream': '#f6e7c3', '--fb-ref-cream-2': '#fbf1d8',
            '--fb-ref-ink': '#1b1712', '--fb-ref-muted': '#33271b',
            '--fb-ref-rule': '#5b4a32', '--fb-ref-accent': '#e0664f',
        }
        for jeton, valeur in attendus.items():
            self.assertEqual(self.vars.get(jeton, '').lower(), valeur, jeton)
        # Widgets visibles du vrai tableau : ochre, lavande, terracotta.
        self.assertIn('--fb-p-card: var(--fb-ref-ochre);', self.tokens)
        self.assertIn('--fb-p-card: var(--fb-ref-lavender);', self.tokens)
        self.assertIn('--fb-p-card: var(--fb-ref-terracotta);', self.tokens)
        # Double filet sombre + filet intérieur clair, coins très arrondis, sans ombre dure.
        bloc = self.pundus.split('CALQUE DE RÉFÉRENCE', 1)[1]
        self.assertIn('box-shadow: inset 0 0 0 var(--fb-skin-filet-w) var(--fb-p-inner) !important;', bloc)
        self.assertIn('border-radius: var(--fb-skin-radius-card) !important;', bloc)
        self.assertIn('--fb-skin-filet-w:', self.tokens)
        self.assertIn('--fb-skin-radius-card:', self.tokens)
        # Volet « mission mise en avant » en fiche crème à droite.
        self.assertIn('.missions-detail {', bloc)
        self.assertIn('background: var(--fb-p-inner) !important;', bloc)
        self.assertIn('grid-template-columns: minmax(0, 1.65fr) minmax(0, 0.95fr) !important;', bloc)
        # Lignes compactes : barre d'accent à gauche et titre manuscrit.
        self.assertIn('border-left:', bloc)
        self.assertIn('font-family: var(--fb-skin-font-hand) !important;', bloc)
        # Compte à rebours : trois cases crème, y compris quand le timer est expiré.
        self.assertIn('.widget-timer .timer-display[hidden] {', bloc)
        self.assertIn('display: flex !important;', bloc)
        self.assertIn('background: var(--fb-p-inner) !important;', bloc)
        self.assertIn('.widget-timer .timer-termine,', bloc)
        # Horloge : « Heure actuelle » en petites capitales, date puis heure noire.
        self.assertIn('content: "Heure actuelle";', bloc)
        self.assertIn('.widget-horloge .horloge-date {', bloc)
        self.assertIn('display: block !important;', bloc)
        self.assertIn('.widget-horloge .horloge-heure {', bloc)
        # Mascotte au trait visible et grain discret.
        self.assertIn('opacity: var(--fb-p-mascot-opacity) !important;', bloc)
        self.assertIn('opacity: var(--fb-p-grain-opacity) !important;', self.pundus)
        # Gabarit Missions : héros Pundus avec coche, libellé singulier et badge,
        # sans toucher au héros Classique.
        missions = (APP / 'templates' / 'widgets' / 'fabtrack_missions.html').read_text(encoding='utf-8')
        self.assertIn("document.body.dataset.fbSkin === 'pundus'", missions)
        self.assertIn('hero-check', missions)
        self.assertIn('hero-badge', missions)
        self.assertIn("valeur === 1 ? 'mission à faire' : 'missions à faire'", missions)
        self.assertIn("' + labelPundus + '</div>'", missions)
        # Le héros Classique garde son ancien libellé et sa structure.
        self.assertIn("'<div class=\"hero-meta\"><div class=\"hero-label\">' + label + '</div></div></div>';", missions)

    def test_missions_densite_adaptative_sans_ligne_coupee(self):
        # Toutes les cartes larges (avec ou sans volet détail) partagent la liste
        # dense en cartes ; seule la description reste masquée en mode détail.
        self.assertGreaterEqual(
            self.pundus.count('.widget-fabtrack-missions:not(.missions-etroit) .missions-table'), 10)
        self.assertEqual(
            self.pundus.count('.missions-avec-detail .missions-table'), 1,
            'seule la règle desc du mode détail garde .missions-avec-detail')
        self.assertIn('.missions-avec-detail .missions-table .desc', self.pundus)
        # En dessous de la hauteur où la liste dense tient juste (carte
        # 1920×1080 = 1054 px), hero et section chaude vide s'effacent, chaque
        # mission tient sur deux lignes compactes (titre entier puis pastilles)
        # et les huit tiennent sans défilement.
        bloc = self.pundus.split('@container fb-carte (max-height: 1040px)', 1)[1].split('\n}\n', 1)[0]
        for attendu in (
            '.missions-section--chaudes:has(.missions-chaud-vide)',
            '.hero {',
            'grid-template-areas: "titre titre titre" "cat etat retard";',
            'padding: var(--fb-space-1) var(--fb-w-row-pad) !important;',
            'white-space: nowrap;',
            'text-overflow: ellipsis;',
            '.missions-table .desc {',
        ):
            self.assertIn(attendu, bloc, attendu)
        # Aucune valeur en dur : la densité reste pilotée par les jetons.
        self.assertIn('gap: calc(var(--fb-space-1) * 0.75);', bloc)
        self.assertIn('font-size: var(--fb-size-5) !important;', bloc)
        # Carte large sans volet détail : rembourrage vertical réduit pour que
        # service + titre + description + pastilles tiennent en huit lignes.
        self.assertIn(
            'padding: calc(var(--fb-w-row-pad) * 0.75) var(--fb-w-row-pad) !important;', self.pundus)
        self.assertIn(
            '.widget-fabtrack-missions:not(.missions-etroit):where(:not(.missions-avec-detail)) .missions-table tr.js-mission-ligne',
            self.pundus)


class PundusReglagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = API.read_text(encoding='utf-8')
        cls.models = MODELS.read_text(encoding='utf-8')
        cls.parametres = PARAMETRES_HTML.read_text(encoding='utf-8')
        cls.parametres_js = PARAMETRES_JS.read_text(encoding='utf-8')

    def test_skin_selectionnable_et_api(self):
        self.assertIn('id="param-skin"', self.parametres)
        for valeur in ('pundus', 'classique'):
            self.assertIn(f'value="{valeur}"', self.parametres)
        self.assertIn('STYLES_THEME = {\'pundus\': \'pundus\', \'classique\': \'classique\'}', self.api)
        self.assertIn("if cle_style == 'refonte':", self.api)
        self.assertIn("cle_style = 'pundus'", self.api)
        self.assertIn("data.get('skin', data.get('style'))", self.api)
        self.assertIn('theme[\'skin\']', self.api)

    def test_skin_charge_et_enregistre_dans_les_parametres(self):
        self.assertIn("body: JSON.stringify({ mode: params.theme, skin: params.skin })", self.parametres_js)
        self.assertIn("document.getElementById('param-skin')?.value || 'pundus'", self.parametres_js)
        self.assertIn("skinSelect.value = (theme.style === 'classique'", self.parametres_js)

    def test_migration_refonte_vers_pundus_sans_ecraser_classique(self):
        self.assertIn("style = 'pundus' WHERE style IS NULL OR style = '' OR style = 'refonte'",
                      self.models)
        self.assertIn("style TEXT DEFAULT 'pundus'", self.models)
        self.assertIn("VALUES (1, 'light', 'pundus'", self.models)

    def test_rotation_et_groupes_missions_conserves(self):
        missions = (APP / 'templates' / 'widgets' / 'fabtrack_missions.html').read_text(encoding='utf-8')
        for attendu in ("Aujourd'hui", 'Cette semaine', 'Plus tard', 'rotation', 'defilement'):
            self.assertIn(attendu, missions, attendu)


class PundusMigrationApiTest(unittest.TestCase):
    """Migration réelle (base temporaire) et PUT/GET /api/theme réels."""

    @classmethod
    def setUpClass(cls):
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
        cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        models.update_theme(style='pundus')

    def test_migration_refonte_devient_pundus_et_classique_est_conserve(self):
        models.update_theme(style='refonte')
        models.migrate_db()
        self.assertEqual(models.get_theme()['style'], 'pundus')
        models.update_theme(style='classique')
        models.migrate_db()
        self.assertEqual(models.get_theme()['style'], 'classique')

    def test_api_theme_skin_pundus_classique_et_alias_refonte(self):
        reponse = self.client.put('/api/theme', json={'mode': 'light', 'skin': 'classique'})
        self.assertEqual(reponse.status_code, 200)
        donnees = reponse.get_json()['data']
        self.assertEqual(donnees['skin'], 'classique')
        self.assertEqual(donnees['style'], 'classique')
        self.assertEqual(self.client.get('/api/theme').get_json()['data']['skin'], 'classique')
        reponse = self.client.put('/api/theme', json={'style': 'refonte'})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.get_json()['data']['skin'], 'pundus')
        self.assertEqual(self.client.put('/api/theme', json={'skin': 'inconnu'}).status_code, 400)


class PundusVersionTest(unittest.TestCase):
    def test_version_notes_et_readme(self):
        version = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', VERSION.read_text(encoding='utf-8')).group(1)
        notes = json.loads(NOTES.read_text(encoding='utf-8'))['history'][0]
        self.assertEqual(version, notes['version'])
        self.assertGreaterEqual(tuple(int(x) for x in version.split('.')), (3, 51, 0))
        self.assertIn(version, (APP / 'README.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
