"""Garde-fous du tableau de bord mural Pundus (30/12/2026).

Couvre :
- le gabarit « Mural Pundus » (colonnes 73/27 %, lignes 22/20/58 %) ajouté
  aux bases existantes sans toucher aux slides, et la slide par défaut des
  nouvelles installations seulement ;
- le décor de feuilles et les marges, limités à la slide qui utilise ce
  gabarit et au skin Pundus ;
- les options du widget Missions (groupement par échéance, rotation du
  détail, défilement automatique) et leur défaut ;
- le classement par échéance (urgent en haut, sans échéance dans « Plus
  tard »), le cycle de défilement (30 px/s, pauses 2 s, seuil de 8 px) et le
  widget Dépendances externes façon Pundus (service « En avant » automatique,
  repli « +N »).

Pilotes Node : tests/js/missions_widget_check.js et
tests/js/dependances_widget_check.js.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')


def lire(relpath):
    with open(os.path.join(str(ROOT), relpath), encoding='utf-8') as handle:
        return handle.read()


def lancer_pilote(driver, template):
    proc = subprocess.run(
        [NODE, str(ROOT / 'tests' / 'js' / driver), str(ROOT / 'templates' / 'widgets' / template)],
        cwd=str(ROOT),
        capture_output=True,
        encoding='utf-8',
        timeout=120,
    )
    if proc.returncode != 0:
        raise AssertionError('le pilote JS a échoué (code %s) :\n%s' % (proc.returncode, proc.stderr))
    return json.loads(proc.stdout)


class PundusMuralRetouchesTest(unittest.TestCase):
    """Retouches demandées après la 3.46.0 (31/12/2026).

    - Missions : plus d'onglet, titre intégré dans la carte et personnalisable
      (défaut « Missions », sans migration cassante) ;
    - Horloge et Météo : structure et styles fidèles à la maquette validée ;
    - Charte commune aux quatre widgets du tableau de bord mural, thème clair
      par défaut (maquette) et variante sombre explicite ;
    - skin Classique et autres slides Pundus inchangés.
    """

    @classmethod
    def setUpClass(cls):
        cls.models = __import__('models')
        cls.missions = lire('templates/widgets/fabtrack_missions.html')
        cls.horloge = lire('templates/widgets/horloge.html')
        cls.meteo = lire('templates/widgets/meteo.html')
        cls.missions_css = lire('static/css/pundus-missions.css')
        cls.dashboard_js = lire('static/js/dashboard.js')
        cls.slides_js = lire('static/js/slides.js')

    def test_titre_missions_personnalisable_et_defaut(self):
        self.assertIn("config.get('titre')", self.missions)
        self.assertIn("else 'Missions'", self.missions)
        self.assertIn('{{ titre_missions|e }}', self.missions)
        self.assertIn("key: 'titre', label: 'Intitulé du widget', type: 'text', default: 'Missions'", self.slides_js)
        self.assertIn("placeholder: 'Missions'", self.slides_js)
        # Anciennes configs sans clé `titre` : le libellé par défaut s'applique.
        self.assertIn("or ''", self.missions.split("config.get('titre')", 1)[1].split('{%', 1)[0])

    def test_onglet_missions_supprime_et_titre_dans_la_carte(self):
        self.assertNotRegex(self.missions, r'\bmessions-tab\b')
        self.assertNotRegex(self.missions_css, r'\bmessions-tab\b')
        entete = self.missions_css.split('.missions-murale .missions-widget-entete {', 1)[1].split('}', 1)[0]
        self.assertIn('position: relative !important', entete)
        self.assertIn('width: auto !important', entete)
        self.assertNotIn('position: absolute', entete)
        self.assertIn('white-space: normal !important', self.missions_css)
        self.assertIn('overflow-wrap: break-word !important', self.missions_css)
        # Le titre peut revenir à la ligne sans être coupé.
        titre = self.missions_css.split('.missions-murale .missions-widget-titre {', 1)[1].split('}', 1)[0]
        self.assertIn('white-space: normal !important', titre)
        self.assertIn('overflow: hidden !important', self.missions_css.split('.missions-murale .missions-widget-entete {', 1)[1].split('}', 1)[0])

    def test_horloge_fidele_a_la_maquette(self):
        self.assertIn('<span class="horloge-libelle">Heure actuelle</span>', self.horloge)
        self.assertIn('<span class="horloge-lieu" style="display:none;">Nancy</span>', self.horloge)
        css = self.missions_css
        for morceau in (
            'data-widget-code="horloge"] .horloge-container',
            'data-widget-code="horloge"] .horloge-badge > .bi',
            'data-widget-code="horloge"] .horloge-libelle',
            'data-widget-code="horloge"] .horloge-date',
            'data-widget-code="horloge"] .horloge-heure',
            'data-widget-code="horloge"] .horloge-lieu',
        ):
            self.assertIn(morceau, css)
        self.assertIn('display: inline !important;', css.split('.horloge-lieu {')[-1].split('}', 1)[0])
        # Plus de cadran analogique en Pundus, ni au mur ni ailleurs.
        anim_css = lire('static/css/pundus-animations.css')
        self.assertNotIn('anim-horloge-dial', anim_css)
        self.assertNotIn('anim-horloge-dial', css)
        self.assertNotIn('anim-horloge-dial', lire('static/js/pundus-animations.js'))

    def test_meteo_fidele_a_la_maquette(self):
        css = self.missions_css
        self.assertTrue((ROOT / 'static' / 'img' / 'pundus-nuage.svg').is_file())
        self.assertIn('url("../img/pundus-nuage.svg")', css)
        for morceau in (
            'data-widget-code="meteo"] .meteo-container::after',
            'data-widget-code="meteo"] .meteo-icon::before',
            'data-widget-code="meteo"] .meteo-temp',
            'data-widget-code="meteo"] .meteo-description',
            'data-widget-code="meteo"] .meteo-ville',
        ):
            self.assertIn(morceau, css)
        # Pays « FR » affiché « France » sur la seule slide murale Pundus
        # (autres slides Pundus et Classique intacts).
        self.assertIn("classList.contains('pundus')", self.meteo)
        self.assertIn("closest('#dashboard-container.slide-mural-pundus')", self.meteo)
        self.assertIn("'France'", self.meteo)

    def test_horloge_heure_occupe_la_largeur_sans_filigrane(self):
        css = self.missions_css
        # Le grand soleil en filigrane derrière l'heure a disparu.
        self.assertNotIn('data-widget-code="horloge"] > .widget::before', css)
        # L'heure est dimensionnée sur la largeur utile de la carte (forme la
        # plus longue HH:MM:SS comprise) et bornée par la hauteur.
        self.assertIn(
            'font-size: min(calc((100cqw - 22.26cqh) * 0.2135), 46cqh) !important;',
            css,
        )
        self.assertIn('.widget-horloge[data-time-format="12h"] .horloge-heure', css)
        self.assertIn('* 0.185', css)
        # Tailles et espacements de la maquette (46, 20, 18,5, 12 px).
        for taille in ('21.34cqh', '9.28cqh', '8.58cqh', '5.57cqh'):
            self.assertIn(taille, css)

    def test_meteo_temp_et_nuage_de_la_maquette(self):
        css = self.missions_css
        # Température proportionnée à la largeur de la carte (98 px pour
        # 440 px sur la maquette) et bornée par la hauteur.
        self.assertIn('font-size: min(22.6cqw, 57.5cqh) !important;', css)
        # Peau de la maquette conservée aussi en mode de page clair, sinon le
        # nuage (#2a9bc9, 0,8) devient presque invisible.
        self.assertIn('background-color: #2a9bc9 !important;', css)
        self.assertIn('opacity: 0.8 !important;', css)
        bloc = css.split(
            'data-widget-code="meteo"]:not([data-widget-theme-choisi="sombre"]) {', 1
        )[1].split('}', 1)[0]
        self.assertIn('--mur-paper: #43b6e7;', bloc)
        self.assertIn('--mur-ink: #062430;', bloc)
        self.assertNotIn('#35a9d8', css)
        for taille in ('46.62cqw', '79.84cqh', '23.03cqh', '10.75cqh', '12.79cqh', '6.91cqh'):
            self.assertIn(taille, css)
        # La température et le bloc description/ville restent calés en bas.
        self.assertIn(
            'grid-template-rows: minmax(0, 1fr) auto minmax(9.14cqh, max-content) !important;',
            css,
        )

    def test_charte_commune_et_themes_des_quatre_widgets(self):
        css = self.missions_css
        base = 'body.dashboard-tv.pundus #dashboard-container.slide-mural-pundus'
        for marqueur in (
            base + ' .dashboard-grid .dashboard-widget {',
            base + ' .dashboard-grid .dashboard-widget::before {',
            '--mur-paper:', '--mur-ink:', '--mur-border:', '--mur-inner:',
            base + ' .dashboard-grid .dashboard-widget[data-widget-theme-choisi="sombre"] {',
            base + ' .dashboard-grid .dashboard-widget[data-widget-code="meteo"][data-widget-theme-choisi="sombre"] {',
            # En mode de page clair, un widget choisi « Sombre » garde son fond sombre.
            'body.dashboard-tv.pundus.vh-clair #dashboard-container.slide-mural-pundus .dashboard-grid .dashboard-widget[data-widget-code="fabtrack_missions"]:not([data-widget-theme-choisi="sombre"])',
            'body.dashboard-tv.pundus.vh-clair #dashboard-container.slide-mural-pundus .dashboard-grid .dashboard-widget[data-widget-code="horloge"]:not([data-widget-theme-choisi="sombre"])',
            'body.dashboard-tv.pundus.vh-clair #dashboard-container.slide-mural-pundus .dashboard-grid .dashboard-widget[data-widget-code="meteo"]:not([data-widget-theme-choisi="sombre"])',
            'body.dashboard-tv.pundus.vh-clair #dashboard-container.slide-mural-pundus .dashboard-grid .dashboard-widget[data-widget-code="fabtrack_dependances"]:not([data-widget-theme-choisi="sombre"])',
        ):
            self.assertIn(marqueur, css)
        # Horloge hérite de la variante sombre commune ; Missions, Météo et
        # Dépendances ont en plus leurs surcharges propres.
        for code in ('fabtrack_missions', 'meteo', 'fabtrack_dependances'):
            self.assertIn(f'data-widget-code="{code}"][data-widget-theme-choisi="sombre"]', css.replace(' ', ''))
        # Les 4 widgets du nouveau gabarit mural démarrent en thème clair.
        for code, config in self.models.MURAL_PUNDUS_WIDGETS:
            self.assertEqual(config.get('theme'), 'clair', code)
        self.assertIn("theme: 'clair'", self.slides_js)

    def test_theme_choisi_pose_cote_client(self):
        self.assertIn('cell.dataset.widgetThemeChoisi = theme;', self.dashboard_js)
        self.assertIn("Object.prototype.hasOwnProperty.call(cfg, 'theme')", self.dashboard_js)
        self.assertIn('delete cell.dataset.widgetThemeChoisi;', self.dashboard_js)

    def test_accent_categorie_sur_le_fond_des_panneaux_muraux(self):
        css = self.missions_css
        # Le gabarit mural (jetons --mur-*) suit la palette --p-* dès qu'un
        # accent est posé sur la cellule ; sans accent, rien ne change.
        base = ('body.dashboard-tv.pundus #dashboard-container.slide-mural-pundus '
                '.dashboard-grid .dashboard-widget[data-tone]')
        self.assertIn(base + ' {', css)
        bloc = css.split(base + ' {', 1)[1].split('}', 1)[0]
        for jeton in (
            '--mur-paper: var(--p-panel)',
            '--mur-ink: var(--p-ink)',
            '--mur-tile: var(--p-tile)',
            '--mur-line: var(--p-line)',
            '--mur-on-ink: var(--p-tile)',
            'background-color: var(--p-panel) !important',
            'border-color: var(--p-border) !important',
        ):
            self.assertIn(jeton, bloc, jeton)
        # Valeurs d'origine conservées sans accent.
        for defaut in (
            '--mur-paper: #f3ebd4;',
            '--mur-ink: #1c1b16;',
            '--mur-on-ink: #fbf5e6;',
            '--mur-red: #c6433f;',
        ):
            self.assertIn(defaut, css)
        # Missions applique l'accent au fond même dans le gabarit mural.
        self.assertIn(
            'body.dashboard-tv.pundus .dashboard-grid .dashboard-widget'
            '[data-widget-code="fabtrack_missions"][data-tone] {',
            css,
        )
        # Dépendances externes et nuage Météo suivent la palette sous accent.
        for jeton in (
            '[data-widget-code="fabtrack_dependances"][data-tone] '
            '.widget-fabtrack-dependances .dep-groupe.dep-pundus {',
            '[data-widget-code="fabtrack_dependances"][data-tone] '
            '.widget-fabtrack-dependances .dep-mission-pundus {',
            '[data-widget-code="fabtrack_dependances"][data-tone] '
            '.widget-fabtrack-dependances .dep-count {',
            '[data-widget-code="meteo"][data-tone] .meteo-container::after {',
        ):
            self.assertIn(jeton, css, jeton)
        # Les sélecteurs d'accent restent limités au skin Pundus.
        bloc_accent = css[css.rindex(base + ' {'):]
        for selecteur in re.findall(r'([^{}]+)\{', bloc_accent):
            for partie in selecteur.split(','):
                sel = partie.strip()
                if not sel:
                    continue
                self.assertIn('body.dashboard-tv.pundus', sel, sel[:120])


class PundusMuralGabaritTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = __import__('models')
        cls.dashboard_js = lire('static/js/dashboard.js')
        cls.utils_js = lire('static/js/utils.js')
        cls.slides_js = lire('static/js/slides.js')
        cls.slides_html = lire('templates/slides.html')
        cls.pundus_css = lire('static/css/pundus.css')

    def test_gabarit_mural_declare(self):
        layouts = {code: valeurs for code, *valeurs in self.models.LAYOUTS_VARIES}
        self.assertIn('mural_pundus', layouts)
        self.assertEqual(layouts['mural_pundus'][2], 2)
        self.assertEqual(layouts['mural_pundus'][3], 3)
        grille = json.loads(layouts['mural_pundus'][4])
        self.assertEqual(len(grille), 4)
        self.assertEqual(grille[0], {'x': 0, 'y': 0, 'w': 1, 'h': 3})

    def test_proportions_par_defaut(self):
        tracks = self.models.MURAL_PUNDUS_TRACKS
        self.assertEqual(tracks['cols'], [0.73, 0.27])
        self.assertEqual(tracks['rows'], [0.22, 0.20, 0.58])
        self.assertIn('TRACONS_MURAL_PUNDUS', self.utils_js)
        self.assertIn("slide.layout_code === 'mural_pundus'", self.utils_js)

    def test_migration_ajoute_le_gabarit_sans_toucher_aux_slides(self):
        tmp = tempfile.mkdtemp(prefix='fabboard-mural-')
        ancien = self.models.DB_PATH
        try:
            self.models.DB_PATH = os.path.join(tmp, 'test.db')
            self.models.init_db()
            self.models.migrate_db()
            conn = self.models.get_db()
            # Simuler une base existante : slide 3x2 sans le nouveau gabarit.
            conn.execute('DELETE FROM slide_widgets')
            conn.execute('DELETE FROM slides')
            conn.execute("DELETE FROM layouts WHERE code = 'mural_pundus'")
            layout_id = conn.execute("SELECT id FROM layouts WHERE code = 'grid_3x2'").fetchone()[0]
            conn.execute(
                "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif) VALUES ('Ancienne', ?, 1, 30, 1)",
                (layout_id,),
            )
            conn.commit()
            self.models.migrate_db()
            self.assertIsNotNone(conn.execute("SELECT id FROM layouts WHERE code = 'mural_pundus'").fetchone())
            slides = conn.execute('SELECT nom, layout_id FROM slides').fetchall()
            self.assertEqual([s['nom'] for s in slides], ['Ancienne'])
            self.assertEqual(slides[0]['layout_id'], layout_id)
            conn.close()
        finally:
            self.models.DB_PATH = ancien
            shutil.rmtree(tmp, ignore_errors=True)

    def test_slide_par_defaut_nouvelles_installations(self):
        tmp = tempfile.mkdtemp(prefix='fabboard-mural-neuf-')
        ancien = self.models.DB_PATH
        try:
            self.models.DB_PATH = os.path.join(tmp, 'neuf.db')
            self.models.init_db()
            self.models.migrate_db()
            conn = self.models.get_db()
            slide = conn.execute('SELECT * FROM slides').fetchone()
            layout = conn.execute('SELECT code FROM layouts WHERE id = ?', (slide['layout_id'],)).fetchone()
            self.assertEqual(layout['code'], 'mural_pundus')
            self.assertEqual(json.loads(slide['layout_config_json']), self.models.MURAL_PUNDUS_TRACKS)
            widgets = conn.execute('''
                SELECT w.code, sw.config_json, sw.position FROM slide_widgets sw
                JOIN widgets_disponibles w ON w.id = sw.widget_id
                ORDER BY sw.position
            ''').fetchall()
            self.assertEqual([w['code'] for w in widgets],
                             ['fabtrack_missions', 'horloge', 'meteo', 'fabtrack_dependances'])
            config = json.loads(widgets[0]['config_json'])
            self.assertEqual(config['filtre_dependances'], 'sans_externe')
            self.assertEqual(config['groupement'], 'echeance')
            self.assertIs(config['rotation'], True)
            self.assertIs(config['defilement'], True)
            conn.close()
        finally:
            self.models.DB_PATH = ancien
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ajout_facile_editeur(self):
        self.assertIn('id="btnAddMuralPundus"', self.slides_html)
        self.assertIn("'btnAddMuralPundus': ajouterSlideMuralPundus", self.slides_js)
        self.assertIn("l.code === 'mural_pundus'", self.slides_js)
        self.assertIn("nom: 'Mural Pundus'", self.slides_js)
        self.assertIn('request_token: genererJetonSoumission()', self.slides_js)

    def test_slide_murale_marquee_par_le_script(self):
        self.assertIn("slide.layout_code === 'mural_pundus'", self.dashboard_js)
        self.assertIn("container.classList.toggle('slide-mural-pundus', estMuralPundus)", self.dashboard_js)
        self.assertIn("container.dataset.layoutCode", self.dashboard_js)

    def test_feuilles_limitees_a_la_slide_murale_pundus(self):
        css = re.sub(r'/\*.*?\*/', '', self.pundus_css, flags=re.S)
        blocs = [b for b in re.findall(r'([^{}]+)\{([^{}]*)\}', css) if 'pundus-feuilles.svg' in b[1]]
        self.assertTrue(blocs, 'décor de feuilles absent de pundus.css')
        for selecteur, _ in blocs:
            for morceau in selecteur.split(','):
                self.assertIn('body.dashboard-tv.pundus', morceau)
                self.assertIn('.slide-mural-pundus', morceau)
        self.assertTrue((ROOT / 'static' / 'img' / 'pundus-feuilles.svg').is_file())


class PundusMuralWidgetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.missions = lire('templates/widgets/fabtrack_missions.html')
        cls.dependances = lire('templates/widgets/fabtrack_dependances.html')
        cls.missions_css = lire('static/css/pundus-missions.css')
        cls.pundus_css = lire('static/css/pundus.css')
        cls.slides_js = lire('static/js/slides.js')

    def test_options_widget_missions(self):
        self.assertIn("config.groupement", self.missions)
        self.assertIn('groupementEcheance', self.missions)
        self.assertIn('rotationDetail', self.missions)
        self.assertIn('defilementListe', self.missions)
        for cle in ("key: 'groupement'", "key: 'rotation'", "key: 'defilement'"):
            self.assertIn(cle, self.slides_js)
        self.assertIn("default: 'chaudes'", self.slides_js)
        self.assertIn("label: 'Rotation du détail des missions (9 s, style Pundus)', type: 'checkbox', default: true",
                      self.slides_js)
        self.assertIn("label: 'Défilement vertical automatique de la liste (style Pundus, si elle dépasse)', type: 'checkbox', default: true",
                      self.slides_js)

    def test_regles_murales_dans_le_template(self):
        for marqueur in (
            'missions-murale', 'missions-murale-scroll', 'missions-murale-piste',
            'missions-murale-resume', 'mission-murale', 'mission-murale-texte',
            'classerParEcheance', 'separerChaudMural', 'estChaudeMural',
            'DEFILEMENT_VITESSE = 30', 'DEFILEMENT_PAUSE_MS = 2000',
            'calculerCycleDefilement', 'anim-reduit', 'prefers-reduced-motion',
            'window.FabBoardMissionsPundus',
        ):
            self.assertIn(marqueur, self.missions)
        # Trois groupes seulement, sans échéance en fin de « Plus tard ».
        for titre in ("Aujourd'hui", 'Cette semaine', 'Plus tard'):
            self.assertIn(titre, self.missions)
        # Rotation configurable : plus de minuteur quand l'option est coupée.
        self.assertIn('if (!rotationDetail) return;', self.missions)

    def test_styles_mural_lignes_et_fondu(self):
        self.assertIn('.missions-murale .mission-murale', self.missions_css)
        self.assertIn('min-height: calc(59px * var(--ws, 1))', self.missions_css)
        self.assertIn('mask-image: linear-gradient(to bottom, transparent 0, #000 35px', self.missions_css)
        self.assertIn('.missions-murale.sans-defilement .missions-murale-scroll', self.missions_css)
        self.assertIn('overflow-wrap: break-word !important', self.missions_css)

    def test_dependances_pundus(self):
        for marqueur in (
            'function estPundus()', 'renderPundus', 'dep-en-avant', 'dep-plus-pundus',
            'serviceEnAvant', 'grouperParService', 'dep-pundus', 'ajusterPundus',
        ):
            self.assertIn(marqueur, self.dependances)
        css = re.sub(r'/\*.*?\*/', '', self.pundus_css, flags=re.S)
        blocs = re.findall(r'([^{}]+)\{', css)
        dep = [b.strip() for b in blocs if 'data-widget-code="fabtrack_dependances"' in b]
        self.assertTrue(dep, 'styles Pundus du widget Dépendances absents')
        for selecteur in dep:
            for morceau in selecteur.split(','):
                morceau = morceau.strip()
                if not morceau or morceau.startswith('@'):
                    continue
                self.assertIn('body.dashboard-tv.pundus', morceau)
        self.assertIn('.dep-groupe.dep-pundus[data-en-avant="1"]', self.pundus_css)
        self.assertIn('.dep-mission-pundus[hidden]', self.pundus_css)


@unittest.skipUnless(NODE, 'node introuvable : classement et défilement JS ignorés')
class PundusMuralJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.missions = lancer_pilote('missions_widget_check.js', 'fabtrack_missions.html')
        cls.dependances = lancer_pilote('dependances_widget_check.js', 'fabtrack_dependances.html')

    def _pundus(self):
        sortie = self.missions['scenarios']['pundus_classement']
        morceau = sortie.split('<!--PUNDUS-->')[1]
        return json.loads(morceau.split('<!--')[0])

    def test_classement_par_echeance_trois_groupes(self):
        groupes = self._pundus()['groupes']
        self.assertEqual([g['cle'] for g in groupes], ['aujourdhui', 'semaine', 'plus_tard'])
        self.assertEqual([g['titre'] for g in groupes], ["Aujourd'hui", 'Cette semaine', 'Plus tard'])
        self.assertEqual(groupes[0]['ids'], [2, 3])
        self.assertEqual(groupes[1]['ids'], [1, 4])
        # Plus tard : datée d'abord, puis urgentes, puis sans échéance en fin.
        self.assertEqual(groupes[2]['ids'], [5, 6, 7])

    def test_rotation_detail_ne_recule_jamais_avant_la_fin_du_tour(self):
        # Garde-fou : la rotation reprend la mission courante (refresh ou
        # remontée), avance d'un rang, et se replace proprement si une mission
        # disparaît ou si l'ordre change, sans repartir sur la première.
        rotation = self._pundus()['rotation']
        self.assertEqual(rotation['reprise'], 2)
        self.assertEqual(rotation['suivant'], 3)
        self.assertEqual(rotation['disparue'], 2)
        self.assertEqual(rotation['disparue_premiere'], 0)
        self.assertEqual(rotation['reordonnee'], 1)
        self.assertEqual(rotation['fin_tour'], 0)
        self.assertEqual(rotation['disparue_derniere'], 2)
        self.assertEqual(rotation['vide'], -1)

    def test_missions_chaudes_urgentes_ou_en_retard(self):
        pundus = self._pundus()
        self.assertEqual(pundus['chaudes'], [2, 1, 6])
        self.assertEqual(pundus['reste'], [3, 4, 5, 7])

    def test_cycle_defilement_30_px_s_pauses_2_s(self):
        pundus = self._pundus()
        cycle = pundus['cycle_541']
        self.assertTrue(cycle['actif'])
        self.assertAlmostEqual(cycle['descenteMs'], 541 / 30 * 1000, places=3)
        self.assertAlmostEqual(cycle['cycleMs'], 4000 + 541 / 30 * 1000, places=3)
        # Déplacement ≤ 8 px : aucun défilement.
        self.assertFalse(pundus['cycle_8']['actif'])
        self.assertFalse(pundus['cycle_0']['actif'])

    def test_service_en_avant_automatique(self):
        pundus = self.dependances['pundus']
        self.assertEqual(pundus['services'], [
            {'nom': 'Support éditeur', 'total': 2},
            {'nom': 'Hébergement du site', 'total': 1},
            {'nom': 'API HelloAsso', 'total': 3},
        ])
        # Une mission en retard : ce service passe « En avant ».
        self.assertEqual(pundus['en_avant_retard'], 'Hébergement du site')
        # Aucun retard : le service le plus chargé passe « En avant ».
        self.assertEqual(pundus['en_avant_charge'], 'API HelloAsso')


if __name__ == '__main__':
    unittest.main()
