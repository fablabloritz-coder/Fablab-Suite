"""fabsuite_core.oidc — socle OIDC partagé, inerte par défaut.

Ce module prépare une authentification unique (OIDC) pour la FabLab Suite sans
rien activer : tant que ``FABSUITE_OIDC_ENABLED`` vaut autre chose que ``1``
(ou ``true``/``yes``/``on``) et que la configuration est incomplète, toutes les
fonctions publiques renvoient ``None`` et aucune requête réseau n'est faite.

Variables d'environnement lues par :func:`configuration_depuis_env` :

- ``FABSUITE_OIDC_ENABLED``      : ``1``/``true``/``yes``/``on`` pour activer ;
- ``FABSUITE_OIDC_ISSUER``       : émetteur, ex. ``https://auth.example/realms/x`` ;
- ``FABSUITE_OIDC_CLIENT_ID``    : identifiant du client OIDC ;
- ``FABSUITE_OIDC_CLIENT_SECRET``: secret du client (facultatif : un client
  public utilise PKCE seul) ;
- ``FABSUITE_OIDC_REDIRECT_URL`` : URL de retour enregistrée chez le fournisseur.
  Vide, elle est déduite de ``FABSUITE_DOMAINE`` et de ``FABSUITE_APP_ID``
  (``https://<nom>.<domaine>/oidc/callback``) ;
- ``FABSUITE_OIDC_ADMIN_GROUP``  : groupe dont l'appartenance donne le rôle admin.

Le module ne lit aucun secret en dur et n'ouvre aucune connexion à l'import.
Les routes, sessions Flask et pages de connexion restent hors de ce socle : une
application pilote les branchera dans une étape ultérieure.

Vérification des jetons : RS256 est vérifié avec la bibliothèque standard
(PKCS#1 v1.5 + SHA-256) à partir du JWKS du fournisseur. Aucune dépendance
supplémentaire n'est requise ; ``requests`` n'est importé qu'au moment d'un
appel réseau, et son absence est traitée comme une indisponibilité.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlencode


def _module_adresses():
    """Importe `adresses` avec ou sans paquet.

    Les tests de contrat chargent ce fichier seul, sans paquet : l'import
    relatif échouerait alors, donc on charge la copie voisine par son chemin.
    """
    try:
        from . import adresses as module
        return module
    except ImportError:
        import importlib.util
        import sys
        from pathlib import Path

        nom = "fabsuite_core_adresses_oidc"
        module = sys.modules.get(nom)
        if module is None:
            spec = importlib.util.spec_from_file_location(
                nom, Path(__file__).with_name("adresses.py")
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            sys.modules[nom] = module
        return module


ADRESSES = _module_adresses()

logger = logging.getLogger("fabsuite_core.oidc")

ENV_ISSUER = "FABSUITE_OIDC_ISSUER"
ENV_CLIENT_ID = "FABSUITE_OIDC_CLIENT_ID"
ENV_CLIENT_SECRET = "FABSUITE_OIDC_CLIENT_SECRET"
ENV_REDIRECT_URL = "FABSUITE_OIDC_REDIRECT_URL"
ENV_ADMIN_GROUP = "FABSUITE_OIDC_ADMIN_GROUP"
ENV_ENABLED = "FABSUITE_OIDC_ENABLED"

CHEMIN_DECOUVERTE = "/.well-known/openid-configuration"
CHEMIN_AUTORISATION = "/protocol/openid-connect/auth"
CHEMIN_JETON = "/protocol/openid-connect/token"
CHEMIN_CLEFS = "/protocol/openid-connect/certs"
CHEMIN_DECONNEXION = "/protocol/openid-connect/logout"

SCOPE_PAR_DEFAUT = "openid profile email"
ALGORITHME = "RS256"
METHODE_PKCE = "S256"

#: Délai réseau court : une indisponibilité du fournisseur ne doit pas bloquer
#: durablement une route.
DELAI_HTTP = 4.0
#: Petite tolérance d'horloge appliquée à ``exp`` et ``nbf``.
TOLERANCE_HORLOGE = 60
DUREE_CACHE_DECOUVERTE = 3600
DUREE_CACHE_JWKS = 900
#: Un échec est mémorisé brièvement pour ne pas marteler un fournisseur en panne.
DUREE_CACHE_ECHEC = 30

_ACTIFS = frozenset({"1", "true", "yes", "on"})
_ALPHABET_B64URL = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
)
# DigestInfo DER pour SHA-256 (RFC 8017, EMSA-PKCS1-v1_5).
_PREFIXE_DIGEST_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")
_TAILLE_MINIMALE_CLE = len(_PREFIXE_DIGEST_SHA256) + 32 + 11

_LOCK = threading.RLock()
_CACHE_DECOUVERTE: dict[str, tuple[float, dict | None]] = {}
_CACHE_JWKS: dict[str, tuple[float, tuple | None]] = {}


@dataclass(frozen=True)
class OidcConfig:
    """Configuration OIDC d'une application (immuable)."""

    issuer: str
    client_id: str
    client_secret: str
    redirect_url: str
    admin_group: str
    enabled: bool = True


