"""FabHome — Blueprint : API FabLab Suite hub (enregistrement, proxy, dashboard)."""

import json
import logging
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import unescape
from urllib.error import HTTPError
from urllib.request import Request

from flask import Blueprint, Response, jsonify, request

import models
from routes import APP_VERSION, favicon, outbound

bp = Blueprint('api_suite', __name__)
logger = logging.getLogger(__name__)

# Dépôt public utilisé pour comparer les versions installées aux releases.
GITHUB_REPOSITORY = (os.environ.get('FABSUITE_GITHUB_REPO')
                     or 'fablabloritz-coder/Fablab-Suite').strip().strip('/')
GITHUB_GUI_URL = ('https://raw.githubusercontent.com/'
                  f'{GITHUB_REPOSITORY}/main/run_fabsuite_ssh.ps1')
GITHUB_GUI_FILENAME = 'FabSuite-GUI-Update.cmd'
UPDATES_CACHE_SECONDS = 300

# Message rendu au navigateur quand un manifeste ne peut pas être relu. Le détail
# technique (exception, adresse, pile d'appels) reste dans le journal serveur.
SUITE_APP_UNREACHABLE_MESSAGE = (
    "Application injoignable : son manifeste n'a pas pu être relu.")

# Illustrations de launchpad : stockage local, formats sûrs, 2 Mo maximum.
SUITE_BG_MAX_BYTES = 2 * 1024 * 1024

APP_RELEASE_PREFIXES = {
    'fabhome': 'fabhome-v',
    'fabtrack': 'fabtrack-v',
    'pretgo': 'pretgo-v',
    'fabboard': 'fabboard-v',
    'fabinventory': 'fabinventory-v',
}

# Cache court : quand une app change d'icône, la nouvelle arrive vite.
FAVICON_CACHE_SECONDS = 300
FAVICON_FAILURE_SECONDS = 300
_favicon_cache = {}
_favicon_cache_lock = threading.Lock()

# Le cache ne porte que sur les dernières releases publiées : les versions
# installées sont relues à chaque appel (un manifeste peut avoir été rafraîchi).
_updates_cache = {'expires_at': 0.0, 'releases': None, 'checked_at': ''}
_updates_cache_lock = threading.Lock()


def _image_bytes_match_extension(data, ext):
    """Vérifie la signature réelle : l'extension seule ne prouve rien."""
    if ext == '.png':
        return data.startswith(b'\x89PNG\r\n\x1a\n')
    if ext in ('.jpg', '.jpeg'):
        return data.startswith(b'\xff\xd8\xff')
    if ext == '.webp':
        return (len(data) >= 12 and data[:4] == b'RIFF'
                and data[8:12] == b'WEBP')
    return False


def _suite_bg_dir():
    """Dossier d'upload, résolu à l'appel : FABHOME_DATA peut changer."""
    return os.path.join(
        os.environ.get('FABHOME_DATA', 'data'), 'uploads', 'suite-bg')


def delete_suite_background_file(background_url):
    """Supprime l'image uploadée d'une app, sans jamais sortir du dossier."""
    prefix = '/uploads/suite-bg/'
    if not (background_url or '').startswith(prefix):
        return
    name = background_url[len(prefix):]
    if not name or '/' in name or '..' in name or name.startswith('.'):
        return
    try:
        os.remove(os.path.join(_suite_bg_dir(), name))
    except OSError:
        pass


def _version_key(value):
    """Clé numérique pour comparer ``1.10.0`` et ``1.9.9`` sans packaging."""
    match = re.match(r'^\s*v?(\d+(?:\.\d+)*)', str(value or ''))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split('.'))


def _release_excerpt(body, limit=240):
    """Extrait texte court et nettoyé du corps Markdown/HTML d'une release."""
    text = str(body or '')
    text = re.sub(
        r'<(script|style)\b[^>]*>.*?</\1\s*>',
        ' ',
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r'<!--.*?-->', ' ', text, flags=re.DOTALL)
    text = unescape(text)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'!\[([^\]]*)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'^\s{0,3}#{1,6}\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*(?:[-*+]|\d+\.)\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*>\s?', '', text, flags=re.MULTILINE)
    text = re.sub(r'`{1,3}|~{2}|\*{1,3}|_{1,3}', '', text)
    text = ''.join(
        char for char in text
        if char in '\n\t' or ord(char) >= 32
    )
    text = ' '.join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit - 1].rstrip()
    if ' ' in cut:
        cut = cut.rsplit(' ', 1)[0].rstrip()
    return (cut or text[:limit - 1].rstrip()) + '…'


