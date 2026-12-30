#!/usr/bin/env python3
"""Récupération de l'administration FabLab Suite, sans dépendance Flask.

Le CLI est volontairement local : aucune route HTTP, aucun appel réseau. Il
réinitialise le compte ``admin`` d'une application (ou des cinq) en conservant
une copie de l'ancien fichier, incrémente la version de session et écrit un
événement d'audit sans secret.

Exemples :
    python3 suite_admin.py auth status
    python3 suite_admin.py auth reset --app fabtrack --generate --yes
    python3 suite_admin.py auth reset --app all --password-stdin --yes
    python3 suite_admin.py auth reset --app fabhome --generate --dry-run

Le mot de passe n'est jamais accepté en argument : utiliser ``--generate`` ou
``--password-stdin``. Les fichiers existants sans ``session_version`` sont lus
avec la version 0, puis passent à 1 au premier reset.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

AUTH_FILENAME = "admin_auth.json"
SALT_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
SALT_LENGTH = 16
# Meme minimum que la carte du centre de controle : un mot de passe plus
# court est refuse avant toute ecriture.
MIN_PASSWORD_LENGTH = 6
SCRYPT_N = 32768
SCRYPT_R = 8
SCRYPT_P = 1

DEFAULT_ADMIN_PASSWORD = "1234"
# Meme liste que les cinq applications (`fabsuite_core/auth.py`) : un mot de
# passe refuse par l'ecran doit aussi etre refuse par le CLI et l'agent.
COMMON_WEAK_PASSWORDS = frozenset(
    {
        "1234",
        "12345",
        "123456",
        "1234567",
        "12345678",
        "000000",
        "111111",
        "abc123",
        "admin",
        "admin123",
        "admin1234",
        "azerty",
        "changeme",
        "fabsuite",
        "letmein",
        "motdepasse",
        "password",
        "password1",
        "qwerty",
        "welcome",
    }
)
WEAK_PASSWORD_MESSAGE = (
    "Ce mot de passe est trop simple. Choisis une phrase que tu es seul a "
    "connaitre, avec plusieurs mots."
)

APP_NAMES = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
APP_DIRS = {
    "fabhome": "FabHome",
    "fabtrack": "Fabtrack",
    "pretgo": "PretGo",
    "fabboard": "FabBoard",
}
# Marqueur commun écrit dans les cinq comptes lors d'un reset unifié. Il ne
# dérive pas du mot de passe : il permet au GUI de reconnaître un compte
# réellement appliqué aux cinq applications sans jamais lire un secret.
SUITE_ADMIN_CAPABILITIES = "compte-secours-v2"
SUITE_CREDENTIAL_FIELD = "suite_credential_id"
SUITE_USERNAME_META = "suite_admin_username"
SUITE_CREDENTIAL_META = "suite_credential_id"
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")


class AdminCliError(Exception):
    """Erreur lisible, sans trace Python dans la sortie normale."""


def _root(value):
    return Path(value).expanduser().resolve()


def _auth_path(root, app, data_dir=None):
    """Chemin du compte JSON, avec un dossier de donnees explicite optionnel."""
    if data_dir:
        return Path(data_dir).expanduser().resolve() / AUTH_FILENAME
    return root / APP_DIRS[app] / "data" / AUTH_FILENAME


def _fabinventory_candidates(root):
    return [
        Path(os.environ.get("FABINVENTORY_DB_PATH", ""))
        if os.environ.get("FABINVENTORY_DB_PATH")
        else None,
        root / "FabInventory" / "FabInventory" / "fabinventory.db",
        root / "FabInventory" / "fabinventory.db",
        root / "FabInventory" / "FabInventory" / "data" / "fabinventory.db",
    ]


def _fabinventory_path(root):
    for candidate in _fabinventory_candidates(root):
        if candidate and candidate.is_file():
            return candidate
    return root / "FabInventory" / "FabInventory" / "fabinventory.db"


def _app_path(root, app, data_dir=None):
    if app == "fabinventory":
        return _fabinventory_path(root)
    return _auth_path(root, app, data_dir)


# ── Hachage compatible werkzeug (scrypt) ─────────────────────────────────────

def username_error(username):
    """Règle unique de l'identifiant du compte de secours, ou None."""
    texte = str(username or "").strip()
    if not texte:
        return "L'identifiant ne peut pas etre vide."
    if not USERNAME_RE.fullmatch(texte):
        return (
            "L'identifiant doit commencer par une lettre ou un chiffre et ne "
            "contenir que des lettres, chiffres, points, tirets, underscores "
            "ou @ (64 caracteres maximum)."
        )
    return None


def password_error(password):
    """Regle unique des cinq applications, ou None si le mot de passe convient."""
    if not password:
        return "Le mot de passe ne peut pas etre vide."
    if len(password) < MIN_PASSWORD_LENGTH:
        return (
            f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} "
            "caracteres."
        )
    if password == DEFAULT_ADMIN_PASSWORD:
        return "Choisis un mot de passe different de 1234."
    if password.strip().lower() in COMMON_WEAK_PASSWORDS:
        return WEAK_PASSWORD_MESSAGE
    return None


def hash_password(password):
    """Produit ``scrypt:32768:8:1$<salt>$<hash>``, format vérifié par Werkzeug.

    Le hachage ne juge pas le mot de passe : la règle est appliquée avant
    toute écriture, dans ``_run_reset`` et par les cinq applications.
    """
    if not password:
        raise AdminCliError("Le mot de passe ne peut pas etre vide.")
    salt = "".join(secrets.choice(SALT_CHARS) for _ in range(SALT_LENGTH))
    hashed = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        maxmem=132 * SCRYPT_N * SCRYPT_R * SCRYPT_P,
    ).hex()
    return f"scrypt:{SCRYPT_N}:{SCRYPT_R}:{SCRYPT_P}${salt}${hashed}"


def generate_password():
    """Mot de passe aléatoire URL-safe, affiché une seule fois."""
    return secrets.token_urlsafe(18)


def verify_hash(stored, password):
    """Verifie un hash werkzeug sans dependre de Flask ni de Werkzeug.

    Formats acceptes : ``scrypt`` et ``pbkdf2``, ceux que Werkzeug ecrit. Un
    hash inconnu est dit invalide, jamais accepte par defaut.
    """
    if not isinstance(stored, str) or not password:
        return False
    try:
        methode, separateur, reste = stored.partition("$")
        if not separateur:
            return False
        # Format werkzeug : « scrypt:N:r:p$sel$hash » (deux champs apres le
        # prefixe), « pbkdf2:algo:iterations$sel$hash ».
        sel, separateur, attendu = reste.partition("$")
        if not separateur:
            return False
        brut = password.encode("utf-8")
        if methode.startswith("scrypt:"):
            n, r, p = (int(valeur) for valeur in methode.split(":")[1:4])
            calcule = hashlib.scrypt(
                brut,
                salt=sel.encode("utf-8"),
                n=n,
                r=r,
                p=p,
                maxmem=132 * n * r * p,
            ).hex()
        elif methode.startswith("pbkdf2:"):
            algorithme, _, iterations = methode.partition(":")
            nom = algorithme.split(":", 1)[1] or "sha256"
            calcule = hashlib.pbkdf2_hmac(
                nom, brut, sel.encode("utf-8"), int(iterations)
            ).hex()
        else:
            return False
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(calcule, attendu)


