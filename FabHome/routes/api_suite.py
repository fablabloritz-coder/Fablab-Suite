"""FabHome — Blueprint : API FabLab Suite hub (enregistrement, proxy, dashboard)."""

import json
import logging
import os
import re
import ssl
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urljoin
from urllib.request import urlopen, Request

from flask import Blueprint, Response, jsonify, request

import models

bp = Blueprint('api_suite', __name__)
logger = logging.getLogger(__name__)

# Dépôt public utilisé pour comparer les versions installées aux releases.
GITHUB_REPOSITORY = (os.environ.get('FABSUITE_GITHUB_REPO')
                     or 'fablabloritz-coder/Fablab-Suite').strip().strip('/')
GITHUB_GUI_URL = ('https://raw.githubusercontent.com/'
                  f'{GITHUB_REPOSITORY}/main/run_fabsuite_ssh.ps1')
GITHUB_GUI_FILENAME = 'FabSuite-GUI-Update.cmd'
UPDATES_CACHE_SECONDS = 300

APP_RELEASE_PREFIXES = {
    'fabtrack': 'fabtrack-v',
    'pretgo': 'pretgo-v',
    'fabboard': 'fabboard-v',
    'fabinventory': 'fabinventory-v',
}

FAVICON_CACHE_SECONDS = 3600
FAVICON_FAILURE_SECONDS = 300
FAVICON_MAX_BYTES = 512 * 1024
FAVICON_CONTENT_TYPES = {
    'image/png',
    'image/jpeg',
    'image/gif',
    'image/webp',
    'image/x-icon',
    'image/vnd.microsoft.icon',
}
_favicon_cache = {}
_favicon_cache_lock = threading.Lock()

# Le cache ne porte que sur les dernières versions publiées : les versions
# installées sont relues à chaque appel (un manifeste peut avoir été rafraîchi).
_updates_cache = {'expires_at': 0.0, 'versions': None, 'checked_at': ''}
_updates_cache_lock = threading.Lock()


def _version_key(value):
    """Clé numérique pour comparer ``1.10.0`` et ``1.9.9`` sans packaging."""
    match = re.match(r'^\s*v?(\d+(?:\.\d+)*)', str(value or ''))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split('.'))


def _latest_versions_from_releases(releases):
    """Version stable la plus récente de chaque app dans les releases GitHub."""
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
            if current is None or _version_key(version) > _version_key(current):
                latest[app_id] = version
    return latest


def _fetch_github_releases():
    """Liste des releases du dépôt, sans authentification (dépôt public)."""
    url = (f'https://api.github.com/repos/{GITHUB_REPOSITORY}/releases'
           '?per_page=100')
    req = Request(url, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'FabHome-update-check',
    })
    with urlopen(req, timeout=8) as response:
        return json.loads(response.read().decode('utf-8'))


def _github_latest_versions(refresh=False):
    """Dernières versions GitHub et heure réelle du dernier appel."""
    now = time.monotonic()
    with _updates_cache_lock:
        cached = _updates_cache['versions']
        if not refresh and cached is not None and now < _updates_cache['expires_at']:
            return cached, _updates_cache['checked_at']

    versions = _latest_versions_from_releases(_fetch_github_releases())
    checked_at = datetime.now(timezone.utc).isoformat()
    with _updates_cache_lock:
        _updates_cache['versions'] = versions
        _updates_cache['checked_at'] = checked_at
        _updates_cache['expires_at'] = time.monotonic() + UPDATES_CACHE_SECONDS
    return versions, checked_at


def _build_updates_payload(apps, latest_versions=None, checked_at='', error=None):
    """État de mise à jour de la suite et de chaque app enregistrée."""
    latest_versions = latest_versions or {}
    items = []
    updates = 0
    unknown = 0

    for app in apps:
        app_id = str(app.get('app_id') or '').strip().lower()
        installed = str(app.get('version') or '').strip()
        latest = str(latest_versions.get(app_id) or '').strip()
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
            'installed': installed,
            'latest': latest,
            'status': status,
            'label': label,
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
        _updates_cache['versions'] = None
        _updates_cache['checked_at'] = ''
        _updates_cache['expires_at'] = 0.0


