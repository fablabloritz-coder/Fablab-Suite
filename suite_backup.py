"""Snapshot horodate des donnees de la FabLab Suite.

Le snapshot est une copie `tar.gz` par application et par volume (base SQLite,
configuration, uploads), rangee dans un dossier horodate avec un manifeste
JSON. Une source absente est un avertissement (application pas encore
installee) ; en revanche une base SQLite archivee qui ne passe pas
`PRAGMA integrity_check` invalide tout le snapshot.

Le marqueur `snapshot.ok` n'est ecrit qu'apres toutes les verifications : sa
presence signifie que chaque archive a ete relue et que chaque base SQLite
capturee est saine. Le helper `fabsuite-ubuntu.sh backup` resout les chemins
(reutilises de `check-data-safety`) et appelle ce module.

Usage direct :
    python3 suite_backup.py snapshot --dest ~/backup-fabsuite \
        --source "Fabtrack|data|/srv/fablab-suite/Fabtrack/docker-data/data" \
        --retention-count 7
    python3 suite_backup.py list --dest ~/backup-fabsuite    # path|status|date
    python3 suite_backup.py volumes --snapshot <dossier>      # App/role|taille
    python3 suite_backup.py verify --snapshot <dossier>
    python3 suite_backup.py verify --dest ~/backup-fabsuite --all
    python3 suite_backup.py restore --snapshot <dossier> --dest <dossier vide>
    python3 suite_backup.py restore --snapshot <dossier> --dest <dossier vide> \
        --source Fabtrack/data --source Fabtrack/uploads
    python3 suite_backup.py copy --dest ~/backup-fabsuite --target /media/sauvegardes
    python3 suite_backup.py drill --dest ~/backup-fabsuite
    python3 suite_backup.py report --dest ~/backup-fabsuite [--target /media/sauvegardes]
    python3 suite_backup.py stale --dest ~/backup-fabsuite

Apres un snapshot valide, la retention supprime les snapshots hors quota
(nombre via `FABSUITE_BACKUP_RETENTION_COUNT`, ou age via
`FABSUITE_BACKUP_RETENTION_DAYS`) sans jamais toucher au dernier valide.

`restore` verifie le manifeste, son empreinte dans `snapshot.ok` et chaque
archive (sha256, lisibilite, chemins) avant d'extraire dans une destination
vide. Un snapshot invalide, une archive alteree ou un membre hors destination
sont refuses sans rien ecrire.

`verify` relit un snapshot sans rien ecrire : manifeste, marqueur, sha256 et
contenu de chaque archive (chemins, lisibilite, integrite SQLite). `--all`
controle tous les snapshots dates du dossier `--dest` et sort en 2 si l'un
d'entre eux est invalide, pour detecter une degradation avant un restore.

Pour une base SQLite dont le WAL est ecrit par un conteneur, la lecture hote
peut etre refusee (le `-shm` appartient a l'utilisateur de l'application). Le
module tente alors un snapshot SQLite dans le conteneur, sur un fichier
temporaire du volume, puis le recupere cote hote. Une copie brute sans WAL ne
peut jamais rendre un snapshot valide.

`copy` recopie le dernier snapshot valide (ou `--snapshot`) vers un dossier
cible hors-site (disque externe, NAS monte). La source est verifiee avant la
copie, chaque fichier est recopie puis revalide (sha256, marqueur, archives)
dans un dossier temporaire renomme seulement a la fin : une copie partielle
ne porte jamais le nom du snapshot. Une copie deja presente et identique est
signalee sans etre refaite ; la retention s'applique ensuite sur la cible.

`drill` restaure le snapshot dans un staging temporaire, verifie les bases
extraites puis supprime le staging : c'est la repetition reelle d'une
restauration, sans toucher aux donnees en service.

`report` resume le dossier (nombre de snapshots, dernier valide et son age,
volume, etat de la copie hors-site) sans rien modifier. `stale` pose le
marqueur `backup-stale` quand le dernier snapshot valide depasse
`FABSUITE_BACKUP_MAX_AGE_DAYS` jours (defaut 7), et le retire des qu'un
snapshot frais existe.


Par defaut tous les volumes du snapshot sont restaures. `--source APP|ROLE`
(repetable) restreint la restauration aux volumes demandes (ou `APP/ROLE`) :
les controles du snapshot restent identiques, chaque archive retenue est
verifiee comme en restauration complete, et une selection absente du manifeste
refuse toute la restauration.

Sortie : 0 si les snapshots verifies sont valides (ou la restauration
reussie), 3 si un snapshot existant est degrade (manifeste, marqueur, sha256,
archive ou base SQLite), 4 si la sauvegarde est perimee (`stale`), 2 si
l'operation ne peut pas s'executer (arguments, dossier sans snapshot, module
ancien).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - la cible est Linux
    fcntl = None

# Detail imprime par `drill` (volumes restaures, bases verifiees).
# `fabsuite-ubuntu.sh` refuse un module qui ne le fournit pas : le GUI envoie
# alors sa version courante avant de relancer le test de restauration.
DRILL_DETAIL_VERSION = 1
FORMAT_VERSION = 1
# Code de sortie reserve aux snapshots reellement degrades (3), pour distinguer
# une verification impossible (2 : arguments, dossier vide, module ancien).
EXIT_SNAPSHOT_DEGRADE = 3
# Sauvegarde perimee (4) : aucun snapshot valide assez recent, distinct d'un
# snapshot degrade et d'une verification impossible.
EXIT_SAUVEGARDE_PERIMEE = 4
# Age au-dela duquel `stale` signale la sauvegarde comme perimee. Meme seuil
# que la ligne « Dernier snapshot valide » du GUI.
AGE_MAX_DEFAUT_JOURS = 7
SQLITE_MAGIC = b"SQLite format 3\x00"
NOM_VALIDE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
NOM_CONTENEUR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
NOM_SNAPSHOT = re.compile(r"^suite-(\d{4}-\d{2}-\d{2}-\d{6})(?:-[A-Za-z0-9._-]+)?$")
# Les snapshots invalides sont deplaces ici, jamais supprimes. `_snapshots`
# n'explore que les dossiers directs : `verify --all` et `report` ignorent
# donc naturellement ce sous-dossier.
DOSSIER_INVALIDES = "invalides"
RETENTION_COUNT_DEFAUT = 7
RETENTION_DAYS_DEFAUT = 0
# Marge minimale exigee en plus de la taille estimee : une archive peut grossir
# (compression, fichiers ajoutes pendant la copie) et le disque ne doit pas
# tomber a zero pendant l'ecriture du snapshot.
ESPACE_LIBRE_MIN = 64 * 1024 * 1024
# Un demon Docker bloque ne doit jamais immobiliser un timer ou un update.
DELAI_DOCKER_COURT = 60
DELAI_DOCKER_ARCHIVE = 3600
# Identite utilisee dans le conteneur pour les seules lectures de sauvegarde.
# Le proprietaire du dossier hote n'est pas un indice fiable : les dossiers
# des apps appartiennent souvent a l'operateur (uid 1000) alors que les
# fichiers 0600 crees par les conteneurs appartiennent a l'uid 100. Le uid 0
# du conteneur lit tous les fichiers sans chmod, sans chown et sans sudo cote
# hote ; il ne sert jamais a ecrire dans les donnees (sauf le temporaire
# SQLite, supprime aussitot, dans le volume de l'application).
_UTILISATEUR_LECTURE_CONTENEUR = "0:0"

# Nom exact des copies de securite ecrites par `suite_admin.py` avant une
# reinitialisation : `<fichier>.bak-AAAAMMJJ-HHMMSS`, avec `-N` en cas de
# collision dans la meme seconde. Le motif reste strict : un fichier de
# donnees dont le nom contient `.bak-` par hasard (piece jointe, modele) ne
# doit jamais etre ecarte d'un snapshot.
MOTIF_COPIE_RESTAURATION = re.compile(r"\.bak-\d{8}-\d{6}(?:-\d+)?$")


def est_copie_restauration(nom) -> bool:
    """Vrai pour un reste `.bak-*` d'une reinitialisation de mot de passe.

    Ces copies sont ecrites par `suite_admin.py` en root et peuvent rester en
    root:root 0600 : l'operateur ne peut pas les lire. Elles ne font pas
    partie des donnees de l'application et ne doivent jamais invalider un
    snapshot ; elles sont ignorees avec un avertissement.
    """
    return bool(MOTIF_COPIE_RESTAURATION.search(Path(nom).name))


# Script execute dans le conteneur par `docker exec --user 0:0`. Il relit
# la source avec l'identite privilegiee du conteneur (lecture seule, quels
# que soient les proprietaires du dossier et des fichiers) et emet une
# archive tar.gz sur stdout. Les bases SQLite passent par l'API backup, comme
# la lecture locale, pour inclure le WAL sans capturer un etat incoherent.
_SCRIPT_LECTURE_CONTENEUR = r'''
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

SQLITE_MAGIC = b"SQLite format 3\x00"
EXTENSIONS = {".db", ".sqlite", ".sqlite3", ".fabtrack"}
MOTIF_COPIE_RESTAURATION = re.compile(r"\.bak-\d{8}-\d{6}(?:-\d+)?$")


def est_copie_restauration(nom):
    """Vrai pour un reste `.bak-*` d'une reinitialisation de mot de passe.

    Ces copies sont faites par `suite_admin.py` en root. Elles peuvent rester
    en root:root 0600 : l'operateur ne peut pas les lire. Elles ne font pas
    partie des donnees de l'application et ne doivent jamais invalider un
    snapshot ; elles sont ignorees avec un avertissement.
    """
    return bool(MOTIF_COPIE_RESTAURATION.search(Path(nom).name))


def est_sqlite(path):
    try:
        with path.open("rb") as flux:
            return flux.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC
    except OSError:
        # Si l'application ne peut pas lire l'en-tete, le suffixe reste le
        # seul indice : il faut tenter le snapshot SQLite, pas copier brut.
        return path.suffix.lower() in EXTENSIONS


def supprimer_shm_cree(source, existait_avant):
    """Retire le `-shm` cree par notre seule lecture, jamais celui de l'app."""
    if existait_avant:
        return
    shm = Path(str(source) + "-shm")
    try:
        if shm.stat().st_uid != os.geteuid():
            return
        shm.unlink()
    except OSError:
        pass


def copier_sqlite(source, destination):
    shm = Path(str(source) + "-shm")
    shm_existait = shm.exists()
    uri = source.resolve().as_uri() + "?mode=ro"
    src = None
    dst = None
    try:
        src = sqlite3.connect(uri, uri=True, timeout=30)
        dst = sqlite3.connect(str(destination))
        src.backup(dst)
        mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
        if mode and str(mode[0]).lower() != "delete":
            raise RuntimeError(f"copie SQLite non autonome (journal {mode[0]!r})")
        integrite = dst.execute("PRAGMA integrity_check").fetchone()
        if not integrite or integrite[0] != "ok":
            raise RuntimeError(f"copie SQLite invalide: {integrite!r}")
    finally:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()
        supprimer_shm_cree(source, shm_existait)


def copier_fichier(source, destination):
    if est_sqlite(source):
        # Pas de copie brute : sans le WAL, le snapshot serait incoherent.
        copier_sqlite(source, destination)
        return
    shutil.copy2(source, destination)


def copier_source(source, staging):
    if source.is_file():
        # `staging` est deja le chemin du volume pour une source fichier :
        # l'archive doit garder le membre App/role, pas App/role/nom.
        copier_fichier(source, staging)
        return
    ignores = 0

    def lever_erreur(exc):
        raise exc

    for root, dirs, files in os.walk(
        source, followlinks=False, onerror=lever_erreur
    ):
        racine = Path(root)
        cible = staging / racine.relative_to(source)
        cible.mkdir(parents=True, exist_ok=True)
        dirs[:] = [nom for nom in dirs if not (racine / nom).is_symlink()]
        for nom in files:
            if nom.endswith(("-wal", "-shm", "-journal")):
                continue
            if est_copie_restauration(nom):
                ignores += 1
                continue
            chemin = racine / nom
            if chemin.is_symlink():
                continue
            copier_fichier(chemin, cible / nom)
    if ignores:
        print(
            f"[ignore] {ignores} copie(s) .bak-* ignoree(s)",
            file=sys.stderr,
        )


app, role, source = sys.argv[1], sys.argv[2], Path(sys.argv[3])
with tempfile.TemporaryDirectory(prefix="fabsuite-lecture-") as tmp:
    volume = Path(tmp) / "volume"
    if source.is_dir():
        volume.mkdir()
    copier_source(source, volume)
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as tar:
        tar.add(volume, arcname=f"{app}/{role}")
'''

# Script execute dans le conteneur pour une seule base SQLite. Le fichier
# temporaire est cree dans le dossier de la base (volume inscriptible par
# `app`) : SQLite peut y creer le `-shm` du WAL, contrairement a une lecture
# hote par l'operateur. Le snapshot est ensuite envoye sur stdout, sans
# jamais copier la base brute ni ses fichiers -wal/-shm.
_SCRIPT_SNAPSHOT_SQLITE = r'''
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

source = Path(sys.argv[1])
dossier = source.parent
if not source.is_file():
    raise SystemExit(f"base SQLite introuvable: {source}")
shm_source = Path(str(source) + "-shm")
shm_existait = shm_source.exists()
descripteur, temporaire = tempfile.mkstemp(
    prefix=".fabsuite-snapshot-", suffix=".sqlite", dir=dossier
)
os.close(descripteur)
try:
    uri = source.resolve().as_uri() + "?mode=ro"
    src = sqlite3.connect(uri, uri=True, timeout=30)
    dst = sqlite3.connect(temporaire)
    try:
        src.backup(dst)
        # La copie doit etre autonome : on checkpoint le WAL eventuel dans le
        # fichier principal avant de le streamer, sans ses compagnons.
        mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
        if mode and str(mode[0]).lower() != "delete":
            raise RuntimeError(f"copie SQLite non autonome (journal {mode[0]!r})")
        integrite = dst.execute("PRAGMA integrity_check").fetchone()
        if not integrite or integrite[0] != "ok":
            raise RuntimeError(f"copie SQLite invalide: {integrite!r}")
    finally:
        dst.close()
        src.close()
    with open(temporaire, "rb") as flux:
        shutil.copyfileobj(flux, sys.stdout.buffer)