def _latest_releases_from_releases(releases):
    """Dernière release stable de chaque app, avec URL et extrait."""
    latest = {}
    for release in releases or []:
        if release.get('draft') or release.get('prerelease'):
            continue
        tag = str(release.get('tag_name') or '').strip()
        for app_id, prefix in APP_RELEASE_PREFIXES.items():
            if not tag.startswith(prefix):
                continue
            version = tag[len(prefix):].strip()
            if not version or not _version_key(version):
                continue
            current = latest.get(app_id)
            if current is None or _version_key(version) > _version_key(current['version']):
                latest[app_id] = {
                    'version': version,
                    'release_url': str(release.get('html_url') or '').strip(),
                    'release_excerpt': _release_excerpt(release.get('body')),
                }
    return latest


def _fetch_github_releases():
    """Liste des releases du dépôt, sans authentification (dépôt public)."""
    url = (f'https://api.github.com/repos/{GITHUB_REPOSITORY}/releases'
           '?per_page=100')
    req = Request(url, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'FabHome-update-check',
    })
    with outbound.open_checked(
            req, timeout=5, allow_private=False,
            allow_loopback=False) as response:
        data = outbound.read_limited(response, 2 * 1024 * 1024)
        return json.loads(data.decode('utf-8'))


def _github_latest_releases(refresh=False):
    """Dernières releases GitHub et heure réelle du dernier appel."""
    now = time.monotonic()
    with _updates_cache_lock:
        cached = _updates_cache['releases']
        if not refresh and cached is not None and now < _updates_cache['expires_at']:
            return cached, _updates_cache['checked_at']

    releases = _latest_releases_from_releases(_fetch_github_releases())
    checked_at = datetime.now(timezone.utc).isoformat()
    with _updates_cache_lock:
        _updates_cache['releases'] = releases
        _updates_cache['checked_at'] = checked_at
        _updates_cache['expires_at'] = time.monotonic() + UPDATES_CACHE_SECONDS
    return releases, checked_at


def _build_updates_payload(apps, latest_releases=None, checked_at='', error=None):
    """État de mise à jour de la suite et de chaque app enregistrée."""
    latest_releases = latest_releases or {}
    items = []
    updates = 0
    unknown = 0

    for app in apps:
        app_id = str(app.get('app_id') or '').strip().lower()
        installed = str(app.get('version') or '').strip()
        release = latest_releases.get(app_id) or {}
        latest = str(release.get('version') or '').strip()
        installed_key = _version_key(installed)
        latest_key = _version_key(latest)

        if error or not installed_key or not latest_key:
            status = 'unknown'
            label = 'Inconnu'
            unknown += 1
        elif latest_key > installed_key:
            status = 'update_available'
            label = f"Mise à jour v{latest}"
            updates += 1
        else:
            status = 'up_to_date'
            label = 'À jour'

        items.append({
            'id': app.get('id'),
            'app_id': app_id,
            'name': app.get('name') or app_id,
            'installed': installed,
            'latest': latest,
            'status': status,
            'label': label,
            'release_url': str(release.get('release_url') or '').strip(),
            'release_excerpt': str(release.get('release_excerpt') or '').strip(),
        })

    if error:
        suite_status = 'unknown'
        label = 'Vérification impossible'
    elif not items:
        suite_status = 'unknown'
        label = 'Aucune application enregistrée'
    elif updates:
        suite_status = 'update_available'
        label = (f'{updates} mise à jour disponible' if updates == 1
                 else f'{updates} mises à jour disponibles')
    elif unknown:
        suite_status = 'unknown'
        label = 'Vérification partielle'
    else:
        suite_status = 'up_to_date'
        label = 'Suite à jour'

    return {
        'status': suite_status,
        'label': label,
        'checked_at': checked_at or '',
        'error': error or '',
        'apps': items,
    }


