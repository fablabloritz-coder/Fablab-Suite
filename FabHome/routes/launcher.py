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

from fabsuite_core import adresses
from fabsuite_core.pronote import (
    DISABLED_MESSAGE as PRONOTE_DISABLED_MESSAGE,
    enabled as pronote_enabled,
)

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
from routes.api_suite import (
    GITHUB_REPOSITORY, GUI_LAUNCHER_COMMAND, delete_suite_background_file,
    store_suite_background)

bp = Blueprint('launcher', __name__)

SHORTCUT_ICON_DEFAULT = models.SHORTCUT_ICON_DEFAULT
SHORTCUT_NAME_MAX = 80
SHORTCUT_URL_MAX = 500
SHORTCUT_GROUP_NAME_MAX = 80
# Dérivés de la palette unique de ``models`` : aucune couleur en double ici.
SHORTCUT_COLOR_LABELS = tuple(
    (key, label) for key, label, _hex in models.SHORTCUT_PALETTE)
SHORTCUT_COLOR_HEX = {
    key: hex_value for key, _label, hex_value in models.SHORTCUT_PALETTE}


def _shortcut_rgba(hex_color, alpha):
    value = hex_color.lstrip('#')
    red, green, blue = (int(value[index:index + 2], 16)
                        for index in (0, 2, 4))
    return f'rgba({red}, {green}, {blue}, {alpha})'


def _shortcut_lighten(hex_color, ratio):
    value = hex_color.lstrip('#')
    channels = [int(value[index:index + 2], 16) for index in (0, 2, 4)]
    mixed = [int(round(channel * (1 - ratio) + 255 * ratio))
             for channel in channels]
    return '#{:02x}{:02x}{:02x}'.format(*mixed)


SHORTCUT_COLOR_STYLES = {
    key: {
        'tint': _shortcut_rgba(color, 0.2),
        'tint_dark': _shortcut_rgba(color, 0.32),
        'icon_dark': _shortcut_lighten(color, 0.42),
    }
    for key, color in SHORTCUT_COLOR_HEX.items()
}
TOOL_FALLBACK_COLORS = {
    'pretgo': '#2f5fe0',
    'fabtrack': '#e67e22',
    'fabboard': '#3b5bdb',
    'fabinventory': '#0e7490',
}
# Accent clair de la charte (docs/STYLE-FABSUITE.md) : fond des pastilles
# et teinte de la carte. Accent fort : texte lisible sur ce fond.
TOOL_ACCENTS = models.LAUNCHPAD_ACCENTS
# Couleur forte de l'app : texte lisible sur fond blanc (4,5:1).
TOOL_ACCENT_STRONG = {
    'pretgo': '#0369a1',
    'fabtrack': '#3f6212',
    'fabboard': '#6b21a8',
    'fabinventory': '#9a3412',
}
_TOOL_UPLOAD_RE = re.compile(
    r'^/uploads/(?:suite-bg|icons)/[A-Za-z0-9][A-Za-z0-9._-]*$')
_TOOL_IMAGE_URL_RE = re.compile(r'^https?://[^\s"\'()<>\\]{1,480}$')
_TOOL_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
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
        'description': 'Gestion des prêts de matériel pour établissements',
        'icon': 'bi-clock',
        'fallback_url': 'http://localhost:5000',
    },
    {
        'app_id': 'fabtrack',
        'name': 'FabTrack',
        'description': 'Suivi des consommations machines et matériaux du FabLab',
        'icon': 'bi-bookmark',
        'fallback_url': 'http://localhost:5555',
    },
    {
        'app_id': 'fabboard',
        'name': 'FabBoard',
        'description': 'Dashboard TV temps réel pour le FabLab',
        'icon': 'bi-layout-text-window',
        'fallback_url': 'http://localhost:5580',
    },
    {
        'app_id': 'fabinventory',
        'name': 'FabInventory',
        'description': "Gestionnaire d'inventaire de masters informatique",
        'icon': 'bi-pc-display',
        'fallback_url': 'http://localhost:5590',
    },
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