# ── Lecture / écriture ───────────────────────────────────────────────────────

def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AdminCliError(f"{path} : lecture impossible ({exc})") from None
    except json.JSONDecodeError as exc:
        raise AdminCliError(
            f"{path} : JSON illisible ({exc.msg}). Restaurez une sauvegarde "
            "ou supprimez le fichier en dernier recours."
        ) from None
    if not isinstance(data, dict) or not data.get("password_hash"):
        raise AdminCliError(f"{path} : fichier d'authentification invalide.")
    return data


def _write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, tmp_name = tempfile.mkstemp(
        prefix=".admin_auth-", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(tmp_name, 0o600)
        except OSError:
            # mkstemp cree deja en 0600 : un chmod refuse ne doit pas annuler
            # un mot de passe deja ecrit.
            pass
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise


def _target_owner(path):
    """(uid, gid) a conserver quand on reecrit un fichier.

    Le conteneur de reinitialisation tourne en root : sans ce rappel, le
    fichier 0600 appartient a root apres l'ecriture et l'application, qui
    tourne en `app`, ne peut plus le lire. On reprend le proprietaire du
    fichier, ou a defaut celui du dossier. Hors root, `os.chown` echoue sans
    consequence : le fichier est deja au bon proprietaire.
    """
    for candidat in (Path(path), Path(path).parent):
        try:
            info = candidat.stat()
        except OSError:
            continue
        return info.st_uid, info.st_gid
    return None


def _give_back_to_owner(path, owner):
    """Rend un fichier a son proprietaire d'origine. Jamais bloquant.

    Renvoie False si le fichier n'a pas pu revenir a son proprietaire : en
    root (conteneur Docker), un fichier 0600 reste alors illisible pour
    l'application. L'appelant le dit au lieu de le cacher.
    """
    if not owner:
        return True
    try:
        os.chown(path, owner[0], owner[1])
    except (OSError, AttributeError):
        return False
    return True


def _owner_error(path, owner):
    """Avertissement lisible quand un fichier ecrit en root reste a root."""
    if not owner or not hasattr(os, "geteuid") or os.geteuid() != 0:
        return ""
    return (
        f"{path} : le fichier est reste au proprietaire root au lieu de "
        f"uid {owner[0]}, gid {owner[1]}. L'application ne pourra plus le lire. "
        f"Action : un administrateur doit lancer « sudo chown "
        f"{owner[0]}:{owner[1]} {shlex.quote(str(path))} »."
    )


def _backup_path(path):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-{stamp}")
    index = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-{stamp}-{index}")
        index += 1
    return candidate


def _backup_file(path, owner=None):
    """Copie de securite du fichier, rendue au proprietaire d'origine.

    Renvoie `(chemin, avertissement)`. L'avertissement n'est pas vide quand la
    copie est restee a root : la reinitialisation continue, mais le resultat
    JSON le dit au lieu de le cacher.
    """
    backup = _backup_path(path)
    # `copyfile` ne copie pas les droits : un chmod refuse sur la sauvegarde
    # ne doit pas annuler le reset. Les metadonnees sont copiees au mieux.
    shutil.copyfile(path, backup)
    try:
        shutil.copystat(path, backup)
    except OSError:
        pass
    try:
        os.chmod(backup, 0o600)
    except OSError:
        pass
    erreur = ""
    if not _give_back_to_owner(backup, owner):
        erreur = _owner_error(backup, owner)
    return backup, erreur


def _owner_label(path):
    """Propriétaire lisible d'un dossier, sans dépendre de `ls`."""
    try:
        info = Path(path).stat()
    except OSError:
        return "propriétaire inconnu"
    try:
        import grp
        import pwd

        user = pwd.getpwuid(info.st_uid).pw_name
        group = grp.getgrgid(info.st_gid).gr_name
        return f"{user}:{group} (uid {info.st_uid}, gid {info.st_gid})"
    except (ImportError, KeyError):
        return f"uid {info.st_uid}, gid {info.st_gid}"


def _current_identity():
    try:
        import grp
        import pwd

        return (
            pwd.getpwuid(os.getuid()).pw_name,
            grp.getgrgid(os.getgid()).gr_name,
            os.getuid(),
            os.getgid(),
        )
    except (ImportError, KeyError, AttributeError):
        return "utilisateur", "groupe", 0, 0


def _permission_message(cible, exc=None, label="dossier de données"):
    """Emplacement exact, propriétaire et action faisable, en français simple."""
    folder = Path(cible)
    owner = _owner_label(folder)
    user, group, uid, gid = _current_identity()
    quoted = shlex.quote(str(folder))
    root_owner = "uid 0" in owner
    code = getattr(exc, "errno", None)
    if isinstance(exc, PermissionError) or code in (errno.EACCES, errno.EPERM):
        droits = "droits root" if root_owner else f"droits de {owner.split(' ')[0]}"
        if root_owner:
            action = (
                f"Un administrateur doit lancer : sudo chown -R {user}:{group} {quoted}. "
                f"Sans sudo, avec Docker : docker run --rm -v {quoted}:{quoted} "
                f"alpine chown -R {uid}:{gid} {quoted}."
            )
        else:
            action = f"Un administrateur doit lancer : sudo chmod -R u+rwX {quoted}."
        return (
            f"{label} non accessible en écriture ({droits}) : {folder}. "
            f"Propriétaire : {owner}. Action : {action}"
        )
    if code == errno.ENOSPC:
        cause = "disque plein"
        action = "Libère de l'espace disque, puis réessaie."
    elif isinstance(exc, sqlite3.OperationalError):
        cause = "base verrouillée ou illisible"
        action = "Ferme les applications qui utilisent la base, puis réessaie."
    else:
        cause = "erreur système"
        action = f"Vérifie l'emplacement et réessaie ({exc})."
    return (
        f"{label} : {cause} : {folder}. "
        f"Propriétaire : {owner}. Action : {action}"
    )


AUDIT_CONTAINER_SCRIPT_FICHIER = (
    "import os, sys\n"
    "fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)\n"
    "try:\n"
    "    os.write(fd, sys.stdin.buffer.read())\n"
    "finally:\n"
    "    os.close(fd)\n"
)
AUDIT_CONTAINER_SCRIPT_SQLITE = (
    "import json, sqlite3, sys\n"
    "donnees = json.loads(sys.stdin.buffer.read().decode('utf-8'))\n"
    "connexion = sqlite3.connect(donnees['db'], timeout=5)\n"
    "try:\n"
    "    colonnes = {l[1] for l in connexion.execute(\n"
    "        'PRAGMA table_info(audit_log)')}\n"
    "    valeurs = donnees['values']\n"
    "    noms = [nom for nom in valeurs if nom in colonnes]\n"
    "    marques = ', '.join('?' for _ in noms)\n"
    "    connexion.execute(\n"
    "        'INSERT INTO audit_log (' + ', '.join(noms) + ') '\n"
    "        'VALUES (' + marques + ')',\n"
    "        [valeurs[nom] for nom in noms],\n"
    "    )\n"
    "    connexion.commit()\n"
    "finally:\n"
    "    connexion.close()\n"
)


def _est_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _peut_ecrire_audit_directement(chemin, data_dir):
    """Vrai si le compte courant peut ajouter au journal sans changer ses droits.

    Hors root, un fichier appartenant aux applications (uid 100) n'est jamais
    recree par l'hote : il resterait au compte SSH et l'application perdrait
    son journal. On passe alors par le conteneur de l'application.
    """
    if _est_root():
        return True
    if chemin.exists():
        return os.access(chemin, os.W_OK)
    try:
        return data_dir.stat().st_uid == os.getuid()
    except (OSError, AttributeError):
        return False


def _docker_exec_audit(container, owner, script, args, entree):
    """Execute un court script Python dans le conteneur avec l'uid des apps."""
    if not shutil.which("docker"):
        return False
    utilisateur = f"{owner[0]}:{owner[1]}" if owner else "app"
    commande = [
        "docker",
        "exec",
        "-i",
        "--user",
        utilisateur,
        container,
        "python3",
        "-c",
        script,
        *args,
    ]
    try:
        resultat = subprocess.run(
            commande,
            input=entree,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return resultat.returncode == 0


def _append_audit_delegue(data_dir, app, line, owner=None):
    """Ajoute la ligne d'audit en passant par le conteneur de l'application.

    Le conteneur tourne avec l'utilisateur des applications et voit le dossier
    de donnees dans /app/data : l'ecriture garde le proprietaire et les droits
    d'origine du journal. Aucun chmod ni chown n'est fait.
    """
    chemin = data_dir / "audit.log"
    if owner is None:
        owner = _target_owner(chemin) or _target_owner(data_dir)
    return _docker_exec_audit(
        app,
        owner,
        AUDIT_CONTAINER_SCRIPT_FICHIER,
        ["/app/data/audit.log"],
        line,
    )


def _audit_error_details(cible, exc, label="fichier d'audit"):
    """Avertissement d'audit sans commande sudo : le mot de passe est valide."""
    folder = Path(cible)
    owner = _owner_label(folder)
    code = getattr(exc, "errno", None)
    if isinstance(exc, PermissionError) or code in (errno.EACCES, errno.EPERM):
        cause = f"{label} non accessible en écriture par le compte du helper"
        action = (
            "aucune action nécessaire ; ne modifie pas les droits du journal "
            "de l'application."
        )
    elif code == errno.ENOSPC:
        cause = f"{label} : disque plein"
        action = "libère de l'espace disque, puis réessaie."
    else:
        cause = f"{label} : écriture impossible ({exc})"
        action = (
            "aucune action nécessaire ; le changement de mot de passe reste "
            "appliqué."
        )
    return (
        f"{cause} : {folder}. Propriétaire : {owner}. "
        "Le nouveau mot de passe est bien appliqué et le journal de "
        f"l'application continue de fonctionner. Action : {action}"
    )


def _est_erreur_droits_sqlite(exc):
    """Vrai si SQLite refuse l'audit pour une cause de droits."""
    texte = str(exc or "").lower()
    return any(
        indice in texte
        for indice in ("readonly", "read-only", "permission", "unable to open", "access")
    )


def _audit_valeurs_fabinventory(compte_id, cible, force_change, new_epoch):
    return {
        "username": "cli",
        "user_id": None,
        "action": "auth_reset_cli",
        "target_type": "admin_users",
        "target_id": compte_id,
        "target_label": cible,
        "summary": (
            f"Réinitialisation CLI (compte={cible}, "
            f"force_change={bool(force_change)}, "
            f"session_version={new_epoch})"
        ),
        "ip": "local",
    }


def _audit_fabinventory_delegue(path, values, owner=None):
    """Ajoute l'audit FabInventory via le conteneur, avec l'uid de l'app."""
    if owner is None:
        owner = _target_owner(path)
    entree = json.dumps(
        {"db": "/data/" + Path(path).name, "values": values},
        ensure_ascii=False,
    )
    return _docker_exec_audit(
        "fabinventory",
        owner,
        AUDIT_CONTAINER_SCRIPT_SQLITE,
        [],
        entree,
    )


def _append_audit(data_dir, app, session_version, force_change, owner=None):
    """Écrit ``auth_reset_cli`` dans le journal JSONL de l'application."""
    data_dir.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app": app,
        "event": "auth_reset_cli",
        "actor": "cli",
        "ip": "local",
        "force_change": bool(force_change),
        "session_version": int(session_version),
    }
    line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
    chemin = data_dir / "audit.log"
    if not _peut_ecrire_audit_directement(chemin, data_dir):
        audit_owner = _target_owner(chemin) or _target_owner(data_dir) or owner
        if _append_audit_delegue(data_dir, app, line, audit_owner):
            return
        raise PermissionError(errno.EACCES, "Permission denied", str(chemin))
    cible_owner = (
        _target_owner(chemin) if chemin.exists() else None
    ) or owner or _target_owner(data_dir)
    descriptor = os.open(
        chemin,
        os.O_WRONLY | os.O_CREAT | os.O_APPEND,
        0o600,
    )
    try:
        os.write(descriptor, line.encode("utf-8"))
    finally:
        os.close(descriptor)
    if _est_root():
        try:
            os.chmod(chemin, 0o600)
        except OSError:
            pass
    _give_back_to_owner(chemin, cible_owner)


def _read_stdin_password():
    line = sys.stdin.readline()
    if not line:
        raise AdminCliError("Aucun mot de passe reçu sur l'entrée standard.")
    password = line.rstrip("\r\n")
    if not password:
        raise AdminCliError("Le mot de passe lu sur l'entrée standard est vide.")
    return password


# ── Statut ───────────────────────────────────────────────────────────────────

def _status_entry(root, app, data_dir=None):
    path = _app_path(root, app, data_dir)
    if app == "fabinventory":
        return _status_fabinventory(app, path)
    entry = {
        "app": app,
        "kind": "json",
        "path": str(path),
        "exists": path.is_file(),
        "must_change": None,
        "session_version": None,
        "mtime": "",
        "mode": "",
        "error": "",
    }
    if not path.exists():
        return entry
    try:
        data = _read_json(path)
        entry["must_change"] = bool(data.get("must_change_password", False))
        try:
            entry["session_version"] = max(0, int(data.get("session_version", 0)))
        except (TypeError, ValueError):
            entry["session_version"] = 0
        info = path.stat()
        entry["mtime"] = datetime.fromtimestamp(info.st_mtime).isoformat(
            timespec="seconds"
        )
        entry["mode"] = oct(stat.S_IMODE(info.st_mode))
    except (OSError, AdminCliError) as exc:
        entry["error"] = str(exc)
    return entry


def _etat_compagnons_sqlite(base: Path) -> dict[str, bool]:
    """Presence des compagnons SQLite avant une lecture."""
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


def _nettoyer_compagnons_sqlite(base: Path, avant: dict[str, bool]) -> None:
    """Retire les sidecars crees par notre lecture et repare un blocage.

    Une ouverture `mode=ro` d'une base en mode WAL cree un `-shm` (32768 o)
    et un `-wal` vide si le dossier est inscriptible. Cote hote, ces fichiers
    appartiennent a l'operateur (1000:1000) et bloquent ensuite les ecritures
    du conteneur `app` (100:101). On retire aussi un `-wal` vide et un `-shm`
    deja laisses par l'operateur sur une base qui ne lui appartient pas.
    """
    try:
        uid = os.geteuid()
    except AttributeError:
        uid = None
    wal = base.with_name(base.name + "-wal")
    cree_wal = not avant.get("-wal") and wal.exists()
    try:
        wal_non_vide = cree_wal and wal.stat().st_size > 0
    except OSError:
        wal_non_vide = True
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


@contextmanager
def _base_fabinventory_ro(path: Path, timeout: float = 5):
    """Lecture seule sans laisser de `-wal`/`-shm` a l'operateur."""
    avant = _etat_compagnons_sqlite(path)
    connexion = None
    try:
        connexion = sqlite3.connect(
            f"file:{path}?mode=ro", uri=True, timeout=timeout
        )
        connexion.row_factory = sqlite3.Row
        yield connexion
    finally:
        if connexion is not None:
            connexion.close()
        _nettoyer_compagnons_sqlite(path, avant)


def _status_fabinventory(app, path):
    entry = {
        "app": app,
        "kind": "sqlite",
        "path": str(path),
        "exists": path.is_file(),
        "must_change": None,
        "session_version": None,
        "mtime": "",
        "mode": "",
        "error": "",
    }
    if not path.exists():
        return entry
    try:
        info = path.stat()
        entry["mtime"] = datetime.fromtimestamp(info.st_mtime).isoformat(
            timespec="seconds"
        )
        entry["mode"] = oct(stat.S_IMODE(info.st_mode))
        with _base_fabinventory_ro(path, timeout=5) as connection:
            nom = connection.execute(
                "SELECT value FROM app_meta WHERE key = 'suite_admin_username'"
            ).fetchone()
            username = (nom["value"] if nom else "") or "admin"
            compte = connection.execute(
                "SELECT password_hash FROM admin_users WHERE username = ?",
                (username,),
            ).fetchone()
            legacy = False
            if compte and compte["password_hash"]:
                legacy = verify_hash(compte["password_hash"], "1234")
            epoch = connection.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()
            entry["must_change"] = legacy
            try:
                entry["session_version"] = max(0, int(epoch["value"])) if epoch else 0
            except (TypeError, ValueError):
                entry["session_version"] = 0
    except (OSError, sqlite3.Error) as exc:
        entry["error"] = f"{path} : {exc}"
    return entry


def _print_status(entries):
    headers = ("APP", "EXISTE", "CHANGEMENT", "VERSION", "MODIFIE", "DROITS")
    rows = []
    for entry in entries:
        if entry["error"]:
            rows.append(
                (entry["app"], "erreur", "-", "-", "-", entry["error"])
            )
            continue
        rows.append(
            (
                entry["app"],
                "oui" if entry["exists"] else "non",
                "oui" if entry["must_change"] else "non",
                "-" if entry["session_version"] is None else entry["session_version"],
                entry["mtime"] or "-",
                entry["mode"] or "-",
            )
        )
    widths = [
        max(len(headers[i]), *(len(str(row[i])) for row in rows))
        for i in range(len(headers))
    ]
    print("  ".join(headers[i].ljust(widths[i]) for i in range(len(headers))))
    print("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        print("  ".join(str(row[i]).ljust(widths[i]) for i in range(len(headers))))
    for entry in entries:
        if entry["path"]:
            print(f"  {entry['app']}: {entry['path']}")


# ── Reset JSON ───────────────────────────────────────────────────────────────

def _reset_json(
    root,
    app,
    password,
    force_change,
    dry_run,
    data_dir=None,
    username=None,
    credential_id=None,
):
    path = _auth_path(root, app, data_dir)
    data = _read_json(path) if path.exists() else None
    previous_version = 0
    if data:
        try:
            previous_version = max(0, int(data.get("session_version", 0)))
        except (TypeError, ValueError):
            previous_version = 0
    new_version = previous_version + 1
    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")

    result = {
        "app": app,
        "kind": "json",
        "path": str(path),
        "backup": None,
        "session_version": new_version,
        "dry_run": bool(dry_run),
    }
    if dry_run:
        return result

    owner = _target_owner(path)
    backup_owner_error = ""
    try:
        backup, backup_owner_error = (
            _backup_file(path, owner) if path.exists() else (None, "")
        )
    except OSError as exc:
        raise AdminCliError(
            "sauvegarde impossible : " + _permission_message(path.parent, exc)
        ) from None
    payload = dict(data or {})
    cible = str(
        username if username is not None else (payload.get("username") or "admin")
    ).strip()
    probleme = username_error(cible)
    if probleme:
        raise AdminCliError(probleme)
    payload["username"] = cible
    payload["password_hash"] = hash_password(password)
    payload["must_change_password"] = bool(force_change)
    payload["session_version"] = new_version
    payload["suite_credential_id"] = credential_id or secrets.token_hex(12)
    payload["password_changed_at"] = now
    payload["updated_at"] = now
    try:
        _write_json_atomic(path, payload)
    except OSError as exc:
        raise AdminCliError(_permission_message(path.parent, exc)) from None
    if not _give_back_to_owner(path, owner):
        result["owner_error"] = _owner_error(path, owner)
    if backup_owner_error:
        result["backup_owner_error"] = backup_owner_error
    # Le mot de passe est deja ecrit. Un audit refuse ne doit pas transformer
    # ce succes en echec : l'avertissement suffit, et le secret reste rendu.
    try:
        _append_audit(path.parent, app, new_version, force_change, owner)
    except OSError as exc:
        audit_path = path.parent / "audit.log"
        cible = audit_path if audit_path.exists() else path.parent
        result["audit_error"] = "audit non écrit : " + _audit_error_details(
            cible, exc
        )
    result["backup"] = str(backup) if backup else None
    return result


# ── Reset FabInventory ───────────────────────────────────────────────────────

def _connect_sqlite(path, wait):
    connection = sqlite3.connect(path, timeout=max(0.5, float(wait or 5)))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=%d" % int(max(0.5, float(wait or 5)) * 1000))
    return connection


def _reset_fabinventory(
    root,
    password,
    force_change,
    wait,
    dry_run,
    username=None,
    credential_id=None,
):
    path = _fabinventory_path(root)
    if not path.is_file():
        raise AdminCliError(f"{path} : base FabInventory introuvable.")
    owner = _target_owner(path)
    try:
        connection = _connect_sqlite(path, wait)
    except sqlite3.Error as exc:
        raise AdminCliError(
            f"base FabInventory non accessible : {path}. "
            + _permission_message(path.parent, exc)
        ) from None
    try:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if "admin_users" not in tables or "app_meta" not in tables:
            raise AdminCliError(
                f"{path} : schéma FabInventory incomplet (admin_users/app_meta)."
            )
        epoch_row = connection.execute(
            "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
        ).fetchone()
        try:
            previous_epoch = max(0, int(epoch_row["value"])) if epoch_row else 0
        except (TypeError, ValueError):
            previous_epoch = 0
        new_epoch = previous_epoch + 1

        result = {
            "app": "fabinventory",
            "kind": "sqlite",
            "path": str(path),
            "backup": None,
            "session_version": new_epoch,
            "dry_run": bool(dry_run),
        }
        if dry_run:
            return result

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        index = 1
        while backup.exists():
            backup = path.with_name(f"{path.name}.bak-{stamp}-{index}")
            index += 1
        try:
            target = sqlite3.connect(backup)
        except sqlite3.Error as exc:
            raise AdminCliError(
                "sauvegarde FabInventory impossible : "
                + _permission_message(path.parent, exc)
            ) from None
        try:
            connection.backup(target)
        finally:
            target.close()
        try:
            os.chmod(backup, 0o600)
        except OSError:
            pass
        if not _give_back_to_owner(backup, owner):
            result["backup_owner_error"] = _owner_error(backup, owner)

        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(admin_users)")
        }
        meta_username = connection.execute(
            "SELECT value FROM app_meta WHERE key = ?", (SUITE_USERNAME_META,)
        ).fetchone()
        ancien_nom = (
            str(meta_username["value"]).strip()
            if meta_username and str(meta_username["value"] or "").strip()
            else "admin"
        )
        cible = str(username if username is not None else ancien_nom).strip()
        probleme = username_error(cible)
        if probleme:
            raise AdminCliError(probleme)
        existant = connection.execute(
            "SELECT id FROM admin_users WHERE username = ?", (cible,)
        ).fetchone()
        ancien = None
        if ancien_nom != cible:
            ancien = connection.execute(
                "SELECT id FROM admin_users WHERE username = ?", (ancien_nom,)
            ).fetchone()
        if existant:
            connection.execute(
                "UPDATE admin_users SET password_hash = ?, is_active = 1 WHERE id = ?"
                if "is_active" in columns
                else "UPDATE admin_users SET password_hash = ? WHERE id = ?",
                (hash_password(password), existant["id"]),
            )
            # Un ancien compte de secours qui porte encore un autre nom ne doit
            # pas rester une porte d'entrée avec son ancien mot de passe.
            if ancien and ancien["id"] != existant["id"] and "is_active" in columns:
                connection.execute(
                    "UPDATE admin_users SET is_active = 0 WHERE id = ?",
                    (ancien["id"],),
                )
            compte_id = existant["id"]
        elif ancien:
            nom_colonnes = "username = ?, password_hash = ?, is_active = 1"
            if "is_active" not in columns:
                nom_colonnes = "username = ?, password_hash = ?"
            connection.execute(
                f"UPDATE admin_users SET {nom_colonnes} WHERE id = ?",
                (cible, hash_password(password), ancien["id"]),
            )
            compte_id = ancien["id"]
        else:
            names = ["username", "password_hash"]
            values = [cible, hash_password(password)]
            if "role" in columns:
                names.append("role")
                values.append("admin")
            if "is_active" in columns:
                names.append("is_active")
                values.append(1)
            placeholders = ", ".join("?" for _ in values)
            curseur = connection.execute(
                f"INSERT INTO admin_users ({', '.join(names)}) VALUES ({placeholders})",
                values,
            )
            compte_id = curseur.lastrowid
        connection.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (SUITE_USERNAME_META, cible),
        )
        connection.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (SUITE_CREDENTIAL_META, credential_id or secrets.token_hex(12)),
        )
        connection.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('auth_epoch', ?)",
            (str(new_epoch),),
        )
        connection.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) "
            "VALUES ('auth_epoch_changed_at', ?)",
            (str(time.time()),),
        )
        try:
            connection.commit()
        except sqlite3.Error as exc:
            raise AdminCliError(
                f"écriture refusée dans la base FabInventory : {path}. "
                + _permission_message(path.parent, exc)
            ) from None
        # Ecriture faite en root dans Docker : la base et ses journaux
        # reviennent au proprietaire d'origine, sinon l'application ne peut
        # plus ouvrir la base.
        if not _give_back_to_owner(path, owner):
            result["owner_error"] = _owner_error(path, owner)
        for suffixe in ("-wal", "-shm", "-journal"):
            _give_back_to_owner(Path(str(path) + suffixe), owner)
        # L'audit est ecrit apres le mot de passe : un audit refuse ne doit
        # pas annuler une reinitialisation deja validee.
        if "audit_log" in tables:
            audit_values = _audit_valeurs_fabinventory(
                compte_id, cible, force_change, new_epoch
            )
            try:
                audit_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(audit_log)")
                }
                names = [name for name in audit_values if name in audit_columns]
                placeholders = ", ".join("?" for _ in names)
                connection.execute(
                    f"INSERT INTO audit_log ({', '.join(names)}) "
                    f"VALUES ({placeholders})",
                    [audit_values[name] for name in names],
                )
                connection.commit()
            except sqlite3.Error as exc:
                connection.rollback()
                ecrit = False
                if _est_erreur_droits_sqlite(exc):
                    ecrit = _audit_fabinventory_delegue(
                        path, audit_values, owner
                    )
                if not ecrit:
                    result["audit_error"] = (
                        "audit non écrit : "
                        + _audit_error_details(
                            path, exc, label="journal d'audit FabInventory"
                        )
                    )
        result["backup"] = str(backup)
        return result
    finally:
        connection.close()


