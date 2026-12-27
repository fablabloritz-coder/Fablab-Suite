#!/usr/bin/env python3
"""Pilotage des outils de diagnostic declares dans la fiche d'etat.

Aucune adresse, aucun port et aucun nom de conteneur n'est ecrit ici : tout
vient de la section facultative `outils` de `fabsuite-install-state.json`
(moteur Docker, conteneurs, URL, sonde, sauvegarde, reinitialisation).

Le module est execute sur le serveur par le centre de controle. Il n'emploie
que des arguments de liste pour Docker (jamais de shell). Les actions et le
statut ne renvoient jamais un mot de passe ; seule la commande explicite
`credentials` le rend au GUI, qui ne journalise pas sa sortie.

Aucune dependance hors bibliotheque standard.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import secrets
import string
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

import fabsuite_fiche as fiche_mod
import fabsuite_modes as modes

# Marqueur de version, verifie par le GUI avant d'envoyer ce module.
OUTILS_API_VERSION = 2
_RETENTION_SAUVEGARDES_DEFAUT = 7
COMPTES_SCHEMA = 1

_ETATS_ARRETES = {"exited", "dead", "created", "paused", "restarting", "removing"}
_ALPHABET_MOT_DE_PASSE = (
    string.ascii_letters + string.digits + "!@#%+-_"
)


def _parser_rapport(sortie: str) -> dict[str, Any] | None:
    for ligne in reversed((sortie or "").splitlines()):
        texte = ligne.strip()
        if texte.startswith("{") and texte.endswith("}"):
            try:
                element = json.loads(texte)
            except ValueError:
                continue
            if isinstance(element, dict):
                return element
    return None


def _trouver_outil(fiche: dict[str, Any], outil_id: str) -> dict[str, Any] | None:
    for outil in fiche.get("outils") or []:
        if isinstance(outil, dict) and str(outil.get("id") or "") == outil_id:
            return outil
    return None


def _trouver_outil_par_id(fiche: dict[str, Any], outil_id: str) -> dict[str, Any] | None:
    return _trouver_outil(fiche, str(outil_id or "").strip().lower())


def _outil_journaux(fiche: dict[str, Any]) -> dict[str, Any] | None:
    for outil in fiche.get("outils") or []:
        if isinstance(outil, dict) and outil.get("logs_viewer") is True:
            return outil
    return None


def _commande_docker(
    moteur: str,
    arguments: list[str],
    *,
    timeout: int = 30,
    entree: str | None = None,
) -> subprocess.CompletedProcess:
    if not str(moteur or "").strip():
        raise ValueError("moteur Docker absent de la fiche")
    return subprocess.run(
        ["docker", "-H", moteur, *arguments],
        input=entree,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _lire_conteneurs(moteur: str) -> tuple[dict[str, dict[str, Any]], str]:
    """Etat de tous les conteneurs vus par le moteur de la fiche."""
    try:
        resultat = _commande_docker(
            moteur,
            ["ps", "-a", "--format", "{{json .}}"],
            timeout=30,
        )
    except Exception as exc:
        return {}, f"moteur Docker injoignable ({exc})"
    if resultat.returncode != 0:
        detail = (resultat.stderr or resultat.stdout or "").strip()[:200]
        return {}, "moteur Docker injoignable" + (f" : {detail}" if detail else "")
    conteneurs: dict[str, dict[str, Any]] = {}
    for ligne in (resultat.stdout or "").splitlines():
        texte = ligne.strip()
        if not texte.startswith("{"):
            continue
        try:
            element = json.loads(texte)
        except ValueError:
            continue
        if not isinstance(element, dict):
            continue
        nom = str(element.get("Names") or "").split(",")[0].strip().lstrip("/")
        if not nom:
            continue
        conteneurs[nom.lower()] = {
            "name": nom,
            "state": str(element.get("State") or "").strip().lower(),
            "status": str(element.get("Status") or "").strip(),
            "image": str(element.get("Image") or "").strip(),
        }
    return conteneurs, ""


def _lire_memoires(moteur: str) -> dict[str, str]:
    """Memoire courante par conteneur, si Docker stats repond."""
    try:
        resultat = _commande_docker(
            moteur,
            ["stats", "--no-stream", "--format", "{{json .}}"],
            timeout=20,
        )
    except Exception:
        return {}
    if resultat.returncode != 0:
        return {}
    memoires: dict[str, str] = {}
    for ligne in (resultat.stdout or "").splitlines():
        texte = ligne.strip()
        if not texte.startswith("{"):
            continue
        try:
            element = json.loads(texte)
        except ValueError:
            continue
        if not isinstance(element, dict):
            continue
        nom = str(element.get("Name") or element.get("Container") or "").strip()
        usage = str(element.get("MemUsage") or "").strip()
        if nom and usage:
            memoires[nom.lower()] = _memoire_lisible(usage)
    return memoires


def _memoire_lisible(texte: str) -> str:
    def remplacer(correspondance: re.Match) -> str:
        valeur, unite = correspondance.group(1), correspondance.group(2)
        return valeur + {"GiB": " Go", "MiB": " Mo", "KiB": " Ko", "B": " o"}[unite]

    return re.sub(r"(\d+(?:\.\d+)?)\s*(GiB|MiB|KiB|B)\b", remplacer, texte)


def _version_image(image: str) -> str:
    reference = str(image or "").strip().split("@")[0]
    if not reference:
        return ""
    dernier = reference.rsplit("/", 1)[-1]
    if ":" not in dernier:
        return ""
    etiquette = dernier.split(":", 1)[1].strip()
    if not etiquette or etiquette == "latest":
        return ""
    if re.match(r"^v\d", etiquette):
        return etiquette[1:]
    return etiquette


def _sonder(url: str, timeout: float = 4.0) -> tuple[bool, str]:
    """Sonde HTTP exacte de la fiche. Toute erreur reste une incertitude."""
    if not url:
        return False, "sonde absente"
    try:
        requete = urllib.request.Request(
            url, headers={"User-Agent": "FabLab-Suite-Outils/1"}
        )
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            code = int(getattr(reponse, "status", 0) or 0)
            if 200 <= code < 400:
                return True, f"HTTP {code}"
            return False, f"HTTP {code}"
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except Exception as exc:
        return False, f"{type(exc).__name__}"


def _etat_outil(
    outil: dict[str, Any],
    fiche: dict[str, Any],
    conteneurs: dict[str, dict[str, Any]],
    erreur_docker: str,
    memoires: dict[str, str],
    sonde,
) -> dict[str, Any]:
    identifiant = str(outil.get("id") or "")
    noms = [str(nom) for nom in (outil.get("containers") or [])]
    principal = str(outil.get("log_container") or (noms[0] if noms else ""))
    journal = _outil_journaux(fiche)
    resultat: dict[str, Any] = {
        "id": identifiant,
        "label": str(outil.get("label") or identifiant),
        "description": str(outil.get("description") or "").strip(),
        "state": "unknown",
        "state_label": "état inconnu",
        "detail": "",
        "version": "",
        "memory": "",
        "local_url": str(outil.get("local_url") or ""),
        "health_url": str(outil.get("health_url") or ""),
        "can_open": bool(str(outil.get("local_url") or "").strip()),
        "can_logs": bool(
            journal
            and str(journal.get("local_url") or "").strip()
            and noms
        ),
        "can_restart": bool(noms),
        "can_backup": isinstance(outil.get("backup"), dict),
        "can_reset_password": isinstance(outil.get("reinitialisation"), dict),
    }
    if erreur_docker:
        resultat["detail"] = f"État inconnu : {erreur_docker}."
        return resultat
    etats: list[str] = []
    details: list[str] = []
    for nom in noms:
        conteneur = conteneurs.get(nom.lower())
        if not conteneur:
            etats.append("unknown")
            details.append(f"conteneur {nom} introuvable")
            continue
        etat = conteneur.get("state") or ""
        statut = conteneur.get("status") or ""
        if etat in _ETATS_ARRETES:
            etats.append("stopped")
            details.append(f"conteneur {nom} arrêté ({statut or etat})")
        elif etat != "running":
            etats.append("unknown")
            details.append(f"état du conteneur {nom} inconnu ({etat or '?'})")
        elif "(unhealthy)" in statut.lower() or "(health: starting)" in statut.lower():
            etats.append("unknown")
            details.append(f"conteneur {nom} pas encore sain ({statut})")
        else:
            etats.append("running")
    if noms:
        info_principale = conteneurs.get(principal.lower()) or conteneurs.get(noms[0].lower()) or {}
        resultat["version"] = _version_image(str(info_principale.get("image") or ""))
        resultat["memory"] = memoires.get(principal.lower()) or memoires.get(noms[0].lower()) or ""
    if "stopped" in etats:
        resultat["state"] = "stopped"
        resultat["state_label"] = "arrêté"
        resultat["detail"] = " ; ".join(details)
        return resultat
    if "unknown" in etats:
        resultat["state"] = "unknown"
        resultat["detail"] = "État inconnu : " + " ; ".join(details) + "."
        return resultat
    genre = str(
        outil.get("health_kind") or ("http" if outil.get("health_url") else "container")
    ).strip().lower()
    if genre != "container":
        ok, detail = sonde(str(outil.get("health_url") or ""))
        if not ok:
            resultat["state"] = "unknown"
            resultat["detail"] = (
                "État inconnu : conteneurs en marche mais sonde injoignable "
                f"({detail})."
            )
            return resultat
    resultat["state"] = "running"
    resultat["state_label"] = "en marche"
    return resultat


def _chemin_comptes_defaut() -> str:
    dossier = getattr(modes, "DOSSIER_DISTANT_DEFAUT", "~/fabsuite-installer")
    nom = getattr(modes, "FICHIER_COMPTES_OUTILS", "outils-entretien.json")
    return os.path.join(os.path.expanduser(dossier), nom)


def _date_fichier_iso(chemin: str) -> str:
    try:
        horodatage = os.path.getmtime(chemin)
    except OSError:
        horodatage = time.time()
    return datetime.fromtimestamp(horodatage, tz=timezone.utc).isoformat(
        timespec="seconds"
    )


def lire_comptes(chemin: str) -> tuple[dict[str, Any] | None, str]:
    """Registre unique des identifiants des outils, ou None si absent/illisible."""
    if not chemin or not os.path.isfile(chemin):
        return None, "absent"
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            donnees = json.load(flux)
    except (OSError, ValueError) as exc:
        return None, f"illisible ({exc})"
    if not isinstance(donnees, dict) or donnees.get("schema") != COMPTES_SCHEMA:
        return None, "schéma inconnu"
    outils = donnees.get("outils")
    if not isinstance(outils, dict):
        return None, "liste absente"
    propres: dict[str, dict[str, str]] = {}
    for outil_id, entree in outils.items():
        identifiant = str(outil_id or "").strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", identifiant) or not isinstance(
            entree, dict
        ):
            continue
        login = str(entree.get("identifiant") or "").strip()
        mot_de_passe = str(entree.get("mot_de_passe") or "")
        if not login or not mot_de_passe:
            continue
        propres[identifiant] = {
            "url": str(entree.get("url") or "").strip(),
            "identifiant": login,
            "mot_de_passe": mot_de_passe,
            "cree_le": str(entree.get("cree_le") or "").strip(),
            "note": str(entree.get("note") or "").strip(),
        }
    if outils and not propres:
        return None, "entrées invalides"
    return {
        "schema": COMPTES_SCHEMA,
        "mis_a_jour": str(donnees.get("mis_a_jour") or ""),
        "outils": propres,
    }, ""


def ecrire_comptes(chemin: str, registre: dict[str, Any]) -> None:
    """Écrit le registre des identifiants de façon atomique, en 600."""
    if not chemin:
        raise ValueError("chemin du registre des comptes absent")
    donnees = {
        "schema": COMPTES_SCHEMA,
        "mis_a_jour": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "outils": registre.get("outils") or {},
    }
    dossier = os.path.dirname(os.path.abspath(chemin)) or "."
    os.makedirs(dossier, mode=0o700, exist_ok=True)
    temporaire = ""
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=dossier, prefix=".comptes-", delete=False
        ) as flux:
            temporaire = flux.name
            os.chmod(temporaire, 0o600)
            flux.write(
                json.dumps(donnees, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            )
            flux.flush()
            os.fsync(flux.fileno())
        os.replace(temporaire, chemin)
        temporaire = ""
        os.chmod(chemin, 0o600)
    finally:
        if temporaire:
            try:
                os.unlink(temporaire)
            except OSError:
                pass


def _enregistrer_compte(
    chemin: str,
    outil_id: str,
    identifiant: str,
    mot_de_passe: str,
    *,
    url: str = "",
    cree_le: str = "",
    note: str = "",
) -> None:
    """Ajoute ou remplace un compte dans le registre unique (jamais journalisé)."""
    registre, _erreur = lire_comptes(chemin)
    outils_map = dict((registre or {}).get("outils") or {})
    ancien = outils_map.get(outil_id) or {}
    outils_map[outil_id] = {
        "url": ancien.get("url") or url,
        "identifiant": str(identifiant or "").strip(),
        "mot_de_passe": str(mot_de_passe or ""),
        "cree_le": ancien.get("cree_le")
        or cree_le
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": note or ancien.get("note", ""),
    }
    ecrire_comptes(chemin, {"outils": outils_map})


def _lire_identifiants_texte(chemin: str) -> dict[str, str]:
    """Lit un fichier d'identifiants texte (labels français), sans journaliser."""
    resultat: dict[str, str] = {}
    try:
        with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
            lignes = flux.read().splitlines()
    except OSError:
        return resultat
    for indent, brute in enumerate(lignes):
        ligne = brute.strip()
        if not ligne:
            continue
        if indent == 0 and " - " in ligne:
            url = ligne.split(" - ", 1)[1].strip()
            if url.startswith(("http://", "https://")):
                resultat["url"] = url
                continue
        if ":" not in ligne:
            continue
        etiquette, _, valeur = ligne.partition(":")
        etiquette = etiquette.strip().lower()
        valeur = valeur.strip()
        if not valeur:
            continue
        if etiquette in (
            "utilisateur",
            "compte",
            "email",
            "e-mail",
            "identifiant",
            "login",
        ):
            resultat.setdefault("identifiant", valeur)
        elif etiquette in ("mot de passe", "password"):
            resultat.setdefault("mot_de_passe", valeur)
        elif etiquette == "url" and valeur.startswith(("http://", "https://")):
            resultat["url"] = valeur
    return resultat


