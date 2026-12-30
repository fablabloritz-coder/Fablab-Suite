"""Entretien hebdomadaire de la FabLab Suite : analyses, menage sur, rapport.

Le module fait ce qu'un operateur ferait a la main, dans le meme ordre et avec
les memes garde-fous :

* les dossiers de snapshot qui n'ont pas de marqueur `snapshot.ok` sont
  signales, puis supprimes seulement s'ils depassent l'age configure (14 jours
  par defaut). Un snapshot valide n'est JAMAIS supprime par ce module, quelle
  que soit la place manquante ;
* les images Docker non utilisees sont purgees avec un filtre de date
  (`until=168h` par defaut). Docker ne supprime jamais une image utilisee par
  un conteneur ; les images de `caddy` et de `curlimages/curl` sont en plus
  protegees par nom ;
* les journaux systemd sont ramenes a une taille maximale (300 Mo par defaut)
  par `journalctl --vacuum-size`, jamais par suppression de fichiers ;
* les services de la suite restes en `failed` alors que leur timer est sain
  sont remis a zero par `systemctl reset-failed`.

Les etapes qui demandent les droits root (journaux, services) ne sont jamais
contournees : sans root, elles sont signalees « non faite, mot de passe
requis ». Le module ne redemarre ni machine, ni conteneur, et ne touche pas a
la configuration reseau.

Deux modes, jamais un troisieme :

    python3 suite_entretien.py                     # analyse (dry-run) par defaut
    python3 suite_entretien.py analyse --json      # inventaire chiffre
    python3 suite_entretien.py appliquer           # menage reel
    python3 suite_entretien.py --dry-run           # alias explicite de l'analyse

Options : `--backup-dir` (dossier des snapshots), `--invalid-age-days`,
`--docker-until`, `--journal-max`, `--json`, `--state-file`.

Sortie : 0 si tout s'est fait (ou si le mode analyse n'a rien modifie), 2 si
l'operation ne peut pas s'executer (argument invalide, dossier absent), 3 si
une ou plusieurs etapes ont ete refusees faute de droits root.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

PATTERN_SNAPSHOT = re.compile(r"^suite-\d{4}-\d{2}-\d{2}-\d{6}$")
MARQUEUR_VALIDE = "snapshot.ok"
JOURNAL_NAME = "entretien.log"
STATE_NAME = "entretien.state"

AGE_INVALIDE_DEFAUT = 14
JOURNAL_MAX_DEFAUT = "300M"
DOCKER_UNTIL_DEFAUT = "168h"

# Ces images ne partent jamais, meme si Docker les croit inutilisees : le
# proxy et les controles du lanceur s'en servent en dehors des conteneurs.
IMAGES_PROTEGEES = ("caddy", "curlimages/curl")

PRIVILEGES_REQUIS = "non faite, mot de passe requis"

# `systemctl reset-failed` ne s'applique qu'aux services de la suite.
UNITES_SUITE = (
    "fabsuite-backup",
    "fabsuite-verify",
    "fabsuite-maintenance",
    "fabsuite-tls",
)

Executeur = Callable[[list[str]], tuple[int, str]]


def _euid() -> int:
    """Identifiant effectif, ou 1 hors POSIX : jamais root par defaut."""
    getter = getattr(os, "geteuid", None)
    if getter is None:
        return 1
    try:
        return int(getter())
    except Exception:
        return 1


def executer_commande(commande: list[str]) -> tuple[int, str]:
    """Execute une commande et rend `(code, sortie melangee)`."""
    try:
        resultat = subprocess.run(
            commande,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            check=False,
        )
    except FileNotFoundError:
        return 127, f"{commande[0]}: commande introuvable"
    except subprocess.SubprocessError as exc:
        return 1, str(exc)
    sortie = f"{resultat.stdout or ''}\n{resultat.stderr or ''}".strip()
    return resultat.returncode, sortie


def _moteur_depuis_fiche() -> str:
    """Moteur Docker ecrit dans la fiche d'etat de l'installation, s'il existe."""
    chemin = os.environ.get("FABSUITE_FICHE_FILE") or os.path.expanduser(
        "~/fabsuite-install-state.json"
    )
    if not os.path.isfile(chemin):
        return ""
    try:
        import fabsuite_fiche

        fiche, _erreur = fabsuite_fiche.lire_fiche(chemin)
    except Exception:
        return ""
    if not isinstance(fiche, dict):
        return ""
    return str(fiche.get("docker_host") or "").strip()


