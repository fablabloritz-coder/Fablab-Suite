"""FabBoard — garde-fous pour les requêtes HTTP sortantes pilotées par l'UI.

Le résolveur de GIF accepte une URL fournie par l'utilisateur. Sans contrôle,
cette URL permet d'atteindre des services internes (SSRF) : loopback, réseau
local ou métadonnées cloud. On vérifie donc la résolution DNS de chaque hôte,
on refuse les adresses internes, on désactive la redirection automatique pour
valider chaque saut, et on borne la taille lue.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import requests

METADATA_ADDRESSES = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("fd00:ec2::254"),
    }
)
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


def url_error(value, *, allow_private=False, allow_loopback=False):
    """Retourne un message si l'URL sortante est interdite, sinon ``None``.

    Par défaut seules les adresses publiques sont acceptées : le résolveur de
    GIF n'a aucune raison de joindre le LAN. Les installations internes qui en
    ont besoin peuvent passer ``allow_private=True`` explicitement.
    """
    parsed = normalize_http_url(value)
    if parsed is None:
        return "URL HTTP(S) invalide"
    addresses = _resolved_addresses(parsed.hostname)
    if not addresses:
        return "Hôte introuvable"
    for address in addresses:
        if address in METADATA_ADDRESSES:
            return "Adresse de métadonnées cloud refusée"
        if address.is_link_local:
            return "Adresse link-local refusée"
        if address.is_multicast or address.is_reserved or address.is_unspecified:
            return "Adresse réservée refusée"
        if address.is_loopback and not allow_loopback:
            return "Adresse loopback refusée"
        if address.is_private and not address.is_loopback and not allow_private:
            return "Adresse privée refusée"
    return None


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


def _checked_request(method, url, *, headers=None, timeout=8, max_body=MAX_BODY_BYTES,
                     allow_private=False):
    error = url_error(url, allow_private=allow_private)
    if error:
        raise ValueError(error)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        response = requests.request(
            method,
            current,
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
        )
        try:
            if response.is_redirect and response.headers.get("Location"):
                target = urljoin(current, response.headers["Location"])
                error = url_error(target, allow_private=allow_private)
                if error:
                    raise ValueError(error)
                current = target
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
                response.url or current,
                response.status_code,
                response.headers,
                b"".join(chunks),
            )
        finally:
            response.close()
    raise ValueError("Trop de redirections")


def checked_get(url, **kwargs):
    """GET borné qui valide chaque redirection avant de la suivre."""
    return _checked_request("GET", url, **kwargs)


def checked_head(url, **kwargs):
    """HEAD borné qui valide chaque redirection avant de la suivre."""
    return _checked_request("HEAD", url, **kwargs)