def _sync_comptes_fiche(fiche: dict[str, Any], chemin: str) -> dict[str, Any]:
    importes: list[str] = []
    ignores: list[str] = []
    for outil in fiche.get("outils") or []:
        if not isinstance(outil, dict):
            continue
        outil_id = str(outil.get("id") or "").strip().lower()
        declaration = outil.get("comptes")
        fichier = (
            str(declaration.get("fichier") or "").strip()
            if isinstance(declaration, dict)
            else ""
        )
        if not outil_id or not fichier:
            continue
        if not os.path.isfile(fichier):
            ignores.append(outil_id)
            continue
        source = _lire_identifiants_texte(fichier)
        if not source.get("identifiant") or not source.get("mot_de_passe"):
            ignores.append(outil_id)
            continue
        _enregistrer_compte(
            chemin,
            outil_id,
            source["identifiant"],
            source["mot_de_passe"],
            url=source.get("url") or str(outil.get("local_url") or ""),
            cree_le=_date_fichier_iso(fichier),
        )
        importes.append(outil_id)
    return {"ok": True, "file": chemin, "imported": importes, "ignored": ignores}


def _synchroniser_si_necessaire(fiche: dict[str, Any], chemin: str) -> None:
    """Importe les sources déclarées si le registre manque ou est plus ancien."""
    sources: list[str] = []
    for outil in fiche.get("outils") or []:
        if not isinstance(outil, dict):
            continue
        declaration = outil.get("comptes")
        fichier = (
            str(declaration.get("fichier") or "").strip()
            if isinstance(declaration, dict)
            else ""
        )
        if fichier and os.path.isfile(fichier):
            sources.append(fichier)
    if not sources:
        return
    try:
        horodatage_registre = (
            os.path.getmtime(chemin) if os.path.isfile(chemin) else -1.0
        )
        plus_recent = max(os.path.getmtime(fichier) for fichier in sources)
        if not os.path.isfile(chemin) or plus_recent > horodatage_registre:
            _sync_comptes_fiche(fiche, chemin)
    except (OSError, ValueError):
        return