# ── État des comptes, sans aucun secret ────────────────────────────────────

def _state_json(path, app):
    entry = {
        "app": app,
        "kind": "json",
        "path": str(path),
        "exists": path.is_file(),
        "username": "",
        "credential_id": "",
        "error": "",
    }
    if not entry["exists"]:
        return entry
    try:
        data = _read_json(path)
        entry["username"] = str(data.get("username") or "admin")
        entry["credential_id"] = str(data.get(SUITE_CREDENTIAL_FIELD) or "")
    except (OSError, AdminCliError) as exc:
        entry["error"] = str(exc)
    return entry


def _state_fabinventory(path):
    entry = {
        "app": "fabinventory",
        "kind": "sqlite",
        "path": str(path),
        "exists": path.is_file(),
        "username": "",
        "credential_id": "",
        "error": "",
    }
    if not entry["exists"]:
        return entry
    try:
        with _base_fabinventory_ro(path, timeout=5) as connection:
            meta = {
                ligne["key"]: ligne["value"]
                for ligne in connection.execute(
                    "SELECT key, value FROM app_meta WHERE key IN (?, ?)",
                    (SUITE_USERNAME_META, SUITE_CREDENTIAL_META),
                )
            }
            nom = str(meta.get(SUITE_USERNAME_META) or "").strip()
            if not nom:
                ligne = connection.execute(
                    "SELECT username FROM admin_users WHERE username = 'admin'"
                ).fetchone()
                nom = ligne["username"] if ligne else "admin"
            entry["username"] = nom
            entry["credential_id"] = str(
                meta.get(SUITE_CREDENTIAL_META) or ""
            )
    except (OSError, sqlite3.Error) as exc:
        entry["error"] = f"{path} : {exc}"
    return entry