def _reset_updates_cache():
    """Vide le cache (tests et diagnostic)."""
    with _updates_cache_lock:
        _updates_cache['releases'] = None
        _updates_cache['checked_at'] = ''
        _updates_cache['expires_at'] = 0.0


# Commande du GUI, telle que documentee dans le README (section « Installation
# recommandee »). Une seule source : le panneau « Installer l'application » et
# le script de telechargement du GUI affichent la meme commande.
_GUI_COMMAND_PREFIX = (
    'powershell -NoProfile -ExecutionPolicy Bypass -Command '
    f'"& ([scriptblock]::Create((Invoke-RestMethod \'{GITHUB_GUI_URL}\')))'
)
GUI_LAUNCHER_COMMAND = _GUI_COMMAND_PREFIX + '"'


def gui_launcher_command():
    """Commande PowerShell copiable dans un CMD, forcee sur la derniere version."""
    return _GUI_COMMAND_PREFIX + ' -Update"'


def _load_app_favicon(base_url):
    """Télécharge le premier favicon raster disponible d'une app."""
    if outbound.url_error(
            base_url, allow_private=True, allow_loopback=True):
        return None
    try:
        urls = favicon.favicon_urls(base_url)
    except Exception:
        return None
    for url in urls:
        try:
            image = favicon.fetch_image(url)
        except Exception:
            continue
        if image:
            return image
    return None


def _get_app_favicon(base_url):
    """Favicon d’une app, avec cache court pour ne pas ralentir le launchpad."""
    key = base_url.rstrip('/')
    now = time.monotonic()
    with _favicon_cache_lock:
        cached = _favicon_cache.get(key)
        if cached and now < cached['expires_at']:
            return cached['image']

    image = _load_app_favicon(key)
    ttl = FAVICON_CACHE_SECONDS if image else FAVICON_FAILURE_SECONDS
    with _favicon_cache_lock:
        _favicon_cache[key] = {
            'image': image,
            'expires_at': time.monotonic() + ttl,
        }
    return image


def _reset_favicon_cache():
    """Vide le cache des favicons (tests et diagnostic)."""
    with _favicon_cache_lock:
        _favicon_cache.clear()


def _fetch_manifest(base_url):
    """Récupère le manifest FabSuite d'une app distante."""
    error = outbound.url_error(
        base_url, allow_private=True, allow_loopback=True)
    if error:
        raise ValueError(error)
    parsed = outbound.normalize_http_url(base_url)
    url = parsed.geturl().rstrip('/') + '/api/fabsuite/manifest'
    req = Request(url, headers={'Accept': 'application/json'})
    with outbound.open_checked(
            req, timeout=5, allow_private=True,
            allow_loopback=True) as resp:
        data = outbound.read_limited(resp, 256 * 1024)
    return json.loads(data.decode('utf-8'))


def _check_health(base_url):
    """Vérifie le health check d'une app suite."""
    error = outbound.url_error(
        base_url, allow_private=True, allow_loopback=True)
    if error:
        raise ValueError(error)
    parsed = outbound.normalize_http_url(base_url)
    url = parsed.geturl().rstrip('/') + '/api/fabsuite/health'
    req = Request(url, headers={'Accept': 'application/json'})
    with outbound.open_checked(
            req, timeout=3, allow_private=True,
            allow_loopback=True) as resp:
        data = outbound.read_limited(resp, 64 * 1024)
    return json.loads(data.decode('utf-8')).get('status') == 'ok'


def _fetch_widget_data(base_url, endpoint):
    """Récupère les données d'un widget depuis une app suite."""
    error = outbound.url_error(
        base_url, allow_private=True, allow_loopback=True)
    if error:
        raise ValueError(error)
    parsed = outbound.normalize_http_url(base_url)
    url = parsed.geturl().rstrip('/') + endpoint
    req = Request(url, headers={'Accept': 'application/json'})
    with outbound.open_checked(
            req, timeout=5, allow_private=True,
            allow_loopback=True) as resp:
        data = outbound.read_limited(resp, 1024 * 1024)
    return json.loads(data.decode('utf-8'))