@dataclass(frozen=True)
class Jetons:
    """Jetons renvoyés par le point de terminaison ``token``."""

    access_token: str
    refresh_token: str
    id_token: str
    type_jeton: str
    expire_dans: int


# ═══════════════════════════════════════════════════════════════════════════════
#  OUTILS INTERNES
# ═══════════════════════════════════════════════════════════════════════════════

def _horloge() -> float:
    """Horloge murale, isolée pour les tests."""
    return time.time()


def _texte(valeur) -> str:
    """Chaîne nettoyée, ou chaîne vide."""
    return valeur.strip() if isinstance(valeur, str) else ""


def _url_http(valeur) -> bool:
    if not isinstance(valeur, str):
        return False
    valeur = valeur.strip().lower()
    return valeur.startswith("http://") or valeur.startswith("https://")


def _normaliser_issuer(valeur) -> str:
    return _texte(valeur).rstrip("/")


def _actif(config) -> bool:
    return isinstance(config, OidcConfig) and config.enabled


def _b64url_vers_octets(valeur) -> bytes:
    """Décode du base64url sans remplissage, en refusant les caractères invalides."""
    if not isinstance(valeur, str) or not valeur:
        raise ValueError("valeur base64url vide")
    reste = len(valeur) % 4
    if reste == 1:
        raise ValueError("longueur base64url invalide")
    if any(caractere not in _ALPHABET_B64URL for caractere in valeur):
        raise ValueError("base64url invalide")
    rembourrage = "=" * (-len(valeur) % 4)
    try:
        return base64.urlsafe_b64decode(valeur + rembourrage)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("base64url invalide") from exc


def _b64url_vers_texte(valeur) -> str:
    return _b64url_vers_octets(valeur).decode("utf-8")


def _b64url_encodage(donnees: bytes) -> str:
    return base64.urlsafe_b64encode(donnees).decode("ascii").rstrip("=")


def _entier_base64url(valeur) -> int | None:
    try:
        octets = _b64url_vers_octets(valeur)
    except ValueError:
        return None
    return int.from_bytes(octets, "big")


def _json_base64url(valeur) -> dict | None:
    try:
        charge = json.loads(_b64url_vers_texte(valeur))
    except (ValueError, UnicodeDecodeError):
        return None
    return charge if isinstance(charge, dict) else None


def _requete_json(methode, url, donnees=None, timeout=None):
    """Requête HTTP JSON tolérante aux pannes.

    Retourne ``(statut, charge)`` : ``statut`` vaut ``None`` quand le fournisseur
    est injoignable (réseau, délai, ``requests`` absent) et ``charge`` est un
    dictionnaire uniquement pour une réponse JSON objet.
    """
    delai = DELAI_HTTP if timeout is None else timeout
    try:
        import requests
    except Exception as exc:  # pragma: no cover - requests est présent dans les apps
        logger.error("OIDC : requests indisponible (%s)", exc)
        return None, None

    try:
        reponse = requests.request(
            methode,
            url,
            data=donnees,
            timeout=delai,
            headers={"Accept": "application/json"},
        )
    except Exception as exc:
        logger.warning("OIDC : fournisseur injoignable (%s) : %s", url, exc)
        return None, None

    statut = getattr(reponse, "status_code", None)
    if statut is None:
        logger.warning("OIDC : réponse sans statut HTTP (%s)", url)
        return None, None

    try:
        charge = reponse.json()
    except Exception:
        charge = None

    if statut >= 400:
        logger.warning("OIDC : HTTP %s pour %s", statut, url)
        return statut, charge if isinstance(charge, dict) else None
    if not isinstance(charge, dict):
        logger.warning("OIDC : réponse non JSON objet (%s)", url)
        return statut, None
    return statut, charge


