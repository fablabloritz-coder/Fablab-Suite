#!/usr/bin/env python3
"""Empreintes des bases et des fichiers de la FabLab Suite, avant / apres bascule.

Le script releve, pour chaque application, le nombre de lignes, l'integrite
SQLite et une empreinte SHA-256 par colonne de chaque table, ainsi que les
empreintes des fichiers d'uploads et d'icones. La comparaison verifie que
chaque table et chaque colonne d'avant se retrouve a l'identique apres :
meme nombre de lignes, meme contenu. Une migration qui ajoute une table ou
une colonne est signalee comme ajout, jamais comme perte.

Bibliotheque standard uniquement (python3 sur le serveur ou le poste).

Les bases et les fichiers sont toujours lus sur une copie temporaire, jamais
directement dans le dossier de donnees : aucune ouverture SQLite n'y cree de
`-wal`/`-shm`, aucun proprietaire n'y est modifie. Si un fichier appartient
au conteneur (uid 100, mode 600) et n'est pas lisible par l'operateur, la
copie passe par un conteneur Docker jetable en root, avec le dossier de
donnees monte en lecture seule.

Exemples :
    python3 scripts/empreintes_bases.py relever \\
        --install-dir ~/fablab-suite \\
        --env-file ~/fabsuite-installer/fabsuite-ubuntu.env \\
        --sortie avant.json
    python3 scripts/empreintes_bases.py relever \\
        --install-dir ~/fablab-suite-beta --env-file ~/fablab-suite-beta/.env \\
        --sortie beta.json
    python3 scripts/empreintes_bases.py comparer avant.json apres.json

Codes de sortie :
    0  identique (ajouts toleres)
    1  ecart (ligne, colonne, table ou fichier perdu ou modifie)
    2  erreur de lecture ou d'arguments
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import posixpath
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

VERSION_FORMAT = 1

# Cle d'environnement, dossier de l'application, chemin par defaut, base connue.
SOURCES = (
    ("FABHOME_DATA_PATH", "FabHome", "./data", "fabhome.db"),
    ("FABHOME_ICONS_PATH", "FabHome", "./icons", ""),
    ("FABTRACK_DATA_PATH", "Fabtrack", "./docker-data/data", "fabtrack.db"),
    ("FABTRACK_UPLOADS_PATH", "Fabtrack", "./docker-data/uploads", ""),
    ("PRETGO_DATA_PATH", "PretGo", "./docker-data/data", "gestion_prets.db"),
    ("PRETGO_UPLOADS_PATH", "PretGo", "./docker-data/uploads/materiel", ""),
    ("FABBOARD_DATA_PATH", "FabBoard", "./docker-data/data", "fabboard.db"),
    ("FABBOARD_UPLOADS_PATH", "FabBoard", "./docker-data/uploads", ""),
    ("FABINVENTORY_DATA_PATH", "FabInventory", "./docker-data/data", "fabinventory.db"),
)
TABLES_IGNOREES = ("sqlite_", "schema_migrations", "schema_version")
BASE_EXTENSIONS = (".db", ".sqlite", ".sqlite3")
GENRE = "empreintes-bases-fabsuite"

APPS_IMAGES = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
SOCKETS_DOCKER = (
    "unix:///run/snap.docker/docker.sock",
    "unix:///var/snap/docker/current/run/docker.sock",
    "unix:///var/run/docker.sock",
    "unix:///run/docker.sock",
)


class ErreurLecture(Exception):
    """Lecture d'un fichier de donnees impossible, avec une cause lisible."""


