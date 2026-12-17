"""Widgets Horloge et Timer : mise en page adaptative à la taille de la tuile.

Les deux widgets sont des zones de requête de conteneur (cqw/cqh) : l'heure,
la date, les chiffres du compte à rebours et leurs cellules suivent la tuile
réelle au lieu de la largeur du viewport, y compris à l'échelle 1×. Ces tests
figent les règles et garde-fous de mise en page dans les templates et la
feuille du tableau de bord.
"""
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
WIDGETS = APP / 'templates' / 'widgets'
CSS = APP / 'static' / 'css' / 'dashboard.css'


class HorlogeTimerAdaptatifsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.horloge = (WIDGETS / 'horloge.html').read_text(encoding='utf-8')
        cls.timer = (WIDGETS / 'timer.html').read_text(encoding='utf-8')
        cls.css = CSS.read_text(encoding='utf-8')

    # ── Horloge ────────────────────────────────────────────────
    def test_horloge_est_une_zone_de_requete_de_conteneur(self):
        self.assertIn('container-type: size;', self.horloge)
        self.assertIn('container-name: horloge;', self.horloge)

    def test_horloge_dimensionne_sur_la_tuile(self):
        self.assertIn('cqw', self.horloge)
        self.assertIn('cqh', self.horloge)
        self.assertIn('18.5cqw', self.horloge)
        self.assertIn('40cqh', self.horloge)
        # L'ancienne borne basse de 48 px écrasait l'heure dans les petites tuiles.
        self.assertNotIn('clamp(48px', self.horloge)

    def test_horloge_retire_les_elements_decoratifs_si_tuile_basse_ou_etroite(self):
        self.assertIn('@container horloge (max-height: 190px)', self.horloge)
        self.assertIn('@container horloge (max-width: 260px)', self.horloge)
        bloc = self.horloge.split('@container horloge (max-height: 190px)')[1]
        self.assertIn('.horloge-badge', bloc)
        self.assertIn('.horloge-bottom', bloc)
        self.assertIn('display: none;', bloc)

    def test_horloge_format_douze_heures_reduit_pour_une_ligne(self):
        self.assertIn(
            '.widget-horloge[data-time-format="12h"] .horloge-heure', self.horloge
        )
        self.assertIn('14cqw', self.horloge)

    # ── Timer ──────────────────────────────────────────────────
    def test_timer_est_une_zone_de_requete_de_conteneur(self):
        self.assertIn('container-type: size;', self.timer)
        self.assertIn('container-name: timer;', self.timer)
        self.assertIn('cqw', self.timer)
        self.assertIn('cqh', self.timer)

    def test_timer_passe_en_deux_colonnes_sur_tuile_etroite(self):
        self.assertIn('@container timer (max-width: 330px)', self.timer)
        bloc = self.timer.split('@container timer (max-width: 330px)')[1]
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr));', bloc)
        self.assertIn('.timer-sep', bloc)
        self.assertIn('display: none;', bloc)

    def test_timer_masque_le_bandeau_sur_tuile_basse(self):
        self.assertIn('@container timer (max-height: 220px)', self.timer)
        self.assertIn('@container timer (max-height: 170px)', self.timer)
        bloc = self.timer.split('@container timer (max-height: 220px)')[1]
        self.assertIn('.timer-chip', bloc)
        self.assertIn('display: none;', bloc)

    def test_timer_cellules_et_chiffres_sans_debordement(self):
        self.assertIn('.timer-unit {', self.timer)
        self.assertIn('flex: 1 1 0;', self.timer)
        self.assertIn('min-width: 0;', self.timer)
        self.assertIn('12cqw', self.timer)
        self.assertIn('23cqh', self.timer)
        # L'ancienne largeur minimale fixe de 72 px faisait déborder 4 cellules.
        self.assertNotIn('min-width: min(72px, 18%);', self.timer)

    def test_timer_structure_ferme_contenu_avant_le_script(self):
        self.assertIn('<div class="timer-content">', self.timer)
        self.assertIn('</div>\n\n    {% if date_cible %}\n    <script>', self.timer)

    # ── Feuille du tableau de bord ─────────────────────────────
    def test_echelle_horloge_plafonnee_par_la_tuile(self):
        bloc = self.css.split('/* --- Horloge :')[1].split('/* --- Météo')[0]
        self.assertIn('.dashboard-widget[class*="widget-scale-"] .horloge-heure', bloc)
        self.assertIn('18.5cqw', bloc)
        self.assertIn('40cqh', bloc)
        # L'ancienne mise à l'échelle en vw avec borne fixe de 48 px disparaît.
        self.assertNotIn('clamp(calc(48px * var(--ws))', bloc)

    def test_css_dashboard_timer_utilise_le_conteneur(self):
        bloc = self.css.split('/* ========== WIDGET TIMER ========== */')[1]
        bloc = bloc.split('/* ========== WIDGET GIF')[0]
        self.assertIn('container-type: size;', bloc)
        self.assertIn('container-name: timer;', bloc)


if __name__ == '__main__':
    unittest.main()
