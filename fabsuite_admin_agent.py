#!/usr/bin/env python3
"""Agent local des mots de passe FabLab Suite.

Un seul travail : quand une application demande un changement de mot de passe
administrateur, écrire le même mot de passe dans les cinq applications, puis
relire les cinq comptes pour le prouver.

L'agent tourne dans un conteneur root dédié (service Compose ``suite-admin``).
Il voit les cinq dossiers de données en écriture et ``suite_admin.py`` en
lecture seule. Il n'a aucune entrée réseau : une socket Unix locale, dans un
dossier monté seulement dans les cinq applications.

Garde-fous :

- socket et jeton en 0600, propriétaire fixé sur l'utilisateur des applications ;
- uid du pair vérifié avant toute lecture (``SO_PEERCRED``) ; seul root
  (l'agent lui-même, pour son contrôle de santé) peut demander ``ping`` ;
- jeton aléatoire comparé en temps constant ;
- mot de passe lu sur la socket, jamais en argument, jamais journalisé ;
- une seule action à la fois (verrou ``flock``) ;
- une seule action acceptée : ``reset``. Aucun lancement de conteneur, aucune
  commande arbitraire, aucun chemin fourni par le client.

Exemple d'appel (ce que fait ``fabsuite_core/suite_password.py``) :

    {"action": "reset", "token": "...", "apps": ["fabhome", "..."]}\\n
    le-mot-de-passe\\n
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import stat
import subprocess
import sys
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows : l'agent tourne sous Linux
    fcntl = None

APP_NAMES = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
AGENT_VERSION = "1"
SOCKET_NAME = "admin.sock"
TOKEN_NAME = "token"
LOCK_NAME = "admin.lock"
MAX_REQUEST = 4096
MAX_PASSWORD = 1024
RUN_TIMEOUT = 180
TOKEN_BYTES = 32


class AgentError(Exception):
    """Erreur lisible, sans trace Python dans la réponse."""


def _app_dirs(data_root):
    """Dossiers de données des cinq applications, dans l'ordre de la suite."""
    root = Path(data_root)
    return {app: root / app for app in APP_NAMES}


def _owner_of_data_dirs(dirs):
    """(uid, gid) des applications, lu sur les dossiers réels.

    Les cinq conteneurs d'application tournent avec le même utilisateur ; le
    dossier de données appartient à cet utilisateur. On ne code donc aucun uid
    en dur : la socket et le jeton prennent ce propriétaire, sinon les
    applications ne peuvent pas se connecter.
    """
    for dossier in dirs.values():
        try:
            info = dossier.stat()
        except OSError:
            continue
        return info.st_uid, info.st_gid
    return None


def _chown(path, owner):
    """Donne le fichier a `owner` quand la plateforme sait le faire.

    `os.chown` n'existe pas sous Windows : l'agent tourne sous Linux, mais le
    module doit rester importable pour les tests et l'analyse statique.
    """
    if owner and hasattr(os, "chown"):
        os.chown(path, owner[0], owner[1])


