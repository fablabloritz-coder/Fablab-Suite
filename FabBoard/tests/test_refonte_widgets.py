"""Contrats de la refonte des widgets FabBoard 3.49.0.

Un seul skin (`refonte.css`), thème clair par défaut, sombre par widget,
couleur de fond parmi dix accents, bloc de réglages commun dans un ordre
fixe, Tournée retirée, polices embarquées, contrastes WCAG AA (4,5:1)
calculés sur les jetons réels de la feuille.
"""
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
REFONTE = APP / 'static' / 'css' / 'refonte.css'
PALETTES = APP / 'static' / 'css' / 'refonte-palettes.css'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
SLIDES_HTML = APP / 'templates' / 'slides.html'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
FONTS = APP / 'static' / 'fonts'

ACCENTS = {
    'production': '#43b6e6', 'planning': '#f7c64a', 'parc': '#2cb98a',
    'accueil': '#35c2b0', 'rouge': '#ee5b57', 'rose': '#ef86b0',
    'violet': '#a98bf2', 'orange': '#f29a52', 'brun': '#bf8a63',
    'ardoise': '#8ea2b8',
}


def luminance(hexa):
    hexa = hexa.lstrip('#')
    canaux = [int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canaux]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contraste(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def bloc_jetons(css, selecteur):
    """Extrait les jetons --fb-* d'un bloc de thème."""
    bloc = css.split(selecteur, 1)[1].split('}', 1)[0]
    return dict(re.findall(r'(--fb-[a-z-]+):\s*(#[0-9a-fA-F]{6})', bloc))


def bloc_palette(css, nom, mode):
    """Jetons de la palette dérivée d'un accent pour un mode."""
    marqueur = f'[data-fond="{nom}"]'
    for bloc in css.split('}')[:-1]:
        if marqueur in bloc and f'fs-widget-theme-{mode}' in bloc and '--fb-panneau' in bloc:
            return dict(re.findall(r'(--fb-[a-z-]+):\s*(#[0-9a-fA-F]{6})', bloc))
    raise AssertionError(f'palette introuvable : {nom} {mode}')


class RefonteRessourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = REFONTE.read_text(encoding='utf-8')
        cls.dashboard = DASHBOARD_HTML.read_text(encoding='utf-8')
        cls.slides = SLIDES_HTML.read_text(encoding='utf-8')
        cls.slides_js = SLIDES_JS.read_text(encoding='utf-8')
        cls.dashboard_js = DASHBOARD_JS.read_text(encoding='utf-8')

    def test_un_seul_skin_charge_en_dernier(self):
        self.assertIn('css/refonte.css', self.dashboard)
        self.assertIn('css/refonte.css', self.slides)
        for ancien in ('pundus.css', 'pundus-animations.css', 'pundus-missions.css', 'verre-halo.css'):
            self.assertNotIn(ancien, self.dashboard, ancien)
            self.assertNotIn(ancien, self.slides, ancien)
            self.assertFalse((APP / 'static' / 'css' / ancien).exists(), ancien)
        self.assertLess(self.dashboard.index('css/widgets-theme.css'), self.dashboard.index('css/refonte.css'))
        self.assertNotIn('pundus-animations.js', self.dashboard)
        self.assertNotIn('class="pundus', self.dashboard)
        # Plus de sélecteur de variante de skin dans les réglages.
        parametres = (APP / 'templates' / 'parametres.html').read_text(encoding='utf-8')
        self.assertNotIn('param-style', parametres)

    def test_carte_squelette(self):
        self.assertIn('--fb-entete-h: 40px;', self.css)
        for extrait in (
            '.fb-entete {', '.fb-picto {', '.fb-titre {', '.fb-badge {',
            '.fb-corps {', '.fb-pied {', '.fb-pastille {',
            'border: 3px solid var(--fb-encre);',
            'border-radius: 18px 14px 22px 12px / 14px 20px 12px 18px;',
            'box-shadow: 5px 5px 0 var(--fb-ombre);',
            'fb-grain.png',
            'font-size: min(64px, 22cqw, 46cqh);',
            'font-size: min(96px, 22cqw, 46cqh);',
            '@import url(\'./refonte-palettes.css\');',
        ):
            self.assertIn(extrait, self.css, extrait)
        entete = self.css.split('.fb-entete {', 1)[1].split('}', 1)[0]
        self.assertIn('height: var(--fb-entete-h);', entete)
        self.assertIn('background: var(--fb-entete);', entete)
        self.assertIn('border: 2px solid var(--fb-encre);', entete)
        picto = self.css.split('.fb-picto {', 1)[1].split('}', 1)[0]
        self.assertIn('background: var(--fb-picto-fond);', picto)
        self.assertIn('color: var(--fb-picto-encre);', picto)
        titre = self.css.split('.fb-titre {', 1)[1].split('}', 1)[0]
        self.assertIn('text-transform: uppercase;', titre)
        self.assertIn('font-family: var(--fb-police-titre);', titre)
        self.assertIn('color: var(--fb-entete-encre);', titre)
        self.assertIn('21px', titre)
        pied = self.css.split('.fb-pied {', 1)[1].split('}', 1)[0]
        self.assertIn('12px', pied)

    def test_polices_embarquees_sans_cdn(self):
        fonts_css = (FONTS / 'fonts.css').read_text(encoding='utf-8')
        self.assertIn('Luckiest Guy', fonts_css)
        self.assertIn('Inter Tight', fonts_css)
        self.assertIn('Inter', fonts_css)
        self.assertNotIn('http', fonts_css)
        for nom in ('LuckiestGuy-latin.woff2', 'LuckiestGuy-latin-ext.woff2',
                    'LICENSE-LuckiestGuy.txt',
                    'Inter-latin.woff2', 'Inter-latin-ext.woff2',
                    'InterTight-latin.woff2', 'InterTight-latin-ext.woff2',
                    'LICENSE-Inter.txt', 'LICENSE-InterTight.txt'):
            self.assertTrue((FONTS / nom).is_file(), nom)
        self.assertIn('--fb-police-titre: \'Luckiest Guy\'', self.css)
        self.assertIn("@import url('../fonts/fonts.css');", self.css)
        base = (APP / 'templates' / 'base.html').read_text(encoding='utf-8')
        self.assertNotIn('fonts.googleapis.com', base)
        self.assertNotIn('fonts.googleapis.com', self.dashboard)


class RefonteReglagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = SLIDES_JS.read_text(encoding='utf-8')
        cls.dash = DASHBOARD_JS.read_text(encoding='utf-8')

    def test_bloc_commun_ordre_fixe_et_une_seule_fois(self):
        bloc = self.js.split('function champsCommunsWidget(def) {', 1)[1].split('\n}', 1)[0]
        positions = [bloc.index(x) for x in (
            'INTITULE_FIELD(def.titre)', 'FOND_FIELD', 'THEME_FIELD',
            'ECHELLE_FIELD', "key: 'source_id'", 'RAFRAICHISSEMENT_FIELD')]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('def.source_types', bloc)
        self.assertEqual(self.js.count('champsCommunsWidget(def)'), 2)
        self.assertIn('fields: champsCommunsWidget(def).concat(def.fields || [])', self.js)

    def test_libelles_sans_pundus_ni_classique(self):
        for mot in ('Pundus', 'Classique', "label: 'Classique'"):
            self.assertNotIn(mot, self.js)
        # Seul reste le code technique du gabarit de slide (mural_pundus).
        self.assertEqual(self.js.count('pundus'), self.js.count('mural_pundus'))
        self.assertNotIn('ACCENT_FIELD', self.js)
        self.assertNotIn('pretgo_tournee', self.js)
        # L'ancien champ « Fond du widget » de l'Horloge et du Timer est retiré.
        for code in ('horloge', 'timer'):
            bloc = self.js.split(f'    {code}: {{', 1)[1].split('    },', 1)[0]
            self.assertNotIn("key: 'fond'", bloc)
            self.assertNotIn("key: 'couleur_fond'", bloc)
            self.assertNotIn("key: 'background'", bloc)

    def test_couleur_de_fond_dix_accents_et_neutre(self):
        bloc = self.js.split('const FOND_FIELD = {', 1)[1].split('};', 1)[0]
        for valeur in ACCENTS:
            self.assertIn(f"value: '{valeur}'", bloc, valeur)
        self.assertIn("value: 'neutre'", bloc)
        self.assertRegex(bloc, r"key: 'fond'[^\n]*label: 'Couleur de fond'")
        self.assertNotIn("value: 'auto'", bloc)
        self.assertIn("default: 'neutre'", bloc)

    def test_theme_clair_par_defaut(self):
        bloc = self.js.split('const THEME_FIELD = {', 1)[1].split('};', 1)[0]
        self.assertIn("default: 'clair'", bloc)
        self.assertIn("value: 'clair'", bloc)
        self.assertIn("value: 'sombre'", bloc)
        # Rendu : thème clair si absent, sombre seulement si demandé.
        self.assertIn("=== 'sombre'", self.dash)
        self.assertIn("const theme = ", self.dash)

    def test_echelle_et_rafraichissement_presents(self):
        self.assertIn('const ECHELLE_FIELD', self.js)
        bloc = self.js.split('const RAFRAICHISSEMENT_FIELD = {', 1)[1].split('};', 1)[0]
        self.assertIn("key: 'rafraichissement_secondes'", bloc)
        self.assertIn('default: 0', bloc)
        self.assertIn('programmerRafraichissementWidget', self.dash)
        self.assertIn('Math.max(5,', self.dash)

    def test_alias_legacy_remappes(self):
        for alias, canonique in (('fabtrack', 'fabtrack_stats'), ('graph_conso', 'fabtrack_conso'),
                                 ('machines', 'fabtrack_machines'), ('missions', 'fabtrack_missions')):
            self.assertIn(f'WIDGET_CONFIG_DEFINITIONS.{alias} = WIDGET_CONFIG_DEFINITIONS.{canonique}', self.js)

    def test_tournee_retiree(self):
        self.assertNotIn('pretgo_tournee', self.js)
        self.assertIn("WIDGETS_RETIRES = new Set(['pretgo_tournee'])", self.dash)
        self.assertNotIn('tournee.html', self.js)
        api = (APP / 'routes' / 'api_pretgo.py').read_text(encoding='utf-8')
        self.assertNotIn('/api/pretgo/tournee', api)
        self.assertNotIn('enrichir_tournee', api)
        self.assertFalse((APP / 'templates' / 'widgets' / 'pretgo_tournee.html').exists())
        modele = (APP / 'models.py').read_text(encoding='utf-8')
        self.assertIn("WHERE code = 'pretgo_tournee'", modele)
        self.assertIn("DELETE FROM widgets_disponibles WHERE id = ?", modele)


class RefonteContrastesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = REFONTE.read_text(encoding='utf-8')
        cls.clair = bloc_jetons(cls.css, 'body.dashboard-tv .fs-widget-theme-clair,')
        cls.sombre = bloc_jetons(cls.css, 'body.dashboard-tv .fs-widget-theme-sombre,')

    def test_jetons_clairs_de_la_charte(self):
        attendus = {'--fb-panneau': '#f3ecd7', '--fb-tuile': '#fbf6e6', '--fb-encre': '#1f1e19',
                    '--fb-trait': '#cdbf9d', '--fb-entete': '#ffb06d', '--fb-entete-encre': '#1f1e19',
                    '--fb-picto-fond': '#1f1e19', '--fb-picto-encre': '#fdf6e6',
                    '--fb-jaune': '#f6c445', '--fb-bleu': '#3cb5e4',
                    '--fb-vert': '#2db98c', '--fb-rouge': '#ee5b57'}
        for jeton, couleur in attendus.items():
            self.assertEqual(self.clair[jeton], couleur, jeton)

    def test_jetons_sombres_de_la_charte(self):
        attendus = {'--fb-panneau': '#24221b', '--fb-tuile': '#333027', '--fb-encre': '#f3ecd8',
                    '--fb-attenue': '#cbbfa5', '--fb-trait': '#6a6248', '--fb-rouge': '#f2857f',
                    '--fb-entete': '#60370b', '--fb-entete-encre': '#fdf6e6',
                    '--fb-jaune': '#f6c445', '--fb-bleu': '#6dc7e8', '--fb-vert': '#5ad3a8'}
        for jeton, couleur in attendus.items():
            self.assertEqual(self.sombre[jeton], couleur, jeton)
        self.assertIn('--fb-fond-page: #1a1914;', self.css)

    def test_contrastes_texte_clair_et_sombre(self):
        paires = [
            (self.clair['--fb-encre'], self.clair['--fb-panneau']),
            (self.clair['--fb-encre'], self.clair['--fb-tuile']),
            (self.clair['--fb-attenue'], self.clair['--fb-panneau']),
            (self.clair['--fb-attenue'], self.clair['--fb-tuile']),
            (self.sombre['--fb-encre'], self.sombre['--fb-panneau']),
            (self.sombre['--fb-encre'], self.sombre['--fb-tuile']),
            (self.sombre['--fb-attenue'], self.sombre['--fb-panneau']),
            (self.sombre['--fb-attenue'], self.sombre['--fb-tuile']),
        ]
        for texte, fond in paires:
            self.assertGreaterEqual(contraste(texte, fond), 4.5, f'{texte} sur {fond}')

    def test_contrastes_des_dix_accents_en_fond(self):
        palettes = PALETTES.read_text(encoding='utf-8')
        for nom in ACCENTS:
            for mode in ('clair', 'sombre'):
                jetons = bloc_palette(palettes, nom, mode)
                self.assertEqual(jetons['--fb-panneau'], ACCENTS[nom] if mode == 'clair' else jetons['--fb-panneau'])
                for texte in ('--fb-encre', '--fb-attenue'):
                    self.assertGreaterEqual(contraste(jetons[texte], jetons['--fb-panneau']), 4.5,
                                            f'{texte} sur fond {nom} {mode}')
                    self.assertGreaterEqual(contraste(jetons[texte], jetons['--fb-tuile']), 4.5,
                                            f'{texte} sur panneau {nom} {mode}')
                self.assertGreaterEqual(contraste(jetons['--fb-entete-encre'], jetons['--fb-entete']), 4.5,
                                        f'entete {nom} {mode}')

    def test_couleurs_detat_fixes_et_lisibles(self):
        etats = bloc_jetons(self.css, 'body.dashboard-tv {')
        for etat in ('faire', 'cours', 'retard'):
            fond = etats[f'--fb-etat-{etat}-bg']
            texte = etats[f'--fb-etat-{etat}-fg']
            self.assertGreaterEqual(contraste(texte, fond), 4.5, etat)
            self.assertIn(f'--fb-etat-{etat}-dot', etats)
        # Les palettes d'accent ne redéfinissent jamais les couleurs d'état.
        palettes = PALETTES.read_text(encoding='utf-8')
        self.assertNotIn('--fb-etat-', palettes)
        # Les pastilles du widget Missions pointent vers ces jetons fixes.
        self.assertIn('--fs-w-pill-blue-bg: var(--fb-etat-faire-bg);', self.css)
        self.assertIn('--fs-w-pill-coral-bg: var(--fb-etat-cours-bg);', self.css)
        self.assertIn('--fs-w-pill-red-bg: var(--fb-etat-retard-bg);', self.css)

    def test_contrastes_des_pastilles_de_sens(self):
        # Couleurs de sens sur le papier clair (texte en encre foncée dessus).
        for nom in ('--fb-rouge', '--fb-jaune', '--fb-bleu', '--fb-vert'):
            self.assertGreaterEqual(contraste('#1f1e19', self.clair[nom]), 4.5, f'encre sur {nom} clair')
        # Pastilles du thème sombre : lisibles sur la tuile sombre.
        for nom in ('--fb-rouge', '--fb-jaune', '--fb-bleu', '--fb-vert'):
            self.assertGreaterEqual(contraste(self.sombre[nom], self.sombre['--fb-tuile']), 4.5,
                                    f'{nom} sombre sur tuile sombre')


class RefonteRegressionsTest(unittest.TestCase):
    """Garde-fous des régressions visuelles de la 3.49.0.

    Anciens réglages (accent de catégorie, échelle), collision de classes avec
    la coquille des pages, grand panneau mural Pundus et lignes de grille trop
    basses ne doivent plus casser la charte.
    """

    @classmethod
    def setUpClass(cls):
        cls.css = REFONTE.read_text(encoding='utf-8')
        cls.dashboard_css = (APP / 'static' / 'css' / 'dashboard.css').read_text(encoding='utf-8')
        cls.style_css = (APP / 'static' / 'css' / 'style.css').read_text(encoding='utf-8')
        cls.dashboard_js = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.template = (APP / 'templates' / 'widgets' / 'fabtrack_missions.html').read_text(encoding='utf-8')

    def test_ancien_accent_de_categorie_ignore(self):
        bloc = self.dashboard_js.split('function resoudreFondWidget', 1)[1].split('\n}', 1)[0]
        self.assertIn('cfg.fond', bloc)
        self.assertNotIn('cfg.accent', bloc)
        self.assertNotIn('FONDS_AUTO', self.dashboard_js)
        self.assertIn("'neutre'", bloc)

    def test_lignes_de_grille_gardent_une_hauteur_minimale(self):
        self.assertIn('minmax(110px, ${Number(track).toFixed(4)}fr)', self.dashboard_js)
        self.assertGreaterEqual(self.dashboard_js.count('${rowTracksGrille}'), 2)

    def test_pied_de_page_ne_collisionne_plus_avec_le_pied_des_cartes(self):
        # style.css est chargée avant refonte.css : son ancien `.fb-pied`
        # (44 px de haut) écrasait le pied des widgets Horloge et Météo.
        self.assertNotRegex(self.style_css, r'(?m)^\.fb-pied\s*\{')
        self.assertIn('.fb-page .fb-pied {', self.style_css)
        pied = self.css.split('body.dashboard-tv .fb-pied {', 1)[1].split('}', 1)[0]
        self.assertIn('min-height: 0;', pied)

    def test_entete_titre_et_carte_neutres_contre_les_anciens_styles(self):
        titre = self.css.split('body.dashboard-tv .fb-titre {', 1)[1].split('}', 1)[0]
        self.assertIn('padding: 0;', titre)
        self.assertIn('border: 0;', titre)
        carte = self.css.split('body.dashboard-tv .dashboard-widget {', 1)[1].split('}', 1)[0]
        self.assertIn('border: 0;', carte)
        self.assertIn('border-radius: 0;', carte)
        self.assertIn('body.dashboard-tv .fb-badge:empty { display: none; }', self.css)

    def test_pastilles_lisibles_sur_un_fond_accent(self):
        # Les états gardent leurs jetons fixes ; aucune règle d'accent ne les
        # écrase, et la danger-strong sombre reste claire sur son panneau.
        palettes = PALETTES.read_text(encoding='utf-8')
        self.assertNotIn('--fs-w-pill-red-bg', palettes)
        self.assertIn('--fs-w-danger-strong: #ff9a94;', self.css)
        self.assertIn('body.dashboard-tv .dashboard-widget .widget-fabtrack-dependances .dep-pill-etat.statut-a_faire', self.css)
        self.assertIn('body.dashboard-tv .dashboard-widget .widget-fabtrack-dependances .dep-badge.ech-late', self.css)

    def test_grand_panneau_missions_suit_la_charte(self):
        self.assertIn('class="fb-entete missions-widget-entete"', self.template)
        for ancien in ('missions-murale', 'missions-deux-panneaux', 'pundus-missions', 'sectionMurale'):
            self.assertNotIn(ancien, self.template)
        # Anciennes animations Météo désactivées par la charte.
        self.assertIn('animation: none !important;', self.css)

    def test_volet_details_missions_restaure_dans_le_skin_unique(self):
        # Refonte 3.49.3 : le volet détails (note, dernière étape, auteur),
        # sa rotation et le défilement automatique reviennent dans la charte.
        for extrait in (
            'class="missions-detail js-missions-detail"',
            'function detailHtml(m, index, total)',
            'missions-detail-note', 'missions-detail-etapes',
            'missions-detail-auteur-nom', 'missions-detail-barre',
            'missions-detail-progression',
            'missions-avec-detail', 'configurerDetail',
            'passerDetailSuivant', 'rotationDetail',
            'demarrerDefilementMural', 'defilementListe',
            'js-missions-scroll', 'js-missions-piste',
        ):
            self.assertIn(extrait, self.template, extrait)
        detail = self.template.split('function detailHtml(m, index, total)', 1)[1]
        detail = detail.split('// Héros figé')[0]
        for champ in ('m.description', 'm.derniere_etape_texte',
                      'm.derniere_etape_auteur_nom'):
            self.assertIn(champ, detail, champ)
        # Options de rotation et de défilement toujours offertes dans les réglages.
        slides_js = SLIDES_JS.read_text(encoding='utf-8')
        bloc = slides_js.split('    fabtrack_missions: {', 1)[1].split('\n    },', 1)[0]
        self.assertIn("key: 'rotation'", bloc)
        self.assertIn("key: 'defilement'", bloc)
        # La progression du détail n'anime que si la rotation est active.
        self.assertIn('.missions-avec-detail.rotation-active .missions-detail-barre', self.css)

    def test_anciennes_regles_echelle_sans_important(self):
        for ligne in self.dashboard_css.splitlines():
            if 'horloge-heure' in ligne or 'meteo-temp' in ligne:
                self.assertNotIn('!important', ligne)
        # Le sélecteur attendu par le test d'échelle reste présent.
        self.assertIn('.dashboard-widget[class*="widget-scale-"] .horloge-heure', self.dashboard_css)


class AmeStableTest(unittest.TestCase):
    """Style 3.50.0 : l'âme de la stable par couches contrôlées."""

    @classmethod
    def setUpClass(cls):
        cls.css = REFONTE.read_text(encoding='utf-8')

    def test_coins_irreguliers_fixes_et_bordure_continue(self):
        # Six variantes fixes, jamais de forme dessinée à main levée.
        for indice in ('6n+2', '6n+3', '6n+4', '6n+5', '6n+6'):
            self.assertIn(f'.dashboard-grid > .dashboard-widget:nth-child({indice}) > .widget', self.css)
        self.assertRegex(self.css, r'border-radius:\s*18px 14px 22px 12px / 14px 20px 12px 18px;')
        self.assertIn('border: 3px solid var(--fb-encre);', self.css)
        self.assertNotIn('url(\'../img/pundus', self.css)

    def test_grain_de_papier_et_panneaux_interieurs_clairs(self):
        self.assertIn("url('../img/fb-grain.png')", self.css)
        self.assertIn('mix-blend-mode: multiply;', self.css)
        self.assertIn('.dashboard-widget > .widget::before', self.css)
        # Les panneaux intérieurs prennent la teinte claire --fb-tuile.
        self.assertRegex(self.css, r'\.widget-fabtrack-missions \.missions-section[^{]*\{[^}]*background: var\(--fb-tuile\);')

    def test_entete_colore_pastille_sombre_et_titre_manuscrit(self):
        self.assertIn('--fb-police-titre: \'Luckiest Guy\'', self.css)
        self.assertIn('background: var(--fb-entete);', self.css)
        self.assertIn('background: var(--fb-picto-fond);', self.css)
        self.assertIn('color: var(--fb-picto-encre);', self.css)
        self.assertIn('color: var(--fb-entete-encre);', self.css)
        self.assertIn('font-synthesis-weight: none;', self.css)

    def test_palettes_sans_bloc_neutre_orphelin(self):
        import re
        palettes = PALETTES.read_text(encoding='utf-8')
        self.assertNotIn('/* neutre clair */', palettes)
        # Après retrait des blocs de règles, aucune déclaration ne doit rester
        # orpheline au niveau racine.
        hors_blocs = re.sub(r'\{[^{}]*\}', ' ', palettes)
        self.assertNotIn('--fb-', hors_blocs)

    def test_timer_termine_sadapte_a_la_hauteur_disponible(self):
        # Le message « Terminé depuis… » ne dépasse plus du corps sous le
        # bandeau du titre : taille bornée par la hauteur, ligne unique dans
        # les tuiles basses, texte plafonné par le corps.
        self.assertIn('@container timer (max-height: 140px)', self.css)
        bloc = self.css.split('body.dashboard-tv .widget-timer .timer-termine-texte {', 1)[1].split('}', 1)[0]
        self.assertIn('max-height: 100%;', bloc)
        self.assertIn('overflow: hidden;', bloc)
        self.assertIn('min(calc(34px * var(--ws, 1)), 7cqw, 22cqh)', bloc)
        bas = self.css.split('@container timer (max-height: 140px)', 1)[1].split('/* 03 Compteurs */', 1)[0]
        self.assertIn('flex-direction: row;', bas)
        self.assertIn('min(calc(28px * var(--ws, 1)), 6.5cqw, 22cqh)', bas)
        template = (APP / 'templates' / 'widgets' / 'timer.html').read_text(encoding='utf-8')
        self.assertIn('@container timer (max-height: 140px)', template)
        self.assertIn('flex-direction: row;', template.split('@container timer (max-height: 140px)', 1)[1])
        self.assertNotIn('clamp(16px', template)

    def test_filtre_service_actif_lisible_sur_toutes_palettes(self):
        template = (APP / 'templates' / 'widgets' / 'fabtrack_missions.html').read_text(encoding='utf-8')
        bloc = template.split('.missions-filtre-pastille[aria-pressed="true"]', 1)[1].split('}', 1)[0]
        self.assertIn('background: var(--fs-w-border-strong);', bloc)
        self.assertIn('color: var(--fs-w-surface);', bloc)
        self.assertNotIn('background: var(--fs-w-accent);', bloc)


if __name__ == '__main__':
    unittest.main()
