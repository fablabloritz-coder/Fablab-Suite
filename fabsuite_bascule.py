"""Bascule non destructive entre le stable et la bêta.

Le module prépare et exécute le passage d'une version à l'autre sur le
serveur : sauvegardes des deux versions, arrêt, copie des données vers la
cible (la source n'est jamais modifiée), démarrage de la cible puis
vérifications. Un numéro de schéma plus récent n'est pas un refus : si la
source est plus récente que le code cible, la structure copiée est comparée à
celle que la cible savait lire (tables/colonnes connues, types, colonnes
obligatoires). En cas d'incompatibilité réelle ou d'échec, la cible revient à
ses données d'avant et la source est relancée.

Aucune dépendance hors bibliothèque standard : le fichier est envoyé seul par
le centre de contrôle et lancé avec `python3`.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

APPS = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
NOMS = {
    "fabhome": "FabHome",
    "fabtrack": "Fabtrack",
    "pretgo": "PretGo",
    "fabboard": "FabBoard",
    "fabinventory": "FabInventory",
}
DOSSIERS = {
    "FabHome": "FabHome",
    "Fabtrack": "Fabtrack",
    "PretGo": "PretGo",
    "FabBoard": "FabBoard",
    "FabInventory": "FabInventory",
}
# Application -> (dossier source, motif de la constante de schéma attendue)
SCHEMA_FICHIER = {
    "fabhome": ("FabHome", "FabHome/models.py", r"FABHOME_SCHEMA_VERSION\s*=\s*(\d+)"),
    "fabtrack": ("Fabtrack", "Fabtrack/models.py", r"FABTRACK_SCHEMA_VERSION\s*=\s*(\d+)"),
    "pretgo": ("PretGo", "PretGo/database.py", r"PRETGO_SCHEMA_VERSION\s*=\s*(\d+)"),
    "fabboard": ("FabBoard", "FabBoard/models.py", r"FABBOARD_SCHEMA_VERSION\s*=\s*(\d+)"),
    "fabinventory": ("FabInventory", "FabInventory/FabInventory/app.py", r"(?m)^SCHEMA_VERSION\s*=\s*(\d+)"),
}
# Clé d'environnement du dossier de données, dossier d'app, défaut, base connue.
DONNEES = (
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
VERSION_FICHIER = {
    "fabhome": ("FabHome", "FabHome/routes/__init__.py"),
    "fabtrack": ("Fabtrack", "Fabtrack/routes/__init__.py"),
    "pretgo": ("PretGo", "PretGo/routes/__init__.py"),
    "fabboard": ("FabBoard", "FabBoard/routes/__init__.py"),
    "fabinventory": ("FabInventory", "FabInventory/FabInventory/app.py"),
}
PORTS = {
    "fabhome": ("FABHOME_PORT", 3001),
    "fabtrack": ("FABTRACK_PORT", 5555),
    "pretgo": ("PRETGO_PORT", 5000),
    "fabboard": ("FABBOARD_PORT", 5580),
    "fabinventory": ("FABINVENTORY_PORT", 5590),
}
TABLE_IGNOREES = ("sqlite_", "schema_migrations", "schema_version")


def parse_env(texte):
    valeurs = {}
    for ligne in (texte or "").splitlines():
        brute = ligne.strip()
        if not brute or brute.startswith("#") or "=" not in brute:
            continue
        cle, _, valeur = brute.partition("=")
        cle = cle.strip().removeprefix("export ").strip()
        valeur = valeur.strip()
        if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in ("'", '"'):
            valeur = valeur[1:-1]
        if cle:
            valeurs[cle] = valeur
    return valeurs


def _resoudre(app_dir, valeur, defaut):
    brut = str(valeur or "").strip() or defaut
    if brut.startswith("/"):
        return brut
    return posixpath.normpath(posixpath.join(app_dir, brut))


def dossiers_donnees(dossier, env):
    """Chemins de données de chaque application, lus dans l'environnement."""
    resultat = {}
    for cle, app, defaut, base in DONNEES:
        resultat[cle] = _resoudre(posixpath.join(dossier, app), env.get(cle), defaut)
    return resultat


