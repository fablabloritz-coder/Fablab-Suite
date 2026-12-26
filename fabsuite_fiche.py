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
import tempfile
from datetime import datetime, timezone
from typing import Any

import fabsuite_modes as modes

SCHEMA = 1
# Marqueur de version, vérifié par le GUI avant d'envoyer ce module.
FICHE_API_VERSION = 1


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
) -> dict[str, Any]:
    """Construit la fiche complète à partir de l'environnement du canal actif."""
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
    return {
        "schema": SCHEMA,
        "api_version": FICHE_API_VERSION,
        "channel": canal,
        "docker_host": moteur,
        "install_dir": str(install_dir or "").rstrip("/"),
        "generated_at": maintenant
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "apps": applicatifs,
    }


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
        os.chmod(temporaire, 0o644)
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
) -> dict[str, Any]:
    env = lire_env(env_file)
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
    fiche = construire_fiche(env, dossier, canal, docker_host)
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
        )
    except Exception as exc:
        print(f"[fiche] ERREUR: {exc}")
        return 1
    print(json.dumps(fiche, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
