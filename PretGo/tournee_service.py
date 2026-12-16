"""Service de la page Tournee du jour.

La page lit seulement l'instantane persistant de ``tournee_snapshot``. Seul
``refresh_tournee`` (le bouton) interroge Pronote, remplace l'instantane ou
conserve le message d'erreur. Le calcul ouvre la base PretGo en lecture via
``tournee_lib`` ; l'ecriture se limite a la table ``parametres``.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from pathlib import Path
from typing import Any, Callable, Optional

from pronote_config import PRONOTE_DISABLED_MESSAGE, pronote_enabled
from pronote_tournee import UNAVAILABLE_MESSAGE, PronoteUnavailable, build_gateway
from tournee_lib import (
    DEFAULT_LIMIT,
    DEFAULT_TOURNEE_MINUTES,
    DataError,
    PronoteGateway,
    normalize_tournee_minutes,
    read_fallback_place,
    run_tournee,
)
from tournee_snapshot import (
    clear_error,
    read_snapshot,
    request_payload,
    save_error,
    save_snapshot,
)

CACHE_TTL_SECONDS = 5 * 60
CACHE_ERROR_TTL_SECONDS = 30
PRONOTE_TIMEOUT_SECONDS = 25
DB_UNAVAILABLE_MESSAGE = "Base PretGo illisible, tournée indisponible."

GatewayFactory = Callable[[dt.date], PronoteGateway]

_CACHE: dict[tuple[Any, ...], tuple[float, Optional[dict], Optional[str]]] = {}
_CACHE_LOCK = threading.Lock()
# Pronote est lent : un seul calcul a la fois, les autres attendent le cache.
_COMPUTE_LOCK = threading.Lock()


class TourneeUnavailable(Exception):
    """La tournee ne peut pas etre produite pour le moment."""


def clear_cache() -> None:
    """Vide le cache (tests et rafraichissement force)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _cache_key(
    db_path: Path | str,
    day: dt.date,
    at: dt.time,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    fallback_place: str,
    tournee_minutes: int,
) -> tuple[Any, ...]:
    return (
        str(Path(db_path).resolve()),
        day.isoformat(),
        at.strftime("%H:%M"),
        day_start.strftime("%H:%M") if day_start else "",
        day_end.strftime("%H:%M") if day_end else "",
        (fallback_place or "").strip(),
        normalize_tournee_minutes(tournee_minutes),
    )


def _read_cache(
    key: tuple[Any, ...], now: float
) -> tuple[bool, Optional[dict], Optional[str]]:
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
    if entry is None:
        return False, None, None
    created, data, error = entry
    ttl = CACHE_TTL_SECONDS if data is not None else CACHE_ERROR_TTL_SECONDS
    if now - created >= ttl:
        return False, None, None
    return True, data, error


def _write_cache(
    key: tuple[Any, ...],
    *,
    data: Optional[dict],
    error: Optional[str],
) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic(), data, error)


def _compute(
    db_path: Path | str,
    day: dt.date,
    at: dt.time,
    gateway_factory: GatewayFactory,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    fallback_place: str,
    tournee_minutes: int,
) -> dict[str, Any]:
    gateway = gateway_factory(day)
    # Plafond de securite par defaut : 150 eleves (voir tournee_lib.SAFETY_LIMIT).
    return run_tournee(
        db_path,
        day=day,
        at=at,
        limit=DEFAULT_LIMIT,
        pronote=gateway,
        source_kind="db",
        day_start=day_start,
        day_end=day_end,
        fallback_place=fallback_place,
        tournee_minutes=tournee_minutes,
    )


def _compute_with_timeout(
    db_path: Path | str,
    day: dt.date,
    at: dt.time,
    gateway_factory: GatewayFactory,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    fallback_place: str,
    tournee_minutes: int,
) -> dict[str, Any]:
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(
        _compute,
        db_path,
        day,
        at,
        gateway_factory,
        day_start,
        day_end,
        fallback_place,
        tournee_minutes,
    )
    try:
        return future.result(timeout=PRONOTE_TIMEOUT_SECONDS)
    except FutureTimeoutError as exc:
        future.cancel()
        raise TourneeUnavailable(UNAVAILABLE_MESSAGE) from exc
    finally:
        # Ne pas attendre un appel reseau bloque : la page doit repondre.
        executor.shutdown(wait=False, cancel_futures=True)


