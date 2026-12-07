"""FabHome — Blueprint : pages HTML."""

import json
import os

from flask import Blueprint, render_template, request, redirect, url_for, send_from_directory, session

import models
from fabsuite_core.auth import admin_required
from routes import get_current_profile_id
from routes.api_suite import gui_launcher_command
from routes.launcher import _url_origin, _window_targets

bp = Blueprint('pages', __name__)

UPLOAD_DIR = os.path.join(os.environ.get('FABHOME_DATA', 'data'), 'uploads')


@bp.app_template_filter('window_target')
def window_target(url, targets=None):
    """Cible d'un lien : fenêtre nommée si l'URL est une app de la suite."""
    if not url or not targets:
        return '_blank'
    return targets.get(_url_origin(url), '_blank')

THEME_LABELS = {
    'auto': 'Auto (système)',
    'nord': 'Nord',
    'dracula': 'Dracula',
    'ocean': 'Océan',
    'forest': 'Forêt',
    'sunset': 'Coucher de soleil',
    'custom': 'Personnalisé',
}


def _services_for_view(services):
    """Copie des services sans clé API, avec un marqueur de présence."""
    view = []
    for service in services:
        item = dict(service)
        item['has_api_key'] = bool(item.pop('api_key', ''))
        view.append(item)
    return view


@bp.route('/tableau-de-bord')
def index():
    # Le mode edition modifie la configuration : il demande une connexion.
    if request.args.get('edit') and not session.get('admin_logged_in'):
        return redirect(url_for('fabsuite_admin.login', next=url_for('pages.admin')))
    profile_id = get_current_profile_id()
    settings = models.get_settings(profile_id)
    pages = models.get_pages(profile_id)
    default_page = pages[0]['id'] if pages else 1
    page_id = request.args.get('page', default_page, type=int)
    # Valider que la page appartient au profil courant
    valid_page_ids = {p['id'] for p in pages}
    if page_id not in valid_page_ids:
        page_id = default_page
    groups = models.get_groups(page_id=page_id)
    widgets = {w['type']: w for w in models.get_widgets(profile_id)}

    services = models.get_services()
    services_view = _services_for_view(services)
    profiles = models.get_profiles()
    current_profile = models.get_profile(profile_id)
    grid_widgets = models.get_grid_widgets(page_id)
    suite_apps = models.get_suite_apps()
    suite_window_targets = _window_targets([
        {'app_id': app['app_id'],
         'url': (app.get('browser_url') or app.get('url') or '')}
        for app in suite_apps
    ])
    home_mode = settings.get('home_mode', 'grid')
    if home_mode not in ('launchpad', 'grid'):
        home_mode = 'grid'
    # La liste sert aussi aux réglages des illustrations, quel que soit le mode.
    launchpad_apps = models.get_launchpad_apps()
    launchpad_online = sum(
        1 for app in launchpad_apps if app['status'] == 'running')

    return render_template('index.html',
                           settings=settings, groups=groups, widgets=widgets,
                           theme_labels=THEME_LABELS,
                           pages=pages, current_page=page_id,
                           services=services_view,
                           profiles=profiles,
                           current_profile=current_profile,
                           grid_widgets=grid_widgets,
                           suite_apps=suite_apps,
                           suite_window_targets=suite_window_targets,
                           launchpad_apps=launchpad_apps,
                           launchpad_online=launchpad_online,
                           suite_blur_default=models.SUITE_BLUR_DEFAULT,
                           home_mode=home_mode,
                           suite_gui_command=gui_launcher_command(),
                           groups_json=json.dumps(groups),
                           widgets_json=json.dumps(widgets),
                           pages_json=json.dumps(pages),
                           services_json=json.dumps(services_view),
                           profiles_json=json.dumps(profiles),
                           grid_widgets_json=json.dumps(grid_widgets))


@bp.route('/admin')
@admin_required
def admin():
    return redirect(url_for('pages.index', edit=1))


@bp.route('/uploads/<path:filepath>')
def serve_upload(filepath):
    return send_from_directory(UPLOAD_DIR, filepath)
