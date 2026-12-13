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
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import stat
import sys
import tempfile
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

APP_NAMES = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
APP_DIRS = {
    "fabhome": "FabHome",
    "fabtrack": "Fabtrack",
    "pretgo": "PretGo",
    "fabboard": "FabBoard",
}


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

def hash_password(password):
    """Produit ``scrypt:32768:8:1$<salt>$<hash>``, format vérifié par Werkzeug."""
    if not password:
        raise AdminCliError("Le mot de passe ne peut pas être vide.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AdminCliError(
            f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} "
            "caracteres."
        )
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
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise


def _backup_path(path):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-{stamp}")
    index = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-{stamp}-{index}")
        index += 1
    return candidate


def _backup_file(path):
    backup = _backup_path(path)
    shutil.copy2(path, backup)
    try:
        os.chmod(backup, 0o600)
    except OSError:
        pass
    return backup


def _append_audit(data_dir, app, session_version, force_change):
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
    descriptor = os.open(
        data_dir / "audit.log",
        os.O_WRONLY | os.O_CREAT | os.O_APPEND,
        0o600,
    )
    try:
        os.write(descriptor, line.encode("utf-8"))
    finally:
        os.close(descriptor)
    try:
        os.chmod(data_dir / "audit.log", 0o600)
    except OSError:
        pass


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
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            flag = connection.execute(
                "SELECT value FROM app_meta WHERE key = 'admin_password_is_default'"
            ).fetchone()
            epoch = connection.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()
            entry["must_change"] = bool(flag and flag["value"] == "1")
            try:
                entry["session_version"] = max(0, int(epoch["value"])) if epoch else 0
            except (TypeError, ValueError):
                entry["session_version"] = 0
        finally:
            connection.close()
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

def _reset_json(root, app, password, force_change, dry_run, data_dir=None):
    path = _auth_path(root, app, data_dir)
    data = _read_json(path) if path.exists() else None
    previous_version = 0
    if data:
        try:
            previous_version = max(0, int(data.get("session_version", 0)))
        except (TypeError, ValueError):
            previous_version = 0
    new_version = previous_version + 1
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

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

    backup = _backup_file(path) if path.exists() else None
    payload = dict(data or {})
    payload["username"] = str(payload.get("username") or "admin")
    payload["password_hash"] = hash_password(password)
    payload["must_change_password"] = bool(force_change)
    payload["session_version"] = new_version
    payload["password_changed_at"] = now
    payload["updated_at"] = now
    _write_json_atomic(path, payload)
    _append_audit(path.parent, app, new_version, force_change)
    result["backup"] = str(backup) if backup else None
    return result


# ── Reset FabInventory ───────────────────────────────────────────────────────

def _connect_sqlite(path, wait):
    connection = sqlite3.connect(path, timeout=max(0.5, float(wait or 5)))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=%d" % int(max(0.5, float(wait or 5)) * 1000))
    return connection


def _reset_fabinventory(root, password, force_change, wait, dry_run):
    path = _fabinventory_path(root)
    if not path.is_file():
        raise AdminCliError(f"{path} : base FabInventory introuvable.")
    connection = _connect_sqlite(path, wait)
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
        target = sqlite3.connect(backup)
        try:
            connection.backup(target)
        finally:
            target.close()
        try:
            os.chmod(backup, 0o600)
        except OSError:
            pass

        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(admin_users)")
        }
        existing = connection.execute(
            "SELECT id FROM admin_users WHERE username = 'admin'"
        ).fetchone()
        if existing:
            connection.execute(
                "UPDATE admin_users SET password_hash = ?, is_active = 1 WHERE id = ?"
                if "is_active" in columns
                else "UPDATE admin_users SET password_hash = ? WHERE id = ?",
                (hash_password(password), existing["id"]),
            )
        else:
            names = ["username", "password_hash"]
            values = ["admin", hash_password(password)]
            if "role" in columns:
                names.append("role")
                values.append("admin")
            if "is_active" in columns:
                names.append("is_active")
                values.append(1)
            placeholders = ", ".join("?" for _ in values)
            connection.execute(
                f"INSERT INTO admin_users ({', '.join(names)}) VALUES ({placeholders})",
                values,
            )
        connection.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) "
            "VALUES ('admin_password_is_default', ?)",
            ("1" if force_change else "0",),
        )
        connection.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('auth_epoch', ?)",
            (str(new_epoch),),
        )
        if "audit_log" in tables:
            audit_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(audit_log)")
            }
            audit_values = {
                "username": "cli",
                "user_id": None,
                "action": "auth_reset_cli",
                "target_type": "admin_users",
                "target_id": existing["id"] if existing else None,
                "target_label": "admin",
                "summary": (
                    f"Réinitialisation CLI (force_change={bool(force_change)}, "
                    f"session_version={new_epoch})"
                ),
                "ip": "local",
            }
            names = [name for name in audit_values if name in audit_columns]
            placeholders = ", ".join("?" for _ in names)
            connection.execute(
                f"INSERT INTO audit_log ({', '.join(names)}) VALUES ({placeholders})",
                [audit_values[name] for name in names],
            )
        connection.commit()
        result["backup"] = str(backup)
        return result
    finally:
        connection.close()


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
    status.add_argument("--app", choices=("all",) + APP_NAMES, default="all")

    reset = actions.add_parser("reset", help="Réinitialiser un compte admin.")
    _add_common(reset)
    reset.add_argument("--app", choices=("all",) + APP_NAMES, required=True)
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
    return parser


def _run_status(args):
    if args.data_dir and args.app == "all":
        raise AdminCliError("--data-dir n'est pas compatible avec --app all.")
    if args.data_dir and args.app == "fabinventory":
        raise AdminCliError(
            "--data-dir ne s'applique pas a FabInventory (SQLite) ; "
            "utilisez FABINVENTORY_DB_PATH."
        )
    apps = APP_NAMES if args.app == "all" else (args.app,)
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
    if dirs and args.app != "all":
        raise AdminCliError("--data-dirs exige --app all.")
    if args.data_dir:
        data_path = Path(args.data_dir).expanduser().resolve()
        if not data_path.is_dir():
            raise AdminCliError(f"{data_path} : dossier de donnees introuvable.")
        if not (data_path / AUTH_FILENAME).is_file():
            raise AdminCliError(
                f"{data_path / AUTH_FILENAME} : compte administrateur introuvable."
            )

    apps = APP_NAMES if args.app == "all" else (args.app,)
    root = _root(args.root)
    password = None
    if not args.dry_run:
        if args.generate:
            password = generate_password()
        else:
            password = _read_stdin_password()
        if password and len(password) < MIN_PASSWORD_LENGTH:
            # Avant toute ecriture : aucune sauvegarde, aucun fichier touche.
            raise AdminCliError(
                f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} "
                "caracteres."
            )

    if args.app == "all" and not args.json and not args.dry_run:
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
                )
            else:
                result = _reset_json(
                    root,
                    app,
                    password,
                    args.force_change,
                    args.dry_run,
                    dirs.get(app, args.data_dir),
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
        return _run_reset(args)
    except AdminCliError as exc:
        print(f"[ERREUR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