def sync_comptes(fiche_path: str, comptes_path: str = "") -> dict[str, Any]:
    """Importe les identifiants déclarés par la fiche dans le registre unique."""
    fiche, erreur = fiche_mod.lire_fiche(fiche_path)
    if not isinstance(fiche, dict):
        return {
            "ok": False,
            "message": f"État inconnu : la fiche d'état est absente ou illisible ({erreur}).",
        }
    chemin = comptes_path or _chemin_comptes_defaut()
    return _sync_comptes_fiche(fiche, chemin)


def credentials(comptes_path: str, outil_id: str) -> dict[str, Any]:
    """Identifiants d'un outil, rendus à la demande au GUI (jamais journalisés)."""
    identifiant = str(outil_id or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]*", identifiant):
        return {
            "ok": False,
            "message": "Outil inconnu.",
            "action": "Rafraîchis la liste des outils.",
        }
    registre, erreur = lire_comptes(comptes_path or _chemin_comptes_defaut())
    if registre is None:
        return {
            "ok": False,
            "message": "Aucun identifiant enregistré pour cet outil.",
            "action": (
                "Le fichier des identifiants des outils est absent ou illisible ; "
                "demande à l'installeur de le régénérer."
                if erreur != "absent"
                else "Clique sur « Rafraîchir », puis vérifie que les comptes des outils sont enregistrés sur le serveur."
            ),
        }
    entree = (registre.get("outils") or {}).get(identifiant)
    if not entree:
        return {
            "ok": False,
            "message": "Aucun identifiant enregistré pour cet outil.",
            "action": "Ouvre l'outil et utilise son compte, ou réinitialise son mot de passe s'il est proposé.",
        }
    return {"ok": True, "outil": identifiant, **entree}


