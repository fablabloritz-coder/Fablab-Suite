"""Tests : animations Pundus v2.1 (intégration de la maquette validée).

Vérifient que la couche d'animations reste strictement limitée au style Pundus
(body.dashboard-tv.pundus), qu'elle est chargée après pundus.css, que les
réglages « Animations réduites » et « Transition entre slides » sont câblés de
la page Paramètres jusqu'au dashboard, et que le style Classique n'est pas
touché (aucune classe ni décor animé hors Pundus).
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]

ANIM_CSS = APP / 'static' / 'css' / 'pundus-animations.css'
ANIM_JS = APP / 'static' / 'js' / 'pundus-animations.js'
PUNDUS_CSS = APP / 'static' / 'css' / 'pundus.css'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
PARAMS_HTML = APP / 'templates' / 'parametres.html'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
PARAMS_JS = APP / 'static' / 'js' / 'parametres.js'
NODE = shutil.which('node')


def _sans_commentaires(css):
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def _selecteurs(css):
    """Sélecteurs des règles CSS (hors @keyframes, @media et @container)."""
    texte = _sans_commentaires(css)
    texte = re.sub(r'@keyframes\s+[\w-]+\s*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}', '', texte)
    texte = re.sub(r'@(?:media|container)[^{]*\{', '\n', texte)
    selecteurs = []
    for bloc in texte.split('}'):
        if '{' not in bloc:
            continue
        selecteur = bloc.split('{', 1)[0]
        for morceau in selecteur.split(','):
            morceau = ' '.join(morceau.split())
            if morceau:
                selecteurs.append(morceau)
    return selecteurs


class PundusAnimationsCssTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.css = ANIM_CSS.read_text(encoding='utf-8')
        cls.selecteurs = _selecteurs(cls.css)

    def test_fichier_non_vide(self):
        self.assertGreater(len(self.selecteurs), 100)

    def test_tous_les_selecteurs_sont_scopes_pundus(self):
        hors_scope = [s for s in self.selecteurs if not s.startswith('body.dashboard-tv.pundus')]
        self.assertEqual(hors_scope, [], 'Sélecteurs hors body.dashboard-tv.pundus')

    def test_aucun_interrupteur_de_maquette(self):
        self.assertNotIn('anim-off', self.css)
        self.assertNotIn('html.anim-reduit', self.css)
        self.assertNotIn('diapo-missions', self.css)
        self.assertNotIn('#dashboard-container', self.css)

    def test_echelle_slider_sans_plafond_par_widget(self):
        self.assertIn('--anim-ws-min: 0.5', self.css)
        self.assertIn(
            '--ws: clamp(var(--anim-ws-min), var(--ws-dem, 1), var(--anim-ws-max, 4)) !important;',
            self.css,
        )
        # Plus aucun plafond par widget ni plafond plein écran : tout le slider agit.
        self.assertNotRegex(self.css, r'--anim-ws-max\s*:\s*[0-9]')
        self.assertNotIn('--anim-ws-max: 1;', self.css)
        # Les décors animés restent bornés à 1,5 ; le cachet NOUVEAU reste borné
        # dans l'en-tête du widget pour tenir de 0,50 à 3,00.
        self.assertIn('--anim-k: min(var(--ws), 1.5);', self.css)
        self.assertIn('width: clamp(18px, calc(34px * var(--ws, 1)), 44px);', self.css)

    def test_missions_interieur_suit_le_slider(self):
        for regle in (
            '.missions-widget-titre {\n    font-size: calc(19px * var(--ws, 1)) !important;',
            '.mission-chaud-banniere .mission-titre {\n    font-family: "Shantell Sans", "Patrick Hand", "Luckiest Guy" !important;\n    font-size: calc(22px * var(--ws, 1)) !important;',
            '.mission-chaud-banniere .mission-desc {\n    display: block !important;\n    margin: 0 !important;\n    color: var(--p-ink) !important;\n    font-family: "Patrick Hand", "Shantell Sans", "Luckiest Guy" !important;\n    font-size: calc(13px * var(--ws, 1)) !important;',
            '.mission-chaud-banniere .mission-etape {\n    display: flex !important;\n    align-items: center !important;\n    gap: 4px !important;\n    color: var(--p-ink) !important;\n    font-family: "Patrick Hand", "Shantell Sans", "Luckiest Guy" !important;\n    font-size: calc(12.5px * var(--ws, 1)) !important;',
        ):
            self.assertIn(regle, self.css)
        pundus = PUNDUS_CSS.read_text(encoding='utf-8')
        for attendu in (
            'font-size: calc(16px * var(--ws, 1)) !important;',
            'font-size: calc(11px * var(--ws, 1)) !important;',
            'font-size: calc(10px * var(--ws, 1)) !important;',
            'width: calc(4px * var(--ws, 1)) !important;',
        ):
            self.assertIn(attendu, pundus)

    def test_cachet_dans_l_entete_du_widget_hors_des_cartes(self):
        # Le cachet est un enfant de l'en-tête du widget Missions (à droite du
        # titre), hors du flux des cartes chaudes : il ne pousse ni ne recouvre
        # jamais titre, description, étape ou pastille d'une mission.
        bloc = _sans_commentaires(self.css)
        regle = re.search(
            r'body\.dashboard-tv\.pundus \.dashboard-grid \.widget-fabtrack-missions '
            r'\.missions-widget-entete > \.anim-cachet \{([^}]*)\}',
            bloc,
        )
        self.assertIsNotNone(regle, 'règle du cachet dans l\'en-tête du widget absente')
        corps = regle.group(1)
        for attendu in (
            'position: static !important;',
            'flex: 0 0 auto;',
            'width: clamp(18px, calc(34px * var(--ws, 1)), 44px);',
            'height: clamp(18px, calc(34px * var(--ws, 1)), 44px);',
            'margin: 0 0 0 auto;',
            'border: clamp(1.5px, calc(2.5px * var(--ws, 1)), 3px) solid #b32f2d;',
            'font-size: clamp(4.5px, calc(6.2px * var(--ws, 1)), 8.5px);',
            'rotate: -8deg;',
        ):
            self.assertIn(attendu, corps)
        # Plus de cachet dans l'en-tête d'une carte chaude, ni de position absolue.
        self.assertNotRegex(bloc, r'mission-chaud-entete\s*>\s*\.anim-cachet')
        self.assertNotRegex(bloc, r'\.anim-cachet \{[^}]*position: absolute')
        self.assertNotIn('right: 15px', bloc)
        self.assertNotIn('bottom: 9px', bloc)
        # L'en-tête du widget peut passer à la ligne si nécessaire.
        self.assertRegex(
            bloc,
            r'\.widget-fabtrack-missions \.missions-widget-entete \{\s*flex-wrap: wrap;\s*\}',
        )
        js = ANIM_JS.read_text(encoding='utf-8')
        self.assertIn("const entete = w.querySelector('.missions-widget-entete');", js)
        self.assertIn('entete.appendChild(cachet);', js)
        # Sans mission chaude, le cachet est retiré de l'en-tête.
        self.assertIn('if (!premier || !entete || c.parentNode !== entete) c.remove();', js)
        self.assertNotIn("premier.querySelector('.mission-chaud-entete')", js)

    def test_grille_missions_chaudes_centre_et_n_occupe_que_ses_colonnes(self):
        # Tuile étroite : 2 missions chaudes sur 2 colonnes (plus de tiers vide
        # à droite), 3 sur 3 ; la grille est centrée si elle ne remplit pas.
        pundus = _sans_commentaires(PUNDUS_CSS.read_text(encoding='utf-8'))
        anim = _sans_commentaires(self.css)
        for attendu in (
            '.missions-etroit .missions-chaudes--1 {\n    grid-template-columns: minmax(0, 1fr) !important;',
            '.missions-etroit .missions-chaudes--2 {\n    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;',
            '.missions-etroit .missions-chaudes--3 {\n    grid-template-columns: repeat(3, minmax(0, 1fr)) !important;',
            'justify-content: center !important;',
        ):
            self.assertIn(attendu, pundus)
        # Plein écran : mêmes colonnes selon le nombre de missions chaudes.
        for attendu in (
            '.missions-chaudes--1 {\n    grid-template-columns: minmax(0, 1fr) !important;',
            '.missions-chaudes--2 {\n    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;',
            '.missions-chaudes--3 {\n    grid-template-columns: repeat(3, minmax(0, 1fr)) !important;',
            'justify-content: center !important;',
        ):
            self.assertIn(attendu, anim)
        self.assertNotRegex(pundus, r'missions-etroit \.missions-chaudes--2,\s*body[^{]*\{\s*grid-template-columns: repeat\(3')

    def test_lecture_condensee_sous_065(self):
        self.assertIn('.anim-taille-petite', self.css)
        self.assertIn('nth-child(5)', self.css)

    def test_mouvements_conditionnes_a_prefers_reduced_motion(self):
        self.assertIn('@media (prefers-reduced-motion: no-preference)', self.css)
        self.assertIn('@media (prefers-reduced-motion: reduce)', self.css)
        # Les règles d'animation ne vivent que dans le bloc « no-preference ».
        idx = self.css.index('@media (prefers-reduced-motion: no-preference)')
        avant = _sans_commentaires(self.css[:idx])
        animations = re.findall(r'animation\s*:\s*([^;}]+)', avant)
        self.assertEqual([a.strip() for a in animations if a.strip() != 'none !important'], [])

    def test_bouton_animations_reduites_fige_et_garde_les_etats(self):
        reduit = self.css[self.css.index('body.dashboard-tv.pundus.anim-reduit'):]
        self.assertIn('animation: none !important', reduit)
        self.assertRegex(reduit, r'\.anim-cachet\.anim-actif \{ opacity: 0\.86 !important; \}')

    def test_meteo_trois_etats(self):
        for classe in ('.anim-meteo-soleil', '.anim-meteo-nuage', '.anim-meteo-pluie'):
            self.assertIn(classe, self.css)
        self.assertIn('.anim-meteo-gouttes { display: none', self.css)
        self.assertIn('.anim-meteo-pluie .anim-meteo-gouttes { display: block; }', self.css)

    def test_meteo_icone_harmonisee_et_au_slider(self):
        # Le picto suit --ws sur toute la plage, il est agrandi face à la
        # température, son glyphe occupe 72 % de la tuile et son centre est
        # aligné sur le titre.
        bloc = _sans_commentaires(self.css)
        for attendu in (
            '--anim-meteo-icone: calc(clamp(46px, 26cqh, 96px) * var(--ws, 1));',
            '--anim-meteo-titre: calc(19px * var(--ws, 1));',
            '--anim-meteo-haut: 9cqh;',
            'font-size: var(--anim-meteo-titre) !important;',
            'top: calc(var(--anim-meteo-haut) + (var(--anim-meteo-icone) - var(--anim-meteo-titre)) * 0.5) !important;',
            'left: calc(var(--anim-meteo-gauche) + var(--anim-meteo-icone) + 10px * var(--ws, 1)) !important;',
            'font-size: calc(var(--anim-meteo-icone) * 0.72) !important;',
        ):
            self.assertIn(attendu, bloc)
        self.assertNotIn('min(var(--ws, 1), 1.2)', bloc)
        self.assertNotIn('var(--anim-meteo-icone) * 0.54', bloc)
        self.assertNotIn('clamp(30px, 15.5cqh, 62px)', bloc)

    def test_marges_entete_missions_identiques(self):
        # Même marge interne (13px 16px 10px) et même écart (10px) pour tous les
        # widgets Missions : tuile, tuile étroite, grand widget et plein écran.
        anim = _sans_commentaires(self.css)
        pundus = _sans_commentaires(PUNDUS_CSS.read_text(encoding='utf-8'))
        self.assertGreaterEqual(anim.count('padding: 13px 16px 10px !important;'), 2)
        self.assertNotRegex(anim, r'missions-widget-entete\s*\{[^}]*padding[^;]*cq[wh]')
        self.assertNotRegex(anim, r'missions-widget-entete\s*\{[^}]*gap:\s*[0-9.]+cqw')
        self.assertIn('padding: 13px 16px 10px !important;', pundus)
        self.assertNotIn('padding: 5px 10px 5px', pundus)
        self.assertNotIn('padding: 7px 12px 7px', pundus)

    def test_buse_sans_vapeur(self):
        self.assertIn('.anim-buse', self.css)
        self.assertNotIn('vapeur', self.css)

    def test_buse_zone_reservee_sans_chevauchement(self):
        bloc = _sans_commentaires(self.css)
        # Règle de base de la buse (celle qui porte position: absolute), pas celle
        # du bloc @container pour tuile basse.
        regles = [m.group(1) for m in re.finditer(
            r'body\.dashboard-tv\.pundus \.widget-imprimantes \.anim-buse \{([^}]*)\}', bloc)]
        corps = next((c for c in regles if 'position: absolute;' in c), None)
        self.assertIsNotNone(corps, 'règle de la buse absente')
        # Zone bornée dans le coin haut droit, qui coupe tout débordement du trait.
        for attendu in ('position: absolute;', 'overflow: hidden !important;',
                        'top: calc(2px * var(--anim-k, 1));', 'right: calc(6px * var(--anim-k, 1));',
                        'width: calc(40px * var(--anim-k, 1));', 'height: calc(24px * var(--anim-k, 1));'):
            self.assertIn(attendu, corps)
        self.assertRegex(bloc, r'\.widget-imprimantes \.anim-buse svg \{[^}]*overflow: hidden;')
        # Le texte (nom, badge, barre et pourcentage) passe au-dessus de la buse.
        self.assertRegex(
            bloc,
            r'\.widget-imprimantes \.printer-card \.printer-name,\s*'
            r'body\.dashboard-tv\.pundus \.widget-imprimantes \.printer-card \.badge,\s*'
            r'body\.dashboard-tv\.pundus \.widget-imprimantes \.printer-card \.printer-progress \{'
            r'\s*position: relative;\s*z-index: 4;\s*\}',
        )
        # Nom long : ellipse au lieu de déborder de la tuile.
        self.assertRegex(
            bloc,
            r'\.widget-imprimantes \.printer-card \.printer-name \{\s*max-width: 100%;\s*'
            r'overflow: hidden;\s*text-overflow: ellipsis;\s*\}',
        )
        # Bande réservée dans le flux d'une carte active : le nom reste sous la buse
        # quelle que soit la hauteur de la tuile ; tuile basse : bande et buse réduites.
        self.assertRegex(
            bloc,
            r'\.printer-card\.anim-print-actif::before \{\s*content: "";\s*display: block;\s*'
            r'flex: 0 0 calc\(22px \* var\(--anim-k, 1\)\);\s*height: calc\(22px \* var\(--anim-k, 1\)\);\s*\}',
        )
        self.assertRegex(
            bloc,
            r'@container printers \(max-height: 370px\) \{[^@]*?\.anim-buse \{\s*top: 1px;\s*right: 4px;\s*width: 26px;\s*height: 15\.6px;\s*\}'
            r'[^@]*?\.printer-name \{\s*max-width: calc\(100% - 36px\);\s*\}',
        )

    def test_buse_a_l_arret_hors_imprimante_active(self):
        # Buse animée seulement sur une carte anim-print-actif : en pause, elle est
        # à l'arrêt (couche pleine, tête fixe) comme les hachures.
        bloc = _sans_commentaires(self.css)
        idx = self.css.index('@media (prefers-reduced-motion: no-preference)')
        anime = _sans_commentaires(self.css[idx:])
        for anim in ('anim-buse-tete', 'anim-buse-couche;', 'anim-buse-couche-retour', 'anim-buse-goutte'):
            self.assertIn('printer-card.anim-print-actif .anim-buse', anime)
        self.assertNotRegex(
            bloc,
            r'body\.dashboard-tv\.pundus \.widget-imprimantes \.anim-buse \.anim-buse-tete \{[^}]*animation:',
        )

    def test_zebrure_reste_des_missions(self):
        # Même règle en tuile et en plein écran (le sélecteur ne filtre pas le plein écran).
        self.assertRegex(self.css, r':not\(\[data-vh-variant="plein"\]\) \.missions-table tbody tr \{')
        self.assertIn('.missions-table tbody tr:nth-child(even)', self.css)
        self.assertIn('background: color-mix(in srgb, var(--p-ink, #1f1e19) 9%, transparent) !important;', self.css)

    def test_remplissage_et_hachures_barre_imprimantes(self):
        bloc = _sans_commentaires(self.css)
        base = 'body.dashboard-tv.pundus .dashboard-grid .widget-imprimantes '
        # Correctif : le remplissage (<span>) devient un bloc pour que sa largeur en % s'applique.
        regle_fill = re.search(re.escape(base + '.printer-progress-fill') + r' \{([^}]*)\}', bloc)
        self.assertIsNotNone(regle_fill, 'règle du remplissage de la barre absente')
        for attendu in ('display: block !important;', 'position: relative !important;', 'overflow: hidden !important;'):
            self.assertIn(attendu, regle_fill.group(1))
        # Hachures diagonales fines 45° dans le remplissage, visibles même à l'arrêt.
        regle_hatch = re.search(re.escape(base + '.printer-progress-fill::after') + r' \{([^}]*)\}', bloc)
        self.assertIsNotNone(regle_hatch, 'règle des hachures absente')
        for attendu in ('content: "";', 'repeating-linear-gradient(', '135deg', 'rgba(247, 241, 225, 0.34)', 'pointer-events: none;'):
            self.assertIn(attendu, regle_hatch.group(1))
        # Pas de :has() (absent de certains navigateurs de TV).
        self.assertNotIn(':has(', bloc)
        # Défilement continu d'une période exacte, uniquement si l'imprimante est active,
        # et seulement sous prefers-reduced-motion: no-preference.
        idx = self.css.index('@media (prefers-reduced-motion: no-preference)')
        self.assertNotIn('anim-hachures-defile', _sans_commentaires(self.css[:idx]))
        self.assertIn(
            base + '.printer-card.anim-print-actif .printer-progress-fill::after',
            _sans_commentaires(self.css[idx:]),
        )
        self.assertRegex(self.css, r'animation:\s*anim-hachures-defile 2\.8s linear infinite;')
        # Boucle buse : la tête va de x=3 à x=3+13+24=40, bord droit du cadre.
        self.assertRegex(bloc, r'@keyframes anim-buse-tete \{\s*0% \{ transform: translateX\(0\); \}\s*42% \{ transform: translateX\(24px\); \}')
        # Boucle sans saut : translation d'une période (4√2 ≈ 5,657 px), seul transform animé.
        self.assertRegex(
            self.css,
            r'@keyframes anim-hachures-defile \{\s*from \{ transform: translateX\(0\); \}\s*to \{ transform: translateX\(-5\.657px\); \}\s*\}',
        )
        # Animations réduites : le bloc global fige aussi les pseudo-éléments (::after).
        self.assertRegex(self.css, r'body\.dashboard-tv\.pundus\.anim-reduit \.dashboard-widget \*::after,[\s\S]*?animation: none !important;')


class PundusAnimationsJsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.js = ANIM_JS.read_text(encoding='utf-8')
        cls.dashboard_js = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.dashboard_html = DASHBOARD_HTML.read_text(encoding='utf-8')
        cls.params_html = PARAMS_HTML.read_text(encoding='utf-8')
        cls.params_js = PARAMS_JS.read_text(encoding='utf-8')

    def test_syntaxe_js(self):
        if not NODE:
            self.skipTest('node indisponible')
        for fichier in (ANIM_JS, DASHBOARD_JS, PARAMS_JS):
            r = subprocess.run([NODE, '--check', str(fichier)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, fichier.name + ' : ' + r.stderr)

    def test_charge_apres_pundus_et_avant_dashboard(self):
        html = self.dashboard_html
        self.assertIn('css/pundus-animations.css', html)
        self.assertLess(html.index('css/pundus.css'), html.index('css/pundus-animations.css'))
        self.assertIn('js/pundus-animations.js', html)
        self.assertLess(html.index('js/pundus-animations.js'), html.index('js/dashboard.js'))
        self.assertIn("css/pundus-animations.css') }}?v={{ app_version }}", html)
        self.assertIn("js/pundus-animations.js') }}?v={{ app_version }}", html)

    def test_couche_activee_seulement_en_pundus(self):
        self.assertIn("classList.contains('pundus')", self.js)
        self.assertIn("classList.contains('anim-reduit')", self.js)
        self.assertIn("prefers-reduced-motion: reduce", self.js)
        self.assertIn('window.PundusAnim', self.js)
        # Aucun appel réseau dans la couche d'animations.
        self.assertNotIn('fetch(', self.js)

    def test_buse_et_trait_dans_le_cadre_svg(self):
        # Cadre serré sur le dessin : le trait (x 3..37) et la tête en fin de
        # course (3 + 13 + 24 = 40) restent dans le viewBox, donc dans la zone.
        self.assertIn('viewBox="3 2 37 22"', self.js)
        self.assertIn('x="3" y="21.4" width="34"', self.js)
        self.assertIn('x="3" y="17.2" width="34"', self.js)

    def test_classe_imprimante_active_posee_en_js(self):
        # L'état « En cours » est posé en classe sur la carte, d'après le point
        # d'état anim-etat--actif (pas de sélecteur :has).
        self.assertIn("card.classList.toggle('anim-print-actif', !!(badge && badge.querySelector('.anim-etat--actif')))", self.js)
        # Nom tronqué (ellipse) : l'infobulle porte le nom complet.
        self.assertIn("if (nom && !nom.title) nom.title = (nom.textContent || '').trim();", self.js)
        sans_commentaires = re.sub(r'/\*.*?\*/', '', self.js, flags=re.S)
        self.assertNotIn(':has(', sans_commentaires)

    def test_dashboard_delegue_en_pundus_seulement(self):
        self.assertIn('window.PundusAnim.actif() && window.PundusAnim.majHorloge', self.dashboard_js)
        self.assertIn('window.PundusAnim.transitionner(', self.dashboard_js)
        self.assertIn('window.PundusAnim.rejouerArrivee()', self.dashboard_js)
        # Le fondu Classique d'origine reste présent.
        self.assertIn("container.classList.add('slide-transition')", self.dashboard_js)
        # Lecture des deux réglages depuis /api/parametres.
        self.assertIn('params.animations_reduites', self.dashboard_js)
        self.assertIn('params.transition_slides', self.dashboard_js)
        for choix in ("'fondu'", "'glisse'", "'papier'", "'aucune'"):
            self.assertIn(choix, self.dashboard_js)

    def test_reglages_dans_parametres(self):
        self.assertIn('id="param-transition-slides"', self.params_html)
        self.assertIn('id="param-animations-reduites"', self.params_html)
        for valeur in ('value="fondu"', 'value="glisse"', 'value="papier"', 'value="aucune"'):
            self.assertIn(valeur, self.params_html)
        self.assertIn("apiCall('/api/parametres/transition_slides'", self.params_js)
        self.assertIn("apiCall('/api/parametres/animations_reduites'", self.params_js)
        self.assertIn("document.getElementById('param-transition-slides')", self.params_js)
        self.assertIn("document.getElementById('param-animations-reduites')", self.params_js)


if __name__ == '__main__':
    unittest.main()
