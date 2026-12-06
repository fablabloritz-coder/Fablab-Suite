"""PretGo — Blueprint : Tournee du jour."""

from __future__ import annotations

import datetime as dt

from flask import Blueprint, current_app, make_response, redirect, render_template, request, url_for

import database
from tournee_service import CACHE_TTL_SECONDS, TourneeUnavailable, get_tournee
from utils import admin_required

bp = Blueprint("tournee", __name__)

DEFAULT_ERROR = "Pronote injoignable, tournée indisponible."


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


@bp.route("/tournee")
@admin_required
def index():
    now = dt.datetime.now()
    raw_date = request.args.get("date", "").strip()
    raw_time = request.args.get("time", "").strip()

    # Une URL canonique fixe la date et l'heure : un rafraichissement du
    # navigateur retombe ainsi sur le meme cache de 5 minutes.
    if not raw_date or not raw_time:
        return redirect(
            url_for(
                "tournee.index",
                date=raw_date or now.date().isoformat(),
                time=raw_time or now.strftime("%H:%M"),
            )
        )

    day = _parse_day(raw_date, now.date())
    at = _parse_time(raw_time, now.time().replace(second=0, microsecond=0))
    data = None
    error = None
    try:
        data = get_tournee(database.DATABASE_PATH, day, at)
    except TourneeUnavailable as exc:
        error = str(exc) or DEFAULT_ERROR
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "Tournee indisponible (%s).", type(exc).__name__
        )
        error = DEFAULT_ERROR

    response = make_response(
        render_template(
            "tournee.html",
            data=data,
            error=error,
            day=day,
            at=at,
            cache_minutes=CACHE_TTL_SECONDS // 60,
        )
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response