def _extract_notifications(payload):
    """Normalise le format des notifications retournées par les apps."""
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get('notifications'), list):
        return payload.get('notifications')
    if isinstance(payload.get('items'), list):
        return payload.get('items')
    if isinstance(payload.get('data'), list):
        return payload.get('data')
    return []


def _browser_safe_url(base_url):
    """URL utilisable dans un navigateur local (Windows/Linux/Mac)."""
    return (base_url or '').replace('host.docker.internal', 'localhost')


def _parallel_fetch(func, items, workers=4):
    """Applique ``func`` a chaque element, en parallele, dans l'ordre recu.

    Une app lente ne doit pas retarder les autres : sans cela, N apps
    injoignables cumulent N fois le delai d'attente.
    """
    items = list(items)
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        return list(pool.map(func, items))


def _check_health_endpoint(base_url, endpoint):
    """Teste un endpoint health JSON et retourne (ok, payload)."""
    error = outbound.url_error(
        base_url, allow_private=True, allow_loopback=True)
    if error:
        raise ValueError(error)
    parsed = outbound.normalize_http_url(base_url)
    url = parsed.geturl().rstrip('/') + endpoint
    req = Request(url, headers={'Accept': 'application/json'})
    try:
        with outbound.open_checked(
                req, timeout=4, allow_private=True,
                allow_loopback=True) as resp:
            data = outbound.read_limited(resp, 64 * 1024)
    except HTTPError as exc:
        # FabInventory est admin-only : son API de sante repond 401, ce qui
        # prouve que l'application repond. Une 5xx reste une vraie panne.
        if exc.code == 401:
            return True, {'status': 'protected'}
        raise
    payload = json.loads(data.decode('utf-8'))
    status = str(payload.get('status', '')).lower()
    ok = status in ('ok', 'healthy', 'up')
    return ok, payload


@bp.route('/api/suite/apps')
def api_suite_list():
    """Liste toutes les apps FabLab Suite enregistrées."""
    return jsonify(models.get_suite_apps())


@bp.route('/api/suite/updates')
def api_suite_updates():
    """Compare FabHome et les apps installées aux dernières releases GitHub."""
    suite_apps = models.get_suite_apps()
    fabhome = next(
        (app for app in suite_apps
         if (app.get('app_id') or '').strip() == models.LAUNCHPAD_SELF_APP_ID),
        {},
    )
    apps = [
        app for app in suite_apps
        if app.get('enabled')
        and (app.get('app_id') or '').strip() != models.LAUNCHPAD_SELF_APP_ID
    ]
    rank = {app_id: index for index, app_id in enumerate(models.LAUNCHPAD_APP_ORDER)}
    apps.sort(key=lambda app: (
        rank.get((app.get('app_id') or '').strip(), len(rank)),
        (app.get('name') or '').lower(),
    ))

    refresh = request.args.get('refresh') == '1'
    error = None
    releases = {}
    checked_at = ''
    try:
        releases, checked_at = _github_latest_releases(refresh=refresh)
    except Exception as exc:
        logger.warning("Vérification des mises à jour GitHub impossible: %s", exc)
        error = 'GitHub est momentanément inaccessible.'

    # FabHome n'a pas de carte launchpad : cette entrée n'alimente que le
    # statut de la suite et la liste des releases disponibles.
    self_update = {
        'id': fabhome.get('id'),
        'app_id': models.LAUNCHPAD_SELF_APP_ID,
        'name': fabhome.get('name') or 'FabHome',
        'version': APP_VERSION,
    }
    payload = _build_updates_payload(
        apps + [self_update], releases, checked_at=checked_at, error=error)
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store'
    return response