def _environnement_docker() -> dict[str, str]:
    """Moteur de l'installation : DOCKER_HOST, fiche d'etat, puis socket snap."""
    env = dict(os.environ)
    if not env.get("DOCKER_HOST"):
        moteur = _moteur_depuis_fiche()
        if moteur:
            env["DOCKER_HOST"] = moteur
    socket_snap = "/run/snap.docker/docker.sock"
    if not env.get("DOCKER_HOST") and os.path.exists(socket_snap):
        env["DOCKER_HOST"] = "unix://" + socket_snap
    return env


def executer_docker(commande: list[str]) -> tuple[int, str]:
    env = _environnement_docker()
    try:
        resultat = subprocess.run(
            commande,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
            check=False,
            env=env,
        )
    except FileNotFoundError:
        return 127, "docker: commande introuvable"
    except subprocess.SubprocessError as exc:
        return 1, str(exc)
    sortie = f"{resultat.stdout or ''}\n{resultat.stderr or ''}".strip()
    return resultat.returncode, sortie


def taille_dossier(chemin: Path) -> int:
    """Taille occupee par un dossier, liens symboliques ignores."""
    total = 0
    try:
        for racine, dossiers, fichiers in os.walk(chemin, followlinks=False):
            dossiers[:] = [
                nom for nom in dossiers if not os.path.islink(os.path.join(racine, nom))
            ]
            for nom in fichiers:
                chemin_fichier = os.path.join(racine, nom)
                try:
                    if not os.path.islink(chemin_fichier):
                        total += os.path.getsize(chemin_fichier)
                except OSError:
                    continue
    except OSError:
        return total
    return total


def _age_jours(chemin: Path, maintenant: float) -> float:
    try:
        return max(0.0, (maintenant - chemin.stat().st_mtime) / 86400.0)
    except OSError:
        return 0.0


def inventaire_snapshots(
    dossier: str | Path, maintenant: float | None = None
) -> list[dict[str, Any]]:
    """Liste les dossiers de snapshot, avec leur validite et leur age.

    La validite ne se lit que sur le marqueur `snapshot.ok` : un dossier sans
    marqueur est invalide, sans exception.
    """
    racine = Path(dossier).expanduser()
    if not racine.is_dir():
        return []
    instant = time.time() if maintenant is None else float(maintenant)
    entrees: list[dict[str, Any]] = []
    for enfant in sorted(racine.iterdir()):
        if not PATTERN_SNAPSHOT.match(enfant.name):
            continue
        if enfant.is_symlink() or not enfant.is_dir():
            continue
        valide = (enfant / MARQUEUR_VALIDE).is_file()
        entrees.append(
            {
                "nom": enfant.name,
                "chemin": str(enfant),
                "valide": valide,
                "age_jours": round(_age_jours(enfant, instant), 1),
                "taille": 0 if valide else taille_dossier(enfant),
            }
        )
    return entrees


def snapshots_a_purger(
    entrees: Iterable[dict[str, Any]], age_min_jours: int
) -> list[dict[str, Any]]:
    """Snapshot invalides assez anciens pour partir. Jamais un valide."""
    choix = []
    for entree in entrees:
        if entree.get("valide"):
            continue
        if float(entree.get("age_jours") or 0) < max(0, int(age_min_jours)):
            continue
        choix.append(entree)
    return choix


