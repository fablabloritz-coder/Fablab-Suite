"""API inter-apps PretGo : donnees Pronote en lecture seule.

Deux endpoints sont exposes sous le prefixe FabSuite :
``GET /api/fabsuite/tournee`` et ``GET /api/fabsuite/menus``. Ils sont
reserves aux applications de la suite par un jeton partage
``PRETGO_API_TOKEN`` (header ``Authorization: Bearer ...`` ou
``X-FabSuite-Token``). Sans jeton configure, l'API refuse de repondre.
"""

from __future__ import annotations

import datetime as dt
import hmac
import os
from functools import wraps
from typing import Any, Callable

from flask import Blueprint, current_app, jsonify, request

import database
from menus_service import get_menus
from pronote_config import (
    CONFIGURE_HINT,
    PRONOTE_DISABLED_MESSAGE,
    PRONOTE_SETTINGS_PATH,
    pronote_enabled,
)
from pronote_gate import pronote_api_required
from pronote_menus import MenusError
from tournee_lib import (
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_SORT_MODE,
    SORT_ETABLISSEMENT,
    normalize_sort_mode,
    normalize_tournee_minutes,
    read_layout,
    sort_payload,
)
from tournee_service import TourneeUnavailable, get_tournee

bp = Blueprint("api_pronote", __name__)

TOKEN_ENV_VAR = "PRETGO_API_TOKEN"
DEFAULT_TOURNEE_ERROR = (
    f"Pronote injoignable, tournée indisponible. {CONFIGURE_HINT}"
)
DEFAULT_MENUS_ERROR = "Menus indisponibles pour le moment."


def _json(payload: dict[str, Any], status: int = 200):
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response


def _error(status: int, message: str, code: str, *, config_url: str = ""):
    payload = {"error": message, "code": code}
    if config_url:
        payload["config_url"] = config_url
    return _json(payload, status)


def _configured_token(app=None) -> str:
    """Jeton attendu : configuration Flask (tests) puis variable d'environnement."""
    app = app or current_app
    if TOKEN_ENV_VAR in app.config:
        return str(app.config.get(TOKEN_ENV_VAR) or "").strip()
    return (os.environ.get(TOKEN_ENV_VAR) or "").strip()


def warn_if_token_missing(app) -> bool:
    """Signale au démarrage un jeton absent sans empêcher l'application de servir.

    L'API inter-apps répondra 503 et FabBoard affichera ses widgets en état
    indisponible : le reste de PretGo continue de fonctionner normalement.
    Retourne True si un avertissement a été émis.
    """
    if not pronote_enabled():
        return False
    if _configured_token(app):
        return False
    app.logger.warning(
        "%s absent : les API inter-apps /api/fabsuite/tournee et "
        "/api/fabsuite/menus resteront en 503 et les widgets FabBoard seront "
        "indisponibles. Le jeton est généré automatiquement par "
        "fabsuite-ubuntu.sh ou scripts/ensure_pretgo_token.py ; sinon "
        "renseignez-le dans le .env partagé.",
        TOKEN_ENV_VAR,
    )
    return True


