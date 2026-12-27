#!/usr/bin/env python3
"""Fiche d'état de l'installation FabLab Suite.

Une seule fiche JSON, écrite par l'installateur et par la bascule de canal,
puis lue par les contrôles (démarrage, GUI, sources FabHome, etc.). Elle
contient le canal actif, le moteur Docker, le dossier d'installation et, pour
chaque application, son conteneur, son port, ses URL locale et publique et
l'adresse exacte de sa sonde de santé.

Aucune dépendance hors bibliothèque standard.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import fabsuite_modes as modes

SCHEMA = 1
# Marqueur de version, vérifié par le GUI avant d'envoyer ce module.
FICHE_API_VERSION = 3

# Identifiants d'outils acceptes par le schema. Les outils non installes
# sont simplement absents de la liste `outils` de la fiche.
OUTILS_IDS_CONNUS = (
    "glitchtip",
    "dozzle",
    "beszel",
    "diun",
    "healthchecks",
    "scrutiny",
)
_NOM_CONTENEUR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_NOM_SQL = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
_PREFIXE_BACKUP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_NOM_UTILISATEUR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$")
_TYPES_REINITIALISATION = ("django", "bcrypt_yaml", "pocketbase")


def _sans_controle(texte: str) -> bool:
    return bool(texte) and not any(ord(c) < 32 or ord(c) == 127 for c in texte)


def _url_http(texte: str):
    """Arrondi d'URL http(s) valide, sinon None."""
    if not _sans_controle(texte) or any(c.isspace() for c in texte):
        return None
    try:
        parsed = urlsplit(texte)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return parsed


def _chemin_absolu(texte: Any) -> bool:
    if not isinstance(texte, str):
        return False
    texte = texte.strip()
    if not _sans_controle(texte):
        return False
    # POSIX sur le serveur ; chemin Windows accepte seulement sur un poste
    # Windows (tests locaux), jamais sur le serveur Linux.
    if texte.startswith("/"):
        pass
    elif os.name == "nt" and re.match(r"^[A-Za-z]:[\\/]", texte):
        pass
    else:
        return False
    return ".." not in re.split(r"[\\/]+", texte)