def statut(fiche_path: str, comptes_path: str = "") -> dict[str, Any]:
    fiche, erreur = fiche_mod.lire_fiche(fiche_path)
    if not isinstance(fiche, dict):
        return {
            "ok": False,
            "unknown": True,
            "tools": [],
            "error": (
                "État inconnu : la fiche d'état de l'installation est absente "
                f"ou illisible ({erreur})."
            ),
            "action": (
                "Clique sur « Rafraîchir » pour régénérer la fiche d'état. "
                "Aucun outil n'est déclaré en panne."
            ),
        }
    outils = fiche.get("outils") if isinstance(fiche.get("outils"), list) else []
    moteur = str(fiche.get("docker_host") or "").strip()
    conteneurs, erreur_docker = _lire_conteneurs(moteur)
    memoires = {} if erreur_docker else _lire_memoires(moteur)
    resultats = [
        _etat_outil(outil, fiche, conteneurs, erreur_docker, memoires, _sonder)
        for outil in outils
        if isinstance(outil, dict)
    ]
    chemin_comptes = comptes_path or _chemin_comptes_defaut()
    _synchroniser_si_necessaire(fiche, chemin_comptes)
    registre, _erreur_comptes = lire_comptes(chemin_comptes)
    comptes = (registre or {}).get("outils") or {}
    for resultat in resultats:
        compte = comptes.get(resultat.get("id")) or {}
        resultat["has_credentials"] = bool(compte)
        resultat["identifiant"] = compte.get("identifiant", "")
        resultat["credentials_created_at"] = compte.get("cree_le", "")
    return {
        "ok": True,
        "unknown": False,
        "tools": resultats,
        "error": "",
        "action": "",
        "generated_at": fiche.get("generated_at") or "",
    }


