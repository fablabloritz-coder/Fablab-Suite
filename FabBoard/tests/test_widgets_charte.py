"""Contrats de la charte d'information des widgets FabBoard.

Ces tests lisent les templates et la feuille TV : ils figent les quatre
couleurs validées, la grille 2×2 des compteurs, les symboles de catégorie et
les points de slide toujours visibles. Le rendu navigateur est vérifié par les
captures de `tools/bug_hunter/captures/2026-12-12-fabboard-widgets/`.
"""

import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
WIDGETS = APP / 'templates' / 'widgets'
CSS = APP / 'static' / 'css' / 'dashboard.css'

COULEURS = (
    '#75c4ed',  # bleu
    '#caade5',  # violet
    '#fea087',  # corail
    '#f9dd70',  # jaune
)


class WidgetsCharteTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.css = CSS.read_text(encoding='utf-8')
        cls.compteurs = (WIDGETS / 'compteurs.html').read_text(encoding='utf-8')
        cls.activites = (WIDGETS / 'activites.html').read_text(encoding='utf-8')
        cls.stats = (WIDGETS / 'fabtrack_stats.html').read_text(encoding='utf-8')
        cls.missions = (WIDGETS / 'fabtrack_missions.html').read_text(encoding='utf-8')

    def test_palette_dinformation_est_la_palette_validee(self):
        for couleur in COULEURS:
            self.assertIn(couleur, self.css)
        self.assertNotIn('#34d399', self.css.split('/* ========== COMPTEURS')[1]
                         .split('/* ========== LISTES')[0])

    def test_compteurs_en_deux_colonnes_et_deux_lignes(self):
        bloc = self.css.split('/* ========== COMPTEURS')[1].split('/* ========== LISTES')[0]
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr));', bloc)
        self.assertIn('grid-template-rows: repeat(2, minmax(0, 1fr));', bloc)
        for classe in ('interventions', 'filament', 'surface', 'feuilles'):
            self.assertIn(f'compteur-item--{classe}', bloc)
            self.assertIn(f'compteur-item--{classe}', self.compteurs)

    def test_compteurs_gardent_une_valeur_lisible_avec_lechelle(self):
        self.assertIn('container-type: inline-size;', self.css)
        self.assertIn('font-size: min(calc(1.7rem * var(--ws)), 19cqw);', self.css)
        self.assertNotIn('color:#818cf8', self.compteurs)
        self.assertNotIn('color:#34d399', self.compteurs)
        self.assertNotIn('color:#fb923c', self.compteurs)
        self.assertNotIn('color:#60a5fa', self.compteurs)

    def test_activites_et_repartition_ont_le_meme_code_categorie(self):
        for template in (self.activites, self.stats):
            self.assertIn("'impression 3d': '#75c4ed'", template)
            self.assertIn("'decoupe laser': '#fea087'", template)
            self.assertIn("'impression papier': '#f9dd70'", template)
            self.assertIn("'atelier bois': '#caade5'", template)
        self.assertIn('activite-type-dot', self.activites)
        self.assertIn('class="type-icon"', self.stats)

    def test_missions_ont_une_couleur_et_une_pastille_par_categorie(self):
        self.assertIn("'maintenance': '#f9dd70'", self.missions)
        self.assertIn("'pedagogie': '#caade5'", self.missions)
        self.assertIn("'communication': '#75c4ed'", self.missions)
        self.assertIn('mission-category-dot', self.missions)

    def test_points_de_slide_toujours_visibles_et_discrets(self):
        bloc = self.css.split('/* Points de position')[1].split('/* ========== SCROLLBAR')[0]
        self.assertIn('background: transparent;', bloc)
        self.assertIn('width: 6px;', bloc)
        self.assertIn('width: 18px;', bloc)
        self.assertIn('background: rgba(226, 232, 240, 0.4);', bloc)
        self.assertIn('box-shadow: 0 0 0 1px rgba(11, 17, 32, 0.62);', bloc)


if __name__ == '__main__':
    unittest.main()