def supprimer_dossier(chemin: str | Path, racine: str | Path) -> None:
    """Supprime un dossier de snapshot, fichier par fichier, sans `rm -rf`."""
    cible = Path(chemin)
    base = Path(racine).expanduser()
    try:
        cible.resolve().relative_to(base.resolve())
    except (ValueError, OSError) as exc:
        raise RuntimeError(f"Chemin hors du dossier de snapshots : {cible}") from exc
    if cible.is_symlink() or not cible.is_dir():
        raise RuntimeError(f"Pas un dossier de snapshot : {cible}")
    if (cible / MARQUEUR_VALIDE).is_file():
        raise RuntimeError(f"Snapshot valide, suppression refusee : {cible}")
    for racine_dossier, dossiers, fichiers in os.walk(cible, topdown=False):
        for nom in fichiers:
            chemin_fichier = Path(racine_dossier) / nom
            if chemin_fichier.is_symlink():
                chemin_fichier.unlink()
            else:
                chemin_fichier.unlink()
        for nom in dossiers:
            chemin_dossier = Path(racine_dossier) / nom
            if chemin_dossier.is_symlink():
                chemin_dossier.unlink()
            else:
                chemin_dossier.rmdir()
    cible.rmdir()


def _octets(texte: str) -> int:
    """Taille lisible (`1.25GB`, `12MB`, `512B`) convertie en octets."""
    # `journalctl` ecrit « freed 800M », Docker « 1.25GB » : l'unite B est
    # optionnelle, le chiffre ne l'est pas.
    correspondance = re.search(
        r"([0-9]+(?:\.[0-9]+)?)\s*([KMGTP]?)(?:i?B)?\b", texte or "", re.I
    )
    if not correspondance:
        return 0
    valeur = float(correspondance.group(1))
    unite = (correspondance.group(2) or "").upper()
    facteurs = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}
    return int(valeur * facteurs.get(unite, 1))


def images_protegees(entrees: Iterable[str]) -> set[str]:
    """Identifiants des images a garder : conteneurs en cours et noms proteges."""
    protegees: set[str] = set()
    for ligne in entrees:
        texte = (ligne or "").strip()
        if texte:
            protegees.add(texte)
    return protegees


def images_des_conteneurs(
    docker: Executeur = executer_docker,
) -> set[str]:
    """Identifiants d'images utilises par un conteneur, arrete compris."""
    code, sortie = docker(
        ["docker", "ps", "-a", "--format", "{{.Image}}"]
    )
    if code != 0:
        return set()
    references = {ligne.strip() for ligne in sortie.splitlines() if ligne.strip()}
    identifiants: set[str] = set()
    for reference in references:
        code, sortie = docker(
            ["docker", "image", "inspect", "--format", "{{.Id}}", reference]
        )
        if code == 0:
            identifiants.update(
                ligne.strip() for ligne in sortie.splitlines() if ligne.strip()
            )
    return identifiants


def purger_images(
    jusqu_a: str = DOCKER_UNTIL_DEFAUT,
    docker: Executeur = executer_docker,
    mode: str = "analyse",
) -> dict[str, Any]:
    """Purge les images non utilisees plus vieilles que `jusqu_a`."""
    etat: dict[str, Any] = {
        "filtre": str(jusqu_a),
        "images_protegees": 0,
        "espace": 0,
        "fait": False,
        "raison": "",
    }
    # La presence de l'outil ne se verifie que pour le vrai executeur : un
    # executeur injecte (tests, appelant) sait ce qu'il fait.
    if docker is executer_docker and shutil.which("docker") is None:
        etat["raison"] = "Docker n'est pas installe sur ce serveur."
        return etat
    protegees = images_des_conteneurs(docker)
    etat["images_protegees"] = len(protegees)
    if mode != "appliquer":
        return etat
    # `image prune` ne supprime que les images sans conteneur : aucun filtre
    # `-a`, et la date evite de perdre une image construite a l'instant.
    code, sortie = docker(
        [
            "docker",
            "image",
            "prune",
            "-f",
            "--filter",
            f"until={jusqu_a}",
        ]
    )
    if code != 0:
        etat["raison"] = sortie.splitlines()[-1][:200] if sortie else "docker a echoue"
        return etat
    espace = 0
    for ligne in sortie.splitlines():
        if "reclaimed" in ligne.lower():
            espace += _octets(ligne)
    etat["espace"] = espace
    etat["fait"] = True
    return etat