def _run_state(args):
    """Lit identifiant et marqueur commun des cinq apps, sans hash ni secret."""
    dirs = _parse_data_dirs(getattr(args, "data_dirs", ""))
    if dirs and args.data_dir:
        raise AdminCliError("Choisir --data-dir ou --data-dirs, pas les deux.")
    apps = _parse_apps(args.app)
    if dirs:
        missing = [
            app for app in apps if app != "fabinventory" and app not in dirs
        ]
        if missing:
            raise AdminCliError(
                "dossier de donnees non fourni (--data-dirs) pour "
                + ", ".join(missing)
                + "."
            )
    root = _root(args.root)
    entries = []
    errors = []
    for app in apps:
        if app == "fabinventory":
            entry = _state_fabinventory(_fabinventory_path(root))
        else:
            entry = _state_json(
                _auth_path(root, app, dirs.get(app, args.data_dir)), app
            )
        if entry["error"]:
            errors.append({"app": app, "error": entry["error"]})
        entries.append(entry)
    presents = [e for e in entries if e["exists"] and not e["error"]]
    all_present = len(presents) == len(entries) and bool(entries)
    usernames = [e["username"] for e in presents]
    ids = [e["credential_id"] for e in presents]
    same_username = bool(all_present and len({u.lower() for u in usernames}) == 1)
    same_id = bool(all_present and all(ids) and len(set(ids)) == 1)
    unified = bool(same_username and same_id)
    username = usernames[0] if unified and usernames else ""
    public_apps = [
        {
            "app": entry["app"],
            "exists": bool(entry["exists"]),
            "username": entry["username"],
            "error": entry["error"],
        }
        for entry in entries
    ]
    payload = {
        "apps": public_apps,
        "unified": unified,
        "different": not unified,
        "username": username,
        "errors": errors,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for entry in entries:
            etat = "OK" if entry["exists"] and not entry["error"] else "ERREUR"
            nom = entry["username"] or "-"
            print(f"[{etat}] {entry['app']} : identifiant {nom}")
            if entry["error"]:
                print(f"  {entry['error']}", file=sys.stderr)
        if unified:
            print(f"Compte de secours unifie : {username}")
        else:
            print("Comptes de secours differents selon les applications.")
    return 0 if not errors else 1


# ── Relecture sans écriture ────────────────────────────────────────────────

def _verify_json(path, password, username=None):
    data = _read_json(path)
    if data is None:
        raise AdminCliError(f"{path} : compte administrateur absent.")
    if username is not None:
        attendu = str(data.get("username") or "admin")
        if str(username).strip().lower() != attendu.lower():
            return False
    return verify_hash(data.get("password_hash"), password)


def _verify_fabinventory(path, password, wait, username=None):
    if not path.is_file():
        raise AdminCliError(f"{path} : base FabInventory introuvable.")
    avant = _etat_compagnons_sqlite(path)
    try:
        connection = sqlite3.connect(
            f"file:{path}?mode=ro", uri=True, timeout=max(0.5, float(wait or 5))
        )
        connection.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        _nettoyer_compagnons_sqlite(path, avant)
        raise AdminCliError(
            f"base FabInventory non accessible : {path}. "
            + _permission_message(path.parent, exc)
        ) from None
    try:
        if username is None:
            meta = connection.execute(
                "SELECT value FROM app_meta WHERE key = ?", (SUITE_USERNAME_META,)
            ).fetchone()
            username = (
                str(meta["value"]).strip()
                if meta and str(meta["value"] or "").strip()
                else "admin"
            )
        row = connection.execute(
            "SELECT password_hash FROM admin_users WHERE username = ?",
            (str(username).strip(),),
        ).fetchone()
        if not row:
            raise AdminCliError(
                f"{path} : compte admin « {str(username).strip()} » absent de la base."
            )
        return verify_hash(row["password_hash"], password)
    except sqlite3.Error as exc:
        raise AdminCliError(
            f"base FabInventory illisible : {path} ({exc}). "
            "Ferme FabInventory, puis reessaie."
        ) from None
    finally:
        connection.close()
        _nettoyer_compagnons_sqlite(path, avant)


def _run_verify(args):
    """Relit les cinq comptes et dit lequel accepte le mot de passe.

    Aucune ecriture : ni sauvegarde, ni version de session, ni audit. C'est
    la preuve demandee apres un changement : les cinq acceptent, ou la liste
    exacte des applications qui refusent.
    """
    if not args.password_stdin:
        raise AdminCliError("auth verify lit le mot de passe avec --password-stdin.")
    dirs = _parse_data_dirs(getattr(args, "data_dirs", ""))
    if dirs and args.data_dir:
        raise AdminCliError("Choisir --data-dir ou --data-dirs, pas les deux.")
    apps = _parse_apps(args.app)
    if dirs:
        missing = [
            app for app in apps if app != "fabinventory" and app not in dirs
        ]
        if missing:
            raise AdminCliError(
                "dossier de donnees non fourni (--data-dirs) pour "
                + ", ".join(missing)
                + "."
            )
    password = _read_stdin_password()
    username = getattr(args, "username", None)
    if username is not None:
        username = str(username).strip()
        probleme = username_error(username)
        if probleme:
            raise AdminCliError(probleme)
    root = _root(args.root)
    results = []
    errors = []
    for app in apps:
        try:
            if app == "fabinventory":
                ok = _verify_fabinventory(
                    _fabinventory_path(root), password, args.wait, username
                )
                path = _fabinventory_path(root)
            else:
                path = _auth_path(root, app, dirs.get(app, args.data_dir))
                ok = _verify_json(path, password, username)
            results.append(
                {"app": app, "ok": bool(ok), "path": str(path), "error": ""}
            )
        except (AdminCliError, OSError, sqlite3.Error) as exc:
            errors.append({"app": app, "error": str(exc)})
    if args.json:
        print(
            json.dumps(
                {"results": results, "errors": errors}, ensure_ascii=False, indent=2
            )
        )
    else:
        for result in results:
            etat = "OK" if result["ok"] else "REFUSE"
            print(f"[{etat}] {result['app']} : {result['path']}")
        for error in errors:
            print(f"[ERREUR] {error['app']} : {error['error']}", file=sys.stderr)
    refuse = any(not result["ok"] for result in results)
    return 0 if not refuse and not errors else 1


# ── CLI ──────────────────────────────────────────────────────────────────────

def _add_common(parser):
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent),
        help="Racine d'installation de la suite (défaut : dossier du script).",
    )
    parser.add_argument("--json", action="store_true", help="Sortie machine.")
    parser.add_argument(
        "--data-dir",
        default=None,
        metavar="DOSSIER",
        help=(
            "Dossier de donnees d'une application JSON (ex. PretGo/docker-data/data). "
            "Remplace --root pour localiser admin_auth.json."
        ),
    )


