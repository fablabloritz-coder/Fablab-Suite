"""Keycloak de la FabLab Suite, installe et pilote par le centre de controle.

Le module installe Keycloak dans des conteneurs dedies (Keycloak + PostgreSQL),
cree le realm ``fabsuite`` avec un client par application, genere les secrets
et les conserve dans ``keycloak/config.json`` (0600), branche les cinq
applications sur le realm local et expose des actions simples au helper
``fabsuite-ubuntu.sh`` et au GUI.

Regles :

- les volumes Docker ``keycloak_db`` et ``keycloak_data`` survivent aux mises a
  jour ; le realm et les comptes vivent dans PostgreSQL ;
- le mot de passe du compte administrateur partage n'est jamais ecrit sur le
  disque : il est genere, envoye a Keycloak, puis rendu une seule fois ;
- le compte administrateur technique de la console est conserve dans
  ``config.json`` (0600), comme les secrets des clients ;
- la bascule vers un Keycloak existant enregistre URL, realm, client et secret
  (le secret n'est jamais rendu ensuite) ;
- toute sortie se termine par une ligne ``[keycloak] JSON: {...}`` lisible par
  le GUI. Codes de sortie : 0 ok, 2 Docker/arguments/config impossible, 1 echec.

Usage :
    python3 fabsuite_keycloak.py status
    python3 fabsuite_keycloak.py install|reinstall|start|stop|repair
    python3 fabsuite_keycloak.py reset-password
    python3 fabsuite_keycloak.py console-password
    python3 fabsuite_keycloak.py console-reset-password
    python3 fabsuite_keycloak.py backup-export [--dest DIR]
    python3 fabsuite_keycloak.py restore --from DIR
    python3 fabsuite_keycloak.py update [--version 26.0]
    python3 fabsuite_keycloak.py logs [--lines 60]
    python3 fabsuite_keycloak.py external --url URL --realm REALM \
        --client-id ID --secret-stdin
    python3 fabsuite_keycloak.py app-env --issuer http://192.168.1.65:8080/realms/fabsuite
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import fabsuite_adresses as adresses
except ImportError:  # pragma: no cover - module lance seul
    adresses = None

REALM_DEFAUT = "fabsuite"
LOCALES_REALM = ("fr",)
LANGUE_REALM = "fr"
SEPARATEUR_DECONNEXION = "##"
SERVICE_KC = "keycloak"
SERVICE_DB = "keycloak-db"
CONTAINER_KC = "fabsuite-keycloak"
CONTAINER_DB = "fabsuite-keycloak-db"
IMAGE_KC_DEFAUT = "quay.io/keycloak/keycloak:26.0"
IMAGE_DB_DEFAUT = "postgres:16-alpine"
PORT_DEFAUT = "8080"
PROJET_COMPOSE = "fabsuite-keycloak"
RESEAU_DOCKER = "fabsuite"
VOLUME_DB = "keycloak_db"
VOLUME_DATA = "keycloak_data"
COMPOSE_KEYCLOAK_FILE = "docker-compose.keycloak.yml"
ADMIN_CONSOLE_DEFAUT = "kcadmin"
ADMIN_PARTAGE = "admin"
ADMIN_EMAIL = "admin@fabsuite.local"
CHEMIN_RETOUR = "/oidc/callback"
CONFIG_FILE = "config.json"
REALM_FILE = "realm-export.json"
BACKUP_DIR = "backup"
APPS_BRANCHEES = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
APPS_ENV_PREFIXES = {
    "fabhome": "FABHOME",
    "fabtrack": "FABTRACK",
    "pretgo": "PRETGO",
    "fabboard": "FABBOARD",
    "fabinventory": "FABINVENTORY",
}
NOMS_APPLICATIONS = {
    "fabhome": "FabHome",
    "fabtrack": "FabTrack",
    "pretgo": "PretGo",
    "fabboard": "FabBoard",
    "fabinventory": "FabInventory",
}
APP_PORTS = (
    ("fabhome", "FABHOME_PORT", "3001"),
    ("fabtrack", "FABTRACK_PORT", "5555"),
    ("pretgo", "PRETGO_PORT", "5000"),
    ("fabboard", "FABBOARD_PORT", "5580"),
    ("fabinventory", "FABINVENTORY_PORT", "5590"),
)
ENV_KEYS = (
    "KEYCLOAK_IMAGE",
    "KEYCLOAK_DB_IMAGE",
    "KEYCLOAK_PORT",
    "KEYCLOAK_DB_NAME",
    "KEYCLOAK_DB_USER",
    "KEYCLOAK_DB_PASSWORD",
    "KEYCLOAK_ADMIN_USERNAME",
    "KEYCLOAK_ADMIN_PASSWORD",
    # Nom public du realm fabsuite (KC_HOSTNAME, issuer OIDC et endpoints).
    "KEYCLOAK_HOSTNAME",
    # Adresse locale de la console d'administration (KC_HOSTNAME_ADMIN).
    "KEYCLOAK_HOSTNAME_ADMIN",
    # Dernière valeur dérivée automatiquement : permet de distinguer une
    # surcharge manuelle de l'adresse locale et de suivre un changement d'IP.
    "KEYCLOAK_HOSTNAME_ADMIN_AUTO",
    "KEYCLOAK_REALM",
)


# Fichier compose autonome de Keycloak, pose par le module quand il manque ou
# quand il ne declare pas les services keycloak et keycloak-db. Meme contenu
# que keycloak/docker-compose.keycloak.yml dans le depot.
COMPOSE_KEYCLOAK_CONTENU = """# ═══════════════════════════════════════════════════════════════
#  FabLab Suite — Keycloak et sa base PostgreSQL dédiée
# ═══════════════════════════════════════════════════════════════
# Fichier compose autonome de Keycloak, indépendant du
# docker-compose.yml de la suite. Il fonctionne sur un serveur stable
# comme bêta, même quand le compose de la suite ne connaît pas encore
# les services Keycloak.
#
# Piloté uniquement par fabsuite_keycloak.py (carte « Connexion
# (Keycloak) » du centre de contrôle). Projet compose distinct
# (fabsuite-keycloak) pour ne jamais toucher aux conteneurs des cinq
# applications. Noms de conteneurs, réseau et volumes restent ceux
# de la suite :
#   - réseau Docker : fabsuite
#   - volumes nommés : keycloak_db, keycloak_data (ou noms repris d'une
#     installation beta existante via keycloak/.env)
#   - conteneurs : fabsuite-keycloak-db, fabsuite-keycloak
# Les volumes survivent aux mises à jour et aux réinstallations.

name: fabsuite-keycloak

services:
  keycloak-db:
    image: ${KEYCLOAK_DB_IMAGE:-postgres:16-alpine}
    container_name: fabsuite-keycloak-db
    profiles: ["keycloak"]
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${KEYCLOAK_DB_NAME:-keycloak}
      POSTGRES_USER: ${KEYCLOAK_DB_USER:-keycloak}
      POSTGRES_PASSWORD: ${KEYCLOAK_DB_PASSWORD:-keycloak}
    volumes:
      - keycloak_db:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 10
    security_opt:
      - no-new-privileges:${FABSUITE_NO_NEW_PRIVILEGES:-true}
    pids_limit: 256
    mem_limit: "${KEYCLOAK_DB_MEM_LIMIT:-256m}"
    logging:
      driver: json-file
      options:
        max-size: "20m"
        max-file: "2"
    networks:
      - fabsuite

  keycloak:
    image: ${KEYCLOAK_IMAGE:-quay.io/keycloak/keycloak:26.0}
    container_name: fabsuite-keycloak
    profiles: ["keycloak"]
    restart: unless-stopped
    depends_on:
      keycloak-db:
        condition: service_healthy
    command:
      - start-dev
      - --http-port=8080
      - --hostname-strict=false
    ports:
      - "${KEYCLOAK_BIND_IP:-0.0.0.0}:${KEYCLOAK_PORT:-8080}:8080"
    environment:
      KC_DB: postgres
      KC_DB_URL_HOST: keycloak-db
      KC_DB_URL_DATABASE: ${KEYCLOAK_DB_NAME:-keycloak}
      KC_DB_USERNAME: ${KEYCLOAK_DB_USER:-keycloak}
      KC_DB_PASSWORD: ${KEYCLOAK_DB_PASSWORD:-keycloak}
      KC_BOOTSTRAP_ADMIN_USERNAME: ${KEYCLOAK_ADMIN_USERNAME:-kcadmin}
      KC_BOOTSTRAP_ADMIN_PASSWORD: ${KEYCLOAK_ADMIN_PASSWORD:-keycloak}
      KEYCLOAK_ADMIN: ${KEYCLOAK_ADMIN_USERNAME:-kcadmin}
      KEYCLOAK_ADMIN_PASSWORD: ${KEYCLOAK_ADMIN_PASSWORD:-keycloak}
      KC_HTTP_ENABLED: "true"
      KC_PROXY_HEADERS: xforwarded
      # Nom public du realm (issuer OIDC et endpoints) et adresse locale de la
      # console : le reverse proxy termine HTTPS et transmet X-Forwarded-*.
      KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}
      KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}
      TZ: ${TZ:-Europe/Paris}
    volumes:
      - keycloak_data:/opt/keycloak/data
    security_opt:
      - no-new-privileges:${FABSUITE_NO_NEW_PRIVILEGES:-true}
    pids_limit: 512
    mem_limit: "${KEYCLOAK_MEM_LIMIT:-768m}"
    logging:
      driver: json-file
      options:
        max-size: "20m"
        max-file: "2"
    networks:
      - fabsuite

networks:
  fabsuite:
    name: fabsuite
    external: true

volumes:
  # Noms explicites : keycloak_db et keycloak_data par defaut. Si une
  # installation beta existante utilisait des volumes prefixes par l'ancien
  # projet compose, le module renseigne KEYCLOAK_DB_VOLUME et
  # KEYCLOAK_DATA_VOLUME dans keycloak/.env pour retrouver ses donnees.
  keycloak_db:
    name: ${KEYCLOAK_DB_VOLUME:-keycloak_db}
  keycloak_data:
    name: ${KEYCLOAK_DATA_VOLUME:-keycloak_data}
"""


class KeycloakError(RuntimeError):
    """Erreur lisible ; ``code`` est le code de sortie a rendre."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def compose_contient_services(texte: str) -> bool:
    """Vrai si le compose declare les deux services Keycloak attendus."""
    contenu = str(texte or "")
    return bool(
        re.search(r"(?m)^\s{2}keycloak-db:\s*$", contenu)
        and re.search(r"(?m)^\s{2}keycloak:\s*$", contenu)
    )


