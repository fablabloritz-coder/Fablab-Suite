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