def _parse_apps(value):
    """« all », un nom, ou une liste « fabhome,pretgo » -> tuple d'applications."""
    texte = str(value or "all").strip().lower()
    if texte == "all":
        return APP_NAMES
    apps = []
    for morceau in texte.split(","):
        nom = morceau.strip()
        if not nom:
            continue
        if nom not in APP_NAMES:
            raise AdminCliError(
                f"application inconnue : {nom!r} (attendu : "
                + ", ".join(("all",) + APP_NAMES)
                + ")."
            )
        if nom not in apps:
            apps.append(nom)
    if not apps:
        raise AdminCliError("aucune application demandee.")
    return tuple(apps)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="suite_admin.py",
        description="Récupération admin FabLab Suite (local, sans HTTP).",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    auth = commands.add_parser("auth", help="Compte administrateur des applications.")
    actions = auth.add_subparsers(dest="auth_command", required=True)

    status = actions.add_parser("status", help="État des comptes, sans secret.")
    _add_common(status)
    status.add_argument(
        "--app",
        default="all",
        metavar="APP[,APP]",
        help="Application, liste separee par des virgules, ou all (defaut).",
    )

    reset = actions.add_parser("reset", help="Réinitialiser un compte admin.")
    _add_common(reset)
    reset.add_argument(
        "--app",
        required=True,
        metavar="APP[,APP]",
        help="Application, liste « fabhome,pretgo », ou all.",
    )
    reset.add_argument(
        "--username",
        default=None,
        metavar="IDENTIFIANT",
        help="Identifiant du compte de secours (défaut : identifiant existant ou admin).",
    )
    reset.add_argument(
        "--generate",
        action="store_true",
        help="Générer un mot de passe et l'afficher une fois.",
    )
    reset.add_argument(
        "--password-stdin",
        action="store_true",
        help="Lire le mot de passe sur l'entrée standard (jamais en argument).",
    )
    reset.add_argument("--dry-run", action="store_true", help="Ne rien écrire.")
    reset.add_argument(
        "--data-dirs",
        default="",
        metavar="APP=DOSSIER,...",
        help=(
            "Dossiers reels des applications JSON, ex. "
            "\"fabhome=/srv/fabsuite/FabHome/data,pretgo=/srv/fabsuite/PretGo/docker-data/data\". "
            "Avec --app all : un dossier absent est une erreur, jamais une "
            "retombee sur --root. FabInventory garde FABINVENTORY_DB_PATH."
        ),
    )
    reset.add_argument(
        "--show-password",
        action="store_true",
        help="Avec --json, inclure le mot de passe généré.",
    )
    reset.add_argument(
        "--yes",
        "--confirm",
        dest="yes",
        action="store_true",
        help="Confirmer la réinitialisation (obligatoire hors --dry-run).",
    )
    reset.add_argument(
        "--wait",
        type=float,
        default=0,
        metavar="SECONDES",
        help="Attendre un éventuel verrou SQLite (FabInventory).",
    )
    reset.add_argument(
        "--force-change",
        dest="force_change",
        action="store_true",
        default=True,
        help="Imposer le changement à la prochaine connexion (défaut).",
    )
    reset.add_argument(
        "--no-force-change",
        dest="force_change",
        action="store_false",
        help="Ne pas imposer le changement (exige --i-know).",
    )
    reset.add_argument(
        "--i-know",
        action="store_true",
        help="Confirme --no-force-change.",
    )

    verify = actions.add_parser(
        "verify", help="Relire les comptes : disent-ils oui au meme mot de passe ?"
    )
    _add_common(verify)
    verify.add_argument(
        "--app",
        default="all",
        metavar="APP[,APP]",
        help="Application, liste « fabhome,pretgo », ou all (defaut).",
    )
    verify.add_argument(
        "--username",
        default=None,
        metavar="IDENTIFIANT",
        help="Vérifier aussi l'identifiant du compte (défaut : identifiant du compte).",
    )
    verify.add_argument(
        "--password-stdin",
        action="store_true",
        required=True,
        help="Lire le mot de passe sur l'entree standard (jamais en argument).",
    )
    verify.add_argument(
        "--data-dirs",
        default="",
        metavar="APP=DOSSIER,...",
        help="Dossiers reels des applications JSON (meme format que reset).",
    )
    verify.add_argument(
        "--wait",
        type=float,
        default=0,
        metavar="SECONDES",
        help="Attendre un eventuel verrou SQLite (FabInventory).",
    )

    state = actions.add_parser(
        "state",
        help="Identifier les comptes de secours des cinq apps, sans secret.",
    )
    _add_common(state)
    state.add_argument(
        "--app",
        default="all",
        metavar="APP[,APP]",
        help="Application, liste « fabhome,pretgo », ou all (defaut).",
    )
    state.add_argument(
        "--data-dirs",
        default="",
        metavar="APP=DOSSIER,...",
        help="Dossiers reels des applications JSON (meme format que reset).",
    )
    return parser


