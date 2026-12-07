"""FabBoard — garde-fous pour les requêtes HTTP sortantes pilotées par l'UI.

Le résolveur de GIF accepte une URL fournie par l'utilisateur. Sans contrôle,
cette URL permet d'atteindre des services internes (SSRF) : loopback, réseau
local ou métadonnées cloud. On vérifie donc la résolution DNS de chaque hôte,
on refuse les adresses internes, on désactive la redirection automatique pour
valider chaque saut, et on borne la taille lue.

La résolution n'est faite qu'une fois par saut : l'adresse validée est ensuite
épinglée pour la connexion réelle. Sans cela, un domaine public pouvait résoudre
vers 93.184.216.34 lors du contrôle puis vers 127.0.0.1 au moment de la requête
(DNS rebinding). L'hôte d'origine reste utilisé pour le `Host` HTTP, le SNI TLS
et la vérification du certificat, jamais l'adresse IP épinglée.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse, urlunsplit

import requests
from requests.adapters import HTTPAdapter

METADATA_ADDRESSES = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("fd00:ec2::254"),
        # Métadonnées Alibaba et Oracle, hors des plages link-local.
        ipaddress.ip_address("100.100.100.200"),
        ipaddress.ip_address("192.0.0.192"),
    }
)
CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
SITE_LOCAL_NETWORK = ipaddress.ip_network("fec0::/10")
MAX_REDIRECTS = 5
MAX_BODY_BYTES = 2 * 1024 * 1024


def normalize_http_url(value):
    """Normalise une URL HTTP(S), ou retourne ``None`` si elle est invalide."""
    value = (value or "").strip()
    if not value:
        return None
    if "://" not in value:
        value = "http://" + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    # Les identifiants dans l'URL finissent dans les journaux et les erreurs.
    if parsed.username or parsed.password:
        return None
    try:
        parsed.port  # un port non numérique lève ValueError
    except ValueError:
        return None
    return parsed


def _resolved_addresses(host):
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return set()
    addresses = set()
    for info in infos:
        address = str(info[4][0]).split("%", 1)[0]
        try:
            addresses.add(ipaddress.ip_address(address))
        except ValueError:
            continue
    return addresses


def _address_error(address, *, allow_private, allow_loopback):
    if address in METADATA_ADDRESSES:
        return "Adresse de métadonnées cloud refusée"
    if address.is_link_local:
        return "Adresse link-local refusée"
    if address.is_multicast or address.is_reserved or address.is_unspecified:
        return "Adresse réservée refusée"
    if address.is_loopback and not allow_loopback:
        return "Adresse loopback refusée"
    # Seules les adresses publiques sont acceptées par défaut. ``is_private``
    # ne couvre ni le CGNAT (100.64.0.0/10) ni le site-local IPv6 (fec0::/10),
    # que Python peut considérer comme globaux : on les traite explicitement.
    if (address.is_private or address in CGNAT_NETWORK
            or address in SITE_LOCAL_NETWORK):
        if allow_private or (address.is_loopback and allow_loopback):
            return None
        return "Adresse privée refusée"
    if not address.is_global:
        if allow_private or (address.is_loopback and allow_loopback):
            return None
        return "Adresse non publique refusée"
    return None


def _resolve_checked(host, *, allow_private=False, allow_loopback=False):
    """Résout une seule fois et renvoie ``(adresse, erreur)``.

    Toutes les adresses annoncées pour l'hôte sont contrôlées ; l'adresse
    retenue est celle qui servira à la connexion. IPv4 est préféré quand les
    deux familles sont disponibles.
    """
    addresses = _resolved_addresses(host)
    if not addresses:
        return None, "Hôte introuvable"
    for address in addresses:
        error = _address_error(
            address, allow_private=allow_private,
            allow_loopback=allow_loopback)
        if error:
            return None, error
    ordered = sorted(addresses, key=lambda item: item.version != 4)
    return ordered[0], None


def url_error(value, *, allow_private=False, allow_loopback=False):
    """Retourne un message si l'URL sortante est interdite, sinon ``None``.

    Par défaut seules les adresses publiques sont acceptées : le résolveur de
    GIF n'a aucune raison de joindre le LAN. Les installations internes qui en
    ont besoin peuvent passer ``allow_private=True`` explicitement.
    """
    parsed = normalize_http_url(value)
    if parsed is None:
        return "URL HTTP(S) invalide"
    _address, error = _resolve_checked(
        parsed.hostname, allow_private=allow_private,
        allow_loopback=allow_loopback)
    return error


class FetchedResponse:
    """Réponse minimale : URL finale, statut, en-têtes et corps borné."""

    def __init__(self, url, status_code, headers, content):
        self.url = url
        self.status_code = status_code
        self.headers = headers
        self.content = content

    @property
    def text(self):
        return self.content.decode("utf-8", errors="replace")


class _PinnedAdapter(HTTPAdapter):
    """Adapter qui garde le nom d'hôte pour le Host, le SNI et le certificat.

    L'URL de la requête porte l'adresse IP déjà validée ; ce nom d'hôte n'est
    donc jamais résolu une seconde fois par urllib3.
    """

    def __init__(self, hostname, *, tls, **kwargs):
        self._hostname = hostname
        self._tls = tls
        super().__init__(**kwargs)

    def init_poolmanager(self, *args, **kwargs):
        if self._tls:
            kwargs["server_hostname"] = self._hostname
            kwargs["assert_hostname"] = self._hostname
        return super().init_poolmanager(*args, **kwargs)


def _pinned_netloc(parsed, address):
    """Netloc de l'URL de connexion : l'adresse validée, pas le nom d'hôte."""
    host = f"[{address}]" if address.version == 6 else str(address)
    default_port = 443 if parsed.scheme == "https" else 80
    port = parsed.port or default_port
    return host if port == default_port else f"{host}:{port}"