# Copie brute de l'arborescence par un conteneur root. Le dossier de donnees
# est monte en lecture seule : aucun sidecar n'y est cree et aucun proprietaire
# n'y est modifie. Les copies sont rendues au proprietaire du dossier cible
# (celui de l'operateur) pour rester lisibles par le script.
_SCRIPT_COPIE_CONTENEUR = r'''
import os
import shutil
import sys

source, cible = sys.argv[1], sys.argv[2]
try:
    reference = os.stat(cible)
    uid, gid = reference.st_uid, reference.st_gid
except OSError:
    uid, gid = None, None


def donner(chemin, mode):
    try:
        os.chmod(chemin, mode)
    except OSError:
        pass
    if uid is not None:
        try:
            os.chown(chemin, uid, gid)
        except OSError:
            pass


for racine, dossiers, fichiers in os.walk(source):
    relatif = os.path.relpath(racine, source)
    dossier_cible = cible if relatif == "." else os.path.join(cible, relatif)
    os.makedirs(dossier_cible, exist_ok=True)
    donner(dossier_cible, 0o700)
    dossiers[:] = [
        nom
        for nom in dossiers
        if not os.path.islink(os.path.join(racine, nom))
    ]
    for nom in fichiers:
        # Le -shm est transitoire : SQLite le recree autour de la copie.
        if nom.endswith("-shm"):
            continue
        chemin_source = os.path.join(racine, nom)
        if os.path.islink(chemin_source) or not os.path.isfile(chemin_source):
            continue
        chemin_cible = os.path.join(dossier_cible, nom)
        shutil.copyfile(chemin_source, chemin_cible)
        donner(chemin_cible, 0o600)
'''


def _erreur_droits(exc):
    if isinstance(exc, PermissionError):
        return True
    return isinstance(exc, OSError) and getattr(exc, "errno", None) in (
        errno.EACCES,
        errno.EPERM,
    )