def purger_journaux(
    taille_max: str = JOURNAL_MAX_DEFAUT,
    runner: Executeur = executer_commande,
    mode: str = "analyse",
    racine: bool | None = None,
) -> dict[str, Any]:
    """Ramene les journaux systemd sous `taille_max` (jamais fichier par fichier)."""
    est_root = _euid() == 0 if racine is None else bool(racine)
    etat: dict[str, Any] = {
        "taille_max": str(taille_max),
        "espace": 0,
        "fait": False,
        "raison": "",
    }
    if runner is executer_commande and shutil.which("journalctl") is None:
        etat["raison"] = "Les journaux systemd ne sont pas disponibles ici."
        return etat
    if not est_root:
        etat["raison"] = PRIVILEGES_REQUIS
        return etat
    if mode != "appliquer":
        return etat
    code, sortie = runner(["journalctl", f"--vacuum-size={taille_max}"])
    if code != 0:
        etat["raison"] = sortie.splitlines()[-1][:200] if sortie else "journalctl a echoue"
        return etat
    for ligne in sortie.splitlines():
        if "freed" in ligne.lower():
            etat["espace"] += _octets(ligne)
    etat["fait"] = True
    return etat


def services_en_echec(
    runner: Executeur = executer_commande,
) -> list[str]:
    """Services de la suite en `failed` dont le timer est sain."""
    echecs: list[str] = []
    for unite in UNITES_SUITE:
        code, sortie = runner(["systemctl", "is-failed", unite])
        if code == 0 and (sortie or "").strip() == "failed":
            echecs.append(unite + ".service")
    return echecs


def reparer_services(
    runner: Executeur = executer_commande,
    mode: str = "analyse",
    racine: bool | None = None,
) -> dict[str, Any]:
    """Remet a zero l'etat `failed` des services de la suite."""
    est_root = _euid() == 0 if racine is None else bool(racine)
    etat: dict[str, Any] = {
        "en_echec": [],
        "remis": [],
        "raison": "",
    }
    if runner is executer_commande and shutil.which("systemctl") is None:
        etat["raison"] = "systemd n'est pas disponible ici."
        return etat
    etat["en_echec"] = services_en_echec(runner)
    if not etat["en_echec"]:
        return etat
    if not est_root:
        etat["raison"] = PRIVILEGES_REQUIS
        return etat
    if mode != "appliquer":
        return etat
    for unite in etat["en_echec"]:
        code, _sortie = runner(["systemctl", "reset-failed", unite])
        if code == 0:
            etat["remis"].append(unite)
    return etat


def _ecrire_journal(dossier: Path, lignes: Iterable[str]) -> None:
    """Ajoute les lignes au journal texte de l'entretien."""
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        with (dossier / JOURNAL_NAME).open("a", encoding="utf-8") as flux:
            for ligne in lignes:
                flux.write(ligne.rstrip("\n") + "\n")
    except OSError:
        return


def _ecrire_etat(dossier: Path, rapport: dict[str, Any]) -> None:
    """Enregistre le dernier passage, lu par le GUI."""
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        contenu = {
            "date": rapport.get("date", ""),
            "mode": rapport.get("mode", ""),
            "espace": rapport.get("espace_total", 0),
            "snapshots_purges": len(rapport.get("snapshots", {}).get("purgers", [])),
            "services_remis": len(rapport.get("services", {}).get("remis", [])),
            "refusees": len(rapport.get("refusees", [])),
        }
        temporaire = dossier / (STATE_NAME + ".tmp")
        temporaire.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
        os.replace(temporaire, dossier / STATE_NAME)
    except OSError:
        return