# ═══════════════════════════════════════════════════════════════════════════════
#  CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════════

def configuration_depuis_env(environ=None) -> OidcConfig | None:
    """Lit la configuration OIDC, ou ``None`` si elle est désactivée/incomplète.

    Aucun accès réseau n'est effectué. ``environ`` permet aux tests de fournir
    un dictionnaire dédié ; par défaut ``os.environ`` est lu.
    """
    env = os.environ if environ is None else environ

    def lire(cle: str) -> str:
        return _texte(env.get(cle))

    if lire(ENV_ENABLED).lower() not in _ACTIFS:
        return None

    issuer = _normaliser_issuer(lire(ENV_ISSUER))
    client_id = lire(ENV_CLIENT_ID)
    redirect_url = lire(ENV_REDIRECT_URL)
    if not redirect_url:
        # Aucune URL écrite à la main : on la déduit du domaine public. Changer
        # d'exposition ne demande alors qu'un redémarrage, sans réinstaller.
        redirect_url = ADRESSES.url_retour_oidc(
            lire(ADRESSES.ENV_APP_ID), lire(ADRESSES.ENV_DOMAINE)
        )
    if not issuer or not client_id or not redirect_url:
        logger.warning("OIDC : configuration incomplète (émetteur, client ou retour manquant)")
        return None
    if not _url_http(issuer) or not _url_http(redirect_url):
        logger.warning("OIDC : émetteur ou URL de retour invalide")
        return None

    return OidcConfig(
        issuer=issuer,
        client_id=client_id,
        client_secret=lire(ENV_CLIENT_SECRET),
        redirect_url=redirect_url,
        admin_group=lire(ENV_ADMIN_GROUP),
        enabled=True,
    )


def configuration_fournisseur(config) -> dict | None:
    """Document de découverte OIDC, mis en cache mémoire, ou ``None``.

    L'échec est mémorisé quelques secondes : un fournisseur injoignable ne bloque
    jamais l'appelant et n'est pas interrogé à chaque requête.
    """
    if not _actif(config):
        return None

    issuer = _normaliser_issuer(config.issuer)
    with _LOCK:
        entree = _CACHE_DECOUVERTE.get(issuer)
        if entree is not None and _horloge() < entree[0]:
            return entree[1]

    statut, charge = _requete_json(
        "GET", f"{issuer}{CHEMIN_DECOUVERTE}", timeout=DELAI_HTTP
    )
    document = None
    if statut is not None and charge is not None:
        document = _valider_decouverte(charge, issuer)

    duree = DUREE_CACHE_DECOUVERTE if document is not None else DUREE_CACHE_ECHEC
    with _LOCK:
        _CACHE_DECOUVERTE[issuer] = (_horloge() + duree, document)
    return document


def _valider_decouverte(charge: Mapping, issuer: str) -> dict | None:
    if _normaliser_issuer(charge.get("issuer")) != issuer:
        logger.warning("OIDC : découverte ignorée, émetteur incohérent")
        return None
    for cle in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not _url_http(charge.get(cle)):
            logger.warning("OIDC : découverte ignorée, %s invalide", cle)
            return None

    document = {
        "issuer": issuer,
        "authorization_endpoint": _texte(charge.get("authorization_endpoint")),
        "token_endpoint": _texte(charge.get("token_endpoint")),
        "jwks_uri": _texte(charge.get("jwks_uri")),
        "end_session_endpoint": _texte(charge.get("end_session_endpoint")),
    }
    return document