def _executer_docker(arguments, hote, timeout=15):
    """Lance `docker` sur un demon donne. Retourne stdout, ou None si echec."""
    env = os.environ.copy()
    if hote:
        env["DOCKER_HOST"] = hote
    try:
        processus = subprocess.run(
            ["docker", *arguments],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if processus.returncode != 0:
        return None
    return processus.stdout or ""


def _hote_docker():
    """Demon Docker joignable, comme le lanceur (snap ou apt). None si absent."""
    if shutil.which("docker") is None:
        return None
    candidats = []
    for cle in ("FABSUITE_DOCKER_HOST", "DOCKER_HOST"):
        valeur = str(os.environ.get(cle) or "").strip()
        if valeur and valeur not in candidats:
            candidats.append(valeur)
    for hote in SOCKETS_DOCKER:
        if hote not in candidats:
            candidats.append(hote)
    candidats.append("")
    repli = None
    noms_apps = set(APPS_IMAGES) | {app + "-beta" for app in APPS_IMAGES}
    for hote in candidats:
        if hote.startswith("unix://") and not os.path.exists(
            hote[len("unix://"):]
        ):
            continue
        sortie = _executer_docker(
            ["ps", "--format", "{{.Names}}"], hote, timeout=8
        )
        if sortie is None:
            continue
        noms = set(sortie.split())
        if "fabsuite-keycloak" in noms or noms & noms_apps:
            return hote
        if repli is None:
            repli = hote
    return repli


def _parent_temporaire():
    """Dossier de travail visible du demon Docker (evite /tmp sous snap)."""
    courant = os.environ.get("FABSUITE_EMPLACEMENT_TEMPORAIRE") or os.getcwd()
    try:
        if os.path.isdir(courant) and os.access(courant, os.W_OK | os.X_OK):
            return courant
    except OSError:
        pass
    return None


def _copier_arbre_par_conteneur(source, destination, app):
    """Copie un dossier de donnees via un conteneur root, source en lecture seule."""
    source = os.path.abspath(os.fspath(source))
    destination = os.path.abspath(os.fspath(destination))
    if shutil.which("docker") is None:
        raise ErreurLecture(
            f"lecture de {source} impossible (droits du compte courant) et "
            "Docker est introuvable : lance le releve avec un compte qui peut "
            "lire les fichiers, ou installe Docker."
        )
    hote = _hote_docker()
    if hote is None:
        raise ErreurLecture(
            f"lecture de {source} impossible (droits du compte courant) et "
            "Docker ne repond pas : demarre Docker ou verifie l'acces au "
            "socket, puis relance le releve."
        )
    sortie = _executer_docker(
        ["images", "--format", "{{.Repository}}:{{.Tag}}"], hote, timeout=20
    )
    if sortie is None:
        raise ErreurLecture(
            f"lecture de {source} impossible (droits du compte courant) et "
            "la liste des images Docker n'a pas pu etre lue : verifie l'acces "
            "au demon Docker, puis relance le releve."
        )
    images = [
        ligne.strip()
        for ligne in sortie.splitlines()
        if ligne.strip() and "<none>" not in ligne
    ]
    image = ""
    for candidat in images:
        if app.lower() in candidat.lower():
            image = candidat
            break
    if not image:
        raise ErreurLecture(
            f"lecture de {source} impossible (droits du compte courant) et "
            f"aucune image Docker de « {app} » n'est disponible pour une copie "
            "par conteneur (images presentes : "
            + (", ".join(images) if images else "aucune")
            + "). Installe ou mets a jour la suite, puis relance le releve."
        )
    commande = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0:0",
        "--entrypoint",
        "python3",
        "-v",
        f"{source}:/empreintes/src:ro",
        "-v",
        f"{destination}:/empreintes/copie",
        image,
        "-",
        "/empreintes/src",
        "/empreintes/copie",
    ]
    env = os.environ.copy()
    if hote:
        env["DOCKER_HOST"] = hote
    try:
        processus = subprocess.run(
            commande,
            input=_SCRIPT_COPIE_CONTENEUR,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ErreurLecture(
            f"copie par conteneur de {source} impossible ({exc})."
        ) from None
    if processus.returncode != 0:
        lignes = (processus.stderr or processus.stdout or "").strip().splitlines()
        raise ErreurLecture(
            f"copie par conteneur de {source} impossible"
            + (
                f" ({lignes[-1][:300]})"
                if lignes
                else f" (code {processus.returncode})"
            )
        )


def lire_env(chemin):
    """Valeurs CLE=valeur d'un fichier d'environnement, sans l'executer."""
    valeurs = {}
    try:
        texte = Path(chemin).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise SystemExit(f"Lecture impossible de {chemin} : {exc}")
    for ligne in texte.splitlines():
        brute = ligne.strip()
        if not brute or brute.startswith("#") or "=" not in brute:
            continue
        cle, _, valeur = brute.partition("=")
        cle = cle.strip()
        if cle.startswith("export "):
            cle = cle[len("export ") :].strip()
        valeur = valeur.strip()
        if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in ("'", '\"'):
            valeur = valeur[1:-1]
        if cle:
            valeurs[cle] = valeur
    return valeurs


def resoudre_chemin(install_dir, dossier_app, valeur, defaut):
    brut = str(valeur or "").strip() or defaut
    if posixpath.isabs(brut) or os.path.isabs(brut):
        return Path(brut)
    return Path(install_dir) / dossier_app / brut


def hash_fichier(chemin):
    empreinte = hashlib.sha256()
    with open(chemin, "rb") as handle:
        for bloc in iter(lambda: handle.read(1024 * 1024), b""):
            empreinte.update(bloc)
    return empreinte.hexdigest()


def liste_fichiers(dossier):
    """{chemin relatif posix: sha256} des fichiers d'un dossier.

    Un dossier ou un fichier illisible leve OSError (jamais ignore en
    silence) : l'appelant bascule alors sur la copie par conteneur.
    """
    resultat = {}
    racine = Path(dossier)
    if not racine.is_dir():
        return resultat

    def lever_erreur(exc):
        raise exc

    for courant, _dossiers, noms in os.walk(racine, onerror=lever_erreur):
        for nom in noms:
            chemin = Path(courant) / nom
            if not chemin.is_file():
                continue
            relatif = chemin.relative_to(racine).as_posix()
            resultat[relatif] = hash_fichier(chemin)
    return resultat


def _valeur_canonique(valeur):
    if valeur is None:
        return "N"
    if isinstance(valeur, bytes):
        return "B:" + valeur.hex()
    if isinstance(valeur, float):
        return "F:" + repr(valeur)
    if isinstance(valeur, int):
        return "I:" + str(valeur)
    return "T:" + str(valeur)


def _digest_colonne(valeurs):
    empreinte = hashlib.sha256()
    for valeur in valeurs:
        donnees = valeur.encode("utf-8", errors="replace")
        empreinte.update(str(len(donnees)).encode("ascii") + b":" + donnees + b"\n")
    return empreinte.hexdigest()


def _copier_fichiers_lecture(base, copie):
    """Copie directe par l'operateur de la base et de ses compagnons."""
    shutil.copyfile(base, copie)
    for suffixe in ("-wal", "-journal"):
        compagnon = os.fspath(base) + suffixe
        if os.path.isfile(compagnon):
            shutil.copyfile(compagnon, os.fspath(copie) + suffixe)


def empreinte_base(chemin, app, dossier_travail, obtenir_copie_conteneur):
    """Details d'une base SQLite, lus sur une copie temporaire uniquement.

    La base et ses compagnons `-wal`/`-journal` sont copies dans un dossier
    temporaire possede par l'operateur, puis la copie est ouverte. Le dossier
    de donnees n'est jamais ouvert en ecriture : aucun sidecar n'y est cree ni
    supprime, aucun proprietaire n'y est change. Si la copie directe est
    refusee (base 0600 d'un conteneur, autre uid), la base est relue depuis
    une copie d'arborescence faite par un conteneur root.
    """
    chemin = Path(chemin)
    dossier = Path(tempfile.mkdtemp(prefix="base-", dir=dossier_travail))
    try:
        copie = dossier / chemin.name
        try:
            _copier_fichiers_lecture(chemin, copie)
        except OSError as exc:
            if not _erreur_droits(exc):
                raise
            copie = Path(obtenir_copie_conteneur()) / chemin.name
            if not copie.is_file():
                raise ErreurLecture(
                    f"lecture de la base {chemin.name} de {app} impossible "
                    f"({chemin}) : la copie par conteneur s'est terminee sans "
                    "cette base (dossier temporaire non visible par Docker ou "
                    "copie incomplete). Verifie que Docker voit le dossier de "
                    "travail et que l'image de l'application est a jour, puis "
                    "relance la bascule."
                ) from None
        octets = copie.stat().st_size
        conn = sqlite3.connect(str(copie))
        try:
            if app == "fabinventory":
                try:
                    ligne = conn.execute(
                        "SELECT MAX(version) FROM schema_version"
                    ).fetchone()
                    schema = int(ligne[0]) if ligne and ligne[0] is not None else 0
                except sqlite3.Error:
                    schema = 0
            else:
                schema = int(
                    conn.execute("PRAGMA user_version").fetchone()[0] or 0
                )
            integrite = [
                str(r[0])
                for r in conn.execute("PRAGMA integrity_check").fetchall()
            ]
            tables = {}
            noms = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                ).fetchall()
            ]
            for table in noms:
                if any(table.startswith(prefixe) for prefixe in TABLES_IGNOREES):
                    continue
                colonnes = [
                    str(r[1])
                    for r in conn.execute(f'PRAGMA table_info("{table}")')
                ]
                if not colonnes:
                    continue
                lignes = [
                    tuple(_valeur_canonique(v) for v in ligne)
                    for ligne in conn.execute(f'SELECT * FROM "{table}"').fetchall()
                ]
                # Ordre independant de l'ordre d'insertion : contenu identique =
                # meme empreinte, quelle que soit la facon dont les lignes sont rangees.
                lignes.sort()
                tables[table] = {
                    "lignes": len(lignes),
                    "colonnes": {
                        nom: _digest_colonne(ligne[idx] for ligne in lignes)
                        for idx, nom in enumerate(colonnes)
                    },
                }
        finally:
            conn.close()
        return {
            "fichier": chemin.name,
            "chemin": str(chemin),
            "octets": octets,
            "schema": schema,
            "integrite": "ok"
            if integrite and integrite[0].lower() == "ok"
            else "; ".join(integrite[:3]),
            "tables": tables,
        }
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def bases_du_dossier(dossier):
    racine = Path(dossier)
    if not racine.is_dir():
        return []
    return [
        racine / nom
        for nom in sorted(os.listdir(racine))
        if (racine / nom).is_file() and nom.lower().endswith(BASE_EXTENSIONS)
    ]


