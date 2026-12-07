"""fabsuite_core.pretgo_client — Client lecture seule de l'API PretGo.

PretGo reste le seul propriétaire de la connexion Pronote. Ce client ne
connaît que le jeton partagé `PRETGO_API_TOKEN` et les deux endpoints
inter-apps :

    GET /api/fabsuite/tournee
    GET /api/fabsuite/menus

Il utilise uniquement la bibliothèque standard, fait une seule tentative et
distingue trois états :

- ``fresh`` : donnée reçue maintenant, ou cache encore dans sa durée de vie ;
- ``cache`` : PretGo est en erreur, la dernière donnée connue est servie ;
- ``unavailable`` : aucune donnée fraîche ni en cache.

Usage :
    from fabsuite_core.pretgo_client import PretGoClient

    client = PretGoClient("http://pretgo:5000", token)
    result = client.get_tournee(date="2026-12-07", tri="salle")
    if result.ok:
        print(result.data["stops"])

``transport`` permet de tester le client sans réseau. Il reçoit
``(url, headers, timeout)`` et retourne ``(status, payload, error)`` où
``payload`` est le JSON déjà décodé (ou ``None``).
"""

import json
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

STATE_FRESH = "fresh"
STATE_CACHE = "cache"
STATE_UNAVAILABLE = "unavailable"

_RESULT_STATES = (STATE_FRESH, STATE_CACHE, STATE_UNAVAILABLE)
_MAX_BODY_BYTES = 1024 * 1024

_ERROR_MESSAGES = {
    "not_configured": "PretGo n'est pas configuré (URL ou jeton manquant).",
    "unauthorized": "Jeton PretGo absent ou refusé.",
    "forbidden": "PretGo a refusé cet accès.",
    "not_found": "Endpoint PretGo introuvable.",
    "timeout": "PretGo ne répond pas (délai dépassé).",
    "unreachable": "PretGo est indisponible.",
    "invalid_response": "Réponse PretGo illisible.",
    "upstream_unavailable": "Pronote ou PretGo est indisponible.",
    "http_error": "PretGo a renvoyé une erreur.",
}


class PretGoClientError(Exception):
    """Erreur de configuration du client (jamais levée par les appels HTTP)."""


@dataclass(frozen=True)
class PretGoResult:
    """Résultat explicite d'un appel PretGo.

    ``state`` vaut ``fresh``, ``cache`` ou ``unavailable``. ``data`` n'est
    jamais partiel : soit le JSON complet de PretGo, soit ``None``.
    """

    state: str
    data: Optional[Dict[str, Any]] = None
    status: Optional[int] = None
    code: str = ""
    error: str = ""
    fetched_at: str = ""
    age_seconds: int = 0
    from_cache: bool = False
    warning: str = ""

    @property
    def ok(self) -> bool:
        return self.state in (STATE_FRESH, STATE_CACHE) and self.data is not None

    @property
    def is_stale(self) -> bool:
        return self.state == STATE_CACHE

    def to_dict(self) -> Dict[str, Any]:
        """Forme sérialisable pour un endpoint Flask, sans secret."""
        return {
            "state": self.state,
            "data": self.data,
            "status": self.status,
            "code": self.code,
            "error": self.error,
            "fetched_at": self.fetched_at,
            "age_seconds": self.age_seconds,
            "from_cache": self.from_cache,
            "warning": self.warning,
        }


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _as_timeout(value: Any, default: float = 3.0) -> float:
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        timeout = default
    return max(0.5, min(timeout, 10.0))


def _as_duration(value: Any, default: float) -> float:
    try:
        duration = float(value)
    except (TypeError, ValueError):
        duration = default
    return max(0.0, duration)


def _error_code(status: Optional[int], payload: Any, error: str) -> str:
    if status == 401:
        return "unauthorized"
    if status == 403:
        if isinstance(payload, dict) and payload.get("code"):
            return str(payload["code"])[:80]
        return "forbidden"
    if status == 404:
        return "not_found"
    if status in (502, 503, 504):
        if isinstance(payload, dict) and payload.get("code"):
            return str(payload["code"])[:80]
        return "upstream_unavailable"
    if status is None:
        text = str(error or "").lower()
        if "timeout" in text or "timed out" in text or "délai" in text:
            return "timeout"
        return "unreachable"
    return "http_error"