def compose_keycloak_a_jour(texte: str) -> bool:
    """Vrai si le compose porte le nom public et l'adresse locale de console.

    Le nom public vient de ``KEYCLOAK_HOSTNAME`` (déduit du domaine réglé dans
    le lanceur) : Keycloak annonce alors les endpoints OIDC et les jetons sur
    l'URL publique derrière le reverse proxy. ``KC_HOSTNAME_ADMIN`` garde la
    console d'administration sur l'adresse locale du serveur.
    """
    contenu = str(texte or "")
    if not compose_contient_services(contenu):
        return False
    return bool(
        re.search(r"(?m)^\s*KC_HOSTNAME:\s*\$\{KEYCLOAK_HOSTNAME:-\}\s*$", contenu)
        and re.search(
            r"(?m)^\s*KC_HOSTNAME_ADMIN:\s*\$\{KEYCLOAK_HOSTNAME_ADMIN:-\}\s*$",
            contenu,
        )
        and re.search(r"(?m)^\s*KC_PROXY_HEADERS:\s*xforwarded\s*$", contenu)
    )


# ─── Fonctions pures ────────────────────────────────────────────────────────


def generer_secret() -> str:
    return secrets.token_hex(24)


def generer_mot_de_passe() -> str:
    return secrets.token_urlsafe(18)


def lire_env(chemin: Path) -> dict[str, str]:
    valeurs: dict[str, str] = {}
    try:
        texte = chemin.read_text(encoding="utf-8")
    except OSError:
        return valeurs
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        cle = cle.strip().removeprefix("export ").strip()
        valeur = valeur.strip().strip('"').strip("'")
        if cle:
            valeurs[cle] = valeur
    return valeurs


def ecrire_env(chemin: Path, valeurs: dict[str, str]) -> None:
    """Met a jour les cles Keycloak sans toucher aux autres lignes."""
    try:
        lignes = chemin.read_text(encoding="utf-8").splitlines()
    except OSError:
        lignes = []
    restantes = dict(valeurs)
    resultat: list[str] = []
    for ligne in lignes:
        brute = ligne.strip()
        cle = ""
        if brute and not brute.startswith("#") and "=" in brute:
            cle = brute.split("=", 1)[0].strip().removeprefix("export ").strip()
        if cle in restantes:
            resultat.append(f"{cle}={restantes.pop(cle)}")
        else:
            resultat.append(ligne)
    for cle, valeur in restantes.items():
        resultat.append(f"{cle}={valeur}")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(chemin.suffix + ".tmp")
    tmp.write_text("\n".join(resultat) + "\n", encoding="utf-8")
    os.replace(tmp, chemin)


def url_retour_oidc_publique(
    app_id: str, domaine: str, chemin: str = CHEMIN_RETOUR
) -> str:
    """URL de retour HTTPS publique, même sans module ``fabsuite_adresses``.

    Le repli reprend exactement la normalisation de
    ``fabsuite_adresses.url_retour_oidc`` (schéma, port, chemin et préfixe
    ``fabsuite.`` retirés) pour produire la même URL que la source unique.
    """
    if adresses is not None:
        return adresses.url_retour_oidc(app_id, domaine, chemin)
    base = str(domaine or "").strip().lower()
    if "://" in base:
        base = base.split("://", 1)[1]
    for separateur in ("/", "?", "#", ":"):
        base = base.split(separateur, 1)[0]
    base = base.rstrip(".")
    if not base or len(base) > 253:
        return ""
    libelles = base.split(".")
    if len(libelles) < 2 or all(l.isdigit() for l in libelles):
        return ""
    if not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", l) for l in libelles
    ):
        return ""
    if base == "fabsuite" or base.startswith("fabsuite."):
        base = base[len("fabsuite"):].lstrip(".")
    if not base:
        return ""
    nom = base if base == app_id or base.startswith(app_id + ".") else f"{app_id}.{base}"
    suffixe = "/" + str(chemin or "").lstrip("/") if chemin else ""
    return f"https://{nom}{suffixe}"


def urls_retour(env: dict[str, str]) -> dict[str, list[str]]:
    """URL de retour OIDC par client : HTTP local et HTTPS si domaine reglé."""
    resultat: dict[str, list[str]] = {}
    domaine = env.get("FABSUITE_DOMAINE", "") or env.get("TLS_DOMAIN", "")
    for app_id, variable, defaut in APP_PORTS:
        port = (env.get(variable) or defaut).strip()
        uris = [
            f"http://localhost:{port}{CHEMIN_RETOUR}",
            f"http://127.0.0.1:{port}{CHEMIN_RETOUR}",
        ]
        for cle_hote in ("TLS_HOST", "FABSUITE_LOCAL_IP"):
            hote_local = (env.get(cle_hote) or "").strip()
            if hote_local and hote_local.lower() not in ("localhost", "127.0.0.1"):
                uri_hote = f"http://{hote_local}:{port}{CHEMIN_RETOUR}"
                if uri_hote not in uris:
                    uris.append(uri_hote)
        if domaine:
            publique = url_retour_oidc_publique(app_id, domaine, CHEMIN_RETOUR)
            if publique and publique not in uris:
                uris.append(publique)
        resultat[app_id] = uris
    return resultat


def _origine_application(uri: str) -> str:
    """Origine (schéma + hôte + port) d'une URL, ou chaîne vide."""
    try:
        parties = urllib.parse.urlsplit(str(uri or "").strip())
    except ValueError:
        return ""
    if parties.scheme not in ("http", "https") or not parties.netloc:
        return ""
    return f"{parties.scheme}://{parties.netloc}/"


def _origines_depuis_uris(uris) -> list[str]:
    """Origines dédupliquées d'une liste d'URL (retour ou déconnexion)."""
    origines: list[str] = []
    for uri in uris or []:
        if not isinstance(uri, str):
            continue
        origine = _origine_application(uri)
        if origine and origine not in origines:
            origines.append(origine)
    return origines


def urls_deconnexion(env: dict[str, str]) -> dict[str, list[str]]:
    """URL de retour après déconnexion fournisseur, par client.

    Mêmes origines que les URL de retour OIDC (locales et HTTPS publique),
    sans le chemin ``/oidc/callback``.
    """
    resultat: dict[str, list[str]] = {}
    for app_id, uris in urls_retour(env).items():
        resultat[app_id] = _origines_depuis_uris(uris)
    return resultat


def domaine_public(env: dict[str, str]) -> str:
    return (env.get("FABSUITE_DOMAINE", "") or env.get("TLS_DOMAIN", "")).strip()


def hostname_public_keycloak(env: dict[str, str]) -> str:
    """Base publique de Keycloak (KC_HOSTNAME et issuer OIDC), ou chaine vide.

    Elle est déduite du domaine réglé dans le lanceur (``FABSUITE_DOMAINE`` ou
    ``TLS_DOMAIN``). Keycloak l'utilise comme nom public derrière le reverse
    proxy et le realm fabsuite garde le même ``frontendUrl``.
    """
    domaine = domaine_public(env)
    return f"https://keycloak.{domaine}" if domaine else ""


def _ip_locale_serveur() -> str:
    """Adresse IP locale du serveur, sans émettre de paquet réseau."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sonde:
            sonde.connect(("192.0.2.1", 80))
            adresse = str(sonde.getsockname()[0] or "").strip()
        if adresse and not adresse.startswith("127."):
            return adresse
    except OSError:
        pass
    return ""


def _est_hote_local(hote: str) -> bool:
    """Vrai si l'hôte désigne la machine locale, jamais un domaine public."""
    texte = str(hote or "").strip().lower().rstrip(".")
    if not texte:
        return False
    if texte in ("localhost", "127.0.0.1", "::1"):
        return True
    if texte.startswith("[") and texte.endswith("]"):
        texte = texte[1:-1]
    try:
        ipaddress.ip_address(texte)
        return True
    except ValueError:
        pass
    if "." not in texte:
        return True
    return texte.endswith((".local", ".lan", ".home", ".internal", ".localdomain"))


def _hote_local_applications(env: dict[str, str], hote_issuer: str = "") -> str:
    """Hôte local des applications pour les URL de retour OIDC.

    Ordre : hôte local de l'émetteur (essai par IP ou nom du serveur),
    ``FABSUITE_LOCAL_IP`` déjà réglé, ``TLS_HOST`` local, puis IP locale du
    serveur. Un émetteur Keycloak public n'est jamais retenu comme hôte des
    applications.
    """
    issu = str(hote_issuer or "").strip()
    if (
        issu
        and issu.lower() not in ("localhost", "127.0.0.1", "::1")
        and _est_hote_local(issu)
    ):
        return issu
    candidat = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    if _est_hote_local(candidat):
        return candidat
    tls = str(env.get("TLS_HOST") or "").strip().lower().rstrip(".")
    if _est_hote_local(tls):
        return tls
    ip = _ip_locale_serveur()
    if ip:
        return ip
    if issu and _est_hote_local(issu):
        return issu
    return "localhost"


def _hote_pour_url(hote: str) -> str:
    """Hote pret pour une URL (IPv6 entre crochets)."""
    texte = str(hote or "").strip()
    if ":" in texte and not (texte.startswith("[") and texte.endswith("]")):
        return f"[{texte}]"
    return texte


def _config_hote_applications(
    env: dict[str, str], hote_issuer: str, domaine: str
) -> tuple[str, str]:
    """Hote des applications et valeur de FABSUITE_LOCAL_IP.

    Retourne ``("", "")`` en mode domaine public (les retours passent par
    HTTPS), ``127.0.0.1`` en mode local seulement, et l'hote local du serveur
    sinon. ``FABSUITE_LOCAL_IP`` ne recoit jamais un domaine public.
    """
    if domaine:
        return "", ""
    exposition = str(env.get("FABSUITE_EXPOSITION") or "").strip().lower()
    if exposition == "local-only":
        return "127.0.0.1", ""
    hote = _hote_local_applications(env, hote_issuer)
    if not _est_hote_local(hote) or hote.lower() in ("localhost", "127.0.0.1", "::1"):
        return hote, ""
    return hote, hote


def _hote_admin_derive(env: dict[str, str]) -> str:
    """Hôte local de la console, sans la surcharge manuelle.

    Ordre : ``FABSUITE_LOCAL_IP``, IP locale du serveur, puis ``TLS_HOST``
    seulement s'il désigne un hôte local (IP ou nom court), jamais un nom
    public. Retourne une chaîne vide si aucun hôte local n'est disponible.
    """
    candidat = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    if (
        candidat
        and _est_hote_local(candidat)
        and candidat.lower() not in ("localhost", "127.0.0.1", "::1")
    ):
        return candidat
    hote = _ip_locale_serveur()
    if hote:
        return hote
    tls = str(env.get("TLS_HOST") or "").strip()
    if not tls or tls.lower() in ("localhost", "127.0.0.1"):
        return ""
    if "." not in tls:
        return tls
    try:
        socket.inet_aton(tls)
    except OSError:
        return ""
    return tls