def _url_origin(url):
    """Origine HTTP(S) normalisée, ou None si l'URL n'est pas ouvrable."""
    try:
        parts = urlsplit((url or '').strip())
    except (TypeError, ValueError):
        return None
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        return None
    return (parts.scheme, parts.hostname.lower(), parts.port)


def _window_targets(tools):
    """Nom de fenêtre stable de chaque app, indexé par son origine."""
    targets = {}
    for tool in tools:
        origin = _url_origin(tool.get('url'))
        if origin:
            targets[origin] = f"fabsuite-{tool['app_id']}"
    return targets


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


# ── Bandeau du jour ───────────────────────────────────────

def _registered_link(app):
    """Lien navigateur d'une app enregistrée, traduit pour le navigateur."""
    return _browser_url((app.get('browser_url') or '').strip())


def _pretgo_browser_url(apps):
    # Domaine public d'abord : c'est le seul produit par FABSUITE_DOMAINE.
    url = adresses.url_app('pretgo')
    if url:
        return url
    for app in apps:
        if (app.get('app_id') or '').strip() == 'pretgo':
            url = _registered_link(app)
            if url:
                return url
    return _browser_url(_setting('PRETGO_URL') or _default_pretgo_url())


def _late_loans_banner(apps):
    """Une seule ligne utile, ou ``None`` : jamais d'erreur visible."""
    if not pronote_enabled():
        return None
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
    return {'count': total, 'text': text, 'url': _pretgo_browser_url(apps)}


def _date_label(day=None):
    day = day or date.today()
    number = '1er' if day.day == 1 else str(day.day)
    return f"{_JOURS[day.weekday()]} {number} {_MOIS[day.month - 1]}"


def _safe_tool_background(value):
    value = (value or '').strip()
    if not value:
        return ''
    if models.safe_suite_background_url(value) or _TOOL_UPLOAD_RE.match(value):
        return value
    if _TOOL_IMAGE_URL_RE.match(value):
        return value
    return None


def _tool_image_available(url):
    if not url:
        return False
    if url.startswith('/static/'):
        path = os.path.join(current_app.static_folder, url[len('/static/'):])
    elif url.startswith('/uploads/'):
        path = os.path.join(
            os.environ.get('FABHOME_DATA', 'data'), url.lstrip('/'))
    else:
        return True
    return os.path.isfile(path)


def _tool_color(app_id, app):
    color = ((app or {}).get('background_color') or '').strip()
    if _TOOL_COLOR_RE.match(color):
        return color
    color = ((app or {}).get('color') or '').strip()
    if _TOOL_COLOR_RE.match(color):
        return color
    return TOOL_FALLBACK_COLORS.get(app_id, '#14161b')


def _tool_background(settings, app_id, app):
    custom = ((app or {}).get('background_url') or '').strip()
    url = custom or models.SUITE_DEFAULT_BACKGROUNDS.get(app_id, '')
    if not _tool_image_available(url):
        url = ''
    blur = (app or {}).get('background_blur')
    if blur is None:
        blur = models.SUITE_BLUR_DEFAULT
    vignette = (app or {}).get('background_vignette')
    if vignette is None:
        vignette = settings.get('launchpad_vignette')
    opacity = models.clamp_suite_background_opacity(
        (app or {}).get('background_opacity'))
    tint = 0 if opacity == 0 else max(opacity / 100, 0.25)
    chosen = ((app or {}).get('background_color') or '').strip()
    veil_color = (chosen if _TOOL_COLOR_RE.match(chosen)
                  else TOOL_ACCENTS.get(app_id, '#ffffff'))
    return {
        'background': url,
        'background_custom': bool(custom),
        'blur': models.clamp_suite_blur(blur),
        'vignette': models.clamp_suite_vignette(vignette),
        'opacity': opacity,
        'tint': round(tint, 3),
        'color': _tool_color(app_id, app),
        'veil_color': veil_color,
    }


def _tool_status(app):
    """Libellé et tonalité, depuis la table partagée de ``models``."""
    status = ((app or {}).get('status') or '').strip().lower()
    return models.LAUNCHPAD_STATUS_META.get(
        status, models.LAUNCHPAD_UNKNOWN_STATUS)


