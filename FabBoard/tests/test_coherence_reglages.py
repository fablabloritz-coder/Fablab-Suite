"""Cohérence entre les réglages des widgets FabBoard et leur rendu.

Audit 3.49.4 : chaque réglage proposé doit changer le rendu, chaque effet
visible doit avoir son réglage, et les valeurs par défaut des réglages doivent
être celles du rendu.
"""
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
WIDGETS = APP / 'templates' / 'widgets'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
DASHBOARD_JS = APP / 'static' / 'js' / 'dashboard.js'
REFONTE = APP / 'static' / 'css' / 'refonte.css'


class CoherenceReglagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.slides = SLIDES_JS.read_text(encoding='utf-8')
        cls.dashboard = DASHBOARD_JS.read_text(encoding='utf-8')
        cls.css = REFONTE.read_text(encoding='utf-8')
        cls.templates = {p.name: p.read_text(encoding='utf-8') for p in WIDGETS.glob('*.html')}

    def _bloc(self, source, code):
        return source.split(f'    {code}: {{', 1)[1].split('    },', 1)[0]

    def test_compteurs_sans_periode_ni_pied_vide(self):
        bloc = self._bloc(self.slides, 'compteurs')
        self.assertNotIn('PERIODE_FIELD', bloc)
        self.assertNotIn("key: 'periode'", bloc)
        html = self.templates['compteurs.html']
        self.assertNotIn('js-periode', html)
        self.assertNotIn('Période', html)
        # Tous les compteurs décochés : message explicite au lieu d'un repli.
        self.assertIn('Aucun compteur affiché', html)

    def test_missions_sans_groupement_sans_effet(self):
        bloc = self._bloc(self.slides, 'fabtrack_missions')
        self.assertNotIn("key: 'groupement'", bloc)
        # Les deux options qui dépendent du grand format le disent.
        self.assertIn('Rotation du détail des missions (grand format', bloc)
        self.assertIn('Défilement vertical automatique de la liste (grand format', bloc)
        # Les configurations par défaut ne gardent pas le réglage supprimé.
        self.assertNotIn("'groupement'", self.slides)
        modele = (APP / 'models.py').read_text(encoding='utf-8')
        self.assertNotIn("'groupement'", modele)

    def test_webpage_garde_son_titre_sans_champs_de_carte(self):
        self.assertIn('sans_carte: true', self._bloc(self.slides, 'webpage'))
        fonction = self.slides.split('function champsCommunsWidget(def) {', 1)[1].split('\n}', 1)[0]
        self.assertIn('if (def && def.sans_carte) return [INTITULE_FIELD(def.titre)];', fonction)
        self.assertNotIn('return [];', fonction)
        # Le titre et le rafraîchissement propre à la page web restent offerts.
        self.assertIn("key: 'intitule'", self.slides.split('const INTITULE_FIELD', 1)[1].split('};', 1)[0])
        self.assertIn("key: 'rafraichir_secondes'", self._bloc(self.slides, 'webpage'))

    def test_echelle_et_image_de_fond_ont_un_effet_dans_la_charte(self):
        for selecteur in (
            '.fb-fond-image {',
            '.dashboard-widget[class*="widget-scale-"] .fb-titre {',
            '.dashboard-widget[class*="widget-scale-"] .fb-texte {',
            '.dashboard-widget[class*="widget-scale-"] .fb-table {',
            '.dashboard-widget[class*="widget-scale-"] .fb-chiffre {',
            '.dashboard-widget[class*="widget-scale-"] .widget-timer .timer-value {',
            '.dashboard-widget[class*="widget-scale-"] .widget-texte-libre .texte-contenu {',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-missions h3.missions-widget-entete {',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-missions .hero {',
            '.dashboard-widget[class*="widget-scale-"] .widget-horloge .horloge-date {',
            '.dashboard-widget[class*="widget-scale-"] .widget-horloge .horloge-info {',
            '.dashboard-widget[class*="widget-scale-"] .widget-timer .timer-sep {',
            '.dashboard-widget[class*="widget-scale-"] .widget-timer .timer-termine {',
            '.dashboard-widget[class*="widget-scale-"] .widget-timer .timer-target-date { font-size: calc(var(--fb-brut-px-14) * var(--ws, 1)); }',
            '.dashboard-widget[class*="widget-scale-"] .widget-meteo .meteo-description {',
            '.dashboard-widget[class*="widget-scale-"][data-taille="large"] .widget-meteo .meteo-icon,',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-dependances .dep-titre-pundus {',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-dependances .dep-meta-pundus {',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-dependances .dep-plus-pundus {',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-depassements .dep-item {',
            '.dashboard-widget[class*="widget-scale-"] .widget-fabtrack-depassements .dep-meta {',
            '.dashboard-widget[class*="widget-scale-"] .widget-imprimantes .printer-progress-text {',
            '.dashboard-widget[class*="widget-scale-"] .fb-vide small,',
        ):
            self.assertIn(selecteur, self.css, selecteur)
        for nom in ('horloge.html', 'timer.html'):
            self.assertIn('class="fb-fond-image"', self.templates[nom], nom)

    def test_dependances_afficher_etape_agit_aussi_en_mode_groupes(self):
        html = self.templates['fabtrack_dependances.html']
        self.assertIn('const afficherEtape = config.afficher_etape !== false;', html)
        self.assertIn('function etapeHtml(mission) {', html)
        ligne = html.split('function lignePundus(mission)', 1)[1].split('function ajusterPundus', 1)[0]
        self.assertIn('etapeHtml(mission)', ligne)

    def test_meteo_ville_override_passe_avant_la_source(self):
        html = self.templates['meteo.html']
        fetch = html.split('async function fetchMeteo()', 1)[1].split('// Fetch initial', 1)[0]
        self.assertIn('const ville = String(config.ville || \'\').trim();', fetch)
        self.assertLess(fetch.index('if (ville)'), fetch.index('else if (sourceId)'))
        collecte = self.dashboard.split('collectFromSlides(allSlides) {', 1)[1].split('    /** Charge toutes', 1)[0]
        self.assertIn("const ville = String(cfg.ville || '').trim();", collecte)
        self.assertIn('if (ville) this._meteoVilles.add(ville);', collecte)

    def test_rafraichissement_global_honore_toute_valeur_positive(self):
        self.assertIn('sinon 5 s minimum', self.slides)
        bloc = self.dashboard.split('function programmerRafraichissementWidget', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('const secondes = Math.max(5, secondesBrutes);', bloc)
        self.assertIn("if (widgetData.widget_code === 'webpage')", bloc)
        self.assertIn('entry.iframe.src = entry.url;', bloc)

    def test_titres_par_defaut_alignes_entre_reglages_et_rendu(self):
        attendus = {
            'horloge.html': "'Horloge'",
            'texte_libre.html': "'Texte libre'",
            'compteurs.html': "'Compteurs FabTrack'",
            'activites.html': "'Activités FabTrack'",
            'pretgo_menus.html': "'Menu de la semaine'",
            'meteo.html': "'Météo'",
            'fabtrack_stats.html': "'Stats FabTrack'",
            'fabtrack_conso.html': "'Consommations FabTrack'",
            'fabtrack_machines.html': "'État machines'",
            'fabtrack_missions.html': "'Missions FabTrack'",
            'fabtrack_dependances.html': "'Dépendances externes'",
            'fabtrack_depassements.html': "'Dépassements de seuil'",
            'imprimantes.html': "'Imprimantes 3D'",
            'image.html': "'Image'",
            'video.html': "'Vidéo'",
            'timer.html': "'Timer'",
            'gif.html': "'GIF'",
        }
        for nom, titre in attendus.items():
            self.assertIn(titre, self.templates[nom], nom)
        self.assertIn('titre: \'Timer\'', self._bloc(self.slides, 'timer'))
        self.assertIn('titre: \'Stats FabTrack\'', self._bloc(self.slides, 'fabtrack_stats'))

    def test_conso_nombre_max_par_defaut_identique(self):
        bloc = self._bloc(self.slides, 'fabtrack_conso')
        self.assertIn("key: 'nombre_max'", bloc)
        self.assertRegex(bloc, r"default: 10")
        html = self.templates['fabtrack_conso.html']
        self.assertIn("config.get('nombre_max', config.get('max_items', 10))", html)
        self.assertIn('root.dataset.maxItems || 10', html)


if __name__ == '__main__':
    unittest.main()