finally:
    for chemin in (temporaire, temporaire + "-wal", temporaire + "-shm"):
        try:
            os.unlink(chemin)
        except OSError:
            pass
    # Lecture en uid 0 : si SQLite a cree le -shm de la base source, il
    # appartient a root et bloquerait l'application (uid 100). Le retirer
    # seulement s'il n'existait pas avant et s'il nous appartient.
    if not shm_existait:
        try:
            if shm_source.stat().st_uid == os.geteuid():
                shm_source.unlink()
        except OSError:
            pass
'''


class SnapshotError(Exception):
    """Erreur de configuration qui empeche de demarrer le snapshot."""


@dataclass(frozen=True)
class Source:
    """Volume a sauvegarder : une application, un role, un chemin resolu."""

    app: str
    role: str
    path: Path
    container: str | None = None
    container_path: str | None = None

    def __post_init__(self) -> None:
        for valeur, etiquette in ((self.app, "application"), (self.role, "role")):
            if not NOM_VALIDE.match(valeur):
                raise SnapshotError(f"{etiquette} invalide: {valeur!r}")
        if bool(self.container) != bool(self.container_path):
            raise SnapshotError(
                "source invalide: conteneur et chemin conteneur vont ensemble"
            )
        if self.container is not None:
            if not NOM_CONTENEUR.match(self.container):
                raise SnapshotError(f"conteneur invalide: {self.container!r}")
            if not Path(self.container_path or "").is_absolute():
                raise SnapshotError(
                    f"chemin conteneur invalide (absolu attendu): {self.container_path!r}"
                )


@dataclass
class SnapshotResult:
    directory: Path
    status: str
    manifest: dict = field(default_factory=dict)

    @property
    def errors(self) -> list[str]:
        return list(self.manifest.get("errors", []))

    @property
    def warnings(self) -> list[str]:
        return list(self.manifest.get("warnings", []))


@dataclass
class RestoreResult:
    """Resultat d'une restauration : volumes extraits et refus eventuels."""

    snapshot: Path
    destination: Path
    restored: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    verified_archives: int = 0
    verified_databases: int = 0


@dataclass
class VerifyResult:
    """Resultat d'une verification de snapshot (aucune ecriture)."""

    snapshot: Path
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    verified_archives: int = 0
    verified_databases: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class RotationResult:
    """Resultat de la rotation : snapshots supprimes et bilan de retention."""

    mode: str
    valeur: int
    supprimes: list[Path] = field(default_factory=list)
    conserves: int = 0
    erreurs: list[str] = field(default_factory=list)


def _taille_lisible(octets: int) -> str:
    """Taille lisible dans un message d'erreur (Mo/Go, sans dependance)."""
    for unite, seuil in (("Go", 1024 ** 3), ("Mo", 1024 ** 2)):
        if octets >= seuil:
            return f"{octets / seuil:.1f} {unite}"
    return f"{octets} o"


def _taille_octets(chemin: Path) -> int:
    """Somme des tailles de fichiers sous `chemin`, sans suivre les liens."""
    total = 0
    for racine, _dossiers, fichiers in os.walk(chemin):
        for nom in fichiers:
            try:
                total += os.lstat(os.path.join(racine, nom)).st_size
            except OSError:
                continue
    return total


def verifier_destination_inscriptible(destination: Path | str) -> Path:
    """Cree la destination si besoin et verifie qu'on peut y ecrire.

    Un fichier sonde est cree puis supprime : `os.access` peut mentir (ACL,
    montage en lecture seule, quota), une ecriture reelle non.
    """
    destination = Path(destination).expanduser()
    try:
        destination.mkdir(parents=True, exist_ok=True)
        descripteur, sonde = tempfile.mkstemp(
            prefix=".fabsuite-preflight-", dir=str(destination)
        )
        os.close(descripteur)
        os.unlink(sonde)
    except OSError as exc:
        raise SnapshotError(
            f"destination non inscriptible: {destination} "
            f"({exc.strerror or exc})"
        ) from None
    return destination


def _verrou_path(destination: Path | str, defaut: str) -> Path:
    """Fichier de verrou : `FABSUITE_LOCK_FILE` sinon un fichier local."""
    force = os.environ.get("FABSUITE_LOCK_FILE", "").strip()
    if force:
        return Path(force)
    return Path(destination) / defaut


def _verrou_commun_path() -> Path:
    """Verrou partage par toutes les operations (sauvegarde et restauration).

    Il empeche une restauration de lire un snapshot pendant qu'une sauvegarde
    l'ecrit (ou l'inverse), meme quand la destination de sauvegarde et le
    staging de restauration sont sur deux disques differents. Le dossier
    temporaire est accessible en ecriture sans privilege ; le fichier reste
    vide et `flock` le libere a la fin du processus.
    """
    force = os.environ.get("FABSUITE_COMMON_LOCK_FILE", "").strip()
    if force:
        return Path(force)
    uid = getattr(os, "getuid", lambda: 0)()
    return Path(tempfile.gettempdir()) / f".fabsuite-commun-{uid}.lock"


@contextlib.contextmanager
def _verrou_commun():
    """Verrou partage par les sauvegardes et les restaurations.

    `FABSUITE_LOCK_FILE` force un fichier unique : il sert alors aussi de
    verrou commun.
    """
    force = os.environ.get("FABSUITE_LOCK_FILE", "").strip()
    chemin = Path(force) if force else _verrou_commun_path()
    with verrou_operations(chemin, "operation sauvegarde/restauration"):
        yield


@contextlib.contextmanager
def _verrou_specifique(destination: Path | str, defaut: str, action: str):
    """Verrou propre a l'operation ; omis si `FABSUITE_LOCK_FILE` est force.

    Dans ce cas le verrou commun est deja le fichier unique : le reprendre
    bloquerait le processus lui-meme (deux `flock` sur le meme fichier).
    """
    if os.environ.get("FABSUITE_LOCK_FILE", "").strip():
        yield
        return
    with verrou_operations(Path(destination) / defaut, action):
        yield


@contextlib.contextmanager
def _sous_verrous(destination: Path | str, defaut: str, action: str):
    """Prend le verrou commun puis le verrou propre a l'operation."""
    with _verrou_commun():
        with _verrou_specifique(destination, defaut, action):
            yield


@contextlib.contextmanager
def verrou_operations(chemin: Path | str, action: str):
    """Serialise les operations Fabsuite via un verrou consultatif POSIX.

    Deux snapshots simultanes (timer systemd et GUI) sur le meme dossier
    pourraient viser le meme nom horodate ou se disputer la rotation : le
    second est refuse explicitement plutot que de produire un etat ambigu.
    Si le verrou ne peut pas etre cree, l'operation continue : le preflight
    d'ecriture a deja valide la destination.
    """
    chemin = Path(chemin)
    descripteur = None
    if fcntl is not None:
        try:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            descripteur = os.open(chemin, os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            descripteur = None
        if descripteur is not None:
            try:
                fcntl.flock(descripteur, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(descripteur)
                raise SnapshotError(
                    f"{action} deja en cours (verrou {chemin})"
                ) from None
    try:
        yield
    finally:
        if descripteur is not None:
            try:
                fcntl.flock(descripteur, fcntl.LOCK_UN)
            finally:
                os.close(descripteur)


def verifier_espace_disque(destination: Path | str, besoin: int) -> None:
    """Refuse si le disque n'a pas `besoin` + marge de libre."""
    libre = shutil.disk_usage(str(destination)).free
    marge = max(ESPACE_LIBRE_MIN, int(besoin) // 10)
    if libre < besoin + marge:
        raise SnapshotError(
            f"espace disque insuffisant dans {destination}: "
            f"{_taille_lisible(libre)} libres, "
            f"{_taille_lisible(besoin + marge)} necessaires "
            f"(dont {_taille_lisible(marge)} de marge)"
        )


def _docker_exec(source: Source, *arguments: str, entree=None, timeout=None):
    """Execute une commande de lecture dans le conteneur en uid 0."""
    if not source.container:
        raise OSError("aucun conteneur configure pour cette source")
    if timeout is None:
        timeout = DELAI_DOCKER_COURT
    commande = [
        "docker", "exec", "--user", _UTILISATEUR_LECTURE_CONTENEUR
    ]
    if entree is not None:
        commande.append("-i")
    commande.extend([source.container, *arguments])
    try:
        return subprocess.run(
            commande,
            input=entree,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise OSError(f"docker introuvable ({exc})") from None
    except subprocess.TimeoutExpired:
        raise OSError(
            f"commande docker expiree apres {timeout}s "
            f"(conteneur {source.container})"
        ) from None


def _docker_exec_vers_fichier(
    source: Source,
    arguments: list[str],
    entree: bytes,
    destination: Path,
    *,
    timeout: int | None = None,
) -> tuple[int, bytes]:
    """Execute `docker exec` en streamant stdout vers un fichier.

    Le snapshot d'une base ne passe jamais entier en memoire : un volume de
    plusieurs centaines de Mo ne doit pas faire echouer le timer par OOM.
    """
    if not source.container:
        raise OSError("aucun conteneur configure pour cette source")
    if timeout is None:
        timeout = DELAI_DOCKER_COURT
    commande = [
        "docker",
        "exec",
        "--user",
        _UTILISATEUR_LECTURE_CONTENEUR,
        "-i",
        source.container,
        *arguments,
    ]
    try:
        with destination.open("wb") as sortie:
            processus = subprocess.Popen(
                commande,
                stdin=subprocess.PIPE,
                stdout=sortie,
                stderr=subprocess.PIPE,
            )
            try:
                _, erreurs = processus.communicate(input=entree, timeout=timeout)
            except subprocess.TimeoutExpired:
                processus.kill()
                _, erreurs = processus.communicate()
                raise OSError(
                    f"commande docker expiree apres {timeout}s "
                    f"(conteneur {source.container})"
                ) from None
    except FileNotFoundError as exc:
        raise OSError(f"docker introuvable ({exc})") from None
    return processus.returncode, erreurs or b""


def _taille_conteneur(source: Source) -> int | None:
    """Taille de la source lue dans le conteneur (`du -sb`)."""
    if not source.container_path:
        return None
    try:
        processus = _docker_exec(source, "du", "-sb", source.container_path)
    except OSError:
        return None
    if processus.returncode != 0:
        return None
    premier = processus.stdout.decode("utf-8", "replace").split(None, 1)
    try:
        return int(premier[0])
    except (IndexError, ValueError):
        return None


def _source_existe(source: Source) -> bool:
    """Existence cote hote ou, a defaut, dans le conteneur.

    Une panne Docker n'est pas une source absente : elle leve OSError pour
    produire un snapshot invalide, jamais un snapshot valide sans donnees.
    """
    if source.path.exists():
        return True
    if not (source.container and source.container_path):
        return False
    processus = _docker_exec(source, "test", "-e", source.container_path)
    if processus.returncode == 0:
        return True
    detail = processus.stderr.decode("utf-8", "replace").strip().splitlines()
    # `test` absent renvoie 1 sans stderr. Un conteneur arrete, un demon
    # injoignable ou une commande impossible ecrivent un diagnostic : c'est
    # une panne, pas une source absente, et le snapshot doit echouer.
    if processus.returncode in (125, 126, 127) or detail:
        raise OSError(
            f"verification dans le conteneur {source.container} impossible "
            f"({detail[-1][:300] if detail else 'code ' + str(processus.returncode)})"
        )
    return False


def _conteneur_a_des_fichiers(source: Source) -> bool | None:
    """Indique si le conteneur voit au moins un fichier dans la source.

    Sert uniquement a distinguer un dossier d'icones reellement vide d'un
    chemin hote vide mais non monte. `None` si le conteneur ne repond pas.
    """
    if not (source.container and source.container_path):
        return None
    try:
        processus = _docker_exec(
            source, "find", source.container_path, "-type", "f", "-print", "-quit"
        )
    except OSError:
        return None
    if processus.returncode != 0:
        return None
    return bool(processus.stdout.strip())


def _taille_source(source: Source) -> int:
    """Taille estimee, lue dans le conteneur quand il est disponible."""
    if source.container:
        taille = _taille_conteneur(source)
        if taille is not None:
            return taille
    return _taille_octets(source.path)


def _taille_sources(sources: list["Source"]) -> int:
    total = 0
    for source in sources:
        try:
            existe = _source_existe(source)
        except OSError as exc:
            raise SnapshotError(
                f"{source.app} {source.role}: verification impossible ({exc})"
            ) from None
        if existe:
            total += _taille_source(source)
    return total


def _slug(texte: str) -> str:
    valeur = re.sub(r"[^A-Za-z0-9._-]+", "-", texte.strip()).strip("-.")
    return valeur[:40] or "snapshot"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            digest.update(bloc)
    return digest.hexdigest()


def _integrite_sqlite(path: Path) -> str:
    """`PRAGMA integrity_check` sur une copie autonome, sans creer de sidecar.

    La copie controlee est un fichier isole (archive, staging ou copie
    `backup`) : `immutable=1` empeche SQLite de creer un `-shm` ou un `-wal`
    autour de lui, y compris si l'en-tete indique encore le mode WAL.
    """
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
        try:
            lignes = conn.execute("PRAGMA integrity_check").fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return f"erreur: {exc}"
    if lignes == [("ok",)]:
        return "ok"
    return "; ".join(str(ligne[0]) for ligne in lignes)[:500] or "resultat vide"


def _verifier_membre_sqlite(
    archive_membre,
    debut: bytes,
    app: str,
    role: str,
    entree: dict,
    erreurs: list[str],
) -> dict:
    """Extrait le membre SQLite dans un fichier temporaire puis le controle."""
    with tempfile.TemporaryDirectory(prefix="fabsuite-backup-") as tmp:
        base = Path(tmp) / "base.sqlite"
        with base.open("wb") as sortie:
            sortie.write(debut)
            shutil.copyfileobj(archive_membre, sortie)
        integrite = _integrite_sqlite(base)
    if integrite != "ok":
        erreurs.append(
            f"{app} {role}: integrite SQLite KO dans {entree['member']} ({integrite})"
        )
    return {
        "member": entree["member"],
        "bytes": entree["size"],
        "integrity": integrite,
    }


def _verifier_archive(
    archive: Path,
    app: str,
    role: str,
    erreurs: list[str],
    *,
    sha256: str | None = None,
    avertissements: list[str] | None = None,
) -> dict:
    """Relit l'archive et controle chaque base SQLite qu'elle contient.

    Un membre `.bak-*` est un reste de reinitialisation : il ne peut pas
    invalider le snapshot. Il est ignore et signale une seule fois.
    """
    resultat = {
        "files": 0,
        "bytes": 0,
        "archive_bytes": archive.stat().st_size,
        "sha256": sha256 or _sha256(archive),
        "databases": [],
    }
    fichiers = 0
    octets = 0
    bases: list[dict] = []
    copies_ignorees = 0

    try:
        with tarfile.open(archive, "r:gz") as tar:
            for membre in tar:
                if not membre.isfile():
                    continue
                fichiers += 1
                octets += membre.size
                flux = tar.extractfile(membre)
                if flux is None:
                    erreurs.append(f"{app} {role}: membre illisible ({membre.name})")
                    continue
                with flux:
                    if est_copie_restauration(membre.name):
                        # Reste de reinitialisation : lire le flux valide le
                        # CRC, sans controler sa base (copie partielle).
                        copies_ignorees += 1
                        while flux.read(1024 * 1024):
                            pass
                        continue
                    debut = flux.read(len(SQLITE_MAGIC))
                    if debut.startswith(SQLITE_MAGIC):
                        bases.append(
                            _verifier_membre_sqlite(
                                flux,
                                debut,
                                app,
                                role,
                                {"member": membre.name, "size": membre.size},
                                erreurs,
                            )
                        )
                    else:
                        # Lire jusqu'au bout valide le CRC gzip de l'archive.
                        while flux.read(1024 * 1024):
                            pass
    except (tarfile.TarError, OSError) as exc:
        erreurs.append(f"{app} {role}: archive illisible ({exc})")

    resultat["files"] = fichiers
    resultat["bytes"] = octets
    resultat["databases"] = bases
    resultat["ignored"] = copies_ignorees
    if copies_ignorees and avertissements is not None:
        avertissements.append(
            f"{app} {role}: {copies_ignorees} copie(s) .bak-* ignoree(s) "
            "(reste d'une reinitialisation de mot de passe)"
        )
    return resultat


def _est_sqlite(path: Path) -> bool:
    """Detecte une base SQLite par son en-tete, ou son suffixe si illisible."""
    try:
        with path.open("rb") as flux:
            return flux.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC
    except OSError:
        # Un fichier app:app 0600 n'est pas lisible par l'operateur : le
        # suffixe doit suffire pour declencher le snapshot conteneur.
        return path.suffix.lower() in {
            ".db",
            ".sqlite",
            ".sqlite3",
            ".fabtrack",
        }


def _supprimer_compagnons_sqlite(destination: Path) -> None:
    """Supprime les -wal/-shm crees par une ouverture de controle.

    Une copie `backup` contient deja les pages du WAL. Les compagnons crees
    autour de la destination ne doivent jamais entrer dans l'archive : ils
    seraient incoherents sur une autre machine.
    """
    for suffixe in ("-wal", "-shm"):
        try:
            destination.with_name(destination.name + suffixe).unlink(
                missing_ok=True
            )
        except OSError:
            pass


def _etat_compagnons_sqlite(base: Path) -> dict[str, bool]:
    """Presence des compagnons SQLite avant une ouverture."""
    return {
        suffixe: base.with_name(base.name + suffixe).exists()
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


def _nettoyer_compagnons_crees(base: Path, avant: dict[str, bool]) -> None:
    """Retire les sidecars crees par notre lecture, sans toucher a l'existant.

    Une ouverture `mode=ro` d'une base en mode WAL cree un `-shm` (32768 o)
    et un `-wal` vide si le dossier est inscriptible. Cote hote, ces fichiers
    appartiennent a l'operateur (1000:1000) et bloquent ensuite toutes les
    ecritures du conteneur `app` (100:101). On retire aussi un `-wal` vide et
    un `-shm` deja laisses par l'operateur sur une base qui ne lui appartient
    pas, pour reparer l'etat.
    """
    wal = base.with_name(base.name + "-wal")
    cree_wal = not avant.get("-wal") and wal.exists()
    try:
        wal_non_vide = cree_wal and wal.stat().st_size > 0
    except OSError:
        wal_non_vide = True
    try:
        uid = os.geteuid()
    except AttributeError:
        uid = None
    for suffixe in ("-wal", "-shm", "-journal"):
        if avant.get(suffixe):
            continue
        chemin = base.with_name(base.name + suffixe)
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
        chemin = base.with_name(base.name + suffixe)
        try:
            info = chemin.stat()
        except OSError:
            continue
        etats[suffixe] = (info.st_uid, info.st_size)
    for suffixe in _sidecars_operateur_bloquants(base_uid, uid, etats):
        try:
            base.with_name(base.name + suffixe).unlink(missing_ok=True)
        except OSError:
            pass


def _copie_sqlite_coherente(source: Path, destination: Path) -> None:
    """Copie une base avec son WAL, sans copier ni laisser de -wal/-shm."""
    avant = _etat_compagnons_sqlite(source)
    uri = source.resolve().as_uri() + "?mode=ro"
    src = None
    dst = None
    try:
        src = sqlite3.connect(uri, uri=True, timeout=30)
        dst = sqlite3.connect(str(destination))
        src.backup(dst)
        # Rendre la copie autonome : le WAL eventuel est checkpointed dans le
        # fichier principal, puis les compagnons sont retires.
        mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
        if mode and str(mode[0]).lower() != "delete":
            raise RuntimeError(f"copie SQLite non autonome (journal {mode[0]!r})")
        integrite = dst.execute("PRAGMA integrity_check").fetchone()
        if not integrite or integrite[0] != "ok":
            raise RuntimeError(
                f"copie SQLite invalide ({destination}) : {integrite!r}"
            )
    finally:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()
        _supprimer_compagnons_sqlite(destination)
        _nettoyer_compagnons_crees(source, avant)


def _chemin_sqlite_conteneur(source: Source, relative: Path | None = None) -> str | None:
    """Chemin de la base dans le conteneur, pour le meme fichier que l'hote."""
    if not source.container_path:
        return None
    base = Path(source.container_path)
    if relative is None:
        return source.container_path
    return str(base / relative.as_posix())


def _copier_sqlite_conteneur(
    source: Source,
    chemin_conteneur: str,
    destination: Path,
) -> None:
    """Snapshot SQLite execute dans le conteneur, puis recupere cote hote.

    Le fichier temporaire vit dans le dossier de la base, donc dans le volume
    ou le conteneur (uid 0) peut creer le temporaire et le `-shm` exige par le
    WAL, sans chmod ni chown cote hote ; le temporaire et le `-shm` cree par
    cette lecture sont supprimes aussitot. Le resultat est valide par
    `integrity_check` dans le conteneur, puis de nouveau sur la copie hote.
    """
    if not source.container:
        raise RuntimeError("aucun conteneur configure pour cette base SQLite")
    dossier = Path(chemin_conteneur).parent
    try:
        code, erreurs = _docker_exec_vers_fichier(
            source,
            ["python3", "-", chemin_conteneur],
            _SCRIPT_SNAPSHOT_SQLITE.encode("utf-8"),
            destination,
            timeout=DELAI_DOCKER_ARCHIVE,
        )
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise RuntimeError(
            f"snapshot SQLite de {chemin_conteneur} impossible dans le conteneur "
            f"{source.container} ({exc}); verifie que le conteneur tourne et que "
            f"le dossier {dossier} est accessible en ecriture dans le "
            "conteneur"
        ) from exc
    if code != 0:
        destination.unlink(missing_ok=True)
        detail = erreurs.decode("utf-8", "replace").strip()
        detail = " ; ".join(detail.splitlines()[-3:])[:500]
        raise RuntimeError(
            f"snapshot SQLite de {chemin_conteneur} impossible dans le conteneur "
            f"{source.container} ({detail or 'code ' + str(code)}); verifie que "
            f"le conteneur tourne et que le dossier {dossier} est accessible en "
            "ecriture dans le conteneur"
        )
    if destination.stat().st_size == 0:
        destination.unlink(missing_ok=True)
        raise RuntimeError(
            f"snapshot SQLite de {chemin_conteneur} vide dans le conteneur "
            f"{source.container}"
        )
    destination.chmod(0o600)
    _supprimer_compagnons_sqlite(destination)
    integrite = _integrite_sqlite(destination)
    _supprimer_compagnons_sqlite(destination)
    if integrite != "ok":
        destination.unlink(missing_ok=True)
        raise RuntimeError(
            f"copie SQLite du conteneur {source.container} invalide pour "
            f"{chemin_conteneur}: {integrite}"
        )


def _copier_sqlite_avec_secours(
    source: Source,
    chemin: Path,
    destination: Path,
    relative: Path | None = None,
    *,
    diagnostics: list[str] | None = None,
) -> str:
    """Copie une base par l'hote, sinon par le conteneur ; jamais brute en WAL.

    Une erreur `OperationalError` (WAL/-shm non inscriptible, base verrouillee)
    ne retombe jamais sur `shutil.copy2` : cette copie perdrait le WAL. Si le
    conteneur ne peut pas produire le snapshot, l'erreur remonte et invalide
    tout le snapshot avec un message actionnable.
    """
    try:
        _copie_sqlite_coherente(chemin, destination)
        return "hote"
    except (PermissionError, sqlite3.OperationalError) as exc:
        chemin_conteneur = _chemin_sqlite_conteneur(source, relative)
        if not (source.container and chemin_conteneur):
            raise RuntimeError(
                f"base SQLite {chemin} illisible sur l'hote "
                f"({type(exc).__name__}: {exc}) et aucun conteneur configure; "
                "aucune copie brute n'a ete produite. Verifie que le conteneur "
                "de l'application tourne, puis relance la sauvegarde."
            ) from exc
        try:
            _copier_sqlite_conteneur(source, chemin_conteneur, destination)
            return "conteneur"
        except RuntimeError as exc_conteneur:
            raise RuntimeError(
                f"base SQLite {chemin} illisible sur l'hote "
                f"({type(exc).__name__}: {exc}) et snapshot dans le conteneur "
                f"{source.container} impossible ({exc_conteneur}); aucune copie "
                "brute n'a ete produite. Verifie que le conteneur tourne et que "
                f"le dossier {Path(chemin_conteneur).parent} est accessible en "
                "ecriture dans le conteneur, puis relance la sauvegarde."
            ) from exc_conteneur
    except (sqlite3.DatabaseError, RuntimeError) as exc:
        # Base corrompue : tenter le conteneur avant une copie brute. Une
        # copie brute est conservee pour que `verify` expose la corruption,
        # mais elle ne pourra jamais rendre le snapshot valide (voir
        # `_ecrire_snapshot`) et sa cause doit rester lisible.
        chemin_conteneur = _chemin_sqlite_conteneur(source, relative)
        raison_conteneur = ""
        if source.container and chemin_conteneur:
            try:
                _copier_sqlite_conteneur(source, chemin_conteneur, destination)
                return "conteneur"
            except RuntimeError as exc_conteneur:
                raison_conteneur = str(exc_conteneur)
        shutil.copy2(chemin, destination)
        if diagnostics is not None and raison_conteneur:
            diagnostics.append(
                f"copie brute de {chemin} conservee pour analyse ; snapshot "
                f"conteneur impossible : {raison_conteneur}"
            )
        return "brute"


def _copier_fichier(source: Path, destination: Path) -> None:
    if _est_sqlite(source):
        try:
            _copie_sqlite_coherente(source, destination)
            return
        except sqlite3.OperationalError:
            # Base verrouillee : ne pas masquer le probleme par une copie brute.
            raise
        except (sqlite3.DatabaseError, RuntimeError):
            # Base illisible ou corrompue : garder une copie brute pour que la
            # verification de l'archive la signale et invalide le snapshot.
            pass
    shutil.copy2(source, destination)


def _copier_source(source: Source, staging: Path, details: dict) -> None:
    """Copie un fichier ou une arborescence sans suivre les liens.

    Un reste `.bak-*` d'une reinitialisation est ignore et compte dans
    `details["ignored"]` : il peut appartenir a root et rester illisible,
    sans jamais invalider le snapshot.
    """
    details.setdefault("ignored", 0)
    if source.path.is_file():
        if _est_sqlite(source.path):
            lecteur = _copier_sqlite_avec_secours(
                source,
                source.path,
                staging,
                diagnostics=details["sqlite_errors"],
            )
            membre = f"{source.app}/{source.role}"
            details["sqlite_readers"].append({"member": membre, "reader": lecteur})
            if lecteur == "brute":
                details["raw_sqlite"].append(membre)
        else:
            _copier_fichier(source.path, staging)
        return

    def lever_erreur(exc):
        raise exc

    for root, dirs, files in os.walk(
        source.path, followlinks=False, onerror=lever_erreur
    ):
        racine = Path(root)
        relative = racine.relative_to(source.path)
        cible = staging / relative
        cible.mkdir(parents=True, exist_ok=True)
        dirs[:] = [nom for nom in dirs if not (racine / nom).is_symlink()]
        for nom in files:
            # Le WAL est deja inclus dans la copie coherente de la base.
            if nom.endswith(("-wal", "-shm", "-journal")):
                continue
            if est_copie_restauration(nom):
                details["ignored"] += 1
                continue
            chemin = racine / nom
            if chemin.is_symlink():
                continue
            if _est_sqlite(chemin):
                lecteur = _copier_sqlite_avec_secours(
                    source,
                    chemin,
                    cible / nom,
                    relative / nom,
                    diagnostics=details["sqlite_errors"],
                )
                membre = (
                    f"{source.app}/{source.role}/{(relative / nom).as_posix()}"
                )
                details["sqlite_readers"].append(
                    {"member": membre, "reader": lecteur}
                )
                if lecteur == "brute":
                    details["raw_sqlite"].append(membre)
            else:
                _copier_fichier(chemin, cible / nom)


def _archiver_local(source: Source, archive: Path) -> dict:
    """Archive une copie coherente des donnees, sans -wal/-shm."""
    details = {
        "sqlite_readers": [],
        "raw_sqlite": [],
        "sqlite_errors": [],
        "ignored": 0,
    }
    with tempfile.TemporaryDirectory(prefix="fabsuite-archive-") as tmp:
        racine = Path(tmp)
        if source.path.is_file():
            # Une source fichier est un volume : l'archive garde le membre
            # `App/role`, pas `App/role/nom-du-fichier`.
            volume = racine / "volume"
            if _est_sqlite(source.path):
                lecteur = _copier_sqlite_avec_secours(
                    source,
                    source.path,
                    volume,
                    diagnostics=details["sqlite_errors"],
                )
                membre = f"{source.app}/{source.role}"
                details["sqlite_readers"].append(
                    {"member": membre, "reader": lecteur}
                )
                if lecteur == "brute":
                    details["raw_sqlite"].append(membre)
            else:
                _copier_fichier(source.path, volume)
            cible = volume
        else:
            cible = racine / "volume"
            cible.mkdir()
            _copier_source(source, cible, details)
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(cible, arcname=f"{source.app}/{source.role}")
    return details


def _archiver_conteneur(source: Source, archive: Path) -> int:
    """Archive la source via `docker exec --user 0:0`, en lecture seule.

    Le proprietaire du dossier hote ne dit rien du proprietaire des fichiers
    qu'il contient (dossier uid 1000, fichiers 0600 uid 100 sur servlefchr) :
    l'identite privilegiee du conteneur lit tout sans chmod, sans chown et
    sans sudo cote hote. Renvoie le nombre de restes `.bak-*` ignores.
    """
    if not (source.container and source.container_path):
        raise OSError("aucun conteneur configure pour cette source")
    commande = [
        "docker",
        "exec",
        "--user",
        _UTILISATEUR_LECTURE_CONTENEUR,
        "-i",
        source.container,
        "python3",
        "-",
        source.app,
        source.role,
        source.container_path,
    ]
    try:
        with archive.open("wb") as sortie:
            processus = subprocess.run(
                commande,
                input=_SCRIPT_LECTURE_CONTENEUR.encode("utf-8"),
                stdout=sortie,
                stderr=subprocess.PIPE,
                check=False,
                timeout=DELAI_DOCKER_ARCHIVE,
            )
    except FileNotFoundError as exc:
        archive.unlink(missing_ok=True)
        raise OSError(f"docker introuvable ({exc})") from None
    except subprocess.TimeoutExpired:
        archive.unlink(missing_ok=True)
        raise OSError(
            f"lecture via le conteneur {source.container} expiree apres "
            f"{DELAI_DOCKER_ARCHIVE}s"
        ) from None
    erreur = processus.stderr.decode("utf-8", "replace")
    if processus.returncode != 0:
        archive.unlink(missing_ok=True)
        detail = " ; ".join(erreur.strip().splitlines()[-3:])[:500]
        raise OSError(
            f"lecture via le conteneur {source.container} impossible"
            f" ({detail or 'code ' + str(processus.returncode)})"
        )
    ignores = 0
    for ligne in erreur.splitlines():
        if ligne.startswith("[ignore]"):
            try:
                ignores = int(ligne.split()[1])
            except (IndexError, ValueError):
                ignores = 0
    return ignores


def _archiver(source: Source, archive: Path) -> tuple[str, dict]:
    """Archive la source et indique le lecteur utilise (`hote`/`conteneur`).

    La lecture hote reste la voie normale. Sur le serveur, les fichiers crees
    par l'application appartiennent a `app` et sont en 0600 : un fichier non
    SQLite refuse bascule sur le conteneur, sans changer les permissions. Une
    base SQLite utilise son propre snapshot conteneur, qui inclut le WAL.
    """
    details = {
        "sqlite_readers": [],
        "raw_sqlite": [],
        "sqlite_errors": [],
        "ignored": 0,
    }
    if source.container and source.container_path and not source.path.exists():
        details["ignored"] = _archiver_conteneur(source, archive)
        return "conteneur", details
    try:
        details = _archiver_local(source, archive)
        lecteur = (
            "conteneur"
            if any(
                entree.get("reader") == "conteneur"
                for entree in details.get("sqlite_readers", [])
            )
            else "hote"
        )
        return lecteur, details
    except (PermissionError, sqlite3.OperationalError):
        if not (source.container and source.container_path):
            raise
    archive.unlink(missing_ok=True)
    # L'archive locale abandonnee ne doit pas laisser ses diagnostics ni ses
    # lecteurs dans le manifeste : l'archive conteneur est la seule livree.
    details = {
        "sqlite_readers": [],
        "raw_sqlite": [],
        "sqlite_errors": [],
        "ignored": 0,
    }
    details["ignored"] = _archiver_conteneur(source, archive)
    return "conteneur", details


def creer_snapshot(
    sources: list[Source],
    destination: Path | str,
    *,
    label: str = "",
    horodatage: str | None = None,
) -> SnapshotResult:
    """Cree, verifie et valide un snapshot. Ne leve pas pour un snapshot invalide."""
    if not sources:
        raise SnapshotError("aucune source a sauvegarder")
    couples = [(source.app, source.role) for source in sources]
    if len(set(couples)) != len(couples):
        raise SnapshotError("source en double (meme application et meme role)")

    # Preflight : refuser tot une destination non inscriptible ou un disque
    # trop plein, avant d'ecrire la moindre archive.
    destination = verifier_destination_inscriptible(destination)
    verifier_espace_disque(destination, _taille_sources(sources))

    with _sous_verrous(destination, ".fabsuite.lock", "sauvegarde"):
        return _ecrire_snapshot(
            sources, destination, label=label, horodatage=horodatage
        )


def _ecrire_snapshot(
    sources: list[Source],
    destination: Path,
    *,
    label: str,
    horodatage: str | None,
) -> SnapshotResult:
    """Ecrit le snapshot ; appele sous verrou, apres les preflights."""
    nom = f"suite-{horodatage or datetime.now().strftime('%Y-%m-%d-%H%M%S')}"
    if label:
        nom = f"{nom}-{_slug(label)}"
    dossier = destination / nom
    try:
        dossier.mkdir()
    except FileExistsError:
        raise SnapshotError(f"snapshot deja present: {dossier}") from None

    erreurs: list[str] = []
    avertissements: list[str] = []
    entrees: list[dict] = []

    for source in sources:
        entree = {
            "app": source.app,
            "role": source.role,
            "path": str(source.path),
            "exists": False,
        }
        try:
            existe = _source_existe(source)
            entree["exists"] = existe
        except OSError as exc:
            erreurs.append(
                f"{source.app} {source.role}: verification impossible ({exc})"
            )
            if source.container:
                entree["container"] = source.container
                entree["container_path"] = source.container_path
            entrees.append(entree)
            continue
        if source.container:
            entree["container"] = source.container
            entree["container_path"] = source.container_path
        if not existe:
            avertissements.append(
                f"{source.app} {source.role}: chemin absent ({source.path})"
            )
            entrees.append(entree)
            continue

        archive = dossier / f"{source.app}-{source.role}.tgz"
        entree["archive"] = archive.name
        try:
            entree["reader"], details = _archiver(source, archive)
            entree["sqlite_readers"] = details.get("sqlite_readers", [])
            ignores = int(details.get("ignored") or 0)
            if ignores:
                avertissements.append(
                    f"{source.app} {source.role}: {ignores} copie(s) .bak-* "
                    "ignoree(s) (reste d'une reinitialisation de mot de passe)"
                )
            entree.update(
                _verifier_archive(
                    archive,
                    source.app,
                    source.role,
                    erreurs,
                    avertissements=avertissements,
                )
            )
            for membre in details.get("raw_sqlite", []):
                erreurs.append(
                    f"{source.app} {source.role}: copie brute de {membre} "
                    "refusee; une base SQLite sans son WAL ne peut pas "
                    "produire un snapshot valide"
                )
            for diagnostic in details.get("sqlite_errors", []):
                erreurs.append(f"{source.app} {source.role}: {diagnostic}")
            if entree["files"] == 0:
                if source.app == "FabHome" and source.role == "icons":
                    entree["empty"] = True
                    conteneur_non_vide = _conteneur_a_des_fichiers(source)
                    if conteneur_non_vide:
                        erreurs.append(
                            "FabHome icons: le chemin hote "
                            f"({source.path}) est vide alors que le conteneur "
                            f"{source.container} voit des fichiers dans "
                            f"{source.container_path}; FABHOME_ICONS_PATH est "
                            "probablement faux"
                        )
                    else:
                        avertissements.append(
                            "FabHome icons: aucune icone personnalisee "
                            f"({source.path} vide, cas normal); verifier "
                            "FABHOME_ICONS_PATH si des icones sont attendues"
                        )
                else:
                    avertissements.append(
                        f"{source.app} {source.role}: source vide ({source.path})"
                    )
        except PermissionError as exc:
            erreurs.append(
                f"{source.app} {source.role}: lecture refusee ({exc}); "
                "fichiers de l'application illisibles par l'operateur "
                "(app:app 0600), et lecture par conteneur indisponible"
            )
        except sqlite3.Error as exc:
            erreurs.append(
                f"{source.app} {source.role}: lecture SQLite impossible ({exc}); "
                "fichiers de l'application illisibles par l'operateur "
                "(app:app 0600), et lecture par conteneur indisponible"
            )
        except RuntimeError as exc:
            # Erreur SQLite deja expliquee (base, conteneur, dossier) : la
            # remonter telle quelle, sans traceback ni sortie 1 brute.
            erreurs.append(f"{source.app} {source.role}: {exc}")
        except (OSError, tarfile.TarError) as exc:
            erreurs.append(f"{source.app} {source.role}: archivage impossible ({exc})")
        entrees.append(entree)

    if not any(entree["exists"] for entree in entrees):
        erreurs.append("aucune source de donnees trouvee")

    statut = "failed" if erreurs else "ok"
    manifeste = {
        "format": FORMAT_VERSION,
        "snapshot": dossier.name,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "hostname": socket.gethostname(),
        "label": label or None,
        "status": statut,
        "sources": entrees,
        "errors": erreurs,
        "warnings": avertissements,
    }

    chemin_manifeste = dossier / "manifest.json"
    try:
        chemin_manifeste.write_text(
            json.dumps(manifeste, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        # Disque plein pendant l'ecriture du manifeste : aucun marqueur n'est
        # ecrit, donc le snapshot reste invalide et le dernier bon n'est pas
        # remplace. L'appelant recoit un echec lisible, pas une trace brute.
        manifeste["status"] = "failed"
        manifeste.setdefault("errors", []).append(
            f"ecriture du manifeste impossible ({exc})"
        )
        return SnapshotResult(
            directory=dossier, status="failed", manifest=manifeste
        )

    if statut != "ok":
        return SnapshotResult(directory=dossier, status=statut, manifest=manifeste)

    # Le marqueur est ecrit a cote puis renomme : un disque plein ne laisse
    # jamais un `snapshot.ok` partiel qui ferait passer ce snapshot pour bon.
    marqueur = dossier / "snapshot.ok"
    temporaire = dossier / ".snapshot.ok.tmp"
    try:
        temporaire.write_text(
            "\n".join(
                (
                    f"snapshot={dossier.name}",
                    f"created_at={manifeste['created_at']}",
                    f"manifest_sha256={_sha256(chemin_manifeste)}",
                    "",
                )
            ),
            encoding="utf-8",
        )
        temporaire.replace(marqueur)
    except OSError as exc:
        temporaire.unlink(missing_ok=True)
        manifeste["status"] = "failed"
        manifeste.setdefault("errors", []).append(
            f"ecriture du marqueur snapshot.ok impossible ({exc})"
        )
        return SnapshotResult(
            directory=dossier, status="failed", manifest=manifeste
        )
    return SnapshotResult(directory=dossier, status=statut, manifest=manifeste)


def _lire_manifeste(dossier: Path) -> dict | None:
    try:
        donnees = json.loads((dossier / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return donnees if isinstance(donnees, dict) else None


def _date_snapshot(dossier: Path) -> datetime:
    manifeste = _lire_manifeste(dossier)
    if manifeste is not None:
        try:
            valeur = datetime.fromisoformat(str(manifeste["created_at"]))
            return valeur if valeur.tzinfo else valeur.astimezone()
        except (KeyError, TypeError, ValueError):
            pass
    correspondance = NOM_SNAPSHOT.match(dossier.name)
    if correspondance:
        try:
            valeur = datetime.strptime(correspondance.group(1), "%Y-%m-%d-%H%M%S")
            return valeur.astimezone()
        except ValueError:
            pass
    return datetime.fromtimestamp(dossier.stat().st_mtime).astimezone()


def _snapshot_valide(dossier: Path) -> bool:
    manifeste = _lire_manifeste(dossier)
    return (
        manifeste is not None
        and manifeste.get("status") == "ok"
        and (dossier / "snapshot.ok").is_file()
    )


def _snapshots(destination: Path) -> list[Path]:
    """Dossiers de snapshot directs, sans suivre les liens symboliques."""
    if not destination.is_dir():
        return []
    return [
        entree
        for entree in destination.iterdir()
        if not entree.is_symlink()
        and entree.is_dir()
        and NOM_SNAPSHOT.match(entree.name)
        and (entree / "manifest.json").is_file()
    ]


def rotation_snapshots(
    destination: Path | str,
    *,
    retention_count: int = RETENTION_COUNT_DEFAUT,
    retention_days: int = RETENTION_DAYS_DEFAUT,
    conserver: Path | str | None = None,
) -> RotationResult:
    """Supprime les snapshots hors retention.

    Mode jours des que `retention_days > 0`, sinon mode nombre de snapshots.
    Le snapshot `conserver` (celui qui vient d'etre cree) et le dernier
    snapshot valide ne sont jamais supprimes. Une retention <= 0 desactive
    la rotation. Les erreurs de suppression sont rapportees, pas levees.
    """
    destination = Path(destination).expanduser()
    snapshots = _snapshots(destination)

    if retention_days > 0:
        mode, valeur = "jours", int(retention_days)
    elif retention_count > 0:
        mode, valeur = "snapshots", int(retention_count)
    else:
        return RotationResult(mode="desactive", valeur=0, conserves=len(snapshots))

    dates = {dossier: _date_snapshot(dossier) for dossier in snapshots}
    ordonnes = sorted(
        snapshots, key=lambda dossier: (dates[dossier], dossier.name), reverse=True
    )

    proteges: set[str] = set()
    if conserver is not None:
        proteges.add(Path(conserver).name)
    valides = [dossier for dossier in ordonnes if _snapshot_valide(dossier)]
    if valides:
        proteges.add(valides[0].name)

    if mode == "snapshots":
        a_supprimer = ordonnes[valeur:]
    else:
        limite = datetime.now().astimezone() - timedelta(days=valeur)
        a_supprimer = [dossier for dossier in ordonnes if dates[dossier] < limite]

    resultat = RotationResult(mode=mode, valeur=valeur, conserves=len(ordonnes))
    for dossier in a_supprimer:
        if dossier.name in proteges:
            continue
        try:
            shutil.rmtree(dossier)
        except OSError as exc:
            resultat.erreurs.append(
                f"{dossier.name}: suppression impossible ({exc})"
            )
            continue
        resultat.supprimes.append(dossier)
        resultat.conserves -= 1
    return resultat


def lister_snapshots(destination: Path | str) -> list[dict]:
    """Snapshots presents (valides ou non), du plus recent au plus ancien."""
    destination = Path(destination).expanduser()
    entrees = [
        {
            "name": dossier.name,
            "path": str(dossier),
            "status": "ok" if _snapshot_valide(dossier) else "invalide",
            "created_at": _date_snapshot(dossier).isoformat(timespec="seconds"),
        }
        for dossier in _snapshots(destination)
    ]
    return sorted(
        entrees, key=lambda entree: (entree["created_at"], entree["name"]), reverse=True
    )


def dossier_invalides(destination: Path | str) -> Path:
    """Sous-dossier de mise de cote des snapshots invalides."""
    return Path(destination).expanduser() / DOSSIER_INVALIDES


def _snapshots_ecartes(destination: Path) -> list[Path]:
    """Snapshots deplaces dans `<racine>/invalides`, sans suivre les liens."""
    racine = dossier_invalides(destination)
    if racine.is_symlink():
        return []
    return _snapshots(racine)


def _raison_courte(errors: list[str]) -> str:
    """Premiere erreur lisible, sans chemin absolu envahissant."""
    if not errors:
        return "snapshot invalide"
    raison = " ; ".join(str(erreur).strip() for erreur in errors[:2])
    return raison if len(raison) <= 220 else raison[:217].rstrip() + "..."


def inventaire_snapshots_invalides(destination: Path | str) -> list[dict]:
    """Inventaire verifie des snapshots invalides encore actifs.

    Chaque candidat est revalide avant d'etre propose : un snapshot qui a
    ete repare entre-temps n'est jamais deplace. Les archives sont relues,
    comme pour `verify --all`, afin d'afficher une raison exacte (marqueur,
    archive alteree, etc.).
    """
    destination = Path(destination).expanduser()
    entrees: list[dict] = []
    # `lister_snapshots` ne lit que le manifeste et le marqueur. Une archive
    # alteree reste donc « ok » a ce stade : l'inventaire revalide tout pour
    # ne jamais rater une corruption et ne jamais proposer un snapshot sain.
    for entree in lister_snapshots(destination):
        dossier = Path(entree["path"])
        verification = verifier_snapshot(dossier)
        if verification.ok:
            continue
        octets = _taille_octets(dossier)
        entrees.append(
            {
                "name": dossier.name,
                "path": str(dossier),
                "created_at": entree["created_at"],
                "bytes": octets,
                "taille": _taille_lisible(octets),
                "raison": _raison_courte(verification.errors),
                "errors": list(verification.errors),
            }
        )
    return entrees


def deplacer_snapshots_invalides(
    destination: Path | str, noms: list[str] | None = None
) -> dict:
    """Deplace les snapshots invalides vers `<racine>/invalides/<nom>`.

    Aucune suppression : `Path.rename` deplace le dossier complet. Un
    snapshot valide, un nom inconnu, un lien symbolique ou une destination
    deja occupee sont refuses. Le dernier snapshot valide reste donc toujours
    en place.
    """
    destination = Path(destination).expanduser()
    inventaire = inventaire_snapshots_invalides(destination)
    par_nom = {entree["name"]: entree for entree in inventaire}
    demandes = list(par_nom) if noms is None else list(dict.fromkeys(noms))
    # `lister_snapshots` est superficiel : un snapshot dont une archive est
    # alteree reste « ok » tant que le manifeste et le marqueur existent. La
    # liste des valides vient donc de l'inventaire complet ci-dessus.
    noms_invalides = {entree["name"] for entree in inventaire}
    valides = {
        entree["name"]
        for entree in lister_snapshots(destination)
        if entree["name"] not in noms_invalides
    }
    resultat = {
        "root": str(destination),
        "quarantine_dir": str(dossier_invalides(destination)),
        "invalides": inventaire,
        "deplaces": [],
        "refuses": [],
    }
    if dossier_invalides(destination).is_symlink():
        resultat["refuses"].append(
            f"{dossier_invalides(destination)}: dossier invalides est un lien "
            "symbolique, deplacement refuse"
        )
        return resultat
    for nom in demandes:
        if nom in valides:
            resultat["refuses"].append(
                f"{nom}: snapshot valide, jamais deplace"
            )
            continue
        entree = par_nom.get(nom)
        if entree is None:
            resultat["refuses"].append(
                f"{nom}: inconnu ou plus invalide, non deplace"
            )
            continue
        source = destination / nom
        try:
            if source.parent != destination or not source.is_dir():
                resultat["refuses"].append(f"{nom}: chemin de snapshot invalide")
                continue
            if source.is_symlink():
                resultat["refuses"].append(f"{nom}: lien symbolique refuse")
                continue
            # Revalidation juste avant le renommage : un snapshot repare
            # entre l'inventaire et la confirmation reste en place.
            if verifier_snapshot(source).ok:
                resultat["refuses"].append(
                    f"{nom}: plus invalide, deplacement refuse"
                )
                continue
            cible = dossier_invalides(destination) / nom
            if cible.exists() or cible.is_symlink():
                resultat["refuses"].append(
                    f"{nom}: destination deja presente ({cible})"
                )
                continue
            cible.parent.mkdir(parents=True, exist_ok=True)
            source.rename(cible)
            resultat["deplaces"].append({"name": nom, "path": str(cible)})
        except OSError as exc:
            resultat["refuses"].append(f"{nom}: deplacement impossible ({exc})")
    return resultat


def lister_volumes(snapshot: Path | str) -> list[dict]:
    """Volumes restaurables d'un snapshot valide, dans l'ordre du manifeste.

    Reutilise les memes controles d'integrite que `restaurer_snapshot` (format,
    statut, marqueur et empreinte du manifeste). Aucune archive n'est relue :
    la restauration les verifie de nouveau avant d'extraire. Un snapshot
    invalide leve `SnapshotError`.
    """
    snapshot = Path(snapshot).expanduser()
    manifeste = _lire_manifeste(snapshot)
    if manifeste is None:
        raise SnapshotError(
            f"manifeste absent ou illisible: {snapshot / 'manifest.json'}"
        )
    erreurs = _erreurs_snapshot(snapshot, manifeste)
    if erreurs:
        raise SnapshotError("; ".join(erreurs))

    sources = manifeste.get("sources")
    volumes: list[dict] = []
    for entree in sources if isinstance(sources, list) else []:
        if not isinstance(entree, dict) or not entree.get("exists"):
            continue
        app = str(entree.get("app") or "")
        role = str(entree.get("role") or "")
        if not NOM_VALIDE.match(app) or not NOM_VALIDE.match(role):
            continue
        volumes.append(
            {
                "label": f"{app}/{role}",
                "app": app,
                "role": role,
                "bytes": int(entree.get("bytes") or 0),
            }
        )
    return volumes


def verifier_snapshot(snapshot: Path | str) -> VerifyResult:
    """Relit un snapshot sans rien ecrire : manifeste, marqueur et archives.

    Reutilise les controles de `restaurer_snapshot` (`_erreurs_snapshot`) et de
    l'extraction (`_verifier_membres`) : chaque archive presente doit avoir le
    sha256 du manifeste, des chemins confines et une integrite SQLite saine.
    """
    snapshot = Path(snapshot).expanduser()
    resultat = VerifyResult(snapshot=snapshot)

    manifeste = _lire_manifeste(snapshot)
    if manifeste is None:
        resultat.errors.append(
            f"manifeste absent ou illisible: {snapshot / 'manifest.json'}"
        )
        return resultat
    resultat.errors.extend(_erreurs_snapshot(snapshot, manifeste))

    sources = manifeste.get("sources")
    if not isinstance(sources, list) or not sources:
        resultat.errors.append("manifeste sans sources")
        sources = []

    for entree in sources:
        if not isinstance(entree, dict):
            resultat.errors.append("entree de source invalide dans le manifeste")
            continue
        app = str(entree.get("app") or "")
        role = str(entree.get("role") or "")
        if not NOM_VALIDE.match(app) or not NOM_VALIDE.match(role):
            resultat.errors.append(
                f"source invalide dans le manifeste: {app!r}/{role!r}"
            )
            continue
        if not entree.get("exists"):
            resultat.warnings.append(f"{app} {role}: source absente au snapshot")
            continue
        nom_archive = str(entree.get("archive") or "")
        if not nom_archive or Path(nom_archive).name != nom_archive:
            resultat.errors.append(
                f"{app} {role}: nom d'archive refuse ({nom_archive!r})"
            )
            continue
        archive = snapshot / nom_archive
        if not archive.is_file():
            resultat.errors.append(f"{app} {role}: archive absente ({nom_archive})")
            continue
        sha = _sha256(archive)
        attendu = str(entree.get("sha256") or "")
        if not attendu or sha != attendu:
            resultat.errors.append(f"{app} {role}: archive alteree ({nom_archive})")
            continue
        resultat.errors.extend(_verifier_membres(archive, app, role))
        detail = _verifier_archive(
            archive,
            app,
            role,
            resultat.errors,
            sha256=sha,
            avertissements=resultat.warnings,
        )
        resultat.verified_archives += 1
        resultat.verified_databases += len(detail["databases"])
        if detail["files"] == 0:
            resultat.warnings.append(f"{app} {role}: archive vide ({nom_archive})")
    return resultat


@dataclass
class CopyResult:
    """Copie d'un snapshot vers une cible hors-site (disque externe, NAS)."""

    snapshot: Path | None
    root: Path
    destination: Path | None = None
    copied: bool = False
    up_to_date: bool = False
    degraded: bool = False
    fichiers: int = 0
    octets: int = 0
    supprimes: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class DrillResult:
    """Restauration d'essai dans un staging temporaire puis supprime."""

    snapshot: Path | None
    destination: Path | None = None
    ok: bool = False
    restored: list[str] = field(default_factory=list)
    fichiers: int = 0
    verified_databases: int = 0
    duration_seconds: float = 0.0
    errors: list[str] = field(default_factory=list)


@dataclass
class ReportResult:
    """Synthese d'un dossier de snapshots (lecture seule)."""

    destination: Path
    total: int = 0
    valides: int = 0
    invalides: list[str] = field(default_factory=list)
    ecartes: list[str] = field(default_factory=list)
    octets: int = 0
    octets_ecartes: int = 0
    dernier: Path | None = None
    age_jours: float | None = None
    cassees_depuis: datetime | None = None
    copy_root: Path | None = None
    copy_dernier: Path | None = None
    copy_a_jour: bool = False
    perime: bool = False
    max_age_days: int = AGE_MAX_DEFAUT_JOURS


@dataclass
class StaleState:
    """Etat du marqueur `backup-stale` apres mise a jour."""

    destination: Path
    marker: Path
    stale: bool = False
    dernier: Path | None = None
    age_jours: float | None = None
    max_age_days: int = AGE_MAX_DEFAUT_JOURS
    errors: list[str] = field(default_factory=list)


def _age_max_depuis_env(brut: int | None = None) -> int:
    """Seuil de peremption : argument, puis `FABSUITE_BACKUP_MAX_AGE_DAYS`."""
    if brut is not None:
        return int(brut)
    valeur = os.environ.get("FABSUITE_BACKUP_MAX_AGE_DAYS", "").strip()
    if not valeur:
        return AGE_MAX_DEFAUT_JOURS
    try:
        return int(valeur)
    except ValueError:
        raise SnapshotError(
            f"FABSUITE_BACKUP_MAX_AGE_DAYS invalide (entier attendu): {valeur!r}"
        ) from None


def _age_jours(dossier: Path) -> float:
    return (datetime.now().astimezone() - _date_snapshot(dossier)).total_seconds() / 86400


def _signature_snapshot(dossier: Path) -> tuple[dict[str, int], str]:
    """Signature legere : taille de chaque fichier plus sha256 du manifeste.

    Sert a reconnaitre une copie deja faite (cible a jour) sans relire toutes
    les archives ; la copie elle-meme est ensuite validee par
    `verifier_snapshot`.
    """
    tailles: dict[str, int] = {}
    for racine, _dossiers, fichiers in os.walk(dossier):
        for nom in fichiers:
            chemin = Path(racine) / nom
            try:
                tailles[str(chemin.relative_to(dossier))] = chemin.stat().st_size
            except OSError:
                tailles[str(chemin.relative_to(dossier))] = -1
    return tailles, _sha256(dossier / "manifest.json")


def dernier_snapshot_valide(destination: Path | str) -> Path | None:
    """Snapshot valide le plus recent du dossier, ou None."""
    for entree in lister_snapshots(destination):
        if entree["status"] == "ok":
            return Path(entree["path"])
    return None


def copier_snapshot(
    snapshot: Path | str,
    root: Path | str,
    *,
    retention_count: int = RETENTION_COUNT_DEFAUT,
    retention_days: int = RETENTION_DAYS_DEFAUT,
) -> CopyResult:
    """Recopie un snapshot valide vers `root` et verifie la copie.

    La source est verifiee (manifeste, marqueur, sha256, archives) avant toute
    ecriture : un snapshot degrade n'est jamais propage. La copie se fait dans
    un dossier temporaire qui ne prend le nom du snapshot qu'apres sa propre
    verification, donc un disque plein ou un lien casse laisse une cible
    inchangee. La retention s'applique ensuite sur la cible, sans jamais
    supprimer la copie qui vient d'etre ecrite.
    """
    snapshot = Path(snapshot).expanduser()
    root = Path(root).expanduser()
    resultat = CopyResult(snapshot=snapshot, root=root)

    if root.is_symlink():
        resultat.errors.append(f"cible refusee (lien symbolique): {root}")
        return resultat
    try:
        root = verifier_destination_inscriptible(root)
    except SnapshotError as exc:
        resultat.errors.append(str(exc))
        return resultat
    resultat.root = root

    try:
        racine_cible = root.resolve()
        racine_source = snapshot.resolve()
        parent_source = snapshot.parent.resolve()
    except OSError as exc:
        resultat.errors.append(f"chemin illisible ({exc})")
        return resultat
    if racine_cible == parent_source:
        resultat.errors.append(f"cible identique au dossier source: {root}")
        return resultat
    if racine_cible == racine_source or racine_source in racine_cible.parents:
        resultat.errors.append(f"cible dans le snapshot source: {root}")
        return resultat

    if not snapshot.is_dir():
        resultat.errors.append(f"snapshot introuvable: {snapshot}")
        return resultat
    verification = verifier_snapshot(snapshot)
    if not verification.ok:
        resultat.degraded = True
        resultat.errors.extend(
            f"snapshot source invalide: {erreur}" for erreur in verification.errors
        )
        return resultat

    cible = root / snapshot.name
    source_signature = _signature_snapshot(snapshot)
    if cible.exists():
        if (
            cible.is_dir()
            and not cible.is_symlink()
            and _signature_snapshot(cible) == source_signature
            # La cible est relue : une copie abimee de meme taille n'est pas
            # presentee comme a jour.
            and verifier_snapshot(cible).ok
        ):
            resultat.destination = cible
            resultat.up_to_date = True
            resultat.fichiers = len(source_signature[0])
            resultat.octets = sum(source_signature[0].values())
            return resultat
        resultat.errors.append(
            f"copie existante differente: {cible} "
            "(supprimer ou renommer la cible pour recopier)"
        )
        return resultat

    octets = sum(source_signature[0].values())
    try:
        verifier_espace_disque(root, octets)
    except SnapshotError as exc:
        resultat.errors.append(str(exc))
        return resultat

    temporaire = root / f".{snapshot.name}.copie-{os.getpid()}"
    try:
        shutil.rmtree(temporaire, ignore_errors=True)
        temporaire.mkdir()
        for nom in source_signature[0]:
            destination = temporaire / nom
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snapshot / nom, destination)
        copie = verifier_snapshot(temporaire)
        if not copie.ok:
            resultat.errors.extend(
                f"copie non valide: {erreur}" for erreur in copie.errors
            )
            shutil.rmtree(temporaire, ignore_errors=True)
            return resultat
        temporaire.rename(cible)
    except (OSError, SnapshotError) as exc:
        shutil.rmtree(temporaire, ignore_errors=True)
        resultat.errors.append(f"copie impossible: {exc}")
        return resultat

    resultat.destination = cible
    resultat.copied = True
    resultat.fichiers = len(source_signature[0])
    resultat.octets = octets

    rotation = rotation_snapshots(
        root,
        retention_count=retention_count,
        retention_days=retention_days,
        conserver=cible,
    )
    resultat.supprimes = rotation.supprimes
    # Une rotation qui echoue sur la cible ne remet pas en cause la copie.
    resultat.warnings.extend(f"rotation: {erreur}" for erreur in rotation.erreurs)
    return resultat


def drill_snapshot(
    snapshot: Path | str, *, workdir: Path | str | None = None
) -> DrillResult:
    """Restaure un snapshot dans un staging temporaire, verifie puis supprime.

    Reproduit une vraie restauration (verification, extraction, integrite
    SQLite) sans toucher aux donnees en service. Le staging est toujours
    supprime, meme en cas d'echec.
    """
    snapshot = Path(snapshot).expanduser()
    resultat = DrillResult(snapshot=snapshot)
    parent = Path(workdir).expanduser() if workdir is not None else None
    try:
        if parent is not None:
            parent.mkdir(parents=True, exist_ok=True)
        temporaire = Path(
            tempfile.mkdtemp(
                prefix="fabsuite-drill-", dir=str(parent) if parent else None
            )
        )
    except OSError as exc:
        resultat.errors.append(f"staging d'essai impossible: {exc}")
        return resultat
    resultat.destination = temporaire / snapshot.name
    debut = time.monotonic()
    try:
        restauration = restaurer_snapshot(snapshot, resultat.destination)
        resultat.errors.extend(restauration.errors)
        resultat.restored = restauration.restored
        resultat.verified_databases = restauration.verified_databases
        if not restauration.errors:
            resultat.fichiers = sum(
                1
                for chemin in resultat.destination.rglob("*")
                if chemin.is_file()
            )
    except OSError as exc:
        resultat.errors.append(f"restauration d'essai interrompue: {exc}")
    finally:
        resultat.duration_seconds = round(time.monotonic() - debut, 3)
        shutil.rmtree(temporaire, ignore_errors=True)
    resultat.ok = not resultat.errors
    return resultat


def rapport_sauvegardes(
    destination: Path | str,
    *,
    target: Path | str | None = None,
    max_age_days: int = AGE_MAX_DEFAUT_JOURS,
) -> ReportResult:
    """Synthese lecture seule : volumes, age du dernier snapshot, copie."""
    destination = Path(destination).expanduser()
    resultat = ReportResult(destination=destination, max_age_days=int(max_age_days))
    dates_invalides: list[datetime] = []
    for entree in lister_snapshots(destination):
        dossier = Path(entree["path"])
        resultat.total += 1
        resultat.octets += _taille_octets(dossier)
        if entree["status"] != "ok":
            resultat.invalides.append(dossier.name)
            dates_invalides.append(_date_snapshot(dossier))
            continue
        resultat.valides += 1
        if resultat.dernier is None:
            resultat.dernier = dossier
    # Les snapshots mis de cote ne sont ni actifs ni valides : ils ne
    # declenchent aucune alerte et ne comptent pas dans `verify --all`.
    for dossier in _snapshots_ecartes(destination):
        resultat.ecartes.append(dossier.name)
        resultat.octets_ecartes += _taille_octets(dossier)
    if resultat.dernier is not None:
        resultat.age_jours = round(_age_jours(resultat.dernier), 2)

    # « Depuis quand » : premier snapshot invalide posterieur au dernier valide,
    # ou marqueur `backup-failed` si aucun valide ne le suit. Un snapshot
    # invalide plus ancien qu'un valide sain ne compte pas.
    candidats: list[datetime] = []
    if dates_invalides:
        seuil = _date_snapshot(resultat.dernier) if resultat.dernier is not None else None
        candidats.extend(date for date in dates_invalides if seuil is None or date > seuil)
    marqueur = _date_marqueur_echec(destination)
    if marqueur is not None and (
        resultat.dernier is None
        or marqueur > _date_snapshot(resultat.dernier)
    ):
        # Un echec posterieur au dernier snapshot valide est l'information la
        # plus recente : meme si ce snapshot est sain, la sauvegarde actuelle
        # est cassee depuis cet echec.
        candidats.append(marqueur)
    if candidats:
        resultat.cassees_depuis = min(candidats)
    resultat.perime = (
        resultat.age_jours is None or resultat.age_jours > resultat.max_age_days
    )
    if target is not None:
        resultat.copy_root = Path(target).expanduser()
        if resultat.dernier is not None:
            copie = resultat.copy_root / resultat.dernier.name
            if copie.is_dir() and not copie.is_symlink():
                resultat.copy_dernier = copie
                try:
                    resultat.copy_a_jour = _signature_snapshot(copie) == _signature_snapshot(
                        resultat.dernier
                    )
                except OSError:
                    resultat.copy_a_jour = False
    return resultat


def marqueur_sauvegarde_perimee(
    destination: Path | str,
    *,
    max_age_days: int = AGE_MAX_DEFAUT_JOURS,
    marqueur: Path | str | None = None,
) -> StaleState:
    """Pose `<dest>/backup-stale` si la sauvegarde est perimee, sinon le retire.

    Le marqueur est un fichier texte simple (comme `backup-failed`), jamais un
    lien symbolique : un marqueur detourne est refuse plutot que remplace.
    """
    destination = Path(destination).expanduser()
    chemin = (
        Path(marqueur).expanduser()
        if marqueur is not None
        else destination / "backup-stale"
    )
    etat = StaleState(
        destination=destination,
        marker=chemin,
        max_age_days=int(max_age_days),
    )
    etat.dernier = dernier_snapshot_valide(destination)
    if etat.dernier is not None:
        etat.age_jours = round(_age_jours(etat.dernier), 2)
    etat.stale = etat.age_jours is None or etat.age_jours > etat.max_age_days

    if chemin.is_symlink():
        etat.errors.append(f"marqueur refuse (lien symbolique): {chemin}")
        return etat
    try:
        if not etat.stale:
            if chemin.exists():
                chemin.unlink()
            return etat
        chemin.parent.mkdir(parents=True, exist_ok=True)
        detail = etat.dernier.name if etat.dernier is not None else "aucun snapshot valide"
        chemin.write_text(
            "PERIME "
            f"{datetime.now().astimezone().isoformat(timespec='seconds')} "
            f"- {detail} (seuil {etat.max_age_days} jour(s))\n",
            encoding="utf-8",
        )
    except OSError as exc:
        etat.errors.append(f"marqueur impossible ({exc})")
    return etat


def _retention_depuis_env() -> tuple[int, int]:
    def lire(nom: str, defaut: int) -> int:
        brut = os.environ.get(nom, "").strip()
        if not brut:
            return defaut
        try:
            return int(brut)
        except ValueError:
            raise SnapshotError(f"{nom} invalide (entier attendu): {brut!r}") from None

    return (
        lire("FABSUITE_BACKUP_RETENTION_COUNT", RETENTION_COUNT_DEFAUT),
        lire("FABSUITE_BACKUP_RETENTION_DAYS", RETENTION_DAYS_DEFAUT),
    )


def _lire_marqueur(chemin: Path) -> dict[str, str]:
    try:
        lignes = chemin.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    valeurs: dict[str, str] = {}
    for ligne in lignes:
        if "=" in ligne:
            cle, valeur = ligne.split("=", 1)
            valeurs[cle.strip()] = valeur.strip()
    return valeurs


def _date_marqueur_echec(destination: Path) -> datetime | None:
    """Horodatage du marqueur `backup-failed`, sans suivre un lien."""
    marqueur = destination / "backup-failed"
    if marqueur.is_symlink() or not marqueur.is_file():
        return None
    try:
        contenu = marqueur.read_text(encoding="utf-8")
    except OSError:
        return None
    correspondance = re.search(r"(\d{4}-\d{2}-\d{2}T\S+)", contenu)
    if not correspondance:
        return None
    try:
        valeur = datetime.fromisoformat(correspondance.group(1).replace("Z", "+00:00"))
    except ValueError:
        return None
    return valeur if valeur.tzinfo else valeur.astimezone()


def _nom_membre(nom: str) -> str:
    return nom.rstrip("/")


def _chemin_membre_sur(nom: str) -> bool:
    """Nom relatif sans `..`, sans racine absolue et sans separateur Windows."""
    if not nom or nom.startswith("/") or "\\" in nom:
        return False
    return all(partie not in ("", ".", "..") for partie in nom.split("/"))


def _verifier_membres(archive: Path, app: str, role: str) -> list[str]:
    """Controle les chemins et types de chaque membre avant toute extraction."""
    prefixe = f"{app}/{role}"
    erreurs: list[str] = []
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for membre in tar:
                nom = _nom_membre(membre.name)
                if not _chemin_membre_sur(nom):
                    erreurs.append(
                        f"{archive.name}: chemin refuse ({membre.name!r})"
                    )
                    continue
                if nom != prefixe and not nom.startswith(prefixe + "/"):
                    erreurs.append(
                        f"{archive.name}: membre hors {prefixe} ({membre.name!r})"
                    )
                    continue
                if not (membre.isfile() or membre.isdir()):
                    erreurs.append(
                        f"{archive.name}: type de membre refuse ({membre.name!r})"
                    )
                    continue
                if membre.isfile():
                    flux = tar.extractfile(membre)
                    if flux is None:
                        erreurs.append(
                            f"{archive.name}: membre illisible ({membre.name!r})"
                        )
                        continue
                    with flux:
                        while flux.read(1024 * 1024):
                            pass
    except (tarfile.TarError, OSError) as exc:
        erreurs.append(f"{archive.name}: archive illisible ({exc})")
    return erreurs


def _extraire_archive(
    archive: Path,
    destination: Path,
    app: str,
    role: str,
    erreurs: list[str],
) -> None:
    """Extrait une archive deja verifiee, avec controle de confinement."""
    prefixe = f"{app}/{role}"
    racine = destination.resolve()
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for membre in tar:
                nom = _nom_membre(membre.name)
                if not _chemin_membre_sur(nom) or not (
                    nom == prefixe or nom.startswith(prefixe + "/")
                ):
                    erreurs.append(
                        f"{archive.name}: membre refuse a l'extraction ({membre.name!r})"
                    )
                    continue
                cible = destination / nom
                try:
                    cible.resolve().relative_to(racine)
                except ValueError:
                    erreurs.append(
                        f"{archive.name}: chemin hors destination ({membre.name!r})"
                    )
                    continue
                if membre.isdir():
                    cible.mkdir(parents=True, exist_ok=True)
                    continue
                if not membre.isfile():
                    erreurs.append(
                        f"{archive.name}: type de membre refuse ({membre.name!r})"
                    )
                    continue
                cible.parent.mkdir(parents=True, exist_ok=True)
                flux = tar.extractfile(membre)
                if flux is None:
                    erreurs.append(
                        f"{archive.name}: membre illisible ({membre.name!r})"
                    )
                    continue
                with flux, cible.open("wb") as sortie:
                    shutil.copyfileobj(flux, sortie)
    except (tarfile.TarError, OSError) as exc:
        erreurs.append(f"{archive.name}: extraction impossible ({exc})")


def _selection(brut: str) -> tuple[str, str]:
    """`APP|ROLE` ou `APP/ROLE` -> couple valide (restauration ciblee)."""
    texte = brut.strip()
    for separateur in ("|", "/"):
        if separateur in texte:
            app, _, role = texte.partition(separateur)
            app, role = app.strip(), role.strip()
            break
    else:
        raise SnapshotError(
            f"selection invalide (attendu APP|ROLE pour restore): {brut!r}"
        )
    if not NOM_VALIDE.match(app) or not NOM_VALIDE.match(role):
        raise SnapshotError(
            f"selection invalide (attendu APP|ROLE pour restore): {brut!r}"
        )
    return app, role


def _erreurs_snapshot(snapshot: Path, manifeste: dict) -> list[str]:
    """Controles d'integrite partages par `restore` et `volumes`."""
    erreurs: list[str] = []
    if manifeste.get("format") != FORMAT_VERSION:
        erreurs.append(f"format non supporte: {manifeste.get('format')!r}")
    if manifeste.get("status") != "ok":
        erreurs.append(f"snapshot non valide (status={manifeste.get('status')!r})")
    marqueur = snapshot / "snapshot.ok"
    if not marqueur.is_file():
        erreurs.append("marqueur snapshot.ok absent")
    else:
        attendu = _lire_marqueur(marqueur).get("manifest_sha256", "")
        if not attendu or _sha256(snapshot / "manifest.json") != attendu:
            erreurs.append("manifeste altere (sha256 different de snapshot.ok)")
    return erreurs


def restaurer_snapshot(
    snapshot: Path | str,
    destination: Path | str,
    *,
    selection: list[str] | None = None,
) -> RestoreResult:
    """Restaure un snapshot valide dans une destination vide.

    Le verrou commun est pris avant toute lecture du snapshot et garde
    jusqu'a la fin de l'extraction : une sauvegarde ne peut donc ni faire
    tourner la rotation ni supprimer le snapshot entre la verification des
    archives et leur extraction.

    Le manifeste, l'empreinte stockee dans `snapshot.ok` et chaque archive
    sont verifies avant la moindre ecriture. Le nom du dossier n'est pas
    authentifie : un snapshot intact peut etre renomme ou copie. Les chemins
    absolus, `..`, les liens et les membres hors `App/role` sont refuses.

    `selection` (`APP|ROLE`, repetable) restreint l'extraction et la
    verification des archives aux volumes demandes ; les volumes non demandes
    sont listes dans `skipped`. Une selection qui ne correspond a aucune source
    du manifeste refuse la restauration.
    """
    try:
        with _verrou_commun():
            return _restaurer_snapshot(snapshot, destination, selection=selection)
    except SnapshotError as exc:
        # Verrou commun deja tenu : meme contrat que les autres refus, une
        # RestoreResult en erreur plutot qu'une exception.
        resultat = RestoreResult(
            snapshot=Path(snapshot).expanduser(),
            destination=Path(destination).expanduser(),
        )
        resultat.errors.append(str(exc))
        return resultat


def _restaurer_snapshot(
    snapshot: Path | str,
    destination: Path | str,
    *,
    selection: list[str] | None = None,
) -> RestoreResult:
    """Corps de `restaurer_snapshot`, execute sous le verrou commun."""
    snapshot = Path(snapshot).expanduser()
    destination = Path(destination).expanduser()
    resultat = RestoreResult(snapshot=snapshot, destination=destination)

    demandees: set[tuple[str, str]] | None = None
    if selection:
        demandees = set()
        for brut in selection:
            try:
                demandees.add(_selection(brut))
            except SnapshotError as exc:
                resultat.errors.append(str(exc))

    manifeste = _lire_manifeste(snapshot)
    if manifeste is None:
        resultat.errors.append(
            f"manifeste absent ou illisible: {snapshot / 'manifest.json'}"
        )
        return resultat
    resultat.errors.extend(_erreurs_snapshot(snapshot, manifeste))

    if destination.is_symlink():
        resultat.errors.append(f"destination refusee (lien symbolique): {destination}")
    elif destination.exists():
        if not destination.is_dir():
            resultat.errors.append(f"destination non valide (fichier): {destination}")
        elif any(destination.iterdir()):
            resultat.errors.append(f"destination non vide: {destination}")

    sources = manifeste.get("sources")
    if not isinstance(sources, list) or not sources:
        resultat.errors.append("manifeste sans sources")

    archives: list[tuple[Path, str, str]] = []
    besoin = 0
    vus: set[tuple[str, str]] = set()
    for entree in sources if isinstance(sources, list) else []:
        if not isinstance(entree, dict):
            resultat.errors.append("entree de source invalide dans le manifeste")
            continue
        app = str(entree.get("app") or "")
        role = str(entree.get("role") or "")
        if not NOM_VALIDE.match(app) or not NOM_VALIDE.match(role):
            resultat.errors.append(f"source invalide dans le manifeste: {app!r}/{role!r}")
            continue
        vus.add((app, role))
        if demandees is not None and (app, role) not in demandees:
            resultat.skipped.append(f"{app}/{role}")
            continue
        if not entree.get("exists"):
            resultat.ignored.append(f"{app}/{role}")
            continue
        nom_archive = str(entree.get("archive") or "")
        if not nom_archive or Path(nom_archive).name != nom_archive:
            resultat.errors.append(
                f"{app} {role}: nom d'archive refuse ({nom_archive!r})"
            )
            continue
        archive = snapshot / nom_archive
        if not archive.is_file():
            resultat.errors.append(f"{app} {role}: archive absente ({nom_archive})")
            continue
        attendu_sha = str(entree.get("sha256") or "")
        if not attendu_sha or _sha256(archive) != attendu_sha:
            resultat.errors.append(f"{app} {role}: archive alteree ({nom_archive})")
            continue
        resultat.errors.extend(_verifier_membres(archive, app, role))
        # Taille decompressee du manifeste : c'est ce qui sera ecrit.
        besoin += int(entree.get("bytes") or 0)
        archives.append((archive, app, role))

    if demandees is not None:
        for app, role in sorted(demandees - vus):
            resultat.errors.append(
                f"source demandee absente du snapshot: {app}/{role}"
            )

    if not resultat.errors and not archives:
        resultat.errors.append("aucune archive a restaurer")
    if resultat.errors:
        return resultat

    # Preflight : la destination doit etre inscriptible et assez grande pour
    # les volumes extraits, avant toute ecriture.
    try:
        verifier_destination_inscriptible(destination)
        verifier_espace_disque(destination, besoin)
    except SnapshotError as exc:
        resultat.errors.append(str(exc))
        return resultat

    resultat.verified_archives = len(archives)
    try:
        destination.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        resultat.errors.append(f"destination impossible ({exc})")
        return resultat

    try:
        with _verrou_specifique(
            destination.parent, ".fabsuite-restore.lock", "restauration"
        ):
            for archive, app, role in archives:
                avant = len(resultat.errors)
                _extraire_archive(archive, destination, app, role, resultat.errors)
                if len(resultat.errors) == avant:
                    resultat.restored.append(f"{app}/{role}")
    except SnapshotError as exc:
        resultat.errors.append(str(exc))
        return resultat
    _verifier_sqlite_restauree(destination, resultat)
    return resultat


def _verifier_sqlite_restauree(destination: Path, resultat: RestoreResult) -> None:
    """Controle l'integrite des bases ecrites, apres extraction.

    Les archives sont deja verifiees avant ecriture ; ce second passage
    detecte une corruption survenue pendant l'extraction (disque, quota).
    """
    for chemin in sorted(destination.rglob("*")):
        if not chemin.is_file() or chemin.suffix.lower() not in {
            ".db",
            ".sqlite",
            ".sqlite3",
        }:
            continue
        resultat.verified_databases += 1
        integrite = _integrite_sqlite(chemin)
        if integrite != "ok":
            resultat.errors.append(
                f"restauration: integrite SQLite KO dans {chemin} ({integrite})"
            )


def _parser_source(brut: str) -> Source:
    morceaux = [morceau.strip() for morceau in brut.split("|")]
    if len(morceaux) not in (3, 5) or not all(morceaux):
        raise SnapshotError(
            "source invalide (attendu APP|ROLE|CHEMIN ou "
            f"APP|ROLE|CHEMIN|CONTENEUR|CHEMIN_CONTENEUR): {brut!r}"
        )
    app, role, chemin = morceaux[:3]
    conteneur = morceaux[3] if len(morceaux) == 5 else None
    chemin_conteneur = morceaux[4] if len(morceaux) == 5 else None
    return Source(
        app,
        role,
        Path(chemin),
        container=conteneur,
        container_path=chemin_conteneur,
    )


def _snapshot_demande(args, parseur) -> Path | None:
    """Snapshot explicite, sinon dernier snapshot valide du dossier --dest."""
    if args.snapshot.strip():
        return Path(args.snapshot).expanduser()
    if not args.dest.strip():
        parseur.error("--snapshot ou --dest requis pour cette commande")
    return dernier_snapshot_valide(args.dest)


def _commande_depuis_sauvegardes(args, parseur) -> int:
    """Commandes de service : copy, drill, report et stale."""
    try:
        seuil = _age_max_depuis_env(args.max_age_days)
    except SnapshotError as exc:
        print(f"[{args.command}] ECHEC: {exc}", file=sys.stderr)
        return 2

    if args.command == "copy":
        if not args.target.strip():
            print(
                "[copy] ECHEC: --target requis (dossier cible hors-site)",
                file=sys.stderr,
            )
            return 2
        snapshot = _snapshot_demande(args, parseur)
        if snapshot is None:
            print(
                f"[copy] ECHEC: aucun snapshot valide dans {args.dest}",
                file=sys.stderr,
            )
            return 2
        try:
            count, days = _retention_depuis_env()
        except SnapshotError as exc:
            print(f"[copy] ATTENTION: rotation ignoree ({exc})")
            count, days = RETENTION_COUNT_DEFAUT, RETENTION_DAYS_DEFAUT
        if args.retention_count is not None:
            count = args.retention_count
        if args.retention_days is not None:
            days = args.retention_days

        resultat = copier_snapshot(
            snapshot, args.target, retention_count=count, retention_days=days
        )
        for avertissement in resultat.warnings:
            print(f"[copy] ATTENTION: {avertissement}")
        for erreur in resultat.errors:
            print(f"[copy] ERROR: {erreur}", file=sys.stderr)
        print(f"[copy] source: {resultat.snapshot}")
        print(f"[copy] cible: {resultat.root}")
        if resultat.errors:
            print(
                f"[copy] ECHEC: copie hors-site refusee "
                f"({len(resultat.errors)} erreur(s))",
                file=sys.stderr,
            )
            return EXIT_SNAPSHOT_DEGRADE if resultat.degraded else 2
        print(f"[copy] copie: {resultat.destination}")
        print(
            f"[copy] verifie: {resultat.fichiers} fichier(s), "
            f"{_taille_lisible(resultat.octets)}"
        )
        if resultat.up_to_date:
            print("[copy] etat: deja a jour (aucune recopie)")
        else:
            print(
                f"[copy] rotation: {len(resultat.supprimes)} supprime(s) "
                "sur la cible"
            )
        print("[copy] statut: ok")
        return 0

    if args.command == "drill":
        snapshot = _snapshot_demande(args, parseur)
        if snapshot is None:
            print(
                f"[drill] ECHEC: aucun snapshot valide dans {args.dest}",
                file=sys.stderr,
            )
            return 2
        resultat = drill_snapshot(snapshot, workdir=args.workdir.strip() or None)
        for erreur in resultat.errors:
            print(f"[drill] ERROR: {erreur}", file=sys.stderr)
        print(f"[drill] snapshot: {resultat.snapshot}")
        print(f"[drill] duree: {resultat.duration_seconds:.2f} s")
        print(f"[drill] staging: supprime ({resultat.destination})")
        if not resultat.ok:
            print(
                f"[drill] ECHEC: restauration d'essai refusee "
                f"({len(resultat.errors)} erreur(s))",
                file=sys.stderr,
            )
            return EXIT_SNAPSHOT_DEGRADE
        print(
            f"[drill] restaure: {len(resultat.restored)} volume(s), "
            f"{resultat.fichiers} fichier(s)"
        )
        for volume in resultat.restored:
            print(f"[drill] volume: {volume}")
        print(f"[drill] bases: {resultat.verified_databases} verifiee(s)")
        print("[drill] statut: ok")
        return 0

    if args.command == "quarantine":
        if args.inventory:
            inventaire = inventaire_snapshots_invalides(args.dest)
            print(f"[quarantine] racine: {Path(args.dest).expanduser()}")
            print(f"[quarantine] invalides={len(inventaire)}")
            for entree in inventaire:
                print("[quarantine] snapshot: " + json.dumps(entree, ensure_ascii=False))
            return 0
        if not args.confirm:
            print(
                "[quarantine] ECHEC: --confirm requis pour deplacer les "
                "snapshots invalides (aucun fichier n'est supprime).",
                file=sys.stderr,
            )
            return 2
        resultat = deplacer_snapshots_invalides(args.dest, args.name or None)
        for deplace in resultat["deplaces"]:
            print(f"[quarantine] deplace={deplace['path']}")
        for refus in resultat["refuses"]:
            print(f"[quarantine] refuse={refus}")
        print(
            f"[quarantine] bilan={len(resultat['deplaces'])} deplace(s), "
            f"{len(resultat['refuses'])} refuse(s)"
        )
        if not resultat["deplaces"] and not resultat["refuses"]:
            print("[quarantine] aucun snapshot invalide a mettre de cote")
            return 0
        return 0 if not resultat["refuses"] else 3

    if args.command == "report":
        resultat = rapport_sauvegardes(
            args.dest,
            target=args.target.strip() or None,
            max_age_days=seuil,
        )
        print(f"[report] racine: {resultat.destination}")
        print(
            f"[report] snapshots: {resultat.total} "
            f"({resultat.valides} valide(s), {len(resultat.invalides)} invalide(s))"
        )
        print(
            f"[report] mis de cote: {len(resultat.ecartes)} snapshot(s)"
            + (
                f" ({_taille_lisible(resultat.octets_ecartes)})"
                if resultat.ecartes
                else ""
            )
        )
        for nom in resultat.invalides:
            print(f"[report] invalide: {nom}")
        for nom in resultat.ecartes:
            print(f"[report] ecarte: {nom}")
        if resultat.dernier is None:
            print("[report] dernier valide: aucun")
        else:
            print(f"[report] dernier valide: {resultat.dernier}")
            print(f"[report] age: {resultat.age_jours:.2f} jour(s)")
        if resultat.cassees_depuis is None and resultat.valides == 0:
            print("[report] sauvegardes cassees depuis: aucun snapshot valide")
        elif resultat.cassees_depuis is None:
            print("[report] sauvegardes cassees depuis: aucune")
        else:
            print(
                "[report] sauvegardes cassees depuis: "
                f"{resultat.cassees_depuis.isoformat(timespec='seconds')}"
            )
        print(f"[report] volume: {_taille_lisible(resultat.octets)}")
        if resultat.copy_root is None:
            print("[report] copie hors-site: non configuree")
        elif resultat.copy_dernier is None:
            print(f"[report] copie hors-site: {resultat.copy_root} (absente)")
        else:
            etat = "a jour" if resultat.copy_a_jour else "different de la source"
            print(f"[report] copie hors-site: {resultat.copy_root} ({etat})")
        print(
            f"[report] perime: {1 if resultat.perime else 0} "
            f"(seuil {resultat.max_age_days} jour(s))"
        )
        sain = (
            resultat.valides > 0
            and not resultat.invalides
            and not resultat.perime
            and resultat.cassees_depuis is None
        )
        if sain:
            print("[report] statut: ok")
        else:
            causes = []
            if resultat.valides == 0:
                causes.append("aucun snapshot valide")
            if resultat.invalides:
                causes.append(
                    f"{len(resultat.invalides)} snapshot(s) invalide(s) encore "
                    "actif(s) : utilise « Mettre de cote les snapshots "
                    "invalides » dans le GUI"
                )
            if resultat.perime:
                causes.append("dernier snapshot valide perime")
            if resultat.cassees_depuis is not None:
                causes.append("sauvegardes cassees depuis le dernier echec")
            print("[report] statut: ATTENTION")
            print("[report] cause: " + " ; ".join(causes))
        if resultat.ecartes:
            print(
                "[report] detail: les snapshots mis de cote sont ignores par "
                "verify --all et par le statut ci-dessus."
            )
        return 0

    # stale
    etat = marqueur_sauvegarde_perimee(args.dest, max_age_days=seuil)
    for erreur in etat.errors:
        print(f"[stale] ERROR: {erreur}", file=sys.stderr)
    if etat.errors:
        print(
            f"[stale] ECHEC: marqueur impossible ({len(etat.errors)} erreur(s))",
            file=sys.stderr,
        )
        return 2
    print(f"[stale] racine: {etat.destination}")
    print(f"[stale] marqueur: {etat.marker}")
    if etat.dernier is None:
        print("[stale] dernier valide: aucun")
    else:
        print(f"[stale] dernier valide: {etat.dernier} ({etat.age_jours:.2f} jour(s))")
    print(f"[stale] perime={1 if etat.stale else 0} seuil={etat.max_age_days} jour(s)")
    print(f"[stale] etat: {'perime' if etat.stale else 'frais'}")
    return EXIT_SAUVEGARDE_PERIMEE if etat.stale else 0


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(
        description="Snapshot horodate et verifie des donnees de la FabLab Suite."
    )
    parseur.add_argument(
        "command",
        choices=[
            "snapshot",
            "restore",
            "list",
            "volumes",
            "verify",
            "copy",
            "drill",
            "report",
            "quarantine",
            "stale",
        ],
    )
    parseur.add_argument(
        "--dest",
        default="",
        help=(
            "racine des snapshots (snapshot/list) ou destination vide (restore) ; "
            "inutile pour volumes"
        ),
    )
    parseur.add_argument(
        "--snapshot",
        default="",
        help="dossier du snapshot a restaurer, verifier ou inspecter",
    )
    parseur.add_argument(
        "--all",
        action="store_true",
        help="verifier tous les snapshots du dossier --dest",
    )
    parseur.add_argument(
        "--inventory",
        action="store_true",
        help="quarantine : afficher l'inventaire sans rien deplacer",
    )
    parseur.add_argument(
        "--confirm",
        action="store_true",
        help="quarantine : confirmer le deplacement (jamais de suppression)",
    )
    parseur.add_argument(
        "--name",
        action="append",
        default=[],
        metavar="NOM",
        help="quarantine : limiter le deplacement aux noms montres dans l'inventaire",
    )
    parseur.add_argument(
        "--source",
        action="append",
        default=[],
        metavar="APP|ROLE|CHEMIN[|CONTENEUR|CHEMIN_CONTENEUR]",
        help=(
            "volume a sauvegarder APP|ROLE|CHEMIN, avec lecture de secours "
            "via CONTENEUR:CHEMIN_CONTENEUR ; ou volume a restaurer APP|ROLE "
            "(restore), repetable"
        ),
    )
    parseur.add_argument("--label", default="", help="suffixe lisible du snapshot")
    parseur.add_argument(
        "--target",
        default="",
        help="cible de la copie hors-site (copy) ou dossier de copie compare (report)",
    )
    parseur.add_argument(
        "--workdir",
        default="",
        help="dossier parent du staging temporaire de `drill` (defaut: temporaire systeme)",
    )
    parseur.add_argument(
        "--max-age-days",
        type=int,
        default=None,
        help=(
            "seuil de peremption en jours (report, stale) ; defaut: env "
            f"FABSUITE_BACKUP_MAX_AGE_DAYS ou {AGE_MAX_DEFAUT_JOURS}"
        ),
    )
    parseur.add_argument(
        "--retention-count",
        type=int,
        default=None,
        help=f"snapshots a conserver (defaut: env FABSUITE_BACKUP_RETENTION_COUNT ou {RETENTION_COUNT_DEFAUT})",
    )
    parseur.add_argument(
        "--retention-days",
        type=int,
        default=None,
        help="age maximal en jours (prioritaire sur le nombre; 0 = mode nombre)",
    )
    args = parseur.parse_args(argv)

    if (
        args.command in ("snapshot", "list", "restore", "report", "stale", "quarantine")
        and not args.dest.strip()
    ):
        parseur.error("--dest requis pour cette commande")

    if args.command == "verify":
        if args.all:
            if not args.dest.strip():
                parseur.error("--dest requis avec --all")
            if args.snapshot.strip():
                parseur.error("utilise --snapshot ou --dest --all, pas les deux")
            snapshots = sorted(
                _snapshots(Path(args.dest).expanduser()), key=_date_snapshot
            )
            if not snapshots:
                print(
                    f"[verify] ECHEC: aucun snapshot dans {args.dest}",
                    file=sys.stderr,
                )
                return 2
            valides = 0
            for dossier in snapshots:
                resultat = verifier_snapshot(dossier)
                if resultat.ok:
                    valides += 1
                    print(
                        f"[verify] {dossier}: ok "
                        f"({resultat.verified_archives} archive(s))"
                    )
                    continue
                for erreur in resultat.errors:
                    print(f"[verify] {dossier}: {erreur}", file=sys.stderr)
                print(
                    f"[verify] {dossier}: INVALIDE "
                    f"({len(resultat.errors)} erreur(s))"
                )
            invalides = len(snapshots) - valides
            print(f"[verify] bilan: {valides} ok, {invalides} invalide(s)")
            return 0 if invalides == 0 else EXIT_SNAPSHOT_DEGRADE

        if not args.snapshot.strip():
            print(
                "[verify] ECHEC: --snapshot requis (ou --dest ... --all)",
                file=sys.stderr,
            )
            return 2
        resultat = verifier_snapshot(args.snapshot)
        for avertissement in resultat.warnings:
            print(f"[verify] ATTENTION: {avertissement}")
        for erreur in resultat.errors:
            print(f"[verify] ERROR: {erreur}", file=sys.stderr)
        print(f"[verify] snapshot: {resultat.snapshot}")
        print(
            f"[verify] verifie: {resultat.verified_archives} archive(s), "
            f"{resultat.verified_databases} base(s) SQLite"
        )
        if not resultat.ok:
            print(
                f"[verify] ECHEC: snapshot invalide "
                f"({len(resultat.errors)} erreur(s))",
                file=sys.stderr,
            )
            return EXIT_SNAPSHOT_DEGRADE
        print("[verify] statut: ok")
        return 0

    if args.command in ("copy", "drill", "report", "quarantine", "stale"):
        return _commande_depuis_sauvegardes(args, parseur)

    if args.command == "volumes":
        if not args.snapshot.strip():
            print("[volumes] ECHEC: --snapshot requis", file=sys.stderr)
            return 2
        try:
            volumes = lister_volumes(args.snapshot)
        except SnapshotError as exc:
            print(f"[volumes] ECHEC: {exc}", file=sys.stderr)
            return 2
        for volume in volumes:
            print(f"{volume['label']}|{volume['bytes']}")
        return 0

    if args.command == "list":
        for entree in lister_snapshots(args.dest):
            print(f"{entree['path']}|{entree['status']}|{entree['created_at']}")
        return 0

    if args.command == "restore":
        if not args.snapshot.strip():
            print("[restore] ECHEC: --snapshot requis", file=sys.stderr)
            return 2
        resultat = restaurer_snapshot(
            args.snapshot, args.dest, selection=args.source or None
        )
        for ignore in resultat.ignored:
            print(f"[restore] ignore (source absente au snapshot): {ignore}")
        for non_demande in resultat.skipped:
            print(f"[restore] ignore (volume non demande): {non_demande}")
        for erreur in resultat.errors:
            print(f"[restore] ERROR: {erreur}", file=sys.stderr)
        if resultat.errors:
            print(
                f"[restore] ECHEC: restauration refusee ou incomplete "
                f"({len(resultat.errors)} erreur(s))",
                file=sys.stderr,
            )
            return 2
        print(f"[restore] snapshot: {resultat.snapshot}")
        print(f"[restore] verifie: {resultat.verified_archives} archive(s)")
        print(f"[restore] destination: {resultat.destination}")
        for volume in resultat.restored:
            print(f"[restore] restaure: {volume}")
        print("[restore] statut: ok")
        return 0

    try:
        sources = [_parser_source(brut) for brut in args.source]
        resultat = creer_snapshot(sources, args.dest, label=args.label)
    except SnapshotError as exc:
        print(f"[backup] ECHEC: {exc}", file=sys.stderr)
        return 2

    for avertissement in resultat.warnings:
        etiquette = (
            "INFO"
            if "aucune icone personnalisee" in avertissement
            else "ATTENTION"
        )
        print(f"[backup] {etiquette}: {avertissement}")
    for erreur in resultat.errors:
        print(f"[backup] ERREUR: {erreur}")

    print(f"[backup] snapshot: {resultat.directory}")
    print(f"[backup] manifeste: {resultat.directory / 'manifest.json'}")
    if resultat.status != "ok":
        print(
            f"[backup] snapshot INVALIDE ({len(resultat.errors)} erreur(s)); "
            "aucun marqueur snapshot.ok",
            file=sys.stderr,
        )
        return 2

    total = sum(len(entree.get("databases", [])) for entree in resultat.manifest["sources"])
    print(f"[backup] statut: ok ({total} base(s) SQLite verifiee(s))")
    print(f"[backup] valide: {resultat.directory / 'snapshot.ok'}")

    # La rotation ne s'applique qu'apres un snapshot valide : une serie
    # d'echecs ne doit pas evincer l'historique sain.
    try:
        count, days = _retention_depuis_env()
        if args.retention_count is not None:
            count = args.retention_count
        if args.retention_days is not None:
            days = args.retention_days
        rotation = rotation_snapshots(
            args.dest,
            retention_count=count,
            retention_days=days,
            conserver=resultat.directory,
        )
    except SnapshotError as exc:
        print(f"[backup] ATTENTION: rotation ignoree ({exc})")
        return 0

    for erreur in rotation.erreurs:
        print(f"[backup] ATTENTION: rotation: {erreur}")
    if rotation.mode == "desactive":
        print("[backup] rotation: desactivee (retention <= 0)")
    else:
        print(
            f"[backup] rotation ({rotation.mode} {rotation.valeur}): "
            f"{len(rotation.supprimes)} supprime(s), {rotation.conserves} conserve(s)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