def _annuaire_tool(settings):
    """Carte d'accès à l'Annuaire, page de FabHome réservée aux admins.

    Même composant et même style que les cartes des apps de la Suite, mais
    lien interne (pas un onglet d'app séparé) et version de FabHome.
    """
    style = _tool_background(settings, 'annuaire', {})
    return {
        'app_id': 'annuaire',
        'registered_id': None,
        'name': 'Annuaire',
        'description': 'Répertoire des humains de la FabLab Suite',
        'icon': 'bi-journal-address',
        'url': url_for('annuaire.index'),
        'version': f'v{APP_VERSION}',
        'online': True,
        'status_label': 'Admin',
        'status_tone': 'info',
        'settings_url': '',
        'accent': '#75c4ed',
        'accent_fort': '#0369a1',
        'internal': True,
        **style,
    }


def _tools(settings, apps):
    registered = {
        (app.get('app_id') or '').strip(): app
        for app in apps
    }
    tiles = []
    for tool in TOOLS:
        app = registered.get(tool['app_id']) or {}
        url = adresses.url_app(tool['app_id']) or _registered_link(app) or _browser_url(
            _setting('PRETGO_URL') if tool['app_id'] == 'pretgo' else ''
        ) or tool['fallback_url']
        style = _tool_background(settings, tool['app_id'], app)
        registered_icon = (app.get('icon') or '').strip()
        icon = (
            registered_icon
            if registered_icon != 'bi-app'
            and _SHORTCUT_ICON_RE.match(registered_icon)
            else tool['icon']
        )
        version = (app.get('version') or '').strip()
        status_label, status_tone = _tool_status(app)
        settings_url = ''
        if tool['app_id'] == 'fabboard':
            base = _registered_link(app)
            if base:
                settings_url = base.rstrip('/') + '/parametres'
        tiles.append({
            'app_id': tool['app_id'],
            'registered_id': app.get('id'),
            'name': tool['name'],
            'description': tool['description'],
            'icon': icon,
            'url': url,
            'version': f'v{version}' if version else '—',
            'online': (app.get('status') or '') == 'running',
            'status_label': status_label,
            'status_tone': status_tone,
            'settings_url': settings_url,
            'accent': TOOL_ACCENTS.get(tool['app_id'], '#ffffff'),
            'accent_fort': TOOL_ACCENT_STRONG.get(tool['app_id'], '#292d30'),
            **style,
        })
    return tiles


# ── Accueil ───────────────────────────────────────────────

def _theme_preference(settings):
    """'auto' tant qu'aucun choix clair/sombre n'a été enregistré."""
    value = (settings.get('theme') or '').strip().lower()
    return value if value in ('light', 'dark') else 'auto'


def _theme(settings):
    # Rendu serveur : 'auto' part du sombre puis un script très court applique
    # prefers-color-scheme avant l'affichage du contenu.
    return 'light' if _theme_preference(settings) == 'light' else 'dark'


def _premier_mot(valeur):
    texte = (valeur or '').strip()
    return texte.split()[0] if texte else ''