def _write_private(path, content, owner=None):
    """Écrit un fichier 0600, puis le donne à son propriétaire."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(tmp, 0o600)
    _chown(tmp, owner)
    os.replace(tmp, path)


def _read_token(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _assurer_droits(path, mode, role):
    """Applique ``mode`` sans échouer si les droits sont déjà les bons.

    Au redémarrage, le dossier et le jeton appartiennent déjà à l'utilisateur
    des applications : un conteneur root sans CAP_FOWNER reçoit alors EPERM sur
    ``chmod``, alors que le fichier est déjà correct. On lit donc les droits
    avant d'appeler ``chmod``, et un refus n'est une erreur que si le résultat
    reste différent de ce qui est exigé.
    """
    try:
        actuel = stat.S_IMODE(path.stat().st_mode)
    except OSError as exc:
        raise AgentError(f"{role} inaccessible ({exc}).") from None
    if actuel == mode:
        return
    try:
        os.chmod(path, mode)
    except PermissionError:
        try:
            apres = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            apres = None
        if apres == mode:
            return
        raise AgentError(
            f"impossible de mettre {role} en {oct(mode)} "
            f"(droits actuels : {oct(apres) if apres is not None else 'illisibles'}) : "
            "ajoute CAP_FOWNER au conteneur de l'agent."
        ) from None


def _ensure_token(path, owner):
    token = _read_token(path)
    if token:
        return token
    token = secrets.token_hex(TOKEN_BYTES)
    _write_private(path, token + "\n", owner)
    return token


def _prepare_socket_dir(path, owner):
    """Dossier privé de la socket, propriétaire fixé, traversable par lui seul."""
    path.mkdir(parents=True, exist_ok=True)
    _assurer_droits(path, 0o700, f"le dossier de la socket ({path})")
    _chown(path, owner)


def _peer_uid(connection):
    """uid du processus connecté (Linux). Sans lui, refus."""
    try:
        credentials = connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, 12
        )
    except (AttributeError, OSError):
        return None
    import struct

    pid, uid, gid = struct.unpack("3i", credentials)
    return uid


def _json_line(payload):
    return (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")


def _read_line(connection):
    """Lit une ligne, borne la taille, refuse une ligne absente."""
    data = b""
    while len(data) <= MAX_REQUEST:
        morceau = connection.recv(1)
        if not morceau:
            break
        if morceau == b"\n":
            return data.decode("utf-8")
        data += morceau
    if len(data) > MAX_REQUEST:
        raise AgentError("demande trop longue.")
    return data.decode("utf-8")


def _read_password(connection):
    """Lit le mot de passe sur la socket : jamais en argument, jamais journalisé."""
    data = b""
    while len(data) <= MAX_PASSWORD:
        morceau = connection.recv(1)
        if not morceau:
            break
        if morceau == b"\n":
            break
        data += morceau
    if len(data) > MAX_PASSWORD:
        raise AgentError("mot de passe trop long.")
    mot_de_passe = data.decode("utf-8", errors="replace")
    if not mot_de_passe:
        raise AgentError("le mot de passe reçu est vide.")
    return mot_de_passe


def _run_suite_admin(admin_script, args, password):
    """Lance ``suite_admin.py`` avec le mot de passe sur l'entrée standard."""
    commande = [sys.executable, str(admin_script), *args]
    env = dict(os.environ)
    env.pop("FABSUITE_ADMIN_TOKEN_FILE", None)
    try:
        process = subprocess.run(
            commande,
            input=(password + "\n").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=RUN_TIMEOUT,
            env=env,
            cwd=str(Path(admin_script).parent),
        )
    except subprocess.TimeoutExpired:
        raise AgentError(
            "l'écriture n'a pas fini en 3 minutes. Action : réessaie ; si le "
            "problème continue, vérifie que le disque répond."
        ) from None
    except OSError as exc:
        raise AgentError(f"le module suite_admin.py n'a pas pu tourner ({exc}).") from None
    sortie = process.stdout.decode("utf-8", errors="replace").strip()
    erreurs = process.stderr.decode("utf-8", errors="replace").strip()
    if not sortie:
        raise AgentError(
            "le module suite_admin.py n'a rien répondu"
            + (f" ({erreurs})" if erreurs else "")
            + "."
        )
    try:
        return json.loads(sortie), process.returncode
    except json.JSONDecodeError:
        raise AgentError(
            "le module suite_admin.py a répondu autre chose que du JSON"
            + (f" : {erreurs or sortie}" if (erreurs or sortie) else "")
            + "."
        ) from None


def _normalise_apps(value):
    if not isinstance(value, list) or not value:
        raise AgentError("la demande ne nomme aucune application.")
    apps = []
    for app in value:
        nom = str(app or "").strip().lower()
        if nom not in APP_NAMES:
            raise AgentError(f"application inconnue : {nom or 'vide'}.")
        if nom not in apps:
            apps.append(nom)
    return apps