def _run_status(args):
    if args.data_dir and args.app == "all":
        raise AdminCliError("--data-dir n'est pas compatible avec --app all.")
    if args.data_dir and args.app == "fabinventory":
        raise AdminCliError(
            "--data-dir ne s'applique pas a FabInventory (SQLite) ; "
            "utilisez FABINVENTORY_DB_PATH."
        )
    apps = _parse_apps(args.app)
    entries = [
        _status_entry(_root(args.root), app, args.data_dir) for app in apps
    ]
    if args.json:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
    else:
        _print_status(entries)
    return 0 if not any(entry["error"] for entry in entries) else 1


def _parse_data_dirs(value):
    """« fabhome=/a,pretgo=/b » -> ``{app: Path}``. Erreur lisible sinon."""
    mapping = {}
    texte = str(value or "").strip()
    if not texte:
        return mapping
    for morceau in texte.split(","):
        morceau = morceau.strip()
        if not morceau:
            continue
        app, separateur, chemin = morceau.partition("=")
        app = app.strip().lower()
        chemin = chemin.strip()
        if not separateur or app not in APP_NAMES or not chemin:
            raise AdminCliError(
                f"--data-dirs attend « application=/dossier » : {morceau!r}."
            )
        if app == "fabinventory":
            raise AdminCliError(
                "--data-dirs ne s'applique pas a FabInventory (SQLite) ; "
                "utilisez FABINVENTORY_DB_PATH."
            )
        dossier = Path(chemin).expanduser().resolve()
        if not dossier.is_dir():
            raise AdminCliError(f"{dossier} : dossier de donnees introuvable.")
        mapping[app] = dossier
    return mapping


