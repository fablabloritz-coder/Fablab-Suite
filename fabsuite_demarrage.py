#!/usr/bin/env python3
"""Contrôle de démarrage FabLab Suite.

Vérifie, pour un canal (stable ou bêta), que chaque application :

- a son port tenu par le bon moteur Docker (pas par un conteneur homonyme de
  l'autre moteur, ni par un autre logiciel) ;
- tourne dans le conteneur attendu ;
- répond sur son port ;
- sert la version du code installé dans son dossier.

Le module est utilisable seul après un redémarrage :

    python3 fabsuite_demarrage.py --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
    python3 fabsuite_demarrage.py --env-file ... --beta-env-file ~/fablab-suite-beta/.env
    python3 fabsuite_demarrage.py --json --env-file ...

Code de sortie : 0 si tout est vert, 1 si une application est bloquée
(ancienne image, mauvais moteur, port occupé, version incorrecte, app absente),
2 si l'appel est invalide.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any

import fabsuite_modes as modes

APPS = tuple(
    (
        app["id"],
        app["label"],
        app["port_key"],
        app["port"],
        modes.APP_VERSION_FILES[app["id"]],
    )
    for app in modes.APPS
)

SOCKETS_CANDIDATS = modes.SOCKETS_DOCKER
SOCKET_DEFAUT = modes.SOCKET_DOCKER_DEFAUT
# Repli si la copie distante de fabsuite_modes.py est plus ancienne.
SONDES_PUBLIQUES = getattr(
    modes, "SONDES_PUBLIQUES", {"fabinventory": "/admin/login"}
)
# Marqueur de version du module, vérifié par le GUI avant de le juger à jour.
DEMARRAGE_API_VERSION = 3
VERSION_RE = re.compile(r"""^APP_VERSION\s*=\s*["']([^"']+)["']""", re.MULTILINE)
PORT_RE = re.compile(r"(?::|^|[,\s])(\d+)->")


def parse_env(texte: str) -> dict[str, str]:
    """Lit un fichier KEY=valeur sans l'exécuter."""
    valeurs: dict[str, str] = {}
    for ligne in (texte or "").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, valeur = ligne.partition("=")
        cle = cle.strip()
        if cle.startswith("export "):
            cle = cle[len("export "):].strip()
        if not cle:
            continue
        valeur = valeur.strip()
        if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in "\"'":
            valeur = valeur[1:-1]
        valeurs[cle] = valeur
    return valeurs


def lire_env(chemin: str) -> dict[str, str]:
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            return parse_env(flux.read())
    except OSError:
        return {}


def resoudre_dossier_installation(env: dict[str, str], env_file: str) -> str:
    """Dossier du code installé (INSTALL_DIR), avec $HOME et ~ développés."""
    brut = str(env.get("INSTALL_DIR") or "").strip()
    home = os.path.expanduser("~")
    brut = brut.replace("${HOME}", home).replace("$HOME", home)
    if brut == "~":
        brut = home
    elif brut.startswith("~/"):
        brut = home + brut[1:]
    if not brut:
        brut = os.path.join(home, modes.DOSSIER_STABLE_NOM)
    if not os.path.isabs(brut):
        brut = os.path.join(os.path.dirname(os.path.abspath(env_file)), brut)
    return os.path.normpath(brut)


def _moteur_depuis_fiche(env_file: str) -> str:
    """Moteur Docker ecrit dans la fiche d'etat, ou chaine vide."""
    if not env_file:
        return ""
    home = os.path.dirname(os.path.dirname(os.path.abspath(env_file)))
    chemin = os.path.join(home, modes.FICHIER_FICHE_INSTALLATION)
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            donnees = json.load(flux)
    except (OSError, ValueError):
        return ""
    if not isinstance(donnees, dict):
        return ""
    return str(donnees.get("docker_host") or "").strip()


def _moteur_cible(env: dict[str, str], env_file: str) -> str:
    """Moteur de l'installation : env, puis fiche d'etat, puis defaut."""
    hote = str(env.get("DOCKER_HOST") or "").strip()
    if hote:
        return hote
    hote = _moteur_depuis_fiche(env_file)
    return hote or SOCKET_DEFAUT