def _point_de_terminaison(config: OidcConfig, cle: str, chemin: str) -> str:
    """Endpoint issu de la découverte, ou chemin Keycloak standard en repli."""
    document = configuration_fournisseur(config)
    if document and document.get(cle):
        return document[cle]
    return f"{_normaliser_issuer(config.issuer)}{chemin}"


def reinitialiser_caches() -> None:
    """Vide les caches mémoire (utile aux tests et après un changement de config)."""
    with _LOCK:
        _CACHE_DECOUVERTE.clear()
        _CACHE_JWKS.clear()


# ═══════════════════════════════════════════════════════════════════════════════
#  PKCE ET URL DU FOURNISSEUR
# ═══════════════════════════════════════════════════════════════════════════════

def defi_pkce(code_verifier: str) -> str | None:
    """Défi S256 : base64url(SHA-256(verifier)), sans remplissage."""
    if not isinstance(code_verifier, str) or not code_verifier:
        return None
    return _b64url_encodage(hashlib.sha256(code_verifier.encode("ascii")).digest())


def creer_pkce(longueur: int = 64) -> tuple[str, str]:
    """Génère un couple ``(code_verifier, code_challenge)`` pour PKCE S256."""
    longueur = max(43, min(128, int(longueur)))
    verifier = secrets.token_urlsafe(longueur)[:longueur]
    return verifier, defi_pkce(verifier)


def url_autorisation(config, state, code_challenge) -> str | None:
    """URL d'autorisation du fournisseur, avec PKCE S256."""
    if not _actif(config):
        return None
    if not _texte(state) or not _texte(code_challenge):
        logger.warning("OIDC : state ou défi PKCE manquant")
        return None

    parametres = {
        "response_type": "code",
        "client_id": config.client_id,
        "redirect_uri": config.redirect_url,
        "scope": SCOPE_PAR_DEFAUT,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": METHODE_PKCE,
    }
    return (
        f"{_point_de_terminaison(config, 'authorization_endpoint', CHEMIN_AUTORISATION)}"
        f"?{urlencode(parametres)}"
    )


