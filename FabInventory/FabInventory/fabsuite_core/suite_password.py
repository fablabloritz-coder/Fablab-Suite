"""fabsuite_core.suite_password — client de l'agent des mots de passe.

Chaque application embarque une copie identique de ce module. Il ne contient
aucune logique d'écriture : il parle à l'agent local, qui appelle seul
``suite_admin.py``. Une seule écriture, un seul mot de passe, cinq applications.

Deux fonctions publiques :

- ``agent_status()`` : l'agent est-il là ? Sinon, la cause et l'action.
- ``change_admin_password(apps, password, username=None)`` : écrit et relit,
  avec une reprise automatique des applications en échec.

Le mot de passe circule sur la socket locale, sur sa propre ligne, et n'est
jamais écrit dans un journal, un argument de commande ou un fichier.
"""

from __future__ import annotations

import json
import os
import socket

SOCKET_ENV = "FABSUITE_ADMIN_SOCKET"
TOKEN_ENV = "FABSUITE_ADMIN_TOKEN_FILE"
DEFAULT_SOCKET = "/suite-admin/run/admin.sock"
DEFAULT_TOKEN = "/suite-admin/run/token"
APP_NAMES = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
APP_LABELS = {
    "fabhome": "FabHome",
    "fabtrack": "FabTrack",
    "pretgo": "PretGo",
    "fabboard": "FabBoard",
    "fabinventory": "FabInventory",
}
CONNECT_TIMEOUT = 3
ANSWER_TIMEOUT = 180

NOT_INSTALLED_MESSAGE = (
    "L'agent des mots de passe n'est pas installé sur le serveur."
)
NOT_INSTALLED_ACTION = (
    "Ouvre le centre de contrôle, puis lance « Mettre à jour la suite ». "
    "La mise à jour installe l'agent et son dossier de socket."
)
NOT_RUNNING_MESSAGE = (
    "L'agent des mots de passe est installé, mais il ne répond pas."
)
NOT_RUNNING_ACTION = (
    "Ouvre le centre de contrôle, puis lance « Redémarrer la suite ». "
    "Si le message revient, lance « Mettre à jour la suite »."
)
REFUSED_MESSAGE = "L'agent des mots de passe a refusé la demande."
REFUSED_ACTION = (
    "Ouvre le centre de contrôle, puis lance « Mettre à jour la suite » pour "
    "remettre l'agent et son jeton à niveau."
)


def socket_path():
    return (os.environ.get(SOCKET_ENV) or "").strip() or DEFAULT_SOCKET


def token_path():
    return (os.environ.get(TOKEN_ENV) or "").strip() or DEFAULT_TOKEN


def app_label(app):
    return APP_LABELS.get(str(app), str(app))


