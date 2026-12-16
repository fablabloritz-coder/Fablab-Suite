"""Service des menus Pronote : semaine courante uniquement, avec cache.

Une seule requete est faite par semaine (cle = lundi ISO). Le resultat reste
en cache sept jours ; la semaine suivante utilise une nouvelle cle. Les erreurs
sont gardees 30 secondes pour ne pas marteler Pronote tout en permettant une
reprise rapide apres correction des droits.

Le cache vit dans la memoire du processus PretGo : il est perdu a chaque
redemarrage ou rechargement de l'application, et une requete Pronote est alors
refaite. Il n'est ni partage entre plusieurs workers, ni persiste sur disque.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any, Callable, Optional

from pronote_config import PRONOTE_DISABLED_MESSAGE, pronote_enabled
from pronote_menus import (
    INVALID_RESPONSE_MESSAGE,
    UNAVAILABLE_MESSAGE,
    MenusError,
    MenusGateway,
    MenusResponseError,
    MenusUnavailable,
    build_menus_gateway,
)

CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
ERROR_TTL_SECONDS = 30
PRONOTE_TIMEOUT_SECONDS = 25
SERVICE_ERROR_MESSAGE = "Menus indisponibles pour le moment."

GatewayFactory = Callable[[], MenusGateway]

_CACHE: dict[str, tuple[float, Optional[dict[str, Any]], Optional[tuple[str, str, int]]]] = {}
_CACHE_LOCK = threading.Lock()
_COMPUTE_LOCK = threading.Lock()


def start_of_week(day: Optional[dt.date] = None) -> dt.date:
    """Lundi de la semaine de ``day`` (aujourd'hui par defaut)."""
    target = day or dt.date.today()
    return target - dt.timedelta(days=target.weekday())


def clear_cache() -> None:
    """Vide le cache (tests et rafraichissement force)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _read_cache(
    key: str, now: float
) -> tuple[bool, Optional[dict[str, Any]], Optional[tuple[str, str, int]]]:
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
    if entry is None:
        return False, None, None
    created, data, error = entry
    ttl = CACHE_TTL_SECONDS if data is not None else ERROR_TTL_SECONDS
    if now - created >= ttl:
        return False, None, None
    return True, data, error


def _write_cache(
    key: str,
    *,
    data: Optional[dict[str, Any]],
    error: Optional[tuple[str, str, int]],
) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic(), data, error)


def _compute(gateway: MenusGateway, monday: dt.date) -> dict[str, Any]:
    data = gateway.fetch_week(monday)
    if not isinstance(data, dict) or not isinstance(data.get("days"), list):
        raise MenusResponseError(INVALID_RESPONSE_MESSAGE)
    return data


def _compute_with_timeout(
    gateway: MenusGateway, monday: dt.date
) -> dict[str, Any]:
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_compute, gateway, monday)
    try:
        return future.result(timeout=PRONOTE_TIMEOUT_SECONDS)
    except FutureTimeoutError as exc:
        future.cancel()
        raise MenusUnavailable(UNAVAILABLE_MESSAGE) from exc
    finally:
        # Ne pas attendre un appel reseau bloque : l'API doit repondre.
        executor.shutdown(wait=False, cancel_futures=True)


def get_menus(
    day: Optional[dt.date] = None,
    *,
    gateway_factory: Optional[GatewayFactory] = None,
) -> dict[str, Any]:
    """Retourne les menus de la semaine de ``day``, depuis le cache si possible."""
    if not pronote_enabled():
        raise MenusUnavailable(
            PRONOTE_DISABLED_MESSAGE, code="feature_disabled", status=503
        )
    monday = start_of_week(day)
    key = monday.isoformat()
    found, data, error = _read_cache(key, time.monotonic())
    if found:
        if error:
            message, code, status = error
            raise MenusError(message, code=code, status=status)
        assert data is not None
        return data

    with _COMPUTE_LOCK:
        # Une autre requete a pu remplir le cache pendant l'attente.
        found, data, error = _read_cache(key, time.monotonic())
        if found:
            if error:
                message, code, status = error
                raise MenusError(message, code=code, status=status)
            assert data is not None
            return data
        try:
            gateway = (gateway_factory or build_menus_gateway)()
            data = _compute_with_timeout(gateway, monday)
        except MenusError as exc:
            _write_cache(
                key,
                data=None,
                error=(str(exc), exc.code, exc.status),
            )
            raise
        except Exception as exc:  # noqa: BLE001
            _write_cache(
                key,
                data=None,
                error=(SERVICE_ERROR_MESSAGE, "menus_unavailable", 503),
            )
            raise MenusError(
                SERVICE_ERROR_MESSAGE,
                code="menus_unavailable",
                status=503,
            ) from exc

        _write_cache(key, data=data, error=None)
        return data