def _error_message(code: str, payload: Any, error: str) -> str:
    if isinstance(payload, dict):
        message = payload.get("error")
        if message:
            return str(message).strip()[:300]
    if code in _ERROR_MESSAGES:
        return _ERROR_MESSAGES[code]
    message = str(error or "").strip()
    return message[:300] if message else _ERROR_MESSAGES["http_error"]


def _valid_tournee(payload: Any) -> bool:
    if not (
        isinstance(payload, dict)
        and isinstance(payload.get("stops"), list)
        and "count" in payload
        and "total" in payload
    ):
        return False
    mode = payload.get("mode")
    if mode is not None and mode not in ("instant", "window"):
        return False
    minutes = payload.get("tournee_minutes")
    if minutes is not None:
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            return False
        if not 1 <= minutes <= 600:
            return False
    notice = payload.get("pause_notice")
    if notice is not None and not isinstance(notice, dict):
        return False
    return True


def _valid_menus(payload: Any) -> bool:
    return (
        isinstance(payload, dict)
        and isinstance(payload.get("days"), list)
        and bool(str(payload.get("week_start") or "").strip())
    )


def _decode_json(raw: bytes) -> Tuple[Any, str]:
    try:
        return json.loads(raw.decode("utf-8")), ""
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"JSON invalide: {exc}"