def hostname_admin_keycloak(env: dict[str, str]) -> str:
    """Adresse locale de la console d'administration (KC_HOSTNAME_ADMIN).

    Elle n'est réglée que lorsqu'un nom public existe : sans nom public,
    Keycloak suit l'adresse de la requête et la console reste dynamique.
    Une surcharge manuelle ``KEYCLOAK_HOSTNAME_ADMIN`` (URL http(s) différente
    de la dernière valeur dérivée ``KEYCLOAK_HOSTNAME_ADMIN_AUTO``) est
    conservée ; sinon l'adresse est recalculée depuis l'hôte local pour suivre
    un changement de ``FABSUITE_LOCAL_IP`` ou d'IP du serveur.
    """
    if not hostname_public_keycloak(env):
        return ""
    explicite = str(env.get("KEYCLOAK_HOSTNAME_ADMIN") or "").strip().rstrip("/")
    auto = str(env.get("KEYCLOAK_HOSTNAME_ADMIN_AUTO") or "").strip().rstrip("/")
    if explicite.startswith(("http://", "https://")) and explicite != auto:
        return explicite
    hote = _hote_admin_derive(env)
    if not hote:
        return ""
    port = str(env.get("KEYCLOAK_PORT") or PORT_DEFAUT).strip()
    return f"http://{hote}:{port}"


# ─── Acces reseau (injectable pour les tests) ───────────────────────────────


def _http_urllib(
    method: str, url: str, headers: dict[str, str] | None = None, data=None
) -> tuple[int, object]:
    corps = None
    entetes = dict(headers or {})
    if data is not None:
        if isinstance(data, (dict, list)):
            corps = json.dumps(data).encode("utf-8")
            entetes.setdefault("Content-Type", "application/json")
        elif isinstance(data, str):
            corps = data.encode("utf-8")
        else:
            corps = data
    requete = urllib.request.Request(url, data=corps, method=method, headers=entetes)
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            brut = reponse.read().decode("utf-8", "replace")
            try:
                return reponse.status, json.loads(brut) if brut else {}
            except ValueError:
                return reponse.status, brut
    except urllib.error.HTTPError as exc:
        brut = exc.read().decode("utf-8", "replace")
        try:
            contenu = json.loads(brut) if brut else {}
        except ValueError:
            contenu = brut
        return exc.code, contenu


def _sonde_http(url: str) -> bool:
    try:
        code, _ = _http_urllib("GET", url)
        return 200 <= int(code) < 400
    except Exception:
        return False


def _runner_subprocess(commande: list[str], stdin: str | None = None, cwd=None):
    try:
        processus = subprocess.run(
            commande,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=1800,
            cwd=str(cwd) if cwd else None,
        )
        return processus.returncode, (processus.stdout or "") + (processus.stderr or "")
    except FileNotFoundError:
        return 127, f"commande introuvable : {commande[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"delai depasse : {' '.join(commande[:3])}"


# ─── Gestionnaire ──────────────────────────────────────────────────────────


