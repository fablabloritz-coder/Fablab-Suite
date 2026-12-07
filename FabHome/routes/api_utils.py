"""FabHome — Blueprint : API utilitaires (calendrier, favicon, health, status, météo)."""

import json
import logging
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse
from urllib.request import urlopen, Request

from flask import Blueprint, jsonify, request, session

import models
from routes import favicon, get_current_profile_id, outbound

try:
    import caldav
    CALDAV_AVAILABLE = True
except ImportError:
    CALDAV_AVAILABLE = False

bp = Blueprint('api_utils', __name__)
logger = logging.getLogger(__name__)

_cache = {}


# Calendar events (Nextcloud CalDAV)
@bp.route('/api/calendar/events')
def api_calendar_events():
    """Récupère les événements du calendrier via CalDAV (public ou authentifié)."""
    if not CALDAV_AVAILABLE:
        return jsonify(error="caldav non installé"), 503

    profile_id = get_current_profile_id()
    settings = models.get_settings(profile_id)
    caldav_url = (settings.get('caldav_url', '') or '').strip()
    caldav_username = (settings.get('caldav_username', '') or '').strip()
    caldav_password = (settings.get('caldav_password', '') or '').strip()

    if not caldav_url:
        return jsonify(events=[], message="URL CalDAV non configurée")

    try:
        start = datetime.now()
        end = start + timedelta(days=7)
        all_events = []

        is_public = 'public-calendars' in caldav_url or caldav_url.endswith('?export')

        if is_public:
            import requests as req
            resp = req.get(caldav_url, timeout=10)
            resp.raise_for_status()

            from icalendar import Calendar as iCalendar
            cal = iCalendar.from_ical(resp.text)

            for component in cal.walk():
                if component.name != 'VEVENT':
                    continue
                try:
                    summary = str(component.get('summary', 'Sans titre'))
                    dtstart = component.get('dtstart')
                    location = component.get('location', '')

                    if dtstart:
                        start_dt = dtstart.dt
                        if hasattr(start_dt, 'date'):
                            check_date = start_dt.date()
                        else:
                            check_date = start_dt
                        if check_date < start.date() or check_date > end.date():
                            continue
                        if isinstance(start_dt, datetime):
                            start_str = start_dt.strftime('%d/%m %H:%M')
                        else:
                            start_str = start_dt.strftime('%d/%m')
                    else:
                        start_str = ''

                    all_events.append({
                        'title': summary,
                        'start': start_str,
                        'location': str(location) if location else ''
                    })
                except Exception as e:
                    logging.warning(f"Erreur parsing événement public: {e}")
                    continue
        else:
            if not caldav_username or not caldav_password:
                return jsonify(events=[], message="Identifiants CalDAV manquants pour ce type d'URL")

            client = caldav.DAVClient(
                url=caldav_url,
                username=caldav_username,
                password=caldav_password
            )
            principal = client.principal()
            calendars = principal.calendars()

            if not calendars:
                return jsonify(events=[], message="Aucun calendrier trouvé")

            for calendar in calendars:
                try:
                    events = calendar.date_search(start=start, end=end)
                    for event in events:
                        try:
                            vevent = event.icalendar_component
                            summary = str(vevent.get('summary', 'Sans titre'))
                            dtstart = vevent.get('dtstart')
                            location = vevent.get('location', '')

                            if dtstart:
                                start_dt = dtstart.dt
                                if isinstance(start_dt, datetime):
                                    start_str = start_dt.strftime('%d/%m %H:%M')
                                else:
                                    start_str = start_dt.strftime('%d/%m')
                            else:
                                start_str = ''

                            all_events.append({
                                'title': summary,
                                'start': start_str,
                                'location': str(location) if location else ''
                            })
                        except Exception as e:
                            logging.warning(f"Erreur parsing événement: {e}")
                            continue
                except Exception as e:
                    logging.warning(f"Erreur récupération calendrier: {e}")
                    continue

        all_events.sort(key=lambda x: x['start'])
        return jsonify(events=all_events[:10])

    except Exception as e:
        logging.error(f"Erreur CalDAV: {e}")
        return jsonify(error='Erreur interne'), 500