def gui_launcher_command():
    """Commande PowerShell copiable dans un CMD."""
    return (
        'powershell -NoProfile -ExecutionPolicy Bypass -Command '
        f'"& ([scriptblock]::Create((Invoke-RestMethod \'{GITHUB_GUI_URL}\'))) -Update"'
    )


def _favicon_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _favicon_candidates(base_url, ctx):
    """URLs d’icônes déclarées dans la page d’accueil de l’app."""
    base = base_url.rstrip('/')
    request = Request(base + '/', headers={'User-Agent': 'FabHome-favicon'})
    with urlopen(request, timeout=3, context=ctx) as response:
        page = response.read(256 * 1024).decode('utf-8', errors='ignore')

    candidates = []
    for tag in re.findall(r'<link\s+[^>]*?>', page, re.IGNORECASE | re.DOTALL):
        rel_match = re.search(r'rel=["\']([^"\']*)["\']', tag, re.IGNORECASE)
        href_match = re.search(r'href=["\']([^"\']*)["\']', tag, re.IGNORECASE)
        if not rel_match or not href_match:
            continue
        rel = rel_match.group(1).lower()
        href = href_match.group(1).strip()
        if ('icon' not in rel and 'apple-touch' not in rel) or not href:
            continue
        if href.startswith('data:'):
            continue
        size = 0
        sizes_match = re.search(r'sizes=["\'](\d+)x\d+["\']', tag, re.IGNORECASE)
        if sizes_match:
            size = int(sizes_match.group(1))
        elif 'apple-touch' in rel:
            size = 180
        candidates.append((size, urljoin(base + '/', href)))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [url for _, url in candidates]


def _favicon_image(url, ctx):
    request = Request(url, headers={'User-Agent': 'FabHome-favicon'})
    with urlopen(request, timeout=3, context=ctx) as response:
        data = response.read(FAVICON_MAX_BYTES + 1)
        if not data or len(data) > FAVICON_MAX_BYTES:
            return None
        content_type = (response.headers.get('Content-Type') or '')
        content_type = content_type.split(';', 1)[0].strip().lower()
        if content_type not in FAVICON_CONTENT_TYPES:
            return None
        return data, content_type


def _load_app_favicon(base_url):
    """Télécharge le favicon configuré par une app, ou None."""
    base = base_url.rstrip('/')
    ctx = _favicon_context()
    urls = []
    try:
        urls.extend(_favicon_candidates(base, ctx))
    except Exception:
        pass
    urls.extend((base + '/favicon.ico', base + '/apple-touch-icon.png'))
    for url in dict.fromkeys(urls):
        try:
            image = _favicon_image(url, ctx)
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
    url = base_url.rstrip('/') + '/api/fabsuite/manifest'
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = Request(url, headers={'Accept': 'application/json'})
    resp = urlopen(req, timeout=5, context=ctx)
    return json.loads(resp.read().decode('utf-8'))


def _check_health(base_url):
    """Vérifie le health check d'une app suite."""
    url = base_url.rstrip('/') + '/api/fabsuite/health'
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = Request(url, headers={'Accept': 'application/json'})
    resp = urlopen(req, timeout=3, context=ctx)
    data = json.loads(resp.read().decode('utf-8'))
    return data.get('status') == 'ok'


def _fetch_widget_data(base_url, endpoint):
    """Récupère les données d'un widget depuis une app suite."""
    url = base_url.rstrip('/') + endpoint
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = Request(url, headers={'Accept': 'application/json'})
    resp = urlopen(req, timeout=5, context=ctx)
    return json.loads(resp.read().decode('utf-8'))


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


def _check_health_endpoint(base_url, endpoint):
    """Teste un endpoint health JSON et retourne (ok, payload)."""
    url = base_url.rstrip('/') + endpoint
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = Request(url, headers={'Accept': 'application/json'})
    resp = urlopen(req, timeout=4, context=ctx)
    payload = json.loads(resp.read().decode('utf-8'))
    status = str(payload.get('status', '')).lower()
    ok = status in ('ok', 'healthy', 'up')
    return ok, payload


@bp.route('/api/suite/apps')
def api_suite_list():
    """Liste toutes les apps FabLab Suite enregistrées."""
    return jsonify(models.get_suite_apps())