class GestionnaireKeycloak:
    def __init__(
        self,
        base_dir,
        env_file=None,
        runner=None,
        http=None,
        probe=None,
        sleep=None,
    ):
        self.base = Path(base_dir).expanduser().resolve()
        self.install_dir = self.base.parent
        self.env_file = Path(env_file).expanduser() if env_file else self.base / ".env"
        # Compose propre a Keycloak : jamais celui de la suite installee, qui
        # peut etre une version stable sans les services Keycloak.
        self.compose_file = self.base / COMPOSE_KEYCLOAK_FILE
        self._compose_pose = False
        self._compose_message = ""
        self.config_path = self.base / CONFIG_FILE
        self.realm_path = self.base / REALM_FILE
        self.runner = runner or _runner_subprocess
        self.http = http or _http_urllib
        self.probe = probe or _sonde_http
        self.sleep = sleep or time.sleep

    # ── Configuration ──
    def charger_config(self) -> dict:
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def sauver_config(self, config: dict) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        tmp = self.config_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.config_path)
        try:
            os.chmod(self.config_path, 0o600)
        except OSError:
            pass

    def env(self) -> dict[str, str]:
        # Fusion ordonnee : fichier explicite (--env-file), puis keycloak/.env,
        # puis .env du repertoire d'installation. Une installation beta peut
        # n'avoir que quelques cles dans keycloak/.env (noms de volumes repris)
        # et les secrets dans le .env de l'installation.
        valeurs: dict[str, str] = {}
        for candidat in (self.env_file, self.base / ".env", self.install_dir / ".env"):
            for cle, valeur in lire_env(candidat).items():
                valeurs.setdefault(cle, valeur)
        return valeurs

    def port(self) -> str:
        return (self.env().get("KEYCLOAK_PORT") or PORT_DEFAUT).strip()

    def _reset_note_compose(self) -> None:
        self._compose_pose = False
        self._compose_message = ""

    def _avec_note_compose(self, reponse: dict) -> dict:
        if self._compose_pose:
            reponse["compose_placed"] = True
            reponse["compose_file"] = str(self.compose_file)
            message = str(reponse.get("message") or "")
            reponse["message"] = (
                (self._compose_message + " " + message).strip()
                if message
                else self._compose_message
            )
        return reponse

    def _sources_compose(self) -> list[Path]:
        ici = Path(__file__).resolve().parent
        candidats = [
            ici / "keycloak" / COMPOSE_KEYCLOAK_FILE,
            ici / COMPOSE_KEYCLOAK_FILE,
            self.install_dir / "keycloak" / COMPOSE_KEYCLOAK_FILE,
            self.base / COMPOSE_KEYCLOAK_FILE,
        ]
        vus: list[Path] = []
        for candidat in candidats:
            try:
                resolu = candidat.resolve()
            except OSError:
                resolu = candidat
            if resolu not in vus:
                vus.append(resolu)
        return vus

    def assurer_compose_keycloak(self) -> Path:
        """Verifie le compose Keycloak et le pose s'il manque ou est incomplet.

        Le fichier utilise est toujours ``keycloak/docker-compose.keycloak.yml``
        dans le dossier de donnees Keycloak : il ne depend pas du
        docker-compose.yml de la suite.
        """
        destination = self.compose_file
        raison = "absent"
        if destination.is_file():
            try:
                texte = destination.read_text(encoding="utf-8")
            except OSError:
                texte = ""
            if compose_keycloak_a_jour(texte):
                return destination
            raison = (
                "obsolete (KC_HOSTNAME public impose)"
                if compose_contient_services(texte)
                else "incomplet"
            )
        contenu = ""
        destination_resolue = destination.resolve() if destination.exists() else None
        for candidat in self._sources_compose():
            if destination_resolue is not None and candidat == destination_resolue:
                continue
            try:
                if candidat.is_file():
                    texte = candidat.read_text(encoding="utf-8")
                    if compose_keycloak_a_jour(texte):
                        contenu = texte
                        break
            except OSError:
                continue
        if not contenu:
            contenu = COMPOSE_KEYCLOAK_CONTENU
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            tmp = destination.with_suffix(destination.suffix + ".tmp")
            tmp.write_text(contenu, encoding="utf-8")
            os.replace(tmp, destination)
        except OSError as exc:
            raise KeycloakError(
                f"Le fichier compose Keycloak {destination} est {raison} et "
                f"n'a pas pu etre pose : {exc}. Verifie les droits du dossier "
                f"{destination.parent}, puis relance l'installation.",
                code=2,
            ) from exc
        self._compose_pose = True
        self._compose_message = (
            f"Fichier compose Keycloak {raison} : pose dans {destination} "
            f"(services keycloak et keycloak-db)."
        )
        print(f"[keycloak] {self._compose_message}", file=sys.stderr)
        return destination

    def _assurer_reseau_fabsuite(self) -> None:
        """Le reseau fabsuite de la suite doit exister pour le compose Keycloak."""
        code, _ = self._docker("network", "inspect", RESEAU_DOCKER)
        if code == 0:
            return
        code, sortie = self._docker("network", "create", RESEAU_DOCKER)
        if code != 0:
            raise KeycloakError(
                "Reseau Docker fabsuite impossible a creer : "
                + _derniere_ligne(sortie),
                code=2,
            )

    @staticmethod
    def _message_erreur_compose(action: str, sortie: str) -> str:
        """Message clair quand le compose ne connait pas les services Keycloak."""
        bas = str(sortie or "").lower()
        if "no such service" in bas or (
            "service" in bas and "not found" in bas
        ):
            return (
                f"{action} impossible : le fichier compose Keycloak ne declare "
                "pas les services keycloak et keycloak-db. Le module a verifie "
                "et repose son propre fichier compose ; relance l'action, puis "
                "regarde le journal recent si l'erreur revient."
            )
        return f"{action} impossible : {_derniere_ligne(sortie)}"

    @staticmethod
    def _conflit_nom_conteneur(sortie: str) -> bool:
        bas = str(sortie or "").lower()
        return (
            "already in use by container" in bas
            or "container name" in bas and "conflict" in bas
            or "is already in use" in bas
        )

    def _migrer_conteneurs_keycloak(self) -> bool:
        """Retire les anciens conteneurs Keycloak d'un autre projet compose.

        Les volumes nommes keycloak_db et keycloak_data ne sont pas touches :
        les conteneurs recreees par le compose Keycloak les retrouvent.
        """
        migre = False
        anciens = []
        for nom, service in ((CONTAINER_DB, SERVICE_DB), (CONTAINER_KC, SERVICE_KC)):
            code, projet = self._docker(
                "inspect",
                "--format",
                '{{index .Config.Labels "com.docker.compose.project"}}',
                nom,
            )
            if code != 0:
                continue
            projet = str(projet or "").strip()
            if not projet or projet == PROJET_COMPOSE:
                continue
            code, service_lu = self._docker(
                "inspect",
                "--format",
                '{{index .Config.Labels "com.docker.compose.service"}}',
                nom,
            )
            if code != 0 or str(service_lu or "").strip() != service:
                continue
            anciens.append((nom, service))
        if not anciens:
            return False
        # Reprend les volumes reellement montes par les anciens conteneurs :
        # sur une installation beta, ils sont prefixes par l'ancien projet
        # compose. Les donnees restent ainsi en place.
        volumes = {}
        for nom, service in anciens:
            if service == SERVICE_DB:
                destination = "/var/lib/postgresql/data"
                cle = "KEYCLOAK_DB_VOLUME"
            else:
                destination = "/opt/keycloak/data"
                cle = "KEYCLOAK_DATA_VOLUME"
            gabarit = (
                "{{range .Mounts}}{{if eq .Destination \""
                + destination
                + "\"}}{{.Name}}{{end}}{{end}}"
            )
            code, monte = self._docker("inspect", "--format", gabarit, nom)
            nom_volume = str(monte or "").strip()
            if code == 0 and nom_volume:
                volumes[cle] = nom_volume
        if volumes:
            ecrire_env(self.env_file, volumes)
        for nom, _service in anciens:
            code, _ = self._docker("rm", "-f", nom)
            if code == 0:
                migre = True
        return migre

    def _up(self, *services: str):
        """docker compose up, avec reprise si d'anciens conteneurs bloquent."""
        self._assurer_reseau_fabsuite()
        code, sortie = self._compose("up", "-d", *services)
        if code != 0 and self._conflit_nom_conteneur(sortie):
            if self._migrer_conteneurs_keycloak():
                code, sortie = self._compose("up", "-d", *services)
        return code, sortie

    def _compose(self, *arguments: str, stdin: str | None = None):
        self.assurer_compose_keycloak()
        self._assurer_reseau_fabsuite()
        commande = ["docker", "compose", "-f", str(self.compose_file)]
        if self.env_file.is_file():
            commande += ["--env-file", str(self.env_file)]
        commande += ["--profile", "keycloak", *arguments]
        return self.runner(commande, stdin=stdin, cwd=self.install_dir)

    def _docker(self, *arguments: str):
        return self.runner(["docker", *arguments])

    def _verifier_docker(self) -> None:
        code, sortie = self._docker("info")
        if code != 0:
            detail = (sortie or "").strip().splitlines()
            raison = detail[0] if detail else "daemon injoignable"
            raise KeycloakError(
                "Docker indisponible : le daemon ne repond pas "
                f"({raison}). Verifie que Docker tourne sur le serveur, puis reessaie.",
                code=2,
            )

    # ── Etat ──
    def _compose_impose_hostname_public(self) -> bool:
        """Vrai si le compose installé n'a pas le réglage hostname attendu."""
        try:
            texte = self.compose_file.read_text(encoding="utf-8")
        except OSError:
            return False
        return compose_contient_services(texte) and not compose_keycloak_a_jour(
            texte
        )

    def _env_conteneur_keycloak(self) -> dict[str, str] | None:
        """Variables d'environnement du conteneur Keycloak, ou None s'il est absent."""
        code, sortie = self._docker(
            "inspect",
            "--format",
            "{{range .Config.Env}}{{println .}}{{end}}",
            CONTAINER_KC,
        )
        if code != 0:
            return None
        valeurs: dict[str, str] = {}
        for ligne in str(sortie or "").splitlines():
            if "=" in ligne:
                cle, valeur = ligne.split("=", 1)
                valeurs[cle.strip()] = valeur.strip()
        return valeurs

    def _configuration_a_reappliquer(self) -> bool:
        """Vrai si le compose ou le conteneur n'annonce pas l'adresse attendue."""
        if self._compose_impose_hostname_public():
            return True
        actuel = self._env_conteneur_keycloak()
        if actuel is None:
            return False
        env = self.env()
        hostname = hostname_public_keycloak(env)
        admin = hostname_admin_keycloak(env)
        kc_hostname = actuel.get("KC_HOSTNAME", "").strip().rstrip("/")
        kc_admin = actuel.get("KC_HOSTNAME_ADMIN", "").strip().rstrip("/")
        if hostname:
            if kc_hostname != hostname:
                return True
            if admin and kc_admin != admin:
                return True
            return False
        return bool(kc_hostname or kc_admin)

    @staticmethod
    def _note_console(
        env: dict[str, str], realm: str, a_reappliquer: bool, issuer_configured: str = ""
    ) -> str:
        hostname = hostname_public_keycloak(env)
        if hostname:
            issuer = f"{hostname}/realms/{realm}"
            admin = hostname_admin_keycloak(env)
            console = (
                f" Console locale : {admin}."
                if admin
                else (
                    " Hôte local non déduit : règle FABSUITE_LOCAL_IP ou "
                    "KEYCLOAK_HOSTNAME_ADMIN pour la console locale."
                )
            )
            if a_reappliquer:
                return (
                    f"Adresse publique réglée ({hostname}) : clique sur Réparer "
                    f"pour appliquer l'émetteur OIDC {issuer}.{console} Les URL "
                    "de retour HTTPS sont conservées."
                )
            return (
                f"Adresse publique réglée : Keycloak s'annonce sur {hostname} "
                f"(émetteur OIDC {issuer}).{console} Les URL de retour HTTPS "
                "sont conservées."
            )
        if issuer_configured:
            issuer = f"{issuer_configured}/realms/{realm}"
            return (
                f"Émetteur OIDC réglé depuis le centre de contrôle : {issuer}. "
                "Pour revenir à l'adresse publique du domaine, règle le domaine "
                "dans le centre de contrôle puis lance Réparer."
            )
        return (
            "Aucun domaine réglé : la console et les URL OIDC utilisent "
            "l'adresse locale du serveur."
        )

    def etat(self) -> dict:
        config = self.charger_config()
        env = self.env()
        externe = config.get("external") or {}
        if externe.get("url"):
            return {
                "etat": "pret",
                "mode": "externe",
                "installe": True,
                "console_url": externe.get("url", ""),
                "console_username": "",
                "console_password_configure": False,
                "shared_username": "",
                "realm": externe.get("realm", ""),
                "client_id": externe.get("client_id", ""),
                "secret_configure": bool(externe.get("secret")),
                "port": "",
                "version": config.get("version", ""),
                "domaine": domaine_public(env),
                "hostname_public": "",
                "hostname_admin": "",
                "issuer": "",
                "console_note": (
                    "Keycloak existant utilisé : la console est son URL publique."
                ),
                "config_a_reappliquer": False,
                "clients": [],
                "message": "Keycloak existant utilise (bascule externe).",
            }
        hostname_public = hostname_public_keycloak(env)
        realm = config.get("realm", REALM_DEFAUT)
        issuer_configured = str(config.get("issuer") or "").strip().rstrip("/")
        a_reappliquer = self._configuration_a_reappliquer()
        base_info = {
            "mode": "local",
            "installe": bool(config.get("clients")),
            "port": self.port(),
            "version": config.get("version", ""),
            "realm": realm,
            "console_url": "",
            "domaine": domaine_public(env),
            "hostname_public": hostname_public,
            "hostname_admin": hostname_admin_keycloak(env),
            "issuer_configured": issuer_configured,
            "issuer": (
                f"{hostname_public}/realms/{realm}"
                if hostname_public
                else (f"{issuer_configured}/realms/{realm}" if issuer_configured else "")
            ),
            "console_note": self._note_console(
                env, realm, a_reappliquer, issuer_configured
            ),
            "config_a_reappliquer": a_reappliquer,
            "console_username": (
                (config.get("console_admin") or {}).get("username")
                or ADMIN_CONSOLE_DEFAUT
            ),
            "console_password_configure": bool(
                (config.get("console_admin") or {}).get("password")
            ),
            "shared_username": ADMIN_PARTAGE,
            "clients": self._clients_publics(config, env),
            "message": "",
        }
        try:
            code, sortie = self._docker(
                "inspect", "--format", "{{json .State}}", CONTAINER_KC
            )
        except KeycloakError as exc:
            return {**base_info, "etat": "erreur", "message": str(exc)}
        if code != 0:
            bas = (sortie or "").lower()
            if code == 127 or "commande introuvable" in bas or any(
                marque in bas
                for marque in (
                    "cannot connect to the docker daemon",
                    "docker daemon",
                    "permission denied",
                    "connection refused",
                    "no such file or directory",
                )
            ):
                return {
                    **base_info,
                    "etat": "erreur",
                    "message": "Docker indisponible : la commande docker est absente ou le daemon ne repond pas.",
                }
            return {
                **base_info,
                "etat": "arrete",
                "message": "Keycloak n'est pas installe ou les conteneurs sont arretes.",
            }
        try:
            brut = (sortie or "").strip().splitlines()[0]
            state = json.loads(brut)
        except (ValueError, IndexError):
            return {
                **base_info,
                "etat": "erreur",
                "message": "Etat du conteneur Keycloak illisible.",
            }
        status = str(state.get("Status") or "").lower()
        if status in ("exited", "dead"):
            return {
                **base_info,
                "etat": "erreur",
                "message": "Le conteneur Keycloak est arrete en erreur.",
            }
        if status == "restarting":
            return {
                **base_info,
                "etat": "demarrage",
                "message": "Le conteneur Keycloak redemarre.",
            }
        if status != "running":
            return {
                **base_info,
                "etat": "arrete",
                "message": "Keycloak est arrete.",
            }
        if self.probe(f"{self._url_interne()}/realms/{base_info['realm']}"):
            message = "Keycloak repond."
            if hostname_public and a_reappliquer:
                message += (
                    " Le domaine est regle : clique sur Reparer pour appliquer "
                    "l'adresse publique et la console locale."
                )
            return {
                **base_info,
                "etat": "pret",
                "message": message,
            }
        return {
            **base_info,
            "etat": "demarrage",
            "message": "Keycloak demarre : le serveur n'est pas encore pret.",
        }

    def _url_interne(self) -> str:
        return f"http://127.0.0.1:{self.port()}"

    def _clients_publics(self, config: dict, env: dict) -> list[dict]:
        clients = config.get("clients") or {}
        attendus = urls_retour(env)
        attendus_deconnexion = urls_deconnexion(env)
        resultat = []
        for app_id, _, _ in APP_PORTS:
            donnes = clients.get(app_id) or {}
            resultat.append(
                {
                    "app": app_id,
                    "client_id": donnes.get("client_id", app_id),
                    "secret_configure": bool(donnes.get("secret")),
                    "redirect_uris": donnes.get("redirect_uris")
                    or attendus.get(app_id, []),
                    "post_logout_redirect_uris": donnes.get(
                        "post_logout_redirect_uris"
                    )
                    or attendus_deconnexion.get(app_id, []),
                }
            )
        return resultat

    # ── Preparation configuration ──
    def _preparer(self, version: str | None = None, reinstall: bool = False) -> dict:
        env = self.env()
        config = self.charger_config()
        if version:
            config["version"] = version
        config.setdefault("version", IMAGE_KC_DEFAUT.rsplit(":", 1)[-1])
        config["realm"] = config.get("realm") or REALM_DEFAUT
        config.pop("external", None)
        hostname_public = hostname_public_keycloak(env)
        if hostname_public:
            # Le domaine réglé dans le lanceur est la référence : un ancien
            # émetteur local enregistré lors d'un essai ne doit plus imposer
            # l'URL locale à la découverte OIDC ni aux jetons.
            if config.get("issuer") and config["issuer"] != hostname_public:
                config["issuer"] = hostname_public
        else:
            # Un émetteur public déduit du domaine ne doit pas rester bloqué
            # quand le domaine est retiré du lanceur.
            if str(config.get("issuer") or "").startswith("https://keycloak."):
                config.pop("issuer", None)
        console = config.setdefault("console_admin", {})
        console.setdefault("username", ADMIN_CONSOLE_DEFAUT)
        if not console.get("password"):
            console["password"] = generer_mot_de_passe()
        if env.get("KEYCLOAK_ADMIN_PASSWORD") and not reinstall:
            console["password"] = env["KEYCLOAK_ADMIN_PASSWORD"]
        db = config.setdefault("database", {})
        db.setdefault("name", "keycloak")
        db.setdefault("user", "keycloak")
        if not db.get("password"):
            db["password"] = env.get("KEYCLOAK_DB_PASSWORD") or generer_secret()
        clients = config.setdefault("clients", {})
        attendus = urls_retour(env)
        attendus_deconnexion = urls_deconnexion(env)
        for app_id, _, _ in APP_PORTS:
            client = clients.setdefault(app_id, {})
            client.setdefault("client_id", app_id)
            if not client.get("secret"):
                client["secret"] = generer_secret()
            # Les URL de retour déclarées pour l'hôte courant restent la base ;
            # une URL ajoutée explicitement (--redirect-url) est conservée.
            uris = list(attendus[app_id])
            for uri in client.get("redirect_uris") or []:
                if isinstance(uri, str) and uri and uri not in uris:
                    uris.append(uri)
            client["redirect_uris"] = uris
            # Les origines déjà déclarées (URL de retour, par exemple les
            # ports bêta quand le Keycloak est partagé avec le stable) restent
            # autorisées après déconnexion, en plus de l'environnement courant.
            deconnexion = list(attendus_deconnexion[app_id])
            for origine in _origines_depuis_uris(
                list(client.get("redirect_uris") or [])
                + list(client.get("post_logout_redirect_uris") or [])
            ):
                if origine not in deconnexion:
                    deconnexion.append(origine)
            client["post_logout_redirect_uris"] = deconnexion
        config["shared_admin"] = {
            "username": ADMIN_PARTAGE,
            "email": ADMIN_EMAIL,
        }
        self.sauver_config(config)
        hostname = hostname_public_keycloak(env)
        port = (env.get("KEYCLOAK_PORT") or PORT_DEFAUT).strip()
        valeurs = {
            "KEYCLOAK_IMAGE": (
                f"quay.io/keycloak/keycloak:{config['version']}"
                if config.get("version")
                else IMAGE_KC_DEFAUT
            ),
            "KEYCLOAK_DB_IMAGE": env.get("KEYCLOAK_DB_IMAGE") or IMAGE_DB_DEFAUT,
            "KEYCLOAK_PORT": port,
            "KEYCLOAK_DB_NAME": db["name"],
            "KEYCLOAK_DB_USER": db["user"],
            "KEYCLOAK_DB_PASSWORD": db["password"],
            "KEYCLOAK_ADMIN_USERNAME": console["username"],
            "KEYCLOAK_ADMIN_PASSWORD": console["password"],
            "KEYCLOAK_HOSTNAME": hostname,
            "KEYCLOAK_HOSTNAME_ADMIN": hostname_admin_keycloak(env),
            "KEYCLOAK_HOSTNAME_ADMIN_AUTO": (
                (
                    f"http://{_hote_admin_derive(env)}:"
                    f"{port}"
                )
                if hostname and _hote_admin_derive(env)
                else ""
            ),
            "KEYCLOAK_REALM": config["realm"],
        }
        ecrire_env(self.env_file, valeurs)
        return config

    # ── Keycloak REST ──
    def _token(self, config: dict) -> str:
        console = config.get("console_admin") or {}
        donnees = urllib.parse.urlencode(
            {
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": console.get("username", ADMIN_CONSOLE_DEFAUT),
                "password": console.get("password", ""),
            }
        )
        code, reponse = self.http(
            "POST",
            f"{self._url_interne()}/realms/master/protocol/openid-connect/token",
            {"Content-Type": "application/x-www-form-urlencoded"},
            donnees,
        )
        if code != 200 or not isinstance(reponse, dict) or not reponse.get(
            "access_token"
        ):
            raise KeycloakError(
                "Connexion a la console Keycloak impossible "
                f"(HTTP {code}). Verifie que le conteneur est pret, puis repare.",
                code=1,
            )
        return reponse["access_token"]

    def _admin(self, token: str, method: str, chemin: str, data=None):
        return self.http(
            method,
            f"{self._url_interne()}/admin/realms{chemin}",
            {"Authorization": f"Bearer {token}"},
            data,
        )

    def reconcilier(self, mot_de_passe_partage: str | None = None) -> dict:
        """Cree ou met a jour le realm, les cinq clients et le compte partage."""
        config = self.charger_config()
        realm = config.get("realm") or REALM_DEFAUT
        token = self._token(config)
        code, realm_existant = self._admin(
            token, "GET", f"/{urllib.parse.quote(realm)}"
        )
        attributs = (
            dict(realm_existant.get("attributes") or {})
            if code in (200, 204) and isinstance(realm_existant, dict)
            else {}
        )
        issuer_configured = str(config.get("issuer") or "").strip().rstrip("/")
        hostname_public = hostname_public_keycloak(self.env())
        if hostname_public:
            attributs["frontendUrl"] = hostname_public
        elif issuer_configured:
            attributs["frontendUrl"] = issuer_configured
        else:
            attributs.pop("frontendUrl", None)
        payload_realm = {
            "realm": realm,
            "enabled": True,
            "displayName": "FabLab Suite",
            "sslRequired": "none",
            # Interface Keycloak en français par défaut (connexion et
            # déconnexion), réappliquée à chaque réparation/réinstallation.
            "internationalizationEnabled": True,
            "supportedLocales": list(LOCALES_REALM),
            "defaultLocale": LANGUE_REALM,
            "attributes": attributs,
        }
        if code == 404:
            code, reponse = self._admin(token, "POST", "", payload_realm)
            if code not in (200, 201, 204):
                raise KeycloakError(
                    f"Creation du realm {realm} refusee (HTTP {code})."
                )
        elif code in (200, 204):
            code, _ = self._admin(
                token,
                "PUT",
                f"/{urllib.parse.quote(realm)}",
                payload_realm,
            )
            if code not in (200, 204):
                raise KeycloakError(
                    f"Mise a jour du realm {realm} refusee (HTTP {code})."
                )
        else:
            raise KeycloakError(f"Lecture du realm {realm} impossible (HTTP {code}).")

        for app_id, _, _ in APP_PORTS:
            client = (config.get("clients") or {}).get(app_id) or {}
            client_id = client.get("client_id") or app_id
            deconnexion = list(client.get("post_logout_redirect_uris") or [])
            for origine in _origines_depuis_uris(
                list(client.get("redirect_uris") or [])
            ):
                if origine not in deconnexion:
                    deconnexion.append(origine)
            if not deconnexion:
                deconnexion = urls_deconnexion(self.env()).get(app_id, [])
            payload = {
                "clientId": client_id,
                "enabled": True,
                "protocol": "openid-connect",
                "publicClient": False,
                "clientAuthenticatorType": "client-secret",
                "secret": client.get("secret", ""),
                "standardFlowEnabled": True,
                "implicitFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "serviceAccountsEnabled": False,
                "redirectUris": list(client.get("redirect_uris") or []),
                "webOrigins": ["+"],
                "attributes": {
                    "pkce.code.challenge.method": "S256",
                    "post.logout.redirect.uris": SEPARATEUR_DECONNEXION.join(
                        str(uri) for uri in deconnexion if uri
                    ),
                },
            }
            code, trouves = self._admin(
                token,
                "GET",
                f"/{urllib.parse.quote(realm)}/clients?clientId="
                + urllib.parse.quote(client_id),
            )
            if code != 200 or not isinstance(trouves, list):
                raise KeycloakError(
                    f"Lecture du client {client_id} impossible (HTTP {code})."
                )
            if trouves:
                uuid = trouves[0].get("id", "")
                code, _ = self._admin(
                    token,
                    "PUT",
                    f"/{urllib.parse.quote(realm)}/clients/"
                    + urllib.parse.quote(str(uuid)),
                    payload,
                )
            else:
                code, _ = self._admin(
                    token, "POST", f"/{urllib.parse.quote(realm)}/clients", payload
                )
            if code not in (200, 201, 204):
                raise KeycloakError(
                    f"Enregistrement du client {client_id} refuse (HTTP {code})."
                )

        # Compte administrateur partage de la suite.
        username = ADMIN_PARTAGE
        code, utilisateurs = self._admin(
            token,
            "GET",
            f"/{urllib.parse.quote(realm)}/users?exact=true&username="
            + urllib.parse.quote(username),
        )
        if code != 200 or not isinstance(utilisateurs, list):
            raise KeycloakError(
                f"Lecture du compte partage {username} impossible (HTTP {code})."
            )
        if utilisateurs:
            uuid = utilisateurs[0].get("id", "")
            if mot_de_passe_partage:
                code, _ = self._admin(
                    token,
                    "PUT",
                    f"/{urllib.parse.quote(realm)}/users/"
                    + urllib.parse.quote(str(uuid))
                    + "/reset-password",
                    {
                        "type": "password",
                        "value": mot_de_passe_partage,
                        "temporary": False,
                    },
                )
                if code not in (200, 204):
                    raise KeycloakError(
                        "Changement du mot de passe partage refuse "
                        f"(HTTP {code})."
                    )
        else:
            code, reponse = self._admin(
                token,
                "POST",
                f"/{urllib.parse.quote(realm)}/users",
                {
                    "username": username,
                    "email": ADMIN_EMAIL,
                    "firstName": "Compte admin",
                    "lastName": "FabLab Suite",
                    "enabled": True,
                    "emailVerified": True,
                },
            )
            if code not in (200, 201, 204):
                raise KeycloakError(
                    f"Creation du compte partage {username} refusee (HTTP {code})."
                )
            code, utilisateurs = self._admin(
                token,
                "GET",
                f"/{urllib.parse.quote(realm)}/users?exact=true&username="
                + urllib.parse.quote(username),
            )
            if code == 200 and isinstance(utilisateurs, list) and utilisateurs:
                uuid = utilisateurs[0].get("id", "")
                if mot_de_passe_partage:
                    code, _ = self._admin(
                        token,
                        "PUT",
                        f"/{urllib.parse.quote(realm)}/users/"
                        + urllib.parse.quote(str(uuid))
                        + "/reset-password",
                        {
                            "type": "password",
                            "value": mot_de_passe_partage,
                            "temporary": False,
                        },
                    )
                    if code not in (200, 204):
                        raise KeycloakError(
                            "Mot de passe du compte partage refuse "
                            f"(HTTP {code})."
                        )
            else:
                raise KeycloakError(
                    "Compte partage cree mais introuvable pour poser le mot de passe."
                )
        return {"realm": realm, "clients": [a for a, _, _ in APP_PORTS]}

    def _attendre_pret(self, essais: int = 30, delai: float = 2.0) -> None:
        for index in range(max(1, essais)):
            if self.probe(f"{self._url_interne()}/realms/master"):
                return
            if index + 1 < essais:
                self.sleep(delai)
        raise KeycloakError(
            "Keycloak ne repond pas apres le delai d'attente. "
            "Consulte le journal recent puis relance la reparation.",
            code=1,
        )

    # ── Actions ──
    def installer(self, reinstall: bool = False) -> dict:
        self._reset_note_compose()
        self._verifier_docker()
        config = self._preparer(reinstall=reinstall)
        self._migrer_conteneurs_keycloak()
        if reinstall:
            # Le projet est distinct (fabsuite-keycloak) et aucune option ne
            # supprime les orphelins : les conteneurs des cinq applications ne
            # doivent jamais etre vises.
            self._compose("down")
        code, sortie = self._up(SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                self._message_erreur_compose(
                    "Demarrage des conteneurs Keycloak", sortie
                ),
                code=1,
            )
        self._attendre_pret()
        mot_de_passe = generer_mot_de_passe()
        info = self.reconcilier(mot_de_passe)
        config = self.charger_config()
        config["installed_at"] = config.get("installed_at") or _horodatage()
        self.sauver_config(config)
        return self._avec_note_compose({
            "ok": True,
            "password": mot_de_passe,
            "username": ADMIN_PARTAGE,
            "password_target": "shared",
            "realm": info["realm"],
            "clients": info["clients"],
            "console_url": self._url_interne(),
            "console_username": config["console_admin"]["username"],
            "message": (
                "Keycloak installe. Le mot de passe du compte partage est "
                "affiche une seule fois."
            ),
            "log": _derniere_ligne(sortie),
        })

    def demarrer(self) -> dict:
        self._reset_note_compose()
        self._verifier_docker()
        if not self.charger_config().get("clients"):
            return self.installer(reinstall=False)
        self._migrer_conteneurs_keycloak()
        code, sortie = self._up(SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                self._message_erreur_compose("Demarrage de Keycloak", sortie)
            )
        self._attendre_pret()
        self.reconcilier()
        return self._avec_note_compose({
            "ok": True,
            "message": "Keycloak demarre.",
            "log": _derniere_ligne(sortie),
        })

    def arreter(self) -> dict:
        self._reset_note_compose()
        self._verifier_docker()
        if self._migrer_conteneurs_keycloak():
            # Les anciens conteneurs (autre projet compose) ont ete retires :
            # les volumes restent en place et seront remontes au redemarrage.
            return self._avec_note_compose({
                "ok": True,
                "message": "Keycloak arrete.",
                "log": "anciens conteneurs Keycloak retires",
            })
        code, sortie = self._compose("stop", SERVICE_KC, SERVICE_DB)
        if code != 0:
            raise KeycloakError(
                "Arret de Keycloak impossible : " + _derniere_ligne(sortie)
            )
        return self._avec_note_compose({
            "ok": True,
            "message": "Keycloak arrete.",
            "log": _derniere_ligne(sortie),
        })

    def reparer(self) -> dict:
        self._reset_note_compose()
        self._verifier_docker()
        config = self._preparer()
        self._migrer_conteneurs_keycloak()
        code, sortie = self._up(SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                self._message_erreur_compose("Reparation de Keycloak", sortie)
            )
        self._attendre_pret()
        # Le compte partage existe deja en base : aucun mot de passe change.
        self.reconcilier()
        env = self.env()
        hostname_public = hostname_public_keycloak(env)
        realm = config["realm"]
        issuer_configured = str(config.get("issuer") or "").strip().rstrip("/")
        message = (
            "Keycloak réparé : realm, clients et URL de retour vérifiés. "
            "La console reste accessible via l'adresse locale du serveur."
        )
        if hostname_public:
            issuer = f"{hostname_public}/realms/{realm}"
        elif issuer_configured:
            issuer = f"{issuer_configured}/realms/{realm}"
        else:
            issuer = ""
        if issuer:
            message += (
                f" Émetteur OIDC appliqué : {issuer} ; URL de retour conservées."
            )
        return self._avec_note_compose({
            "ok": True,
            "message": message,
            "realm": realm,
            "hostname_public": hostname_public,
            "issuer": issuer,
            "console_note": self._note_console(
                env, realm, False, issuer_configured
            ),
            "clients": [a for a, _, _ in APP_PORTS],
            "log": _derniere_ligne(sortie),
        })

    def reinitialiser_mot_de_passe(self) -> dict:
        self._verifier_docker()
        if self.etat().get("mode") == "externe":
            raise KeycloakError(
                "Keycloak externe : change le mot de passe dans ton fournisseur, "
                "pas depuis ce bouton."
            )
        self._attendre_pret(essais=5, delai=1.0)
        mot_de_passe = generer_mot_de_passe()
        self.reconcilier(mot_de_passe)
        return {
            "ok": True,
            "password": mot_de_passe,
            "username": ADMIN_PARTAGE,
            "password_target": "shared",
            "message": (
                "Mot de passe du compte partage change. Il est affiche une seule fois."
            ),
        }

    def mot_de_passe_console(self) -> dict:
        """Rend le compte et le mot de passe de la console (jamais journalises).

        Le mot de passe vient de ``config.json`` (0600) : il ouvre la console
        d'administration du realm ``master`` (compte ``kcadmin``). Il est rendu
        a la demande au GUI et n'est jamais ecrit dans le journal.
        """
        config = self.charger_config()
        if (config.get("external") or {}).get("url"):
            raise KeycloakError(
                "Keycloak externe : la console est celle de ton fournisseur, "
                "pas le compte local."
            )
        console = config.get("console_admin") or {}
        username = console.get("username") or ADMIN_CONSOLE_DEFAUT
        password = console.get("password") or ""
        if not password:
            raise KeycloakError(
                "Aucun mot de passe de console enregistre. Clique sur "
                "« Reinitialiser le mot de passe de la console ».",
                code=2,
            )
        return {
            "ok": True,
            "username": username,
            "password": password,
            "password_target": "console",
            "message": (
                "Mot de passe de la console Keycloak (compte "
                f"{username}, realm master)."
            ),
        }

    def reinitialiser_mot_de_passe_console(self) -> dict:
        """Change le mot de passe de la console via l'API Admin (realm master).

        Seul le compte ``kcadmin`` du realm ``master`` change : le realm
        ``fabsuite``, les cinq clients, leurs secrets et le compte partage
        ``admin`` ne sont pas touches. Le nouveau mot de passe est conserve
        dans ``config.json`` (0600) et dans l'environnement, et rendu une fois.
        """
        self._verifier_docker()
        config = self.charger_config()
        if (config.get("external") or {}).get("url"):
            raise KeycloakError(
                "Keycloak externe : change le mot de passe dans ton fournisseur, "
                "pas depuis ce bouton."
            )
        self._attendre_pret(essais=5, delai=1.0)
        console = config.get("console_admin") or {}
        username = console.get("username") or ADMIN_CONSOLE_DEFAUT
        token = self._token(config)
        code, utilisateurs = self._admin(
            token,
            "GET",
            "/master/users?exact=true&username=" + urllib.parse.quote(username),
        )
        if code != 200 or not isinstance(utilisateurs, list) or not utilisateurs:
            raise KeycloakError(
                f"Compte de console {username} introuvable dans le realm master "
                f"(HTTP {code})."
            )
        uuid = str(utilisateurs[0].get("id") or "")
        nouveau = generer_mot_de_passe()
        code, _ = self._admin(
            token,
            "PUT",
            "/master/users/" + urllib.parse.quote(uuid) + "/reset-password",
            {"type": "password", "value": nouveau, "temporary": False},
        )
        if code not in (200, 204):
            raise KeycloakError(
                f"Changement du mot de passe de la console refuse (HTTP {code})."
            )
        console["username"] = username
        console["password"] = nouveau
        config["console_admin"] = console
        self.sauver_config(config)
        ecrire_env(
            self.env_file,
            {
                "KEYCLOAK_ADMIN_USERNAME": username,
                "KEYCLOAK_ADMIN_PASSWORD": nouveau,
            },
        )
        return {
            "ok": True,
            "username": username,
            "password": nouveau,
            "password_target": "console",
            "message": (
                "Mot de passe de la console change (compte "
                f"{username}). Le realm, les clients et le compte partage "
                "admin ne changent pas. Il est affiche une seule fois."
            ),
        }

    def mettre_a_jour(self, version: str | None = None) -> dict:
        self._reset_note_compose()
        self._verifier_docker()
        config = self.charger_config()
        if config.get("external"):
            raise KeycloakError(
                "Keycloak externe : la mise a jour se fait chez ton fournisseur."
            )
        if version:
            config["version"] = version
            self.sauver_config(config)
        self._preparer()
        self._migrer_conteneurs_keycloak()
        code, sortie = self._compose("pull", SERVICE_KC, SERVICE_DB)
        if code != 0:
            raise KeycloakError(
                "Telechargement de l'image Keycloak impossible : "
                + _derniere_ligne(sortie)
            )
        code, sortie = self._up(SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                self._message_erreur_compose("Mise a jour de Keycloak", sortie)
            )
        self._attendre_pret()
        self.reconcilier()
        return self._avec_note_compose({
            "ok": True,
            "message": "Keycloak mis a jour, volumes conserves.",
            "version": self.charger_config().get("version", ""),
            "log": _derniere_ligne(sortie),
        })

    def journal(self, lignes: int = 60) -> dict:
        self._verifier_docker()
        code, sortie = self._docker(
            "logs", "--tail", str(max(1, min(int(lignes), 400))), CONTAINER_KC
        )
        if code != 0:
            sortie = sortie or "Aucun journal Keycloak lisible."
        return {"ok": True, "log": sortie[-12000:]}

    # ── Émetteur OIDC et branchement de FabHome ──
    @staticmethod
    def _decouper_issuer(issuer: str, realm: str) -> tuple[str, str]:
        """Valide un émetteur OIDC et rend ``(base, issuer_normalise)``."""
        texte = str(issuer or "").strip().rstrip("/")
        if not texte.startswith(("http://", "https://")):
            raise KeycloakError(
                "Émetteur OIDC invalide : il doit commencer par http:// ou https://",
                code=2,
            )
        marqueur = f"/realms/{realm}"
        if not texte.endswith(marqueur) or any(c.isspace() for c in texte):
            raise KeycloakError(
                f"Émetteur OIDC invalide : il doit se terminer par /realms/{realm} "
                f"(par exemple http://192.168.1.65:8080/realms/{realm}).",
                code=2,
            )
        base = texte[: -len(marqueur)].rstrip("/")
        if not base or urllib.parse.urlsplit(base).hostname is None:
            raise KeycloakError("Émetteur OIDC invalide : adresse illisible.", code=2)
        return base, texte

    @staticmethod
    def _normaliser_applications(apps) -> tuple[str, ...]:
        """Applications à brancher : les cinq applications par défaut."""
        if apps is None:
            return APPS_BRANCHEES
        if isinstance(apps, str):
            apps = apps.split(",")
        resultat: list[str] = []
        for valeur in apps:
            app_id = str(valeur or "").strip().lower()
            if not app_id:
                continue
            if app_id not in APPS_BRANCHEES:
                raise KeycloakError(
                    "Application inconnue : "
                    f"{app_id}. Applications possibles : "
                    + ", ".join(APPS_BRANCHEES)
                    + ".",
                    code=2,
                )
            if app_id not in resultat:
                resultat.append(app_id)
        if not resultat:
            raise KeycloakError("Aucune application à brancher.", code=2)
        return tuple(resultat)

    def configurer_applications(
        self, issuer: str, redirect_url: str = "", apps=None
    ) -> dict:
        """Branche FabHome, FabTrack, PretGo, FabBoard et FabInventory sur ce Keycloak.

        L'émetteur est enregistré dans ``config.json`` et appliqué au realm
        local (``attributes.frontendUrl``) : c'est lui qui décide de l'URL
        publique ou locale de l'émetteur, sans modifier le code des apps. Les
        secrets restent sur le serveur et dans le fichier d'environnement ; ils
        ne sont jamais rendus ni journalisés.

        Chaque application garde son propre secret de client, lu dans
        ``config.json`` et écrit dans ``<APP>_OIDC_CLIENT_SECRET`` ; le compose
        de chaque service le transmet sous ``FABSUITE_OIDC_CLIENT_SECRET``.
        ``apps`` permet de n'en brancher qu'une partie (``--apps fabhome`` par
        exemple) sans toucher aux autres applications. En bascule externe, un
        seul client est enregistré : le branchement est limité à une application.
        """
        config = self.charger_config()
        externe = config.get("external") or {}
        if apps is None and externe.get("url"):
            apps = ("fabhome",)
        applications = self._normaliser_applications(apps)
        prefixes = {
            app_id: prefix.upper() for app_id, prefix in APPS_ENV_PREFIXES.items()
        }
        ports = {app_id: (variable, defaut) for app_id, variable, defaut in APP_PORTS}
        env = self.env()
        redirects: dict[str, str] = {}
        clients_ids: dict[str, str] = {}
        secrets: dict[str, str] = {}

        if externe.get("url"):
            if len(applications) != 1:
                raise KeycloakError(
                    "Bascule externe : un seul client est enregistré. Utilise le "
                    "Keycloak local pour FabHome, FabTrack, PretGo, FabBoard et "
                    "FabInventory, ou branche une seule application "
                    "(--apps fabhome par exemple).",
                    code=2,
                )
            realm_externe = str(externe.get("realm") or "").strip()
            url_base = str(externe.get("url") or "").strip().rstrip("/")
            issuer_norm = str(issuer or "").strip().rstrip("/") or (
                f"{url_base}/realms/{realm_externe}"
            )
            if not issuer_norm.startswith(("http://", "https://")):
                raise KeycloakError("Émetteur OIDC invalide.", code=2)
            client_id_externe = str(externe.get("client_id") or "fabhome")
            secret = str(externe.get("secret") or "")
            if not secret:
                raise KeycloakError(
                    "Secret du client absent de la bascule externe : refais la bascule.",
                    code=2,
                )
            base = issuer_norm
            hote_issuer = (
                urllib.parse.urlsplit(url_base).hostname
                or urllib.parse.urlsplit(issuer_norm).hostname
                or ""
            )
            domaine = domaine_public(env)
            hote_apps, local_ip = _config_hote_applications(
                env, hote_issuer, domaine
            )
            env["FABSUITE_LOCAL_IP"] = local_ip
            hote_url = _hote_pour_url(hote_apps or hote_issuer or "localhost")
            for app_id in applications:
                clients_ids[app_id] = client_id_externe
                secrets[app_id] = secret
                prefixe = prefixes[app_id]
                if redirect_url:
                    redirect = str(redirect_url).strip()
                    if not redirect.startswith(("http://", "https://")):
                        raise KeycloakError("URL de retour invalide.", code=2)
                else:
                    redirect = str(
                        env.get(f"{prefixe}_OIDC_REDIRECT_URL") or ""
                    ).strip()
                if not redirect:
                    variable, defaut = ports[app_id]
                    port = str(env.get(variable) or defaut).strip()
                    if domaine:
                        redirect = (
                            url_retour_oidc_publique(app_id, domaine, CHEMIN_RETOUR)
                            or f"http://{hote_url}:{port}{CHEMIN_RETOUR}"
                        )
                    else:
                        redirect = f"http://{hote_url}:{port}{CHEMIN_RETOUR}"
                redirects[app_id] = redirect
        else:
            if not config.get("clients"):
                raise KeycloakError(
                    "Keycloak n'est pas installé : clique sur Installer avant de "
                    "brancher les applications.",
                    code=2,
                )
            realm = config.get("realm") or REALM_DEFAUT
            base, issuer_norm = self._decouper_issuer(issuer, realm)
            public_keycloak = hostname_public_keycloak(env)
            if public_keycloak and base != public_keycloak:
                raise KeycloakError(
                    f"Domaine public réglé : Keycloak s'annonce sur {public_keycloak}. "
                    f"Utilise l'émetteur {public_keycloak}/realms/{realm}, ou retire "
                    "le domaine pour faire un essai local.",
                    code=2,
                )
            clients_cfg = config.get("clients") or {}
            for app_id in applications:
                client = clients_cfg.get(app_id) or {}
                if not client.get("secret"):
                    raise KeycloakError(
                        f"Secret du client {app_id} absent : lance une réparation de Keycloak.",
                        code=2,
                    )
                secrets[app_id] = str(client.get("secret"))
                clients_ids[app_id] = str(client.get("client_id") or app_id)
            hote_issuer = urllib.parse.urlsplit(base).hostname or ""
            domaine = domaine_public(env)
            hote_apps, local_ip = _config_hote_applications(
                env, hote_issuer, domaine
            )
            env["FABSUITE_LOCAL_IP"] = local_ip
            if redirect_url:
                redirect = str(redirect_url).strip()
                if not redirect.startswith(("http://", "https://")) or any(
                    c.isspace() for c in redirect
                ):
                    raise KeycloakError("URL de retour invalide.", code=2)
            else:
                redirect = ""
            attendues = urls_retour(env)
            attendues_deconnexion = urls_deconnexion(env)
            for app_id in applications:
                variable, defaut = ports[app_id]
                port = str(env.get(variable) or defaut).strip()
                if redirect and app_id == "fabhome":
                    app_redirect = redirect
                elif base.startswith("https://") and domaine:
                    app_redirect = (
                        url_retour_oidc_publique(app_id, domaine, CHEMIN_RETOUR)
                        or f"http://{_hote_pour_url(hote_issuer or 'localhost')}:{port}{CHEMIN_RETOUR}"
                    )
                else:
                    hote_url = _hote_pour_url(hote_apps or hote_issuer or "localhost")
                    app_redirect = f"http://{hote_url}:{port}{CHEMIN_RETOUR}"
                redirects[app_id] = app_redirect
                client_sauve = config.setdefault("clients", {}).setdefault(app_id, {})
                uris = list(attendues.get(app_id) or [])
                # Conserve les URL déjà déclarées (ports bêta, essai local,
                # URL ajoutée) pour ne jamais couper un accès existant.
                for uri in (
                    [app_redirect]
                    + list(client_sauve.get("redirect_uris") or [])
                ):
                    if isinstance(uri, str) and uri and uri not in uris:
                        uris.append(uri)
                deconnexion = list(attendues_deconnexion.get(app_id) or [])
                anciennes_deco = list(
                    client_sauve.get("post_logout_redirect_uris") or []
                )
                for origine in _origines_depuis_uris(
                    list(uris) + anciennes_deco
                ):
                    if origine and origine not in deconnexion:
                        deconnexion.append(origine)
                origine_app = _origine_application(app_redirect)
                if origine_app and origine_app not in deconnexion:
                    deconnexion.append(origine_app)
                client_sauve["client_id"] = clients_ids[app_id]
                client_sauve["redirect_uris"] = uris
                client_sauve["post_logout_redirect_uris"] = deconnexion
            config["issuer"] = base
            self.sauver_config(config)
            # Applique frontendUrl et les URL de retour au realm local.
            self.reconcilier()

        valeurs = {
            "FABSUITE_OIDC_ENABLED": "1",
            "FABSUITE_OIDC_ISSUER": issuer_norm,
            "FABSUITE_OIDC_ADMIN_GROUP": "",
        }
        # Variable commune conservée pour FabHome et les anciennes bascules :
        # elle n'est réécrite que si FabHome fait partie du branchement.
        if "fabhome" in applications:
            valeurs["FABSUITE_OIDC_CLIENT_SECRET"] = secrets["fabhome"]
        for app_id in applications:
            prefixe = prefixes[app_id]
            valeurs[f"{prefixe}_OIDC_CLIENT_ID"] = clients_ids[app_id]
            valeurs[f"{prefixe}_OIDC_CLIENT_SECRET"] = secrets[app_id]
            valeurs[f"{prefixe}_OIDC_REDIRECT_URL"] = redirects[app_id]
        if externe.get("url"):
            # Un seul client externe : désarme les autres applications pour
            # qu'elles ne démarrent pas avec l'émetteur externe et d'anciens
            # identifiants locaux restés dans l'environnement.
            for app_id in APPS_BRANCHEES:
                if app_id in applications:
                    continue
                prefixe = prefixes[app_id]
                valeurs[f"{prefixe}_OIDC_CLIENT_ID"] = ""
                valeurs[f"{prefixe}_OIDC_CLIENT_SECRET"] = ""
                valeurs[f"{prefixe}_OIDC_REDIRECT_URL"] = ""
            if "fabhome" not in applications:
                valeurs["FABSUITE_OIDC_CLIENT_SECRET"] = ""
        valeurs["FABSUITE_LOCAL_IP"] = env.get("FABSUITE_LOCAL_IP", "")
        ecrire_env(self.env_file, valeurs)
        noms = [NOMS_APPLICATIONS.get(app_id, app_id) for app_id in applications]
        liste_noms = (
            noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]
        )
        return {
            "ok": True,
            "issuer": issuer_norm,
            "issuer_base": base,
            "client_id": clients_ids.get("fabhome", ""),
            "redirect_url": redirects.get("fabhome", ""),
            "applications": [
                {
                    "app": app_id,
                    "client_id": clients_ids[app_id],
                    "redirect_url": redirects[app_id],
                }
                for app_id in applications
            ],
            "frontend_url": "" if externe.get("url") else base,
            "message": (
                f"{liste_noms} branché"
                + ("s" if len(noms) > 1 else "")
                + " sur ce Keycloak. Redémarre "
                + ("les applications" if len(noms) > 1 else liste_noms)
                + " pour appliquer, puis teste la connexion. Le secret reste sur le serveur."
            ),
        }

    # ── Bascule externe ──
    def basculer_externe(
        self, url: str, realm: str, client_id: str, secret: str
    ) -> dict:
        url = str(url or "").strip().rstrip("/")
        realm = str(realm or "").strip()
        client_id = str(client_id or "").strip()
        secret = str(secret or "").strip()
        if not url.startswith(("http://", "https://")):
            raise KeycloakError(
                "URL Keycloak invalide : elle doit commencer par http:// ou https://",
                code=2,
            )
        if not realm:
            raise KeycloakError("Le realm est obligatoire.", code=2)
        if not client_id:
            raise KeycloakError("L'identifiant du client est obligatoire.", code=2)
        if not secret:
            raise KeycloakError("Le secret du client est obligatoire.", code=2)
        config = self.charger_config()
        config["external"] = {
            "url": url,
            "realm": realm,
            "client_id": client_id,
            "secret": secret,
            "configured_at": _horodatage(),
        }
        self.sauver_config(config)
        return {
            "ok": True,
            "mode": "externe",
            "console_url": url,
            "realm": realm,
            "client_id": client_id,
            "secret_configure": True,
            "message": "Bascule enregistree vers le Keycloak existant. Le secret est conserve, jamais reaffiche.",
        }

    # ── Sauvegarde / restauration ──
    def exporter_sauvegarde(self, dest=None) -> dict:
        self._verifier_docker()
        env = self.env()
        config = self.charger_config()
        if config.get("external"):
            return {
                "ok": True,
                "skipped": True,
                "message": "Keycloak externe : rien a sauvegarder localement.",
            }
        if self._migrer_conteneurs_keycloak():
            code_up, sortie_up = self._up(SERVICE_DB, SERVICE_KC)
            if code_up != 0:
                raise KeycloakError(
                    self._message_erreur_compose("Sauvegarde de Keycloak", sortie_up)
                )
        cible = Path(dest).expanduser() if dest else self.base / BACKUP_DIR
        cible.mkdir(parents=True, exist_ok=True)
        realm = config.get("realm") or REALM_DEFAUT
        db = config.get("database") or {}
        db_user = db.get("user", "keycloak")
        db_name = db.get("name", "keycloak")
        # 1) Base PostgreSQL : dump logique complet (realm, clients, comptes).
        code, dump = self._compose(
            "exec",
            "-T",
            SERVICE_DB,
            "pg_dump",
            "-U",
            db_user,
            "-d",
            db_name,
        )
        if code != 0 or not (dump or "").strip():
            raise KeycloakError(
                "Sauvegarde de la base Keycloak impossible : "
                + _derniere_ligne(dump),
                code=1,
            )
        (cible / "base.sql").write_text(dump, encoding="utf-8")
        # 2) Realm au format JSON (lisible et reimportable).
        realm_json = ""
        try:
            token = self._token(config)
            code, reponse = self._admin(
                token,
                "GET",
                f"/{urllib.parse.quote(realm)}/partial-export"
                "?exportClients=true&exportGroupsAndRoles=true",
            )
            if code == 200 and isinstance(reponse, dict):
                realm_json = json.dumps(reponse, ensure_ascii=False, indent=2)
        except KeycloakError:
            realm_json = ""
        if realm_json:
            (cible / REALM_FILE).write_text(realm_json, encoding="utf-8")
            self.realm_path.write_text(realm_json, encoding="utf-8")
        return {
            "ok": True,
            "dest": str(cible),
            "base": str(cible / "base.sql"),
            "realm": str(cible / REALM_FILE) if realm_json else "",
            "message": "Base et realm Keycloak exportes pour la sauvegarde de la suite.",
        }

    def restaurer(self, source_dir) -> dict:
        self._reset_note_compose()
        self._verifier_docker()
        source = Path(source_dir).expanduser()
        if not source.is_dir():
            raise KeycloakError(f"Dossier de sauvegarde introuvable : {source}", code=2)
        config = self.charger_config()
        realm = config.get("realm") or REALM_DEFAUT
        db = config.get("database") or {}
        db_user = db.get("user", "keycloak")
        db_name = db.get("name", "keycloak")
        base_sql = source / "base.sql"
        realm_json = source / REALM_FILE
        if not base_sql.is_file() and not realm_json.is_file():
            raise KeycloakError(
                "Sauvegarde Keycloak incomplete : base.sql et realm-export.json absents.",
                code=2,
            )
        self._migrer_conteneurs_keycloak()
        if base_sql.is_file():
            self._compose("stop", SERVICE_KC)
            code, sortie = self._up(SERVICE_DB)
            if code != 0:
                raise KeycloakError(
                    self._message_erreur_compose(
                        "Redemarrage de la base Keycloak", sortie
                    )
                )
            for etape in (
                "DROP SCHEMA public CASCADE; CREATE SCHEMA public;",
                None,
            ):
                if etape is None:
                    code, sortie = self._compose(
                        "exec",
                        "-T",
                        SERVICE_DB,
                        "psql",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-U",
                        db_user,
                        "-d",
                        db_name,
                    )
                else:
                    code, sortie = self._compose(
                        "exec",
                        "-T",
                        SERVICE_DB,
                        "psql",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-U",
                        db_user,
                        "-d",
                        db_name,
                        "-c",
                        etape,
                    )
                if code != 0:
                    raise KeycloakError(
                        "Restauration PostgreSQL impossible : " + _derniere_ligne(sortie)
                    )
            # Rejoue le dump via l'entree standard de psql.
            code, sortie = self._compose(
                "exec",
                "-T",
                SERVICE_DB,
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                db_user,
                "-d",
                db_name,
                stdin=base_sql.read_text(encoding="utf-8"),
            )
            if code != 0:
                raise KeycloakError(
                    "Restauration de la base Keycloak impossible : "
                    + _derniere_ligne(sortie)
                )
            self._up(SERVICE_KC)
            self._attendre_pret()
            self.reconcilier()
            return self._avec_note_compose({
                "ok": True,
                "message": "Base et realm Keycloak restaures depuis la sauvegarde.",
                "realm": realm,
            })
        # Pas de dump : demarrage puis import du realm JSON.
        code, sortie = self._up(SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                self._message_erreur_compose("Demarrage de Keycloak", sortie)
            )
        self._attendre_pret()
        config = self.charger_config()
        token = self._token(config)
        code, _ = self._admin(token, "GET", f"/{urllib.parse.quote(realm)}")
        if code == 404:
            code, reponse = self._admin(
                token,
                "POST",
                "",
                {"realm": realm, "enabled": True, "displayName": "FabLab Suite"},
            )
            if code not in (200, 201, 204):
                raise KeycloakError(f"Import du realm {realm} refuse (HTTP {code}).")
        self.reconcilier()
        return self._avec_note_compose({
            "ok": True,
            "message": "Realm Keycloak reimporte depuis la sauvegarde.",
            "realm": realm,
        })