def nom_conteneur(app_id: str, canal: str) -> str:
    return (
        f"{app_id}{modes.CONTAINER_BETA_SUFFIX}" if canal == "beta" else app_id
    )


def nom_agent(canal: str) -> str:
    return (
        modes.CONTAINER_ADMIN_AGENT_BETA
        if canal == "beta"
        else modes.CONTAINER_ADMIN_AGENT
    )


def port_app(env: dict[str, str], cle: str, defaut: int) -> int:
    valeur = str(env.get(cle) or "").strip()
    return int(valeur) if valeur.isdigit() and 0 < int(valeur) < 65536 else defaut


def ports_publies(ports: str) -> list[int]:
    return [int(p) for p in PORT_RE.findall(str(ports or ""))]


def version_attendue(dossier: str, fichier: str) -> str:
    """Version APP_VERSION du code installé, ou chaîne vide si illisible."""
    chemin = os.path.join(dossier, fichier)
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            texte = flux.read()
    except OSError:
        return ""
    trouve = VERSION_RE.search(texte)
    return trouve.group(1).strip() if trouve else ""


def _publie_port(conteneur: dict[str, Any], port: int) -> bool:
    return port in ports_publies(str(conteneur.get("ports") or ""))


def _analyse_app(
    app_id: str,
    label: str,
    port: int,
    canal: str,
    moteur_cible: str,
    conteneurs: list[dict[str, Any]],
    http: dict[str, Any] | None,
    attendue: str,
    conteneur_attendu: str = "",
) -> dict[str, Any]:
    attendu = conteneur_attendu or nom_conteneur(app_id, canal)
    autres_moteurs = [
        c
        for c in conteneurs
        if str(c.get("socket") or "") != moteur_cible
        and (str(c.get("name") or "") == attendu)
    ]
    autres_sur_port = [
        c
        for c in conteneurs
        if str(c.get("socket") or "") != moteur_cible
        and _publie_port(c, port)
        and str(c.get("state") or "").lower() == "running"
    ]
    cible = [
        c
        for c in conteneurs
        if str(c.get("socket") or "") == moteur_cible
        and str(c.get("name") or "") == attendu
    ]
    cible_conteneur = cible[0] if cible else None
    cible_etat = str((cible_conteneur or {}).get("state") or "").lower()
    sur_port_cible = [
        c
        for c in conteneurs
        if str(c.get("socket") or "") == moteur_cible
        and _publie_port(c, port)
        and str(c.get("state") or "").lower() == "running"
    ]

    serveur = http or {}
    servie = str(serveur.get("version") or "").strip()
    hote_http = str(serveur.get("hote") or "").strip()
    image = str((cible_conteneur or {}).get("image") or "")
    resultat: dict[str, Any] = {
        "app": app_id,
        "label": label,
        "port": port,
        "container": attendu,
        "state": "ok",
        "cause": "",
        "action": "",
        "detail": "",
        "served_version": servie,
        "expected_version": attendue,
        "engine": moteur_cible,
        "image": image,
        "http": bool(serveur.get("ok")),
        "health": bool(serveur.get("health_ok")),
    }

    # 1. Un conteneur homonyme de l'autre moteur existe encore.
    if autres_moteurs:
        ancien = autres_moteurs[0]
        socket_autre = str(ancien.get("socket") or "")
        etat_ancien = str(ancien.get("state") or "").lower()
        publie = _publie_port(ancien, port) and etat_ancien == "running"
        if publie or autres_sur_port:
            detail = (
                f"Version servie : {servie or 'inconnue'} ; "
                f"version attendue : {attendue or 'inconnue'}."
            )
            resultat.update(
                state="blocked",
                cause=(
                    f"Une ancienne image a pris la place de {label} : le port "
                    f"{port} est tenu par le conteneur {ancien.get('name')} du "
                    f"moteur {socket_autre}, pas par le moteur de la suite "
                    f"({moteur_cible})."
                ),
                action=(
                    "Clique sur « Installer la suite » : le garde-fou retire le "
                    "conteneur de l'autre moteur, puis relance les cinq "
                    "applications avec les bonnes images."
                ),
                detail=detail,
            )
            return resultat
        resultat.update(
            state="attention",
            cause=(
                f"Un conteneur homonyme {ancien.get('name')} existe encore sur "
                f"l'autre moteur {socket_autre}. Au prochain redémarrage, il "
                f"peut reprendre le port {port} à la place de {label}."
            ),
            action=(
                "Clique sur « Installer la suite » : le garde-fou supprime ce "
                "doublon sans toucher aux données."
            ),
        )

    # 1 bis. Un conteneur étranger de l'autre moteur publie déjà le port.
    if autres_sur_port and not autres_moteurs:
        premier = autres_sur_port[0]
        resultat.update(
            state="blocked",
            cause=(
                f"Le port {port} de {label} est tenu par le conteneur "
                f"{premier.get('name')} du moteur {premier.get('socket')}, "
                f"pas par le moteur de la suite ({moteur_cible})."
            ),
            action=(
                "Clique sur « Installer la suite ». Si le conflit reste, ouvre "
                "le mode avancé pour voir quel conteneur tient ce port."
            ),
        )
        return resultat

    # 2. Un autre conteneur du moteur cible publie le port.
    intrus = [
        c
        for c in sur_port_cible
        if str(c.get("name") or "") != attendu
    ]
    if intrus:
        premier = intrus[0]
        resultat.update(
            state="blocked",
            cause=(
                f"Le port {port} de {label} est tenu par le conteneur "
                f"{premier.get('name')} sur le moteur de la suite "
                f"({moteur_cible}), pas par {attendu}."
            ),
            action=(
                "Clique sur « Installer la suite ». Si le conflit reste, ouvre "
                "le mode avancé pour voir quel conteneur tient ce port."
            ),
        )
        return resultat

    # 3. Le conteneur attendu manque ou n'est pas démarré.
    if cible_conteneur is None:
        resultat.update(
            state="blocked",
            cause=(
                f"Le conteneur {attendu} est absent du moteur de la suite "
                f"({moteur_cible}) : {label} ne tourne pas."
            ),
            action=(
                "Clique sur « Installer la suite » pour redémarrer les cinq "
                "applications sur le bon moteur."
            ),
        )
        return resultat
    if cible_etat != "running":
        resultat.update(
            state="blocked",
            cause=(
                f"Le conteneur {attendu} n'est pas démarré (état "
                f"« {cible_etat or 'inconnu'} ») : {label} ne répond pas."
            ),
            action=(
                "Clique sur « Installer la suite » pour relancer les "
                "applications."
            ),
        )
        return resultat
    if not _publie_port(cible_conteneur, port):
        resultat.update(
            state="blocked",
            cause=(
                f"Le port {port} de {label} n'est pas publié par le conteneur "
                f"{attendu} sur le moteur de la suite ({moteur_cible})."
            ),
            action=(
                "Clique sur « Installer la suite » pour recréer le conteneur "
                "avec le bon port."
            ),
        )
        return resultat

    # 4. L'application doit répondre sur son port.
    if not serveur.get("ok"):
        erreur = str(serveur.get("error") or "aucune réponse").strip()
        resultat.update(
            state="blocked",
            cause=(
                f"{label} ne répond pas sur le port {port} "
                f"({hote_http or modes.LOOPBACK} : "
                f"{erreur})."
            ),
            action=(
                "L'application est marquée en marche mais son port ne répond "
                "pas. Clique sur « Installer la suite » ; si l'échec revient, "
                "lis ses journaux dans « Espace & maintenance »."
            ),
        )
        return resultat

    # 5. La version servie doit être celle du code installé.
    if attendue and servie and servie != attendue:
        resultat.update(
            state="blocked",
            cause=(
                f"Une ancienne image a pris la place de {label} : le port "
                f"{port} répond en version {servie}, alors que le code "
                f"installé est en version {attendue}."
            ),
            action=(
                "Clique sur « Installer la suite » pour reconstruire et "
                "relancer les applications avec le code installé."
            ),
            detail=(
                f"Conteneur {attendu}"
                + (f", image {image}" if image else "")
                + f", moteur {moteur_cible}."
            ),
        )
        return resultat
    if not attendue:
        resultat.update(
            state="attention",
            cause=(
                f"La version de référence de {label} est introuvable dans le "
                "dossier installé : impossible de confirmer la version servie."
            ),
            action=(
                "Vérifie que le dossier d'installation contient le code de "
                "l'application, ou clique sur « Audit serveur »."
            ),
        )
        return resultat

    # 6. Le contrôle de santé doit aussi répondre.
    if not serveur.get("health_ok"):
        resultat.update(
            state="blocked",
            cause=(
                f"{label} répond en version {servie or 'inconnue'}, mais son "
                "contrôle de santé échoue sur le port "
                f"{port}."
            ),
            action=(
                "Clique sur « Installer la suite ». Si le contrôle échoue "
                "encore, lis les journaux de l'application."
            ),
        )
        return resultat

    if servie:
        resultat["detail"] = (
            f"{label} répond en version {servie} sur le port {port} "
            f"(conteneur {attendu}, moteur {moteur_cible})."
        )
    else:
        resultat["detail"] = (
            f"{label} répond sur le port {port} "
            f"(conteneur {attendu}, moteur {moteur_cible})."
        )
    return resultat