def ports_de(env):
    ports = {}
    for app, (cle, defaut) in PORTS.items():
        try:
            ports[app] = int(str(env.get(cle) or defaut))
        except (TypeError, ValueError):
            ports[app] = defaut
    return ports


def _affinite_type(type_declare):
    """Affinité SQLite d'un type déclaré (règle officielle SQLite)."""
    t = str(type_declare or "").upper()
    if "INT" in t:
        return "INTEGER"
    if "CHAR" in t or "CLOB" in t or "TEXT" in t:
        return "TEXT"
    if "BLOB" in t or not t:
        return "BLOB"
    if "REAL" in t or "FLOA" in t or "DOUB" in t:
        return "REAL"
    return "NUMERIC"


def structure_base(db_path):
    """Tables et colonnes d'une base : {table: {colonne: infos}}."""
    if not db_path or not os.path.isfile(db_path):
        return {}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            if not str(r[0]).startswith("sqlite_")
        ]
        structure = {}
        for table in tables:
            colonnes = {}
            for ligne in conn.execute(f'PRAGMA table_info("{table}")').fetchall():
                # cid, nom, type, notnull, valeur par défaut, clé primaire
                colonnes[str(ligne[1])] = {
                    "type": str(ligne[2] or ""),
                    "notnull": bool(ligne[3]),
                    "defaut": ligne[4],
                    "pk": bool(ligne[5]),
                }
            structure[table] = colonnes
        return structure
    finally:
        conn.close()


def compatibilite_structure(structure_cible, structure_source):
    """Raisons pour lesquelles l'ancienne version ne peut pas utiliser la base.

    Les tables et colonnes en plus sont acceptées : l'ancienne version les
    ignore. Sont refusés une table ou une colonne connue de la cible qui a
    disparu ou été renommée, un type changé, ou une colonne obligatoire
    ajoutée sans valeur par défaut (l'ancienne version ne sait pas la remplir).
    """
    erreurs = []
    for table, colonnes_cible in (structure_cible or {}).items():
        if table not in (structure_source or {}):
            erreurs.append(f"table « {table} » absente (découpée ou renommée)")
            continue
        colonnes_source = structure_source[table]
        for colonne, infos in colonnes_cible.items():
            if colonne not in colonnes_source:
                erreurs.append(
                    f"colonne « {table}.{colonne} » absente (renommée ou supprimée)"
                )
                continue
            aff_cible = _affinite_type(infos.get("type"))
            aff_source = _affinite_type(colonnes_source[colonne].get("type"))
            if aff_cible != aff_source:
                erreurs.append(
                    f"colonne « {table}.{colonne} » : type changé "
                    f"({infos.get('type') or 'sans type'} → "
                    f"{colonnes_source[colonne].get('type') or 'sans type'})"
                )
            infos_source = colonnes_source[colonne]
            if (
                infos_source.get("notnull")
                and infos_source.get("defaut") is None
                and not infos_source.get("pk")
                and not infos.get("notnull")
            ):
                erreurs.append(
                    f"colonne « {table}.{colonne} » devenue obligatoire "
                    "(NOT NULL sans valeur par défaut)"
                )
        for colonne, infos in colonnes_source.items():
            if colonne in colonnes_cible:
                continue
            if (
                infos.get("notnull")
                and infos.get("defaut") is None
                and not infos.get("pk")
            ):
                erreurs.append(
                    f"colonne « {table}.{colonne} » ajoutée obligatoire "
                    "(NOT NULL sans valeur par défaut)"
                )
    return erreurs