def _refus(fiche_path: str, outil_id: str):
    fiche, erreur = fiche_mod.lire_fiche(fiche_path)
    if not isinstance(fiche, dict):
        return None, None, {
            "ok": False,
            "message": (
                "État inconnu : la fiche d'état de l'installation est absente "
                f"ou illisible ({erreur})."
            ),
            "action": (
                "Clique sur « Rafraîchir » pour régénérer la fiche d'état."
            ),
        }
    outil = _trouver_outil_par_id(fiche, outil_id)
    if outil is None:
        return None, None, {
            "ok": False,
            "message": "Outil absent de la fiche d'état.",
            "action": "Rafraîchis la liste des outils.",
        }
    return fiche, outil, None


def redemarrer(fiche_path: str, outil_id: str) -> dict[str, Any]:
    fiche, outil, refus = _refus(fiche_path, outil_id)
    if refus:
        return refus
    moteur = str(fiche.get("docker_host") or "").strip()
    conteneurs = [str(nom) for nom in (outil.get("containers") or [])]
    label = str(outil.get("label") or outil.get("id") or "Outil")
    redemarres: list[str] = []
    # Les dependances sont declarees apres l'application dans la fiche : on
    # les redemarre d'abord pour que l'application retrouve ses services.
    for nom in reversed(conteneurs):
        try:
            resultat = _commande_docker(
                moteur, ["restart", nom], timeout=120
            )
        except Exception:
            return {
                "ok": False,
                "message": f"Redémarrage de {label} impossible : {nom} n'a pas répondu.",
                "action": "Vérifie le moteur Docker puis réessaie.",
            }
        if resultat.returncode != 0:
            return {
                "ok": False,
                "message": f"Redémarrage de {label} impossible : le conteneur {nom} a refusé.",
                "action": "Vérifie le moteur Docker puis réessaie.",
            }
        redemarres.append(nom)
    return {
        "ok": True,
        "message": f"{label} redémarré ({len(redemarres)} conteneur(s)).",
        "restarted": redemarres,
        "containers": conteneurs,
    }