def analyser_canal(
    canal: str,
    env: dict[str, str],
    conteneurs: list[dict[str, Any]],
    http: dict[str, dict[str, Any]],
    dossier: str,
) -> dict[str, Any]:
    """Analyse pure d'un canal : contenants Docker, réponses HTTP et versions."""
    moteur_cible = str(env.get("DOCKER_HOST") or SOCKET_DEFAUT).strip() or SOCKET_DEFAUT
    apps: list[dict[str, Any]] = []
    for app_id, label, cle, defaut, fichier in APPS:
        port = port_app(env, cle, defaut)
        attendue = version_attendue(dossier, fichier)
        apps.append(
            _analyse_app(
                app_id,
                label,
                port,
                canal,
                moteur_cible,
                conteneurs,
                http.get(app_id),
                attendue,
            )
        )

    bloques = [a for a in apps if a["state"] == "blocked"]
    attentions = [a for a in apps if a["state"] == "attention"]
    if bloques:
        etat = "blocked"
        resume = " ".join(
            f"{a['cause']}" for a in bloques[:2]
        )
        if len(bloques) > 2:
            resume += f" ({len(bloques) - 2} autre(s) application(s) bloquée(s).)"
    elif attentions:
        etat = "attention"
        resume = " ".join(a["cause"] for a in attentions[:2])
    else:
        etat = "ok"
        nom = "bêta" if canal == "beta" else "stable"
        resume = (
            f"Les cinq applications {nom} répondent avec la bonne version "
            "sur le bon moteur Docker."
        )
    return {
        "name": canal,
        "install_dir": dossier,
        "engine": moteur_cible,
        "state": etat,
        "summary": resume,
        "apps": apps,
    }


