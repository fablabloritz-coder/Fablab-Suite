"""FabHome — lanceur : accueil, bandeau du jour et raccourcis administrés.

La page d'accueil est un lanceur : les quatre applications de la suite, les
raccourcis web de l'admin et une seule alerte utile. Le bandeau interroge
PretGo en lecture seule (``GET /api/fabsuite/tournee``) avec un délai court :
si PretGo est injoignable ou que l'API n'est pas configurée, le bandeau
disparaît et la page reste utilisable.

Les raccourcis sont stockés en base (table ``shortcuts``), comme les autres
paramètres de FabHome : jamais dans le ``.env``. Leur écriture est réservée à
l'administrateur.
"""

import os
import re
from datetime import date
from urllib.parse import urlsplit, urlunsplit

from flask import (
    Blueprint,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import models
from fabsuite_core import oidc
from fabsuite_core.auth import admin_required
from fabsuite_core.pretgo_client import PretGoClient
from routes import APP_VERSION, get_current_profile_id

bp = Blueprint('launcher', __name__)

WELCOME_NAME_DEFAULT = 'Steven'
SHORTCUT_ICON_DEFAULT = models.SHORTCUT_ICON_DEFAULT
SHORTCUT_NAME_MAX = 80
SHORTCUT_URL_MAX = 500
SHORTCUT_COLOR_LABELS = (
    ('bleu', 'Bleu'),
    ('vert', 'Vert'),
    ('violet', 'Violet'),
    ('orange', 'Orange'),
    ('cyan', 'Cyan'),
)
_SHORTCUT_ICON_RE = re.compile(r'^bi-[a-z0-9-]{1,40}$')
_SHORTCUT_LIBRARY_RE = re.compile(r'^/uploads/icons/[A-Za-z0-9._-]{1,80}$')

_JOURS = ('Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche')
_MOIS = (
    'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
    'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre',
)

# Les quatre tuiles du lanceur. L'URL vient de la suite enregistrée quand
# l'app s'est annoncée ; sinon on retombe sur le port local publié.
TOOLS = (
    {
        'app_id': 'pretgo',
        'name': 'PretGo',
        'description': 'Tournée du jour',
        'icon': 'bi-clock',
        'fallback_url': 'http://localhost:5000',
    },
    {
        'app_id': 'fabtrack',
        'name': 'Fabtrack',
        'description': 'Prêts aux élèves',
        'icon': 'bi-bookmark',
        'fallback_url': 'http://localhost:5555',
    },
    {
        'app_id': 'fabboard',
        'name': 'FabBoard',
        'description': 'Affichage des salles',
        'icon': 'bi-layout-text-window',
        'fallback_url': 'http://localhost:5580',
    },
    {
        'app_id': 'fabinventory',
        'name': 'FabInventory',
        'description': 'Inventaire',
        'icon': 'bi-database',
        'fallback_url': 'http://localhost:5590',
    },
)

# Versions affichées en pied de page, dans l'ordre de la maquette. Seules
# FabHome et les apps déjà annoncées à la suite sont renseignées : aucune
# lecture réseau n'est faite pour remplir cette ligne.
VERSION_APPS = (
    ('fabhome', 'FabHome', 'FH'),
    ('pretgo', 'PretGo', 'PG'),
    ('fabtrack', 'Fabtrack', 'FT'),
    ('fabboard', 'FabBoard', 'FB'),
    ('fabinventory', 'FabInventory', 'FI'),
)

_CLIENT = None
_CLIENT_KEY = None


# ── Configuration ─────────────────────────────────────────

def _is_running_in_docker():
    return os.path.exists('/.dockerenv')


def _setting(name, default=''):
    """Priorité : configuration Flask (tests), puis environnement."""
    value = current_app.config.get(name)
    if value is None:
        value = os.environ.get(name)
    if value is None:
        return default
    return str(value).strip()


def _number(name, default, minimum, maximum):
    try:
        value = float(_setting(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _browser_url(url):
    """Traduit une adresse serveur en adresse ouvrable par le navigateur.

    ``host.docker.internal`` et les noms de service Docker (``pretgo``) ne
    sont pas résolvables depuis le navigateur : on les remplace par
    ``localhost`` et l'on garde le port publié.
    """
    if not url:
        return url
    try:
        parts = urlsplit(url)
        host = parts.hostname or ''
        single_label = host and '.' not in host and host != 'localhost'
        if host == 'host.docker.internal' or single_label:
            netloc = 'localhost' + (f':{parts.port}' if parts.port else '')
            return urlunsplit(
                (parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return url
    return url


def _default_pretgo_url():
    if _is_running_in_docker():
        return 'http://host.docker.internal:5000'
    return 'http://localhost:5000'


def get_pretgo_client():
    """Client singleton : son cache évite un appel PretGo à chaque affichage.

    ``stale_ttl=0`` : une donnée périmée ne sert jamais. Si PretGo ne répond
    plus, le bandeau doit disparaître, pas afficher une alerte d'hier.
    """
    global _CLIENT, _CLIENT_KEY
    url = _setting('PRETGO_URL') or _default_pretgo_url()
    token = _setting('PRETGO_API_TOKEN')
    timeout = _number('FABHOME_PRETGO_TIMEOUT', 1.5, 0.5, 10)
    cache_ttl = _number('FABHOME_PRETGO_CACHE_TTL', 60, 0, 3600)
    key = (url, token, timeout, cache_ttl)
    if _CLIENT is None or _CLIENT_KEY != key:
        _CLIENT = PretGoClient(
            url, token, timeout=timeout, cache_ttl=cache_ttl, stale_ttl=0)
        _CLIENT_KEY = key
    return _CLIENT


def clear_pretgo_cache():
    """Vide le cache (tests et diagnostic)."""
    global _CLIENT, _CLIENT_KEY
    if _CLIENT is not None:
        _CLIENT.clear_cache()
    _CLIENT = None
    _CLIENT_KEY = None


# ── Bandeau du jour ───────────────────────────────────────

def _registered_link(app):
    """Lien navigateur d'une app enregistrée, traduit pour le navigateur."""
    return _browser_url((app.get('browser_url') or '').strip())


def _pretgo_browser_url():
    for app in models.get_suite_apps():
        if (app.get('app_id') or '').strip() == 'pretgo':
            url = _registered_link(app)
            if url:
                return url
    return _browser_url(_setting('PRETGO_URL') or _default_pretgo_url())


def _late_loans_banner():
    """Une seule ligne utile, ou ``None`` : jamais d'erreur visible."""
    try:
        result = get_pretgo_client().get_tournee()
        if not result.ok or not result.data:
            return None
        total = int(result.data.get('total') or 0)
    except (TypeError, ValueError, RuntimeError):
        return None
    except Exception:  # garde-fou : le lanceur ne dépend pas de PretGo
        current_app.logger.warning(
            "Bandeau PretGo indisponible", exc_info=True)
        return None
    if total <= 0:
        return None
    if total == 1:
        text = "1 prêt en retard à relancer aujourd'hui"
    else:
        text = f"{total} prêts en retard à relancer aujourd'hui"
    return {'count': total, 'text': text, 'url': _pretgo_browser_url()}


def _date_label(day=None):
    day = day or date.today()
    number = '1er' if day.day == 1 else str(day.day)
    return f"{_JOURS[day.weekday()]} {number} {_MOIS[day.month - 1]}"


def _versions():
    """Version de chaque app, sans appel réseau.

    FabHome vient de ``APP_VERSION`` ; les autres de leur dernière annonce
    dans ``suite_apps`` (manifeste). Une app jamais annoncée reste en « — »
    plutôt que d'inventer une version.
    """
    installed = {
        (app.get('app_id') or '').strip(): (app.get('version') or '').strip()
        for app in models.get_suite_apps()
    }
    rows = []
    for app_id, name, short in VERSION_APPS:
        version = (APP_VERSION if app_id == 'fabhome'
                   else installed.get(app_id, ''))
        rows.append({
            'name': name,
            'short': short,
            'version': version or '—',
        })
    return rows


def _tools():
    registered = {
        (app.get('app_id') or '').strip(): app
        for app in models.get_suite_apps()
    }
    tiles = []
    for tool in TOOLS:
        app = registered.get(tool['app_id']) or {}
        url = _registered_link(app) or _browser_url(
            _setting('PRETGO_URL') if tool['app_id'] == 'pretgo' else ''
        ) or tool['fallback_url']
        tiles.append({
            'name': tool['name'],
            'description': tool['description'],
            'icon': tool['icon'],
            'url': url,
        })
    return tiles


# ── Accueil ───────────────────────────────────────────────

def _theme(settings):
    return 'light' if settings.get('theme') == 'light' else 'dark'


def _auth_links():
    sso = oidc.configuration_depuis_env() is not None
    login_endpoint = 'oidc_sso.login' if sso else 'fabsuite_admin.login'
    return {
        'login_url': url_for(login_endpoint, next=url_for('launcher.home')),
        'logout_url': url_for('fabsuite_admin.logout'),
        'admin_name': (session.get('admin_username')
                       or session.get('oidc_email') or 'Admin'),
    }


@bp.route('/')
def home():
    settings = models.get_settings(get_current_profile_id())
    return render_template(
        'launcher.html',
        theme=_theme(settings),
        **_auth_links(),
        date_label=_date_label(),
        welcome_name=(settings.get('welcome_name') or WELCOME_NAME_DEFAULT),
        banner=_late_loans_banner(),
        tools=_tools(),
        shortcuts=models.get_shortcuts(),
        versions=_versions(),
    )


# ── Raccourcis (administration) ───────────────────────────

def _safe_url(value):
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ('http', 'https') and bool(parts.netloc)


def _clean_icon(icon):
    icon = (icon or '').strip()
    if not icon:
        return SHORTCUT_ICON_DEFAULT, ''
    if _SHORTCUT_ICON_RE.match(icon) or _SHORTCUT_LIBRARY_RE.match(icon):
        return icon, ''
    if _safe_url(icon):
        return icon, ''
    return None, ('Icône invalide : nom Bootstrap Icons (bi-globe), image de la '
                  'bibliothèque ou adresse http(s).')


def _clean_shortcut_form(form):
    """Retourne ``(valeurs, erreur)``. Le message est affiché tel quel."""
    name = (form.get('name') or '').strip()
    url = (form.get('url') or '').strip()
    if not name:
        return None, 'Le nom du raccourci est obligatoire.'
    if len(name) > SHORTCUT_NAME_MAX:
        return None, f'Le nom ne doit pas dépasser {SHORTCUT_NAME_MAX} caractères.'
    if len(url) > SHORTCUT_URL_MAX:
        return None, f"L'adresse ne doit pas dépasser {SHORTCUT_URL_MAX} caractères."
    if not _safe_url(url):
        return None, "L'adresse doit commencer par http:// ou https://."
    icon, error = _clean_icon(form.get('icon'))
    if error:
        return None, error
    color = (form.get('color') or '').strip()
    if color and color not in models.SHORTCUT_COLORS:
        return None, 'Couleur inconnue.'
    return {'name': name, 'url': url, 'icon': icon, 'color': color}, ''


def _back_to_shortcuts(**params):
    return redirect(url_for('launcher.shortcuts_page', **params))


@bp.route('/raccourcis')
@admin_required
def shortcuts_page():
    edit_id = request.args.get('edit', type=int)
    editing = models.get_shortcut(edit_id) if edit_id else None
    return render_template(
        'launcher_shortcuts.html',
        theme=_theme(models.get_settings(get_current_profile_id())),
        shortcuts=models.get_shortcuts(),
        editing=editing,
        message=(request.args.get('ok') or '').strip(),
        error=(request.args.get('erreur') or '').strip(),
        icon_default=SHORTCUT_ICON_DEFAULT,
        colors=SHORTCUT_COLOR_LABELS,
        selected_color=(editing.get('color') or '') if editing else '',
    )


@bp.route('/raccourcis/ajouter', methods=['POST'])
@admin_required
def shortcut_create():
    values, error = _clean_shortcut_form(request.form)
    if error:
        return _back_to_shortcuts(erreur=error)
    models.create_shortcut(
        values['name'], values['url'], values['icon'], values['color'])
    return _back_to_shortcuts(ok='Raccourci ajouté.')


@bp.route('/raccourcis/<int:shortcut_id>/modifier', methods=['POST'])
@admin_required
def shortcut_update(shortcut_id):
    if models.get_shortcut(shortcut_id) is None:
        return _back_to_shortcuts(erreur='Raccourci introuvable.')
    values, error = _clean_shortcut_form(request.form)
    if error:
        return _back_to_shortcuts(erreur=error)
    models.update_shortcut(
        shortcut_id, values['name'], values['url'], values['icon'],
        values['color'])
    return _back_to_shortcuts(ok='Raccourci modifié.')


@bp.route('/raccourcis/<int:shortcut_id>/supprimer', methods=['POST'])
@admin_required
def shortcut_delete(shortcut_id):
    if models.get_shortcut(shortcut_id) is None:
        return _back_to_shortcuts(erreur='Raccourci introuvable.')
    models.delete_shortcut(shortcut_id)
    return _back_to_shortcuts(ok='Raccourci supprimé.')


@bp.route('/raccourcis/<int:shortcut_id>/deplacer', methods=['POST'])
@admin_required
def shortcut_move(shortcut_id):
    direction = 'up' if request.form.get('direction') == 'up' else 'down'
    if not models.move_shortcut(shortcut_id, direction):
        return _back_to_shortcuts(erreur='Déplacement impossible.')
    return _back_to_shortcuts(ok='Ordre enregistré.')