def relever(install_dir, env_file=None, sources_cli=None):
    if sources_cli:
        sources = []
        for spec in sources_cli:
            morceaux = spec.split("|")
            if len(morceaux) != 3:
                raise SystemExit(
                    "Source invalide (attendu APP|ROLE|CHEMIN) : " + spec
                )
            app, role, chemin = morceaux
            sources.append((app, role, Path(chemin)))
    else:
        if not env_file:
            raise SystemExit("Indiquer --env-file ou au moins un --source.")
        env = lire_env(env_file)
        sources = []
        for cle, app, defaut, _base in SOURCES:
            chemin = resoudre_chemin(install_dir, app, env.get(cle), defaut)
            role = "data" if cle.endswith("_DATA_PATH") else (
                "icons" if cle.endswith("_ICONS_PATH") else "uploads"
            )
            sources.append((app, role, chemin))

    donnees = {
        "format": VERSION_FORMAT,
        "genre": GENRE,
        "releve_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "install_dir": str(install_dir or ""),
        "sources": [],
        "bases": {},
    }
    for app, role, chemin in sources:
        entree = {
            "app": app,
            "role": role,
            "chemin": str(chemin),
            "existe": Path(chemin).is_dir(),
        }
        if role == "data":
            if not entree["existe"]:
                entree["bases"] = []
            else:
                entree["bases"] = []
                with tempfile.TemporaryDirectory(
                    prefix="fabsuite-empreintes-", dir=_parent_temporaire()
                ) as tmp:
                    copie_conteneur = {}

                    def obtenir_copie_conteneur():
                        if "chemin" not in copie_conteneur:
                            destination = Path(tmp) / "conteneur"
                            destination.mkdir()
                            _copier_arbre_par_conteneur(
                                chemin, destination, app.lower()
                            )
                            copie_conteneur["chemin"] = destination
                        return copie_conteneur["chemin"]

                    try:
                        noms = [p.name for p in bases_du_dossier(chemin)]
                    except OSError as exc:
                        if not _erreur_droits(exc):
                            raise
                        copie = obtenir_copie_conteneur()
                        noms = [p.name for p in bases_du_dossier(copie)]
                    for nom in noms:
                        details = empreinte_base(
                            chemin / nom,
                            app.lower(),
                            tmp,
                            obtenir_copie_conteneur,
                        )
                        entree["bases"].append(details["fichier"])
                        donnees["bases"][f"{app}/{details['fichier']}"] = details
        else:
            if entree["existe"]:
                with tempfile.TemporaryDirectory(
                    prefix="fabsuite-empreintes-", dir=_parent_temporaire()
                ) as tmp:
                    copie_conteneur = []

                    def obtenir_copie_fichiers():
                        if not copie_conteneur:
                            destination = Path(tmp) / "conteneur"
                            destination.mkdir()
                            _copier_arbre_par_conteneur(
                                chemin, destination, app.lower()
                            )
                            copie_conteneur.append(destination)
                        return copie_conteneur[0]

                    try:
                        fichiers = liste_fichiers(chemin)
                    except OSError as exc:
                        if not _erreur_droits(exc):
                            raise
                        fichiers = liste_fichiers(obtenir_copie_fichiers())
            else:
                fichiers = {}
            entree["fichiers"] = len(fichiers)
            entree["empreintes"] = fichiers
        donnees["sources"].append(entree)
    return donnees


