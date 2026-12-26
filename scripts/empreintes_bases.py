#!/usr/bin/env python3
"""Empreintes des bases et des fichiers de la FabLab Suite, avant / apres bascule.

Le script releve, pour chaque application, le nombre de lignes, l'integrite
SQLite et une empreinte SHA-256 par colonne de chaque table, ainsi que les
empreintes des fichiers d'uploads et d'icones. La comparaison verifie que
chaque table et chaque colonne d'avant se retrouve a l'identique apres :
meme nombre de lignes, meme contenu. Une migration qui ajoute une table ou
une colonne est signalee comme ajout, jamais comme perte.

Bibliotheque standard uniquement (python3 sur le serveur ou le poste).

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
import hashlib
import json
import os
import posixpath
import sqlite3
import sys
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
        if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in ("'", '"'):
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
    """{chemin relatif posix: sha256} des fichiers d'un dossier."""
    resultat = {}
    racine = Path(dossier)
    if not racine.is_dir():
        return resultat
    for chemin in sorted(racine.rglob("*")):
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


def _sidecars_operateur_bloquants(base_uid, euid, etats):
    """Suffixes a retirer quand l'operateur bloque une base du conteneur."""
    if base_uid is None or euid is None or base_uid == euid:
        return set()
    wal = etats.get("-wal")
    shm = etats.get("-shm")
    if wal is not None:
        uid_wal, taille_wal = wal
        if uid_wal != euid or taille_wal != 0:
            # Ne jamais effacer des pages ecrites par un autre processus.
            return set()
        retires = {"-wal"}
        if shm is not None and shm[0] == euid:
            retires.add("-shm")
        return retires
    if shm is not None and shm[0] == euid:
        return {"-shm"}
    return set()


def _nettoyer_compagnons_sqlite(base, avant):
    """Retire les `-wal`/`-shm` crees par la lecture et repare un blocage."""
    base = Path(base)
    try:
        uid = os.geteuid()
    except AttributeError:
        uid = None
    wal = Path(str(base) + "-wal")
    cree_wal = not avant.get("-wal") and wal.exists()
    try:
        wal_non_vide = cree_wal and wal.stat().st_size > 0
    except OSError:
        wal_non_vide = True
    for suffixe in ("-wal", "-shm", "-journal"):
        if avant.get(suffixe):
            continue
        chemin = Path(str(base) + suffixe)
        if not chemin.exists():
            continue
        if suffixe in ("-wal", "-shm") and wal_non_vide:
            continue
        if uid is not None:
            try:
                if chemin.stat().st_uid != uid:
                    continue
            except OSError:
                continue
        try:
            chemin.unlink(missing_ok=True)
        except OSError:
            pass
    if uid is None:
        return
    try:
        base_uid = base.stat().st_uid
    except OSError:
        return
    etats = {}
    for suffixe in ("-wal", "-shm"):
        try:
            info = Path(str(base) + suffixe).stat()
        except OSError:
            continue
        etats[suffixe] = (info.st_uid, info.st_size)
    for suffixe in _sidecars_operateur_bloquants(base_uid, uid, etats):
        try:
            Path(str(base) + suffixe).unlink(missing_ok=True)
        except OSError:
            pass


def empreinte_base(chemin, app):
    """Details d'une base SQLite : schema, integrite, tables et colonnes."""
    chemin_posix = Path(chemin).as_posix()
    avant = {
        suffixe: Path(str(chemin_posix) + suffixe).exists()
        for suffixe in ("-wal", "-shm", "-journal")
    }
    conn = sqlite3.connect(f"file:{chemin_posix}?mode=ro", uri=True)
    try:
        if app == "fabinventory":
            try:
                ligne = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
                schema = int(ligne[0]) if ligne and ligne[0] is not None else 0
            except sqlite3.Error:
                schema = 0
        else:
            schema = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
        integrite = [
            str(r[0]) for r in conn.execute("PRAGMA integrity_check").fetchall()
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
                str(r[1]) for r in conn.execute(f'PRAGMA table_info("{table}")')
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
        _nettoyer_compagnons_sqlite(chemin_posix, avant)
    return {
        "fichier": Path(chemin).name,
        "chemin": str(chemin),
        "schema": schema,
        "integrite": "ok"
        if integrite and integrite[0].lower() == "ok"
        else "; ".join(integrite[:3]),
        "tables": tables,
    }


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
                for base in bases_du_dossier(chemin):
                    details = empreinte_base(base, app.lower())
                    entree["bases"].append(details["fichier"])
                    donnees["bases"][f"{app}/{details['fichier']}"] = details
        else:
            fichiers = liste_fichiers(chemin) if entree["existe"] else {}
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
        donnees = relever(args.install_dir, args.env_file, args.source or None)
        Path(args.sortie).write_text(
            json.dumps(donnees, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
            encoding="utf-8",
        )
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
