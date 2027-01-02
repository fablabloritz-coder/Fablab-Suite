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
import importlib.util
import json
import os

try:
    import grp
    import pwd
except ImportError:  # pragma: no cover - hors Linux
    grp = None
    pwd = None
import posixpath
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime

import fabsuite_fiche as fiche_mod
import fabsuite_modes as modes

APPS = modes.APP_IDS
NOMS = dict(modes.APP_LABELS)
DOSSIERS = {
    label: modes.APP_DOSSIERS[app_id]
    for app_id, label in modes.APP_LABELS.items()
}
# Application -> (dossier source, motif de la constante de schéma attendue)
SCHEMA_FICHIER = dict(modes.APP_SCHEMA_FILES)
# Clé d'environnement du dossier de données, dossier d'app, défaut, base connue.
DONNEES = modes.APP_DONNEES
VERSION_FICHIER = {
    app_id: (modes.APP_DOSSIERS[app_id], chemin)
    for app_id, chemin in modes.APP_VERSION_FILES.items()
}
PORTS = dict(modes.PORTS_PAR_APP)
TABLE_IGNOREES = ("sqlite_", "schema_migrations", "schema_version", "app_meta")
# Tables de cache : recalculées ou vidées au démarrage de l'application.
# Elles restent fusionnées, mais leur nombre n'est pas bloquant à la fin.
TABLES_VOLATILES = ("sources_cache",)
ETAT_BASCULE_NOM = "bascule-etat.json"
VERROU_BASCULE_NOM = "bascule.lock"
# Regle de droits attendue sur les dossiers de donnees du serveur.
PROPRIETAIRE_DONNEES_ATTENDU = ("dhcpcd", "lxd")
MODE_DOSSIER_DONNEES_ATTENDU = 0o755
MODE_FICHIER_DONNEES_ATTENDU = 0o600
MARGE_DISQUE_BASCULE = 100 * 1024 * 1024
SECRETS_REQUIS = (
    "FLASK_SECRET_KEY",
    "FABSUITE_SESSION_SECRET",
    "ADMIN_PASSWORD",
    "KEYCLOAK_ADMIN_PASSWORD",
    "KEYCLOAK_DB_PASSWORD",
)
VALEURS_SECRET_PAR_DEFAUT = frozenset(
    {
        "1234",
        "admin",
        "changeme",
        "change-me",
        "change_me",
        "exemple",
        "example",
        "fablab",
        "fabsuite",
        "keycloak",
        "motdepasse",
        "password",
        "secret",
        "test",
    }
)


def _racine_etat_bascule(config):
    """Dossier de travail de la bascule : etat, verrou et sauvegardes."""
    return str(
        config.get("racine_etat") or config.get("scripts_dir") or "."
    ).strip() or "."


def _dossier_travail_bascule(config, prefixe="fabsuite-bascule-"):
    """Cree un dossier temporaire dans le dossier de travail, jamais dans /tmp.

    Docker snap ne voit pas `/tmp` de l'hote : un montage sous `/tmp` apparait
    vide dans le conteneur. Tous les dossiers temporaires de la bascule sont
    donc crees sous `racine_etat` (ou `scripts_dir`), deja visible du demon.
    """
    parent = os.path.abspath(_racine_etat_bascule(config or {}))
    try:
        os.makedirs(parent, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"dossier de travail de la bascule inaccessible : {parent} ({exc})"
        ) from None
    return tempfile.mkdtemp(prefix=prefixe, dir=parent)


def _etat_bascule_chemin(config):
    return os.path.join(_racine_etat_bascule(config), ETAT_BASCULE_NOM)


def _ecrire_etat_bascule(chemin, etat):
    """Ecrit l'etat de facon atomique (fichier 0600, remplacement complet)."""
    dossier = os.path.dirname(chemin) or "."
    os.makedirs(dossier, exist_ok=True)
    temporaire = chemin + ".tmp"
    with open(temporaire, "w", encoding="utf-8") as handle:
        json.dump(etat, handle, ensure_ascii=False, sort_keys=True)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass
    try:
        os.chmod(temporaire, 0o600)
    except OSError:
        pass
    os.replace(temporaire, chemin)


def _lire_etat_bascule(chemin):
    try:
        with open(chemin, encoding="utf-8") as handle:
            etat = json.load(handle)
    except (OSError, ValueError):
        return None
    return etat if isinstance(etat, dict) else None


def _supprimer_etat_bascule(chemin):
    for chemin_a_retirer in (chemin, chemin + ".tmp"):
        try:
            os.remove(chemin_a_retirer)
        except OSError:
            pass


def _prendre_verrou_bascule(racine):
    """Verrou exclusif non bloquant, libere automatiquement a la fin du processus."""
    try:
        import fcntl
    except ImportError:  # pragma: no cover - serveur Ubuntu uniquement
        return None, False
    try:
        os.makedirs(racine, exist_ok=True)
        handle = open(os.path.join(racine, VERROU_BASCULE_NOM), "a+")
    except OSError:
        return None, False
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None, True
    try:
        handle.seek(0)
        handle.truncate()
        handle.write(f"{os.getpid()}\n")
        handle.flush()
    except OSError:
        pass
    return handle, False


def _relacher_verrou_bascule(handle):
    if handle is None:
        return
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except (ImportError, OSError):
        pass
    try:
        handle.close()
    except OSError:
        pass


def _resultat_verrou_occupe():
    return {
        "ok": False,
        "etape": "verrou",
        "message": (
            "Une bascule est déjà en cours sur le serveur. "
            "Attends sa fin avant de relancer : rien n'a été modifié."
        ),
        "journal": [],
    }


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
    return modes.ports_apps(env)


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


def _etat_compagnons_sqlite(base):
    """Presence des compagnons SQLite avant une ouverture."""
    base = os.fspath(base)
    return {
        suffixe: os.path.exists(base + suffixe)
        for suffixe in ("-wal", "-shm", "-journal")
    }


def _sidecars_operateur_bloquants(base_uid, euid, etats):
    """Suffixes a retirer quand l'operateur bloque une base du conteneur.

    `etats` associe `-wal`/`-shm` a `(uid, taille)` ou `None` s'ils manquent.
    Un `-wal` vide et son `-shm` possedes par l'operateur, alors que la base
    appartient a un autre utilisateur (`app` du conteneur), empechent
    l'application d'ecrire : SQLite repond `attempt to write a readonly
    database`. Ces fichiers sont retires pour reparer l'etat.
    """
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


def _nettoyer_compagnons_crees(base, avant):
    """Retire les sidecars crees par notre lecture, sans toucher a l'existant.

    Une ouverture `mode=ro` d'une base en mode WAL cree un `-wal` vide et un
    `-shm` (32768 octets) dans le dossier de la base, avec l'uid de
    l'operateur (ex. 1000:1000). Quand la base appartient a l'utilisateur
    `app` du conteneur (100:101), l'application ne peut plus ecrire ces
    fichiers : SQLite repond alors `attempt to write a readonly database`.
    On retire aussi un `-wal` vide et un `-shm` deja laisses par l'operateur
    sur une base qui ne lui appartient pas, pour reparer l'etat.
    """
    base = os.fspath(base)
    wal = base + "-wal"
    cree_wal = not avant.get("-wal") and os.path.exists(wal)
    try:
        wal_non_vide = cree_wal and os.path.getsize(wal) > 0
    except OSError:
        wal_non_vide = True
    try:
        uid = os.geteuid()
    except AttributeError:
        uid = None
    for suffixe in ("-wal", "-shm", "-journal"):
        if avant.get(suffixe):
            continue
        chemin = base + suffixe
        if not os.path.exists(chemin):
            continue
        if suffixe in ("-wal", "-shm") and wal_non_vide:
            continue
        if uid is not None:
            try:
                if os.stat(chemin).st_uid != uid:
                    continue
            except OSError:
                continue
        try:
            os.remove(chemin)
        except OSError:
            pass
    if uid is None:
        return
    try:
        base_uid = os.stat(base).st_uid
    except OSError:
        return
    etats = {}
    for suffixe in ("-wal", "-shm"):
        try:
            info = os.stat(base + suffixe)
        except OSError:
            continue
        etats[suffixe] = (info.st_uid, info.st_size)
    for suffixe in _sidecars_operateur_bloquants(base_uid, uid, etats):
        try:
            os.remove(base + suffixe)
        except OSError:
            pass


def _copier_fichiers_lecture_hote(db_path, copie):
    """Copie directe par l'operateur de la base et de ses compagnons."""
    shutil.copyfile(db_path, copie)
    for suffixe in ("-wal", "-journal"):
        compagnon = db_path + suffixe
        if os.path.isfile(compagnon):
            shutil.copyfile(compagnon, copie + suffixe)


def _executeur_lecture(config, app):
    """Executeur conteneur pour relire une base illisible par l'operateur."""
    if config is not None:
        if "executeur_lecture" in config:
            return config["executeur_lecture"]
        if "executeur_copie" in config:
            return config["executeur_copie"]
        cache = config.get("_executeurs_lecture")
        if isinstance(cache, dict) and app in cache:
            return cache[app]
        executeur = _executeur_docker(config, app=app)
        if isinstance(cache, dict):
            cache[app] = executeur
        return executeur
    return _executeur_docker({}, app=app)


def _dossier_temporaire_lecture(config):
    """Dossier temporaire de lecture, sous un chemin visible du demon Docker.

    Sur un demon Docker snap, `/tmp` n'est pas forcement partage avec
    l'hote. Le dossier de travail de la bascule (`racine_etat`) est deja
    monte par les copies par conteneur : on cree la copie de lecture a cote.
    """
    return _dossier_travail_bascule(config, "fabsuite-bascule-lecture-")


def _copier_base_par_conteneur(db_path, dossier_tmp, config, app):
    """Copie base et compagnons via un conteneur root, dans un dossier temporaire.

    Le dossier de donnees est monte en lecture seule : aucun `-wal`, `-shm`
    ou `-journal` n'y est cree et aucun proprietaire n'est modifie sur
    l'hote. Le script du conteneur rend les fichiers copies a l'operateur
    (proprietaire du dossier temporaire).
    """
    db_path = os.path.abspath(os.fspath(db_path))
    nom = os.path.basename(db_path)
    executeur = _executeur_lecture(config, app)
    if executeur is None:
        raise RuntimeError(
            "base illisible par l'operateur et copie par conteneur "
            "indisponible (Docker ou image de la suite absente)"
        )
    plan = {
        "actions": [
            {
                "op": "copier_lecture",
                "src": f"/bascule/src/{nom}",
                "dst": f"/bascule/lecture/{nom}",
            }
        ],
        "montages": [
            {
                "hote": os.path.dirname(db_path),
                "conteneur": "/bascule/src",
                "mode": "ro",
            },
            {
                "hote": dossier_tmp,
                "conteneur": "/bascule/lecture",
                "mode": "rw",
            },
        ],
    }
    executeur(plan)
    if not os.path.isfile(os.path.join(dossier_tmp, nom)):
        raise RuntimeError(
            f"copie par conteneur terminee sans base lisible ({nom})"
        )


def _executeur_ecriture(config, app=None):
    """Executeur conteneur pour ecrire dans une base possedee par l'app."""
    if config is not None and "executeur_copie" in config:
        return config["executeur_copie"]
    return _executeur_docker(config or {}, app=app or "fabhome")


def _executer_sql_direct(db_path, requetes):
    conn = sqlite3.connect(db_path)
    try:
        for sql, params in requetes:
            conn.execute(sql, params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ecriture_refusee(exc):
    """Vrai quand SQLite refuse l'ecriture faute de droits."""
    if isinstance(exc, PermissionError):
        return True
    if isinstance(exc, sqlite3.OperationalError):
        message = str(exc).lower()
        return any(
            motif in message
            for motif in ("readonly", "read-only", "unable to open", "permission")
        )
    return False


def _executer_sql_conteneur(db_path, requetes, config, app):
    """Applique des ecritures SQL via un conteneur root monte sur le dossier."""
    db_path = os.path.abspath(os.fspath(db_path))
    nom = os.path.basename(db_path)
    executeur = _executeur_ecriture(config, app)
    if executeur is None:
        raise RuntimeError(
            "base non inscriptible par l'operateur et ecriture par conteneur "
            "indisponible (Docker ou image de la suite absente)"
        )
    plan = {
        "actions": [
            {
                "op": "executer_sql",
                "db": f"/bascule/dst/0/{nom}",
                "requetes": requetes,
            }
        ],
        "montages": [
            {
                "hote": os.path.dirname(db_path),
                "conteneur": "/bascule/dst/0",
                "mode": "rw",
            }
        ],
    }
    executeur(plan)


def ecrire_base_sqlite(db_path, requetes, config=None, app=None):
    """Applique des ecritures SQL a une base, quel que soit son proprietaire.

    Les bases copiees appartiennent a l'utilisateur `app` des conteneurs
    (0600) : l'operateur ne peut pas y ecrire et SQLite repond `attempt to
    write a readonly database`. On essaie d'abord en direct, puis on passe par
    le meme conteneur root que la copie, qui rend le fichier a son
    proprietaire de montage.
    """
    if not requetes:
        return 0
    try:
        _executer_sql_direct(db_path, requetes)
        return len(requetes)
    except Exception as exc:
        if not _ecriture_refusee(exc):
            raise
    _executer_sql_conteneur(db_path, requetes, config, app)
    return len(requetes)


def _lire_base_sqlite(db_path, operation, config=None, app=None):
    """Lit une base via une copie temporaire, sans ecrire dans ses donnees.

    Ouvrir directement une base WAL avec `mode=ro` demande a SQLite de creer
    ou d'ouvrir le `-shm` a cote de la base : si le dossier ou le fichier
    n'est pas inscriptible par l'operateur (base creee par un conteneur,
    autre utilisateur), l'ouverture echoue avec `unable to open database
    file`. On copie donc la base et ses compagnons WAL/journal dans un
    dossier temporaire possede par l'operateur, puis on lit la copie. Le
    dossier de donnees n'est jamais ouvert en ecriture et aucun `-wal`,
    `-shm` ou `-journal` n'y est cree.

    Si la copie directe echoue (base 0600 d'un conteneur, autre uid), la
    base et ses compagnons sont copies par un conteneur Docker en root,
    dans le meme dossier temporaire, avant la lecture.
    """
    db_path = os.fspath(db_path)
    dossier_tmp = _dossier_temporaire_lecture(config)
    copie = os.path.join(dossier_tmp, os.path.basename(db_path))
    conn = None
    try:
        try:
            _copier_fichiers_lecture_hote(db_path, copie)
        except PermissionError:
            for suffixe in ("", "-wal", "-journal"):
                restant = copie + suffixe
                if os.path.isfile(restant):
                    try:
                        os.remove(restant)
                    except OSError:
                        pass
            _copier_base_par_conteneur(db_path, dossier_tmp, config, app)
        # La copie est jetable et dans un dossier inscriptible : SQLite peut
        # y creer son `-shm` et rejouer le WAL pour lire l'etat a jour.
        conn = sqlite3.connect(copie)
        return operation(conn)
    finally:
        if conn is not None:
            conn.close()
        shutil.rmtree(dossier_tmp, ignore_errors=True)


def structure_base(db_path, config=None, app=None):
    """Tables et colonnes d'une base : {table: {colonne: infos}}."""
    if not db_path or not os.path.isfile(db_path):
        return {}

    def _lire(conn):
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

    return _lire_base_sqlite(db_path, _lire, config=config, app=app)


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


def lire_schema(db_path, app, config=None):
    if not db_path or not os.path.isfile(db_path):
        return None

    def _lire(conn):
        if app == "fabinventory":
            try:
                ligne = conn.execute(
                    "SELECT MAX(version) FROM schema_version"
                ).fetchone()
                return int(ligne[0]) if ligne and ligne[0] is not None else 0
            except sqlite3.Error:
                return 0
        return int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)

    return _lire_base_sqlite(db_path, _lire, config=config, app=app)


def integrite(db_path, config=None, app=None):
    if not db_path or not os.path.isfile(db_path):
        return True, ""

    def _lire(conn):
        return [
            str(r[0])
            for r in conn.execute("PRAGMA integrity_check").fetchall()
        ]

    try:
        lignes = _lire_base_sqlite(db_path, _lire, config=config, app=app)
    except sqlite3.Error as exc:
        return False, str(exc)
    if lignes and lignes[0].lower() == "ok":
        return True, ""
    return False, "; ".join(lignes[:3])


def compteurs_tables(db_path, config=None, app=None):
    """Nombre de lignes par table métier (les tables techniques sont ignorées)."""
    if not db_path or not os.path.isfile(db_path):
        return {}

    def _lire(conn):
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

    return _lire_base_sqlite(db_path, _lire, config=config, app=app)