def _derniere_ligne(texte: str) -> str:
    lignes = [ligne.strip() for ligne in str(texte or "").splitlines() if ligne.strip()]
    if not lignes:
        return "sortie vide"
    return lignes[-1][:300]


def _horodatage() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ─── Sortie CLI ─────────────────────────────────────────────────────────────


def _sortie(resultat: dict, code: int = 0) -> int:
    for cle in ("password",):
        if resultat.get(cle):
            print(
                f"[keycloak] {cle}: affiche une seule fois, jamais enregistre."
            )
    # Ligne de protocole lue par le GUI sur stdout : ce n'est pas un journal.
    # Le mot de passe eventuel n'est jamais journalise cote GUI (log_output
    # desactive) ; il part uniquement dans cette reponse JSON demandee.
    ligne = (
        "[keycloak] JSON: " + json.dumps(resultat, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    os.write(1, ligne)
    return code


def construire_parseur() -> argparse.ArgumentParser:
    parseur = argparse.ArgumentParser(
        description="Keycloak de la FabLab Suite (installation et pilotage)."
    )
    parseur.add_argument(
        "command",
        choices=[
            "status",
            "install",
            "reinstall",
            "start",
            "stop",
            "repair",
            "reset-password",
            "console-password",
            "console-reset-password",
            "backup-export",
            "restore",
            "update",
            "logs",
            "external",
            "app-env",
        ],
    )
    parseur.add_argument("--base", default="", help="dossier keycloak (defaut ./keycloak)")
    parseur.add_argument("--env-file", default="")
    parseur.add_argument("--dest", default="")
    parseur.add_argument("--from", dest="source", default="")
    parseur.add_argument("--version", default="")
    parseur.add_argument("--lines", type=int, default=60)
    parseur.add_argument("--url", default="")
    parseur.add_argument("--realm", default="")
    parseur.add_argument("--client-id", default="")
    parseur.add_argument("--issuer", default="")
    parseur.add_argument("--redirect-url", default="")
    parseur.add_argument("--apps", default="")
    parseur.add_argument("--secret-stdin", action="store_true")
    return parseur


def main(argv: list[str] | None = None) -> int:
    args = construire_parseur().parse_args(argv)
    base = args.base or os.environ.get("FABSUITE_KEYCLOAK_DIR") or "./keycloak"
    if not args.base and not os.environ.get("FABSUITE_KEYCLOAK_DIR"):
        # Le script vit dans le repertoire d'installation : ./keycloak a cote.
        base = str(Path(__file__).resolve().parent / "keycloak")
    gestion = GestionnaireKeycloak(base, env_file=args.env_file or None)
    try:
        if args.command == "status":
            etat = gestion.etat()
            etat["ok"] = True
            etat["clients"] = etat.get("clients") or []
            return _sortie(etat)
        if args.command == "install":
            return _sortie(gestion.installer(reinstall=False))
        if args.command == "reinstall":
            return _sortie(gestion.installer(reinstall=True))
        if args.command == "start":
            return _sortie(gestion.demarrer())
        if args.command == "stop":
            return _sortie(gestion.arreter())
        if args.command == "repair":
            return _sortie(gestion.reparer())
        if args.command == "reset-password":
            return _sortie(gestion.reinitialiser_mot_de_passe())
        if args.command == "console-password":
            return _sortie(gestion.mot_de_passe_console())
        if args.command == "console-reset-password":
            return _sortie(gestion.reinitialiser_mot_de_passe_console())
        if args.command == "backup-export":
            return _sortie(gestion.exporter_sauvegarde(args.dest or None))
        if args.command == "restore":
            if not args.source:
                raise KeycloakError("--from <dossier> requis.", code=2)
            return _sortie(gestion.restaurer(args.source))
        if args.command == "update":
            return _sortie(gestion.mettre_a_jour(args.version or None))
        if args.command == "logs":
            return _sortie(gestion.journal(args.lines))
        if args.command == "external":
            secret = ""
            if args.secret_stdin:
                secret = sys.stdin.readline().strip()
            return _sortie(
                gestion.basculer_externe(
                    args.url, args.realm, args.client_id, secret
                )
            )
        if args.command == "app-env":
            apps = [a for a in str(args.apps or "").split(",") if a.strip()] or None
            return _sortie(
                gestion.configurer_applications(
                    args.issuer, args.redirect_url, apps=apps
                )
            )
    except KeycloakError as exc:
        resultat = {"ok": False, "error": str(exc), "code": exc.code}
        print(f"[keycloak] ERREUR: {exc}", file=sys.stderr)
        return _sortie(resultat, exc.code)
    except Exception as exc:  # pragma: no cover - filet de securite
        resultat = {"ok": False, "error": f"Erreur inattendue : {exc}", "code": 1}
        print(f"[keycloak] ERREUR: {exc}", file=sys.stderr)
        return _sortie(resultat, 1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