def _provided_token() -> str:
    header = (request.headers.get("X-FabSuite-Token") or "").strip()
    if header:
        return header
    authorization = (request.headers.get("Authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def inter_app_required(view: Callable[..., Any]):
    """Refuse tout appel sans le jeton partage de la suite."""

    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any):
        expected = _configured_token()
        if not expected:
            return _error(
                503,
                "API inter-apps non configurée sur PretGo : définir "
                f"{TOKEN_ENV_VAR}.",
                "api_not_configured",
            )
        supplied = _provided_token()
        if not supplied or not hmac.compare_digest(
            supplied.encode("utf-8"), expected.encode("utf-8")
        ):
            response = _error(
                401,
                "Jeton inter-apps absent ou invalide.",
                "unauthorized",
            )
            response.headers["WWW-Authenticate"] = 'Bearer realm="pretgo"'
            return response
        return view(*args, **kwargs)

    return wrapped


def _parse_day(raw: str, default: dt.date) -> dt.date:
    try:
        return dt.date.fromisoformat((raw or "").strip())
    except (TypeError, ValueError):
        return default


def _parse_time(raw: str, default: dt.time) -> dt.time:
    try:
        parsed = dt.time.fromisoformat((raw or "").strip())
    except (TypeError, ValueError):
        return default
    return parsed.replace(second=0, microsecond=0)


@bp.route("/api/fabsuite/tournee")
@inter_app_required
@pronote_api_required
def tournee():
    """Tournee du jour, au meme format que ``report_to_dict``.

    Defaut : l'heure de depart. Parametres optionnels : ``date`` (AAAA-MM-JJ),
    ``time`` (HH:MM), ``duree`` (30, 45 ou 60 minutes) et ``tri``
    (``heure_salle``, ``salle``, ``urgence`` ou ``etablissement``). Une plage
    explicite ``debut``/``fin`` reste acceptee pour le planning et les anciens
    appelants ; elle n'est jamais le defaut.
    """
    now = dt.datetime.now()
    day = _parse_day(request.args.get("date", ""), now.date())
    at = _parse_time(
        request.args.get("time", ""),
        now.time().replace(second=0, microsecond=0),
    )
    tournee_minutes = normalize_tournee_minutes(request.args.get("duree"))
    raw_start = request.args.get("debut", "").strip()
    raw_end = request.args.get("fin", "").strip()
    window: dict[str, dt.time] = {}
    if raw_start and raw_end:
        day_start = _parse_time(raw_start, DEFAULT_DAY_START)
        day_end = _parse_time(raw_end, DEFAULT_DAY_END)
        if day_start < day_end:
            window = {"day_start": day_start, "day_end": day_end}
    requested = normalize_sort_mode(request.args.get("tri"))
    layout, _warning = read_layout(db_path=database.DATABASE_PATH)
    effective = requested
    if requested == SORT_ETABLISSEMENT and layout is None:
        effective = DEFAULT_SORT_MODE

    try:
        # Lecture seule de l'instantane : le widget FabBoard ne declenche
        # jamais Pronote. Seul le bouton de la page Tournee rafraichit.
        data = get_tournee(
            database.DATABASE_PATH,
            day,
            at,
            tournee_minutes=tournee_minutes,
            cache_only=True,
            **window,
        )
    except TourneeUnavailable as exc:
        return _error(
            503,
            str(exc) or DEFAULT_TOURNEE_ERROR,
            "tournee_unavailable",
            config_url=PRONOTE_SETTINGS_PATH,
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "API tournee indisponible (%s).", type(exc).__name__
        )
        return _error(
            503,
            DEFAULT_TOURNEE_ERROR,
            "tournee_unavailable",
            config_url=PRONOTE_SETTINGS_PATH,
        )

    if not isinstance(data, dict):
        return _error(
            503,
            "Aucune tournée enregistrée pour le moment. Ouvrez la page "
            "Tournée puis appuyez sur « Interroger Pronote ».",
            "tournee_unavailable",
            config_url=PRONOTE_SETTINGS_PATH,
        )
    try:
        payload = sort_payload(data, effective, layout)
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "API tournee: tri impossible (%s).", type(exc).__name__
        )
        return _error(
            503,
            DEFAULT_TOURNEE_ERROR,
            "tournee_unavailable",
            config_url=PRONOTE_SETTINGS_PATH,
        )
    payload["sort_mode"] = effective
    return _json(payload)


@bp.route("/api/fabsuite/menus")
@inter_app_required
@pronote_api_required
def menus():
    """Menus de la semaine en cours, sans appel pour la semaine suivante."""
    try:
        return _json(get_menus())
    except MenusError as exc:
        return _error(
            exc.status,
            str(exc),
            exc.code,
            config_url=(
                PRONOTE_SETTINGS_PATH
                if exc.code in ("pronote_unavailable", "menu_forbidden")
                else ""
            ),
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "API menus indisponible (%s).", type(exc).__name__
        )
        return _error(503, DEFAULT_MENUS_ERROR, "menus_unavailable")