def schema_attendu(dossier_code, app):
    """Version de schéma attendue par le code installé, ou None si illisible."""
    dossier, relatif, motif = SCHEMA_FICHIER[app]
    chemin = os.path.join(dossier_code, relatif)
    try:
        with open(chemin, encoding="utf-8", errors="replace") as handle:
            texte = handle.read()
    except OSError:
        return None
    trouve = re.search(motif, texte)
    return int(trouve.group(1)) if trouve else None


def lire_schema(db_path, app):
    if not db_path or not os.path.isfile(db_path):
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        if app == "fabinventory":
            try:
                ligne = conn.execute(
                    "SELECT MAX(version) FROM schema_version"
                ).fetchone()
                return int(ligne[0]) if ligne and ligne[0] is not None else 0
            except sqlite3.Error:
                return 0
        return int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    finally:
        conn.close()


def integrite(db_path):
    if not db_path or not os.path.isfile(db_path):
        return True, ""
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            lignes = [str(r[0]) for r in conn.execute("PRAGMA integrity_check").fetchall()]
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, str(exc)
    if lignes and lignes[0].lower() == "ok":
        return True, ""
    return False, "; ".join(lignes[:3])


def compteurs_tables(db_path):
    """Nombre de lignes par table métier (les tables techniques sont ignorées)."""
    if not db_path or not os.path.isfile(db_path):
        return {}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        compteurs = {}
        for table in sorted(tables):
            if table.startswith("sqlite_") or table in TABLE_IGNOREES:
                continue
            try:
                n = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            except sqlite3.Error:
                continue
            compteurs[table] = int(n)
        return compteurs
    finally:
        conn.close()


def _bases(dossier_donnees, app):
    """Toutes les bases SQLite d'une application (nom connu + fichiers .db)."""
    if not os.path.isdir(dossier_donnees):
        return []
    trouvees = []
    for nom in sorted(os.listdir(dossier_donnees)):
        bas = os.path.join(dossier_donnees, nom)
        if not os.path.isfile(bas):
            continue
        if nom.endswith((".db", ".sqlite", ".sqlite3")):
            trouvees.append(bas)
    return trouvees


def preflight(config):
    """Contrôles en lecture seule avant toute action. Ne modifie rien."""
    source = config["source"]
    cible = config["cible"]
    env_source = config["env_source"]
    env_cible = config["env_cible"]
    erreurs = []
    apps = {}
    if source == cible:
        return {"ok": False, "errors": ["La source et la cible sont identiques."], "apps": {}}
    dossier_source = config["dossier_source"]
    dossier_cible = config["dossier_cible"]
    for libelle, chemin in (("source", dossier_source), ("cible", dossier_cible)):
        if not os.path.isdir(chemin):
            erreurs.append(f"Dossier {libelle} introuvable : {chemin}")
        elif not os.path.isfile(os.path.join(chemin, "docker-compose.yml")):
            erreurs.append(f"Le dossier {libelle} n'est pas une installation FabLab Suite : {chemin}")
    chemin_source = config.get("env_source_path")
    chemin_cible = config.get("env_cible_path")
    if chemin_source and not os.path.isfile(chemin_source):
        erreurs.append(f"Fichier d'environnement source introuvable : {chemin_source}")
    if chemin_cible and not os.path.isfile(chemin_cible):
        erreurs.append(f"Fichier d'environnement cible introuvable : {chemin_cible}")
    if erreurs:
        return {"ok": False, "errors": erreurs, "apps": {}}

    source_donnees = dossiers_donnees(dossier_source, env_source)
    for cle, app_dossier, _defaut, _base in DONNEES:
        if not _base:
            continue  # icônes et uploads : pas de base à contrôler ici
        app = app_dossier.lower()
        dossier = posixpath.join(dossier_source, app_dossier)
        bases = _bases(source_donnees[cle], app)
        attendu = schema_attendu(dossier_cible, app)
        versions = []
        integrite_ok = True
        detail_integrite = ""
        for base in bases:
            version = lire_schema(base, app)
            versions.append(version)
            ok, detail = integrite(base)
            if not ok:
                integrite_ok = False
                detail_integrite = detail
        schema_source = max([v for v in versions if v is not None], default=None)
        app_info = {
            "source_dir": dossier,
            "schema_source": schema_source,
            "schema_cible": attendu,
            "bases": len(bases),
            "integrite": integrite_ok,
            "integrite_detail": detail_integrite,
        }
        apps[app] = app_info
        if not integrite_ok:
            erreurs.append(f"{NOMS[app]} : base source abîmée ({detail_integrite or 'intégrité en échec'}).")
            continue
        if not bases:
            erreurs.append(
                f"{NOMS[app]} : aucune base de données trouvée dans {source_donnees[cle]}."
            )
        # Un numéro de schéma plus récent n'est pas un refus : la compatibilité
        # réelle (lecture/écriture par la version cible) est contrôlée après la
        # copie et le démarrage, et un rollback automatique protège la cible.
    # Espace disque : il faut de quoi copier les données et garder les sauvegardes.
    if not erreurs:
        besoin = sum(_taille_octets(dossiers_donnees(dossier_source, env_source)[cle])
                     for cle, _app, _d, _b in DONNEES)
        try:
            libre = shutil.disk_usage(dossier_cible).free
            if libre < besoin + 100 * 1024 * 1024:
                erreurs.append(
                    "Espace disque insuffisant sur le serveur pour sauvegarder et copier les données."
                )
        except OSError:
            pass
    return {
        "ok": not erreurs,
        "errors": erreurs,
        "apps": apps,
        "message": "" if not erreurs else erreurs[0],
    }