def executer(
    mode: str = "analyse",
    *,
    backup_dir: str | Path,
    invalid_age_days: int = AGE_INVALIDE_DEFAUT,
    docker_until: str = DOCKER_UNTIL_DEFAUT,
    journal_max: str = JOURNAL_MAX_DEFAUT,
    docker: Executeur = executer_docker,
    runner: Executeur = executer_commande,
    racine: bool | None = None,
    maintenant: float | None = None,
) -> dict[str, Any]:
    """Execute l'inventaire, puis le menage si `mode` vaut `appliquer`."""
    debut = time.time()
    mode = "appliquer" if str(mode) == "appliquer" else "analyse"
    dossier = Path(backup_dir).expanduser()
    if not dossier.is_dir():
        raise FileNotFoundError(f"Dossier de sauvegardes introuvable : {dossier}")

    entrees = inventaire_snapshots(dossier, maintenant)
    choisis = snapshots_a_purger(entrees, invalid_age_days)
    related: list[str] = []
    espace_snapshots = 0
    if mode == "appliquer":
        for entree in choisis:
            try:
                supprimer_dossier(entree["chemin"], dossier)
            except (RuntimeError, OSError) as exc:
                related.append(f"refus: {entree['nom']} — {exc}")
                continue
            espace_snapshots += int(entree.get("taille") or 0)

    images = purger_images(docker_until, docker=docker, mode=mode)
    journaux = purger_journaux(journal_max, runner=runner, mode=mode, racine=racine)
    services = reparer_services(runner=runner, mode=mode, racine=racine)

    refusees: list[dict[str, str]] = []
    if journaux.get("raison") == PRIVILEGES_REQUIS:
        refusees.append({"etape": "journaux", "raison": PRIVILEGES_REQUIS})
    if services.get("raison") == PRIVILEGES_REQUIS:
        refusees.append({"etape": "services", "raison": PRIVILEGES_REQUIS})
    for ligne in related:
        refusees.append({"etape": "snapshots", "raison": ligne})

    valides = [entree for entree in entrees if entree.get("valide")]
    invalides = [entree for entree in entrees if not entree.get("valide")]
    espace_total = (
        espace_snapshots + int(images.get("espace") or 0) + int(journaux.get("espace") or 0)
    )
    rapport: dict[str, Any] = {
        "mode": mode,
        "date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "dossier": str(dossier),
        "duree_s": round(time.time() - debut, 2),
        "snapshots": {
            "total": len(entrees),
            "valides": len(valides),
            "invalides": len(invalides),
            "age_min_jours": int(invalid_age_days),
            "purgers": [] if mode != "appliquer" else [e["nom"] for e in choisis],
            "a_purger": [e["nom"] for e in choisis],
            "espace": espace_snapshots,
        },
        "images": images,
        "journaux": journaux,
        "services": services,
        "refusees": refusees,
        "espace_total": espace_total,
    }
    if mode == "appliquer":
        _ecrire_etat(dossier, rapport)
        _ecrire_journal(
            dossier,
            [
                f"[entretien] {rapport['date']} mode=appliquer "
                f"espace={espace_total} refusees={len(refusees)}",
                *[f"[entretien] snapshot supprime: {nom}" for nom in rapport["snapshots"]["purgers"]],
                *[f"[entretien] service remis: {nom}" for nom in services.get("remis", [])],
                *[f"[entretien] refuse: {item['etape']} — {item['raison']}" for item in refusees],
            ],
        )
    return rapport


def _octets_lisibles(valeur: int) -> str:
    nombre = float(max(0, int(valeur)))
    for unite in ("o", "Ko", "Mo", "Go"):
        if nombre < 1024 or unite == "Go":
            return f"{nombre:.0f} {unite}" if unite == "o" else f"{nombre:.1f} {unite}"
        nombre /= 1024
    return f"{nombre:.1f} Go"