def _perform(method, parsed, address, headers, timeout):
    """Émet la requête vers ``address`` en gardant l'hôte d'origine.

    Retourne ``(réponse, session)`` ; l'appelant ferme les deux.

    Les proxies d'environnement sont ignorés (et donc aussi
    ``REQUESTS_CA_BUNDLE``) : un proxy résoudrait le nom à notre place et
    contournerait l'adresse épinglée. Ce choix est documenté ici pour les
    déploiements derrière un proxy.
    """
    target = urlunsplit((
        parsed.scheme,
        _pinned_netloc(parsed, address),
        parsed.path or "/",
        parsed.query,
        "",
    ))
    request_headers = dict(headers or {})
    request_headers["Host"] = parsed.netloc
    session = requests.Session()
    session.trust_env = False
    session.mount(
        f"{parsed.scheme}://",
        _PinnedAdapter(parsed.hostname, tls=parsed.scheme == "https"),
    )
    try:
        response = session.request(
            method,
            target,
            headers=request_headers,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
        )
    except BaseException:
        session.close()
        raise
    return response, session


def _checked_request(method, url, *, headers=None, timeout=8,
                     max_body=MAX_BODY_BYTES, allow_private=False,
                     allow_loopback=False):
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        parsed = normalize_http_url(current)
        if parsed is None:
            raise ValueError("URL HTTP(S) invalide")
        address, error = _resolve_checked(
            parsed.hostname, allow_private=allow_private,
            allow_loopback=allow_loopback)
        if error:
            raise ValueError(error)
        response, session = _perform(
            method, parsed, address, headers, timeout)
        try:
            if response.is_redirect and response.headers.get("Location"):
                current = urljoin(current, response.headers["Location"])
                continue
            chunks = []
            total = 0
            if method != "HEAD":
                for chunk in response.iter_content(8192):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_body:
                        raise ValueError("Réponse distante trop volumineuse")
                    chunks.append(chunk)
            return FetchedResponse(
                current,
                response.status_code,
                response.headers,
                b"".join(chunks),
            )
        finally:
            response.close()
            session.close()
    raise ValueError("Trop de redirections")


def checked_get(url, **kwargs):
    """GET borné qui valide chaque redirection avant de la suivre."""
    return _checked_request("GET", url, **kwargs)


def checked_head(url, **kwargs):
    """HEAD borné qui valide chaque redirection avant de la suivre."""
    return _checked_request("HEAD", url, **kwargs)