def _copier_base_sqlite(source, cible):
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    temporaire = cible + ".bascule-tmp"
    if os.path.exists(temporaire):
        os.remove(temporaire)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(temporaire)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.replace(temporaire, cible)


def _copier_element(source, cible):
    nom = os.path.basename(source)
    if nom.endswith(("-wal", "-shm")):
        return False
    if os.path.isdir(source):
        if os.path.isdir(cible):
            shutil.rmtree(cible)
        shutil.copytree(source, cible)
        return True
    if nom.endswith((".db", ".sqlite", ".sqlite3")):
        _copier_base_sqlite(source, cible)
        return True
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    shutil.copy2(source, cible)
    return True


def copier_donnees(config, rollback_dir):
    """Copie source -> cible. Sauvegarde l'ancienne cible avant de l'écraser."""
    source = dossiers_donnees(config["dossier_source"], config["env_source"])
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    copies = []
    for cle, _app, _defaut, _base in DONNEES:
        src = source[cle]
        dst = cible[cle]
        if not os.path.isdir(src):
            continue
        if src == dst:
            raise RuntimeError(f"Chemin de données identique source/cible : {src}")
        if os.path.isdir(dst):
            ancien = os.path.join(rollback_dir, cle)
            if os.path.isdir(ancien):
                shutil.rmtree(ancien)
            os.makedirs(os.path.dirname(ancien), exist_ok=True)
            shutil.copytree(dst, ancien)
        else:
            os.makedirs(rollback_dir, exist_ok=True)
            open(os.path.join(rollback_dir, cle + ".absent"), "w").close()
        os.makedirs(dst, exist_ok=True)
        for nom in sorted(os.listdir(src)):
            _copier_element(os.path.join(src, nom), os.path.join(dst, nom))
        copies.append(dst)
    return copies


def restaurer_cible(config, rollback_dir):
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    for cle, _app, _defaut, _base in DONNEES:
        ancien = os.path.join(rollback_dir, cle)
        dst = cible[cle]
        if os.path.isfile(os.path.join(rollback_dir, cle + ".absent")):
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            continue
        if not os.path.isdir(ancien):
            continue
        if os.path.isdir(dst):
            shutil.rmtree(dst)
        shutil.copytree(ancien, dst)