def url_deconnexion(config, id_token_hint=None, post_logout_redirect_uri=None) -> str | None:
    """URL de déconnexion du fournisseur.

    Les paramètres facultatifs ne sont ajoutés que s'ils sont fournis : l'URL de
    retour après déconnexion doit être enregistrée chez le fournisseur.
    """
    if not _actif(config):
        return None

    parametres = {"client_id": config.client_id}
    if _texte(id_token_hint):
        parametres["id_token_hint"] = id_token_hint
    if _texte(post_logout_redirect_uri):
        parametres["post_logout_redirect_uri"] = post_logout_redirect_uri

    return (
        f"{_point_de_terminaison(config, 'end_session_endpoint', CHEMIN_DECONNEXION)}"
        f"?{urlencode(parametres)}"
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  ÉCHANGE DU CODE
# ═══════════════════════════════════════════════════════════════════════════════

def echanger_code(config, code, code_verifier) -> Jetons | None:
    """Échange un code d'autorisation contre des jetons.

    Toute erreur (réseau, HTTP, réponse incomplète) est journalisée et renvoie
    ``None`` : aucune exception ne remonte vers une route.
    """
    if not _actif(config):
        return None
    if not _texte(code) or not _texte(code_verifier):
        logger.warning("OIDC : code ou verifier PKCE manquant")
        return None

    donnees = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": config.redirect_url,
        "client_id": config.client_id,
        "code_verifier": code_verifier,
    }
    if config.client_secret:
        donnees["client_secret"] = config.client_secret

    url = _point_de_terminaison(config, "token_endpoint", CHEMIN_JETON)
    statut, charge = _requete_json("POST", url, donnees=donnees, timeout=DELAI_HTTP)
    if statut is None:
        logger.warning("OIDC : échange de code impossible, fournisseur injoignable")
        return None
    if statut >= 400 or not isinstance(charge, Mapping):
        logger.warning("OIDC : échange de code refusé (HTTP %s)", statut)
        return None

    access_token = _texte(charge.get("access_token"))
    id_token = _texte(charge.get("id_token"))
    if not access_token or not id_token:
        logger.warning("OIDC : réponse de jeton incomplète")
        return None

    try:
        expire_dans = int(charge.get("expires_in") or 0)
    except (TypeError, ValueError):
        expire_dans = 0

    return Jetons(
        access_token=access_token,
        refresh_token=_texte(charge.get("refresh_token")),
        id_token=id_token,
        type_jeton=_texte(charge.get("token_type")) or "Bearer",
        expire_dans=expire_dans,
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  VÉRIFICATION DU ID TOKEN
# ═══════════════════════════════════════════════════════════════════════════════

def verifier_id_token(config, id_token, maintenant=None) -> dict | None:
    """Vérifie un ID token RS256 et renvoie ses revendications, ou ``None``.

    Contrôles : signature via le JWKS (rotation par ``kid``), ``iss``, ``aud``,
    ``exp`` et, s'il est présent, ``nbf``. ``maintenant`` (epoch) n'est utile
    qu'aux tests.
    """
    if not _actif(config):
        return None
    if not isinstance(id_token, str):
        return None

    parties = id_token.split(".")
    if len(parties) != 3:
        logger.warning("OIDC : ID token refusé (format invalide)")
        return None

    entete = _json_base64url(parties[0])
    revendications = _json_base64url(parties[1])
    if entete is None or revendications is None:
        logger.warning("OIDC : ID token refusé (format invalide)")
        return None
    if entete.get("alg") != ALGORITHME:
        logger.warning("OIDC : ID token refusé (algorithme non accepté)")
        return None

    cle = _cle_de_signature(config, entete.get("kid"))
    if cle is None:
        logger.warning("OIDC : ID token refusé (clé de signature inconnue)")
        return None
    if not _signature_valide(parties, cle):
        logger.warning("OIDC : ID token refusé (signature invalide)")
        return None

    if _normaliser_issuer(revendications.get("iss")) != _normaliser_issuer(config.issuer):
        logger.warning("OIDC : ID token refusé (émetteur inattendu)")
        return None

    audiences = revendications.get("aud")
    if isinstance(audiences, str):
        audiences = [audiences]
    if not isinstance(audiences, list) or config.client_id not in audiences:
        logger.warning("OIDC : ID token refusé (audience inattendue)")
        return None

    instant = _horloge() if maintenant is None else float(maintenant)
    expiration = _entier(revendications.get("exp"))
    if expiration is None:
        logger.warning("OIDC : ID token refusé (expiration absente)")
        return None
    if instant > expiration + TOLERANCE_HORLOGE:
        logger.warning("OIDC : ID token refusé (jeton expiré)")
        return None

    pas_avant = _entier(revendications.get("nbf"))
    if pas_avant is not None and instant + TOLERANCE_HORLOGE < pas_avant:
        logger.warning("OIDC : ID token refusé (jeton pas encore valide)")
        return None

    return dict(revendications)


def _entier(valeur) -> int | None:
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, int):
        return valeur
    if isinstance(valeur, float):
        return int(valeur)
    if isinstance(valeur, str) and valeur.strip().isdigit():
        return int(valeur.strip())
    return None


def _charger_jwks(config: OidcConfig, forcer: bool = False) -> tuple | None:
    """Clés RSA du JWKS (cache mémoire), ou ``None`` si indisponible."""
    issuer = _normaliser_issuer(config.issuer)
    if not forcer:
        with _LOCK:
            entree = _CACHE_JWKS.get(issuer)
            if entree is not None and _horloge() < entree[0]:
                return entree[1]

    url = _point_de_terminaison(config, "jwks_uri", CHEMIN_CLEFS)
    statut, charge = _requete_json("GET", url, timeout=DELAI_HTTP)
    brutes = charge.get("keys") if isinstance(charge, Mapping) else None
    if not isinstance(brutes, list):
        brutes = []
    cles = tuple(
        cle
        for cle in (_analyser_jwk(jwk) for jwk in brutes)
        if cle is not None
    )

    if not cles:
        with _LOCK:
            _CACHE_JWKS[issuer] = (_horloge() + DUREE_CACHE_ECHEC, None)
        return None

    with _LOCK:
        _CACHE_JWKS[issuer] = (_horloge() + DUREE_CACHE_JWKS, cles)
    return cles