# Correspondance unique table -> libellé simple, endroit dans l'application
# et nom de l'application. Clé (app, table), ou (None, table) pour un usage
# commun. Fallback lisible pour une table inconnue.
TABLE_LIBELLES = {
    ("fabhome", "annuaire_humains"): (
        "humain",
        "humains",
        "annuaire",
        "Annuaire",
    ),
    ("fabhome", "annuaire_types"): (
        "type d'humain",
        "types d'humains",
        "annuaire",
        "Annuaire",
    ),
    ("fabhome", "annuaire_profils_autorisations"): (
        "profil d'autorisation",
        "profils d'autorisation",
        "annuaire",
        "Annuaire",
    ),
    ("fabhome", "annuaire_profils_droits"): (
        "droit de profil",
        "droits de profil",
        "annuaire",
        "Annuaire",
    ),
    ("fabhome", "annuaire_annees"): (
        "année scolaire",
        "années scolaires",
        "annuaire",
        "Annuaire",
    ),
    ("fabhome", "pages"): ("page", "pages", "pages", "FabHome"),
    ("fabhome", "services"): ("service", "services", "services", "FabHome"),
    ("fabhome", "links"): ("lien", "liens", "accueil", "FabHome"),
    ("fabhome", "shortcuts"): (
        "raccourci",
        "raccourcis",
        "accueil",
        "FabHome",
    ),
    ("fabhome", "suite_apps"): (
        "application du tableau de bord",
        "applications du tableau de bord",
        "tableau de bord",
        "FabHome",
    ),
    ("fabhome", "settings"): (
        "réglage",
        "réglages",
        "réglages",
        "FabHome",
    ),
    ("fabboard", "parametres"): (
        "paramètre",
        "paramètres",
        "tableau de bord",
        "FabBoard",
    ),
    ("fabboard", "widgets_disponibles"): (
        "widget",
        "widgets",
        "tableau de bord",
        "FabBoard",
    ),
    ("fabboard", "slides"): (
        "diapositive",
        "diapositives",
        "tableau de bord",
        "FabBoard",
    ),
    ("fabboard", "slide_widgets"): (
        "widget de diapositive",
        "widgets de diapositive",
        "tableau de bord",
        "FabBoard",
    ),
    ("fabboard", "sources"): (
        "source de données",
        "sources de données",
        "tableau de bord",
        "FabBoard",
    ),
    ("fabtrack", "machines"): (
        "machine",
        "machines",
        "parc machines",
        "Fabtrack",
    ),
    ("fabtrack", "consommations"): (
        "consommation",
        "consommations",
        "suivi des consommations",
        "Fabtrack",
    ),
    ("fabtrack", "missions"): (
        "mission",
        "missions",
        "missions",
        "Fabtrack",
    ),
    ("fabtrack", "stock_articles"): (
        "article en stock",
        "articles en stock",
        "stock",
        "Fabtrack",
    ),
    ("fabtrack", "preparateurs"): (
        "préparateur",
        "préparateurs",
        "préparateurs",
        "Fabtrack",
    ),
    ("fabtrack", "materiaux"): (
        "matériau",
        "matériaux",
        "matériaux",
        "Fabtrack",
    ),
    ("pretgo", "personnes"): (
        "personne",
        "personnes",
        "annuaire",
        "PretGo",
    ),
    ("pretgo", "prets"): ("prêt", "prêts", "prêts", "PretGo"),
    ("pretgo", "pret_materiels"): (
        "prêt de matériel",
        "prêts de matériel",
        "prêts",
        "PretGo",
    ),
    ("pretgo", "reservations"): (
        "réservation",
        "réservations",
        "réservations",
        "PretGo",
    ),
    ("pretgo", "inventaire"): (
        "matériel d'inventaire",
        "matériels d'inventaire",
        "inventaire",
        "PretGo",
    ),
    ("pretgo", "parametres"): (
        "paramètre",
        "paramètres",
        "réglages",
        "PretGo",
    ),
    ("pretgo", "lieux"): ("lieu", "lieux", "lieux", "PretGo"),
    ("fabinventory", "logiciels"): (
        "fiche de logiciel",
        "fiches de logiciels",
        "inventaire",
        "FabInventory",
    ),
    ("fabinventory", "masters"): (
        "master",
        "masters",
        "inventaire",
        "FabInventory",
    ),
    ("fabinventory", "logiciel_versions"): (
        "version de logiciel",
        "versions de logiciels",
        "inventaire",
        "FabInventory",
    ),
    ("fabinventory", "logiciel_plugins"): (
        "plugin de logiciel",
        "plugins de logiciels",
        "inventaire",
        "FabInventory",
    ),
    ("fabinventory", "demandes"): (
        "demande",
        "demandes",
        "demandes",
        "FabInventory",
    ),
    ("fabinventory", "audit_log"): (
        "entrée du journal d'audit",
        "entrées du journal d'audit",
        "journal d'audit",
        "FabInventory",
    ),
    (None, "fiches"): ("fiche", "fiches", "fiches", None),
    (None, "parametres"): (
        "paramètre",
        "paramètres",
        "réglages",
        None,
    ),
    (None, "widgets_disponibles"): (
        "widget",
        "widgets",
        "tableau de bord",
        None,
    ),
}


def _table_technique(table):
    return str(table).startswith("sqlite_") or table in TABLE_IGNOREES


def libelle_table(app, table):
    """Libellé simple, endroit et application d'une table (source unique)."""
    app = str(app or "").lower()
    entree = TABLE_LIBELLES.get((app, table))
    if entree is None:
        entree = TABLE_LIBELLES.get((None, table))
    if entree is None:
        propre = str(table or "données").replace("_", " ").strip() or "données"
        singulier = "ligne"
        pluriel = "lignes"
        endroit = propre
        nom_app = NOMS.get(app, app)
    else:
        singulier, pluriel, endroit, nom_app = entree
        if not nom_app:
            nom_app = NOMS.get(app, app)
    return {
        "singulier": singulier,
        "pluriel": pluriel,
        "endroit": endroit,
        "application": nom_app,
    }


def _ident_sql(nom):
    return '"' + str(nom).replace('"', '""') + '"'


def _colonnes_cles(conn, table):
    """Clé primaire, sinon premier index unique, sinon toutes les colonnes."""
    qtable = _ident_sql(table)
    colonnes = conn.execute(f"PRAGMA table_info({qtable})").fetchall()
    pk = sorted(
        (int(row[5]), str(row[1]))
        for row in colonnes
        if int(row[5] or 0) > 0
    )
    if pk:
        return [nom for _ordre, nom in pk]
    try:
        indexs = conn.execute(f"PRAGMA index_list({qtable})").fetchall()
    except sqlite3.Error:
        indexs = []
    for index in indexs:
        if len(index) > 4 and int(index[2] or 0) and not int(index[4] or 0):
            noms = []
            try:
                infos = conn.execute(
                    f"PRAGMA index_info({_ident_sql(index[1])})"
                ).fetchall()
            except sqlite3.Error:
                continue
            for info in infos:
                if info[2] in (None, ""):
                    noms = []
                    break
                noms.append(str(info[2]))
            if noms:
                return noms
    return [str(row[1]) for row in colonnes]


def _colonnes_uniques(conn, table, cles_choisies=()):
    """Colonnes des index uniques d'une table, hors clé principale choisie."""
    qtable = _ident_sql(table)
    exclues = {tuple(cles_choisies or ())}
    uniques = []
    try:
        indexs = conn.execute(f"PRAGMA index_list({qtable})").fetchall()
    except sqlite3.Error:
        return []
    for index in indexs:
        if len(index) < 4 or not int(index[2] or 0):
            continue
        if len(index) > 4 and int(index[4] or 0):
            continue  # index partiel : contrainte non générale
        noms = []
        try:
            infos = conn.execute(
                f"PRAGMA index_info({_ident_sql(index[1])})"
            ).fetchall()
        except sqlite3.Error:
            continue
        for info in infos:
            if info[2] in (None, ""):
                noms = []
                break
            noms.append(str(info[2]))
        if not noms:
            continue
        cle = tuple(noms)
        if cle in exclues:
            continue
        exclues.add(cle)
        uniques.append(noms)
    return uniques


def _operation_cles_base(conn):
    """Clés et nombre de lignes de chaque table métier d'une base."""
    tables = [
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]
    resultat = {}
    for table in sorted(tables):
        if _table_technique(table):
            continue
        colonnes = _colonnes_cles(conn, table)
        if not colonnes:
            continue
        expression = ", ".join(_ident_sql(nom) for nom in colonnes)
        lignes = conn.execute(
            f"SELECT {expression} FROM {_ident_sql(table)}"
        ).fetchall()
        cles = set()
        for ligne in lignes:
            try:
                cles.add(tuple(ligne))
            except TypeError:
                cles.add(tuple(str(v) for v in ligne))
        resultat[table] = {
            "colonnes": colonnes,
            "lignes": len(lignes),
            "cles": cles,
        }
    return resultat


def lire_cles_base(db_path, config=None, app=None):
    """Lit les clés des tables métier via une copie temporaire (aucune écriture)."""
    if not db_path or not os.path.isfile(db_path):
        return {}
    return _lire_base_sqlite(
        db_path, _operation_cles_base, config=config, app=app
    )


def comparer_cles_donnees(cles_source, cles_cible):
    """Écarts table par table entre deux jeux de clés."""
    ecarts = []
    tables = set(cles_source or {}) | set(cles_cible or {})
    for table in sorted(tables):
        info_src = (cles_source or {}).get(table) or {
            "lignes": 0,
            "cles": set(),
        }
        info_cib = (cles_cible or {}).get(table) or {
            "lignes": 0,
            "cles": set(),
        }
        cles_src = info_src.get("cles") or set()
        cles_cib = info_cib.get("cles") or set()
        source_seul = len(cles_src - cles_cib)
        cible_seul = len(cles_cib - cles_src)
        lignes_src = int(info_src.get("lignes") or 0)
        lignes_cib = int(info_cib.get("lignes") or 0)
        if (
            lignes_src == lignes_cib
            and not source_seul
            and not cible_seul
        ):
            continue
        ecarts.append(
            {
                "table": table,
                "source": lignes_src,
                "cible": lignes_cib,
                "source_seul": source_seul,
                "cible_seul": cible_seul,
            }
        )
    return ecarts


def comparer_bases_donnees(source_base, cible_base, config=None, app=None):
    """Écarts de données entre une base source et une base cible."""
    return comparer_cles_donnees(
        lire_cles_base(source_base, config=config, app=app),
        lire_cles_base(cible_base, config=config, app=app),
    )


def compter_union_bases(source_base, cible_base, config=None, app=None):
    """Nombre de lignes attendu par table dans l'union des deux bases."""
    cles_src = lire_cles_base(source_base, config=config, app=app)
    cles_cib = lire_cles_base(cible_base, config=config, app=app)
    union = {}
    for table in set(cles_src) | set(cles_cib):
        cles = set((cles_src.get(table) or {}).get("cles") or set()) | set(
            (cles_cib.get(table) or {}).get("cles") or set()
        )
        union[table] = len(cles)
    return union


def _copier_base_lisible(db_path, dest, config=None, app=None):
    """Copie une base et ses compagnons dans un fichier temporaire lisible."""
    dossier = os.path.dirname(dest)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    try:
        _copier_fichiers_lecture_hote(db_path, dest)
    except PermissionError:
        for suffixe in ("", "-wal", "-shm", "-journal"):
            restant = dest + suffixe
            if os.path.isfile(restant):
                try:
                    os.remove(restant)
                except OSError:
                    pass
        _copier_base_par_conteneur(
            db_path, dossier or ".", config, app
        )
        # `_copier_base_par_conteneur` garde le nom d'origine.
        copie = os.path.join(dossier, os.path.basename(db_path))
        if copie != dest and os.path.isfile(copie):
            shutil.copyfile(copie, dest)
    if not os.path.isfile(dest):
        raise RuntimeError(f"copie temporaire de {os.path.basename(db_path)} absente")


def _total_lignes_base(conn):
    """Total des lignes des tables métier (pour choisir la base la plus fournie)."""
    tables = [
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        if not _table_technique(str(r[0]))
    ]
    total = 0
    for table in tables:
        total += int(
            conn.execute(
                f"SELECT COUNT(*) FROM {_ident_sql(table)}"
            ).fetchone()[0]
            or 0
        )
    return total


def _remplacer_base_cible(base_cible, fichier_fusion, config=None, app=None):
    """Remplace la base cible par la base fusionnée, hôte ou conteneur."""
    executeur = _executeur_copie(config) if config is not None else None
    if executeur is not None:
        dossier_tmp = _dossier_travail_bascule(
            config, "fabsuite-bascule-fusion-envoi-"
        )
        try:
            nom = os.path.basename(base_cible)
            copie = os.path.join(dossier_tmp, nom)
            shutil.copyfile(fichier_fusion, copie)
            plan = {
                "actions": [
                    {
                        "op": "copier_donnees",
                        "src": "/bascule/fusion",
                        "dst": "/bascule/dst",
                    }
                ],
                "montages": [
                    {
                        "hote": dossier_tmp,
                        "conteneur": "/bascule/fusion",
                        "mode": "ro",
                    },
                    {
                        "hote": os.path.dirname(os.path.abspath(base_cible)),
                        "conteneur": "/bascule/dst",
                        "mode": "rw",
                    },
                ],
            }
            executeur(plan)
            return
        finally:
            shutil.rmtree(dossier_tmp, ignore_errors=True)
    dossier = os.path.dirname(os.path.abspath(base_cible))
    temporaire = base_cible + ".fusion-tmp"
    shutil.copyfile(fichier_fusion, temporaire)
    os.replace(temporaire, base_cible)
    for suffixe in ("-wal", "-shm", "-journal"):
        compagnon = base_cible + suffixe
        if os.path.isfile(compagnon):
            try:
                os.remove(compagnon)
            except OSError:
                pass
    try:
        os.chmod(base_cible, 0o600)
    except OSError:
        pass