def _execute_live(
    db_path: Path | str,
    day: dt.date,
    at: dt.time,
    gateway_factory: GatewayFactory,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    fallback_place: str,
    tournee_minutes: int,
) -> dict[str, Any]:
    """Un calcul Pronote, avec les memes messages d'erreur qu'avant."""
    try:
        return _compute_with_timeout(
            db_path,
            day,
            at,
            gateway_factory,
            day_start,
            day_end,
            fallback_place,
            normalize_tournee_minutes(tournee_minutes),
        )
    except TourneeUnavailable as exc:
        raise TourneeUnavailable(str(exc) or UNAVAILABLE_MESSAGE) from exc
    except PronoteUnavailable as exc:
        # Conserve « non configure » et le lien vers les reglages ; une panne
        # reseau reste aussi affichable sans donnee sensible.
        raise TourneeUnavailable(str(exc) or UNAVAILABLE_MESSAGE) from exc
    except DataError as exc:
        raise TourneeUnavailable(DB_UNAVAILABLE_MESSAGE) from exc
    except Exception as exc:  # noqa: BLE001
        raise TourneeUnavailable(UNAVAILABLE_MESSAGE) from exc


def get_tournee(
    db_path: Path | str,
    day: dt.date,
    at: dt.time,
    *,
    gateway_factory: Optional[GatewayFactory] = None,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    tournee_minutes: int = DEFAULT_TOURNEE_MINUTES,
    cache_only: bool = False,
) -> Optional[dict[str, Any]]:
    """Retourne la tournee, depuis le cache ou en interrogeant Pronote.

    Le defaut est le mode principal : heure de depart, une seule salle par
    personne, duree de tournee indicative. ``day_start``/``day_end`` restent
    disponibles pour le planning imprime et les appelants qui demandent
    explicitement une plage ; la CLI garde ce choix.

    ``cache_only=True`` ne lit que le dernier instantane enregistre en base :
    aucun appel Pronote n'est possible. C'est le mode de la page et de l'API
    FabBoard ; le bouton passe par :func:`refresh_tournee`.
    """
    if not pronote_enabled():
        raise TourneeUnavailable(PRONOTE_DISABLED_MESSAGE)
    if cache_only:
        snapshot = read_snapshot()
        return snapshot["data"] if snapshot else None

    fallback_place = read_fallback_place(db_path)
    key = _cache_key(
        db_path, day, at, day_start, day_end, fallback_place, tournee_minutes
    )
    found, data, error = _read_cache(key, time.monotonic())
    if found:
        if error:
            raise TourneeUnavailable(error)
        assert data is not None
        return data

    with _COMPUTE_LOCK:
        # Une autre requete a pu remplir le cache pendant l'attente.
        found, data, error = _read_cache(key, time.monotonic())
        if found:
            if error:
                raise TourneeUnavailable(error)
            assert data is not None
            return data
        try:
            data = _execute_live(
                db_path,
                day,
                at,
                gateway_factory or build_gateway,
                day_start,
                day_end,
                fallback_place,
                tournee_minutes,
            )
        except TourneeUnavailable as exc:
            _write_cache(key, data=None, error=str(exc))
            raise

        _write_cache(key, data=data, error=None)
        return data


def refresh_tournee(
    db_path: Path | str,
    day: dt.date,
    at: dt.time,
    *,
    gateway_factory: Optional[GatewayFactory] = None,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    tournee_minutes: int = DEFAULT_TOURNEE_MINUTES,
) -> dict[str, Any]:
    """Interroge Pronote puis remplace l'instantane enregistre.

    Appelee uniquement par le bouton de la page. En cas d'echec, l'erreur est
    conservee en base et l'ancien instantane reste intact.
    """
    if not pronote_enabled():
        raise TourneeUnavailable(PRONOTE_DISABLED_MESSAGE)
    fallback_place = read_fallback_place(db_path)
    request_info = request_payload(
        day=day,
        at=at,
        day_start=day_start,
        day_end=day_end,
        tournee_minutes=tournee_minutes,
    )
    with _COMPUTE_LOCK:
        try:
            data = _execute_live(
                db_path,
                day,
                at,
                gateway_factory or build_gateway,
                day_start,
                day_end,
                fallback_place,
                tournee_minutes,
            )
        except TourneeUnavailable as exc:
            message = str(exc) or UNAVAILABLE_MESSAGE
            try:
                save_error(message, request=request_info)
            except Exception:  # noqa: BLE001 - l'erreur reste affichable
                pass
            raise TourneeUnavailable(message) from exc

        try:
            save_snapshot(
                data,
                day=day,
                at=at,
                day_start=day_start,
                day_end=day_end,
                tournee_minutes=tournee_minutes,
            )
            clear_error()
        except Exception as exc:  # noqa: BLE001
            message = (
                "Tournée récupérée mais impossible à enregistrer dans la base "
                "PretGo. Vérifiez l'espace disque puis réessayez."
            )
            try:
                save_error(message, request=request_info)
            except Exception:  # noqa: BLE001
                pass
            raise TourneeUnavailable(message) from exc

        clear_cache()
        return data
