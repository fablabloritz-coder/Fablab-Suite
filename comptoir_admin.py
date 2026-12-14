#!/usr/bin/env python3
"""Registre des postes de comptoir de la FabLab Suite (lecture et écriture).

Le centre de contrôle appelle cet outil en mode local et en mode SSH. Les
applications, elles, lisent seulement ``<root>/postes.json`` (voir
``fabsuite_core/poste.py``).

    python3 comptoir_admin.py --root ./comptoir list
    python3 comptoir_admin.py --root ./comptoir add --nom "Comptoir prêts"
    python3 comptoir_admin.py --root ./comptoir revoke --id p-1a2b3c4d

Sortie JSON avec ``--json`` pour le GUI. Le fichier est écrit de façon
atomique, en 0600, dans un dossier 0700 : il contient les secrets des postes.
Les applications ne le lisent pas directement : chaque conteneur Fabtrack et
PretGo en tient une copie privée en mémoire, faite par son point d'entrée
(root), ce qui laisse le registre lisible par le seul opérateur. La
révocation reste la parade.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
from datetime import datetime
from pathlib import Path

FICHIER = "postes.json"
VERROU = ".verrou"
FORMAT = 1
NOM_MAX = 60


class ErreurPoste(Exception):
    """Erreur lisible par l'opérateur, sans trace technique."""


# ─────────────────────────────────────────────────────────────────────────────
#  Lecture / écriture
# ─────────────────────────────────────────────────────────────────────────────

def charger(root) -> dict:
    """Registre complet, même vide. Un fichier illisible est une erreur."""
    chemin = Path(root) / FICHIER
    if not chemin.is_file():
        return {"format": FORMAT, "postes": []}
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ErreurPoste(f"Registre illisible : {chemin}") from exc
    if not isinstance(donnees, dict) or not isinstance(donnees.get("postes"), list):
        raise ErreurPoste(f"Registre invalide : {chemin}")
    donnees.setdefault("format", FORMAT)
    return donnees


def _ecrire(root, donnees: dict) -> Path:
    dossier = Path(root)
    dossier.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(dossier, 0o700)
    except OSError:
        pass
    cible = dossier / FICHIER
    descripteur, temporaire = tempfile.mkstemp(dir=str(dossier), prefix=".postes-")
    try:
        with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
            json.dump(donnees, fichier, ensure_ascii=False, indent=2)
            fichier.write("\n")
            fichier.flush()
            os.fsync(fichier.fileno())
        os.chmod(temporaire, 0o600)
        os.replace(temporaire, cible)
    except BaseException:
        try:
            os.unlink(temporaire)
        except OSError:
            pass
        raise
    return cible