# Proxy favicon
@bp.route('/api/favicon')
def api_favicon():
    url = request.args.get('url', '').strip()
    if not url:
        return jsonify(error='URL manquante'), 400

    parsed = favicon.normalize_url(url)
    if not parsed:
        return jsonify(error='Domaine invalide'), 400
    error = outbound.url_error(url, allow_private=True, allow_loopback=False)
    if error:
        return jsonify(error=error), 400

    try:
        declared = favicon.favicon_urls(
            url, include_fallbacks=False, timeout=5)
    except Exception:
        declared = []
    if declared:
        return jsonify(icon=declared[0])

    # Les fallbacks standards sont testés avant le service Google.
    base = f'{parsed.scheme}://{parsed.netloc}'
    for path in favicon.STANDARD_PATHS:
        candidate = base + path
        try:
            req = Request(candidate, headers={'User-Agent': favicon.USER_AGENT})
            with outbound.open_checked(
                    req, timeout=3, allow_private=True,
                    allow_loopback=False) as response:
                if response.getcode() != 200 or not favicon.is_http_url(response.geturl()):
                    continue
                content_type = response.headers.get('Content-Type', '').lower()
                if path == '/favicon.ico' and not (
                    'image' in content_type
                    or 'octet' in content_type
                    or not content_type
                ):
                    continue
                return jsonify(icon=candidate)
        except Exception:
            continue

    return jsonify(icon=f'https://www.google.com/s2/favicons?domain={parsed.hostname}&sz=64')


# Santé serveur
@bp.route('/api/health')
def api_health():
    try:
        import psutil
        return jsonify(
            cpu=psutil.cpu_percent(interval=0.5),
            ram=psutil.virtual_memory().percent,
            disk=psutil.disk_usage('/').percent
        )
    except ImportError:
        return jsonify(error='psutil non installé'), 501


@bp.route('/api/status')
def api_status():
    groups = models.get_groups()
    results = {}
    now = time.time()
    for g in groups:
        for lnk in g['links']:
            if lnk['check_status']:
                ck = f"status:{lnk['id']}"
                cached = _cache.get(ck)
                if cached and now - cached['ts'] < 120:
                    results[lnk['id']] = cached['val']
                else:
                    val = _ping(lnk['url'])
                    _cache[ck] = {'val': val, 'ts': now}
                    results[lnk['id']] = val
    return jsonify(results)


def _ping(url):
    """Vérifie si une URL est accessible. Retourne 'up', 'down' ou 'unknown'."""
    ctx = outbound.ssl_context()
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https'):
            return 'unknown'

        try:
            req = Request(url, method='HEAD')
            req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) FabHome/1.0')
            req.add_header('Accept', '*/*')
            response = urlopen(req, timeout=8, context=ctx)
            if 200 <= response.getcode() < 400:
                return 'up'
        except Exception:
            pass

        try:
            req = Request(url)
            req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) FabHome/1.0')
            req.add_header('Accept', 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8')
            response = urlopen(req, timeout=8, context=ctx)
            response.read(512)
            if 200 <= response.getcode() < 400:
                return 'up'
        except Exception as e:
            if 'timed out' in str(e).lower() or 'Connection refused' in str(e):
                return 'down'
            return 'unknown'

        return 'down'
    except Exception as e:
        logger.debug(f"Erreur ping {url}: {e}")
        return 'unknown'


# ── API : Météo ───────────────────────────────────────────

@bp.route('/api/weather')
def api_weather():
    profile_id = get_current_profile_id()
    widgets = {w['type']: w for w in models.get_widgets(profile_id)}
    ww = widgets.get('weather')
    if not ww or not ww['enabled']:
        return jsonify(error='Widget météo désactivé'), 404
    cfg = ww['config']
    lat = float(cfg.get('latitude', 48.69))
    lon = float(cfg.get('longitude', 6.18))
    cache_key = f"weather:{lat}:{lon}"
    now = time.time()
    cached = _cache.get(cache_key)
    if cached and now - cached['ts'] < 1800:
        return jsonify(cached['val'])
    try:
        api_url = (f"https://api.open-meteo.com/v1/forecast?"
                   f"latitude={lat}&longitude={lon}"
                   f"&current=temperature_2m,weather_code&timezone=auto")
        req = Request(api_url)
        req.add_header('User-Agent', 'FabHome/1.0')
        resp = urlopen(req, timeout=10)
        data = json.loads(resp.read().decode())
        result = {
            'temperature': data['current']['temperature_2m'],
            'weather_code': data['current']['weather_code'],
            'city': cfg.get('city', ''),
        }
        _cache[cache_key] = {'val': result, 'ts': now}
        return jsonify(result)
    except Exception as e:
        logger.warning("Erreur météo : %s", e)
        return jsonify(error='Erreur API météo'), 502