def valider_outils(outils: Any) -> str:
    """Message d'erreur si la section outils est invalide, sinon chaine vide."""
    if not isinstance(outils, list):
        return "outils n'est pas une liste"
    vus: set[str] = set()
    for index, outil in enumerate(outils):
        if not isinstance(outil, dict):
            return f"outil {index} invalide"
        identifiant = str(outil.get("id") or "").strip().lower()
        if identifiant not in OUTILS_IDS_CONNUS:
            return f"outil {index} : identifiant inconnu"
        if identifiant in vus:
            return f"outil {identifiant} en double"
        vus.add(identifiant)
        if not str(outil.get("label") or "").strip():
            return f"nom absent pour {identifiant}"
        description = outil.get("description")
        if description is not None:
            if not isinstance(description, str):
                return f"description invalide pour {identifiant}"
            if len(description) > 200:
                return f"description trop longue pour {identifiant}"
            if any(ord(c) < 32 or ord(c) == 127 for c in description):
                return f"description invalide pour {identifiant}"
        conteneurs = outil.get("containers")
        if not isinstance(conteneurs, list) or not conteneurs:
            return f"conteneurs absents pour {identifiant}"
        for conteneur in conteneurs:
            if not isinstance(conteneur, str) or not _NOM_CONTENEUR.match(conteneur):
                return f"nom de conteneur invalide pour {identifiant}"
        log_container = outil.get("log_container")
        if log_container is not None and str(log_container) not in conteneurs:
            return f"conteneur de journaux hors liste pour {identifiant}"
        if "logs_viewer" in outil and not isinstance(outil.get("logs_viewer"), bool):
            return f"indicateur de journaux invalide pour {identifiant}"
        port = outil.get("port")
        if port is not None:
            if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
                return f"port invalide pour {identifiant}"
        local_url = str(outil.get("local_url") or "").strip()
        if port is not None:
            if not local_url:
                return f"URL locale absente pour {identifiant}"
            parsed = _url_http(local_url)
            if parsed is None or parsed.port != port:
                return f"URL locale invalide pour {identifiant}"
        elif local_url and _url_http(local_url) is None:
            return f"URL locale invalide pour {identifiant}"
        health_url = str(outil.get("health_url") or "").strip()
        health_kind = str(
            outil.get("health_kind") or ("" if not health_url else "http")
        ).strip().lower()
        if health_kind not in ("http", "page", "container"):
            return f"sonde invalide pour {identifiant}"
        if health_kind in ("http", "page"):
            if _url_http(health_url) is None:
                return f"sonde absente ou invalide pour {identifiant}"
        elif health_url:
            return f"sonde inattendue pour {identifiant}"
        backup = outil.get("backup")
        if backup is not None:
            if not isinstance(backup, dict):
                return f"sauvegarde invalide pour {identifiant}"
            if str(backup.get("kind") or "pg_dump") != "pg_dump":
                return f"type de sauvegarde inconnu pour {identifiant}"
            if str(backup.get("container") or "") not in conteneurs:
                return f"conteneur de sauvegarde hors liste pour {identifiant}"
            if not _NOM_SQL.match(str(backup.get("database") or "")):
                return f"base de sauvegarde invalide pour {identifiant}"
            if not _NOM_SQL.match(str(backup.get("user") or "")):
                return f"compte de sauvegarde invalide pour {identifiant}"
            if not _chemin_absolu(backup.get("dir")):
                return f"dossier de sauvegarde invalide pour {identifiant}"
            prefixe = backup.get("prefix")
            if prefixe is not None and not _PREFIXE_BACKUP.match(str(prefixe)):
                return f"prefixe de sauvegarde invalide pour {identifiant}"
        reset = outil.get("reinitialisation")
        if reset is not None:
            if not isinstance(reset, dict):
                return f"reinitialisation invalide pour {identifiant}"
            kind = str(reset.get("kind") or "django").strip().lower()
            if kind not in _TYPES_REINITIALISATION:
                return f"type de reinitialisation inconnu pour {identifiant}"
            if str(reset.get("container") or "") not in conteneurs:
                return f"conteneur de reinitialisation hors liste pour {identifiant}"
            compte = str(reset.get("account") or "").strip()
            if not _sans_controle(compte):
                return f"compte de reinitialisation invalide pour {identifiant}"
            if not _chemin_absolu(reset.get("file")):
                return f"fichier de reinitialisation invalide pour {identifiant}"
            if kind == "django":
                workdir = reset.get("workdir")
                if workdir is not None and not _chemin_absolu(workdir):
                    return f"dossier de travail de reinitialisation invalide pour {identifiant}"
            elif kind == "bcrypt_yaml":
                if not _NOM_UTILISATEUR.match(compte):
                    return f"compte de reinitialisation invalide pour {identifiant}"
                if not _chemin_absolu(reset.get("users_file")):
                    return f"fichier utilisateurs de reinitialisation invalide pour {identifiant}"
                login_path = str(reset.get("login_path") or "").strip()
                if (
                    not login_path.startswith("/")
                    or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in login_path)
                ):
                    return f"chemin de connexion de reinitialisation invalide pour {identifiant}"
            elif not str(outil.get("local_url") or "").strip():
                return f"URL locale absente pour la reinitialisation de {identifiant}"
        comptes = outil.get("comptes")
        if comptes is not None:
            if not isinstance(comptes, dict):
                return f"comptes invalides pour {identifiant}"
            if not _chemin_absolu(comptes.get("fichier")):
                return f"fichier de comptes invalide pour {identifiant}"
    return ""


def chemin_outils(env_file: str = "", outils_path: str = "") -> str:
    """Fichier declaratif des outils : explicite, a cote de l'env, puis
    dans le dossier d'installation `~/fabsuite-installer` (canal beta compris).
    """
    if outils_path:
        return outils_path
    dossier_env = ""
    if env_file:
        dossier_env = os.path.dirname(os.path.abspath(env_file))
    local = os.path.join(dossier_env, modes.FICHIER_OUTILS) if dossier_env else ""
    if local and os.path.isfile(local):
        return local
    canonique = os.path.join(
        os.path.expanduser(modes.DOSSIER_DISTANT_DEFAUT), modes.FICHIER_OUTILS
    )
    if os.path.isfile(canonique):
        return canonique
    return local or canonique


def lire_outils(chemin: str) -> list[dict[str, Any]] | None:
    """Liste des outils installes, ou None si le fichier declaratif est absent."""
    if not chemin or not os.path.exists(chemin):
        return None
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            donnees = json.load(flux)
    except (OSError, ValueError) as exc:
        raise ValueError(f"outils illisibles ({exc})") from exc
    if isinstance(donnees, dict):
        donnees = donnees.get("outils")
    erreur = valider_outils(donnees)
    if erreur:
        raise ValueError(f"outils invalides : {erreur}")
    return donnees


def parse_env(texte: str) -> dict[str, str]:
    """Lit un fichier KEY=valeur sans l'exécuter."""
    valeurs: dict[str, str] = {}
    for ligne in (texte or "").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, valeur = ligne.partition("=")
        cle = cle.strip().removeprefix("export ").strip()
        valeur = valeur.strip()
        if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in "\"'":
            valeur = valeur[1:-1]
        if cle:
            valeurs[cle] = valeur
    return valeurs