def _retention_sauvegardes() -> int:
    brut = os.environ.get("FABSUITE_OUTILS_BACKUP_RETENTION_COUNT", "").strip()
    if brut:
        try:
            valeur = int(brut)
        except ValueError:
            valeur = _RETENTION_SAUVEGARDES_DEFAUT
        if valeur > 0:
            return valeur
    return _RETENTION_SAUVEGARDES_DEFAUT


def _rotationner_sauvegardes(
    dossier: str, prefixe: str, conserver: int | None = None
) -> int:
    """Ne garde que les N derniers dumps .sql du prefixe (defaut : 7)."""
    if conserver is None:
        conserver = _retention_sauvegardes()
    if conserver < 1:
        conserver = 1
    motif = os.path.join(dossier, f"{glob.escape(prefixe)}-*.sql")
    try:
        fichiers = glob.glob(motif)
    except OSError:
        return 0

    def cle(chemin: str) -> tuple[int, str]:
        try:
            return (os.stat(chemin).st_mtime_ns, os.path.basename(chemin))
        except OSError:
            return (0, os.path.basename(chemin))

    fichiers.sort(key=cle, reverse=True)
    supprimes = 0
    for chemin in fichiers[conserver:]:
        try:
            os.unlink(chemin)
            supprimes += 1
        except OSError:
            pass
    return supprimes


def sauvegarder(fiche_path: str, outil_id: str) -> dict[str, Any]:
    fiche, outil, refus = _refus(fiche_path, outil_id)
    if refus:
        return refus
    backup = outil.get("backup")
    if not isinstance(backup, dict):
        return {
            "ok": False,
            "message": "Sauvegarde non configurée pour cet outil.",
            "action": "Aucune sauvegarde n'est déclarée dans la fiche d'état.",
        }
    conteneurs = [str(nom) for nom in (outil.get("containers") or [])]
    conteneur = str(backup.get("container") or "")
    if conteneur not in conteneurs:
        return {
            "ok": False,
            "message": "Conteneur de sauvegarde refusé : absent de la fiche pour cet outil.",
            "action": "Corrige la fiche d'état avant de réessayer.",
        }
    moteur = str(fiche.get("docker_host") or "").strip()
    dossier = str(backup.get("dir") or "").strip()
    base = str(backup.get("database") or "").strip()
    compte = str(backup.get("user") or "").strip()
    prefixe = str(backup.get("prefix") or outil.get("id") or "outil")
    try:
        os.makedirs(dossier, mode=0o700, exist_ok=True)
    except OSError:
        return {
            "ok": False,
            "message": f"Dossier de sauvegarde inaccessible : {dossier}.",
            "action": "Vérifie les droits du dossier sur le serveur.",
        }
    horodatage = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    cible = os.path.join(dossier, f"{prefixe}-{horodatage}.sql")
    if os.path.exists(cible):
        cible = os.path.join(
            dossier, f"{prefixe}-{horodatage}-{datetime.now(timezone.utc).strftime('%f')}.sql"
        )
    temporaire = ""
    try:
        with tempfile.NamedTemporaryFile(
            "wb", dir=dossier, prefix=".sauvegarde-", delete=False
        ) as flux:
            temporaire = flux.name
            os.chmod(temporaire, 0o600)
            try:
                resultat = subprocess.run(
                    [
                        "docker",
                        "-H",
                        moteur,
                        "exec",
                        conteneur,
                        "pg_dump",
                        "-U",
                        compte,
                        "-d",
                        base,
                    ],
                    stdout=flux,
                    stderr=subprocess.PIPE,
                    timeout=300,
                    check=False,
                )
            except Exception:
                return {
                    "ok": False,
                    "message": f"Sauvegarde de {outil.get('label') or outil.get('id')} impossible : le conteneur n'a pas répondu.",
                    "action": "Vérifie que le moteur et le conteneur de base tournent.",
                }
            taille = flux.tell()
        if resultat.returncode != 0 or taille <= 0:
            erreur = (resultat.stderr or b"").decode("utf-8", errors="replace").strip()
            return {
                "ok": False,
                "message": (
                    f"Sauvegarde de {outil.get('label') or outil.get('id')} impossible"
                    + (f" ({erreur[:160]})." if erreur else ".")
                ),
                "action": "Vérifie que le conteneur de base tourne puis réessaie.",
            }
        os.replace(temporaire, cible)
        temporaire = ""
        os.chmod(cible, 0o600)
        _rotationner_sauvegardes(dossier, prefixe)
        return {
            "ok": True,
            "file": cible,
            "size": taille,
            "message": (
                f"Sauvegarde écrite dans {cible} ({taille} octets)."
            ),
        }
    except OSError:
        return {
            "ok": False,
            "message": f"Écriture de la sauvegarde impossible dans {dossier}.",
            "action": "Vérifie l'espace disque et les droits du dossier.",
        }
    finally:
        if temporaire:
            try:
                os.unlink(temporaire)
            except OSError:
                pass