def _credential_id_partage(root, apps, dirs, data_dir, username, password, wait):
    """Réutilise le marqueur commun si le compte reste identique aux autres.

    Une reprise après échec partiel réécrit une seule application : elle doit
    garder le marqueur des quatre autres uniquement si l'identifiant et le mot
    de passe sont déjà acceptés par ces quatre applications. Sinon un nouveau
    marqueur est créé, et l'état signale des comptes différents.
    """
    if not username or len(set(apps)) >= len(APP_NAMES):
        return secrets.token_hex(12)
    autres = [app for app in APP_NAMES if app not in apps]
    marqueurs = set()
    noms = []
    chemins = {}
    for app in autres:
        try:
            if app == "fabinventory":
                chemin = _fabinventory_path(root)
                entry = _state_fabinventory(chemin)
            else:
                chemin = _auth_path(root, app, dirs.get(app, data_dir))
                entry = _state_json(chemin, app)
        except (AdminCliError, OSError, sqlite3.Error):
            return secrets.token_hex(12)
        if entry["error"] or not entry["exists"] or not entry["credential_id"]:
            return secrets.token_hex(12)
        marqueurs.add(entry["credential_id"])
        noms.append(entry["username"])
        chemins[app] = chemin
    if len(marqueurs) != 1:
        return secrets.token_hex(12)
    if (
        len({nom.lower() for nom in noms}) != 1
        or noms[0].lower() != str(username).strip().lower()
    ):
        return secrets.token_hex(12)
    for app in autres:
        try:
            if app == "fabinventory":
                ok = _verify_fabinventory(chemins[app], password, wait, username)
            else:
                ok = _verify_json(chemins[app], password, username)
        except (AdminCliError, OSError, sqlite3.Error):
            ok = False
        if not ok:
            return secrets.token_hex(12)
    return next(iter(marqueurs))