@bp.route('/api/suite/apps/<int:app_id>/favicon')
def api_suite_app_favicon(app_id):
    """Sert le favicon d’une app de la suite, sans mélange HTTP/HTTPS."""
    app = models.get_suite_app(app_id)
    if not app or not app.get('enabled') or not app.get('url'):
        return Response(status=404, headers={'Cache-Control': 'private, max-age=60'})
    image = _get_app_favicon(app['url'])
    if not image:
        return Response(status=404, headers={'Cache-Control': 'private, max-age=300'})
    data, content_type = image
    response = Response(data, content_type=content_type)
    response.headers['Cache-Control'] = 'private, max-age=300'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def store_suite_background(upload):
    """Valide une image d'illustration et l'enregistre ; retourne (url, erreur)."""
    if not upload or not upload.filename:
        return '', 'Fichier manquant'
    ext = os.path.splitext(upload.filename)[1].lower()
    # L'extension du nom de fichier ne sert qu'à choisir une constante : le
    # nom final ne contient aucune donnée fournie par le client.
    if ext == '.png':
        suffix = '.png'
    elif ext in ('.jpg', '.jpeg'):
        suffix = '.jpg'
    elif ext == '.webp':
        suffix = '.webp'
    else:
        return '', 'Format non supporté (PNG, JPEG ou WebP)'
    data = upload.read(SUITE_BG_MAX_BYTES + 1)
    if len(data) > SUITE_BG_MAX_BYTES:
        return '', 'Image trop volumineuse (max 2 Mo)'
    if not data or not _image_bytes_match_extension(data, ext):
        return '', 'Fichier image invalide'
    name = 'launchpad-' + uuid.uuid4().hex + suffix
    bg_dir = _suite_bg_dir()
    os.makedirs(bg_dir, exist_ok=True)
    with open(os.path.join(bg_dir, name), 'wb') as handle:
        handle.write(data)
    return '/uploads/suite-bg/' + name, ''


@bp.route('/api/suite/apps/<int:app_id>/background', methods=['POST'])
def api_suite_app_background_upload(app_id):
    """Enregistre l'illustration de fond d'une app (admin)."""
    app = models.get_suite_app(app_id)
    if not app:
        return jsonify(error='App non trouvée'), 404
    url, error = store_suite_background(request.files.get('file'))
    if error:
        status = 413 if 'volumineuse' in error else 400
        return jsonify(error=error), status

    delete_suite_background_file(app.get('background_url'))
    opacity = models.clamp_suite_background_opacity(
        request.form.get('opacity', app.get('background_opacity')))
    models.update_suite_app_background(
        app_id, background_url=url, opacity=opacity)
    return jsonify(ok=True,
                   background_url=url,
                   background_custom=True,
                   background_opacity=opacity), 201


@bp.route('/api/suite/apps/<int:app_id>/background', methods=['PUT'])
def api_suite_app_background_opacity(app_id):
    """Règle l'opacité de l'illustration d'une app (admin)."""
    if not models.get_suite_app(app_id):
        return jsonify(error='App non trouvée'), 404
    data = request.get_json(silent=True) or {}
    if 'opacity' not in data:
        return jsonify(error='Opacité requise'), 400
    try:
        float(data['opacity'])
    except (TypeError, ValueError):
        return jsonify(error='Opacité invalide'), 400
    opacity = models.clamp_suite_background_opacity(data['opacity'])
    models.update_suite_app_background(app_id, opacity=opacity)
    return jsonify(ok=True, background_opacity=opacity)


@bp.route('/api/suite/apps/<int:app_id>/background', methods=['DELETE'])
def api_suite_app_background_delete(app_id):
    """Retire l'illustration personnalisée et rétablit le visuel par défaut."""
    app = models.get_suite_app(app_id)
    if not app:
        return jsonify(error='App non trouvée'), 404
    delete_suite_background_file(app.get('background_url'))
    models.update_suite_app_background(app_id, background_url='')
    app_id_str = (app.get('app_id') or '').strip()
    return jsonify(
        ok=True,
        background_url=models.SUITE_DEFAULT_BACKGROUNDS.get(
            app_id_str, models.SUITE_FALLBACK_BACKGROUND),
        background_custom=False,
        background_opacity=models.clamp_suite_background_opacity(
            app.get('background_opacity')))