def _analyser_jwk(jwk) -> tuple | None:
    """Convertit une JWK RSA en ``(kid, modulus, exposant, taille)``."""
    if not isinstance(jwk, Mapping):
        return None
    if jwk.get("kty") != "RSA":
        return None
    if jwk.get("use") not in (None, "sig"):
        return None
    if jwk.get("alg") not in (None, ALGORITHME):
        return None

    modulus = _entier_base64url(jwk.get("n"))
    exposant = _entier_base64url(jwk.get("e"))
    if modulus is None or exposant is None:
        return None
    if modulus <= 0 or exposant < 3 or exposant % 2 == 0:
        return None

    taille = (modulus.bit_length() + 7) // 8
    if taille < _TAILLE_MINIMALE_CLE:
        return None
    return (jwk.get("kid"), modulus, exposant, taille)


def _cle_de_signature(config: OidcConfig, kid) -> tuple | None:
    """Sélectionne la clé du ``kid``, avec un rafraîchissement en cas de rotation."""
    cles = _charger_jwks(config)
    if cles is None:
        return None
    cle = _selectionner_cle(cles, kid)
    if cle is not None:
        return cle

    # Rotation : le JWKS en cache ne connaît pas ce kid, on le recharge une fois.
    cles = _charger_jwks(config, forcer=True)
    return _selectionner_cle(cles, kid)


def _selectionner_cle(cles, kid):
    if not cles:
        return None
    if isinstance(kid, str) and kid:
        for cle in cles:
            if cle[0] == kid:
                return cle
        return None
    return cles[0] if len(cles) == 1 else None


def _signature_valide(parties, cle) -> bool:
    """Vérifie une signature RS256 (PKCS#1 v1.5, SHA-256) sans dépendance."""
    _, modulus, exposant, taille = cle
    try:
        signature = _b64url_vers_octets(parties[2])
    except ValueError:
        return False
    if len(signature) != taille:
        return False

    valeur = int.from_bytes(signature, "big")
    if valeur <= 0 or valeur >= modulus:
        return False

    dechiffre = pow(valeur, exposant, modulus).to_bytes(taille, "big")
    digest = hashlib.sha256(f"{parties[0]}.{parties[1]}".encode("ascii")).digest()
    rembourrage = taille - len(_PREFIXE_DIGEST_SHA256) - len(digest) - 3
    if rembourrage < 8:
        return False
    attendu = (
        b"\x00\x01"
        + b"\xff" * rembourrage
        + b"\x00"
        + _PREFIXE_DIGEST_SHA256
        + digest
    )
    return hmac.compare_digest(dechiffre, attendu)


# ═══════════════════════════════════════════════════════════════════════════════
#  IDENTITÉ
# ═══════════════════════════════════════════════════════════════════════════════

def identite_depuis_revendications(claims, config) -> dict | None:
    """Mappe les revendications vérifiées vers l'identité FabSuite.

    Renvoie ``{sub, nom, email, groupes, est_admin}`` ou ``None`` sans ``sub``.
    ``est_admin`` est vrai seulement si ``FABSUITE_OIDC_ADMIN_GROUP`` est défini
    et présent dans les groupes.
    """
    if not _actif(config) or not isinstance(claims, Mapping):
        return None

    sub = _texte(claims.get("sub"))
    if not sub:
        return None

    groupes = claims.get("groups")
    if isinstance(groupes, str):
        groupes = [groupes]
    if not isinstance(groupes, list):
        groupes = []
    groupes = [groupe.strip() for groupe in groupes if isinstance(groupe, str) and groupe.strip()]

    nom = (
        _texte(claims.get("name"))
        or _texte(claims.get("preferred_username"))
        or sub
    )
    est_admin = bool(config.admin_group) and config.admin_group in groupes

    return {
        "sub": sub,
        "nom": nom,
        "email": _texte(claims.get("email")),
        "groupes": groupes,
        "est_admin": est_admin,
    }
