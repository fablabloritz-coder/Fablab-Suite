"""Tests des propositions d'amélioration des widgets FabBoard (17/12/2026).

Horloge (date sobre sans année, heure serveur unique, 12 h discret, date
masquée sans trou), Timer (compact automatique débrayable, expiration lisible,
heure serveur), Missions (bannière chaude unique, nombre réglable, filtre par
service) et défilement automatique des listes avec pause hors rotation auto.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
WIDGETS = APP / 'templates' / 'widgets'
TESTS_JS = Path(__file__).resolve().parent / 'js'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
AUTO_SCROLL_JS = APP / 'static' / 'js' / 'auto_scroll.js'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
THEME_CSS = APP / 'static' / 'css' / 'widgets-theme.css'
NODE = shutil.which('node')


def bloc_definition(source, code):
    marqueur = f'\n    {code}: {{'
    debut = source.index(marqueur)
    fins = [
        p for p in (source.find('\n    },', debut), source.find('\n    }\n', debut))
        if p != -1
    ]
    return source[debut:min(fins)]


@unittest.skipUnless(NODE, 'node introuvable : pilotes JS ignorés')
class AutoScrollTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(TESTS_JS / 'auto_scroll_check.js'), str(AUTO_SCROLL_JS)],
            cwd=str(APP), capture_output=True, encoding='utf-8', timeout=60,
        )
        if proc.returncode != 0:
            raise AssertionError('pilote auto_scroll a échoué :\n' + proc.stderr)
        cls.res = json.loads(proc.stdout)

    def test_calcul_des_pages(self):
        self.assertEqual(self.res['pages'][0], 0)
        self.assertEqual(self.res['pages'][-1], 700)
        self.assertGreaterEqual(len(self.res['pages']), 2)
        self.assertEqual(self.res['pages_courtes'], [0])

    def test_pause_sur_slide_fixe_puis_reprise_en_rotation_auto(self):
        self.assertFalse(self.res['etat_auto_false'])
        self.assertGreaterEqual(len(self.res['fixe_pages']), 2)
        self.assertEqual(self.res['fixe_minuteurs'], 0)
        self.assertEqual(self.res['fixe_scroll_apres_tic'], 0)
        self.assertEqual(self.res['auto_minuteurs'], 1)
        self.assertGreater(self.res['auto_page_1'], 0)
        self.assertGreater(self.res['auto_page_suivante'], self.res['auto_page_1'])
        self.assertEqual(self.res['auto_retour'], 0)

    def test_pause_en_cours_de_route_et_onglet_masque(self):
        self.assertEqual(self.res['pause_avant'], self.res['pause_apres'])
        self.assertEqual(self.res['pause_minuteurs'], 0)
        self.assertTrue(self.res['onglet_masque'] is False)
        self.assertTrue(self.res['onglet_visible'])

    def test_destruction_arrete_le_minuteur(self):
        self.assertEqual(self.res['detruit_minuteurs'], 0)

    def test_reprise_de_page_sans_repartir_de_zero(self):
        # La page mémorisée est réappliquée au montage et au rafraîchissement ;
        # le tour se termine avant de revenir à la première page.
        self.assertEqual(self.res['reprise_scroll'], self.res['reprise_derniere'])
        self.assertEqual(self.res['reprise_apres_rafraichir'], self.res['reprise_derniere'])
        self.assertEqual(self.res['reprise_retour'], 0)
        self.assertIn(0, self.res['reprise_changements'])
        # Une page enregistrée hors limites est bornée à la dernière page.
        self.assertEqual(self.res['bornee_scroll'], self.res['bornee_derniere'])
        self.assertEqual(self.res['bornee_apres_rafraichir'], self.res['bornee_derniere'])
        # Le délai initial mémorisé est respecté et le tour continue ensuite.
        self.assertEqual(self.res['delai_reprise'][0], 250)
        self.assertEqual(self.res['reprise_rang'], 1)
        self.assertTrue(self.res['reprise_echeance'])
        self.assertEqual(self.res['reprise_apres_delai'], self.res['reprise_derniere'])
        self.assertEqual(self.res['delai_suivant'][-1], 9000)

    def test_helper_charge_avant_dashboard_et_present_dans_les_templates(self):
        dashboard = DASHBOARD_HTML.read_text(encoding='utf-8')
        self.assertIn('js/auto_scroll.js', dashboard)
        self.assertLess(
            dashboard.index('js/auto_scroll.js'),
            dashboard.index('js/dashboard.js'),
        )
        for nom, selecteur in {
            'activites.html': "elements: '.activite-item'",
            'fabtrack_conso.html': "elements: '.activite-item'",
            'fabtrack_stats.html': "elements: '.type-row, .total-row'",
            'imprimantes.html': "elements: '.printer-card'",
            'fabtrack_missions.html': '.mission-chaud-banniere',
            'pretgo_menus.html': "querySelectorAll('.pm-meals')",
        }.items():
            html = (WIDGETS / nom).read_text(encoding='utf-8')
            self.assertIn('FabBoardAutoScroll.attacher', html, nom)
            self.assertIn(selecteur, html, nom)
            if nom != 'pretgo_menus.html':
                self.assertIn('rafraichir', html, nom)

    def test_dependances_met_en_pause_hors_rotation_auto(self):
        html = (WIDGETS / 'fabtrack_dependances.html').read_text(encoding='utf-8')
        self.assertIn('function rotationAutoActive()', html)
        self.assertIn('FabBoardRotationAuto === false', html)
        self.assertIn("if (!rotationAutoActive()) return;", html)

    def test_dashboard_publie_l_etat_de_rotation(self):
        source = DASHBOARD_JS.read_text(encoding='utf-8')
        self.assertIn('window.FabBoardRotationAuto', source)
        self.assertIn("document.body.dataset.slideRotation", source)
        self.assertIn("dispatchEvent(new CustomEvent('fabboard:rotation'", source)
        self.assertIn('slides.length > 1 && !isOverrideActive', source)
        # Une slide fixe / l'écran de pause désactivent la rotation auto.
        self.assertIn('appliquerEtatRotationAuto(false)', source)
        self.assertIn('appliquerEtatRotationAuto();', source)


class HorlogeTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (WIDGETS / 'horloge.html').read_text(encoding='utf-8')
        cls.dashboard = DASHBOARD_JS.read_text(encoding='utf-8')

    def test_date_sobre_sans_annee_et_sans_majuscule_forcee(self):
        self.assertNotIn('text-transform: capitalize', self.html)
        bloc = self.dashboard.split('function formatHorlogeDate(now) {')[1].split('\n}')[0]
        self.assertIn('weekday', bloc)
        self.assertIn('day', bloc)
        self.assertIn('month', bloc)
        self.assertNotIn('year', bloc)
        self.assertIn('toLocaleLowerCase', bloc)
        # Le script initial du template suit le même format que updateClock.
        self.assertIn('FabBoardClock.appliquerDate', self.html)
        self.assertIn('FabBoardClock.appliquerHeure', self.html)

    def test_date_masquee_sans_trou(self):
        self.assertIn('horloge-sans-date', self.html)
        bloc = self.html.split('.widget-horloge.horloge-sans-date .horloge-top {')[1].split('}')[0]
        self.assertIn('display: none;', bloc)
        self.assertIn("root?.classList.add('horloge-sans-date')", self.html)

    def test_heure_serveur_unique_des_le_premier_affichage(self):
        self.assertIn('async function startClockTimer()', self.dashboard)
        bloc = self.dashboard.split('async function startClockTimer() {')[1].split('\n}')[0]
        self.assertIn('await syncServerTime();', bloc)
        self.assertIn('updateClock();', bloc)
        self.assertIn('await startClockTimer();', self.dashboard)
        self.assertIn('getServerNow()', self.html)

    def test_format_12h_avec_periode_discrete_et_casse_identique(self):
        bloc = self.dashboard.split('function formatHorlogeParts(')[1].split('\nfunction formatHorlogeDate')[0]
        self.assertIn("periode: heures24 < 12 ? 'AM' : 'PM'", bloc)
        self.assertIn("padStart(2, '0')", bloc)
        self.assertIn('.horloge-period {', self.html)
        self.assertIn('font-size: 0.36em;', self.html)
        self.assertIn("periode.className = 'horloge-period';", self.html)


@unittest.skipUnless(NODE, 'node introuvable : pilote Timer ignoré')
class TimerTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (WIDGETS / 'timer.html').read_text(encoding='utf-8')
        proc = subprocess.run(
            [NODE, str(TESTS_JS / 'timer_widget_check.js'), str(WIDGETS / 'timer.html')],
            cwd=str(APP), capture_output=True, encoding='utf-8', timeout=60,
        )
        if proc.returncode != 0:
            raise AssertionError('pilote Timer a échoué :\n' + proc.stderr)
        cls.res = json.loads(proc.stdout)

    def test_config_options_dans_slides_js_et_template(self):
        slides = SLIDES_JS.read_text(encoding='utf-8')
        bloc = bloc_definition(slides, 'timer')
        self.assertIn("key: 'affichage_compact'", bloc)
        self.assertIn("key: 'message_fin'", bloc)
        self.assertIn("default: true", bloc)
        self.assertIn("default: ''", bloc)
        self.assertIn("config.get('affichage_compact', true)", self.html)
        self.assertIn("config.get('message_fin', '')", self.html)
        self.assertIn('message_fin | tojson', self.html)

    def test_affichage_compact_automatique_et_debrayable(self):
        jours = self.res['jours']['depart']
        self.assertEqual(jours['unites'], ['jours', 'heures'])
        self.assertTrue(jours['compact'])
        self.assertIn('02', jours['html'])
        self.assertIn('05', jours['html'])

        heures = self.res['heures']['depart']
        self.assertEqual(heures['unites'], ['heures', 'minutes'])
        self.assertTrue(heures['compact'])

        minutes = self.res['minutes']['depart']
        self.assertEqual(minutes['unites'], ['minutes', 'secondes'])
        sans_sec = self.res['minutes_sans_secondes']['depart']
        self.assertEqual(sans_sec['unites'], ['minutes'])

        non_compact = self.res['non_compact']['depart']
        self.assertEqual(non_compact['unites'], ['jours', 'heures', 'minutes', 'secondes'])
        self.assertFalse(non_compact['compact'])

    def test_chiffres_plus_grands_et_heure_serveur(self):
        self.assertIn('24cqw', self.html)
        self.assertIn('42cqh', self.html)
        self.assertIn('getServerNow()', self.html)
        self.assertIn('display.hidden = true;', self.html)

    def test_echeance_affiche_termine_depuis_ou_message(self):
        ecoule = self.res['expire_ecoule']['depart']
        self.assertTrue(ecoule['expire'])
        self.assertTrue(ecoule['displayHidden'])
        self.assertFalse(ecoule['termineHidden'])
        self.assertEqual(ecoule['termineTexte'], 'Terminé depuis 1 min')
        jours = self.res['expire_ecoule_jours']['depart']
        self.assertEqual(jours['termineTexte'], 'Terminé depuis 2 j 03 h')
        perso = self.res['expire_personnalise']['depart']
        self.assertEqual(perso['termineTexte'], "C'est l'heure !")

    def test_styles_et_theme_clair(self):
        self.assertIn('.timer-termine {', self.html)
        self.assertIn('.widget-timer .timer-display[hidden]', self.html)
        theme = THEME_CSS.read_text(encoding='utf-8')
        self.assertIn('.widget.fs-widget-theme-clair.widget-timer .timer-termine', theme)


if __name__ == '__main__':
    unittest.main()