def _run_reset(args):
    if args.generate == args.password_stdin:
        raise AdminCliError("Choisir exactement --generate ou --password-stdin.")
    if args.generate and args.json and not args.show_password:
        raise AdminCliError("--generate avec --json exige --show-password.")
    if not args.force_change and not args.i_know:
        raise AdminCliError("--no-force-change exige --i-know.")
    if not args.yes and not args.dry_run:
        raise AdminCliError(
            "La reinitialisation exige une confirmation explicite : "
            "ajoutez --yes (ou --confirm)."
        )
    if args.data_dir and args.app == "all":
        raise AdminCliError("--data-dir n'est pas compatible avec --app all.")
    if args.data_dir and args.app == "fabinventory":
        raise AdminCliError(
            "--data-dir ne s'applique pas a FabInventory (SQLite) ; "
            "utilisez FABINVENTORY_DB_PATH."
        )
    dirs = _parse_data_dirs(getattr(args, "data_dirs", ""))
    if dirs and args.data_dir:
        raise AdminCliError("Choisir --data-dir ou --data-dirs, pas les deux.")
    if args.data_dir:
        data_path = Path(args.data_dir).expanduser().resolve()
        if not data_path.is_dir():
            raise AdminCliError(f"{data_path} : dossier de donnees introuvable.")
        if not (data_path / AUTH_FILENAME).is_file():
            raise AdminCliError(
                f"{data_path / AUTH_FILENAME} : compte administrateur introuvable."
            )

    username = getattr(args, "username", None)
    if username is not None:
        username = str(username).strip()
        probleme = username_error(username)
        if probleme:
            raise AdminCliError(probleme)
    apps = _parse_apps(args.app)
    root = _root(args.root)
    password = None
    if not args.dry_run:
        if args.generate:
            password = generate_password()
        else:
            password = _read_stdin_password()
        # Meme regle que les cinq applications, et avant toute ecriture :
        # aucune sauvegarde, aucun fichier touche.
        problem = password_error(password)
        if problem:
            raise AdminCliError(problem)

    if len(apps) > 1 and not args.json and not args.dry_run:
        print("Applications concernées : " + ", ".join(apps))
    results = []
    errors = []
    sans_dossier = set()
    if dirs:
        # Avec des dossiers explicites, aucune retombee sur --root : un app
        # sans dossier est dite en erreur, jamais ecrite au mauvais endroit.
        for app in apps:
            if app != "fabinventory" and app not in dirs:
                sans_dossier.add(app)
                errors.append(
                    {
                        "app": app,
                        "error": "dossier de donnees non fourni (--data-dirs).",
                    }
                )
    if args.dry_run:
        credential_id = ""
    else:
        credential_id = _credential_id_partage(
            root,
            apps,
            dirs,
            args.data_dir,
            username,
            password,
            args.wait,
        )
    for app in apps:
        if app in sans_dossier:
            continue
        try:
            if app == "fabinventory":
                result = _reset_fabinventory(
                    root,
                    password,
                    args.force_change,
                    args.wait,
                    args.dry_run,
                    username,
                    credential_id,
                )
            else:
                result = _reset_json(
                    root,
                    app,
                    password,
                    args.force_change,
                    args.dry_run,
                    dirs.get(app, args.data_dir),
                    username,
                    credential_id,
                )
            if not args.dry_run:
                # Relecture immédiate : un écran ne dit « enregistré » que si
                # le compte écrit accepte vraiment le nouveau mot de passe.
                try:
                    if app == "fabinventory":
                        verifie = _verify_fabinventory(
                            _fabinventory_path(root), password, args.wait, username
                        )
                    else:
                        verifie = _verify_json(
                            _auth_path(root, app, dirs.get(app, args.data_dir)),
                            password,
                            username,
                        )
                    verif_erreur = ""
                except (AdminCliError, OSError, sqlite3.Error) as exc:
                    verifie = False
                    verif_erreur = str(exc)
                result["verified"] = bool(verifie)
                if not verifie:
                    errors.append(
                        {
                            "app": app,
                            "error": verif_erreur
                            or (
                                "le fichier a été écrit, mais le compte refuse "
                                "ensuite le nouveau mot de passe."
                            ),
                        }
                    )
            if not args.dry_run and args.generate and not args.json:
                result["password"] = password
            elif not args.dry_run and args.show_password:
                result["password"] = password
            results.append(result)
        except (AdminCliError, OSError, sqlite3.Error) as exc:
            errors.append({"app": app, "error": str(exc)})

    if args.json:
        print(json.dumps({"results": results, "errors": errors}, ensure_ascii=False, indent=2))
    else:
        for result in results:
            if result["dry_run"]:
                print(
                    f"[dry-run] {result['app']} : version "
                    f"{result['session_version']}, aucun fichier modifié."
                )
                continue
            print(
                f"[OK] {result['app']} : version {result['session_version']}"
                + (f", sauvegarde {result['backup']}" if result.get("backup") else "")
            )
        for error in errors:
            print(f"[ERREUR] {error['app']} : {error['error']}", file=sys.stderr)
        if args.generate and results and not args.dry_run:
            print("Mot de passe généré (affiché une seule fois) : " + password)
    return 0 if not errors else 1


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.auth_command == "status":
            return _run_status(args)
        if args.auth_command == "state":
            return _run_state(args)
        if args.auth_command == "verify":
            return _run_verify(args)
        return _run_reset(args)
    except AdminCliError as exc:
        print(f"[ERREUR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