def _default_transport(
    url: str, headers: Dict[str, str], timeout: float
) -> Tuple[Optional[int], Any, str]:
    """Une requête HTTP, sans retry, avec une taille de réponse bornée."""
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read(_MAX_BODY_BYTES + 1)
            if len(raw) > _MAX_BODY_BYTES:
                return response.status, None, "Réponse PretGo trop volumineuse"
            payload, error = _decode_json(raw)
            return response.status, payload, error
    except HTTPError as exc:
        try:
            raw = exc.read(_MAX_BODY_BYTES)
            payload, _ = _decode_json(raw)
        except Exception:
            payload = None
        return exc.code, payload, f"HTTP {exc.code}"
    except (URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return None, None, str(reason)
    except Exception as exc:  # pragma: no cover - garde-fou réseau
        return None, None, str(exc)


class PretGoClient:
    """Client borné avec cache mémoire et repli sur la dernière donnée."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 3.0,
        cache_ttl: float = 60.0,
        stale_ttl: float = 86400.0,
        transport: Optional[Callable[[str, Dict[str, str], float], Tuple[Optional[int], Any, str]]] = None,
        clock: Optional[Callable[[], float]] = None,
    ):
        self.base_url = str(base_url or "").strip().rstrip("/")
        self.token = str(token or "").strip()
        self.timeout = _as_timeout(timeout)
        self.cache_ttl = _as_duration(cache_ttl, 60.0)
        self.stale_ttl = _as_duration(stale_ttl, 86400.0)
        self._transport = transport or _default_transport
        self._clock = clock or _time.monotonic
        self._cache: Dict[str, Tuple[float, str, Dict[str, Any]]] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    def get_tournee(
        self,
        *,
        date: Optional[str] = None,
        time: Optional[str] = None,
        tri: Optional[str] = None,
        duration: Optional[int] = None,
        day_start: Optional[str] = None,
        day_end: Optional[str] = None,
    ) -> PretGoResult:
        """Tournee a un instant (defaut), ou planning avec day_start/day_end.

        ``duration`` (30, 45 ou 60 minutes) ne cree aucun arret : PretGo s'en
        sert pour signaler un changement de salle pendant le parcours. Sans
        ``day_start``/``day_end``, l'API repond en mode instantane.
        """
        query = {
            "date": str(date).strip() if date else "",
            "time": str(time).strip() if time else "",
            "tri": str(tri).strip() if tri else "",
            "duree": str(duration).strip() if duration is not None else "",
            "debut": str(day_start).strip() if day_start else "",
            "fin": str(day_end).strip() if day_end else "",
        }
        query = {key: value for key, value in query.items() if value}
        return self._get("/api/fabsuite/tournee", query, _valid_tournee)

    def get_menus(self, *, today: Optional[date] = None) -> PretGoResult:
        """Une seule route, sans paramètre de semaine : jamais la suivante.

        Le cache est indexé par lundi : au passage de semaine, la réponse de
        la semaine précédente n'est pas servie comme fraîche, et une requête
        est refaite. Le lundi envoyé à PretGo reste implicite (date du jour
        côté PretGo).
        """
        current = today or date.today()
        monday = current - timedelta(days=current.weekday())
        return self._get(
            "/api/fabsuite/menus",
            {},
            _valid_menus,
            cache_key_override="/api/fabsuite/menus#" + monday.isoformat(),
        )

    def _get(
        self,
        path: str,
        query: Dict[str, str],
        validator: Callable[[Any], bool],
        *,
        cache_key_override: Optional[str] = None,
    ) -> PretGoResult:
        cache_key = cache_key_override or path
        if query:
            cache_key += "?" + urlencode(sorted(query.items()))

        now = self._clock()
        cached = self._cache.get(cache_key)
        if cached:
            age = max(0, int(now - cached[0]))
            if self.cache_ttl > 0 and age < self.cache_ttl:
                return PretGoResult(
                    state=STATE_FRESH,
                    data=cached[2],
                    status=200,
                    code="ok",
                    fetched_at=cached[1],
                    age_seconds=age,
                    from_cache=True,
                )

        if not self.base_url or not self.token:
            return self._failure(
                cache_key,
                now,
                code="not_configured",
                message=_ERROR_MESSAGES["not_configured"],
                status=None,
            )

        url = self.base_url + path
        if query:
            url += "?" + urlencode(query)
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "fabsuite-core-pretgo/1.0",
        }

        try:
            status, payload, transport_error = self._transport(
                url, headers, self.timeout
            )
        except Exception as exc:  # pragma: no cover - transport injecté défaillant
            status, payload, transport_error = None, None, str(exc)

        if status is not None and 200 <= status < 300:
            if not isinstance(payload, dict):
                return self._failure(
                    cache_key,
                    now,
                    code="invalid_response",
                    message=_ERROR_MESSAGES["invalid_response"],
                    status=status,
                )
            if not validator(payload):
                return self._failure(
                    cache_key,
                    now,
                    code="invalid_response",
                    message=_ERROR_MESSAGES["invalid_response"],
                    status=status,
                )
            fetched_at = _iso_now()
            self._cache[cache_key] = (now, fetched_at, payload)
            return PretGoResult(
                state=STATE_FRESH,
                data=payload,
                status=status,
                code="ok",
                fetched_at=fetched_at,
            )

        code = _error_code(status, payload, transport_error)
        message = _error_message(code, payload, transport_error)
        return self._failure(
            cache_key,
            now,
            code=code,
            message=message,
            status=status,
        )

    def _failure(
        self,
        cache_key: str,
        now: float,
        *,
        code: str,
        message: str,
        status: Optional[int],
    ) -> PretGoResult:
        cached = self._cache.get(cache_key)
        if cached:
            age = max(0, int(now - cached[0]))
            if self.stale_ttl > 0 and age <= self.stale_ttl:
                warning = (
                    f"{message} Dernière donnée connue conservée "
                    f"({age} s)."
                )
                return PretGoResult(
                    state=STATE_CACHE,
                    data=cached[2],
                    status=status,
                    code=code,
                    error=message,
                    fetched_at=cached[1],
                    age_seconds=age,
                    from_cache=True,
                    warning=warning,
                )
            self._cache.pop(cache_key, None)

        return PretGoResult(
            state=STATE_UNAVAILABLE,
            data=None,
            status=status,
            code=code,
            error=message,
            fetched_at="",
            age_seconds=0,
        )
