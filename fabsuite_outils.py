#!/usr/bin/env python3
"""Pilotage des outils de diagnostic declares dans la fiche d'etat.

Aucune adresse, aucun port et aucun nom de conteneur n'est ecrit ici : tout
vient de la section facultative `outils` de `fabsuite-install-state.json`
(moteur Docker, conteneurs, URL, sonde, sauvegarde, reinitialisation).

Le module est execute sur le serveur par le centre de controle. Il n'emploie
que des arguments de liste pour Docker (jamais de shell) et ne renvoie jamais
un mot de passe dans sa sortie JSON.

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
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

import fabsuite_fiche as fiche_mod

# Marqueur de version, verifie par le GUI avant d'envoyer ce module.
OUTILS_API_VERSION = 1
_RETENTION_SAUVEGARDES_DEFAUT = 7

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


def statut(fiche_path: str) -> dict[str, Any]:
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
    fichier: str,
    url: str,
    label: str,
) -> str:
    """Génère le mot de passe, met à jour Django et écrit le fichier 600.

    Retourne seulement un code d'étape : le secret ne sort jamais de cette
    fonction, ni par retour, ni par la sortie JSON du module.
    """
    mot_de_passe = _mot_de_passe()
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


def reinitialiser_mot_de_passe(fiche_path: str, outil_id: str) -> dict[str, Any]:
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
    etape = _appliquer_mot_de_passe(
        moteur,
        conteneur,
        compte,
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
    return {
        "ok": True,
        "file": fichier,
        "mode": "600",
        "message": (
            f"Nouveau mot de passe de {label} enregistré dans {fichier} "
            "(droits 600). Ouvre ce fichier sur le serveur pour le lire ; "
            "il n'est jamais affiché ici."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description="Outils de diagnostic FabLab Suite")
    sous = parseur.add_subparsers(dest="action", required=True)
    statut_p = sous.add_parser("status", help="Etat des outils lus dans la fiche")
    statut_p.add_argument("--fiche", required=True)
    for nom in ("restart", "backup", "reset-password"):
        action_p = sous.add_parser(nom, help=f"Action {nom} sur un outil de la fiche")
        action_p.add_argument("--fiche", required=True)
        action_p.add_argument("--outil", required=True)
    args = parseur.parse_args(argv)
    try:
        if args.action == "status":
            rapport = statut(args.fiche)
            print(json.dumps(rapport, ensure_ascii=False))
            return 0
        if args.action == "restart":
            rapport = redemarrer(args.fiche, args.outil)
        elif args.action == "backup":
            rapport = sauvegarder(args.fiche, args.outil)
        else:
            rapport = reinitialiser_mot_de_passe(args.fiche, args.outil)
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