@bp.route('/api/suite/updates/gui')
def api_suite_gui_download():
    """Télécharge le lanceur Windows du GUI, forcé sur la dernière version."""
    script = (
        '@echo off\r\n'
        'title FabSuite - GUI (derniere version)\r\n'
        f'{gui_launcher_command()}\r\n'
        'if errorlevel 1 pause\r\n'
    )
    response = Response(script, content_type='application/octet-stream')
    response.headers['Content-Disposition'] = (
        f'attachment; filename="{GITHUB_GUI_FILENAME}"'
    )
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@bp.route('/api/suite/apps', methods=['POST'])
def api_suite_register():
    """Enregistre une app par son URL (fetch le manifest)."""
    data = request.get_json() or {}
    url = (data.get('url') or '').strip()
    if not url:
        return jsonify(error='URL requise'), 400
    parsed = outbound.normalize_http_url(url)
    if not parsed:
        return jsonify(error='URL HTTP(S) invalide'), 400
    url = parsed.geturl()
    error = outbound.url_error(
        url, allow_private=True, allow_loopback=False)
    if error:
        return jsonify(error=error), 400
    try:
        manifest = _fetch_manifest(url)
    except Exception:
        logger.warning('Manifeste de %s illisible', url, exc_info=True)
        return jsonify(error=SUITE_APP_UNREACHABLE_MESSAGE), 400
    if not manifest.get('app'):
        return jsonify(error='Manifest invalide (champ "app" manquant)'), 400
    aid = models.create_suite_app(url, manifest)
    return jsonify(ok=True, id=aid, app=manifest), 201


@bp.route('/api/suite/apps/<int:app_id>', methods=['DELETE'])
def api_suite_delete(app_id):
    """Supprime une app de la suite et son illustration personnalisée."""
    app = models.get_suite_app(app_id)
    if app:
        delete_suite_background_file(app.get('background_url'))
    models.delete_suite_app(app_id)
    return jsonify(ok=True)


@bp.route('/api/suite/apps/refresh', methods=['POST'])
def api_suite_refresh_all():
    """Rafraîchit les manifests des apps, hors FabHome et sans blocage."""
    apps = [
        app for app in models.get_suite_apps()
        if app.get('enabled')
        and (app.get('app_id') or '').strip() != models.LAUNCHPAD_SELF_APP_ID
        and (app.get('url') or '').strip()
    ]

    def refresh(app):
        try:
            return app, _fetch_manifest(app['url']), None
        except Exception:
            logger.warning(
                'Manifeste de %s (%s) illisible',
                app.get('name') or app.get('app_id'), app.get('url'),
                exc_info=True)
            return app, None, SUITE_APP_UNREACHABLE_MESSAGE

    results = []
    if apps:
        # Les apps sont interrogées en parallèle : une app lente ne doit pas
        # retarder les autres ni bloquer la vérification des versions.
        with ThreadPoolExecutor(max_workers=min(4, len(apps))) as pool:
            for app, manifest, error in pool.map(refresh, apps):
                if error is None:
                    models.update_suite_app_manifest(app['id'], manifest)
                    results.append(
                        {'id': app['id'], 'app': app['app_id'], 'status': 'ok'})
                else:
                    models.update_suite_app_status(
                        app['id'], 'unreachable', error)
                    results.append({
                        'id': app['id'],
                        'app': app['app_id'],
                        'status': 'error',
                        'error': error,
                    })
    return jsonify(results)


@bp.route('/api/suite/apps/<int:app_id>/widget/<widget_id>')
def api_suite_widget_data(app_id, widget_id):
    """Proxy vers un widget d'une app suite."""
    a = models.get_suite_app(app_id)
    if not a:
        return jsonify(error='App non trouvée'), 404
    endpoint = None
    for w in a.get('widgets_json', []):
        if w.get('id') == widget_id:
            endpoint = w.get('endpoint')
            break
    if not endpoint:
        return jsonify(error='Widget non trouvé'), 404
    try:
        data = _fetch_widget_data(a['url'], endpoint)
        return jsonify(data)
    except Exception:
        logger.warning(
            'Widget %s de l\'app %s indisponible', widget_id, app_id,
            exc_info=True)
        return jsonify(error='Données indisponibles'), 502