def _remapper_references_parent(
    conn, table, colonnes_communes, ancienne_ligne, nouvelle_ligne
):
    """Reporte les clés étrangères des tables enfants vers la ligne cible."""
    try:
        tables_enfant = [
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
    except sqlite3.Error:
        return
    cles_parent = None
    for table_enfant in tables_enfant:
        if table_enfant.startswith("sqlite_"):
            continue
        try:
            brutes = conn.execute(
                f"PRAGMA foreign_key_list({_ident_sql(table_enfant)})"
            ).fetchall()
        except sqlite3.Error:
            continue
        par_id = {}
        for fk in brutes:
            if len(fk) < 5:
                continue
            par_id.setdefault(fk[0], []).append(fk)
        for fk_liste in par_id.values():
            if len(fk_liste) != 1:
                continue  # clé étrangère composite : non remappée ici
            fk = fk_liste[0]
            table_parent = str(fk[2] or "")
            colonne_enfant = str(fk[3] or "")
            colonne_parent = fk[4]
            if not table_parent or not colonne_enfant:
                continue
            if table_parent.lower() != table.lower():
                continue
            if not colonne_parent:
                if cles_parent is None:
                    cles_parent = _colonnes_cles(conn, table)
                if len(cles_parent) != 1:
                    continue
                colonne_parent = cles_parent[0]
            colonne_parent = str(colonne_parent)
            if colonne_parent not in colonnes_communes:
                continue
            pos = colonnes_communes.index(colonne_parent)
            ancienne_valeur = ancienne_ligne[pos]
            nouvelle_valeur = nouvelle_ligne[pos]
            if ancienne_valeur is None or ancienne_valeur == nouvelle_valeur:
                continue
            try:
                conn.execute(
                    f"UPDATE {_ident_sql(table_enfant)} SET "
                    f"{_ident_sql(colonne_enfant)}=? WHERE "
                    f"{_ident_sql(colonne_enfant)}=?",
                    (nouvelle_valeur, ancienne_valeur),
                )
            except sqlite3.Error as exc:
                raise RuntimeError(
                    f"références de {table_enfant}.{colonne_enfant} "
                    f"non mises à jour : {exc}"
                ) from exc


def fusionner_base(
    base_cible,
    source_base,
    ancienne_cible,
    config=None,
    app=None,
    journal=None,
    log=None,
):
    """Fusionne la base cible et la sauvegarde d'avant bascule.

    La base la plus fournie (total des lignes métier) sert de base. Les lignes
    identiques sont ignorées, les clés absentes ajoutées. En cas de clé ou
    d'index unique en conflit avec un contenu différent, la version de la
    cible est conservée et le conflit est compté. Les clés étrangères des
    lignes parentes remplacées sont reportées vers la ligne cible. La source
    n'est lue que par copie temporaire.
    """
    nom = os.path.basename(base_cible)
    if not os.path.isfile(base_cible):
        raise RuntimeError(f"base cible absente pour la fusion : {nom}")
    if not ancienne_cible or not os.path.isfile(ancienne_cible):
        return {
            "base": nom,
            "app": app,
            "base_choisie": "cible",
            "details": [],
            "ajoutees": 0,
            "ignorees": 0,
            "conflits": 0,
            "attendus": {},
            "message": f"{nom} : aucune sauvegarde d'avant bascule à fusionner.",
            "journal": [],
        }
    dossier_tmp = _dossier_travail_bascule(
        config, "fabsuite-bascule-fusion-"
    )
    connexions = []
    try:
        copie_source = os.path.join(dossier_tmp, "source", nom)
        copie_ancienne = os.path.join(dossier_tmp, "ancienne", nom)
        _copier_base_lisible(source_base, copie_source, config, app)
        _copier_base_lisible(ancienne_cible, copie_ancienne, config, app)
        conn_source = sqlite3.connect(copie_source)
        conn_ancienne = sqlite3.connect(copie_ancienne)
        connexions.extend([conn_source, conn_ancienne])
        total_source = _total_lignes_base(conn_source)
        total_ancienne = _total_lignes_base(conn_ancienne)
        if total_ancienne > total_source:
            base_choisie = "ancienne_cible"
            conn_base = conn_ancienne
            conn_autre = conn_source
        else:
            base_choisie = "source"
            conn_base = conn_source
            conn_autre = conn_ancienne
        fichier_fusion = os.path.join(dossier_tmp, "fusion.db")
        # Copie SQLite (et non fichier brut) pour inclure un éventuel WAL.
        conn_fusion = sqlite3.connect(fichier_fusion)
        connexions.append(conn_fusion)
        conn_base.backup(conn_fusion)
        conn_fusion.close()
        connexions.remove(conn_fusion)
        conn_fusion = sqlite3.connect(fichier_fusion, isolation_level=None)
        connexions.append(conn_fusion)
        conn_fusion.execute("PRAGMA journal_mode=DELETE")
        conn_fusion.execute("PRAGMA foreign_keys=OFF")
        tables_autre = [
            str(r[0])
            for r in conn_autre.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            if not _table_technique(str(r[0]))
        ]
        tables_base = {
            str(r[0])
            for r in conn_fusion.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        tables = sorted(set(tables_autre) | {
            t for t in tables_base if not _table_technique(t)
        })
        details = []
        total_ajoutees = 0
        total_ignorees = 0
        total_conflits = 0
        lignes_journal = []
        attendus = {}
        cible_est_base = base_choisie == "ancienne_cible"

        def valeur_cle(ligne, positions):
            try:
                return tuple(ligne[i] for i in positions)
            except TypeError:
                return tuple(str(ligne[i]) for i in positions)

        def compter_table(table):
            return int(
                conn_fusion.execute(
                    f"SELECT COUNT(*) FROM {_ident_sql(table)}"
                ).fetchone()[0]
                or 0
            )

        try:
            conn_fusion.execute("BEGIN IMMEDIATE")
            for table in tables:
                detail = {
                    "table": table,
                    "ajoutees": 0,
                    "ignorees": 0,
                    "conflits": 0,
                }
                if table not in tables_autre:
                    attendus[table] = compter_table(table)
                    details.append(detail)
                    continue
                infos_autre = conn_autre.execute(
                    f"PRAGMA table_info({_ident_sql(table)})"
                ).fetchall()
                colonnes_autre = [str(r[1]) for r in infos_autre]
                if table not in tables_base:
                    sql_create = conn_autre.execute(
                        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                        (table,),
                    ).fetchone()
                    if not sql_create or not sql_create[0]:
                        attendus[table] = 0
                        details.append(detail)
                        continue
                    conn_fusion.execute(sql_create[0])
                    for (sql_index,) in conn_autre.execute(
                        "SELECT sql FROM sqlite_master WHERE type='index' "
                        "AND tbl_name=? AND sql IS NOT NULL",
                        (table,),
                    ).fetchall():
                        try:
                            conn_fusion.execute(sql_index)
                        except sqlite3.Error as exc:
                            raise RuntimeError(
                                f"index de {table} non recréé : {exc}"
                            ) from exc
                    colonnes_communes = list(colonnes_autre)
                else:
                    colonnes_base = [
                        str(r[1])
                        for r in conn_fusion.execute(
                            f"PRAGMA table_info({_ident_sql(table)})"
                        ).fetchall()
                    ]
                    colonnes_communes = [
                        c for c in colonnes_autre if c in set(colonnes_base)
                    ]
                if not colonnes_communes:
                    attendus[table] = compter_table(table)
                    details.append(detail)
                    continue
                qtable = _ident_sql(table)
                nombre_base_initial = compter_table(table)
                cles_base = _colonnes_cles(conn_fusion, table)
                cles_communes = [
                    c for c in cles_base if c in set(colonnes_communes)
                ] or list(colonnes_communes)
                positions_cles = [
                    colonnes_communes.index(c) for c in cles_communes
                ]
                index_uniques = []
                for cols in _colonnes_uniques(conn_fusion, table, cles_communes):
                    if not all(c in colonnes_communes for c in cols):
                        continue
                    positions = [colonnes_communes.index(c) for c in cols]
                    if positions and tuple(positions) != tuple(positions_cles):
                        index_uniques.append(positions)
                expr = ", ".join(
                    _ident_sql(c) for c in colonnes_communes
                )
                marqueurs = ", ".join("?" for _ in colonnes_communes)
                requete_ignore = (
                    f"INSERT OR IGNORE INTO {qtable} "
                    f"({expr}) VALUES ({marqueurs})"
                )
                requete_stricte = (
                    f"INSERT INTO {qtable} "
                    f"({expr}) VALUES ({marqueurs})"
                )
                base_par_cle = {}
                base_par_unique = [{} for _ in index_uniques]
                for ligne_base in conn_fusion.execute(
                    f"SELECT {expr} FROM {qtable}"
                ).fetchall():
                    ligne_base = tuple(ligne_base)
                    base_par_cle[
                        valeur_cle(ligne_base, positions_cles)
                    ] = ligne_base
                for ligne_base in base_par_cle.values():
                    for i, positions in enumerate(index_uniques):
                        valeurs = tuple(ligne_base[p] for p in positions)
                        if all(v is not None for v in valeurs):
                            base_par_unique[i][valeurs] = valeur_cle(
                                ligne_base, positions_cles
                            )

                def retirer_etat(cle, ligne):
                    base_par_cle.pop(cle, None)
                    for i, positions in enumerate(index_uniques):
                        valeurs = tuple(ligne[p] for p in positions)
                        if (
                            all(v is not None for v in valeurs)
                            and base_par_unique[i].get(valeurs) == cle
                        ):
                            base_par_unique[i].pop(valeurs, None)

                def ajouter_etat(ligne):
                    cle = valeur_cle(ligne, positions_cles)
                    base_par_cle[cle] = tuple(ligne)
                    for i, positions in enumerate(index_uniques):
                        valeurs = tuple(ligne[p] for p in positions)
                        if all(v is not None for v in valeurs):
                            base_par_unique[i][valeurs] = cle

                def supprimer_cle(cle):
                    ligne_base = base_par_cle.get(cle)
                    if ligne_base is None:
                        return
                    clause = " AND ".join(
                        f"{_ident_sql(cles_communes[pos])} IS ?"
                        for pos in positions_cles
                    )
                    valeurs = [ligne_base[pos] for pos in positions_cles]
                    conn_fusion.execute(
                        f"DELETE FROM {qtable} WHERE {clause}", valeurs
                    )
                    retirer_etat(cle, ligne_base)

                def remplacer_par_ligne_cible(ligne):
                    ligne = tuple(ligne)
                    cle = valeur_cle(ligne, positions_cles)
                    a_supprimer = []
                    if cle in base_par_cle:
                        a_supprimer.append(cle)
                    for i, positions in enumerate(index_uniques):
                        valeurs = tuple(ligne[p] for p in positions)
                        if all(v is not None for v in valeurs):
                            existante = base_par_unique[i].get(valeurs)
                            if existante is not None and existante not in a_supprimer:
                                a_supprimer.append(existante)
                    anciennes = [
                        base_par_cle[c]
                        for c in a_supprimer
                        if c in base_par_cle
                    ]
                    for cle_a_retirer in sorted(a_supprimer, key=repr):
                        supprimer_cle(cle_a_retirer)
                    try:
                        curseur = conn_fusion.execute(requete_stricte, ligne)
                    except sqlite3.Error as exc:
                        raise RuntimeError(
                            f"remplacement impossible dans {table} : {exc}"
                        ) from exc
                    if not curseur.rowcount or curseur.rowcount <= 0:
                        raise RuntimeError(
                            f"remplacement non inséré dans {table}"
                        )
                    ajouter_etat(ligne)
                    for ancienne in anciennes:
                        _remapper_references_parent(
                            conn_fusion,
                            table,
                            colonnes_communes,
                            ancienne,
                            ligne,
                        )
                    return len(anciennes)

                ajoutees = 0
                ignorees = 0
                conflits = 0
                remplacements = 0
                supprimees = 0
                lignes_autre = conn_autre.execute(
                    f"SELECT {expr} FROM {qtable}"
                ).fetchall()
                for ligne in lignes_autre:
                    ligne = tuple(ligne)
                    cle = valeur_cle(ligne, positions_cles)
                    if cle in base_par_cle:
                        if base_par_cle[cle] == ligne:
                            ignorees += 1
                        elif cible_est_base:
                            conflits += 1
                        else:
                            # Même clé, contenu différent : conflit déclaré ;
                            # la cible remplace la ligne de base.
                            supprimees_table = remplacer_par_ligne_cible(ligne)
                            conflits += max(1, supprimees_table)
                            remplacements += 1
                            supprimees += supprimees_table
                        continue
                    cles_collision = set()
                    for i, positions in enumerate(index_uniques):
                        valeurs = tuple(ligne[p] for p in positions)
                        if all(v is not None for v in valeurs):
                            existante = base_par_unique[i].get(valeurs)
                            if existante is not None:
                                cles_collision.add(existante)
                    if cles_collision:
                        # Clé absente mais index unique déjà pris : conflit.
                        if cible_est_base:
                            conflits += 1
                        else:
                            supprimees_table = remplacer_par_ligne_cible(ligne)
                            conflits += max(1, supprimees_table)
                            remplacements += 1
                            supprimees += supprimees_table
                        continue
                    curseur = conn_fusion.execute(requete_ignore, ligne)
                    if curseur.rowcount and curseur.rowcount > 0:
                        ajoutees += 1
                        ajouter_etat(ligne)
                        continue
                    # Refus d'insertion sans collision connue : jamais en silence.
                    try:
                        curseur = conn_fusion.execute(
                            requete_stricte, ligne
                        )
                    except sqlite3.Error as exc:
                        raise RuntimeError(
                            f"insertion impossible dans {table} : {exc}"
                        ) from exc
                    if not curseur.rowcount or curseur.rowcount <= 0:
                        raise RuntimeError(
                            f"insertion non effectuée dans {table}"
                        )
                    ajoutees += 1
                    ajouter_etat(ligne)
                detail["ajoutees"] = ajoutees
                detail["ignorees"] = ignorees
                detail["conflits"] = conflits
                attendu_table = (
                    nombre_base_initial + ajoutees + remplacements - supprimees
                )
                reel_table = compter_table(table)
                if reel_table != attendu_table:
                    raise RuntimeError(
                        f"incohérence après fusion de {table} : "
                        f"{reel_table} ligne(s) au lieu de {attendu_table}"
                    )
                attendus[table] = attendu_table
                details.append(detail)
                total_ajoutees += ajoutees
                total_ignorees += ignorees
                total_conflits += conflits
                if ajoutees or ignorees or conflits:
                    suffixe = (
                        " (version de la cible conservée)"
                        if conflits
                        else ""
                    )
                    lignes_journal.append(
                        f"{nom} / {table} : {ajoutees} ajoutée(s), "
                        f"{ignorees} ignorée(s), {conflits} conflit(s){suffixe}"
                    )
            conn_fusion.execute("COMMIT")
        except Exception:
            try:
                conn_fusion.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        _remplacer_base_cible(base_cible, fichier_fusion, config, app)
        conflits_tables = ", ".join(
            f"{d['table']} ({d['conflits']})"
            for d in details
            if d.get("conflits")
        )
        message = (
            f"{nom} : {total_ajoutees} ligne(s) ajoutée(s), "
            f"{total_ignorees} ignorée(s), {total_conflits} conflit(s)"
        )
        if conflits_tables:
            message += (
                f" — conflits : {conflits_tables} "
                "(version de la cible conservée)"
            )
        resultat = {
            "base": nom,
            "app": app,
            "base_choisie": base_choisie,
            "details": details,
            "ajoutees": total_ajoutees,
            "ignorees": total_ignorees,
            "conflits": total_conflits,
            "attendus": attendus,
            "message": message,
            "journal": lignes_journal,
        }
        if log is not None:
            log(
                f"fusion {app} {nom} : base {base_choisie}, "
                f"{total_ajoutees} ligne(s) ajoutée(s), "
                f"{total_ignorees} ignorée(s), "
                f"{total_conflits} conflit(s)"
            )
            if conflits_tables:
                log(
                    "fusion conflits conservés pour la cible: "
                    + conflits_tables
                )
            for ligne in lignes_journal:
                log("fusion: " + ligne)
        if journal is not None:
            journal.append(resultat)
        return resultat
    except Exception as exc:
        raise RuntimeError(
            f"Fusion des données de {nom} annulée : {exc}"
        ) from exc
    finally:
        for conn in reversed(connexions):
            try:
                conn.close()
            except Exception:
                pass
        shutil.rmtree(dossier_tmp, ignore_errors=True)


def fusionner_donnees(config, rollback_dir, journal=None, log=None):
    """Fusionne toutes les bases métier après la copie normale."""
    source = dossiers_donnees(config["dossier_source"], config["env_source"])
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    resultats = []
    for cle, app_dossier, _defaut, _base in DONNEES:
        if not _base:
            continue
        app = app_dossier.lower()
        for base in _bases(source[cle], app):
            nom = os.path.basename(base)
            base_cible = os.path.join(cible[cle], nom)
            ancienne = os.path.join(rollback_dir, cle, nom)
            if not os.path.isfile(ancienne):
                continue
            resultat = fusionner_base(
                base_cible,
                base,
                ancienne,
                config=config,
                app=app,
                journal=journal,
                log=log,
            )
            resultats.append(resultat)
    return resultats


def phrases_ecart_donnees(app, ecart, nom_source, nom_cible):
    """Phrases simples d'un écart : nombre, sens et endroit dans l'app."""
    infos = libelle_table(app, ecart.get("table"))
    endroit = infos["endroit"]
    application = infos["application"]
    phrases = []
    for cote, nombre, nom_cote in (
        ("source", int(ecart.get("source_seul") or 0), nom_source),
        ("cible", int(ecart.get("cible_seul") or 0), nom_cible),
    ):
        if nombre > 0:
            unite = infos["singulier"] if nombre == 1 else infos["pluriel"]
            phrases.append(
                f"{nombre} {unite} de plus dans {nom_cote} "
                f"({endroit}, {application})"
            )
    if not phrases:
        difference = int(ecart.get("source") or 0) - int(ecart.get("cible") or 0)
        if difference:
            nombre = abs(difference)
            nom_cote = nom_source if difference > 0 else nom_cible
            unite = infos["singulier"] if nombre == 1 else infos["pluriel"]
            phrases.append(
                f"{nombre} {unite} de plus dans {nom_cote} "
                f"({endroit}, {application})"
            )
    return phrases


def differences_donnees(compteurs_source, compteurs_cible):
    """Tables où la cible a plus de lignes que la source (compatibilité)."""
    regressions = []
    tables = set(compteurs_source or {}) | set(compteurs_cible or {})
    for table in sorted(tables):
        source = int((compteurs_source or {}).get(table, 0) or 0)
        cible = int((compteurs_cible or {}).get(table, 0) or 0)
        if cible > source:
            regressions.append(
                {
                    "table": table,
                    "source": source,
                    "cible": cible,
                    "ecart": cible - source,
                }
            )
    return regressions


def phrase_difference_donnees(app, table, source, cible, nom_source, nom_cible):
    """Phrase simple d'un écart de compteurs (compatibilité)."""
    ecart = int(cible) - int(source)
    infos = libelle_table(app, table)
    nombre = abs(ecart)
    unite = infos["singulier"] if nombre == 1 else infos["pluriel"]
    nom_cote = nom_source if ecart > 0 else nom_cible
    return (
        f"{nombre} {unite} de plus dans {nom_cote} "
        f"({infos['endroit']}, {infos['application']})"
    )


def _bases(dossier_donnees, app):
    """Toutes les bases SQLite d'une application (nom connu + fichiers .db)."""
    if not os.path.isdir(dossier_donnees):
        return []
    try:
        noms = sorted(os.listdir(dossier_donnees))
    except OSError as exc:
        raise RuntimeError(
            f"dossier de donnees illisible : {dossier_donnees} ({exc})"
        ) from None
    trouvees = []
    for nom in noms:
        bas = os.path.join(dossier_donnees, nom)
        if not os.path.isfile(bas):
            continue
        if nom.endswith((".db", ".sqlite", ".sqlite3")):
            trouvees.append(bas)
    return trouvees


def _acces_ecriture(chemin):
    """Vrai si l'operateur peut ecrire a cet emplacement (fichier ou dossier)."""
    try:
        return os.access(chemin, os.W_OK)
    except OSError:
        return False


def _mode_ecriture_base(db_path, config, app):
    """Qui peut ecrire dans une base cible : l'hote, le conteneur, ou personne."""
    dossier = os.path.dirname(os.path.abspath(db_path)) or "."
    if _acces_ecriture(db_path) and _acces_ecriture(dossier):
        return "hote"
    if _executeur_ecriture(config, app) is not None:
        return "conteneur"
    return ""


def differences_structure(structure_reference, structure_source):
    """Changements lisibles entre la structure connue de la cible et la source."""
    changes = []
    reference = structure_reference or {}
    source = structure_source or {}
    for table in sorted(reference):
        if table not in source:
            changes.append(
                f"la table « {table} » manque dans la base source "
                "(la version cible devra la créer)"
            )
            continue
        for colonne in sorted(reference[table]):
            if colonne not in source[table]:
                changes.append(
                    f"la colonne « {table}.{colonne} » manque dans la base source "
                    "(la version cible devra l'ajouter)"
                )
    for table in sorted(source):
        if table not in reference:
            changes.append(
                f"la table « {table} » est en plus dans la base source "
                "(ignorée par la version cible)"
            )
            continue
        for colonne in sorted(source[table]):
            if colonne not in reference[table]:
                changes.append(
                    f"la colonne « {table}.{colonne} » est en plus dans la base source "
                    "(ignorée par la version cible)"
                )
    return changes


def formater_octets(octets):
    """Taille lisible : « 1,2 Go », « 25 Mo », « 512 ko »."""
    valeur = float(octets or 0)
    for unite, diviseur in (("Go", 1024 ** 3), ("Mo", 1024 ** 2), ("ko", 1024)):
        if valeur >= diviseur:
            return f"{valeur / diviseur:.1f} {unite}".replace(".", ",")
    return f"{int(valeur)} octets"


def espace_disque_bascule(config, dossiers_source):
    """Besoin chiffré pour copier les données et garder la marge de sécurité."""
    besoin = 0
    for cle, _app, _defaut, _base in DONNEES:
        besoin += _taille_octets(dossiers_source[cle])
    resultat = {
        "besoin_octets": besoin,
        "marge_octets": MARGE_DISQUE_BASCULE,
        "libre_octets": None,
        "suffisant": True,
        "connu": False,
        "message": "",
    }
    try:
        libre = shutil.disk_usage(config["dossier_cible"]).free
    except OSError as exc:
        resultat["message"] = (
            f"Espace disque : besoin de {formater_octets(besoin)} à copier ; "
            f"espace libre non lu ({exc})."
        )
        return resultat
    minimum = besoin + MARGE_DISQUE_BASCULE
    resultat.update(
        libre_octets=libre,
        connu=True,
        suffisant=libre >= minimum,
        message=(
            f"Espace disque : {formater_octets(besoin)} à copier, "
            f"{formater_octets(MARGE_DISQUE_BASCULE)} de marge, "
            f"{formater_octets(libre)} libres sur le serveur."
        ),
    )
    return resultat


def controler_secrets_env(env, nom_fichier=""):
    """Signale les secrets vides ou restés à une valeur par défaut.

    Le message nomme la clé et le fichier, jamais la valeur.
    """
    messages = []
    source = env or {}
    fichier = f" dans {nom_fichier}" if nom_fichier else ""
    oidc_actif = str(source.get(modes.ENV_OIDC_ENABLED) or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    for cle, valeur_brute in sorted(source.items()):
        valeur = str(valeur_brute or "").strip()
        est_secret = (
            cle in SECRETS_REQUIS
            or cle.endswith("_SECRET_KEY")
            or cle.endswith("_SECRET")
            or cle.endswith("_PASSWORD")
            or cle.endswith("_TOKEN")
        )
        if not est_secret:
            continue
        if not valeur:
            if cle in SECRETS_REQUIS:
                messages.append(f"Secrets : {cle} est vide{fichier}.")
            elif oidc_actif and "OIDC" in cle and "CLIENT_SECRET" in cle:
                messages.append(
                    f"Secrets : {cle} est vide alors que la connexion unique est active{fichier}."
                )
            continue
        if valeur.lower() in VALEURS_SECRET_PAR_DEFAUT:
            messages.append(
                f"Secrets : {cle} utilise encore une valeur par défaut{fichier}."
            )
    return messages


def _proprietaire_lisible(uid, gid):
    nom_u = str(uid)
    nom_g = str(gid)
    if pwd is not None:
        try:
            nom_u = pwd.getpwuid(uid).pw_name
        except KeyError:
            pass
    if grp is not None:
        try:
            nom_g = grp.getgrgid(gid).gr_name
        except KeyError:
            pass
    return f"{nom_u}:{nom_g}"


def controler_droits_donnees(
    dossier,
    proprietaire_attendu=PROPRIETAIRE_DONNEES_ATTENDU,
    mode_dossier=MODE_DOSSIER_DONNEES_ATTENDU,
    mode_fichier=MODE_FICHIER_DONNEES_ATTENDU,
    limite=2000,
    accepter_lecture_operateur=False,
):
    """Contrôle propriétaire et droits d'un dossier de données (lecture seule)."""
    resultat = {
        "existe": os.path.isdir(dossier),
        "elements": 0,
        "anomalies": 0,
        "details": [],
        "ok": True,
    }
    if not resultat["existe"]:
        return resultat
    attendu = tuple(proprietaire_attendu or ())
    try:
        info = os.stat(dossier)
    except OSError as exc:
        resultat.update(ok=False, anomalies=1, details=[f"lecture impossible ({exc})"])
        return resultat
    proprietaire = _proprietaire_lisible(info.st_uid, info.st_gid)
    if attendu and proprietaire != ":".join(attendu):
        resultat["anomalies"] += 1
        resultat["details"].append(
            f"propriétaire {proprietaire} au lieu de {':'.join(attendu)}"
        )
    if info.st_mode & 0o777 != mode_dossier:
        resultat["anomalies"] += 1
        resultat["details"].append(
            f"dossier en {oct(info.st_mode & 0o777)[2:]} au lieu de {oct(mode_dossier)[2:]}"
        )
    vus = 0
    for racine, dossiers, fichiers in os.walk(dossier):
        if vus >= limite:
            break
        for nom in list(dossiers) + list(fichiers):
            if vus >= limite:
                break
            chemin = os.path.join(racine, nom)
            try:
                info = os.lstat(chemin)
            except OSError:
                continue
            vus += 1
            resultat["elements"] += 1
            est_dossier = os.path.isdir(chemin) and not os.path.islink(chemin)
            attendu_modes = {(mode_dossier if est_dossier else mode_fichier)}
            if (
                accepter_lecture_operateur
                and not est_dossier
                and info.st_gid == os.getgid()
            ):
                # Bases partagees en lecture avec le groupe de l'operateur :
                # proprietaire app inchange (ecriture conteneur), mode 0640.
                attendu_modes.add(mode_fichier | 0o040)
            if info.st_mode & 0o777 not in attendu_modes:
                resultat["anomalies"] += 1
                if len(resultat["details"]) < 5:
                    resultat["details"].append(
                        f"{os.path.relpath(chemin, dossier)} en "
                        f"{oct(info.st_mode & 0o777)[2:]} au lieu de "
                        + "/".join(
                            oct(mode)[2:] for mode in sorted(attendu_modes)
                        )
                    )
            prop = _proprietaire_lisible(info.st_uid, info.st_gid)
            acceptable = bool(attendu) and prop == ":".join(attendu)
            if (
                not acceptable
                and accepter_lecture_operateur
                and len(attendu) == 2
                and info.st_gid == os.getgid()
            ):
                acceptable = prop.split(":", 1)[0] == attendu[0]
            if attendu and not acceptable:
                resultat["anomalies"] += 1
                if len(resultat["details"]) < 5:
                    resultat["details"].append(
                        f"{os.path.relpath(chemin, dossier)} à {prop} "
                        f"au lieu de {':'.join(attendu)}"
                    )
    resultat["ok"] = resultat["anomalies"] == 0
    return resultat


def ports_publies(texte_ports):
    """Ports hôte publiés, lus dans la sortie `docker ps`."""
    ports = []
    for cote in re.findall(r"(?:^|[,\s])(?:[^,\s]*:)?(\d+)->\d+/(?:tcp|udp)", str(texte_ports or "")):
        valeur = int(cote)
        if valeur not in ports:
            ports.append(valeur)
    return ports


def _conteneurs_bascule(config):
    """Conteneurs Docker visibles (`docker ps -a`), ou None si Docker muet."""
    hote = _hote_docker(config)
    sortie = _executer_docker(
        ["ps", "-a", "--format", "{{.Names}}\t{{.State}}\t{{.Ports}}"],
        hote,
        timeout=10,
    )
    if sortie is None:
        return None
    conteneurs = []
    for ligne in sortie.splitlines():
        morceaux = ligne.split("\t")
        if not morceaux or not morceaux[0].strip():
            continue
        conteneurs.append(
            {
                "name": morceaux[0].strip(),
                "state": (morceaux[1].strip().lower() if len(morceaux) > 1 else ""),
                "ports": morceaux[2] if len(morceaux) > 2 else "",
            }
        )
    return conteneurs


def analyser_conteneurs_bascule(config, conteneurs):
    """Présence, état et ports des cinq conteneurs de chaque canal."""
    resultat = {"ok": True, "errors": [], "warnings": [], "canaux": {}}
    if conteneurs is None:
        resultat["warnings"].append(
            "Conteneurs et ports non vérifiés : Docker n'a pas répondu."
        )
        return resultat
    par_nom = {str(c.get("name") or ""): c for c in conteneurs}
    ports_par_canal = {
        "source": modes.ports_apps(
            config.get("env_source") or {}, version=config.get("source") or "stable"
        ),
        "cible": modes.ports_apps(
            config.get("env_cible") or {}, version=config.get("cible") or "stable"
        ),
    }
    libelles = {"source": config.get("source", "source"), "cible": config.get("cible", "cible")}
    # Conflit direct entre les ports attendus des deux canaux.
    communes = set(ports_par_canal["source"].items()) & set(
        ports_par_canal["cible"].items()
    )
    for app, port in sorted(communes):
        resultat["errors"].append(
            f"Conflit de ports : {NOMS.get(app, app)} utilise le port {port} "
            "dans les deux canaux."
        )
    for cote in ("source", "cible"):
        canal = libelles[cote]
        suffixe = modes.CONTAINER_BETA_SUFFIX if canal == "beta" else ""
        detail = {}
        for app in APPS:
            attendu = app + suffixe
            port = ports_par_canal[cote].get(app)
            conteneur = par_nom.get(attendu)
            etat = "absent"
            if conteneur:
                etat = str(conteneur.get("state") or "inconnu")
                if etat != "running":
                    resultat["warnings"].append(
                        f"Conteneur {attendu} ({canal}) présent mais arrêté (état {etat})."
                    )
            else:
                resultat["warnings"].append(
                    f"Conteneur {attendu} ({canal}) absent."
                )
            occupants = [
                nom
                for nom, c in par_nom.items()
                if str(c.get("state") or "").lower() == "running"
                and port in ports_publies(c.get("ports"))
            ]
            if port is not None:
                intrus = [nom for nom in occupants if nom != attendu]
                if intrus:
                    resultat["errors"].append(
                        f"Le port {port} de {NOMS.get(app, app)} ({canal}) est tenu "
                        f"par le conteneur {', '.join(intrus)} au lieu de {attendu}."
                    )
                if conteneur and etat == "running" and attendu not in occupants:
                    resultat["warnings"].append(
                        f"Le conteneur {attendu} ({canal}) tourne mais ne publie pas "
                        f"le port {port}."
                    )
            detail[app] = {
                "conteneur": attendu,
                "etat": etat,
                "port": port,
                "occupants": occupants,
            }
        resultat["canaux"][canal] = detail
    resultat["ok"] = not resultat["errors"]
    return resultat


def _version_servie(port, app, timeout=2.0):
    """Version lue dans le manifeste d'une application en marche."""
    url = f"http://{modes.LOOPBACK}:{port}{modes.CHEMIN_MANIFESTE_SUITE}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as reponse:
            if getattr(reponse, "status", 200) != 200:
                return None, f"HTTP {getattr(reponse, 'status', '?')}"
            manifeste = json.loads(reponse.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        return None, str(exc)[:120]
    if not isinstance(manifeste, dict):
        return None, "manifeste illisible"
    return str(manifeste.get("version") or "").strip(), ""


def analyser_versions_images(
    config,
    conteneurs,
    lire_version=None,
    versions_source=None,
    versions_cible=None,
):
    """Compare la version servie par les images en marche au code du dépôt."""
    resultat = {"ok": True, "errors": [], "warnings": [], "versions": {}}
    if conteneurs is None:
        return resultat
    lire_version = lire_version or _version_servie
    par_nom = {str(c.get("name") or ""): c for c in conteneurs}
    for cote, canal, versions in (
        ("source", config.get("source"), versions_source),
        ("cible", config.get("cible"), versions_cible),
    ):
        if canal not in ("stable", "beta"):
            continue
        suffixe = modes.CONTAINER_BETA_SUFFIX if canal == "beta" else ""
        dossier = (
            config.get("dossier_source")
            if cote == "source"
            else config.get("dossier_cible")
        )
        ports = modes.ports_apps(
            (config.get("env_source") if cote == "source" else config.get("env_cible"))
            or {},
            version=canal,
        )
        retenu = (versions or {})
        for app in APPS:
            conteneur = par_nom.get(app + suffixe)
            if not conteneur or str(conteneur.get("state") or "").lower() != "running":
                continue
            attendue = retenu.get(app)
            if attendue is None:
                attendue = _version_apps(dossier or "", app)
            if not attendue:
                resultat["warnings"].append(
                    f"{NOMS.get(app, app)} ({canal}) : version du dépôt illisible, "
                    "image non vérifiée."
                )
                continue
            port = ports.get(app)
            if not port:
                continue
            servie, erreur = lire_version(port, app)
            if servie is None:
                resultat["warnings"].append(
                    f"{NOMS.get(app, app)} ({canal}) : version servie non lue sur "
                    f"le port {port} ({erreur or 'aucune réponse'})."
                )
                continue
            resultat["versions"][f"{canal}/{app}"] = {
                "attendue": attendue,
                "servie": servie,
            }
            if servie != attendue:
                resultat["errors"].append(
                    f"Image Docker incohérente : {NOMS.get(app, app)} ({canal}) "
                    f"sert la version {servie or 'inconnue'}, le dépôt est en "
                    f"version {attendue}."
                )
    resultat["ok"] = not resultat["errors"]
    return resultat


def _charger_module_empreintes(config):
    candidats = []
    scripts_dir = config.get("scripts_dir")
    if scripts_dir:
        candidats.append(os.path.join(scripts_dir, "empreintes_bases.py"))
    for cle in ("dossier_source", "dossier_cible"):
        dossier = config.get(cle)
        if dossier:
            candidats.append(os.path.join(dossier, "scripts", "empreintes_bases.py"))
    for chemin in candidats:
        if not os.path.isfile(chemin):
            continue
        try:
            spec = importlib.util.spec_from_file_location(
                "fabsuite_empreintes_bases", chemin
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        except Exception:
            continue
    return None


def _sources_empreintes(donnees):
    sources = []
    for cle, app_dossier, _defaut, base in DONNEES:
        if not base:
            continue
        sources.append(f"{app_dossier}|data|{donnees[cle]}")
    return sources


def _verifier_bases_attendues(donnees, libelle):
    """Refuse une base attendue absente au lieu de l'ignorer en silence."""
    for cle, app_dossier, _defaut, base in DONNEES:
        if not base:
            continue
        dossier = donnees[cle]
        chemin = os.path.join(dossier, base)
        if not os.path.isdir(dossier):
            raise RuntimeError(
                f"base {app_dossier} ({base}) introuvable pour le canal {libelle} : "
                f"le dossier de donnees {dossier} n'existe pas. Demarre "
                "l'application pour qu'elle cree ses donnees ou corrige le "
                "chemin dans le fichier d'environnement, puis relance la bascule."
            )
        if not os.path.isfile(chemin):
            raise RuntimeError(
                f"base {app_dossier} ({base}) absente pour le canal {libelle} : "
                f"fichier {chemin} introuvable. La bascule ne peut pas verifier "
                "les donnees sans cette base. Demarre l'application pour "
                "qu'elle cree sa base ou corrige le chemin dans le fichier "
                "d'environnement, puis relance la bascule."
            )


def _relever_empreintes(config, module, dossier, env):
    donnees = dossiers_donnees(dossier, env)
    libelle = (
        "source"
        if os.path.abspath(dossier) == os.path.abspath(config.get("dossier_source", ""))
        else "cible"
    )
    _verifier_bases_attendues(donnees, libelle)
    parent = os.path.abspath(_racine_etat_bascule(config))
    try:
        os.makedirs(parent, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"dossier de travail des empreintes inaccessible : {parent} ({exc})"
        ) from None
    # Docker snap ne voit pas /tmp de l'hote : le releve doit prendre ses
    # dossiers temporaires dans le dossier de travail visible du demon.
    ancien = os.environ.get("FABSUITE_EMPLACEMENT_TEMPORAIRE")
    os.environ["FABSUITE_EMPLACEMENT_TEMPORAIRE"] = parent
    try:
        return module.relever(dossier, None, _sources_empreintes(donnees))
    finally:
        if ancien is None:
            os.environ.pop("FABSUITE_EMPLACEMENT_TEMPORAIRE", None)
        else:
            os.environ["FABSUITE_EMPLACEMENT_TEMPORAIRE"] = ancien


def comparer_empreintes_bascule(
    avant, apres, tables_sans_digest=(), verifier_contenu=True
):
    """Compare les empreintes source avant et cible après (ajouts tolérés)."""
    erreurs = []
    avertissements = []
    bases_avant = (avant or {}).get("bases") or {}
    bases_apres = (apres or {}).get("bases") or {}
    for cle, reference in sorted(bases_avant.items()):
        cible = bases_apres.get(cle)
        if cible is None:
            erreurs.append(f"Empreintes : la base {cle} est absente après la bascule.")
            continue
        if cible.get("integrite") != "ok":
            erreurs.append(
                f"Empreintes : {cle} : intégrité SQLite en échec "
                f"({cible.get('integrite')})."
            )
        octets_avant = int(reference.get("octets") or 0)
        octets_apres = int(cible.get("octets") or 0)
        if octets_avant > 0 and octets_apres == 0:
            erreurs.append(f"Empreintes : la base {cle} est vide après la bascule.")
        elif octets_avant > 4096 and octets_apres * 10 < octets_avant:
            erreurs.append(
                f"Empreintes : la base {cle} a rétréci de façon inattendue "
                f"({formater_octets(octets_apres)} contre "
                f"{formater_octets(octets_avant)} avant la bascule)."
            )
        elif octets_avant > 0 and octets_apres:
            rapport = octets_apres / octets_avant
            if rapport > 2 or rapport < 0.5:
                avertissements.append(
                    f"Empreintes : la taille de {cle} a changé "
                    f"({formater_octets(octets_avant)} → "
                    f"{formater_octets(octets_apres)})."
                )
        tables_avant = reference.get("tables") or {}
        tables_apres = cible.get("tables") or {}
        for table, ref_table in sorted(tables_avant.items()):
            table_apres = tables_apres.get(table)
            if table_apres is None:
                erreurs.append(
                    f"Empreintes : {cle} : la table {table} a disparu après la bascule."
                )
                continue
            if not verifier_contenu:
                # Fusion : le total attendu (union des deux côtés) est
                # vérifié table par table dans le contrôle des compteurs.
                continue
            lignes_avant = int(ref_table.get("lignes") or 0)
            lignes_apres = int(table_apres.get("lignes") or 0)
            if lignes_apres < lignes_avant:
                erreurs.append(
                    f"Empreintes : {cle} : la table {table} a {lignes_apres} "
                    f"lignes au lieu de {lignes_avant}."
                )
                continue
            if lignes_apres > lignes_avant:
                avertissements.append(
                    f"Empreintes : {cle} : la table {table} a {lignes_apres} "
                    f"lignes contre {lignes_avant} avant (ajout accepté)."
                )
                continue
            if (cle, table) in set(tables_sans_digest or ()):
                continue
            for colonne, digest in sorted((ref_table.get("colonnes") or {}).items()):
                digest_apres = (table_apres.get("colonnes") or {}).get(colonne)
                if digest_apres is None:
                    erreurs.append(
                        f"Empreintes : {cle} : la colonne {table}.{colonne} "
                        "a disparu après la bascule."
                    )
                elif digest_apres != digest:
                    erreurs.append(
                        f"Empreintes : {cle} : contenu modifié pour "
                        f"{table}.{colonne} après la bascule."
                    )
    return erreurs, avertissements


def preflight(config):
    """Contrôles en lecture seule avant toute action. Ne modifie rien."""
    config = dict(config)
    config.setdefault("_executeurs_lecture", {})
    source = config["source"]
    cible = config["cible"]
    nom_source = NOM_CHANNEL.get(source, source)
    nom_cible = NOM_CHANNEL.get(cible, cible)
    env_source = config["env_source"]
    env_cible = config["env_cible"]
    erreurs = []
    avertissements = []
    apps = {}
    if source == cible:
        return {"ok": False, "errors": ["La source et la cible sont identiques."], "apps": {}}
    dossier_source = config["dossier_source"]
    dossier_cible = config["dossier_cible"]
    for libelle, chemin in (("source", dossier_source), ("cible", dossier_cible)):
        if not os.path.isdir(chemin):
            erreurs.append(f"Dossier {libelle} introuvable : {chemin}")
        elif not os.path.isfile(os.path.join(chemin, modes.FICHIER_COMPOSE)):
            erreurs.append(f"Le dossier {libelle} n'est pas une installation FabLab Suite : {chemin}")
    chemin_source = config.get("env_source_path")
    chemin_cible = config.get("env_cible_path")
    if chemin_source and not os.path.isfile(chemin_source):
        erreurs.append(f"Fichier d'environnement source introuvable : {chemin_source}")
    if chemin_cible and not os.path.isfile(chemin_cible):
        erreurs.append(f"Fichier d'environnement cible introuvable : {chemin_cible}")
    if erreurs:
        return {"ok": False, "errors": erreurs, "apps": {}}

    secrets_messages = []
    for libelle, env, chemin in (
        ("source", env_source, chemin_source),
        ("cible", env_cible, chemin_cible),
    ):
        nom_fichier = os.path.basename(chemin) if chemin else libelle
        for message in controler_secrets_env(env, nom_fichier):
            secrets_messages.append(message)
            avertissements.append(message)

    conteneurs = config.get("conteneurs_bascule")
    if callable(conteneurs):
        conteneurs = conteneurs(config)
    elif conteneurs is None:
        conteneurs = _conteneurs_bascule(config)
    controles_conteneurs = analyser_conteneurs_bascule(config, conteneurs)
    erreurs.extend(controles_conteneurs["errors"])
    avertissements.extend(controles_conteneurs["warnings"])
    controles_versions_images = analyser_versions_images(
        config,
        conteneurs,
        config.get("lire_version_image"),
        config.get("versions_source"),
        config.get("versions_cible"),
    )
    erreurs.extend(controles_versions_images["errors"])
    avertissements.extend(controles_versions_images["warnings"])

    droits_messages = []
    for libelle, dossier_canal, env_canal in (
        ("source", dossier_source, env_source),
        ("cible", dossier_cible, env_cible),
    ):
        chemins = dossiers_donnees(dossier_canal, env_canal)
        for cle, app_dossier, _defaut, _base in DONNEES:
            chemin = chemins[cle]
            if not os.path.isdir(chemin):
                continue
            controle_droits = controler_droits_donnees(
                chemin, accepter_lecture_operateur=True
            )
            if controle_droits["anomalies"]:
                premier = (
                    controle_droits["details"][0]
                    if controle_droits["details"]
                    else "droits inattendus"
                )
                message_droits = (
                    f"Droits : {app_dossier} ({libelle}, {os.path.basename(chemin)}) : "
                    f"{controle_droits['anomalies']} anomalie(s) sur "
                    f"{controle_droits['elements']} éléments ; attendu "
                    f"{':'.join(PROPRIETAIRE_DONNEES_ATTENDU)} "
                    f"{oct(MODE_DOSSIER_DONNEES_ATTENDU)[2:]} / "
                    f"{oct(MODE_FICHIER_DONNEES_ATTENDU)[2:]} ({premier})."
                )
                droits_messages.append(message_droits)
                avertissements.append(message_droits)

    source_donnees = dossiers_donnees(dossier_source, env_source)
    try:
        _verifier_bases_attendues(source_donnees, "source")
    except RuntimeError as exc:
        erreurs.append(str(exc))
    for cle, app_dossier, _defaut, _base in DONNEES:
        if not _base:
            continue  # icônes et uploads : pas de base à contrôler ici
        app = app_dossier.lower()
        dossier = posixpath.join(dossier_source, app_dossier)
        try:
            bases = _bases(source_donnees[cle], app)
        except RuntimeError as exc:
            erreurs.append(f"{NOMS[app]} : {exc}.")
            continue
        attendu = schema_attendu(dossier_cible, app)
        version_source = _version_apps(dossier_source, app)
        version_cible = _version_apps(dossier_cible, app)
        cible_dossier = dossiers_donnees(dossier_cible, env_cible)[cle]
        try:
            cible_bases = {
                os.path.basename(base): base
                for base in _bases(cible_dossier, app)
            }
        except Exception as exc:
            cible_bases = {}
            avertissements.append(
                f"{NOMS[app]} : bases de la cible illisibles pour le contrôle "
                f"({exc})."
            )
        versions = []
        integrite_ok = True
        detail_integrite = ""
        erreurs_lecture = []
        raisons_structure = []
        changements = []
        etats_bases = []
        modes_ecriture = []
        bases_details = []
        ecarts_donnees = []
        regressions_donnees = []
        messages_donnees = []
        etat_donnees = "inconnu"
        for base in bases:
            nom_base = os.path.basename(base)
            try:
                version = lire_schema(base, app, config=config)
                versions.append(version)
                ok, detail = integrite(base, config=config, app=app)
            except Exception as exc:
                version = None
                versions.append(None)
                ok, detail = False, str(exc)
                erreurs_lecture.append(str(exc))
            if not ok:
                integrite_ok = False
                detail_integrite = detail
            cible_base = cible_bases.get(nom_base)
            if not erreurs_lecture and ok:
                if cible_base and os.path.isfile(cible_base):
                    try:
                        structure_ref = structure_base(
                            cible_base, config=config, app=app
                        )
                        structure_src = structure_base(
                            base, config=config, app=app
                        )
                        raisons = compatibilite_structure(
                            structure_ref, structure_src
                        )
                        raisons_structure.extend(
                            f"{nom_base} : {raison}" for raison in raisons
                        )
                        changements.extend(
                            f"{nom_base} : {change}"
                            for change in differences_structure(
                                structure_ref, structure_src
                            )
                        )
                    except Exception as exc:
                        # Une lecture de structure impossible n'est pas un refus :
                        # le contrôle après copie reste la référence.
                        avertissements.append(
                            f"{NOMS[app]} : structure de {nom_base} non comparée "
                            f"({exc})."
                        )
                    # Les écarts de données ne bloquent plus : on décrit
                    # précisément les lignes présentes d'un seul côté et la
                    # fusion est proposée avec confirmation.
                    try:
                        ecarts_base = comparer_bases_donnees(
                            base, cible_base, config=config, app=app
                        )
                        if ecarts_base:
                            etat_donnees = "fusion_proposee"
                        elif etat_donnees == "inconnu":
                            etat_donnees = "egales"
                        for ecart in ecarts_base:
                            infos = libelle_table(app, ecart["table"])
                            detail = {
                                "base": nom_base,
                                "table": ecart["table"],
                                "source": ecart["source"],
                                "cible": ecart["cible"],
                                "source_seul": ecart["source_seul"],
                                "cible_seul": ecart["cible_seul"],
                                "singulier": infos["singulier"],
                                "pluriel": infos["pluriel"],
                                "endroit": infos["endroit"],
                                "application": infos["application"],
                            }
                            ecarts_donnees.append(detail)
                            if ecart["cible_seul"] > 0:
                                regressions_donnees.append(detail)
                            messages_donnees.extend(
                                phrase + "."
                                for phrase in phrases_ecart_donnees(
                                    app, ecart, nom_source, nom_cible
                                )
                            )
                    except Exception as exc:
                        avertissements.append(
                            f"{NOMS[app]} : données de {nom_base} non comparées "
                            f"entre la source et la cible ({exc})."
                        )
                if attendu is not None and version is not None:
                    if version < attendu:
                        etats_bases.append("mise_a_jour")
                        changements.append(
                            f"{nom_base} : base au schéma {version}, le code cible "
                            f"attend le schéma {attendu} (mise à jour prévue au "
                            "démarrage de la version cible)"
                        )
                    else:
                        etats_bases.append("compatible")
                else:
                    etats_bases.append("inconnu")
                    avertissements.append(
                        f"{NOMS[app]} : version de schéma attendue par le code "
                        f"cible illisible pour {nom_base}."
                    )
            # Une base cible déjà présente doit rester modifiable par l'hôte ou
            # par le conteneur : sinon SQLite répondrait « lecture seule ».
            if cible_base and os.path.isfile(cible_base):
                mode = _mode_ecriture_base(cible_base, config, app)
                modes_ecriture.append(mode or "bloquee")
                if not mode:
                    erreurs.append(
                        f"{NOMS[app]} : la base {nom_base} de la cible n'est pas "
                        "modifiable par l'hôte et l'écriture par conteneur est "
                        "indisponible. SQLite répondrait « lecture seule » ; "
                        "la bascule serait annulée."
                    )
                bases_details.append(
                    {
                        "nom": nom_base,
                        "schema_source": version,
                        "schema_cible": attendu,
                        "integrite": ok,
                    }
                )
            elif os.path.isdir(cible_dossier):
                if _acces_ecriture(cible_dossier):
                    modes_ecriture.append("hote")
                elif _executeur_ecriture(config, app) is not None:
                    modes_ecriture.append("conteneur")
                else:
                    modes_ecriture.append("bloquee")
                    erreurs.append(
                        f"{NOMS[app]} : le dossier de données de la cible "
                        f"({cible_dossier}) n'est pas modifiable par l'hôte et "
                        "la copie par conteneur est indisponible."
                    )
        schema_source = max([v for v in versions if v is not None], default=None)
        if "mise_a_jour" in etats_bases:
            etat_bases = "mise_a_jour"
        elif etats_bases and "inconnu" in etats_bases:
            etat_bases = "inconnu"
        elif etats_bases:
            etat_bases = "compatible"
        else:
            etat_bases = "inconnu"
        if "conteneur" in modes_ecriture:
            mode_ecriture = "conteneur"
        elif "bloquee" in modes_ecriture or any(m == "" for m in modes_ecriture):
            mode_ecriture = "bloquee"
        else:
            mode_ecriture = "hote"
        compatible_structure = True
        if not erreurs_lecture and integrite_ok and bases:
            if raisons_structure:
                if attendu is not None and schema_source is not None and schema_source >= attendu:
                    compatible_structure = False
                    etat_bases = "incompatible"
                    for raison in raisons_structure:
                        erreurs.append(
                            f"{NOMS[app]} : la base source n'est pas compatible "
                            f"avec le code de la version cible ({raison}). "
                            "La bascule serait annulée ; rien n'a été copié."
                        )
                else:
                    avertissements.append(
                        f"{NOMS[app]} : la base source sera mise à niveau par "
                        f"la version cible ({'; '.join(raisons_structure)})."
                    )
        app_info = {
            "source_dir": dossier,
            "schema_source": schema_source,
            "schema_cible": attendu,
            "version_source": version_source,
            "version_cible": version_cible,
            "bases": len(bases),
            "bases_details": bases_details,
            "integrite": integrite_ok,
            "integrite_detail": detail_integrite,
            "structure_ok": compatible_structure,
            "structure_raisons": raisons_structure,
            "changements": changements,
            "etat_bases": etat_bases,
            "ecriture": mode_ecriture,
            "etat_donnees": etat_donnees,
            "donnees_ecarts": ecarts_donnees,
            "donnees_regressions": regressions_donnees,
            "donnees_changements": messages_donnees,
        }
        apps[app] = app_info
        if erreurs_lecture:
            erreurs.append(
                f"{NOMS[app]} : lecture de la base source impossible "
                f"({erreurs_lecture[0]})."
            )
            continue
        if not integrite_ok:
            erreurs.append(f"{NOMS[app]} : base source abîmée ({detail_integrite or 'intégrité en échec'}).")
            continue
        if not bases:
            erreurs.append(
                f"{NOMS[app]} : aucune base de données trouvée dans {source_donnees[cle]}."
            )
        # Un numéro de schéma plus récent n'est pas un refus à lui seul : la
        # structure réelle est comparée avant la copie quand elle est lisible,
        # puis contrôlée de nouveau après le démarrage de la cible.
    # Espace disque : il faut de quoi copier les données et garder les sauvegardes.
    espace = espace_disque_bascule(
        config, dossiers_donnees(dossier_source, env_source)
    )
    if not espace["connu"]:
        avertissements.append(espace["message"])
    elif not espace["suffisant"]:
        erreurs.append(
            espace["message"]
            + " Espace disque insuffisant sur le serveur pour sauvegarder et "
            "copier les données."
        )
    changements_resume = {
        "compatible": not erreurs,
        "versions": {
            app: {
                "source": info.get("version_source", ""),
                "cible": info.get("version_cible", ""),
                "schema_source": info.get("schema_source"),
                "schema_cible": info.get("schema_cible"),
            }
            for app, info in apps.items()
        },
        "bases": {
            app: {
                "etat": info.get("etat_bases", "inconnu"),
                "compatible": bool(info.get("structure_ok", True)),
                "raisons": list(info.get("structure_raisons") or []),
                "changements": list(info.get("changements") or []),
                "ecriture": info.get("ecriture", ""),
            }
            for app, info in apps.items()
        },
        "donnees": {
            "bascule_refusee": False,
            "fusion_proposee": any(
                list(info.get("donnees_ecarts") or [])
                for info in apps.values()
            ),
            "apps": {
                app: {
                    "etat": info.get("etat_donnees", "inconnu"),
                    "ecarts": list(info.get("donnees_ecarts") or []),
                    "regressions": list(info.get("donnees_regressions") or []),
                    "messages": list(info.get("donnees_changements") or []),
                }
                for app, info in apps.items()
            },
            "messages": [
                message
                for info in apps.values()
                for message in (info.get("donnees_changements") or [])
            ],
        },
        "conteneurs": controles_conteneurs,
        "versions_images": controles_versions_images,
        "secrets": secrets_messages,
        "droits": droits_messages,
        "espace_disque": espace,
        "sauvegarde": {
            "prevue": True,
            "faite": False,
            "message": (
                "Les deux versions seront sauvegardées automatiquement avant tout changement."
            ),
        },
    }
    return {
        "ok": not erreurs,
        "errors": erreurs,
        "avertissements": avertissements,
        "apps": apps,
        "changements": changements_resume,
        "sauvegarde": changements_resume["sauvegarde"],
        "message": "" if not erreurs else erreurs[0],
    }


# ─── Moteur Docker : le meme demon que celui qui heberge Keycloak ───────────
#
# Deux demons Docker peuvent coexister (snap et apt). Quand tous les
# conteneurs de la suite sont arretes, aucun conteneur `fabhome`... n'est
# visible : le demon se reconnait alors a Keycloak (`fabsuite-keycloak`),
# partage par la stable et la beta. Sans Keycloak joignable, les sockets de la
# suite sont essayes dans l'ordre habituel.

def _executer_docker(arguments, hote, timeout=20):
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


def _hote_docker(config):
    """Demon Docker a viser : Keycloak d'abord, puis fichier d'env, puis le reste."""
    for cle in ("FABSUITE_DOCKER_HOST",):
        hote = str(os.environ.get(cle) or "").strip()
        if hote:
            return hote
    noms_suite = set(APPS)
    noms_beta = {app + "-beta" for app in APPS}
    contends_keycloak = ""
    contient_suite = ""
    for hote in modes.SOCKETS_DOCKER:
        if hote.startswith("unix://") and not os.path.exists(hote.removeprefix("unix://")):
            continue
        sortie = _executer_docker(["ps", "--format", "{{.Names}}"], hote, timeout=8)
        if sortie is None:
            continue
        noms = set(sortie.split())
        if modes.CONTAINER_KEYCLOAK in noms and not contends_keycloak:
            contends_keycloak = hote
        if (noms & noms_suite) or (noms & noms_beta):
            if not contient_suite:
                contient_suite = hote
    if contends_keycloak:
        return contends_keycloak
    if contient_suite:
        return contient_suite
    for cle in ("env_cible", "env_source"):
        hote = str((config.get(cle) or {}).get("DOCKER_HOST") or "").strip()
        if hote:
            return hote
    for cle in ("DOCKER_HOST",):
        hote = str(os.environ.get(cle) or "").strip()
        if hote:
            return hote
    return ""


def conteneurs_en_marche(config, canal):
    """Vrai si les cinq conteneurs du canal tournent, Faux sinon, None si doute."""
    suffixe = "-beta" if canal == "beta" else ""
    attendus = {app + suffixe for app in APPS}
    hote = _hote_docker(config)
    sortie = _executer_docker(["ps", "--format", "{{.Names}}"], hote)
    if sortie is None:
        return None
    return attendus <= set(sortie.split())


def _copier_fichier_hote(source, cible):
    """Copie un fichier sans copier proprietaire ni metadonnees (copystat)."""
    dossier = os.path.dirname(cible)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    if os.path.lexists(cible) and not os.path.isdir(cible):
        os.remove(cible)
    shutil.copyfile(source, cible)
    try:
        os.chmod(cible, 0o600)
    except OSError:
        pass


def _copier_arbre_hote(source, cible, fusionner=False):
    """Copie une arborescence en ignorant les metadonnees de l'ancien fichier.

    Avec fusionner=True, les fichiers deja presents dans la cible et absents de
    la source sont conserves (uploads de l'ancienne version).
    """
    if fusionner:
        if os.path.islink(cible) or (os.path.lexists(cible) and not os.path.isdir(cible)):
            os.remove(cible)
    elif os.path.isdir(cible) and not os.path.islink(cible):
        shutil.rmtree(cible)
    elif os.path.lexists(cible):
        os.remove(cible)
    os.makedirs(cible, exist_ok=True)
    for racine, dossiers, fichiers in os.walk(source):
        relatif = os.path.relpath(racine, source)
        dossier_cible = cible if relatif == "." else os.path.join(cible, relatif)
        os.makedirs(dossier_cible, exist_ok=True)
        dossiers[:] = [
            nom
            for nom in dossiers
            if not os.path.islink(os.path.join(racine, nom))
        ]
        for nom in fichiers:
            _copier_fichier_hote(
                os.path.join(racine, nom), os.path.join(dossier_cible, nom)
            )


def _copier_base_sqlite(source, cible, config=None):
    """Copie SQLite coherente, sans toucher a la source ni copier ses droits.

    La base source et ses compagnons (-wal, -shm, -journal) sont d'abord copies
    dans un dossier temporaire du dossier de travail (visible du demon Docker
    snap, jamais `/tmp`) : SQLite y applique le WAL. La source n'est jamais
    ouverte directement et reste intacte (aucun -shm cree chez elle).
    """
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    temporaire = cible + ".bascule-tmp"
    if os.path.exists(temporaire):
        os.remove(temporaire)
    tmp = _dossier_travail_bascule(config, "fabsuite-bascule-copie-")
    try:
        copie = os.path.join(tmp, "source.db")
        shutil.copyfile(source, copie)
        for suffixe in ("-wal", "-shm", "-journal"):
            compagnon = source + suffixe
            if os.path.isfile(compagnon):
                shutil.copyfile(compagnon, copie + suffixe)
        src = sqlite3.connect(copie)
        dst = sqlite3.connect(temporaire)
        try:
            src.backup(dst)
            mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
            if mode and str(mode[0]).lower() != "delete":
                raise RuntimeError(f"copie SQLite non autonome ({mode[0]!r})")
            integrite = dst.execute("PRAGMA integrity_check").fetchone()
            if not integrite or str(integrite[0]).lower() != "ok":
                raise RuntimeError(f"copie SQLite invalide pour {source}")
        finally:
            dst.close()
            src.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    os.replace(temporaire, cible)
    try:
        os.chmod(cible, 0o600)
    except OSError:
        pass
    for suffixe in ("-wal", "-shm", "-journal"):
        compagnon = cible + suffixe
        if os.path.exists(compagnon):
            try:
                os.remove(compagnon)
            except OSError:
                pass


def marquer(chemin):
    """Marque une sauvegarde cible comme complete (restauration sure)."""
    dossier = os.path.dirname(chemin)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as handle:
        handle.write("ok\n")
    try:
        os.chmod(chemin, 0o600)
    except OSError:
        pass


def _copier_element(source, cible, config=None):
    nom = os.path.basename(source)
    if nom.endswith(("-wal", "-shm")):
        return False
    if os.path.isdir(source):
        _copier_arbre_hote(source, cible, fusionner=True)
        return True
    if nom.endswith((".db", ".sqlite", ".sqlite3")):
        _copier_base_sqlite(source, cible, config=config)
        return True
    _copier_fichier_hote(source, cible)
    return True


# Script execute dans un conteneur Jetable monte sur les dossiers (root dans le
# conteneur uniquement, sans sudo cote hote) : il lit les fichiers 0600 de
# l'utilisateur app et remplace les dossiers appartenant aux conteneurs. Il ne
# copie ni proprietaire ni metadonnees : dossiers 0755, fichiers 0600 ; les
# points d'entree des applications remettent app:app au demarrage.
_SCRIPT_COPIE_CONTENEUR = r'''
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile


def supprimer(chemin):
    if os.path.isdir(chemin) and not os.path.islink(chemin):
        shutil.rmtree(chemin)
    elif os.path.lexists(chemin):
        os.remove(chemin)


def chown_vers(chemin):
    """Rend a l'utilisateur hote du montage les fichiers ecrits par root.

    Root dans le conteneur ecrit sinon des fichiers root:root sur l'hote
    (principalement dans le dossier de rollback). Sans effet hors conteneur.
    """
    if chemin == "/bascule/rb" or chemin.startswith("/bascule/rb/"):
        racine = "/bascule/rb"
    elif chemin.startswith("/bascule/dst/"):
        parties = chemin.split("/")
        if len(parties) < 4 or not parties[3]:
            return
        racine = "/".join(parties[:4])
    elif chemin == "/bascule/lecture" or chemin.startswith("/bascule/lecture/"):
        racine = "/bascule/lecture"
    else:
        return
    try:
        info = os.stat(racine)
        os.chown(chemin, info.st_uid, info.st_gid)
    except OSError:
        pass


def copier_fichier(source, cible):
    dossier = os.path.dirname(cible)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    if os.path.lexists(cible) and not os.path.isdir(cible):
        os.remove(cible)
    shutil.copyfile(source, cible)
    os.chmod(cible, 0o600)
    chown_vers(cible)


def copier_arbre(source, cible, fusionner=False):
    if fusionner:
        if os.path.islink(cible) or (os.path.lexists(cible) and not os.path.isdir(cible)):
            os.remove(cible)
    else:
        supprimer(cible)
    os.makedirs(cible, exist_ok=True)
    chown_vers(cible)
    for racine, dossiers, fichiers in os.walk(source):
        relatif = os.path.relpath(racine, source)
        dossier_cible = cible if relatif == "." else os.path.join(cible, relatif)
        os.makedirs(dossier_cible, exist_ok=True)
        chown_vers(dossier_cible)
        dossiers[:] = [
            nom
            for nom in dossiers
            if not os.path.islink(os.path.join(racine, nom))
        ]
        for nom in fichiers:
            copier_fichier(
                os.path.join(racine, nom), os.path.join(dossier_cible, nom)
            )


def copier_fichier_lecture(source, cible):
    """Copie une base et ses compagnons WAL/journal pour une lecture hote."""
    copier_fichier(source, cible)
    for suffixe in ("-wal", "-journal"):
        compagnon = source + suffixe
        if os.path.isfile(compagnon):
            copier_fichier(compagnon, cible + suffixe)


def copier_sqlite(source, cible):
    dossier = os.path.dirname(cible)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    temporaire = cible + ".bascule-tmp"
    if os.path.exists(temporaire):
        os.remove(temporaire)
    with tempfile.TemporaryDirectory(prefix="bascule-sqlite-", dir=dossier or "/") as tmp:
        copie = os.path.join(tmp, "source.db")
        shutil.copyfile(source, copie)
        for suffixe in ("-wal", "-shm", "-journal"):
            compagnon = source + suffixe
            if os.path.isfile(compagnon):
                shutil.copyfile(compagnon, copie + suffixe)
        src = sqlite3.connect(copie)
        dst = sqlite3.connect(temporaire)
        try:
            src.backup(dst)
            mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
            if mode and str(mode[0]).lower() != "delete":
                raise RuntimeError("copie SQLite non autonome (%r)" % (mode[0],))
            integrite = dst.execute("PRAGMA integrity_check").fetchone()
            if not integrite or str(integrite[0]).lower() != "ok":
                raise RuntimeError("copie SQLite invalide (%r)" % (integrite,))
        finally:
            dst.close()
            src.close()
    os.replace(temporaire, cible)
    os.chmod(cible, 0o600)
    chown_vers(cible)
    for suffixe in ("-wal", "-shm", "-journal"):
        compagnon = cible + suffixe
        if os.path.exists(compagnon):
            os.remove(compagnon)


def _est_fichier_base(nom):
    minuscule = nom.lower()
    return minuscule.endswith(
        (
            ".db",
            ".sqlite",
            ".sqlite3",
            ".db-wal",
            ".db-shm",
            ".db-journal",
            ".sqlite-wal",
            ".sqlite-shm",
            ".sqlite-journal",
            ".sqlite3-wal",
            ".sqlite3-shm",
            ".sqlite3-journal",
        )
    )


def partager_lecture(dossier, gid):
    """Rend les fichiers de base lisibles par le groupe de l'operateur.

    Le proprietaire reste l'utilisateur app du conteneur (ecriture intacte) ;
    seul le groupe change et le mode passe a 0640.
    """
    for racine, _dossiers, fichiers in os.walk(dossier):
        os.chmod(racine, 0o755)
        os.chown(racine, -1, int(gid))
        for nom in fichiers:
            if not _est_fichier_base(nom):
                continue
            chemin = os.path.join(racine, nom)
            if os.path.islink(chemin) or not os.path.isfile(chemin):
                continue
            info = os.stat(chemin)
            os.chmod(chemin, (stat.S_IMODE(info.st_mode) & 0o700) | 0o640)
            os.chown(chemin, -1, int(gid))


def marquer(chemin):
    dossier = os.path.dirname(chemin)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as handle:
        handle.write("ok\n")
    try:
        os.chmod(chemin, 0o600)
    except OSError:
        pass
    chown_vers(chemin)


def copier_donnees(source, cible):
    os.makedirs(cible, exist_ok=True)
    for nom in sorted(os.listdir(source)):
        if nom.endswith(("-wal", "-shm")):
            continue
        chemin_source = os.path.join(source, nom)
        chemin_cible = os.path.join(cible, nom)
        if os.path.isdir(chemin_source):
            copier_arbre(chemin_source, chemin_cible, fusionner=True)
        elif nom.endswith((".db", ".sqlite", ".sqlite3")):
            copier_sqlite(chemin_source, chemin_cible)
        else:
            copier_fichier(chemin_source, chemin_cible)


plan = json.loads(sys.argv[1])
actions = plan.get("actions", []) if isinstance(plan, dict) else plan
for action in actions:
    operation = action.get("op")
    if operation == "copier_arbre":
        copier_arbre(action["src"], action["dst"])
    elif operation == "copier_donnees":
        copier_donnees(action["src"], action["dst"])
    elif operation == "copier_lecture":
        copier_fichier_lecture(action["src"], action["dst"])
    elif operation == "executer_sql":
        base = action["db"]
        conn = sqlite3.connect(base)
        try:
            for requete in action["requetes"]:
                conn.execute(requete[0], requete[1])
            conn.commit()
            conn.execute("PRAGMA journal_mode=DELETE")
        finally:
            conn.close()
        os.chmod(base, 0o600)
        chown_vers(base)
        for suffixe in ("-wal", "-shm", "-journal"):
            compagnon = base + suffixe
            if os.path.exists(compagnon):
                os.remove(compagnon)
    elif operation == "marquer":
        marquer(action["path"])
    elif operation == "partager_lecture":
        partager_lecture(action["dossier"], action["gid"])
    elif operation == "supprimer":
        supprimer(action["path"])
    else:
        raise SystemExit("operation inconnue: %r" % (operation,))
'''


def _executeur_docker(config, app=None):
    """Retourne la fonction qui execute un plan de copie dans un conteneur.

    None si Docker ne repond pas ou si aucune image de la suite n'est
    disponible : la copie hote sans metadonnees sert alors de repli. Quand
    `app` est fourni, l'image de cette application est preferee.
    """
    hote = _hote_docker(config)
    sortie = _executer_docker(
        ["images", "--format", "{{.Repository}}:{{.Tag}}"], hote
    )
    if not sortie:
        return None
    images = [
        ligne.strip()
        for ligne in sortie.splitlines()
        if ligne.strip() and "<none>" not in ligne
    ]
    image = ""
    apps_cherchees = (app,) if app else APPS
    for nom_app in apps_cherchees:
        for candidat in images:
            if nom_app in candidat:
                image = candidat
                break
        if image:
            break
    if not image:
        return None
    env = os.environ.copy()
    if hote:
        env["DOCKER_HOST"] = hote

    def executer(plan):
        nom_conteneur = (
            f"fabsuite-bascule-copie-{os.getpid()}-{int(time.time() * 1000)}"
        )
        commande = [
            "docker",
            "run",
            "--rm",
            "--name",
            nom_conteneur,
            "-i",
            "--network",
            "none",
            "--user",
            "0:0",
            "--entrypoint",
            "python3",
        ]
        for montage in plan.get("montages", []):
            suffixe = ":ro" if montage.get("mode") == "ro" else ""
            commande += [
                "-v",
                f"{montage['hote']}:{montage['conteneur']}{suffixe}",
            ]
        commande += [image, "-", json.dumps(plan.get("actions", []))]
        try:
            processus = subprocess.run(
                commande,
                input=_SCRIPT_COPIE_CONTENEUR,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                env=env,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            # Le client Docker peut etre tue sans que le conteneur s'arrete :
            # on supprime le conteneur nomme avant de rendre la main.
            _supprimer_conteneur_docker(nom_conteneur, hote)
            raise RuntimeError(f"copie par conteneur impossible ({exc})") from None
        if processus.returncode != 0:
            detail = (processus.stderr or processus.stdout or "").strip()
            lignes = detail.splitlines()
            raise RuntimeError(
                "copie par conteneur impossible"
                + (
                    f" ({lignes[-1][:300]})"
                    if lignes
                    else f" (code {processus.returncode})"
                )
            )

    return executer


def _supprimer_conteneur_docker(nom, hote):
    """Supprime un conteneur de copie nomme, sans jamais lever."""
    if not nom:
        return
    env = os.environ.copy()
    if hote:
        env["DOCKER_HOST"] = hote
    try:
        subprocess.run(
            ["docker", "rm", "-f", nom],
            capture_output=True,
            timeout=30,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def _executeur_copie(config):
    if "executeur_copie" in config:
        return config["executeur_copie"]
    return _executeur_docker(config)


def _partager_lecture_hote(dossier, gid):
    for racine, _dossiers, fichiers in os.walk(dossier):
        os.chmod(racine, 0o755)
        if os.stat(racine).st_gid != gid:
            os.chown(racine, -1, gid)
        for nom in fichiers:
            if not nom.lower().endswith(
                (
                    ".db",
                    ".sqlite",
                    ".sqlite3",
                    ".db-wal",
                    ".db-shm",
                    ".db-journal",
                    ".sqlite-wal",
                    ".sqlite-shm",
                    ".sqlite-journal",
                    ".sqlite3-wal",
                    ".sqlite3-shm",
                    ".sqlite3-journal",
                )
            ):
                continue
            chemin = os.path.join(racine, nom)
            if os.path.islink(chemin) or not os.path.isfile(chemin):
                continue
            info = os.stat(chemin)
            os.chmod(chemin, (info.st_mode & 0o700) | 0o640)
            if info.st_gid != gid:
                os.chown(chemin, -1, gid)


def partager_bases_lecture(config):
    """Partage en lecture (groupe operateur, 0640) les bases des deux canaux.

    Le proprietaire app reste inchange : les conteneurs continuent d'ecrire
    leurs bases. Le canal arrete devient lisible par l'operateur pour
    recompler ses tables apres la bascule.
    """
    dossiers = []
    for dossier_canal, env_canal in (
        (config["dossier_source"], config["env_source"]),
        (config["dossier_cible"], config["env_cible"]),
    ):
        donnees = dossiers_donnees(dossier_canal, env_canal)
        for cle, _app, _defaut, base in DONNEES:
            if not base:
                continue
            chemin = os.path.abspath(donnees[cle])
            if os.path.isdir(chemin) and chemin not in dossiers:
                dossiers.append(chemin)
    if not dossiers:
        return
    gid = os.getgid()
    executeur = (
        config["executeur_copie"]
        if "executeur_copie" in config
        else _executeur_docker(config)
    )
    if executeur is not None:
        plan = {"actions": [], "montages": []}
        for index, dossier in enumerate(dossiers):
            conteneur = f"/bascule/partage/{index}"
            plan["montages"].append(
                {"hote": dossier, "conteneur": conteneur, "mode": "rw"}
            )
            plan["actions"].append(
                {"op": "partager_lecture", "dossier": conteneur, "gid": gid}
            )
        executeur(plan)
        return
    for dossier in dossiers:
        _partager_lecture_hote(dossier, gid)


def _controle_chemins_copie(donnees_source, donnees_cible):
    for cle, _app, _defaut, _base in DONNEES:
        src = donnees_source[cle]
        dst = donnees_cible[cle]
        if not os.path.isdir(src):
            continue
        if src == dst:
            raise RuntimeError(f"Chemin de données identique source/cible : {src}")


def _plan_copie(config, rollback_dir):
    """Plan de copie pour le conteneur : montages et operations."""
    source = dossiers_donnees(config["dossier_source"], config["env_source"])
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    _controle_chemins_copie(source, cible)
    os.makedirs(rollback_dir, exist_ok=True)
    montages = [{"hote": rollback_dir, "conteneur": "/bascule/rb", "mode": "rw"}]
    parents = {}
    actions = []
    absents = []
    index_source = 0
    for cle, _app, _defaut, _base in DONNEES:
        src = source[cle]
        dst = cible[cle]
        if not os.path.isdir(src):
            continue
        conteneur_source = f"/bascule/src/{index_source}"
        montages.append(
            {"hote": src, "conteneur": conteneur_source, "mode": "ro"}
        )
        index_source += 1
        parent = os.path.dirname(dst.rstrip("/")) or "/"
        if parent not in parents:
            os.makedirs(parent, exist_ok=True)
            conteneur_parent = f"/bascule/dst/{len(parents)}"
            montages.append(
                {"hote": parent, "conteneur": conteneur_parent, "mode": "rw"}
            )
            parents[parent] = conteneur_parent
        conteneur_cible = (
            f"{parents[parent]}/{os.path.basename(dst.rstrip('/'))}"
        )
        if os.path.isdir(dst):
            actions.append(
                {
                    "op": "copier_arbre",
                    "src": conteneur_cible,
                    "dst": f"/bascule/rb/{cle}",
                }
            )
            actions.append(
                {"op": "marquer", "path": f"/bascule/rb/{cle}.ok"}
            )
        else:
            absents.append(cle)
        actions.append(
            {
                "op": "copier_donnees",
                "src": conteneur_source,
                "dst": conteneur_cible,
            }
        )
    return {"actions": actions, "montages": montages}, absents


def copier_donnees(config, rollback_dir):
    """Copie source -> cible. Sauvegarde l'ancienne cible avant de l'écraser.

    Passage par un conteneur monté (root dans le conteneur, sans sudo) quand
    Docker et une image de la suite sont disponibles : lectures des fichiers
    0600 de l'utilisateur app et remplacement des dossiers appartenant aux
    conteneurs réussissent sans changer les droits sur l'hôte. Sinon copie
    hôte sans copystat ni copie de propriétaire (dossiers 0755, fichiers 0600).
    """
    source = dossiers_donnees(config["dossier_source"], config["env_source"])
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    _controle_chemins_copie(source, cible)
    executeur = _executeur_copie(config)
    if executeur is not None:
        plan, absents = _plan_copie(config, rollback_dir)
        for cle in absents:
            os.makedirs(rollback_dir, exist_ok=True)
            open(os.path.join(rollback_dir, cle + ".absent"), "w").close()
        if plan["actions"]:
            executeur(plan)
        return [
            cible[cle]
            for cle, _app, _defaut, _base in DONNEES
            if os.path.isdir(source[cle])
        ]
    copies = []
    for cle, _app, _defaut, _base in DONNEES:
        src = source[cle]
        dst = cible[cle]
        if not os.path.isdir(src):
            continue
        if os.path.isdir(dst):
            ancien = os.path.join(rollback_dir, cle)
            os.makedirs(os.path.dirname(ancien), exist_ok=True)
            _copier_arbre_hote(dst, ancien)
            marquer(os.path.join(rollback_dir, cle + ".ok"))
        else:
            os.makedirs(rollback_dir, exist_ok=True)
            open(os.path.join(rollback_dir, cle + ".absent"), "w").close()
        os.makedirs(dst, exist_ok=True)
        for nom in sorted(os.listdir(src)):
            _copier_element(
                os.path.join(src, nom),
                os.path.join(dst, nom),
                config=config,
            )
        copies.append(dst)
    return copies


def _plan_restauration(config, rollback_dir):
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    montages = [{"hote": rollback_dir, "conteneur": "/bascule/rb", "mode": "ro"}]
    parents = {}
    actions = []
    for cle, _app, _defaut, _base in DONNEES:
        dst = cible[cle]
        absent = os.path.isfile(os.path.join(rollback_dir, cle + ".absent"))
        sauvegarde_complete = os.path.isfile(
            os.path.join(rollback_dir, cle + ".ok")
        )
        ancien = os.path.join(rollback_dir, cle)
        if not absent and not sauvegarde_complete:
            continue
        parent = os.path.dirname(dst.rstrip("/")) or "/"
        os.makedirs(parent, exist_ok=True)
        if parent not in parents:
            conteneur_parent = f"/bascule/dst/{len(parents)}"
            montages.append(
                {"hote": parent, "conteneur": conteneur_parent, "mode": "rw"}
            )
            parents[parent] = conteneur_parent
        conteneur_cible = (
            f"{parents[parent]}/{os.path.basename(dst.rstrip('/'))}"
        )
        if absent:
            actions.append({"op": "supprimer", "path": conteneur_cible})
        else:
            actions.append(
                {
                    "op": "copier_arbre",
                    "src": f"/bascule/rb/{cle}",
                    "dst": conteneur_cible,
                }
            )
    return {"actions": actions, "montages": montages}


def restaurer_cible(config, rollback_dir):
    if not os.path.isdir(rollback_dir):
        return
    executeur = _executeur_copie(config)
    if executeur is not None:
        plan = _plan_restauration(config, rollback_dir)
        if plan["actions"]:
            executeur(plan)
        return
    cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    for cle, _app, _defaut, _base in DONNEES:
        ancien = os.path.join(rollback_dir, cle)
        dst = cible[cle]
        if os.path.isfile(os.path.join(rollback_dir, cle + ".absent")):
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            continue
        if not os.path.isfile(os.path.join(rollback_dir, cle + ".ok")):
            continue
        if not os.path.isdir(ancien):
            continue
        _copier_arbre_hote(ancien, dst)


def _liste_fichiers(dossier):
    """Fichiers d'un dossier (chemins relatifs POSIX), sans -wal/-shm."""
    if not os.path.isdir(dossier):
        return set()
    fichiers = set()
    for racine, _dossiers, noms in os.walk(dossier):
        for nom in noms:
            if nom.endswith(("-wal", "-shm")):
                continue
            relatif = os.path.relpath(os.path.join(racine, nom), dossier)
            fichiers.add(relatif.replace(os.sep, "/"))
    return fichiers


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


def reecrire_urls_fabhome(db_path, ports_source, ports_cible, config=None, app="fabhome"):
    if not os.path.isfile(db_path):
        return 0
    avant = _etat_compagnons_sqlite(db_path)

    def _preparer(conn):
        try:
            lignes = conn.execute("SELECT id, url FROM suite_apps").fetchall()
        except sqlite3.Error:
            return []
        requetes = []
        for identifiant, url in lignes:
            neuf = url or ""
            for nom_app in APPS:
                if nom_app in ports_source and nom_app in ports_cible:
                    neuf = neuf.replace(
                        f":{ports_source[nom_app]}", f":{ports_cible[nom_app]}"
                    )
            if neuf != (url or ""):
                requetes.append(
                    (
                        "UPDATE suite_apps SET url=? WHERE id=?",
                        (neuf, identifiant),
                    )
                )
        return requetes

    try:
        try:
            requetes = _lire_base_sqlite(
                db_path, _preparer, config=config, app=app
            )
        except sqlite3.Error:
            return 0
        if not requetes:
            return 0
        return ecrire_base_sqlite(db_path, requetes, config=config, app=app)
    finally:
        _nettoyer_compagnons_crees(db_path, avant)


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


# FabInventory exige une session admin sur toutes ses API : son manifeste
# repond 401 sans session. La page de connexion, publique, sert de sonde de
# demarrage (meme choix que smoke_test_apps.py et le healthcheck Docker).
SONDES_PUBLIQUES = modes.SONDES_PUBLIQUES


def verifier_apps(dossier_code, env, attente_sec=90):
    ports = ports_de(env)
    restants = {app: p for app, p in ports.items()}
    fin = time.time() + attente_sec
    reponses = {}
    while time.time() < fin and restants:
        for app, port in list(restants.items()):
            sonde = SONDES_PUBLIQUES.get(app)
            if sonde:
                url = f"http://{modes.LOOPBACK}:{port}{sonde}"
                try:
                    with urllib.request.urlopen(url, timeout=3) as reponse:
                        if reponse.status == 200:
                            reponses[app] = {"ok": True, "version": ""}
                            restants.pop(app, None)
                except Exception:
                    continue
                continue
            url = (
                f"http://{modes.LOOPBACK}:{port}"
                f"{modes.CHEMIN_MANIFESTE_SUITE}"
            )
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
        commande,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _commande_backup(source, scripts_dir, source_script_beta=False):
    if source_script_beta:
        return ["bash", os.path.join(scripts_dir, modes.SCRIPT_BETA), "backup"]
    return ["bash", os.path.join(scripts_dir, modes.SCRIPT_HELPER), "backup"]


def basculer(config, runner=None, verifieur=None):
    """Bascule protegee par un verrou et un etat reparable au relancement."""
    config = dict(config)
    racine = _racine_etat_bascule(config)
    verrou, occupe = _prendre_verrou_bascule(racine)
    if occupe:
        return _resultat_verrou_occupe()
    if verrou is None:
        return {
            "ok": False,
            "etape": "verrou",
            "message": "Verrou de bascule indisponible : rien n'a été modifié.",
            "journal": [],
        }
    try:
        chemin_etat = _etat_bascule_chemin(config)
        if os.path.isfile(chemin_etat):
            # Etat residuel (CLI ou relance) : annuler proprement la bascule
            # interrompue avant d'en demarrer une nouvelle.
            _relacher_verrou_bascule(verrou)
            verrou = None
            reparation = reparer(config, runner=runner)
            if not reparation.get("ok"):
                return reparation
            if (
                reparation.get("repaired")
                and reparation.get("canal") == config.get("cible")
            ):
                # La bascule precedente etait deja terminee : ne pas ecraser
                # la cible avec une nouvelle copie de la source.
                return reparation
            verrou, occupe = _prendre_verrou_bascule(racine)
            if occupe:
                return _resultat_verrou_occupe()
            if verrou is None:
                return {
                    "ok": False,
                    "etape": "verrou",
                    "message": "Verrou de bascule indisponible : rien n'a été modifié.",
                    "journal": [],
                }
        resultat = _executer_bascule(config, runner=runner, verifieur=verifieur)
    except BaseException:
        # Interruption brutale : l'etat reste sur le disque pour `reparer`.
        raise
    else:
        # Un preflight refuse ne doit pas effacer l'etat d'une bascule
        # precedente restee a moitie faite : il sera repare au relancement.
        if resultat.get("etape") != "preflight":
            _supprimer_etat_bascule(_etat_bascule_chemin(config))
        return resultat
    finally:
        if verrou is not None:
            _relacher_verrou_bascule(verrou)


def _executer_bascule(config, runner=None, verifieur=None):
    """Execute la bascule complete. Retourne un dict JSON-able."""
    runner = runner or _runner_par_defaut
    config = dict(config)
    config.setdefault("_executeurs_lecture", {})
    if verifieur is not None:
        config["verifieur"] = verifieur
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
        print(f"[bascule] {texte}", flush=True)

    print(
        "[bascule] progression: 24|preflight|Contrôles avant bascule en cours…",
        flush=True,
    )
    log("Contrôles avant bascule en cours…")
    etat_pre = preflight(config)
    if not etat_pre["ok"]:
        return {
            "ok": False,
            "etape": "preflight",
            "errors": etat_pre["errors"],
            "message": etat_pre.get("message", ""),
            "journal": journal,
        }
    fusion_active = bool(config.get("fusion_donnees")) and bool(
        (etat_pre.get("changements") or {}).get("donnees", {}).get(
            "fusion_proposee"
        )
    )
    etat_conteneurs = config.get("etat_conteneurs") or conteneurs_en_marche
    etats_initiaux = {}
    for nom in (source, cible):
        try:
            etats_initiaux[nom] = etat_conteneurs(config, nom)
        except Exception:  # pragma: no cover - filet si docker ne repond pas
            etats_initiaux[nom] = None

    etat_bascule = {
        "version": 1,
        "source": source,
        "cible": cible,
        "dossier_source": config["dossier_source"],
        "dossier_cible": config["dossier_cible"],
        "env_source_path": config.get("env_source_path", ""),
        "env_cible_path": config.get("env_cible_path", ""),
        "scripts_dir": scripts_dir,
        "marqueur": config.get("marqueur", ""),
        "fiche": config.get("fiche", ""),
        "racine_etat": _racine_etat_bascule(config),
        "rollback_dir": rollback_dir,
        "etats_initiaux": etats_initiaux,
        "etape": "preflight",
        "pid": os.getpid(),
        "debut": datetime.now().isoformat(timespec="seconds"),
        "maj": datetime.now().isoformat(timespec="seconds"),
    }
    chemin_etat = _etat_bascule_chemin(config)

    def marquer(etape, pourcentage=None, texte=""):
        etat_bascule["etape"] = etape
        etat_bascule["maj"] = datetime.now().isoformat(timespec="seconds")
        try:
            _ecrire_etat_bascule(chemin_etat, etat_bascule)
        except OSError:
            pass
        if pourcentage is not None:
            print(
                f"[bascule] progression: {pourcentage}|{etape}|{texte}",
                flush=True,
            )
            if texte:
                log(texte)

    marquer("preflight", 26, "Contrôles avant bascule terminés.")
    def arreter(nom, beta_cote):
        if beta_cote:
            cmd = ["bash", os.path.join(scripts_dir, modes.SCRIPT_BETA), "stop"]
        else:
            cmd = ["bash", os.path.join(scripts_dir, modes.SCRIPT_HELPER), "stop"]
        return runner(cmd)

    def demarrer(nom, beta_cote):
        if beta_cote:
            cmd = ["bash", os.path.join(scripts_dir, modes.SCRIPT_BETA), "start"]
        else:
            cmd = ["bash", os.path.join(scripts_dir, modes.SCRIPT_HELPER), "start"]
        return runner(cmd)

    def remettre_canaux():
        """Remet source et cible dans leur etat d'avant la bascule.

        Une source qui tournait est relancee ; une source arretee reste
        arretee. La cible retrouve aussi son etat : relancee si elle tournait
        avant la bascule, arretee sinon. Un etat inconnu (Docker muet) est
        traite comme actif pour ne jamais laisser un canal eteint.
        """
        if etats_initiaux.get(source) is False:
            log(f"retour: {source} reste arretee comme avant la bascule")
        else:
            try:
                code_retour, _ = demarrer(source, source_beta)
                log(f"retour source: code {code_retour}")
            except Exception as exc:  # pragma: no cover - filet
                log(f"retour source impossible: {exc}")
        if etats_initiaux.get(cible) is False:
            try:
                code_retour, _ = arreter(cible, cible_beta)
                log(f"retour cible arretee comme avant: code {code_retour}")
            except Exception as exc:  # pragma: no cover - filet
                log(f"retour: arret {cible} impossible: {exc}")
        else:
            try:
                code_retour, _ = demarrer(cible, cible_beta)
                log(f"retour cible: code {code_retour}")
            except Exception as exc:  # pragma: no cover - filet
                log(f"retour cible impossible: {exc}")

    def retour_arriere(
        restaurer=True, arreter_cible=False, nettoyer=False
    ):
        """Retour arriere commun : donnees puis etat des deux canaux."""
        if arreter_cible:
            try:
                arreter(cible, cible_beta)
                log(f"rollback: arret {cible}")
            except Exception as exc:
                log(f"rollback: arret cible impossible {exc}")
        if nettoyer:
            _nettoyer_conteneurs_bascule(config)
        if restaurer:
            restaurer_cible(config, rollback_dir)
        remettre_canaux()
        try:
            partager_bases_lecture(config)
        except Exception as exc:  # pragma: no cover - filet de retour arriere
            log(f"rollback: partage en lecture des bases impossible: {exc}")

    # 1. Sauvegardes automatiques des deux côtés avant toute écriture.
    # Une version arrêtée n'a pas de conteneur pour relire les fichiers 0600
    # de l'utilisateur app : elle est démarrée le temps de sa sauvegarde. Si
    # cette sauvegarde échoue, ce qui a été démarré est arrêté de nouveau et
    # rien n'a été modifié.
    auto_demarrees = []
    marquer("sauvegarde", 32, "Sauvegarde automatique des deux versions…")
    for nom, beta_cote in ((source, source_beta), (cible, cible_beta)):
        deja_en_marche = etats_initiaux.get(nom)
        if deja_en_marche is not True:
            code_start, sortie_start = demarrer(nom, beta_cote)
            log(f"demarrage {nom} pour sauvegarde: code {code_start}")
            if code_start != 0:
                for canal, canal_beta in reversed(auto_demarrees):
                    code_stop, _ = arreter(canal, canal_beta)
                    log(f"arret {canal} apres echec sauvegarde: code {code_stop}")
                return {
                    "ok": False,
                    "etape": "sauvegarde",
                    "message": (
                        f"La sauvegarde automatique de {NOM_CHANNEL[nom]} n'a pas pu être faite : "
                        f"{NOM_CHANNEL[nom]} n'a pas démarré. Rien n'a été modifié."
                    ),
                    "detail": "\n".join((sortie_start or "").splitlines()[-3:]),
                    "journal": journal,
                }
            auto_demarrees.append((nom, beta_cote))
        commande = _commande_backup(nom, scripts_dir, source_script_beta=beta_cote)
        code, sortie = runner(commande)
        log(f"backup {nom}: code {code}")
        if code != 0:
            for canal, canal_beta in reversed(auto_demarrees):
                code_stop, _ = arreter(canal, canal_beta)
                log(f"arret {canal} apres echec sauvegarde: code {code_stop}")
            return {
                "ok": False,
                "etape": "sauvegarde",
                "message": f"La sauvegarde {NOM_CHANNEL[nom]} a échoué ; rien n'a été modifié.",
                "detail": "\n".join((sortie or "").splitlines()[-3:]),
                "journal": journal,
            }

    marquer("arret", 45, "Sauvegardes terminées. Arrêt de la version de départ…")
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
        remettre_canaux()
        return {
            "ok": False,
            "etape": "arret_cible",
            "message": (
                f"L'arrêt de {NOM_CHANNEL[cible]} avant copie a échoué ; "
                "aucune donnée n'a été copiée et les deux canaux ont été "
                "remis dans leur état d'avant la bascule."
            ),
            "detail": "\n".join((sortie_cible or "").splitlines()[-3:]),
            "journal": journal,
        }

    marquer("preparation_copie", 50, "Version de départ arrêtée. Préparation de la copie…")
    # 3. Compteurs et empreintes de la source avant copie.
    donnees_source = dossiers_donnees(config["dossier_source"], config["env_source"])
    donnees_cible_avant = dossiers_donnees(
        config["dossier_cible"], config["env_cible"]
    )
    compteurs_avant = {}
    unions_attendues = {}
    fichiers_avant = {}
    module_empreintes = _charger_module_empreintes(config)
    empreintes_avant = None
    if module_empreintes is None:
        remettre_canaux()
        return {
            "ok": False,
            "etape": "empreintes",
            "message": (
                "La bascule s'est arrêtée avant toute copie : le module "
                "empreintes_bases.py est introuvable. Envoie les modules de "
                "bascule depuis le lanceur ou vérifie scripts_dir, puis relance."
            ),
            "journal": journal,
        }
    else:
        try:
            empreintes_avant = _relever_empreintes(
                config, module_empreintes, config["dossier_source"], config["env_source"]
            )
        except Exception as exc:
            remettre_canaux()
            return {
                "ok": False,
                "etape": "empreintes",
                "message": (
                    "La bascule s'est arrêtée avant toute copie : les empreintes "
                    "des bases source n'ont pas pu être relevées. "
                    + str(exc)
                ),
                "detail": str(exc),
                "journal": journal,
            }
    try:
        for cle, app_dossier, _defaut, _base in DONNEES:
            app = app_dossier.lower()
            if not _base:
                fichiers_avant[cle] = _liste_fichiers(donnees_source[cle])
            for base in _bases(donnees_source[cle], app):
                nom_base = os.path.basename(base)
                compteurs_avant[(app, nom_base)] = compteurs_tables(
                    base, config=config, app=app
                )
                if fusion_active:
                    cible_base = os.path.join(
                        donnees_cible_avant[cle], nom_base
                    )
                    if os.path.isfile(cible_base):
                        unions_attendues[(app, nom_base)] = compter_union_bases(
                            base, cible_base, config=config, app=app
                        )
    except Exception as exc:
        log(f"lecture des compteurs source impossible: {exc}")
        remettre_canaux()
        return {
            "ok": False,
            "etape": "compteurs_source",
            "message": (
                "La lecture des compteurs de la source a échoué ; aucune donnée "
                "n'a été copiée et les deux canaux ont été remis dans leur état "
                "d'avant la bascule."
            ),
            "detail": str(exc)[:300],
            "journal": journal,
        }

    marquer("copie", 55, "Copie des données et sauvegarde de la cible…")
    try:
        copier_donnees(config, rollback_dir)
        log("copie des donnees terminee")
    except Exception as exc:
        retour_arriere(restaurer=True, nettoyer=True)
        return {
            "ok": False,
            "etape": "copie",
            "message": "La copie des données a échoué ; les données de la cible ont été restaurées et les deux canaux remis dans leur état d'avant la bascule.",
            "detail": str(exc)[:300],
            "journal": journal,
        }

    resultats_fusion = []
    avertissements_fusion = []
    if fusion_active:
        marquer(
            "fusion",
            62,
            "Copie terminée. Fusion des données des deux versions…",
        )
        try:
            resultats_fusion = fusionner_donnees(
                config, rollback_dir, journal=None, log=log
            )
            for resultat_fusion in resultats_fusion:
                cle_fusion = (
                    str(resultat_fusion.get("app") or "").lower(),
                    resultat_fusion.get("base"),
                )
                attendus = resultat_fusion.get("attendus")
                if isinstance(attendus, dict):
                    # Le total attendu est l'union par table, moins les
                    # lignes en conflit avec la version de la cible.
                    unions_attendues[cle_fusion] = {
                        table: int(nombre)
                        for table, nombre in attendus.items()
                    }
            conflits_fusion = sum(
                int(r.get("conflits") or 0) for r in resultats_fusion
            )
            if conflits_fusion:
                details_conflits = []
                for resultat_fusion in resultats_fusion:
                    tables_conflit = [
                        f"{d['table']} ({d['conflits']})"
                        for d in resultat_fusion.get("details", [])
                        if int(d.get("conflits") or 0)
                    ]
                    if tables_conflit:
                        details_conflits.append(
                            f"{resultat_fusion.get('base')} : "
                            + ", ".join(tables_conflit)
                        )
                note = (
                    f"Fusion : {conflits_fusion} conflit(s) conservé(s) avec "
                    "la version de la cible"
                    + (
                        f" ({' ; '.join(details_conflits)})."
                        if details_conflits
                        else "."
                    )
                )
                avertissements_fusion.append(note)
                log("avertissement: " + note)
            log(
                f"fusion des donnees terminee: "
                f"{len(resultats_fusion)} base(s), "
                f"{conflits_fusion} conflit(s)"
            )
        except Exception as exc:
            retour_arriere(restaurer=True, nettoyer=True)
            return {
                "ok": False,
                "etape": "fusion",
                "message": (
                    "La fusion des données a échoué ; rien n'a été ajouté "
                    "et les données d'avant la bascule ont été restaurées. "
                    "Les deux canaux ont été remis dans leur état d'avant la bascule."
                ),
                "detail": str(exc)[:300],
                "journal": journal,
            }

    # Réécriture des tuiles FabHome vers les ports de la cible.
    donnees_cible = dossiers_donnees(config["dossier_cible"], config["env_cible"])
    ports_source = ports_de(config["env_source"])
    ports_cible = ports_de(config["env_cible"])
    base_fabhome = os.path.join(donnees_cible["FABHOME_DATA_PATH"], "fabhome.db")
    try:
        reecrire_urls_fabhome(
            base_fabhome, ports_source, ports_cible, config=config, app="fabhome"
        )
    except Exception as exc:
        log(f"urls FabHome non ajustees: {exc}")

    marquer("demarrage", 70, "Données copiées. Démarrage de la version cible…")
    # 4. Démarrage de la cible.
    code, sortie = demarrer(cible, cible_beta)
    log(f"demarrage {cible}: code {code}")
    if code != 0:
        retour_arriere(restaurer=True, arreter_cible=True)
        return {
            "ok": False,
            "etape": "demarrage_cible",
            "message": f"{NOM_CHANNEL[cible]} n'a pas démarré ; ses données d'avant ont été restaurées et les deux canaux remis dans leur état d'avant la bascule.",
            "detail": "\n".join((sortie or "").splitlines()[-3:]),
            "journal": journal,
        }

    marquer("verification", 80, "Version cible démarrée. Vérification des applications et des données…")
    # 5. Vérifications après démarrage. Les applications attendues d'abord :
    # leurs migrations doivent avoir fini avant de lire les schémas.
    verifieur = config.get("verifieur") or verifier_apps
    try:
        reponses = verifieur(config["dossier_cible"], config["env_cible"])
    except Exception as exc:
        reponses = {app: {"ok": False, "error": str(exc)} for app in APPS}
    erreurs = []
    avertissements = list(avertissements_fusion)
    for app, reponse in (reponses or {}).items():
        if not reponse.get("ok"):
            erreurs.append(f"{NOMS.get(app, app)} : {reponse.get('error', 'vérification en échec')}")
    for app in APPS:
        icone_ok = etat_pre["apps"].get(app, {}).get("integrite", True)
        if not icone_ok:
            erreurs.append(f"{NOMS[app]} : base source abîmée")
    # Bases des deux canaux : lisibles par l'operateur (groupe commun, 0640)
    # sans changer le proprietaire app qui doit continuer a ecrire.
    try:
        partager_bases_lecture(config)
    except Exception as exc:
        erreurs.append(
            "Partage en lecture des bases impossible après la bascule "
            f"({exc}). Vérifie Docker et relance la bascule."
        )
    # Fichiers uploads/icônes : chaque fichier attendu (celui de la source
    # avant copie) doit être présent dans la cible. Un fichier déjà présent
    # dans la cible et conservé est signalé, sans annuler la bascule.
    try:
        for cle, attendus in fichiers_avant.items():
            presents = _liste_fichiers(donnees_cible[cle])
            manquants = sorted(attendus - presents)
            if manquants:
                erreurs.append(
                    f"{cle} : {len(manquants)} fichier(s) attendu(s) absent(s) "
                    f"après copie ({', '.join(manquants[:3])})"
                )
            en_plus = sorted(presents - attendus)
            if en_plus:
                note = (
                    f"{cle} : {len(en_plus)} fichier(s) en plus dans la cible, "
                    f"conservé(s) ({', '.join(en_plus[:3])})"
                )
                avertissements.append(note)
                log("avertissement: " + note)
        # Schéma accepté et compteurs conservés.
        for cle, app_dossier, _defaut, _base in DONNEES:
            if not _base:
                continue
            app = app_dossier.lower()
            for base in _bases(donnees_cible[cle], app):
                try:
                    ok, detail = integrite(base, config=config, app=app)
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
                            structure_base(ancienne, config=config, app=app),
                            structure_base(base, config=config, app=app),
                        )
                        for raison in raisons:
                            erreurs.append(
                                f"{NOMS[app]} : la version cible ne peut pas utiliser "
                                f"la base ({raison})"
                            )
                    cle_base = (app, os.path.basename(base))
                    attendu_union = unions_attendues.get(cle_base) if fusion_active else None
                    avant = compteurs_avant.get(cle_base)
                    reference = attendu_union if attendu_union is not None else avant
                    if reference is not None:
                        apres = compteurs_tables(base, config=config, app=app)
                        for table, nombre in reference.items():
                            if table in TABLES_VOLATILES:
                                if int(apres.get(table, 0)) != int(nombre):
                                    note = (
                                        f"{NOMS[app]} : {table} est un cache "
                                        f"volatil ({apres.get(table, 0)} ligne(s) "
                                        f"au lieu de {nombre} après démarrage), "
                                        "écart toléré."
                                    )
                                    avertissements.append(note)
                                    log("avertissement: " + note)
                                continue
                            if table not in apres:
                                erreurs.append(
                                    f"{NOMS[app]} : la table {table} a disparu après la bascule"
                                )
                            elif apres[table] < nombre:
                                if attendu_union is not None:
                                    erreurs.append(
                                        f"{NOMS[app]} : la table {table} a "
                                        f"{apres[table]} lignes au lieu de {nombre} "
                                        "(total attendu après fusion)"
                                    )
                                else:
                                    erreurs.append(
                                        f"{NOMS[app]} : la table {table} a {apres[table]} "
                                        f"lignes au lieu de {nombre}"
                                    )
                            elif apres[table] > nombre:
                                # Une migration de la version cible peut ajouter
                                # des lignes de reference (ex. widgets FabBoard) :
                                # on compare a la reference et on accepte l'ajout.
                                source_reference = (
                                    "le total attendu après fusion"
                                    if attendu_union is not None
                                    else "la source"
                                )
                                note = (
                                    f"{NOMS[app]} : la table {table} a "
                                    f"{apres[table]} lignes contre {nombre} dans "
                                    f"{source_reference} (lignes ajoutées par la version cible)"
                                )
                                avertissements.append(note)
                                log("avertissement: " + note)
                except Exception as exc:
                    log(
                        f"verification {app} {os.path.basename(base)} impossible: {exc}"
                    )
                    erreurs.append(
                        f"{NOMS[app]} : vérification de la base "
                        f"{os.path.basename(base)} impossible ({exc})"
                    )
        if empreintes_avant is not None and module_empreintes is not None:
            try:
                empreintes_apres = _relever_empreintes(
                    config,
                    module_empreintes,
                    config["dossier_cible"],
                    config["env_cible"],
                )
                erreurs_empreintes, avert_empreintes = comparer_empreintes_bascule(
                    empreintes_avant,
                    empreintes_apres,
                    tables_sans_digest={("FabHome/fabhome.db", "suite_apps")},
                    verifier_contenu=not fusion_active,
                )
                erreurs.extend(erreurs_empreintes)
                for note in avert_empreintes:
                    avertissements.append(note)
                    log("avertissement: " + note)
            except Exception as exc:
                note = (
                    "Empreintes des bases cible non relevées après démarrage "
                    f"({exc})."
                )
                erreurs.append(note)
                log("erreur: " + note)
    except Exception as exc:
        log(f"verification apres demarrage impossible: {exc}")
        erreurs.append(f"Vérification après démarrage impossible : {exc}")
    if erreurs:
        # Retour arrière : arrêt de la cible, restauration de ses données,
        # puis remise des deux canaux dans leur état d'avant la bascule.
        retour_arriere(
            restaurer=True, arreter_cible=True, nettoyer=True
        )
        raison = erreurs[0]
        return {
            "ok": False,
            "etape": "verification",
            "errors": erreurs,
            "message": (
                f"La bascule a été annulée : {raison}. "
                f"Les données de {NOM_CHANNEL[cible]} d'avant la bascule ont été "
                "restaurées et les deux canaux remis dans leur état d'avant la "
                "bascule. Aucune donnée n'est perdue."
            ),
            "rollback_dir": rollback_dir,
            "journal": journal,
        }

    marquer("finalisation", 95, "Vérifications réussies. Enregistrement de la version active…")
    marqueur = config.get("marqueur")
    if marqueur:
        try:
            os.makedirs(os.path.dirname(marqueur), exist_ok=True)
            with open(marqueur, "w", encoding="utf-8") as handle:
                handle.write(cible + "\n")
        except OSError as exc:
            log(f"marqueur non ecrit: {exc}")

    fiche_path = str(config.get("fiche") or "").strip()
    if not fiche_path and marqueur:
        fiche_path = os.path.join(
            os.path.dirname(marqueur), modes.FICHIER_FICHE_INSTALLATION
        )
    if fiche_path:
        try:
            outils_path = ""
            scripts_dir = str(config.get("scripts_dir") or "").strip()
            if scripts_dir:
                candidat = os.path.join(scripts_dir, modes.FICHIER_OUTILS)
                if os.path.isfile(candidat):
                    outils_path = candidat
            outils = fiche_mod.lire_outils(
                fiche_mod.chemin_outils(
                    config.get("env_cible_path") or "", outils_path
                )
            )
            fiche = fiche_mod.construire_fiche(
                config.get("env_cible") or {},
                config.get("dossier_cible") or "",
                cible,
                outils=outils,
            )
            fiche_mod.ecrire_fiche(fiche, fiche_path)
            log(f"fiche d'etat ecrite: {fiche_path}")
        except Exception as exc:
            log(f"fiche d'etat non ecrite: {exc}")

    message = (
        f"{NOM_CHANNEL[cible]} est maintenant la version active. "
        f"Les données de {NOM_CHANNEL[source]} sont conservées intactes pour le retour."
    )
    if avertissements:
        message += " Remarque : " + " ; ".join(avertissements) + "."
    return {
        "ok": True,
        "etape": "termine",
        "canal": cible,
        "message": message,
        "avertissements": avertissements,
        "backups": "sauvegardes automatiques des deux versions avant bascule",
        "rollback_dir": rollback_dir,
        "journal": journal,
    }


NOM_CHANNEL = {"stable": "la stable", "beta": "la bêta"}


def _commande_service(scripts_dir, action, beta_cote):
    if beta_cote:
        script = os.path.join(scripts_dir, modes.SCRIPT_BETA)
    else:
        script = os.path.join(scripts_dir, modes.SCRIPT_HELPER)
    return ["bash", script, action]


def _nettoyer_conteneurs_bascule(config):
    """Retire un eventuel conteneur de copie reste apres une interruption."""
    hote = _hote_docker(config)
    sortie = _executer_docker(
        ["ps", "-aq", "--filter", "name=fabsuite-bascule-copie-"],
        hote,
        timeout=10,
    )
    if not sortie:
        return
    for identifiant in sortie.split():
        if identifiant:
            _executer_docker(["rm", "-f", identifiant], hote, timeout=60)


def _canal_actif_marqueur(etat):
    marqueur = str(etat.get("marqueur") or "").strip()
    if marqueur:
        try:
            with open(marqueur, encoding="utf-8", errors="replace") as handle:
                canal = handle.read().strip().lower()
            if canal in ("stable", "beta"):
                return canal
        except OSError:
            pass
    fiche = str(etat.get("fiche") or "").strip()
    if fiche:
        try:
            with open(fiche, encoding="utf-8", errors="replace") as handle:
                canal = str(json.load(handle).get("channel") or "").strip().lower()
            if canal in ("stable", "beta"):
                return canal
        except (OSError, ValueError, AttributeError):
            pass
    return ""


def reparer(config, runner=None):
    """Annule proprement une bascule interrompue et relance la source.

    Sans etat de bascule, ne fait rien. Si le marqueur indique deja la cible,
    la bascule etait terminee : seul l'etat residuel est efface. Sinon, la
    cible est arretee, ses donnees sont restaurees depuis les sauvegardes
    completes, puis la source est relancee.
    """
    runner = runner or _runner_par_defaut
    config = dict(config)
    racine = _racine_etat_bascule(config)
    verrou, occupe = _prendre_verrou_bascule(racine)
    if occupe:
        return _resultat_verrou_occupe()
    if verrou is None:
        return {
            "ok": False,
            "etape": "verrou",
            "message": "Verrou de bascule indisponible : rien n'a été modifié.",
            "journal": [],
        }
    chemin_etat = _etat_bascule_chemin(config)
    try:
        etat = _lire_etat_bascule(chemin_etat)
        if not etat:
            return {
                "ok": True,
                "etape": "rien_a_reparer",
                "repaired": False,
                "message": "Aucune bascule interrompue à réparer.",
            }
        source = str(etat.get("source") or "")
        cible = str(etat.get("cible") or "")
        if source not in ("stable", "beta") or cible not in ("stable", "beta"):
            return {
                "ok": False,
                "etape": "reparer",
                "message": "État de bascule illisible : réparation impossible.",
                "journal": [],
            }
        actif = _canal_actif_marqueur(etat)
        if actif == cible:
            _supprimer_etat_bascule(chemin_etat)
            return {
                "ok": True,
                "etape": "reparer",
                "repaired": True,
                "canal": cible,
                "message": "La bascule était déjà terminée : l'état résiduel a été nettoyé.",
                "journal": [],
            }

        def lire_env(chemin):
            try:
                with open(chemin, encoding="utf-8", errors="replace") as handle:
                    return parse_env(handle.read())
            except OSError:
                return {}

        config_reparation = {
            "source": source,
            "cible": cible,
            "dossier_source": etat.get("dossier_source", ""),
            "dossier_cible": etat.get("dossier_cible", ""),
            "env_source": lire_env(str(etat.get("env_source_path") or "")),
            "env_cible": lire_env(str(etat.get("env_cible_path") or "")),
            "scripts_dir": etat.get("scripts_dir") or config.get("scripts_dir", ""),
            "marqueur": etat.get("marqueur", ""),
            "fiche": etat.get("fiche", ""),
            "racine_etat": racine,
            "rollback_dir": etat.get("rollback_dir", ""),
        }
        etats_initiaux = etat.get("etats_initiaux") or {}
        journal = []

        def log(texte):
            journal.append(texte)
            print(f"[bascule] {texte}", flush=True)

        log(f"Bascule interrompue détectée (étape {etat.get('etape', 'inconnue')}) : retour à {NOM_CHANNEL[source]}.")
        scripts_dir = str(config_reparation["scripts_dir"] or "")
        rollback_dir = str(config_reparation["rollback_dir"] or "")
        try:
            code, sortie = runner(
                _commande_service(scripts_dir, "stop", cible == "beta")
            )
            log(f"reparation: arret {cible}: code {code}")
            if code != 0:
                raise RuntimeError(
                    (sortie or "").strip().splitlines()[-1][:300]
                    if (sortie or "").strip()
                    else f"arrêt de {NOM_CHANNEL[cible]} impossible (code {code})"
                )
            _nettoyer_conteneurs_bascule(config_reparation)
            if rollback_dir:
                restaurer_cible(config_reparation, rollback_dir)
                log("reparation: donnees de la cible restaurees")
            for canal in (source, cible):
                if etats_initiaux.get(canal) is False:
                    log(
                        f"reparation: {canal} reste arrete comme avant la bascule"
                    )
                    continue
                code, sortie = runner(
                    _commande_service(scripts_dir, "start", canal == "beta")
                )
                log(f"reparation: demarrage {canal}: code {code}")
                if code != 0:
                    raise RuntimeError(
                        (sortie or "").strip().splitlines()[-1][:300]
                        if (sortie or "").strip()
                        else f"démarrage de {NOM_CHANNEL[canal]} impossible (code {code})"
                    )
        except Exception as exc:
            return {
                "ok": False,
                "etape": "reparer",
                "message": (
                    "La bascule interrompue n'a pas pu être annulée. "
                    "L'état est conservé pour réessayer ; vérifie le journal."
                ),
                "detail": str(exc)[:300],
                "journal": journal,
            }
        _supprimer_etat_bascule(chemin_etat)
        return {
            "ok": True,
            "etape": "reparer",
            "repaired": True,
            "canal": source,
            "message": (
                f"Une bascule interrompue a été annulée : {NOM_CHANNEL[cible]} "
                "a été arrêtée et ses données d'avant restaurées, puis les deux "
                "canaux ont été remis dans leur état d'avant la bascule."
            ),
            "journal": journal,
        }
    finally:
        _relacher_verrou_bascule(verrou)


def _sortie(resultat):
    print("[bascule] JSON: " + json.dumps(resultat, ensure_ascii=False))
    return 0 if resultat.get("ok") else 1


def main(argv=None):
    parseur = argparse.ArgumentParser(description="Bascule stable <-> bêta FabLab Suite")
    parseur.add_argument("action", choices=["preflight", "basculer", "reparer"])
    parseur.add_argument("--source", choices=["stable", "beta"], default="")
    parseur.add_argument("--cible", choices=["stable", "beta"], default="")
    parseur.add_argument("--dossier-source", default="")
    parseur.add_argument("--dossier-cible", default="")
    parseur.add_argument("--env-source", default="")
    parseur.add_argument("--env-cible", default="")
    parseur.add_argument("--scripts-dir", default="")
    parseur.add_argument("--marqueur", default="")
    parseur.add_argument("--fiche", default="")
    parseur.add_argument("--racine-etat", default="")
    parseur.add_argument("--sans-http", action="store_true")
    parseur.add_argument(
        "--fusion-donnees",
        action="store_true",
        help="Après la copie, fusionner les lignes de l'autre jeu de données",
    )
    args = parseur.parse_args(argv)

    if args.action in ("preflight", "basculer"):
        manquants = [
            option
            for option, valeur in (
                ("--source", args.source),
                ("--cible", args.cible),
                ("--dossier-source", args.dossier_source),
                ("--dossier-cible", args.dossier_cible),
                ("--env-source", args.env_source),
                ("--env-cible", args.env_cible),
                ("--scripts-dir", args.scripts_dir),
            )
            if not valeur
        ]
        if manquants:
            parseur.error("arguments requis : " + ", ".join(manquants))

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
        "fiche": args.fiche,
        "racine_etat": args.racine_etat,
        "fusion_donnees": bool(args.fusion_donnees),
    }
    if args.action == "reparer":
        return _sortie(reparer(config))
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