def _lire_conteneurs(moteur: str, timeout: float) -> list[dict[str, Any]] | None:
    """Conteneurs d'un moteur Docker, ou None si le moteur ne répond pas."""
    commande = ["docker", "-H", moteur, "ps", "-a", "--format", "{{json .}}"]
    try:
        process = subprocess.run(
            commande, capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if process.returncode != 0:
        return None
    conteneurs: list[dict[str, Any]] = []
    for ligne in (process.stdout or "").splitlines():
        ligne = ligne.strip()
        if not ligne.startswith("{"):
            continue
        try:
            element = json.loads(ligne)
        except ValueError:
            continue
        if not isinstance(element, dict):
            continue
        conteneurs.append(
            {
                "socket": moteur,
                "name": str(element.get("Names") or "").lstrip("/"),
                "state": str(element.get("State") or ""),
                "status": str(element.get("Status") or ""),
                "ports": str(element.get("Ports") or ""),
                "image": str(element.get("Image") or ""),
            }
        )
    return conteneurs


def collecter_conteneurs(moteur_cible: str, timeout: float = 8.0) -> list[dict[str, Any]]:
    sockets: list[str] = [moteur_cible]
    for candidat in SOCKETS_CANDIDATS:
        if candidat not in sockets:
            sockets.append(candidat)
    conteneurs: list[dict[str, Any]] = []
    for socket in sockets:
        if socket.startswith("unix://") and socket != moteur_cible:
            if not os.path.exists(socket[len("unix://"):]):
                continue
        trouves = _lire_conteneurs(socket, timeout)
        if trouves:
            conteneurs.extend(trouves)
    return conteneurs


def _get_json(url: str, timeout: float) -> tuple[bool, Any, str]:
    demande = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(demande, timeout=timeout) as reponse:
            code = getattr(reponse, "status", 200)
            corps = reponse.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as erreur:
        return False, None, f"HTTP {erreur.code}"
    except (urllib.error.URLError, OSError, TimeoutError) as erreur:
        return False, None, str(getattr(erreur, "reason", erreur))
    if code >= 400:
        return False, None, f"HTTP {code}"
    try:
        return True, json.loads(corps), ""
    except ValueError:
        return False, None, "réponse illisible"


def _sonde_http(url: str, timeout: float) -> tuple[bool, str]:
    """Sonde une page publique : vrai si le serveur repond sans erreur HTTP."""
    demande = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(demande, timeout=timeout) as reponse:
            code = getattr(reponse, "status", 200)
            reponse.read()
    except urllib.error.HTTPError as erreur:
        return False, f"HTTP {erreur.code}"
    except (urllib.error.URLError, OSError, TimeoutError) as erreur:
        return False, str(getattr(erreur, "reason", erreur))
    if code >= 400:
        return False, f"HTTP {code}"
    return True, ""


def interroger_apps(env: dict[str, str], timeout: float = 4.0) -> dict[str, dict[str, Any]]:
    resultats: dict[str, dict[str, Any]] = {}
    for app_id, _label, cle, defaut, _fichier in APPS:
        port = port_app(env, cle, defaut)
        resultat: dict[str, Any] = {
            "ok": False,
            "version": "",
            "hote": f"{modes.LOOPBACK}:{port}",
            "health_ok": False,
            "error": "",
        }
        sonde = SONDES_PUBLIQUES.get(app_id)
        ok, manifeste, erreur = _get_json(
            f"http://{modes.LOOPBACK}:{port}{modes.CHEMIN_MANIFESTE_SUITE}",
            timeout,
        )
        if not ok or not isinstance(manifeste, dict):
            resultat["error"] = erreur or "manifeste illisible"
            resultats[app_id] = resultat
            continue
        resultat["ok"] = True
        resultat["version"] = str(manifeste.get("version") or "").strip()
        if sonde:
            # Contrôle de santé sur une page publique, sans appel a l'API
            # protegee /api/fabsuite/health (qui repond 401 sans session).
            ok_sante, erreur_sante = _sonde_http(
                f"http://{modes.LOOPBACK}:{port}{sonde}", timeout
            )
            resultat["health_ok"] = ok_sante
            if not ok_sante:
                resultat["error"] = erreur_sante
        else:
            ok_sante, sante, _erreur_sante = _get_json(
                f"http://{modes.LOOPBACK}:{port}{modes.CHEMIN_SANTE_SUITE}", timeout
            )
            resultat["health_ok"] = bool(
                ok_sante
                and isinstance(sante, dict)
                and str(sante.get("status") or "").lower() == "ok"
            )
        resultats[app_id] = resultat
    return resultats


def _canal_beta_actif(
    env_file: str, conteneurs: list[dict[str, Any]]
) -> bool:
    """Vrai si le canal actif est la beta (marqueur, puis fiche d'etat).

    Le marqueur ecrit par la bascule gagne ; sans marqueur, la fiche d'etat
    donne le canal. Les conteneurs -beta ne servent que d'ancien repli quand
    ni le marqueur ni la fiche ne sont lisibles : un conteneur beta oublie ne
    doit jamais afficher un bandeau beta sur une installation stable.
    """
    home = os.path.dirname(os.path.dirname(os.path.abspath(env_file)))
    marqueur = os.path.join(home, modes.FICHIER_MARQUEUR_CANAL)
    try:
        with open(marqueur, "r", encoding="utf-8", errors="replace") as flux:
            canal = flux.read().strip().lower()
        if canal in ("stable", "beta"):
            return canal == "beta"
    except OSError:
        pass
    fiche = os.path.join(home, modes.FICHIER_FICHE_INSTALLATION)
    try:
        with open(fiche, "r", encoding="utf-8", errors="replace") as flux:
            donnees = json.load(flux)
        canal_fiche = str((donnees or {}).get("channel") or "").strip().lower()
        if canal_fiche in ("stable", "beta"):
            return canal_fiche == "beta"
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return any(
        str(conteneur.get("name") or "").endswith(modes.CONTAINER_BETA_SUFFIX)
        and str(conteneur.get("state") or "").lower() == "running"
        for conteneur in conteneurs or []
    )


def interroger_fiche(
    fiche: dict[str, Any], timeout: float = 4.0
) -> dict[str, dict[str, Any]]:
    """Interroge chaque app aux adresses exactes de la fiche (version + sonde)."""
    resultats: dict[str, dict[str, Any]] = {}
    for app in modes.APPS:
        app_id = app["id"]
        entree = (fiche.get("apps") or {}).get(app_id) or {}
        resultat: dict[str, Any] = {
            "ok": False,
            "version": "",
            "hote": str(entree.get("local_url") or ""),
            "health_ok": False,
            "error": "",
        }
        manifest_url = str(entree.get("manifest_url") or "")
        health_url = str(entree.get("health_url") or "")
        if not manifest_url or not health_url:
            resultat["error"] = "adresse absente de la fiche"
            resultats[app_id] = resultat
            continue
        ok, manifeste, erreur = _get_json(manifest_url, timeout)
        if not ok or not isinstance(manifeste, dict):
            resultat["error"] = erreur or "manifeste illisible"
            resultats[app_id] = resultat
            continue
        resultat["ok"] = True
        resultat["version"] = str(manifeste.get("version") or "").strip()
        if str(entree.get("health_kind") or "json") == "page":
            ok_sante, erreur_sante = _sonde_http(health_url, timeout)
            resultat["health_ok"] = ok_sante
            if not ok_sante:
                resultat["error"] = erreur_sante
        else:
            ok_sante, sante, erreur_sante = _get_json(health_url, timeout)
            resultat["health_ok"] = bool(
                ok_sante
                and isinstance(sante, dict)
                and str(sante.get("status") or "").lower() == "ok"
            )
            if not resultat["health_ok"]:
                resultat["error"] = erreur_sante or "santé non OK"
        resultats[app_id] = resultat
    return resultats


def analyser_fiche(
    fiche: dict[str, Any],
    conteneurs: list[dict[str, Any]],
    http: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Analyse le canal décrit par la fiche, sans recalculer ports ni noms."""
    canal = str(fiche.get("channel") or "stable")
    moteur_cible = str(fiche.get("docker_host") or SOCKET_DEFAUT)
    dossier = str(fiche.get("install_dir") or "")
    apps: list[dict[str, Any]] = []
    for app in modes.APPS:
        app_id = app["id"]
        entree = (fiche.get("apps") or {}).get(app_id) or {}
        try:
            port = int(entree.get("port") or 0)
        except (TypeError, ValueError):
            port = 0
        attendue = version_attendue(dossier, modes.APP_VERSION_FILES[app_id])
        apps.append(
            _analyse_app(
                app_id,
                str(entree.get("label") or app["label"]),
                port,
                canal,
                moteur_cible,
                conteneurs,
                http.get(app_id),
                attendue,
                conteneur_attendu=str(entree.get("container") or ""),
            )
        )
    bloques = [a for a in apps if a["state"] == "blocked"]
    attentions = [a for a in apps if a["state"] == "attention"]
    if bloques:
        etat = "blocked"
        resume = " ".join(f"{a['cause']}" for a in bloques[:2])
        if len(bloques) > 2:
            resume += f" ({len(bloques) - 2} autre(s) application(s) bloquée(s).)"
    elif attentions:
        etat = "attention"
        resume = " ".join(a["cause"] for a in attentions[:2])
    else:
        etat = "ok"
        nom = "bêta" if canal == "beta" else "stable"
        resume = (
            f"Les cinq applications {nom} répondent avec la bonne version "
            "sur le bon moteur Docker."
        )
    return {
        "name": canal,
        "install_dir": dossier,
        "engine": moteur_cible,
        "state": etat,
        "summary": resume,
        "apps": apps,
        "from_fiche": True,
    }


def valider_fiche_chargee(fiche: Any) -> str:
    """Message si la fiche JSON est inutilisable, sinon chaîne vide."""
    if not isinstance(fiche, dict):
        return "la fiche n'est pas un objet JSON"
    if fiche.get("schema") != 1:
        return "version de fiche inconnue"
    if str(fiche.get("channel") or "").strip().lower() not in ("stable", "beta"):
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
        if not str(entree.get("container") or "").strip():
            return f"conteneur absent pour {app['id']}"
        if not isinstance(entree.get("port"), int) or entree.get("port") <= 0:
            return f"port invalide pour {app['id']}"
        for cle in ("local_url", "health_url", "manifest_url"):
            if not str(entree.get(cle) or "").strip():
                return f"champ {cle} absent pour {app['id']}"
    return ""


def verifier_fiche(
    fiche: dict[str, Any], timeout: float = 4.0
) -> dict[str, Any]:
    """Contrôle de démarrage à partir de la seule fiche d'état."""
    moteur = str(fiche.get("docker_host") or SOCKET_DEFAUT).strip() or SOCKET_DEFAUT
    conteneurs = _lire_conteneurs(moteur, timeout) or []
    http = interroger_fiche(fiche, timeout)
    rapport = analyser_fiche(fiche, conteneurs, http)
    rapport["fiche"] = True
    return rapport


def verifier_canal(
    env_file: str,
    canal: str | None = None,
    timeout: float = 4.0,
    conteneurs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    env = lire_env(env_file)
    dossier = resoudre_dossier_installation(env, env_file)
    if not canal:
        canal = "beta" if str(env.get("FABSUITE_CHANNEL") or "").lower() == "beta" else "stable"
    moteur_cible = _moteur_cible(env, env_file)
    if conteneurs is None:
        conteneurs = collecter_conteneurs(moteur_cible)
    http = interroger_apps(env, timeout)
    env_analyse = dict(env)
    env_analyse["DOCKER_HOST"] = moteur_cible
    rapport = analyser_canal(canal, env_analyse, conteneurs, http, dossier)
    rapport["env_file"] = env_file
    return rapport


def rapport_complet(
    env_file: str, beta_env_file: str = "", timeout: float = 4.0
) -> dict[str, Any]:
    env = lire_env(env_file)
    moteur_cible = _moteur_cible(env, env_file)
    conteneurs = collecter_conteneurs(moteur_cible)
    # Un ancien dossier bêta laissé sur le serveur ne doit pas être contrôlé
    # quand la bêta n'est pas active : sinon ses cinq conteneurs -beta
    # absents bloquent le démarrage alors que le stable est sain. À l'inverse,
    # quand la bêta est active, seul son canal est contrôlé.
    beta_actif = bool(
        beta_env_file
        and os.path.isfile(beta_env_file)
        and _canal_beta_actif(env_file, conteneurs)
    )
    if beta_actif:
        canaux = [verifier_canal(beta_env_file, "beta", timeout, conteneurs)]
    else:
        canaux = [verifier_canal(env_file, None, timeout, conteneurs)]
    bloques = [c for c in canaux if c["state"] == "blocked"]
    attentions = [c for c in canaux if c["state"] == "attention"]
    if bloques:
        etat = "blocked"
        resume = " ".join(c["summary"] for c in bloques)
    elif attentions:
        etat = "attention"
        resume = " ".join(c["summary"] for c in attentions)
    else:
        etat = "ok"
        resume = "Démarrage correct : les applications attendues répondent avec la bonne version sur le bon moteur Docker."
    return {
        "state": etat,
        "summary": resume,
        "channels": canaux,
    }


def texte_francais(rapport: dict[str, Any]) -> str:
    lignes = [f"Démarrage : {rapport.get('summary', '')}"]
    for canal in rapport.get("channels") or []:
        lignes.append("")
        lignes.append(
            f"[{canal.get('name', '?')}] {canal.get('summary', '')} "
            f"(moteur {canal.get('engine', '?')}, code {canal.get('install_dir', '?')})"
        )
        for app in canal.get("apps") or []:
            marque = {"ok": "OK", "attention": "ATTENTION", "blocked": "BLOQUE"}.get(
                app.get("state"), str(app.get("state"))
            )
            lignes.append(
                f"  {marque:9} {app.get('label')} port {app.get('port')} : "
                f"servie {app.get('served_version') or '?'} / attendue "
                f"{app.get('expected_version') or '?'}"
            )
            if app.get("cause"):
                lignes.append(f"            {app['cause']}")
            if app.get("detail"):
                lignes.append(f"            {app['detail']}")
            if app.get("action"):
                lignes.append(f"            Action : {app['action']}")
    return "\n".join(lignes)


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(
        description="Contrôle de démarrage FabLab Suite (ports, moteur, versions)."
    )
    parseur.add_argument(
        "--env-file",
        default="",
        help="Fichier d'environnement du canal principal (stable ou bêta).",
    )
    parseur.add_argument(
        "--fiche",
        default="",
        help="Fiche d'état de l'installation, seule source des ports et conteneurs.",
    )
    parseur.add_argument(
        "--beta-env-file",
        default="",
        help="Fichier d'environnement de la bêta, pour la vérifier aussi.",
    )
    parseur.add_argument("--json", action="store_true", help="Sortie JSON.")
    parseur.add_argument(
        "--timeout",
        type=float,
        default=4.0,
        help="Délai HTTP et Docker par appel (secondes).",
    )
    args = parseur.parse_args(argv)
    if args.fiche:
        try:
            with open(args.fiche, "r", encoding="utf-8", errors="replace") as flux:
                fiche = json.load(flux)
        except (OSError, ValueError) as exc:
            message = f"Fiche d'état illisible : {exc}"
            if args.json:
                print(json.dumps({"state": "blocked", "summary": message, "channels": []}))
            else:
                print(f"ERREUR: {message}")
            return 1
        erreur_fiche = valider_fiche_chargee(fiche)
        if erreur_fiche:
            message = f"Fiche d'état illisible : {erreur_fiche}"
            if args.json:
                print(json.dumps({"state": "blocked", "summary": message, "channels": []}))
            else:
                print(f"ERREUR: {message}")
            return 1
        canal = verifier_fiche(fiche, args.timeout)
        rapport = {
            "state": canal["state"],
            "summary": canal["summary"],
            "channels": [canal],
            "fiche": True,
        }
    elif args.env_file and os.path.isfile(args.env_file):
        rapport = rapport_complet(args.env_file, args.beta_env_file, args.timeout)
    else:
        message = f"Fichier d'environnement introuvable : {args.env_file}"
        if args.json:
            print(json.dumps({"state": "blocked", "summary": message, "channels": []}))
        else:
            print(f"ERREUR: {message}")
        return 1
    if args.json:
        print(json.dumps(rapport, ensure_ascii=False))
    else:
        print(texte_francais(rapport))
    return 0 if rapport["state"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
