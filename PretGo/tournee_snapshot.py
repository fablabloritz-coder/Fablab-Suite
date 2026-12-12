"""Dernière tournée connue, conservée dans la table ``parametres``.

La page ``/tournee`` et l'API FabBoard ne lisent que cet instantané : elles ne
déclenchent jamais Pronote. Seul le bouton de la page écrit un nouvel
instantané, qui remplace entièrement le précédent (aucun doublon).
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any, Optional

import database

SNAPSHOT_KEY = "tournee_derniere_donnee"
ERROR_KEY = "tournee_derniere_erreur"
SNAPSHOT_VERSION = 1


def _read_json(key: str) -> Optional[dict]:
    try:
        raw = database.get_setting(key, "") or ""
    except Exception:  # noqa: BLE001 - base absente ou illisible
        return None
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def read_snapshot() -> Optional[dict]:
    """Instantané complet (``data``, ``request``, ``fetched_at``) ou ``None``."""
    snapshot = _read_json(SNAPSHOT_KEY)
    if not snapshot or not isinstance(snapshot.get("data"), dict):
        return None
    if snapshot.get("version") not in (None, SNAPSHOT_VERSION):
        return None
    return snapshot


def request_payload(
    *,
    day: dt.date,
    at: dt.time,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    tournee_minutes: int,
) -> dict:
    """Contexte d'une requête, pour l'instantané comme pour l'erreur."""
    return {
        "date": day.isoformat(),
        "time": at.strftime("%H:%M"),
        "debut": day_start.strftime("%H:%M") if day_start else "",
        "fin": day_end.strftime("%H:%M") if day_end else "",
        "duree": int(tournee_minutes),
    }


def save_snapshot(
    data: dict[str, Any],
    *,
    day: dt.date,
    at: dt.time,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    tournee_minutes: int,
    fetched_at: Optional[dt.datetime] = None,
) -> dict:
    """Remplace l'instantané par ce résultat, horodaté."""
    moment = fetched_at or dt.datetime.now()
    snapshot = {
        "version": SNAPSHOT_VERSION,
        "fetched_at": moment.isoformat(timespec="seconds"),
        "request": request_payload(
            day=day,
            at=at,
            day_start=day_start,
            day_end=day_end,
            tournee_minutes=tournee_minutes,
        ),
        "data": data,
    }
    database.set_setting(
        SNAPSHOT_KEY, json.dumps(snapshot, ensure_ascii=False)
    )
    return snapshot


def read_last_error() -> Optional[dict]:
    """Dernière erreur du bouton, conservée jusqu'au prochain succès."""
    error = _read_json(ERROR_KEY)
    if not error or not str(error.get("message") or "").strip():
        return None
    return error


def save_error(
    message: str,
    *,
    request: Optional[dict] = None,
    at: Optional[dt.datetime] = None,
) -> None:
    moment = at or dt.datetime.now()
    payload = {
        "message": str(message or "").strip(),
        "at": moment.isoformat(timespec="seconds"),
    }
    if request:
        payload["request"] = dict(request)
    database.set_setting(
        ERROR_KEY, json.dumps(payload, ensure_ascii=False)
    )


def clear_error() -> None:
    database.set_setting(ERROR_KEY, "")