def _index_sources(donnees):
    index = {}
    for source in donnees.get("sources") or []:
        index[(source.get("app"), source.get("role"))] = source
    return index


def comparer(avant, apres):
    """Compare deux releves. Retourne (ok, lignes_de_rapport)."""
    rapport = []
    ecarts = []
    if avant.get("genre") != GENRE or apres.get("genre") != GENRE:
        raise SystemExit("Fichier d'empreintes non reconnu.")
    bases_avant = avant.get("bases") or {}
    bases_apres = apres.get("bases") or {}
    for cle in sorted(bases_avant):
        ref = bases_avant[cle]
        apres_base = bases_apres.get(cle)
        if apres_base is None:
            ecarts.append(f"BASE ABSENTE apres : {cle}")
            continue
        if apres_base.get("integrite") != "ok":
            ecarts.append(
                f"{cle} : integrite SQLite en echec ({apres_base.get('integrite')})"
            )
        if apres_base.get("schema", 0) < ref.get("schema", 0):
            ecarts.append(
                f"{cle} : schema {apres_base.get('schema')} < {ref.get('schema')} "
                "avant la bascule"
            )
        avant_tables = ref.get("tables") or {}
        apres_tables = apres_base.get("tables") or {}
        ajouts = []
        for table, ref_table in sorted(avant_tables.items()):
            table_apres = apres_tables.get(table)
            if table_apres is None:
                ecarts.append(f"{cle} : table {table} absente apres")
                continue
            if table_apres.get("lignes") != ref_table.get("lignes"):
                ecarts.append(
                    f"{cle} : table {table} a {table_apres.get('lignes')} lignes "
                    f"au lieu de {ref_table.get('lignes')}"
                )
            for colonne, digest in sorted((ref_table.get("colonnes") or {}).items()):
                digest_apres = (table_apres.get("colonnes") or {}).get(colonne)
                if digest_apres is None:
                    ecarts.append(f"{cle} : colonne {table}.{colonne} absente apres")
                elif digest_apres != digest:
                    ecarts.append(
                        f"{cle} : contenu modifie pour {table}.{colonne}"
                    )
            nouvelles_colonnes = set(table_apres.get("colonnes") or {}) - set(
                ref_table.get("colonnes") or {}
            )
            if nouvelles_colonnes:
                ajouts.append(
                    f"{table} +{len(nouvelles_colonnes)} colonne(s)"
                )
        nouvelles_tables = set(apres_tables) - set(avant_tables)
        if nouvelles_tables:
            ajouts.append(
                "nouvelles tables : " + ", ".join(sorted(nouvelles_tables))
            )
        if ajouts:
            rapport.append(
                f"AJOUT  {cle} (schema {ref.get('schema')} -> {apres_base.get('schema')}) : "
                + " ; ".join(ajouts)
            )
        rapport.append(
            f"OK     {cle} : {len(avant_tables)} table(s), "
            f"{sum(t.get('lignes', 0) for t in avant_tables.values())} ligne(s) identiques"
        )

    # Fichiers (uploads, icones) : chaque fichier d'avant doit etre la, intact.
    sources_avant = _index_sources(avant)
    sources_apres = _index_sources(apres)
    for cle, source in sorted(sources_avant.items()):
        if source.get("role") == "data":
            continue
        app, role = cle
        cible = sources_apres.get(cle)
        if cible is None:
            ecarts.append(f"SOURCE ABSENTE apres : {app}/{role}")
            continue
        ref_fichiers = source.get("empreintes") or {}
        fichiers_apres = cible.get("empreintes") or {}
        manquants = sorted(set(ref_fichiers) - set(fichiers_apres))
        modifies = sorted(
            nom
            for nom in ref_fichiers
            if nom in fichiers_apres and fichiers_apres[nom] != ref_fichiers[nom]
        )
        for nom in manquants:
            ecarts.append(f"{app}/{role} : fichier {nom} absent apres")
        for nom in modifies:
            ecarts.append(f"{app}/{role} : fichier {nom} modifie")
        ajoutes = sorted(set(fichiers_apres) - set(ref_fichiers))
        if ajoutes and not manquants and not modifies:
            rapport.append(
                f"AJOUT  {app}/{role} : {len(ajoutes)} fichier(s) en plus"
            )
        if not manquants and not modifies:
            rapport.append(
                f"OK     {app}/{role} : {len(ref_fichiers)} fichier(s) identiques"
            )

    ok = not ecarts
    return ok, rapport + ["ECART  " + e for e in ecarts]