def lire_env(chemin: str) -> dict[str, str]:
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            return parse_env(flux.read())
    except OSError:
        return {}


def detecter_docker_host(env: dict[str, str] | None = None) -> str:
    """Moteur retenu : DOCKER_HOST, sinon premier socket présent."""
    courant = str((env or {}).get("DOCKER_HOST") or "").strip()
    if courant:
        return courant
    for socket in modes.SOCKETS_DOCKER:
        chemin = socket[len("unix://"):] if socket.startswith("unix://") else socket
        if os.path.exists(chemin):
            return socket
    return modes.SOCKET_DOCKER_DEFAUT


def _url_publique(app_id: str, port: int, env: dict[str, str]) -> str:
    domaine, _ = modes.normaliser_domaine_env(env)
    if domaine:
        return modes.url_publique_app(app_id, domaine)
    exposition, _ = modes.deduce_exposition(env)
    hote = modes.hote_local_applications(env)
    if exposition == "local-only":
        hote = modes.LOOPBACK
    if exposition == "https-local":
        tls_port = modes.PORTS_TLS.get(app_id)
        if tls_port:
            return f"https://{modes.hote_pour_url(hote)}:{tls_port}"
    return f"http://{modes.hote_pour_url(hote or modes.HOST_LOCAL_DEFAUT)}:{port}"


