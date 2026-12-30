#!/usr/bin/env python3
"""Pilotage des outils de diagnostic declares dans la fiche d'etat.

Aucune adresse, aucun port et aucun nom de conteneur n'est ecrit ici : tout
vient de la section facultative `outils` de `fabsuite-install-state.json`
(moteur Docker, conteneurs, URL, sonde, sauvegarde, reinitialisation).

Le module est execute sur le serveur par le centre de controle. Il n'emploie
que des arguments de liste pour Docker (jamais de shell). Les actions et le
statut ne renvoient jamais un mot de passe ; seule la commande explicite
`credentials` le rend au GUI, qui ne journalise pas sa sortie.

Aucune dependance hors bibliotheque standard. Le hachage bcrypt du fichier
utilisateurs utilise le module Python `bcrypt` present sur le serveur.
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
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

import fabsuite_fiche as fiche_mod
import fabsuite_modes as modes
from fabsuite_sortie import executer_capture

# Marqueur de version, verifie par le GUI avant d'envoyer ce module.
OUTILS_API_VERSION = 3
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
    return executer_capture(
        ["docker", "-H", moteur, *arguments],
        input=entree,
        capture_output=True,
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
        "reset_password_reason": (
            ""
            if isinstance(outil.get("reinitialisation"), dict)
            else "Changement du mot de passe indisponible : aucune méthode n'est configurée pour cet outil."
        ),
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


class _ErreurLocale(Exception):
    """Echec d'ecriture locale, avec l'etape en cause (sans secret)."""

    def __init__(self, etape: str):
        super().__init__(etape)
        self.etape = etape


def _echec(message: str, action: str) -> dict[str, Any]:
    return {"ok": False, "message": message, "action": action}


def _script_django(compte: str, mot_de_passe: str) -> str:
    return (
        "from django.contrib.auth import get_user_model\n"
        "from django.db import transaction\n"
        "U = get_user_model()\n"
        f"compte = {json.dumps(compte)}\n"
        f"mdp = {json.dumps(mot_de_passe)}\n"
        "with transaction.atomic():\n"
        "    u = U.objects.select_for_update().filter(email=compte).first()\n"
        "    if u is None:\n"
        "        raise SystemExit(3)\n"
        "    u.set_password(mdp)\n"
        "    u.save(update_fields=['password'])\n"
        "    if not u.check_password(mdp):\n"
        "        raise SystemExit(4)\n"
        "print('RESET_OK')\n"
    )


def _executer_script_django(
    moteur: str,
    conteneur: str,
    workdir: str,
    compte: str,
    mot_de_passe: str,
) -> bool:
    script = _script_django(compte, mot_de_passe)
    try:
        resultat = _commande_docker(
            moteur,
            [
                "exec",
                "-i",
                "-w",
                workdir,
                conteneur,
                "python",
                "manage.py",
                "shell",
            ],
            timeout=120,
            entree=script,
        )
    except Exception:
        return False
    return resultat.returncode == 0 and "RESET_OK" in (resultat.stdout or "")


def _remplacer_mot_de_passe_texte(contenu: str, mot_de_passe: str) -> str:
    """Remplace la valeur du mot de passe en gardant les autres lignes."""
    motif = re.compile(r"(?im)^([ \t]*(?:mot de passe|password)[ \t]*:[ \t]*).*$")
    if motif.search(contenu):
        return motif.sub(lambda m: m.group(1) + mot_de_passe, contenu, count=1)
    if contenu and not contenu.endswith("\n"):
        contenu += "\n"
    return contenu + f"Mot de passe : {mot_de_passe}\n"


def _ecrire_fichier_600(chemin: str, contenu: str) -> None:
    dossier = os.path.dirname(os.path.abspath(chemin)) or "."
    temporaire = ""
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=dossier, prefix=".identifiants-", delete=False
        ) as flux:
            temporaire = flux.name
            os.chmod(temporaire, 0o600)
            flux.write(contenu)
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


def _dossier_inscriptible(dossier: str) -> bool:
    if not os.path.isdir(dossier):
        return False
    try:
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".verif-")
        os.close(descripteur)
        os.unlink(temporaire)
        return True
    except OSError:
        return False


def _lire_texte(chemin: str) -> tuple[str, bool]:
    if not os.path.isfile(chemin):
        return "", False
    with open(chemin, "r", encoding="utf-8", errors="replace") as flux:
        return flux.read(), True


def _preparer_identifiants(
    fichier: str,
    compte: str,
    mot_de_passe: str,
    url: str,
    label: str,
) -> tuple[str, str, bool]:
    ancien, existe = _lire_texte(fichier)
    if existe:
        infos = _lire_identifiants_texte(fichier)
        if infos.get("identifiant") and infos["identifiant"] != compte:
            raise _ErreurLocale("compte")
        nouveau = _remplacer_mot_de_passe_texte(ancien, mot_de_passe)
    else:
        nouveau = (
            f"{label} - {url}\n"
            f"Compte : {compte}\n"
            f"Mot de passe : {mot_de_passe}\n"
        )
    return nouveau, ancien, existe


def _restaurer_local(
    fichier: str,
    ancien_fichier: str,
    fichier_existait: bool,
    chemin_comptes: str,
    ancien_registre: str,
    registre_existait: bool,
) -> bool:
    restaure = True
    try:
        if fichier_existait:
            _ecrire_fichier_600(fichier, ancien_fichier)
        elif os.path.exists(fichier):
            os.unlink(fichier)
    except OSError:
        restaure = False
    try:
        if registre_existait:
            _ecrire_fichier_600(chemin_comptes, ancien_registre)
        elif os.path.exists(chemin_comptes):
            os.unlink(chemin_comptes)
    except OSError:
        restaure = False
    return restaure


def _avec_restauration(resultat: dict[str, Any], restaure: bool) -> dict[str, Any]:
    if restaure:
        return resultat
    return {
        "ok": False,
        "message": str(resultat.get("message") or "Action impossible.")
        + " La restauration locale a échoué : le fichier d'identifiants ou le "
        "registre peut être désynchronisé de l'outil.",
        "action": "Vérifie les identifiants de l'outil et le registre avant de réessayer.",
    }


def _http_json(
    methode: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str = "",
    timeout: int = 8,
) -> tuple[int, dict[str, Any]]:
    """Requete JSON minimale ; le corps d'erreur n'est jamais renvoye."""
    donnees = (
        None
        if payload is None
        else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    )
    entetes = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        entetes["Authorization"] = token
    requete = urllib.request.Request(url, data=donnees, headers=entetes, method=methode)
    try:
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            brut = reponse.read()
            code = int(getattr(reponse, "status", 0) or 0)
    except urllib.error.HTTPError as exc:
        return int(exc.code), {}
    except Exception:
        return 0, {}
    try:
        corps = json.loads(brut.decode("utf-8")) if brut else {}
    except ValueError:
        corps = {}
    return code, corps if isinstance(corps, dict) else {}


def _verifier_connexion_formulaire(
    url: str, compte: str, mot_de_passe: str, timeout: float = 4.0
) -> bool:
    """Connexion HTTP par formulaire (champs username/password)."""
    donnees = urllib.parse.urlencode(
        {"username": compte, "password": mot_de_passe}
    ).encode("utf-8")
    requete = urllib.request.Request(
        url,
        data=donnees,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            code = int(getattr(reponse, "status", 0) or 0)
            cookie = reponse.headers.get("Set-Cookie", "") if reponse.headers else ""
            reponse.read()
            return code == 200 and "=" in cookie
    except urllib.error.HTTPError:
        return False
    except Exception:
        return False


def _attendre_connexion(
    url: str,
    compte: str,
    mot_de_passe: str,
    tentatives: int = 6,
    pause: float = 0.5,
) -> bool:
    for index in range(tentatives):
        if _verifier_connexion_formulaire(url, compte, mot_de_passe):
            return True
        if index + 1 < tentatives:
            time.sleep(pause)
    return False


def _hash_bcrypt(mot_de_passe: str) -> str:
    try:
        import bcrypt
    except ImportError:
        return ""
    return bcrypt.hashpw(
        mot_de_passe.encode("utf-8"), bcrypt.gensalt(rounds=11, prefix=b"2a")
    ).decode("ascii")


def _remplacer_hash_yaml(contenu: str, compte: str, nouveau_hash: str) -> str:
    """Remplace le hash du compte dans un fichier YAML de comptes."""
    lignes = contenu.splitlines(keepends=True)
    motif_compte = re.compile(
        r"^([ \t]*)" + re.escape(compte) + r"[ \t]*:[ \t]*(?:#.*)?$"
    )
    index_compte = None
    indentation_compte = 0
    for index, ligne in enumerate(lignes):
        correspondance = motif_compte.match(ligne.rstrip("\r\n"))
        if not correspondance:
            continue
        if index_compte is not None:
            raise ValueError("compte")
        index_compte = index
        indentation_compte = len(correspondance.group(1))
    if index_compte is None:
        raise ValueError("compte")
    for index in range(index_compte + 1, len(lignes)):
        brut = lignes[index].rstrip("\r\n")
        if not brut.strip():
            continue
        indentation = len(brut) - len(brut.lstrip(" \t"))
        if indentation <= indentation_compte:
            break
        correspondance = re.match(
            r"^([ \t]*(?:password|mot_de_passe)[ \t]*:[ \t]*)(.*)$", brut
        )
        if not correspondance:
            continue
        valeur = correspondance.group(2).strip()
        if valeur.startswith('"'):
            remplacement = '"' + nouveau_hash + '"'
        elif valeur.startswith("'"):
            remplacement = "'" + nouveau_hash + "'"
        else:
            remplacement = nouveau_hash
        if lignes[index].endswith("\r\n"):
            fin = "\r\n"
        elif lignes[index].endswith("\n"):
            fin = "\n"
        else:
            fin = ""
        lignes[index] = correspondance.group(1) + remplacement + fin
        return "".join(lignes)
    raise ValueError("mot de passe")


def _appliquer_django(
    moteur: str,
    conteneur: str,
    workdir: str,
    compte: str,
    mot_de_passe: str,
    label: str,
) -> dict[str, Any]:
    if _executer_script_django(moteur, conteneur, workdir, compte, mot_de_passe):
        return {"ok": True, "restarted": []}
    return _echec(
        f"Changement du mot de passe de {label} impossible : le compte n'a pas pu être mis à jour.",
        "Vérifie que l'outil tourne et que le compte existe dans la fiche.",
    )


def _appliquer_bcrypt_yaml(
    moteur: str,
    conteneur: str,
    users_file: str,
    login_url: str,
    compte: str,
    nouveau_mdp: str,
    label: str,
) -> dict[str, Any]:
    try:
        ancien, existe = _lire_texte(users_file)
    except OSError:
        return _echec(
            f"Fichier des comptes de {label} illisible : {users_file}.",
            "Vérifie les droits du fichier sur le serveur.",
        )
    if not existe:
        return _echec(
            f"Fichier des comptes de {label} introuvable : {users_file}.",
            "Vérifie le chemin déclaré dans la fiche d'état.",
        )
    hash_nouveau = _hash_bcrypt(nouveau_mdp)
    if not hash_nouveau:
        return _echec(
            f"Changement du mot de passe de {label} impossible : le module Python bcrypt est absent sur le serveur.",
            "Installe le module bcrypt sur le serveur puis réessaie.",
        )
    try:
        nouveau = _remplacer_hash_yaml(ancien, compte, hash_nouveau)
    except ValueError as exc:
        if str(exc) == "compte":
            return _echec(
                f"Compte {compte} absent ou en double dans le fichier des comptes de {label}.",
                "Vérifie le compte déclaré dans la fiche d'état.",
            )
        return _echec(
            f"Mot de passe du compte {compte} absent du fichier des comptes de {label}.",
            "Vérifie le fichier des comptes sur le serveur.",
        )
    try:
        _ecrire_fichier_600(users_file, nouveau)
    except OSError:
        return _echec(
            f"Fichier des comptes de {label} inaccessible en écriture : {users_file}.",
            "Vérifie les droits du dossier sur le serveur.",
        )
    restarted: list[str] = []
    if _attendre_connexion(login_url, compte, nouveau_mdp):
        return {"ok": True, "restarted": restarted}
    try:
        resultat = _commande_docker(moteur, ["restart", conteneur], timeout=60)
    except Exception:
        resultat = None
    if resultat is None or resultat.returncode != 0:
        try:
            _ecrire_fichier_600(users_file, ancien)
        except OSError:
            return _echec(
                f"Changement du mot de passe de {label} impossible : le conteneur n'a pas répondu et l'ancien mot de passe n'a pas pu être remis dans le fichier.",
                "Vérifie les identifiants de l'outil et le fichier des comptes avant de réessayer.",
            )
        return _echec(
            f"Changement du mot de passe de {label} impossible : le conteneur n'a pas répondu.",
            "Vérifie que l'outil tourne puis réessaie.",
        )
    restarted.append(conteneur)
    if _attendre_connexion(login_url, compte, nouveau_mdp, tentatives=20):
        return {"ok": True, "restarted": restarted}
    try:
        _ecrire_fichier_600(users_file, ancien)
    except OSError:
        return _echec(
            f"Changement du mot de passe de {label} impossible : la nouvelle connexion a échoué et l'ancien mot de passe n'a pas pu être remis dans le fichier.",
            "Vérifie les identifiants de l'outil et le fichier des comptes avant de réessayer.",
        )
    try:
        retour = _commande_docker(moteur, ["restart", conteneur], timeout=60)
        redemarre = retour is not None and retour.returncode == 0
    except Exception:
        redemarre = False
    if not redemarre:
        return _echec(
            f"Changement du mot de passe de {label} impossible : la nouvelle connexion a échoué et l'ancien mot de passe n'a pas pu être réappliqué par redémarrage.",
            "Vérifie l'état de l'outil puis réessaie.",
        )
    return _echec(
        f"Changement du mot de passe de {label} impossible : la nouvelle connexion a échoué. L'ancien mot de passe a été remis dans le fichier.",
        "Vérifie l'état de l'outil puis réessaie.",
    )

def _auth_pocketbase(
    base: str, collection: str, compte: str, mot_de_passe: str
) -> tuple[int, dict[str, Any]]:
    return _http_json(
        "POST",
        f"{base}/api/collections/{collection}/auth-with-password",
        {"identity": compte, "password": mot_de_passe},
    )


def _appliquer_pocketbase(
    base_url: str,
    compte: str,
    ancien_mdp: str,
    nouveau_mdp: str,
    label: str,
) -> dict[str, Any]:
    base = str(base_url or "").strip().rstrip("/")
    if not base:
        return _echec(
            f"Changement du mot de passe de {label} impossible : adresse de l'outil absente.",
            "Vérifie la fiche d'état puis rafraîchis la liste.",
        )
    code, corps = _auth_pocketbase(base, "_superusers", compte, ancien_mdp)
    token = str((corps or {}).get("token") or "")
    super_id = str(((corps or {}).get("record") or {}).get("id") or "")
    if code != 200 or not token or not super_id:
        return _echec(
            f"Changement du mot de passe de {label} impossible : le compte enregistré ne se connecte pas à l'outil.",
            "Vérifie le mot de passe actuel avec « Identifiants » ; s'il a changé hors du lanceur, le registre doit être resynchronisé.",
        )
    code, liste = _http_json(
        "GET", f"{base}/api/collections/users/records?perPage=200", token=token
    )
    elements = liste.get("items") if code == 200 and isinstance(liste, dict) else None
    cible = None
    for element in elements if isinstance(elements, list) else []:
        if isinstance(element, dict) and str(element.get("email") or "").lower() == compte.lower():
            cible = element
            break
    user_id = str((cible or {}).get("id") or "")
    if not user_id:
        return _echec(
            f"Changement du mot de passe de {label} impossible : compte introuvable dans l'outil.",
            "Vérifie le compte déclaré dans la fiche d'état.",
        )

    jeton = [token]

    def modifier(collection: str, identifiant: str, mdp: str, ancien: str) -> bool:
        url = f"{base}/api/collections/{collection}/records/{identifiant}"
        code_modif, _ = _http_json(
            "PATCH",
            url,
            {"password": mdp, "passwordConfirm": mdp},
            token=jeton[0],
        )
        if code_modif != 200:
            code_modif, _ = _http_json(
                "PATCH",
                url,
                {
                    "oldPassword": ancien,
                    "password": mdp,
                    "passwordConfirm": mdp,
                },
                token=jeton[0],
            )
        return code_modif == 200

    def rafraichir_jeton(mdp: str) -> None:
        code_jeton, corps_jeton = _auth_pocketbase(base, "_superusers", compte, mdp)
        nouveau_jeton = str((corps_jeton or {}).get("token") or "")
        if code_jeton == 200 and nouveau_jeton:
            jeton[0] = nouveau_jeton

    if not modifier("users", user_id, nouveau_mdp, ancien_mdp):
        return _echec(
            f"Changement du mot de passe de {label} impossible : le compte utilisateur n'a pas pu être mis à jour.",
            "Vérifie que l'outil tourne puis réessaie.",
        )
    if not modifier("_superusers", super_id, nouveau_mdp, ancien_mdp):
        if modifier("users", user_id, ancien_mdp, nouveau_mdp):
            return _echec(
                f"Changement du mot de passe de {label} impossible : le compte administrateur n'a pas pu être mis à jour. L'ancien mot de passe a été remis dans l'outil.",
                "Vérifie que l'outil tourne puis réessaie.",
            )
        return _echec(
            f"Changement du mot de passe de {label} impossible : le compte administrateur n'a pas pu être mis à jour et l'ancien mot de passe n'a pas pu être entièrement remis.",
            "Vérifie les identifiants de l'outil avant de réessayer.",
        )
    code_users, _ = _auth_pocketbase(base, "users", compte, nouveau_mdp)
    code_admin, _ = _auth_pocketbase(base, "_superusers", compte, nouveau_mdp)
    if code_users != 200 or code_admin != 200:
        rafraichir_jeton(nouveau_mdp)
        retour_utilisateur = modifier("users", user_id, ancien_mdp, nouveau_mdp)
        retour_admin = modifier("_superusers", super_id, ancien_mdp, nouveau_mdp)
        if retour_utilisateur and retour_admin:
            return _echec(
                f"Changement du mot de passe de {label} impossible : la nouvelle connexion a échoué. L'ancien mot de passe a été remis dans l'outil.",
                "Vérifie l'état de l'outil puis réessaie.",
            )
        return _echec(
            f"Changement du mot de passe de {label} impossible : la nouvelle connexion a échoué et l'ancien mot de passe n'a pas pu être entièrement remis.",
            "Vérifie les identifiants de l'outil avant de réessayer.",
        )
    return {"ok": True, "restarted": []}


def reinitialiser_mot_de_passe(
    fiche_path: str, outil_id: str, comptes_path: str = ""
) -> dict[str, Any]:
    fiche, outil, refus = _refus(fiche_path, outil_id)
    if refus:
        return refus
    reset = outil.get("reinitialisation")
    if not isinstance(reset, dict):
        label = str(outil.get("label") or outil.get("id") or "Outil")
        return _echec(
            f"Changement du mot de passe indisponible pour {label}.",
            "Aucune méthode de changement de mot de passe n'est configurée dans la fiche d'état.",
        )
    kind = str(reset.get("kind") or "django").strip().lower()
    if kind not in ("django", "bcrypt_yaml", "pocketbase"):
        return _echec(
            "Type de changement de mot de passe inconnu.",
            "Corrige la fiche d'état avant de réessayer.",
        )
    conteneurs = [str(nom) for nom in (outil.get("containers") or [])]
    conteneur = str(reset.get("container") or "")
    if conteneur not in conteneurs:
        return _echec(
            "Conteneur de réinitialisation refusé : absent de la fiche pour cet outil.",
            "Corrige la fiche d'état avant de réessayer.",
        )
    moteur = str(fiche.get("docker_host") or "").strip()
    compte = str(reset.get("account") or "").strip()
    fichier = str(reset.get("file") or "").strip()
    label = str(outil.get("label") or outil.get("id") or "Outil")
    url = str(outil.get("local_url") or "").strip()
    workdir = str(reset.get("workdir") or "/code").strip()
    users_file = str(reset.get("users_file") or "").strip()
    login_path = str(reset.get("login_path") or "").strip()
    dossiers = {
        os.path.dirname(os.path.abspath(fichier)),
        os.path.dirname(os.path.abspath(comptes_path or _chemin_comptes_defaut())),
    }
    if users_file:
        dossiers.add(os.path.dirname(os.path.abspath(users_file)))
    for dossier in sorted(dossiers):
        if not _dossier_inscriptible(dossier):
            return _echec(
                f"Fichier d'identifiants inaccessible : {dossier}.",
                "Vérifie les droits du dossier sur le serveur.",
            )
    chemin_comptes = comptes_path or _chemin_comptes_defaut()
    try:
        ancien_registre, registre_existait = _lire_texte(chemin_comptes)
    except OSError:
        return _echec(
            f"Registre des identifiants inaccessible : {chemin_comptes}.",
            "Vérifie les droits du dossier sur le serveur.",
        )
    ancien_mdp = ""
    if kind == "pocketbase":
        registre, _ = lire_comptes(chemin_comptes)
        ancien_mdp = (
            ((registre or {}).get("outils") or {}).get(outil_id, {}).get("mot_de_passe", "")
        )
        if not ancien_mdp and os.path.isfile(fichier):
            ancien_mdp = _lire_identifiants_texte(fichier).get("mot_de_passe", "")
        if not ancien_mdp:
            return _echec(
                f"Changement du mot de passe de {label} impossible : aucun mot de passe actuel n'est enregistré.",
                "Vérifie les identifiants de l'outil puis rafraîchis la liste.",
            )
    mot_de_passe = _mot_de_passe()
    try:
        nouveau_fichier, ancien_fichier, fichier_existait = _preparer_identifiants(
            fichier, compte, mot_de_passe, url, label
        )
    except _ErreurLocale as exc:
        if exc.etape == "compte":
            return _echec(
                f"Le fichier d'identifiants {fichier} indique un autre compte que {compte}.",
                "Corrige la fiche ou le fichier avant de réinitialiser.",
            )
        return _echec(
            f"Fichier d'identifiants inaccessible : {fichier}.",
            "Vérifie les droits du dossier sur le serveur.",
        )
    except OSError:
        return _echec(
            f"Fichier d'identifiants inaccessible : {fichier}.",
            "Vérifie les droits du dossier sur le serveur.",
        )
    try:
        _ecrire_fichier_600(fichier, nouveau_fichier)
        _enregistrer_compte(
            chemin_comptes,
            str(outil.get("id") or ""),
            compte,
            mot_de_passe,
            url=url,
        )
    except (OSError, ValueError):
        restaure = _restaurer_local(
            fichier,
            ancien_fichier,
            fichier_existait,
            chemin_comptes,
            ancien_registre,
            registre_existait,
        )
        return _avec_restauration(
            _echec(
                f"Fichier d'identifiants ou registre inaccessible : impossible d'enregistrer le nouveau mot de passe de {label}.",
                "Vérifie les droits du dossier sur le serveur puis réessaie.",
            ),
            restaure,
        )
    if kind == "django":
        resultat = _appliquer_django(
            moteur, conteneur, workdir, compte, mot_de_passe, label
        )
    elif kind == "bcrypt_yaml":
        login_url = url.rstrip("/") + "/" + login_path.lstrip("/")
        resultat = _appliquer_bcrypt_yaml(
            moteur,
            conteneur,
            users_file,
            login_url,
            compte,
            mot_de_passe,
            label,
        )
    else:
        resultat = _appliquer_pocketbase(
            url, compte, ancien_mdp, mot_de_passe, label
        )
    if not resultat.get("ok"):
        restaure = _restaurer_local(
            fichier,
            ancien_fichier,
            fichier_existait,
            chemin_comptes,
            ancien_registre,
            registre_existait,
        )
        return _avec_restauration(resultat, restaure)
    restarted = list(resultat.get("restarted") or [])
    message = (
        f"Nouveau mot de passe de {label} enregistré dans {fichier} (droits 600)."
    )
    if restarted:
        message += (
            f" {label} a été redémarré pour appliquer le nouveau mot de passe "
            f"({', '.join(restarted)})."
        )
    message += (
        " Il s'affiche une seule fois ; tu peux aussi le retrouver avec le "
        "bouton « Identifiants ». Il n'est jamais écrit dans le journal."
    )
    return {
        "ok": True,
        "file": fichier,
        "mode": "600",
        "comptes_updated": True,
        "restarted": restarted,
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
