"""FabHome — garde-fous pour les requêtes HTTP sortantes.

Une URL fournie par un utilisateur ou enregistrée en configuration ne doit pas
permettre d'atteindre les métadonnées cloud ni les services locaux sensibles.
La vérification TLS reste active par défaut ; les installations qui utilisent
des certificats auto-signés sur le LAN peuvent l'assouplir explicitement avec
``FABHOME_ALLOW_INSECURE_TLS=1``.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import ssl
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    build_opener as _build_opener,
)

ALLOW_INSECURE_TLS_ENV = 'FABHOME_ALLOW_INSECURE_TLS'

# Adresses de métadonnées des principaux fournisseurs cloud.
METADATA_ADDRESSES = frozenset({
    ipaddress.ip_address('169.254.169.254'),
    ipaddress.ip_address('fd00:ec2::254'),
})


def allow_insecure_tls():
    """Vrai uniquement si l'installation a explicitement accepté le mode non vérifié."""
    return os.environ.get(ALLOW_INSECURE_TLS_ENV, '0').strip() == '1'


def ssl_context():
    """Contexte TLS vérifié, ou non vérifié sur opt-in explicite."""
    context = ssl.create_default_context()
    if allow_insecure_tls():
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def normalize_http_url(value):
    """Normalise une URL HTTP(S), ou retourne ``None`` si elle est invalide."""
    value = (value or '').strip()
    if not value:
        return None
    if '://' not in value:
        value = 'http://' + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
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
        address = str(info[4][0]).split('%', 1)[0]
        try:
            addresses.add(ipaddress.ip_address(address))
        except ValueError:
            continue
    return addresses


def url_error(value, *, allow_private=True, allow_loopback=False):
    """Retourne un message si l'URL sortante est interdite, sinon ``None``.

    ``allow_private`` autorise les plages RFC1918 (apps et services du LAN) ;
    ``allow_loopback`` est réservé aux URLs déjà configurées par l'admin.
    Les métadonnées cloud, le link-local et les adresses réservées sont
    toujours refusées.
    """
    parsed = normalize_http_url(value)
    if parsed is None:
        return 'URL HTTP(S) invalide'
    addresses = _resolved_addresses(parsed.hostname)
    if not addresses:
        return 'Hôte introuvable'
    for address in addresses:
        if address in METADATA_ADDRESSES:
            return 'Adresse de métadonnées cloud refusée'
        if address.is_link_local:
            return 'Adresse link-local refusée'
        if address.is_multicast or address.is_reserved or address.is_unspecified:
            return 'Adresse réservée refusée'
        if address.is_loopback and not allow_loopback:
            return 'Adresse loopback refusée'
        if (address.is_private and not address.is_loopback
                and not allow_private):
            return 'Adresse privée refusée'
    return None


class _CheckedRedirectHandler(HTTPRedirectHandler):
    """Refuse une redirection vers une adresse interdite, et en borne le nombre."""

    max_redirections = 5

    def __init__(self, allow_private, allow_loopback):
        self.allow_private = allow_private
        self.allow_loopback = allow_loopback

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        error = url_error(
            newurl,
            allow_private=self.allow_private,
            allow_loopback=self.allow_loopback,
        )
        if error:
            raise HTTPError(
                newurl, code, f'Redirection refusée : {error}', headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def safe_opener(*, allow_private=True, allow_loopback=False):
    """Opener HTTP(S) vérifié, avec redirections contrôlées."""
    return _build_opener(
        HTTPSHandler(context=ssl_context()),
        _CheckedRedirectHandler(allow_private, allow_loopback),
    )


def open_checked(request, *, timeout=10, allow_private=True,
                 allow_loopback=False):
    """Ouvre une requête avec vérification TLS et validation des redirections."""
    return safe_opener(
        allow_private=allow_private,
        allow_loopback=allow_loopback,
    ).open(request, timeout=timeout)


def read_limited(response, max_bytes):
    """Lit une réponse en refusant les corps au-delà de ``max_bytes``."""
    data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f'Réponse trop volumineuse (max {max_bytes} octets)')
    return data