def _welcome_name():
    """Prénom de la personne connectée, ou '' pour un accueil neutre.

    Compte Keycloak rattaché à une fiche Annuaire : prénom de la fiche.
    Compte Keycloak sans fiche : premier mot du nom affiché, ou identifiant
    du compte. Compte admin local de la suite : nom du compte. Le compte
    admin partagé (service) et un visiteur n'affichent aucun nom.
    """
    if not session.get('admin_logged_in'):
        return ''
    if session.get('oidc_sub'):
        try:
            import keycloak_comptes

            if keycloak_comptes.est_admin_partage_session(session):
                return ''
        except Exception:
            pass
        fiche_id = session.get('oidc_fiche_id')
        if fiche_id:
            try:
                import annuaire

                fiche = annuaire.get_humain(fiche_id)
            except Exception:
                fiche = None
            if isinstance(fiche, dict):
                prenom = (fiche.get('prenom') or '').strip()
                if prenom:
                    return prenom
        nom = _premier_mot(session.get('admin_username'))
        if nom:
            return nom
        return _premier_mot(session.get('oidc_username'))
    nom = _premier_mot(session.get('admin_username'))
    if nom:
        return nom
    store = current_app.extensions.get('fabsuite_auth')
    if store is not None:
        try:
            return _premier_mot(store.username())
        except Exception:
            return ''
    return ''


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
    is_admin = bool(session.get('admin_logged_in'))
    from fabsuite_core.droits import a_droit, a_un_droit, est_admin_suite
    peu_editer = bool(is_admin and (
        est_admin_suite()
        or a_un_droit((
            'fabhome.shortcuts.manage', 'fabhome.dashboard.manage',
            'fabhome.suite_apps.manage',
        ))
    ))
    edit_mode = peu_editer and request.args.get('edition') == '1'
    # Une seule lecture des apps annoncées : elle alimente les tuiles et le
    # bandeau de l'accueil.
    suite_apps = models.get_suite_apps()
    tools = _tools(settings, suite_apps)
    if is_admin and (est_admin_suite() or a_droit('annuaire.consulter')):
        tools = tools + [_annuaire_tool(settings)]
    return render_template(
        'launcher.html',
        theme=_theme(settings),
        theme_preference=_theme_preference(settings),
        is_admin=is_admin,
        peu_editer=peu_editer,
        edit_mode=edit_mode,
        **_auth_links(),
        date_label=_date_label(),
        search_provider=(settings.get('search_provider') or 'google'),
        welcome_name=_welcome_name(),
        banner=_late_loans_banner(suite_apps),
        releases_url=f'https://github.com/{GITHUB_REPOSITORY}/releases',
        tools=tools,
        shortcut_groups=_shortcut_group_tree(
            visible_only=True, include_empty=False,
            window_targets=_window_targets(tools)),
    )


@bp.route('/animations')
def animations_page():
    """Page temporaire de demonstration des mouvements (publique, noindex)."""
    return render_template('animations.html')


@bp.route('/installer')
def install_page():
    """Mode application : installation directe ou raccourci en fenêtre.

    Le bouton d'installation directe n'apparaît que si le navigateur émet
    ``beforeinstallprompt`` (contexte sécurisé). Sur une adresse http du
    réseau, la page affiche les instructions de repli et les commandes
    ``--app`` pour Edge et Chrome.
    """
    settings = models.get_settings(get_current_profile_id())
    tools = _tools(settings, models.get_suite_apps())
    install_apps = [{
        'name': 'FabHome',
        'url': url_for('launcher.home', _external=True),
    }]
    install_apps.extend(
        {'name': tool['name'], 'url': tool['url']}
        for tool in tools)
    return render_template(
        'installer.html',
        theme=_theme(settings),
        theme_preference=_theme_preference(settings),
        settings=settings,
        install_apps=install_apps,
        gui_command=GUI_LAUNCHER_COMMAND,
    )


# ── Outils (administration) ───────────────────────────────

def _image_library():
    entries, seen = [], set()
    for app_id, url in models.SUITE_DEFAULT_BACKGROUNDS.items():
        if app_id == 'fabhome' or url in seen:
            continue
        seen.add(url)
        entries.append({'label': f'Photo {app_id}', 'url': url})
    base = os.path.join(os.environ.get('FABHOME_DATA', 'data'), 'uploads')
    for folder in ('suite-bg', 'icons'):
        directory = os.path.join(base, folder)
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            continue
        for name in names:
            if os.path.splitext(name)[1].lower() not in (
                    '.png', '.jpg', '.jpeg', '.webp'):
                continue
            url = f'/uploads/{folder}/{name}'
            if url in seen:
                continue
            seen.add(url)
            entries.append({'label': name, 'url': url})
    return entries


def _tool_from_slug(app_id):
    return next((t for t in TOOLS if t['app_id'] == app_id), None)