def _mot_de_passe(nombre: int = 24) -> str:
    return "".join(secrets.choice(_ALPHABET_MOT_DE_PASSE) for _ in range(nombre))


def _script_django(compte: str, mot_de_passe: str) -> str:
    return (
        "from django.contrib.auth import get_user_model\n"
        "U = get_user_model()\n"
        f"compte = {json.dumps(compte)}\n"
        "u = U.objects.filter(email=compte).first()\n"
        "if u is None:\n"
        "    raise SystemExit(3)\n"
        f"u.set_password({json.dumps(mot_de_passe)})\n"
        "u.save(update_fields=['password'])\n"
        "print('RESET_OK')\n"
    )


def _appliquer_mot_de_passe(
    moteur: str,
    conteneur: str,
    compte: str,
    mot_de_passe: str,
    fichier: str,
    url: str,
    label: str,
) -> str:
    """Met à jour Django et écrit le fichier 600 avec le mot de passe fourni.

    Retourne seulement un code d'étape : le secret ne sort jamais de cette
    fonction, ni par retour, ni par la sortie JSON du module.
    """
    dossier = os.path.dirname(fichier)
    temporaire = ""
    try:
        os.makedirs(dossier, mode=0o700, exist_ok=True)
        contenu = (
            f"Outil : {label}\n"
            f"URL : {url}\n"
            f"Compte : {compte}\n"
            f"Mot de passe : {mot_de_passe}\n"
            f"Réinitialisé le : {datetime.now(timezone.utc).isoformat(timespec='seconds')}\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=dossier, prefix=".identifiants-", delete=False
        ) as flux:
            temporaire = flux.name
            os.chmod(temporaire, 0o600)
            flux.write(contenu)
            flux.flush()
            os.fsync(flux.fileno())
    except OSError:
        return "dossier"
    script = _script_django(compte, mot_de_passe)
    try:
        resultat = subprocess.run(
            [
                "docker",
                "-H",
                moteur,
                "exec",
                "-i",
                conteneur,
                "sh",
                "-lc",
                "cd /code && python manage.py shell",
            ],
            input=script,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except Exception:
        try:
            os.unlink(temporaire)
        except OSError:
            pass
        return "conteneur"
    if resultat.returncode != 0 or "RESET_OK" not in (resultat.stdout or ""):
        try:
            os.unlink(temporaire)
        except OSError:
            pass
        return "compte"
    try:
        os.replace(temporaire, fichier)
        temporaire = ""
        os.chmod(fichier, 0o600)
    except OSError:
        if temporaire:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
        return "ecriture"
    return "ok"


def reinitialiser_mot_de_passe(
    fiche_path: str, outil_id: str, comptes_path: str = ""
) -> dict[str, Any]:
    fiche, outil, refus = _refus(fiche_path, outil_id)
    if refus:
        return refus
    reset = outil.get("reinitialisation")
    if not isinstance(reset, dict):
        return {
            "ok": False,
            "message": "Réinitialisation non configurée pour cet outil.",
            "action": "Aucune réinitialisation n'est déclarée dans la fiche d'état.",
        }
    conteneurs = [str(nom) for nom in (outil.get("containers") or [])]
    conteneur = str(reset.get("container") or "")
    if conteneur not in conteneurs:
        return {
            "ok": False,
            "message": "Conteneur de réinitialisation refusé : absent de la fiche pour cet outil.",
            "action": "Corrige la fiche d'état avant de réessayer.",
        }
    moteur = str(fiche.get("docker_host") or "").strip()
    compte = str(reset.get("account") or "").strip()
    fichier = str(reset.get("file") or "").strip()
    label = str(outil.get("label") or outil.get("id") or "Outil")
    mot_de_passe = _mot_de_passe()
    etape = _appliquer_mot_de_passe(
        moteur,
        conteneur,
        compte,
        mot_de_passe,
        fichier,
        str(outil.get("local_url") or ""),
        label,
    )
    if etape == "dossier":
        return {
            "ok": False,
            "message": f"Fichier d'identifiants inaccessible : {fichier}.",
            "action": "Vérifie les droits du dossier sur le serveur.",
        }
    if etape == "conteneur":
        return {
            "ok": False,
            "message": f"Réinitialisation du mot de passe de {label} impossible : le conteneur n'a pas répondu.",
            "action": "Vérifie que l'outil tourne puis réessaie.",
        }
    if etape == "compte":
        return {
            "ok": False,
            "message": (
                f"Réinitialisation du mot de passe de {label} impossible : "
                "le compte n'a pas pu être mis à jour."
            ),
            "action": "Vérifie que l'outil tourne et que le compte existe dans la fiche.",
        }
    if etape == "ecriture":
        return {
            "ok": False,
            "message": (
                f"Le mot de passe de {label} a été changé, mais son fichier "
                f"n'a pas pu être écrit : {fichier}."
            ),
            "action": "Vérifie les droits du dossier sur le serveur avant de réessayer.",
        }
    comptes_ok = False
    chemin_comptes = comptes_path or _chemin_comptes_defaut()
    try:
        _enregistrer_compte(
            chemin_comptes,
            str(outil.get("id") or ""),
            compte,
            mot_de_passe,
            url=str(outil.get("local_url") or ""),
        )
        comptes_ok = True
    except (OSError, ValueError):
        comptes_ok = False
    message = (
        f"Nouveau mot de passe de {label} enregistré dans {fichier} "
        "(droits 600). Affiche-le avec le bouton « Identifiants » ; "
        "il n'est jamais affiché dans le journal."
    )
    if not comptes_ok:
        message += (
            " Le fichier des identifiants des outils n'a pas pu être mis à jour."
        )
    return {
        "ok": True,
        "file": fichier,
        "mode": "600",
        "comptes_updated": comptes_ok,
        "message": message,
    }


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description="Outils de diagnostic FabLab Suite")
    sous = parseur.add_subparsers(dest="action", required=True)
    statut_p = sous.add_parser("status", help="Etat des outils lus dans la fiche")
    statut_p.add_argument("--fiche", required=True)
    statut_p.add_argument("--comptes", default="")
    for nom in ("restart", "backup", "reset-password"):
        action_p = sous.add_parser(nom, help=f"Action {nom} sur un outil de la fiche")
        action_p.add_argument("--fiche", required=True)
        action_p.add_argument("--outil", required=True)
        if nom == "reset-password":
            action_p.add_argument("--comptes", default="")
    comptes_p = sous.add_parser(
        "credentials", help="Identifiants d'un outil lus dans le registre unique"
    )
    comptes_p.add_argument("--outil", required=True)
    comptes_p.add_argument("--comptes", default="")
    sync_p = sous.add_parser(
        "sync-credentials", help="Enregistrer les identifiants dans le registre unique"
    )
    sync_p.add_argument("--fiche", required=True)
    sync_p.add_argument("--comptes", default="")
    args = parseur.parse_args(argv)
    try:
        if args.action == "status":
            rapport = statut(args.fiche, getattr(args, "comptes", ""))
            print(json.dumps(rapport, ensure_ascii=False))
            return 0
        if args.action == "credentials":
            rapport = credentials(args.comptes, args.outil)
            print(json.dumps(rapport, ensure_ascii=False))
            return 0 if rapport.get("ok") else 1
        if args.action == "sync-credentials":
            rapport = sync_comptes(args.fiche, args.comptes)
        elif args.action == "restart":
            rapport = redemarrer(args.fiche, args.outil)
        elif args.action == "backup":
            rapport = sauvegarder(args.fiche, args.outil)
        else:
            rapport = reinitialiser_mot_de_passe(
                args.fiche, args.outil, getattr(args, "comptes", "")
            )
    except Exception as exc:
        rapport = {
            "ok": False,
            "message": f"Action impossible : {exc}",
            "action": "Vérifie la fiche d'état puis réessaie.",
        }
    print(json.dumps(rapport, ensure_ascii=False))
    return 0 if rapport.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