class Agent:
    def __init__(self, args):
        self.args = args
        self.admin_script = Path(args.suite_admin)
        self.dirs = _app_dirs(args.data_root)
        self.owner = (
            (args.app_uid, args.app_gid)
            if args.app_uid is not None and args.app_gid is not None
            else _owner_of_data_dirs(self.dirs)
        )
        if self.owner is None:
            raise AgentError(
                "aucun dossier de données lisible : impossible de fixer le "
                "propriétaire de la socket."
            )
        self.socket_path = Path(args.socket)
        self.token_file = Path(args.token_file)
        self.lock_file = self.socket_path.with_name(LOCK_NAME)
        _prepare_socket_dir(self.socket_path.parent, self.owner)
        self.token = _ensure_token(self.token_file, self.owner)
        _assurer_droits(self.token_file, 0o600, "le jeton de l'agent")
        _chown(self.token_file, self.owner)

    # ── Aides ───────────────────────────────────────────────────────────────

    def _dirs_argument(self, apps):
        """Dossiers existants, plus la liste des applications sans dossier.

        Un chemin manquant est nommé application par application : il ne fait
        pas échouer les autres en silence.
        """
        morceaux = []
        absents = []
        for app in apps:
            if app == "fabinventory":
                continue
            dossier = self.dirs[app]
            if not dossier.is_dir():
                absents.append(
                    {
                        "app": app,
                        "cause": (
                            f"dossier de données absent : {dossier}. "
                            "Action : lance l'installation de la suite, puis "
                            "réessaie."
                        ),
                    }
                )
                continue
            morceaux.append(f"{app}={dossier}")
        return ",".join(morceaux), absents

    def _inventory_db(self, apps):
        if "fabinventory" not in apps:
            return ""
        return str(self.dirs["fabinventory"] / "fabinventory.db")

    def _env(self, apps):
        env = dict(os.environ)
        database = self._inventory_db(apps)
        if database:
            env["FABINVENTORY_DB_PATH"] = database
        else:
            env.pop("FABINVENTORY_DB_PATH", None)
        return env

    def _verify(self, apps, password, username=None):
        args = [
            "auth",
            "verify",
            "--app",
            ",".join(apps),
            "--password-stdin",
            "--json",
        ]
        if username:
            args += ["--username", str(username)]
        dirs, _absents = self._dirs_argument(apps)
        if dirs:
            args += ["--data-dirs", dirs]
        ancien = os.environ.get("FABINVENTORY_DB_PATH")
        os.environ.update(self._env(apps))
        try:
            donnees, code = _run_suite_admin(self.admin_script, args, password)
        finally:
            if ancien is None:
                os.environ.pop("FABINVENTORY_DB_PATH", None)
            else:
                os.environ["FABINVENTORY_DB_PATH"] = ancien
        return donnees, code

    def _current_username(self, apps):
        """Identifiant de secours commun déjà en place, sinon ``admin``."""
        args = [
            "auth",
            "state",
            "--app",
            ",".join(apps),
            "--json",
        ]
        dirs, _absents = self._dirs_argument(apps)
        if dirs:
            args += ["--data-dirs", dirs]
        ancien = os.environ.get("FABINVENTORY_DB_PATH")
        os.environ.update(self._env(apps))
        try:
            donnees, code = _run_suite_admin(self.admin_script, args, "")
        except AgentError:
            return "admin"
        finally:
            if ancien is None:
                os.environ.pop("FABINVENTORY_DB_PATH", None)
            else:
                os.environ["FABINVENTORY_DB_PATH"] = ancien
        if code == 0 and isinstance(donnees, dict):
            nom = str(donnees.get("username") or "").strip()
            if nom:
                return nom
        return "admin"

    # ── Actions ─────────────────────────────────────────────────────────────

    def action_reset(self, apps, password, username=None):
        """Écrit le même identifiant et mot de passe, puis relit les cinq comptes."""
        _dirs_cibles, absents = self._dirs_argument(apps)
        manquantes = {absent["app"] for absent in absents}
        apps = [app for app in apps if app not in manquantes]
        if not apps:
            return {"ok": False, "results": [], "failed": absents}
        if username is None or not str(username).strip():
            username = self._current_username(apps)
        username = str(username).strip()
        # Tous les dossiers sont fournis pour permettre à suite_admin de
        # reconnaître un compte déjà unifié lors d'une reprise partielle.
        dirs, _absents = self._dirs_argument(APP_NAMES)
        args = [
            "auth",
            "reset",
            "--app",
            ",".join(apps),
            "--username",
            username,
            "--password-stdin",
            "--json",
            "--yes",
            "--no-force-change",
            "--i-know",
        ]
        if dirs:
            args += ["--data-dirs", dirs]
        ancien = os.environ.get("FABINVENTORY_DB_PATH")
        os.environ.update(self._env(APP_NAMES))
        try:
            ecriture, _code = _run_suite_admin(self.admin_script, args, password)
            relecture, _code = self._verify(apps, password, username)
        finally:
            if ancien is None:
                os.environ.pop("FABINVENTORY_DB_PATH", None)
            else:
                os.environ["FABINVENTORY_DB_PATH"] = ancien

        results = []
        echecs = list(absents)
        for result in ecriture.get("results") or []:
            results.append(
                {
                    "app": result.get("app"),
                    "ok": True,
                    "session_version": result.get("session_version"),
                    "path": result.get("path"),
                }
            )
        for erreur in ecriture.get("errors") or []:
            echecs.append(
                {
                    "app": erreur.get("app"),
                    "cause": erreur.get("error") or "écriture refusée.",
                }
            )

        acceptes = {
            result.get("app"): bool(result.get("ok"))
            for result in relecture.get("results") or []
        }
        for result in results:
            if acceptes.get(result["app"]) is False:
                echecs.append(
                    {
                        "app": result["app"],
                        "cause": (
                            "le fichier a été écrit, mais le compte refuse "
                            "ensuite le nouveau mot de passe."
                        ),
                    }
                )
                result["ok"] = False
        for erreur in relecture.get("errors") or []:
            echecs.append(
                {
                    "app": erreur.get("app"),
                    "cause": erreur.get("error") or "relecture impossible.",
                }
            )

        apps_ok = {result["app"] for result in results if result["ok"]}
        apps_ok -= {echec["app"] for echec in echecs}
        reussis = [r for r in results if r["app"] in apps_ok]
        return {
            "ok": not echecs,
            "results": reussis,
            "failed": echecs,
        }

    def _refus_pair(self):
        return _json_line(
            {
                "ok": False,
                "error": "processus non autorisé sur la socket des mots de passe.",
            }
        )

    def handle(self, connection, peer_uid):
        if peer_uid is None:
            return self._refus_pair()
        try:
            demande = json.loads(_read_line(connection))
        except (AgentError, json.JSONDecodeError):
            return _json_line({"ok": False, "error": "demande illisible."})
        if not isinstance(demande, dict):
            return _json_line({"ok": False, "error": "demande illisible."})
        action = str(demande.get("action") or "")
        # Seul le processus de l'agent (root dans son conteneur) peut demander
        # `ping` : c'est son controle de sante Docker. Toute autre demande
        # reste reservee a l'utilisateur des applications.
        if peer_uid != self.owner[0] and not (peer_uid == 0 and action == "ping"):
            return self._refus_pair()
        jeton = str(demande.get("token") or "")
        if not secrets.compare_digest(jeton, self.token):
            return _json_line({"ok": False, "error": "jeton refusé."})
        if action == "ping":
            return _json_line(
                {"ok": True, "agent": AGENT_VERSION, "apps": list(APP_NAMES)}
            )
        if action != "reset":
            return _json_line(
                {"ok": False, "error": f"action inconnue : {action or 'vide'}."}
            )
        try:
            apps = _normalise_apps(demande.get("apps"))
        except AgentError as exc:
            return _json_line({"ok": False, "error": str(exc)})
        username = demande.get("username")
        if username is not None and not isinstance(username, str):
            return _json_line(
                {"ok": False, "error": "identifiant invalide."}
            )
        try:
            password = _read_password(connection)
        except AgentError as exc:
            return _json_line({"ok": False, "error": str(exc)})
        try:
            resultat = self.action_reset(apps, password, username)
        except AgentError as exc:
            resultat = {
                "ok": False,
                "results": [],
                "failed": [{"app": app, "cause": str(exc)} for app in apps],
            }
        return _json_line(resultat)

    def serve(self):
        try:
            self.socket_path.unlink()
        except FileNotFoundError:
            pass
        serveur = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        serveur.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o600)
        _chown(self.socket_path, self.owner)
        serveur.listen(8)
        print(
            f"[agent] socket={self.socket_path} uid={self.owner[0]} "
            f"gid={self.owner[1]} apps={','.join(APP_NAMES)}",
            flush=True,
        )
        while True:
            connection, _adresse = serveur.accept()
            try:
                peer_uid = _peer_uid(connection)
                verrou = open(self.lock_file, "a+")
                try:
                    if fcntl is not None:
                        fcntl.flock(verrou.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    connection.sendall(
                        _json_line(
                            {
                                "ok": False,
                                "error": (
                                    "un autre changement de mot de passe est en "
                                    "cours. Action : attends quelques secondes, "
                                    "puis réessaie."
                                ),
                            }
                        )
                    )
                    continue
                try:
                    reponse = self.handle(connection, peer_uid)
                finally:
                    if fcntl is not None:
                        fcntl.flock(verrou.fileno(), fcntl.LOCK_UN)
                    verrou.close()
                connection.sendall(reponse)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # jamais de trace dans la socket
                try:
                    connection.sendall(
                        _json_line(
                            {
                                "ok": False,
                                "error": f"erreur interne de l'agent ({type(exc).__name__}).",
                            }
                        )
                    )
                except OSError:
                    pass
            finally:
                connection.close()


def _check(socket_path, token_file, timeout=3.0):
    """Ping de santé : la socket répond-elle au jeton attendu ?

    Le conteneur n'a aucun réseau : le contrôle HTTP de l'image FabHome
    (``localhost:3000``) échouait donc toujours. Ce contrôle-ci parle à
    l'agent par sa propre socket Unix, sans réseau ni écriture.
    """
    jeton = _read_token(token_file)
    if not jeton:
        print(f"[agent] SANTE: jeton absent ({token_file})", file=sys.stderr)
        return 1
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(str(socket_path))
        client.sendall(_json_line({"action": "ping", "token": jeton}))
        reponse = b""
        while not reponse.endswith(b"\n") and len(reponse) <= MAX_REQUEST:
            morceau = client.recv(1024)
            if not morceau:
                break
            reponse += morceau
    except OSError as exc:
        print(f"[agent] SANTE: socket injoignable ({exc})", file=sys.stderr)
        return 1
    finally:
        client.close()
    try:
        donnees = json.loads(reponse.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("[agent] SANTE: réponse illisible", file=sys.stderr)
        return 1
    if not isinstance(donnees, dict) or not donnees.get("ok"):
        detail = donnees.get("error") if isinstance(donnees, dict) else None
        print(f"[agent] SANTE: refus ({detail or 'réponse inattendue'})", file=sys.stderr)
        return 1
    print(f"[agent] SANTE: ok agent={donnees.get('agent')}", flush=True)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="fabsuite_admin_agent.py")
    parser.add_argument("--socket", default="/suite-admin/run/admin.sock")
    parser.add_argument("--token-file", default="/suite-admin/run/token")
    parser.add_argument("--suite-admin", default="/suite/suite_admin.py")
    parser.add_argument("--data-root", default="/suite-data")
    parser.add_argument("--app-uid", type=int, default=None)
    parser.add_argument("--app-gid", type=int, default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verifie que l'agent repond sur sa socket, puis quitte (sante Docker)",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.check:
        return _check(Path(args.socket), Path(args.token_file))
    try:
        agent = Agent(args)
    except (AgentError, OSError) as exc:
        print(f"[agent] ERREUR: {exc}", file=sys.stderr)
        return 1
    try:
        agent.serve()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