@bp.route('/outils')
@admin_required
def tools_page():
    settings = models.get_settings(get_current_profile_id())
    registered = {
        (app.get('app_id') or '').strip(): app
        for app in models.get_suite_apps()
    }
    rows = []
    for tool in TOOLS:
        app = registered.get(tool['app_id'])
        style = _tool_background(settings, tool['app_id'], app or {})
        version = ((app or {}).get('version') or '').strip()
        status_label, status_tone = _tool_status(app)
        rows.append({
            'app_id': tool['app_id'],
            'registered_id': (app or {}).get('id'),
            'name': tool['name'],
            'description': tool['description'],
            'icon': tool['icon'],
            'version': f'v{version}' if version else '—',
            'accent': TOOL_ACCENTS.get(tool['app_id'], '#ffffff'),
            'accent_fort': TOOL_ACCENT_STRONG.get(tool['app_id'], '#292d30'),
            'status_label': status_label,
            'status_tone': status_tone,
            'registered': app is not None,
            'stored_background': ((app or {}).get('background_url') or ''),
            'stored_blur': (app or {}).get('background_blur'),
            'stored_vignette': (app or {}).get('background_vignette'),
            'stored_opacity': (app or {}).get('background_opacity'),
            'stored_color': ((app or {}).get('background_color') or ''),
            **style,
        })
    return render_template(
        'launcher_tools.html',
        theme=_theme(settings),
        theme_preference=_theme_preference(settings),
        tools=rows,
        library=_image_library(),
        message=(request.args.get('ok') or '').strip(),
        error=(request.args.get('erreur') or '').strip(),
    )


@bp.route('/outils/<app_id>', methods=['POST'])
@admin_required
def tool_update(app_id):
    tool = _tool_from_slug(app_id)
    app = models.get_suite_app_by_app_id(app_id)
    if tool is None:
        return redirect(url_for('launcher.tools_page',
                                erreur='Outil inconnu.'))
    if app is None:
        return redirect(url_for('launcher.tools_page',
                                erreur="Application pas encore annoncée."))

    upload = request.files.get('background_file')
    if upload and upload.filename:
        url, error = store_suite_background(upload)
        if error:
            return redirect(url_for('launcher.tools_page', erreur=error))
    else:
        raw = (request.form.get('background_library')
               or request.form.get('background_url') or '')
        url = _safe_tool_background(raw)
        if url is None:
            return redirect(url_for(
                'launcher.tools_page',
                erreur="L'adresse de l'image doit être http(s) ou un fichier "
                       "de la bibliothèque."))
    color = (request.form.get('color') or '').strip()
    if not _TOOL_COLOR_RE.match(color):
        color = _tool_color(app_id, app)
    models.update_suite_app_background(
        app['id'], background_url=url,
        opacity=request.form.get('opacity'),
        blur=request.form.get('blur'),
        vignette=request.form.get('vignette'),
        color=color)
    previous = app.get('background_url') or ''
    if previous and previous != url:
        delete_suite_background_file(previous)
    return redirect(url_for('launcher.tools_page',
                            ok=f'Réglages de {tool["name"]} enregistrés.'))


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


def _shortcut_tint_style(color):
    spec = SHORTCUT_COLOR_STYLES.get((color or '').strip())
    if not spec:
        return ''
    return (f"--sc-tint: {spec['tint']}; "
            f"--sc-tint-dark: {spec['tint_dark']}; "
            f"--sc-icon-dark: {spec['icon_dark']}")


def _shortcut_hidden(shortcut):
    return not pronote_enabled() and models.is_pronote_shortcut(shortcut)


def _shortcut_views(shortcuts=None):
    shortcuts = models.get_shortcuts() if shortcuts is None else shortcuts
    shortcuts = [s for s in shortcuts if not _shortcut_hidden(s)]
    for shortcut in shortcuts:
        shortcut['tint_style'] = _shortcut_tint_style(shortcut.get('color'))
        # Une icône de la bibliothèque dont le fichier a disparu ne doit pas
        # laisser une image cassée sur le lanceur : on retombe sur l'icône
        # générique. Une URL distante reste vérifiée par le navigateur.
        icon = (shortcut.get('icon') or '').strip()
        if icon.startswith('/') and not _tool_image_available(icon):
            shortcut['icon'] = SHORTCUT_ICON_DEFAULT
    return shortcuts