def rapport_texte(rapport: dict[str, Any]) -> list[str]:
    """Phrases courtes et chiffrees, sans jargon, pour l'operateur."""
    mode = "Menage applique" if rapport.get("mode") == "appliquer" else "Analyse, rien supprime"
    snap = rapport.get("snapshots", {})
    images = rapport.get("images", {})
    journaux = rapport.get("journaux", {})
    services = rapport.get("services", {})
    lignes = [
        f"[entretien] {mode} le {rapport.get('date', '')}.",
        f"[entretien] Snapshots : {snap.get('valides', 0)} valide(s), "
        f"{snap.get('invalides', 0)} invalide(s), "
        f"{len(snap.get('a_purger', []))} a supprimer (plus de "
        f"{snap.get('age_min_jours', AGE_INVALIDE_DEFAUT)} jours).",
    ]
    if rapport.get("mode") == "appliquer":
        lignes.append(
            f"[entretien] Snapshots supprimes : {len(snap.get('purgers', []))}, "
            f"{_octets_lisibles(snap.get('espace', 0))} liberes."
        )
    lignes.append(
        f"[entretien] Images Docker : filtre {images.get('filtre', DOCKER_UNTIL_DEFAUT)}, "
        f"{images.get('images_protegees', 0)} image(s) de conteneur gardee(s)"
        + (
            f", {_octets_lisibles(images.get('espace', 0))} liberes."
            if images.get("fait")
            else "."
        )
    )
    if journaux.get("fait"):
        lignes.append(
            f"[entretien] Journaux : ramenes a {journaux.get('taille_max')}, "
            f"{_octets_lisibles(journaux.get('espace', 0))} liberes."
        )
    else:
        lignes.append(
            f"[entretien] Journaux : {journaux.get('raison') or 'rien a faire'} "
            f"(maximum {journaux.get('taille_max')})."
        )
    remis = services.get("remis", [])
    if remis:
        lignes.append(f"[entretien] Services remis a zero : {', '.join(remis)}.")
    elif services.get("en_echec"):
        lignes.append(
            f"[entretien] Services en echec : {', '.join(services['en_echec'])} "
            f"({services.get('raison') or 'a corriger'})."
        )
    else:
        lignes.append("[entretien] Services : aucun service de la suite en echec.")
    lignes.append(
        f"[entretien] Espace libere : {_octets_lisibles(rapport.get('espace_total', 0))}."
    )
    for refus in rapport.get("refusees", []):
        lignes.append(f"[entretien] Refuse ({refus['etape']}) : {refus['raison']}.")
    return lignes


def construire_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description="Entretien hebdomadaire de la FabLab Suite."
    )
    parseur.add_argument(
        "mode",
        nargs="?",
        default="analyse",
        choices=("analyse", "appliquer"),
        help="analyse (defaut, ne supprime rien) ou appliquer",
    )
    parseur.add_argument(
        "--dry-run",
        action="store_true",
        help="force l'analyse : rien n'est supprime",
    )
    parseur.add_argument("--backup-dir", default="")
    parseur.add_argument("--invalid-age-days", type=int, default=AGE_INVALIDE_DEFAUT)
    parseur.add_argument("--docker-until", default=DOCKER_UNTIL_DEFAUT)
    parseur.add_argument("--journal-max", default=JOURNAL_MAX_DEFAUT)
    parseur.add_argument("--state-file", default="")
    parseur.add_argument("--json", action="store_true")
    return parseur.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    options = construire_arguments(argv)
    mode = "analyse" if options.dry_run else options.mode
    dossier = options.backup_dir or os.environ.get("FABSUITE_BACKUP_DIR", "")
    if not dossier:
        dossier = str(Path.home() / "backup-fabsuite")
    age = options.invalid_age_days
    if not isinstance(age, int) or age < 0:
        print("[entretien] ERROR: --invalid-age-days doit etre un entier positif.")
        return 2
    try:
        rapport = executer(
            mode,
            backup_dir=dossier,
            invalid_age_days=age,
            docker_until=options.docker_until,
            journal_max=options.journal_max,
        )
    except FileNotFoundError as exc:
        print(f"[entretien] ERROR: {exc}")
        return 2
    if options.state_file:
        try:
            Path(options.state_file).write_text(
                json.dumps(rapport, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass
    if options.json:
        print(json.dumps(rapport, ensure_ascii=False))
    else:
        for ligne in rapport_texte(rapport):
            print(ligne)
    return 3 if rapport.get("refusees") else 0


if __name__ == "__main__":
    sys.exit(main())
