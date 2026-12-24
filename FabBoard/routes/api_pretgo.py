"""FabBoard — proxy lecture seule vers les endpoints PretGo.

FabBoard ne se connecte jamais à Pronote et ne stocke aucun identifiant
Pronote. Il appelle uniquement les deux endpoints inter-apps de PretGo avec
le jeton partagé ``PRETGO_API_TOKEN``, met la réponse en cache côté serveur et
sert aux widgets la dernière donnée connue en cas d'indisponibilité.
"""

import os
from datetime import date, timedelta
from urllib.parse import urlsplit, urlunsplit

from flask import Blueprint, current_app, jsonify, request

from fabsuite_core import pronote as pronote_feature
from fabsuite_core.pretgo_client import STATE_UNAVAILABLE, PretGoClient
from models import get_db, menu_semaine_hidden
import annuaire_noms

bp = Blueprint("api_pretgo", __name__)

_CLIENT = None
_CLIENT_KEY = None


def _pronote_enabled():
    """Drapeau partagé, surchargeable par la configuration Flask."""
    try:
        config = current_app.config
    except Exception:  # noqa: BLE001 - hors contexte Flask, environnement seul
        config = None
    return pronote_feature.app_enabled(config)


def _menu_semaine_desactive():
    """Le Menu de la semaine est masqué sans Pronote actif et son drapeau dédié."""
    return menu_semaine_hidden(_pronote_enabled())


def _disabled_response():
    response = jsonify(
        {
            "success": False,
            "state": STATE_UNAVAILABLE,
            "code": "feature_disabled",
            "error": pronote_feature.DISABLED_MESSAGE,
            "data": None,
        }
    )
    response.status_code = 503
    response.headers["Cache-Control"] = "no-store"
    return response


def _is_running_in_docker():
    return os.path.exists("/.dockerenv")


def _normalize_base_url(url):
    value = str(url or "").strip().rstrip("/")
    return value