def _shortcut_group_tree(visible_only=False, include_empty=True,
                         window_targets=None):
    shortcuts_by_group = {}
    for shortcut in models.get_shortcuts():
        shortcuts_by_group.setdefault(shortcut['group_id'], []).append(shortcut)
    groups = []
    for group in models.get_shortcut_groups(visible_only=visible_only):
        shortcuts = _shortcut_views(
            shortcuts_by_group.get(group['id'], []))
        for shortcut in shortcuts:
            shortcut['window_target'] = (
                window_targets.get(_url_origin(shortcut.get('url')), '_blank')
                if window_targets else '_blank')
        if not include_empty and not shortcuts:
            continue
        group['shortcuts'] = shortcuts
        group['shortcut_count'] = len(shortcuts)
        groups.append(group)
    return groups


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
    group_id = None
    raw_group = form.get('group_id')
    if raw_group not in (None, ''):
        try:
            group_id = int(raw_group)
        except (TypeError, ValueError):
            return None, 'Groupe de raccourcis inconnu.'
        if models.get_shortcut_group(group_id) is None:
            return None, 'Groupe de raccourcis inconnu.'
    return {'name': name, 'url': url, 'icon': icon, 'color': color,
            'group_id': group_id}, ''


def _clean_group_name(form, exclude_id=None):
    name = (form.get('name') or '').strip()
    if not name:
        return None, 'Le nom du groupe est obligatoire.'
    if len(name) > SHORTCUT_GROUP_NAME_MAX:
        return None, (f'Le nom du groupe ne doit pas dépasser '
                      f'{SHORTCUT_GROUP_NAME_MAX} caractères.')
    if any(group['id'] != exclude_id
           and group['name'].casefold() == name.casefold()
           for group in models.get_shortcut_groups()):
        return None, 'Un groupe porte déjà ce nom.'
    return name, ''


def _back_to_shortcuts(**params):
    return redirect(url_for('launcher.shortcuts_page', **params))


@bp.route('/raccourcis')
@admin_required
def shortcuts_page():
    edit_id = request.args.get('edit', type=int)
    editing = models.get_shortcut(edit_id) if edit_id else None
    if editing and _shortcut_hidden(editing):
        return _back_to_shortcuts(erreur=PRONOTE_DISABLED_MESSAGE)
    selected_color = (editing.get('color') or '') if editing else ''
    groups = _shortcut_group_tree()
    default_group = next(
        (group for group in groups if group['is_default']), groups[0] if groups else None)
    requested_group = request.args.get('group', type=int)
    if requested_group not in {group['id'] for group in groups}:
        requested_group = default_group['id'] if default_group else None
    selected_group_id = (editing['group_id'] if editing
                         else requested_group)
    settings = models.get_settings(get_current_profile_id())
    return render_template(
        'launcher_shortcuts.html',
        theme=_theme(settings),
        theme_preference=_theme_preference(settings),
        shortcut_groups=groups,
        editing=editing,
        message=(request.args.get('ok') or '').strip(),
        error=(request.args.get('erreur') or '').strip(),
        icon_default=SHORTCUT_ICON_DEFAULT,
        colors=SHORTCUT_COLOR_LABELS,
        color_styles=SHORTCUT_COLOR_STYLES,
        selected_color=selected_color,
        selected_style=_shortcut_tint_style(selected_color),
        selected_group_id=selected_group_id,
        group_name_max=SHORTCUT_GROUP_NAME_MAX,
    )


@bp.route('/raccourcis/groupes/ajouter', methods=['POST'])
@admin_required
def shortcut_group_create():
    name, error = _clean_group_name(request.form)
    if error:
        return _back_to_shortcuts(erreur=error)
    models.create_shortcut_group(name, request.form.get('visible') == '1')
    return _back_to_shortcuts(ok='Groupe de raccourcis créé.')


