"""Tests FabHome : disposition Bento de l'accueil (largeurs 6/3/3 et 6/6)."""

import os
import re
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class FabHomeBentoLayoutTests(unittest.TestCase):
    """Vérifie que les cartes lues en base sortent en 6/3/3 puis 6/6."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-bento-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome_bento.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models
        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        app_module.app.config['TESTING'] = True
        cls.app = app_module.app

        # Disposition historique : trois groupes 2/1/1 et deux widgets 2/2.
        fabhome_models.create_group(
            'Liens', 'bi-link-45deg', col_span=2, row_span=1,
            grid_row=0, grid_col=0, page_id=1)
        fabhome_models.create_group(
            'GitHub', 'bi-github', col_span=1, row_span=1,
            grid_row=0, grid_col=2, page_id=1)
        fabhome_models.create_group(
            'Infomaniak', 'bi-cloud', col_span=1, row_span=1,
            grid_row=0, grid_col=3, page_id=1)
        fabhome_models.create_grid_widget(
            1, 'note', {'text': "Aujourd'hui"}, col_span=2, row_span=1,
            grid_row=1, grid_col=0)
        fabhome_models.create_grid_widget(
            1, 'note', {'text': 'Statut suite'}, col_span=2, row_span=1,
            grid_row=1, grid_col=2)

        with cls.app.test_client() as client:
            cls.page = client.get('/tableau-de-bord').get_data(as_text=True)

    @classmethod
    def tearDownClass(cls):
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_board_uses_twelve_bento_columns(self):
        self.assertIn('--bento-cols: 12', self.page)

    def test_groups_render_at_six_three_three(self):
        # Unités stockées 0/2/3 → colonnes Bento 1/7/10, largeurs 6/3/3.
        self.assertIn('grid-column: 1 / span 6; grid-row: 1 / span 1;', self.page)
        self.assertIn('grid-column: 7 / span 3; grid-row: 1 / span 1;', self.page)
        self.assertIn('grid-column: 10 / span 3; grid-row: 1 / span 1;', self.page)

    def test_widgets_render_at_six_six(self):
        self.assertIn('grid-column: 1 / span 6; grid-row: 2 / span 1;', self.page)
        self.assertIn('grid-column: 7 / span 6; grid-row: 2 / span 1;', self.page)

    def test_widths_expose_bento_badges(self):
        self.assertIn('>6/12</span>', self.page)
        self.assertIn('>3/12</span>', self.page)

    def test_edit_palette_exposes_bento_reset(self):
        self.assertIn('data-action="reset-bento-layout"', self.page)

    def test_group_modal_uses_bento_widths(self):
        modal = re.search(
            r'<form id="groupForm">.*?</form>', self.page, re.DOTALL)
        self.assertIsNotNone(modal)
        modal_html = modal.group(0)
        self.assertIn('Largeur Bento', modal_html)
        self.assertIn('6/12 · Moitié', modal_html)
        self.assertIn('12/12 · Pleine largeur', modal_html)
        # La hauteur et les tailles héritées de l'ancienne grille ont disparu.
        self.assertNotIn('name="row_span"', modal_html)
        self.assertNotIn('name="icon_size"', modal_html)
        self.assertNotIn('name="text_size"', modal_html)

    def test_widget_modal_uses_bento_widths(self):
        modal = re.search(
            r'<form id="gridWidgetForm">.*?</form>', self.page, re.DOTALL)
        self.assertIsNotNone(modal)
        modal_html = modal.group(0)
        self.assertIn('Largeur Bento', modal_html)
        self.assertIn('3/12 · Quart', modal_html)
        self.assertIn('6/12 · Moitié', modal_html)
        self.assertIn('12/12 · Pleine largeur', modal_html)
        # Même ménage que la modale de groupe : hauteur et tailles retirées.
        self.assertNotIn('name="row_span"', modal_html)
        self.assertNotIn('name="icon_size"', modal_html)
        self.assertNotIn('name="text_size"', modal_html)
        self.assertNotIn('gridWidgetRowSpan', modal_html)
        # Les cartes de widget ne portent plus les classes de taille mortes.
        self.assertNotIn('size-icon-', self.page)
        self.assertNotIn('size-text-', self.page)


if __name__ == '__main__':
    unittest.main()