def _read_token():
    try:
        with open(token_path(), "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _failure(message, action=None, apps=None, error=None):
    """Réponse d'échec toujours lisible : cause, action, applications."""
    apps = list(apps or APP_NAMES)
    cause = message if not action else f"{message} {action}"
    return {
        "ok": False,
        "results": [],
        "failed": [{"app": app, "cause": cause} for app in apps],
        "error": cause,
        "cause": message,
        "action": action or "",
    }


def _exchange(payload_line, password=None, timeout=ANSWER_TIMEOUT):
    """Ouvre la socket, envoie la demande, lit une réponse JSON."""
    path = socket_path()
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    try:
        connection.connect(path)
        connection.sendall(
            (json.dumps(payload_line, ensure_ascii=False) + "\n").encode("utf-8")
        )
        if password is not None:
            connection.sendall(password.encode("utf-8") + b"\n")
        data = b""
        while b"\n" not in data and len(data) <= 1024 * 1024:
            morceau = connection.recv(65536)
            if not morceau:
                break
            data += morceau
    finally:
        connection.close()
    if not data.strip():
        raise ValueError("réponse vide")
    return json.loads(data.decode("utf-8", errors="replace").splitlines()[0])


def agent_status(timeout=1.5):
    """État de l'agent, sans rien écrire.

    Retourne ``{"available", "cause", "action"}``. Aucun code technique : la
    cause et l'action sont affichables tel quel dans l'interface.
    """
    if not os.path.exists(token_path()):
        return {
            "available": False,
            "cause": NOT_INSTALLED_MESSAGE,
            "action": NOT_INSTALLED_ACTION,
        }
    if not os.path.exists(socket_path()):
        return {
            "available": False,
            "cause": NOT_INSTALLED_MESSAGE,
            "action": NOT_INSTALLED_ACTION,
        }
    jeton = _read_token()
    if not jeton:
        return {
            "available": False,
            "cause": REFUSED_MESSAGE,
            "action": REFUSED_ACTION,
        }
    try:
        reponse = _exchange(
            {"action": "ping", "token": jeton}, timeout=timeout
        )
    except (OSError, ValueError):
        return {
            "available": False,
            "cause": NOT_RUNNING_MESSAGE,
            "action": NOT_RUNNING_ACTION,
        }
    if not reponse.get("ok"):
        return {
            "available": False,
            "cause": REFUSED_MESSAGE,
            "action": REFUSED_ACTION,
        }
    return {"available": True, "cause": "", "action": ""}


def _merge(first, second):
    """Fusionne deux passages : une application réussie une fois a réussi."""
    reussis = {result["app"]: result for result in first.get("results") or []}
    for result in second.get("results") or []:
        reussis[result["app"]] = result
    echecs = {
        echec["app"]: echec
        for echec in (first.get("failed") or [])
    }
    for echec in second.get("failed") or []:
        echecs[echec["app"]] = echec
    for app in reussis:
        echecs.pop(app, None)
    return {
        "ok": not echecs,
        "results": list(reussis.values()),
        "failed": list(echecs.values()),
    }


def change_admin_password(apps=None, password=None, retry=True, username=None):
    """Écrit le même identifiant et mot de passe, puis relit les comptes.

    ``username`` est facultatif : quand il est fourni, les cinq comptes
    prennent aussi cet identifiant. Une reprise automatique a lieu une seule
    fois, sur les applications en échec. La réponse dit ensuite exactement ce
    qui reste à faire :

    - ``ok`` : les cinq (ou les applications demandées) acceptent le mot de passe ;
    - ``failed`` : ``[{"app", "cause"}]``, cause lisible ;
    - ``error`` : phrase complète pour l'interface (cause + action).
    """
    apps = [str(app) for app in (apps or APP_NAMES)]
    inconnues = [app for app in apps if app not in APP_NAMES]
    if inconnues:
        return _failure(
            f"Application inconnue : {', '.join(inconnues)}.",
            apps=apps,
        )
    if not password:
        return _failure("Le nouveau mot de passe est vide.", apps=apps)
    etat = agent_status()
    if not etat["available"]:
        return _failure(etat["cause"], etat["action"], apps=apps)
    jeton = _read_token()
    if not jeton:
        return _failure(REFUSED_MESSAGE, REFUSED_ACTION, apps=apps)

    essayees = list(apps)
    resultat = _failure(
        "L'agent n'a pas répondu.",
        NOT_RUNNING_ACTION,
        apps=essayees,
    )
    for passage in range(2 if retry else 1):
        try:
            demande = {"action": "reset", "token": jeton, "apps": essayees}
            if username is not None and str(username).strip():
                demande["username"] = str(username).strip()
            reponse = _exchange(demande, password=password)
        except (OSError, ValueError):
            return _failure(
                NOT_RUNNING_MESSAGE,
                NOT_RUNNING_ACTION,
                apps=essayees,
            )
        if reponse.get("error") and not reponse.get("failed"):
            return _failure(
                REFUSED_MESSAGE,
                REFUSED_ACTION,
                apps=essayees,
                error=reponse.get("error"),
            )
        resultat = _merge(resultat, reponse)
        if resultat["ok"]:
            break
        essayees = [echec["app"] for echec in resultat["failed"]]
        if not essayees:
            break

    if not resultat["ok"]:
        details = " · ".join(
            f"{app_label(echec['app'])} : {echec['cause']}"
            for echec in resultat["failed"]
        )
        resultat["cause"] = "Certaines applications n'ont pas accepté le mot de passe. " + details
        resultat["action"] = (
            "Appuie sur « Réessayer ces applications ». Si l'échec revient, "
            "la cause indiquée dit quoi corriger."
        )
        resultat["error"] = resultat["cause"] + " " + resultat["action"]
    else:
        resultat["cause"] = ""
        resultat["action"] = ""
        resultat["error"] = ""
    return resultat