def construire_fiche(
    env: dict[str, str] | None,
    install_dir: str,
    channel: str,
    docker_host: str = "",
    maintenant: str = "",
    outils: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Construit la fiche complète à partir de l'environnement du canal actif."""
    if outils is not None:
        erreur_outils = valider_outils(outils)
        if erreur_outils:
            raise ValueError(f"Outils refusés : {erreur_outils}")
    env = dict(env or {})
    canal = "beta" if str(channel or "").strip().lower() == "beta" else "stable"
    ports = modes.ports_apps(env, version=canal)
    moteur = str(docker_host or "").strip() or detecter_docker_host(env)
    applicatifs: dict[str, dict[str, Any]] = {}
    for app in modes.APPS:
        app_id = app["id"]
        port = int(ports[app_id])
        conteneur = (
            f"{app_id}{modes.CONTAINER_BETA_SUFFIX}"
            if canal == "beta"
            else app_id
        )
        local_url = f"http://{modes.LOOPBACK}:{port}"
        sonde = modes.SONDES_PUBLIQUES.get(app_id, "")
        chemin_sonde = sonde or modes.CHEMIN_SANTE_SUITE
        health_url = f"{local_url}{chemin_sonde}"
        applicatifs[app_id] = {
            "id": app_id,
            "label": app["label"],
            "container": conteneur,
            "port": port,
            "local_url": local_url,
            "public_url": _url_publique(app_id, port, env),
            "health_url": health_url,
            "health_kind": "page" if sonde else "json",
            "manifest_url": f"{local_url}{modes.CHEMIN_MANIFESTE_SUITE}",
        }
    fiche: dict[str, Any] = {
        "schema": SCHEMA,
        "api_version": FICHE_API_VERSION,
        "channel": canal,
        "docker_host": moteur,
        "install_dir": str(install_dir or "").rstrip("/"),
        "generated_at": maintenant
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "apps": applicatifs,
    }
    if outils is not None:
        fiche["outils"] = outils
    return fiche


def valider_fiche(fiche: Any) -> str:
    """Message d'erreur si la fiche est inutilisable, sinon chaîne vide."""
    if not isinstance(fiche, dict):
        return "la fiche n'est pas un objet JSON"
    if fiche.get("schema") != SCHEMA:
        return "version de fiche inconnue"
    canal = str(fiche.get("channel") or "").strip().lower()
    if canal not in ("stable", "beta"):
        return "canal absent ou invalide"
    if not str(fiche.get("docker_host") or "").strip():
        return "moteur Docker absent"
    if not str(fiche.get("install_dir") or "").strip():
        return "dossier d'installation absent"
    apps = fiche.get("apps")
    if not isinstance(apps, dict):
        return "applications absentes"
    for app in modes.APPS:
        entree = apps.get(app["id"])
        if not isinstance(entree, dict):
            return f"application {app['id']} absente"
        for cle in ("container", "port", "local_url", "public_url", "health_url"):
            if not str(entree.get(cle) or "").strip():
                return f"champ {cle} absent pour {app['id']}"
        if not isinstance(entree.get("port"), int):
            return f"port invalide pour {app['id']}"
    if "outils" in fiche:
        erreur_outils = valider_outils(fiche.get("outils"))
        if erreur_outils:
            return erreur_outils
    return ""


def lire_fiche_texte(texte: str) -> tuple[dict[str, Any] | None, str]:
    try:
        donnees = json.loads(texte or "")
    except (TypeError, ValueError):
        return None, "JSON illisible"
    erreur = valider_fiche(donnees)
    if erreur:
        return None, erreur
    return donnees, ""


def lire_fiche(chemin: str) -> tuple[dict[str, Any] | None, str]:
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            texte = flux.read()
    except OSError as exc:
        return None, f"fiche illisible ({exc})"
    return lire_fiche_texte(texte)


def ecrire_fiche(fiche: dict[str, Any], chemin: str) -> str:
    """Écrit la fiche de façon atomique, avec une fin de ligne."""
    erreur = valider_fiche(fiche)
    if erreur:
        raise ValueError(f"Fiche refusée : {erreur}")
    dossier = os.path.dirname(os.path.abspath(chemin)) or "."
    os.makedirs(dossier, exist_ok=True)
    contenu = json.dumps(fiche, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    temporaire = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=dossier, delete=False
        ) as flux:
            temporaire = flux.name
            flux.write(contenu)
        os.chmod(temporaire, 0o600)
        os.replace(temporaire, chemin)
    except Exception:
        if temporaire:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
        raise
    return chemin


def chemin_fiche(home: str = "") -> str:
    base = str(home or "").strip() or os.path.expanduser("~")
    return os.path.join(base, modes.FICHIER_FICHE_INSTALLATION)


def lire_canal_marqueur(marqueur: str, defaut: str = "stable") -> str:
    try:
        with open(marqueur, "r", encoding="utf-8", errors="replace") as flux:
            canal = flux.read().strip().lower()
    except OSError:
        return defaut
    return canal if canal in ("stable", "beta") else defaut


def regenerer_fiche(
    env_file: str,
    channel: str = "",
    install_dir: str = "",
    marqueur: str = "",
    fiche_path: str = "",
    docker_host: str = "",
    outils_path: str = "",
) -> dict[str, Any]:
    env = lire_env(env_file)
    outils = lire_outils(chemin_outils(env_file, outils_path))
    marqueur = marqueur or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(env_file))),
        "fabsuite-active-channel",
    )
    canal = str(channel or "").strip().lower()
    if canal not in ("stable", "beta"):
        canal = lire_canal_marqueur(marqueur)
    dossier = str(install_dir or "").strip()
    if not dossier:
        dossier = str(env.get("INSTALL_DIR") or "").strip()
        dossier = dossier.replace("$HOME", os.path.expanduser("~"))
        dossier = dossier.replace("${HOME}", os.path.expanduser("~"))
        if dossier.startswith("~/"):
            dossier = os.path.join(os.path.expanduser("~"), dossier[2:])
    if not dossier:
        dossier = os.path.join(os.path.expanduser("~"), modes.DOSSIER_STABLE_NOM)
    fiche_path = fiche_path or os.path.join(
        os.path.dirname(os.path.abspath(marqueur)),
        modes.FICHIER_FICHE_INSTALLATION,
    )
    fiche = construire_fiche(env, dossier, canal, docker_host, outils=outils)
    ecrire_fiche(fiche, fiche_path)
    return fiche


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description="Fiche d'état FabLab Suite")
    sous = parseur.add_subparsers(dest="action", required=True)
    regen = sous.add_parser("regenerer", help="Écrire la fiche depuis l'état du serveur")
    regen.add_argument("--env-file", required=True)
    regen.add_argument("--channel", default="")
    regen.add_argument("--install-dir", default="")
    regen.add_argument("--marqueur", default="")
    regen.add_argument("--fiche", default="")
    regen.add_argument("--docker-host", default="")
    regen.add_argument("--outils", default="")
    lire = sous.add_parser("lire", help="Valider et afficher une fiche")
    lire.add_argument("--fiche", required=True)
    args = parseur.parse_args(argv)
    if args.action == "lire":
        fiche, erreur = lire_fiche(args.fiche)
        if fiche is None:
            print(f"[fiche] ERREUR: {erreur}")
            return 1
        print(json.dumps(fiche, ensure_ascii=False))
        return 0
    try:
        fiche = regenerer_fiche(
            args.env_file,
            channel=args.channel,
            install_dir=args.install_dir,
            marqueur=args.marqueur,
            fiche_path=args.fiche,
            docker_host=args.docker_host,
            outils_path=args.outils,
        )
    except Exception as exc:
        print(f"[fiche] ERREUR: {exc}")
        return 1
    print(json.dumps(fiche, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