@bp.route('/api/suite/updates')
def api_suite_updates():
    """Compare les apps installées aux dernières releases GitHub."""
    apps = [
        app for app in models.get_suite_apps()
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
    versions = {}
    checked_at = ''
    try:
        versions, checked_at = _github_latest_versions(refresh=refresh)
    except Exception as exc:
        logger.warning("Vérification des mises à jour GitHub impossible: %s", exc)
        error = 'GitHub est momentanément inaccessible.'

    payload = _build_updates_payload(
        apps, versions, checked_at=checked_at, error=error)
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
    response.headers['Cache-Control'] = 'private, max-age=3600'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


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
    if not url.startswith('http'):
        url = 'http://' + url
    try:
        manifest = _fetch_manifest(url)
    except Exception as e:
        return jsonify(error=f'Impossible de contacter {url} : {e}'), 400
    if not manifest.get('app'):
        return jsonify(error='Manifest invalide (champ "app" manquant)'), 400
    aid = models.create_suite_app(url, manifest)
    return jsonify(ok=True, id=aid, app=manifest), 201


@bp.route('/api/suite/apps/<int:app_id>', methods=['DELETE'])
def api_suite_delete(app_id):
    """Supprime une app de la suite."""
    models.delete_suite_app(app_id)
    return jsonify(ok=True)


@bp.route('/api/suite/apps/refresh', methods=['POST'])
def api_suite_refresh_all():
    """Rafraîchit les manifests de toutes les apps."""
    apps = models.get_suite_apps()
    results = []
    for a in apps:
        if not a['enabled']:
            continue
        try:
            manifest = _fetch_manifest(a['url'])
            models.update_suite_app_manifest(a['id'], manifest)
            results.append({'id': a['id'], 'app': a['app_id'], 'status': 'ok'})
        except Exception as e:
            models.update_suite_app_status(a['id'], 'unreachable', str(e))
            results.append({'id': a['id'], 'app': a['app_id'], 'status': 'error', 'error': str(e)})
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
    except Exception as e:
        return jsonify(error=str(e)), 502


@bp.route('/api/suite/notifications')
def api_suite_notifications():
    """Agrège les notifications de toutes les apps suite."""
    apps = models.get_suite_apps()
    all_notifs = []
    for a in apps:
        if not a['enabled']:
            continue
        endpoint = a.get('notifications_endpoint') or '/api/fabsuite/notifications'
        try:
            data = _fetch_widget_data(a['url'], endpoint)
            app_notifs = _extract_notifications(data)
            app_notifs.sort(key=lambda n: n.get('created_at', ''), reverse=True)
            # Évite qu'une app très bavarde masque les autres dans la topbar.
            for n in app_notifs[:25]:
                n['source_app'] = a['app_id']
                n['source_name'] = a['name']
                n['source_color'] = a['color']
                all_notifs.append(n)
        except Exception as exc:
            logger.warning("Notifications indisponibles pour %s (%s): %s", a.get('name'), a.get('url'), exc)
    all_notifs.sort(key=lambda n: n.get('created_at', ''), reverse=True)
    return jsonify({"notifications": all_notifs})


@bp.route('/api/suite/dashboard')
def api_suite_dashboard():
    """Données complètes du dashboard suite : apps + widgets + notifications."""
    apps = models.get_suite_apps()
    dashboard = []
    for a in apps:
        if not a['enabled']:
            continue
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
        for w in a.get('widgets_json', [])[:2]:
            try:
                wdata = _fetch_widget_data(a['url'], w['endpoint'])
                wdata['_meta'] = {'id': w['id'], 'label': w['label'], 'type': w['type']}
                app_data['widgets'].append(wdata)
            except Exception:
                app_data['widgets'].append({
                    '_meta': {'id': w['id'], 'label': w['label'], 'type': w['type']},
                    'error': True
                })
        dashboard.append(app_data)
    return jsonify(dashboard)


@bp.route('/api/suite/test-url', methods=['POST'])
def api_suite_test_url():
    """Teste l'accessibilité d'une URL d'app FabLab Suite côté backend (anti-CORS)."""
    data = request.get_json(silent=True) or {}
    url = (data.get('url') or '').strip()
    if not url:
        return jsonify(error='URL requise'), 400
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url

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
        except Exception as exc:
            last_error = str(exc)

    return jsonify({
        'ok': False,
        'status': 'error',
        'url': url,
        'browser_url': _browser_safe_url(url),
        'error': last_error or 'FabBoard non accessible',
    }), 502