def _compter_fichiers(dossier):
    if not os.path.isdir(dossier):
        return 0
    total = 0
    for _racine, _dossiers, fichiers in os.walk(dossier):
        total += len([f for f in fichiers if not f.endswith(("-wal", "-shm"))])
    return total


def _taille_octets(dossier):
    if not os.path.isdir(dossier):
        return 0
    total = 0
    for racine, _dossiers, fichiers in os.walk(dossier):
        for nom in fichiers:
            if nom.endswith(("-wal", "-shm")):
                continue
            try:
                total += os.path.getsize(os.path.join(racine, nom))
            except OSError:
                pass
    return total


def reecrire_urls_fabhome(db_path, ports_source, ports_cible):
    if not os.path.isfile(db_path):
        return 0
    conn = sqlite3.connect(db_path)
    modifies = 0
    try:
        try:
            lignes = conn.execute("SELECT id, url FROM suite_apps").fetchall()
        except sqlite3.Error:
            return 0
        for identifiant, url in lignes:
            neuf = url or ""
            for app in APPS:
                if app in ports_source and app in ports_cible:
                    neuf = neuf.replace(f":{ports_source[app]}", f":{ports_cible[app]}")
            if neuf != (url or ""):
                conn.execute("UPDATE suite_apps SET url=? WHERE id=?", (neuf, identifiant))
                modifies += 1
        conn.commit()
    finally:
        conn.close()
    return modifies


def _version_apps(dossier_code, app):
    _dossier, relatif = VERSION_FICHIER[app]
    chemin = os.path.join(dossier_code, relatif)
    try:
        with open(chemin, encoding="utf-8", errors="replace") as handle:
            texte = handle.read()
    except OSError:
        return ""
    trouve = re.search(r"APP_VERSION\s*=\s*['\"]([^'\"]+)['\"]", texte)
    return trouve.group(1) if trouve else ""


def verifier_apps(dossier_code, env, attente_sec=90):
    ports = ports_de(env)
    restants = {app: p for app, p in ports.items()}
    fin = time.time() + attente_sec
    reponses = {}
    while time.time() < fin and restants:
        for app, port in list(restants.items()):
            url = f"http://127.0.0.1:{port}/api/fabsuite/manifest"
            try:
                with urllib.request.urlopen(url, timeout=3) as reponse:
                    if reponse.status != 200:
                        continue
                    manifeste = json.loads(reponse.read().decode("utf-8", errors="replace"))
                    version = str(manifeste.get("version") or "")
                    attendue = _version_apps(dossier_code, app)
                    if attendue and version and version != attendue:
                        reponses[app] = {
                            "ok": False,
                            "error": f"version servie {version} au lieu de {attendue}",
                        }
                        restants.pop(app, None)
                        continue
                    reponses[app] = {"ok": True, "version": version}
                    restants.pop(app, None)
            except Exception:
                continue
        if restants:
            time.sleep(2)
    for app in restants:
        reponses[app] = {"ok": False, "error": "application injoignable"}
    return reponses