def _charger(chemin):
    try:
        with open(chemin, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Lecture impossible de {chemin} : {exc}")


def main(argv=None):
    parseur = argparse.ArgumentParser(
        description="Empreintes des bases et fichiers FabLab Suite avant/apres bascule"
    )
    sous = parseur.add_subparsers(dest="action", required=True)
    relever_p = sous.add_parser("relever", help="Enregistre les empreintes")
    relever_p.add_argument("--install-dir", default=".")
    relever_p.add_argument("--env-file", default="")
    relever_p.add_argument(
        "--source",
        action="append",
        default=[],
        help="APP|ROLE|CHEMIN (repetable), a la place de --env-file",
    )
    relever_p.add_argument("--sortie", required=True)
    comparer_p = sous.add_parser("comparer", help="Compare deux releves")
    comparer_p.add_argument("avant")
    comparer_p.add_argument("apres")
    args = parseur.parse_args(argv)

    if args.action == "relever":
        try:
            donnees = relever(args.install_dir, args.env_file, args.source or None)
        except ErreurLecture as exc:
            print(f"ERREUR: {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            print(f"ERREUR: lecture des donnees impossible ({exc}).", file=sys.stderr)
            return 2
        texte = json.dumps(donnees, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
        if args.sortie == "-":
            print(texte, end="")
            return 0
        Path(args.sortie).write_text(texte, encoding="utf-8")
        nb_bases = len(donnees["bases"])
        print(f"Empreintes enregistrees dans {args.sortie} ({nb_bases} base(s)).")
        return 0

    ok, rapport = comparer(_charger(args.avant), _charger(args.apres))
    for ligne in rapport:
        print(ligne)
    if ok:
        print("RESULTAT : aucune perte, aucun contenu modifie a tort.")
        return 0
    print("RESULTAT : ECART detecte, voir les lignes ECART.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