@bp.route('/api/suite/notifications')
def api_suite_notifications():
    """Agrège les notifications de toutes les apps suite, interrogées en parallèle."""
    apps = [app for app in models.get_suite_apps() if app['enabled']]

    def fetch(a):
        endpoint = a.get('notifications_endpoint') or '/api/fabsuite/notifications'
        try:
            notifs = _extract_notifications(_fetch_widget_data(a['url'], endpoint))
            notifs.sort(key=lambda n: n.get('created_at', ''), reverse=True)
            return a, notifs, None
        except Exception as exc:
            return a, [], exc

    all_notifs = []
    for a, app_notifs, error in _parallel_fetch(fetch, apps):
        if error is not None:
            logger.warning("Notifications indisponibles pour %s (%s): %s",
                           a.get('name'), a.get('url'), error)
            continue
        # Évite qu'une app très bavarde masque les autres dans la topbar.
        for n in app_notifs[:25]:
            n['source_app'] = a['app_id']
            n['source_name'] = a['name']
            n['source_color'] = a['color']
            all_notifs.append(n)
    all_notifs.sort(key=lambda n: n.get('created_at', ''), reverse=True)
    return jsonify({"notifications": all_notifs})


@bp.route('/api/suite/dashboard')
def api_suite_dashboard():
    """Données complètes du dashboard suite : apps + widgets, en parallèle."""
    apps = [app for app in models.get_suite_apps() if app['enabled']]
    tasks = [(a, w) for a in apps for w in a.get('widgets_json', [])[:2]]

    def fetch(task):
        a, w = task
        meta = {'id': w['id'], 'label': w['label'], 'type': w['type']}
        try:
            wdata = _fetch_widget_data(a['url'], w['endpoint'])
            wdata['_meta'] = meta
            return wdata
        except Exception:
            return {'_meta': meta, 'error': True}

    payloads = iter(_parallel_fetch(fetch, tasks))
    dashboard = []
    for a in apps:
        app_data = {
            'id': a['id'],
            'app_id': a['app_id'],
            'name': a['name'],
            'version': a['version'],
            'icon': a['icon'],
            'color': a['color'],
            'url': a['url'],
            'status': a['status'],
            'description': a['description'],
            'last_seen': a['last_seen'],
            'widgets': []
        }
        for _w in a.get('widgets_json', [])[:2]:
            app_data['widgets'].append(next(payloads))
        dashboard.append(app_data)
    return jsonify(dashboard)


@bp.route('/api/suite/test-url', methods=['POST'])
def api_suite_test_url():
    """Teste l'accessibilité d'une URL d'app FabLab Suite côté backend (anti-CORS)."""
    data = request.get_json(silent=True) or {}
    url = (data.get('url') or '').strip()
    if not url:
        return jsonify(error='URL requise'), 400
    parsed = outbound.normalize_http_url(url)
    if not parsed:
        return jsonify(ok=False, status='error', url=url,
                       error='URL HTTP(S) invalide'), 400
    url = parsed.geturl()
    error = outbound.url_error(
        url, allow_private=True, allow_loopback=False)
    if error:
        return jsonify(ok=False, status='error', url=url, error=error), 400

    checks = [
        ('/api/fabsuite/health', 'fabsuite'),
        ('/api/health', 'generic'),
    ]
    last_error = None

    for endpoint, mode in checks:
        try:
            ok, payload = _check_health_endpoint(url, endpoint)
            if ok:
                return jsonify({
                    'ok': True,
                    'status': 'ok',
                    'url': url,
                    'browser_url': _browser_safe_url(url),
                    'endpoint': endpoint,
                    'mode': mode,
                    'payload': payload,
                })
            last_error = f'Statut non OK via {endpoint}'
        except Exception:
            logger.warning(
                'Test URL %s via %s impossible', url, endpoint,
                exc_info=True)
            last_error = SUITE_APP_UNREACHABLE_MESSAGE

    return jsonify({
        'ok': False,
        'status': 'error',
        'url': url,
        'browser_url': _browser_safe_url(url),
        'error': last_error or 'Application injoignable',
    }), 502