def _runner_par_defaut(commande, timeout=900):
    proc = subprocess.run(
        commande, capture_output=True, text=True, timeout=timeout
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _commande_backup(source, scripts_dir, source_script_beta=False):
    if source_script_beta:
        return ["bash", os.path.join(scripts_dir, "fabsuite_beta.sh"), "backup"]
    return ["bash", os.path.join(scripts_dir, "fabsuite-ubuntu.sh"), "backup"]


def basculer(config, runner=None, verifieur=None):
    """Exécute la bascule complète. Retourne un dict JSON-able."""
    runner = runner or _runner_par_defaut
    if verifieur is not None:
        config = dict(config, verifieur=verifieur)
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    source = config["source"]
    cible = config["cible"]
    source_beta = source == "beta"
    cible_beta = cible == "beta"
    scripts_dir = config["scripts_dir"]
    rollback_dir = config.get("rollback_dir") or os.path.join(
        config.get("racine_etat") or scripts_dir, "bascule-rollback", horodatage
    )
    os.makedirs(rollback_dir, exist_ok=True)
    journal = []

    def log(texte):
        journal.append(texte)

    etat_pre = preflight(config)
    if not etat_pre["ok"]:
        return {
            "ok": False,
            "etape": "preflight",
            "errors": etat_pre["errors"],
            "message": etat_pre.get("message", ""),
            "journal": journal,
        }

    # 1. Sauvegardes automatiques des deux côtés avant toute écriture.
    for nom, beta_cote in ((source, source_beta), (cible, cible_beta)):
        commande = _commande_backup(nom, scripts_dir, source_script_beta=beta_cote)
        code, sortie = runner(commande)
        log(f"backup {nom}: code {code}")
        if code != 0:
            return {
                "ok": False,
                "etape": "sauvegarde",
                "message": f"La sauvegarde {NOM_CHANNEL[nom]} a échoué ; rien n'a été modifié.",
                "detail": "\n".join((sortie or "").splitlines()[-3:]),
                "journal": journal,
            }

    def arreter(nom, beta_cote):
        if beta_cote:
            cmd = ["bash", os.path.join(scripts_dir, "fabsuite_beta.sh"), "stop"]
        else:
            cmd = ["bash", os.path.join(scripts_dir, "fabsuite-ubuntu.sh"), "stop"]
        return runner(cmd)

    def demarrer(nom, beta_cote):
        if beta_cote:
            cmd = ["bash", os.path.join(scripts_dir, "fabsuite_beta.sh"), "start"]
        else:
            cmd = ["bash", os.path.join(scripts_dir, "fabsuite-ubuntu.sh"), "start"]
        return runner(cmd)

    # 2. Arrêt de la source.
    code, sortie = arreter(source, source_beta)
    log(f"arret {source}: code {code}")
    if code != 0:
        return {
            "ok": False,
            "etape": "arret_source",
            "message": f"L'arrêt de {NOM_CHANNEL[source]} a échoué ; la cible n'a pas été modifiée.",
            "detail": "\n".join((sortie or "").splitlines()[-3:]),
            "journal": journal,
        }

    # 2 bis. Arrêt de la cible si elle tournait déjà : ses bases ne doivent
    # jamais être écrasées pendant que ses conteneurs tournent.
    code_cible, sortie_cible = arreter(cible, cible_beta)
    log(f"arret {cible}: code {code_cible}")
    if code_cible != 0:
        relancer_source_simple = demarrer(source, source_beta)
        log(f"retour source: code {relancer_source_simple[0]}")
        return {
            "ok": False,
            "etape": "arret_cible",
            "message": (
                f"L'arrêt de {NOM_CHANNEL[cible]} avant copie a échoué ; "
                "aucune donnée n'a été copiée et la version de départ a été relancée."
            ),
            "detail": "\n".join((sortie_cible or "").splitlines()[-3:]),
            "journal": journal,
        }

    def relancer_source():
        try:
            code_retour, _ = demarrer(source, source_beta)
            log(f"retour source: code {code_retour}")
        except Exception as exc:  # pragma: no cover - filet
            log(f"retour source impossible: {exc}")

    # 3. Compteurs de la source avant copie.
    donnees_source = dossiers_donnees(config["dossier_source"], config["env_source"])
    compteurs_avant = {}
    fichiers_avant = {}
    for cle, app_dossier, _defaut, _base in DONNEES:
        app = app_dossier.lower()
        if not _base:
            fichiers_avant[cle] = _compter_fichiers(donnees_source[cle])
        for base in _bases(donnees_source[cle], app):
            compteurs_avant[(app, os.path.basename(base))] = compteurs_tables(base)

    try:
        copier_donnees(config, rollback_dir)
        log("copie des donnees terminee")
    except Exception as exc:
        restaurer_cible(config, rollback_dir)
        relancer_source()
        return {
            "ok": False,
            "etape": "copie",
            "message": "La copie des données a échoué ; les données de la cible ont été restaurées et la version de départ relancée.",
            "detail": str(exc)[:300],
            "journal": journal,
        }

    # Réécriture des tuiles FabHome vers les ports de la cible.
    donnees_cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    ports_source = ports_de(config["env_source"])
    ports_cible = ports_de(config["env_cible"])
    base_fabhome = os.path.join(donnees_cible["FABHOME_DATA_PATH"], "fabhome.db")
    try:
        reecrire_urls_fabhome(base_fabhome, ports_source, ports_cible)
    except Exception as exc:
        log(f"urls FabHome non ajustees: {exc}")

    # 4. Démarrage de la cible.
    code, sortie = demarrer(cible, cible_beta)
    log(f"demarrage {cible}: code {code}")
    if code != 0:
        restaurer_cible(config, rollback_dir)
        try:
            arreter(cible, cible_beta)
            log(f"rollback: arret {cible}")
        except Exception:
            pass
        relancer_source()
        return {
            "ok": False,
            "etape": "demarrage_cible",
            "message": f"{NOM_CHANNEL[cible]} n'a pas démarré ; ses données d'avant ont été restaurées et {NOM_CHANNEL[source]} a été relancée.",
            "detail": "\n".join((sortie or "").splitlines()[-3:]),
            "journal": journal,
        }

    # 5. Vérifications après démarrage. Les applications attendues d'abord :
    # leurs migrations doivent avoir fini avant de lire les schémas.
    verifieur = config.get("verifieur") or verifier_apps
    try:
        reponses = verifieur(config["dossier_cible"], config["env_cible"])
    except Exception as exc:
        reponses = {app: {"ok": False, "error": str(exc)} for app in APPS}
    erreurs = []
    for app, reponse in (reponses or {}).items():
        if not reponse.get("ok"):
            erreurs.append(f"{NOMS.get(app, app)} : {reponse.get('error', 'vérification en échec')}")
    for app in APPS:
        icone_ok = etat_pre["apps"].get(app, {}).get("integrite", True)
        if not icone_ok:
            erreurs.append(f"{NOMS[app]} : base source abîmée")
    # Fichiers uploads/icônes conservés.
    for cle, nombre in fichiers_avant.items():
        apres_fichiers = _compter_fichiers(donnees_cible[cle])
        if apres_fichiers != nombre:
            erreurs.append(
                f"{cle} : {apres_fichiers} fichier(s) copié(s) au lieu de {nombre}"
            )
    # Schéma accepté et compteurs conservés.
    for cle, app_dossier, _defaut, _base in DONNEES:
        if not _base:
            continue
        app = app_dossier.lower()
        for base in _bases(donnees_cible[cle], app):
            ok, detail = integrite(base)
            if not ok:
                erreurs.append(f"{NOMS[app]} : intégrité en échec après copie ({detail})")
            # Contrôle structurel systématique dès qu'une base cible d'avant
            # existe : la structure que la cible savait lire/écrire est la
            # référence, quel que soit le numéro de schéma. Les migrations de
            # la cible ont déjà tourné (les apps ont répondu) ; les ajouts
            # sont acceptés, une disparition/transformation cassante est
            # refusée et déclenche le rollback.
            ancienne = os.path.join(rollback_dir, cle, os.path.basename(base))
            if os.path.isfile(ancienne):
                raisons = compatibilite_structure(
                    structure_base(ancienne), structure_base(base)
                )
                for raison in raisons:
                    erreurs.append(
                        f"{NOMS[app]} : la version cible ne peut pas utiliser "
                        f"la base ({raison})"
                    )
            avant = compteurs_avant.get((app, os.path.basename(base)))
            if avant is not None:
                apres = compteurs_tables(base)
                for table, nombre in avant.items():
                    if table not in apres:
                        erreurs.append(
                            f"{NOMS[app]} : la table {table} a disparu après la bascule"
                        )
                    elif apres[table] != nombre:
                        erreurs.append(
                            f"{NOMS[app]} : la table {table} a {apres[table]} lignes au lieu de {nombre}"
                        )
    if erreurs:
        # Retour arrière : arrêt de la cible, restauration de ses données, source relancée.
        try:
            arreter(cible, cible_beta)
            log(f"rollback: arret {cible}")
        except Exception as exc:
            log(f"rollback: arret cible impossible {exc}")
        restaurer_cible(config, rollback_dir)
        relancer_source()
        raison = erreurs[0]
        return {
            "ok": False,
            "etape": "verification",
            "errors": erreurs,
            "message": (
                f"La bascule a été annulée : {raison}. "
                f"{NOM_CHANNEL[cible]} a été arrêtée, ses données d'avant restaurées, "
                f"et {NOM_CHANNEL[source]} a été relancée. Aucune donnée n'est perdue."
            ),
            "rollback_dir": rollback_dir,
            "journal": journal,
        }

    marqueur = config.get("marqueur")
    if marqueur:
        try:
            os.makedirs(os.path.dirname(marqueur), exist_ok=True)
            with open(marqueur, "w", encoding="utf-8") as handle:
                handle.write(cible + "\n")
        except OSError as exc:
            log(f"marqueur non ecrit: {exc}")

    return {
        "ok": True,
        "etape": "termine",
        "canal": cible,
        "message": (
            f"{NOM_CHANNEL[cible]} est maintenant la version active. "
            f"Les données de {NOM_CHANNEL[source]} sont conservées intactes pour le retour."
        ),
        "backups": "sauvegardes automatiques des deux versions avant bascule",
        "rollback_dir": rollback_dir,
        "journal": journal,
    }


NOM_CHANNEL = {"stable": "la stable", "beta": "la bêta"}


def _sortie(resultat):
    print("[bascule] JSON: " + json.dumps(resultat, ensure_ascii=False))
    return 0 if resultat.get("ok") else 1


def main(argv=None):
    parseur = argparse.ArgumentParser(description="Bascule stable <-> bêta FabLab Suite")
    parseur.add_argument("action", choices=["preflight", "basculer"])
    parseur.add_argument("--source", required=True, choices=["stable", "beta"])
    parseur.add_argument("--cible", required=True, choices=["stable", "beta"])
    parseur.add_argument("--dossier-source", required=True)
    parseur.add_argument("--dossier-cible", required=True)
    parseur.add_argument("--env-source", required=True)
    parseur.add_argument("--env-cible", required=True)
    parseur.add_argument("--scripts-dir", required=True)
    parseur.add_argument("--marqueur", default="")
    parseur.add_argument("--racine-etat", default="")
    parseur.add_argument("--sans-http", action="store_true")
    args = parseur.parse_args(argv)

    def lire(chemin):
        try:
            with open(chemin, encoding="utf-8", errors="replace") as handle:
                return parse_env(handle.read())
        except OSError:
            return {}

    config = {
        "source": args.source,
        "cible": args.cible,
        "dossier_source": args.dossier_source,
        "dossier_cible": args.dossier_cible,
        "env_source": lire(args.env_source),
        "env_cible": lire(args.env_cible),
        "env_source_path": args.env_source,
        "env_cible_path": args.env_cible,
        "scripts_dir": args.scripts_dir,
        "marqueur": args.marqueur,
        "racine_etat": args.racine_etat,
    }
    if args.action == "preflight":
        etat = preflight(config)
        etat["message"] = " ".join(etat.get("errors") or [])[:400]
        return _sortie(etat)
    if args.sans_http:
        config["verifieur"] = lambda _dossier, _env: {
            app: {"ok": True, "version": ""} for app in APPS
        }
    return _sortie(basculer(config))


if __name__ == "__main__":
    raise SystemExit(main())