@bp.route('/raccourcis/groupes/<int:group_id>/modifier', methods=['POST'])
@admin_required
def shortcut_group_update(group_id):
    if models.get_shortcut_group(group_id) is None:
        return _back_to_shortcuts(erreur='Groupe de raccourcis introuvable.')
    name, error = _clean_group_name(request.form, exclude_id=group_id)
    if error:
        return _back_to_shortcuts(erreur=error)
    models.update_shortcut_group(
        group_id, name, request.form.get('visible') == '1')
    return _back_to_shortcuts(ok='Groupe de raccourcis enregistré.')


@bp.route('/raccourcis/groupes/<int:group_id>/deplacer', methods=['POST'])
@admin_required
def shortcut_group_move(group_id):
    direction = 'up' if request.form.get('direction') == 'up' else 'down'
    if not models.move_shortcut_group(group_id, direction):
        return _back_to_shortcuts(erreur='Déplacement du groupe impossible.')
    return _back_to_shortcuts(ok='Ordre des groupes enregistré.')


@bp.route('/raccourcis/groupes/<int:group_id>/supprimer', methods=['POST'])
@admin_required
def shortcut_group_delete(group_id):
    group = models.get_shortcut_group(group_id)
    if group is None:
        return _back_to_shortcuts(erreur='Groupe de raccourcis introuvable.')
    if group['is_default']:
        return _back_to_shortcuts(
            erreur='Le groupe par défaut ne peut pas être supprimé.')
    models.delete_shortcut_group(group_id)
    return _back_to_shortcuts(
        ok='Groupe supprimé ; ses raccourcis sont revenus dans le groupe par défaut.')


@bp.route('/raccourcis/ajouter', methods=['POST'])
@admin_required
def shortcut_create():
    values, error = _clean_shortcut_form(request.form)
    if error:
        return _back_to_shortcuts(erreur=error)
    if _shortcut_hidden(values):
        return _back_to_shortcuts(erreur=PRONOTE_DISABLED_MESSAGE)
    models.create_shortcut(
        values['name'], values['url'], values['icon'], values['color'],
        values['group_id'])
    return _back_to_shortcuts(ok='Raccourci ajouté.')


@bp.route('/raccourcis/<int:shortcut_id>/modifier', methods=['POST'])
@admin_required
def shortcut_update(shortcut_id):
    existing = models.get_shortcut(shortcut_id)
    if existing is None:
        return _back_to_shortcuts(erreur='Raccourci introuvable.')
    if _shortcut_hidden(existing):
        return _back_to_shortcuts(erreur=PRONOTE_DISABLED_MESSAGE)
    values, error = _clean_shortcut_form(request.form)
    if error:
        return _back_to_shortcuts(erreur=error)
    models.update_shortcut(
        shortcut_id, values['name'], values['url'], values['icon'],
        values['color'], values['group_id'])
    return _back_to_shortcuts(ok='Raccourci modifié.')


@bp.route('/raccourcis/<int:shortcut_id>/supprimer', methods=['POST'])
@admin_required
def shortcut_delete(shortcut_id):
    existing = models.get_shortcut(shortcut_id)
    if existing is None:
        return _back_to_shortcuts(erreur='Raccourci introuvable.')
    if _shortcut_hidden(existing):
        return _back_to_shortcuts(erreur=PRONOTE_DISABLED_MESSAGE)
    models.delete_shortcut(shortcut_id)
    return _back_to_shortcuts(ok='Raccourci supprimé.')


@bp.route('/raccourcis/<int:shortcut_id>/deplacer', methods=['POST'])
@admin_required
def shortcut_move(shortcut_id):
    existing = models.get_shortcut(shortcut_id)
    if existing is not None and _shortcut_hidden(existing):
        return _back_to_shortcuts(erreur=PRONOTE_DISABLED_MESSAGE)
    direction = 'up' if request.form.get('direction') == 'up' else 'down'
    if not models.move_shortcut(shortcut_id, direction):
        return _back_to_shortcuts(erreur='Déplacement impossible.')
    return _back_to_shortcuts(ok='Ordre enregistré.')