class verrou:
    """Verrou exclusif du registre, pour deux clics simultanés du GUI."""

    def __init__(self, root):
        self.chemin = Path(root) / VERROU
        self.fichier = None

    def __enter__(self):
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.fichier = open(self.chemin, "a+", encoding="utf-8")
        try:
            import fcntl
        except ImportError:  # pragma: no cover - Windows
            return self
        fcntl.flock(self.fichier.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        try:
            import fcntl
        except ImportError:  # pragma: no cover - Windows
            fcntl = None
        if fcntl is not None and self.fichier is not None:
            fcntl.flock(self.fichier.fileno(), fcntl.LOCK_UN)
        if self.fichier is not None:
            self.fichier.close()
            self.fichier = None
        return False


# ─────────────────────────────────────────────────────────────────────────────
#  Opérations
# ─────────────────────────────────────────────────────────────────────────────

def lister(root) -> list:
    return list(charger(root)["postes"])


def ajouter(root, nom, cree_par="") -> dict:
    nom = str(nom or "").strip()
    if not nom:
        raise ErreurPoste("Le nom du poste est requis.")
    if len(nom) > NOM_MAX:
        raise ErreurPoste(f"Nom trop long ({NOM_MAX} caractères maximum).")
    with verrou(root):
        donnees = charger(root)
        for poste in donnees["postes"]:
            if not poste.get("revoque_le") and str(poste.get("nom", "")).lower() == nom.lower():
                raise ErreurPoste(f"Un poste actif porte déjà le nom « {nom} ».")
        poste = {
            "id": f"p-{secrets.token_hex(4)}",
            "nom": nom,
            "secret": secrets.token_urlsafe(24),
            "cree_le": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "cree_par": str(cree_par or "").strip(),
            "revoque_le": "",
        }
        donnees["postes"].append(poste)
        _ecrire(root, donnees)
    return poste


def revoquer(root, poste_id) -> dict:
    poste_id = str(poste_id or "").strip()
    if not poste_id:
        raise ErreurPoste("L'identifiant du poste est requis.")
    with verrou(root):
        donnees = charger(root)
        for poste in donnees["postes"]:
            if poste.get("id") != poste_id:
                continue
            if poste.get("revoque_le"):
                raise ErreurPoste(f"Le poste {poste_id} est déjà révoqué.")
            poste["revoque_le"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _ecrire(root, donnees)
            return poste
    raise ErreurPoste(f"Poste inconnu : {poste_id}")


# ─────────────────────────────────────────────────────────────────────────────
#  Ligne de commande
# ─────────────────────────────────────────────────────────────────────────────

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Registre des postes de comptoir.")
    parser.add_argument("--root", default="./comptoir", help="Dossier du registre.")
    parser.add_argument("--json", action="store_true", help="Sortie JSON pour le GUI.")
    parser.add_argument("--operateur", default="", help="Nom de l'opérateur qui déclare.")
    sous = parser.add_subparsers(dest="commande", required=True)
    sous.add_parser("list", help="Liste les postes.")
    ajout = sous.add_parser("add", help="Déclare un poste.")
    ajout.add_argument("--nom", required=True)
    retrait = sous.add_parser("revoke", help="Révoque un poste.")
    retrait.add_argument("--id", required=True, dest="poste_id")
    return parser


def _code_masque(secret) -> str:
    """Description du code : sa longueur seulement, aucune partie de la valeur."""
    return f"{len(str(secret or ''))} caractères"


def _sortie(donnees: dict, code: int = 0):
    print(json.dumps(donnees, ensure_ascii=False))
    return code


def main(argv=None) -> int:
    arguments = _parser().parse_args(argv)
    root = arguments.root
    try:
        if arguments.commande == "list":
            postes = lister(root)
            if arguments.json:
                return _sortie({"ok": True, "postes": postes})
            for poste in postes:
                etat = f"révoqué le {poste['revoque_le']}" if poste.get("revoque_le") else "actif"
                print(f"{poste.get('id', '')}\t{poste.get('nom', '')}\t{etat}")
            if not postes:
                print("Aucun poste déclaré.")
            return 0

        if arguments.commande == "add":
            poste = ajouter(root, arguments.nom, cree_par=arguments.operateur)
            if arguments.json:
                return _sortie({"ok": True, "poste": poste})
            print(f"Poste déclaré : {poste['nom']} ({poste['id']})")
            # Le secret n'est jamais affiché en clair : la sortie d'un
            # terminal peut rester dans un journal. Le lien complet est dans
            # la carte « Postes de comptoir » du centre de contrôle, ou avec
            # ``--json`` (réservé au GUI).
            print(
                f"Code d'activation : {_code_masque(poste['secret'])} "
                "(non affiché)"
            )
            print(
                "Lien complet : carte « Postes de comptoir » du centre de "
                "contrôle, ou sortie --json."
            )
            return 0

        if arguments.commande == "revoke":
            poste = revoquer(root, arguments.poste_id)
            if arguments.json:
                return _sortie({"ok": True, "poste": poste})
            print(f"Poste révoqué : {poste['nom']} ({poste['id']})")
            return 0

        raise ErreurPoste(f"Commande inconnue : {arguments.commande}")
    except ErreurPoste as exc:
        if arguments.json:
            return _sortie({"ok": False, "error": str(exc)}, code=2)
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        message = (
            "Dossier du registre non inscriptible "
            f"({exc.filename or root}). Verifiez les droits du dossier comptoir."
        )
        if arguments.json:
            return _sortie({"ok": False, "error": message}, code=2)
        print(f"Erreur : {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