def _is_localhost_url(url):
    try:
        host = (urlsplit(str(url)).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1")


def _docker_reachable_url(url):
    """Remplace localhost par l'hôte Docker, sans changer le port ni le chemin."""
    if not _is_running_in_docker() or not _is_localhost_url(url):
        return url
    parsed = urlsplit(url)
    try:
        port = parsed.port
    except ValueError:
        port = None
    host = "host.docker.internal"
    if port:
        host += f":{port}"
    return urlunsplit((parsed.scheme or "http", host, parsed.path, parsed.query, parsed.fragment))


def _db_setting(key):
    try:
        db = get_db()
        try:
            row = db.execute(
                "SELECT valeur FROM parametres WHERE cle = ?", (key,)
            ).fetchone()
            return row["valeur"] if row else None
        finally:
            db.close()
    except Exception:
        return None


def _setting(env_name, db_key, default=""):
    """Priorité : config Flask (tests), environnement, paramètres DB."""
    value = current_app.config.get(env_name)
    if value is None:
        value = os.environ.get(env_name)
    if value is None:
        value = _db_setting(db_key)
    if value is None:
        return default
    return str(value).strip()


def _default_pretgo_url():
    if _is_running_in_docker():
        return "http://host.docker.internal:5000"
    return "http://localhost:5000"


def _resolve_pretgo_url():
    configured = _normalize_base_url(_setting("PRETGO_URL", "pretgo_url"))
    if not configured:
        return _default_pretgo_url()
    return _docker_reachable_url(configured)


def _resolve_token():
    """Jeton uniquement par configuration/environnement, jamais par la DB.

    ``/api/parametres`` est public : un jeton stocké dans ``parametres``
    serait lisible par n'importe quel client du dashboard.
    """
    value = current_app.config.get("PRETGO_API_TOKEN")
    if value is None:
        value = os.environ.get("PRETGO_API_TOKEN")
    return str(value or "").strip()


def warn_if_token_missing(app) -> bool:
    """Signale un jeton absent sans bloquer le démarrage de FabBoard.

    Les widgets PretGo restent alors en état « indisponible » ; le dashboard,
    les autres widgets et les réglages continuent de fonctionner. Retourne True
    si un avertissement a été émis.
    """
    if not pronote_feature.app_enabled(getattr(app, "config", None)):
        return False
    value = app.config.get("PRETGO_API_TOKEN")
    if value is None:
        value = os.environ.get("PRETGO_API_TOKEN")
    if str(value or "").strip():
        return False
    app.logger.warning(
        "PRETGO_API_TOKEN absent : les widgets Tournée du jour et Menu de la "
        "semaine resteront indisponibles. Le jeton est généré automatiquement "
        "par fabsuite-ubuntu.sh ou scripts/ensure_pretgo_token.py ; sinon "
        "renseignez-le dans le .env partagé puis redémarrez."
    )
    return True


def _env_number(name, default, minimum, maximum):
    raw = current_app.config.get(name, os.environ.get(name, default))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _get_client():
    """Client singleton : le cache est partagé par tous les widgets."""
    global _CLIENT, _CLIENT_KEY
    url = _resolve_pretgo_url()
    token = _resolve_token()
    cache_ttl = _env_number("FABBOARD_PRETGO_CACHE_TTL", 60, 0, 3600)
    stale_ttl = _env_number("FABBOARD_PRETGO_STALE_TTL", 86400, 0, 604800)
    timeout = _env_number("FABBOARD_PRETGO_TIMEOUT", 3, 0.5, 10)
    key = (url, token, cache_ttl, stale_ttl, timeout)
    if _CLIENT is None or _CLIENT_KEY != key:
        _CLIENT = PretGoClient(
            url,
            token,
            timeout=timeout,
            cache_ttl=cache_ttl,
            stale_ttl=stale_ttl,
        )
        _CLIENT_KEY = key
    return _CLIENT


def clear_pretgo_cache():
    """Vide le cache mémoire (tests et diagnostic)."""
    global _CLIENT, _CLIENT_KEY
    if _CLIENT is not None:
        _CLIENT.clear_cache()
    _CLIENT = None
    _CLIENT_KEY = None


def _json_result(result):
    body = result.to_dict()
    if body.get("data") is not None:
        body["data"] = annuaire_noms.enrichir_tournee(body["data"])
    body["success"] = result.state != STATE_UNAVAILABLE
    response = jsonify(body)
    response.headers["Cache-Control"] = "no-store"
    return response


def _current_week(today=None):
    today = today or date.today()
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def _parse_civil_date(value):
    try:
        return date.fromisoformat(str(value or "").strip())
    except (TypeError, ValueError):
        return None


def _menus_for_current_week(payload, today=None):
    """Filtre défensivement les menus hors semaine courante.

    Retourne ``(data, code, error)``. Une réponse de la semaine suivante est
    refusée en bloc : le widget ne doit jamais l'afficher.
    """
    today = today or date.today()
    start, end = _current_week(today)
    week_start = _parse_civil_date((payload or {}).get("week_start"))
    if week_start is None:
        return None, "invalid_week", "Semaine PretGo illisible."
    if week_start != start:
        return (
            None,
            "week_mismatch",
            "Les menus reçus ne concernent pas la semaine en cours.",
        )

    days = []
    for day in payload.get("days") or []:
        if not isinstance(day, dict):
            continue
        day_date = _parse_civil_date(day.get("date"))
        if day_date is None or not (start <= day_date <= end):
            continue
        item = dict(day)
        item["date"] = day_date.isoformat()
        days.append(item)
    days.sort(key=lambda item: item["date"])

    data = dict(payload)
    data["week_start"] = start.isoformat()
    data["week_end"] = end.isoformat()
    data["today"] = today.isoformat()
    data["days"] = days
    return data, "", ""


@bp.route("/api/pretgo/tournee", methods=["GET"])
def pretgo_tournee():
    if not _pronote_enabled():
        return _disabled_response()
    requested = request.args.get("date", "").strip()
    day = _parse_civil_date(requested) if requested else date.today()
    if day is None:
        return (
            jsonify(
                {
                    "success": False,
                    "state": STATE_UNAVAILABLE,
                    "code": "invalid_date",
                    "error": "Date invalide, format attendu AAAA-MM-JJ.",
                    "data": None,
                }
            ),
            400,
        )

    requested_time = request.args.get("time", "").strip()
    if requested_time:
        try:
            parts = requested_time.split(":")
            if len(parts) != 2:
                raise ValueError
            hour, minute = (int(part) for part in parts)
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError
            requested_time = f"{hour:02d}:{minute:02d}"
        except (TypeError, ValueError):
            return (
                jsonify(
                    {
                        "success": False,
                        "state": STATE_UNAVAILABLE,
                        "code": "invalid_time",
                        "error": "Heure invalide, format attendu HH:MM.",
                        "data": None,
                    }
                ),
                400,
            )

    result = _get_client().get_tournee(
        date=day.isoformat(),
        time=requested_time or None,
        tri=request.args.get("tri", "").strip() or None,
    )
    return _json_result(result)


@bp.route("/api/pretgo/menus", methods=["GET"])
def pretgo_menus():
    if _menu_semaine_desactive():
        return _disabled_response()
    result = _get_client().get_menus()
    body = result.to_dict()
    body["success"] = result.state != STATE_UNAVAILABLE

    if result.data is not None:
        data, code, error = _menus_for_current_week(result.data)
        if data is None:
            body.update(
                {
                    "success": False,
                    "state": STATE_UNAVAILABLE,
                    "code": code,
                    "error": error,
                    "data": None,
                }
            )
        else:
            body["data"] = data

    response = jsonify(body)
    response.headers["Cache-Control"] = "no-store"
    return response
