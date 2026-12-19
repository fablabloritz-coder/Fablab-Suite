"""
FabBoard — Routes pages (blueprints)
Pages HTML : dashboard, slides, paramètres, médias, test-api
"""

from flask import Blueprint, render_template, abort

from fabsuite_core.auth import admin_required
from models import get_theme

bp = Blueprint('pages', __name__)


def _style_dashboard():
    """Style global enregistré : 'pundus' par défaut, 'classique' en secours."""
    try:
        theme = get_theme() or {}
    except Exception:
        theme = {}
    style = theme.get('style')
    return 'classique' if style == 'classique' else 'pundus'


@bp.route('/')
def dashboard():
    """Page principale : dashboard TV plein écran."""
    return render_template(
        'dashboard.html', page='dashboard',
        pundus_style=(_style_dashboard() == 'pundus'),
    )


@bp.route('/ecran/<int:ecran>')
def dashboard_ecran(ecran):
    """Dashboard dédié à un écran : chaque écran ouvre sa propre URL.

    `/` reste l'écran 1 (compatibilité totale avec les installations existantes) ;
    l'écran 2 s'ouvre sur `/ecran/2`. Chaque fenêtre a son propre cycle de slides.
    """
    if ecran not in (1, 2):
        abort(404)
    return render_template(
        'dashboard.html', page='dashboard', ecran=ecran,
        pundus_style=(_style_dashboard() == 'pundus'),
    )


@bp.route('/slides')
@admin_required
def slides():
    """Page de configuration des slides (Phase 1.5)."""
    return render_template('slides.html', page='slides')


@bp.route('/test-api')
@admin_required
def test_api():
    """Page de test des API."""
    return render_template('test_api.html')


@bp.route('/parametres')
@admin_required
def parametres():
    """Page de configuration."""
    return render_template('parametres.html', page='parametres')


@bp.route('/medias')
@admin_required
def medias():
    """Page de gestion des médias (images et vidéos)."""
    return render_template('medias.html', page='medias')
