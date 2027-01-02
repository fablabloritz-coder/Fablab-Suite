"""FabSuite Installer GUI — Eel-based HTML/JS frontend."""

import base64
import hashlib
import ipaddress
import json
import importlib
import os
import platform
import posixpath
import re
import shutil
import socket
import shlex
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

import fabsuite_beta
import fabsuite_adresses as adresses
import fabsuite_fiche
import fabsuite_modes as modes
from urllib.parse import quote, urlsplit, urlunsplit
import fabsuite_offsite
from fabsuite_offsite import OffsiteError
from fabsuite_sortie import executer_capture
import suite_cleanup
from deploy_core import DeploymentMode, DeploymentService, Operation, WorkflowContext
from fabsuite_repairs import (
    APP_IDS as REPAIR_APP_IDS,
    APP_LABELS as REPAIR_APP_LABELS,
    DEFAULT_PORTS as REPAIR_DEFAULT_PORTS,
    build_repair_report,
)
from fabsuite_health import (
    calendar_for_time,
    describe_next_run,
    time_from_calendar,
    APP_CONTAINERS,
    EDITABLE_ENV_KEYS,
    EXPOSITION_KEY,
    NOTIFY_FORMATS,
    NOTIFY_MENTIONS,
    OIDC_REQUIRED,
    bind_ip_for_exposition,
    build_health_report,
    container_pattern,
    deduce_exposition,
    parse_env,
    validate_domain_setting,
    validate_exposition_setting,
    validate_maintenance_setting,
    validate_tls_host_setting,
    validate_tls_path_setting,
)
from deploy_core.adapters.base import CommandExecutor
from deploy_core.adapters.local import LocalCommandExecutor
from deploy_core.models import CommandResult, StepSpec


def env_literal(value):
    """Valeur sure pour un fichier que le helper charge avec `source`.

    Le fichier d'environnement est execute par bash : une valeur non quotee
    contenant `&`, `;` ou `$(...)` serait une commande. Les quotes simples
    neutralisent toute interpretation ; l'apostrophe est echappee.
    """
    return "'" + str(value).replace("'", "'\\''") + "'"


def validate_notify_setting(cle, texte):
    """Regles d'une valeur d'alerte, partagees par l'ecriture et l'apercu.

    L'apercu et le test utilisent la selection affichee avant enregistrement :
    ils doivent refuser exactement ce que `health_save_env` refuserait, sinon
    l'operateur verrait un message qui ne partira jamais.
    """
    if cle == "FABSUITE_NOTIFY_FORMAT" and texte not in NOTIFY_FORMATS:
        return "Format de webhook invalide : choisis Discord, Slack ou JSON générique."
    if cle == "FABSUITE_NOTIFY_MENTION" and texte.lstrip("@") not in NOTIFY_MENTIONS:
        return "Mention invalide : choisis aucune, @everyone ou @here."
    if cle in ("FABSUITE_NOTIFY_PREFIX", "FABSUITE_NOTIFY_SUFFIX") and len(texte) > 200:
        return (
            f"{cle.replace('FABSUITE_NOTIFY_', '').capitalize()} "
            "limite a 200 caracteres."
        )
    return ""


def validate_webhook_url(texte):
    """Une URL de webhook doit etre http(s), avec un hote, sans espace."""
    valeur = str(texte or "").strip()
    if not valeur:
        return ""
    if any(ord(caractere) <= 32 for caractere in valeur):
        return (
            "URL de webhook invalide : elle contient un espace ou un caractere "
            "de controle."
        )
    for schema in ("https://", "http://"):
        if valeur.startswith(schema):
            if len(valeur) == len(schema):
                return "URL de webhook invalide : il manque l'adresse du serveur."
            return ""
    return (
        "URL de webhook invalide : elle doit commencer par https:// "
        "(ou http:// sur un reseau local)."
    )


def _resume_sortie(texte, limite=1200):
    """Garde la fin utile d'une sortie de pip pour un message lisible."""
    texte = str(texte or "").strip()
    if len(texte) <= limite:
        return texte
    return "..." + texte[-limite:]


def _lancer_python(commande):
    """Lance une commande Python et rend (code de retour, sortie combinee)."""
    try:
        resultat = executer_capture(
            commande,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    except OSError as exc:
        return 1, f"commande non executable : {exc}"
    sortie = resultat.stdout if isinstance(resultat.stdout, str) else ""
    return resultat.returncode, sortie


def _pip_installer(name, options=()):
    """Lance pip pour un paquet et rend (code de retour, sortie combinee).

    La sortie n'est plus jetee : en cas d'echec, elle sert a comprendre la
    cause (droits, reseau, index) et a guider l'utilisateur.
    """
    return _lancer_python([sys.executable, "-m", "pip", "install", *options, name])


def _est_echec_droits(code_retour, sortie):
    """Vrai si pip a echoue faute de droits d'ecriture."""
    if code_retour == 0:
        return False
    texte = str(sortie or "").lower()
    indices = (
        "permission denied",
        "access is denied",
        "winerror 5",
        "errno 13",
        "not writable",
        "not writeable",
        "consider using the --user option",
        "check the permissions",
    )
    return any(indice in texte for indice in indices)


def _ajouter_site_utilisateur():
    """Ajoute le dossier user-site a sys.path s'il manque.

    Sur un PC neuf, pip installe dans `%APPDATA%\\Python\\Python3xx\\...` quand
    `Program Files` n'est pas inscriptible. Ce dossier n'existait pas au
    demarrage du processus : `site` ne l'a donc pas mis dans `sys.path`.
    L'ajouter ici rend le paquet importable sans relancer le raccourci.
    """
    try:
        import site

        getusersitepackages = getattr(site, "getusersitepackages", None)
        if not callable(getusersitepackages):
            return
        dossier = getusersitepackages()
        if isinstance(dossier, str) and os.path.isdir(dossier) and dossier not in sys.path:
            sys.path.append(dossier)
            importlib.invalidate_caches()
    except Exception:
        pass


def _import_confirme(name):
    """Confirme l'import dans un interpreteur neuf, sans cache d'import."""
    code, sortie = _lancer_python([sys.executable, "-c", "import " + name])
    return code == 0, sortie


def _ajouter_dossier_paquet(name):
    """Ajoute a sys.path le dossier du paquet vu par un interpreteur neuf."""
    code = (
        "import importlib, os, sys\n"
        "m = importlib.import_module(sys.argv[1])\n"
        "f = getattr(m, '__file__', '') or ''\n"
        "if f:\n"
        "    print(os.path.dirname(os.path.dirname(os.path.abspath(f))))\n"
    )
    code_retour, sortie = _lancer_python([sys.executable, "-c", code, name])
    if code_retour != 0:
        return False
    lignes = [ligne.strip() for ligne in sortie.splitlines() if ligne.strip()]
    dossier = lignes[-1] if lignes else ""
    if dossier and os.path.isdir(dossier) and dossier not in sys.path:
        sys.path.append(dossier)
        importlib.invalidate_caches()
        return True
    return False


def _import_apres_installation(name):
    """Importe dans ce processus un paquet que pip vient d'installer."""
    for _ in range(2):
        importlib.invalidate_caches()
        try:
            return importlib.import_module(name)
        except ImportError:
            pass
        _ajouter_site_utilisateur()
    confirme, sortie_confirmation = _import_confirme(name)
    if confirme:
        # Le sous-processus voit le paquet : on rend son dossier visible ici
        # pour livrer le module dans ce processus aussi (premier lancement).
        _ajouter_dossier_paquet(name)
        importlib.invalidate_caches()
        try:
            return importlib.import_module(name)
        except ImportError:
            pass
    raise RuntimeError(
        f"{name} a ete installe par pip, mais Python ne peut pas l'importer "
        "dans ce lancement. Verification :\n"
        + (_resume_sortie(sortie_confirmation) or "aucune sortie")
    )


def _ensure_package(name):
    """Importe un package, l'installe automatiquement si absent.

    Essaie d'abord l'installation normale ; en cas d'echec de droits, refait
    avec `--user` (jamais un ecrit force dans le Python global). Apres pip,
    verifie l'import dans un sous-processus neuf avant de conclure a l'echec.
    Leve RuntimeError avec la sortie pip reelle en cas d'echec.
    """
    try:
        return importlib.import_module(name)
    except ImportError:
        pass
    code, sortie = _pip_installer(name)
    if _est_echec_droits(code, sortie):
        code, sortie = _pip_installer(name, ("--user",))
    if code != 0:
        raise RuntimeError(
            f"L'installation de {name} a echoue (pip code {code}). "
            "Sortie de pip :\n"
            + (_resume_sortie(sortie) or "aucune sortie")
        )
    return _import_apres_installation(name)


_ERREURS_PAQUETS = {}

try:
    paramiko = _ensure_package("paramiko")
except Exception as exc:
    paramiko = None
    _ERREURS_PAQUETS["paramiko"] = str(exc)

try:
    eel = _ensure_package("eel")
except Exception as exc:
    eel = None
    _ERREURS_PAQUETS["eel"] = str(exc)

APP_TITLE = "FabSuite Installer"
CONFIG_PATH = Path.home() / modes.FICHIER_CONFIG_GUI
CLE_SSH_NOM = modes.CLE_SSH_NOM
CLE_SSH_PUB_NOM = CLE_SSH_NOM + ".pub"
SHELL_WINDOWS = "powershell.exe"
SHELL_WINDOWS_PWSH = "pwsh.exe"
SHELLS_WINDOWS = (SHELL_WINDOWS, SHELL_WINDOWS_PWSH)
SHELL_COMMANDE = "powershell"
# Icone du raccourci Bureau (`fabsuite.ico`, 16 a 256 px) encodee en base64 :
# l'interface du lanceur est telechargee sans le depot a cote.
ICONE_FABSUITE_B64 = (
    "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"
)

DEFAULT_REMOTE_DIR = modes.DOSSIER_DISTANT_DEFAUT
COMPOSE_KEYCLOAK_FILE = modes.FICHIER_COMPOSE_KEYCLOAK
LAUNCHER_RAW_BASE = modes.LAUNCHER_RAW_BASE


def canal_lanceur_normalise(canal):
    """Nom de canal sûr : `beta` ou `stable` (repli stable)."""
    return "beta" if str(canal or "").strip().lower() == "beta" else "stable"


def branche_pour_canal(canal):
    """Branche GitHub du canal : `beta` pour la bêta, `main` pour le stable."""
    return "beta" if canal_lanceur_normalise(canal) == "beta" else "main"


def nom_canal_lanceur(canal):
    """Libellé lisible du canal."""
    return "bêta" if canal_lanceur_normalise(canal) == "beta" else "stable"


def url_script_lanceur(canal):
    """URL du script lancé par le raccourci du Bureau pour ce canal."""
    return f"{LAUNCHER_RAW_BASE}/{branche_pour_canal(canal)}/{modes.SCRIPT_LANCEUR}"


def message_raccourci(raisons, canal, attendu, libelle="Le raccourci du Bureau"):
    """Phrase claire qui explique pourquoi le raccourci ne suit pas le canal."""
    if not raisons:
        return ""
    morceaux = []
    if "canal" in raisons:
        source = nom_canal_lanceur(canal) if canal in ("beta", "stable") else "inconnu"
        morceaux.append(
            f"il ouvre le canal {source} au lieu du canal {nom_canal_lanceur(attendu)}"
        )
    if "dossier" in raisons:
        morceaux.append("il pointe vers un autre dossier ou un ancien script")
    if "cible" in raisons:
        morceaux.append("sa cible n'est pas PowerShell")
    if "script" in raisons:
        morceaux.append("le script du lanceur est introuvable dans ses arguments")
    if "mise_a_jour" in raisons:
        morceaux.append("il ne demande pas la mise à jour du lanceur")
    return f"{libelle} ne suit pas le canal installé : " + " ; ".join(morceaux) + "."


CACHE_SCHEMA_LANCEUR = modes.CACHE_SCHEMA_LANCEUR
# Meme nom que le verrou verifie par run_fabsuite_ssh.ps1 : un seul GUI par
# session Windows, pour ne pas laisser une deuxieme console ouverte.
GUI_INSTANCE_MUTEX_NAME = modes.GUI_MUTEX_NAME
_gui_instance_mutex_handle = None
_gui_instance_mutex_api = None


def acquerir_instance_unique(nom=None):
    """Un seul GUI par session Windows ; le verrou tombe avec le processus.

    Retourne False si un autre GUI de la meme session tient deja le verrou.
    En cas d'erreur de l'API Windows, ne bloque jamais le lancement.
    """
    global _gui_instance_mutex_handle, _gui_instance_mutex_api
    if platform.system() != "Windows":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [
            wintypes.LPVOID,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.CreateMutexW(None, False, nom or GUI_INSTANCE_MUTEX_NAME)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _gui_instance_mutex_handle = handle
        _gui_instance_mutex_api = kernel32
        return True
    except Exception:
        return True


def liberer_instance_unique():
    """Ferme le verrou de cette instance (utile aux tests et aux arrets propres)."""
    global _gui_instance_mutex_handle, _gui_instance_mutex_api
    handle = _gui_instance_mutex_handle
    api = _gui_instance_mutex_api
    _gui_instance_mutex_handle = None
    _gui_instance_mutex_api = None
    if handle and api is not None:
        try:
            api.CloseHandle(handle)
        except Exception:
            pass
def analyser_raccourci_lanceur(
    proprietes, canal_attendu, dossier_attendu="", libelle="Le raccourci du Bureau"
):
    """Analyse pure des propriétés d'un `.lnk` (testable sans Windows).

    Rend le canal réel, le script visé et les écarts avec le raccourci attendu
    pour le canal installé : autre canal, autre dossier ou ancien script local.
    """
    attendu = canal_lanceur_normalise(canal_attendu)
    prop = proprietes if isinstance(proprietes, dict) else {}
    cible = str(prop.get("TargetPath") or "").strip()
    arguments = str(prop.get("Arguments") or "").strip()
    travail = str(prop.get("WorkingDirectory") or "").strip().rstrip("\\/")

    raisons = []
    script = ""
    script_lanceur_re = re.escape(modes.SCRIPT_LANCEUR)
    trouve = re.search(
        rf"(https?://[^\s'\"()]+{script_lanceur_re}|[A-Za-z]:\\[^\s'\"]*{script_lanceur_re}|\\\\[^\s'\"]*{script_lanceur_re})",
        arguments,
        re.IGNORECASE,
    )
    if trouve:
        script = trouve.group(1)

    canal = ""
    branche_url = re.search(
        rf"/({branche_pour_canal('stable')}|{branche_pour_canal('beta')})/{script_lanceur_re}",
        script,
        re.IGNORECASE,
    )
    if branche_url:
        canal = canal_lanceur_normalise(branche_url.group(1))
    else:
        branches_arg = "|".join(
            dict.fromkeys(
                (branche_pour_canal("stable"), branche_pour_canal("beta"), "stable")
            )
        )
        arg_branche = re.search(
            rf"-Branch\s+['\"]?({branches_arg})['\"]?",
            arguments,
            re.IGNORECASE,
        )
        if arg_branche:
            canal = canal_lanceur_normalise(arg_branche.group(1))

    # Le dossier attendu est celui du depot du lanceur, sur l'un ou l'autre
    # canal : un mauvais canal est signale comme canal, pas comme dossier.
    base_depot = LAUNCHER_RAW_BASE.rstrip("/").lower()
    script_normalise = script.replace("\\", "/").rstrip("/").lower()
    dossier_ok = script_normalise in (
        f"{base_depot}/{branche_pour_canal('stable')}/{modes.SCRIPT_LANCEUR}".lower(),
        f"{base_depot}/{branche_pour_canal('beta')}/{modes.SCRIPT_LANCEUR}".lower(),
    )
    attendu_url = url_script_lanceur(attendu)
    if not script:
        raisons.append("script")
    elif not dossier_ok:
        raisons.append("dossier")
    if cible:
        nom_cible = Path(cible.replace("\\", "/")).name.lower()
        if nom_cible not in SHELLS_WINDOWS:
            raisons.append("cible")
    attendu_dir = str(dossier_attendu or "").rstrip("\\/").lower()
    if travail and attendu_dir and travail.lower() != attendu_dir:
        if "dossier" not in raisons:
            raisons.append("dossier")
    if "-update" not in arguments.lower():
        raisons.append("mise_a_jour")
    if canal != attendu:
        raisons.append("canal")

    raisons = list(dict.fromkeys(raisons))
    return {
        "checked": True,
        "channel": canal,
        "shortcut_channel": canal,
        "expected_channel": attendu,
        "channel_label": nom_canal_lanceur(attendu),
        "channel_ok": canal == attendu,
        "script": script,
        "expected_script": attendu_url,
        "folder_ok": dossier_ok,
        "working_directory": travail,
        "update_flag": "-update" in arguments.lower(),
        "reasons": raisons,
        "needs_repair": bool(raisons),
        "reason": raisons[0] if raisons else "",
        "repair_label": "Réparer le raccourci",
        "message": message_raccourci(raisons, canal, attendu, libelle),
    }

# Delais des actions du helper (secondes) : backup/install/update sont longs.
HELPER_TIMEOUTS = {
    "prepare-host": 900,
    "install": 900,
    "update": 900,
    "backup": 900,
    "cleanup-safe": 900,
    "restore": 900,
    "drill": 1800,
    "repair-env": 300,
    "check-data-safety": 300,
    "keycloak-install": 900,
    "keycloak-reinstall": 900,
    "keycloak-update": 900,
    "keycloak-repair": 600,
    "keycloak-console-password": 120,
    "keycloak-console-reset-password": 300,
    "keycloak-restore": 900,
    "keycloak-backup": 600,
    "keycloak-start": 300,
    "keycloak-stop": 180,
    "keycloak-app-env": 120,
}
HELPER_TIMEOUT_DEFAUT = 180

# Actions recentes qui dependent du helper distant. Une copie plus ancienne
# de fabsuite-ubuntu.sh (ou de suite_backup.py) repond « unknown argument » :
# le GUI envoie alors ses fichiers, relance une seule fois, puis explique en
# francais ce qui reste a faire depuis la fenetre.
HELPER_CAPACITES_RECENTES = {
    "quarantine": "la mise de côté des snapshots invalides",
    "verify": "la vérification des snapshots",
    "drill": "le test de restauration",
    "keycloak-status": "l'état de Keycloak",
    "keycloak-install": "l'installation de Keycloak",
    "keycloak-reinstall": "la réinstallation de Keycloak",
    "keycloak-start": "le démarrage de Keycloak",
    "keycloak-stop": "l'arrêt de Keycloak",
    "keycloak-repair": "la réparation de Keycloak",
    "keycloak-reset-password": "le mot de passe du compte partagé Keycloak",
    "keycloak-console-password": "le mot de passe de la console Keycloak",
    "keycloak-console-reset-password": "la réinitialisation du mot de passe de la console Keycloak",
    "keycloak-backup": "la sauvegarde de Keycloak",
    "keycloak-restore": "la restauration de Keycloak",
    "keycloak-update": "la mise à jour de Keycloak",
    "keycloak-logs": "le journal de Keycloak",
    "keycloak-external": "la bascule vers un Keycloak existant",
    "keycloak-app-env": "le branchement des applications sur Keycloak",
}

# Signatures d'une copie distante plus ancienne que le GUI. Elles ne doivent
# jamais apparaitre telles quelles dans une boite de dialogue.
SIGNATURES_HELPER_ANCIEN = (
    "unknown argument",
    "unrecognized arguments",
    "invalid choice",
    "unknown command",
    "MISE A JOUR REQUISE",
)

# Panneau « Espace & maintenance » : noms de conteneurs fixes (aucune entree
# utilisateur n'atteint la commande Docker) et profondeur de lecture.
MAINTENANCE_APPS = {app["label"]: app["id"] for app in modes.APPS}
# « Timers » est un onglet de « Journaux recents », pas un depot d'application.
MAINTENANCE_TIMER_ALIASES = {"timer", "timers", "timer(s)"}
MAINTENANCE_LOG_LINES = 60
MAINTENANCE_TIMEOUT = 30

# Prefixe shell des commandes Docker distantes. Le moteur qui sert la suite
# n'est pas toujours /var/run/docker.sock : Docker snap ecoute
# /run/snap.docker/docker.sock. Sans ce prefixe, une simple lecture affiche
# « failed to connect to the docker API at unix:///var/run/docker.sock ».
_SOCKET_DOCKER_SNAP = modes.SOCKETS_DOCKER[0]
DOCKER_DISTANT = (
    f'if [ -z "${{DOCKER_HOST:-}}" ] && [ -S {_SOCKET_DOCKER_SNAP.removeprefix("unix://")} ]; then '
    f"export DOCKER_HOST={_SOCKET_DOCKER_SNAP}; "
    "fi; "
)
PRETGO_APP_NAME = modes.APP_LABELS["pretgo"]
SUITE_ADMIN_USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")
SUITE_ADMIN_MIN_PASSWORD = 6
SUITE_ADMIN_API_MARKER = modes.SUITE_ADMIN_CAPACITES
# Marqueur de version de fabsuite_demarrage.py (voir le module).
DEMARRAGE_API_MARKER = "DEMARRAGE_API_VERSION = 3"
FICHE_API_MARKER = "FICHE_API_VERSION = 3"
OUTILS_API_MARKER = "OUTILS_API_VERSION = 3"
SORTIE_API_MARKER = "SORTIE_API_VERSION = 1"
# Marques émises uniquement par le helper : seules elles décident du message.
OPERATION_LOCK_BUSY_MARKER = "[suite] OPERATION_LOCK_BUSY"
UPDATE_BACKUP_UNVERIFIED_MARKER = "[suite] UPDATE_BACKUP_UNVERIFIED"


def _resultat_porte_marqueur(resultat, marqueur):
    """Vrai si la sortie du résultat porte la marque exacte demandée."""
    sortie = f"{resultat.stderr or ''}\n{resultat.stdout or ''}"
    return marqueur in sortie
DEFAULT_MONOREPO_URL = modes.DEPOT_GIT_URL
# Canal beta : script distant et delais (clone + construction des images).
BETA_SCRIPT_NAME = modes.SCRIPT_BETA
BETA_PREPARE_TIMEOUT = 900
BETA_INSTALL_TIMEOUT = 1800
BETA_STOP_TIMEOUT = 300
# La bascule enchaîne sauvegardes, arrêts, copie, démarrage et vérifications :
# chaque étape interne a son propre timeout, le délai global les couvre.
BASCULE_TIMEOUT = 3600
BASCULE_REPARATION_TIMEOUT = 600
BASCULE_ETAT_NOM = "bascule-etat.json"


def _entier_ou_zero(valeur):
    """Entier lu dans une sortie shell ; toute valeur absente ou illisible vaut 0."""
    try:
        return int(str(valeur or "0").strip())
    except ValueError:
        return 0


def commande_ecart_version(dossier, branche):
    """Commande shell qui mesure l'ecart avec la branche distante.

    Seule lecture qui interroge le depot : un `fetch` explicite, puis
    `rev-list --count HEAD..origin/<branche>`. Sans cela, un dossier local
    laisse au 8/12 ne peut pas savoir que la branche a avance. `fetch` ne
    touche que les refs de `.git`, jamais les fichiers de travail.
    """
    dossier = str(dossier or "").strip()
    branche = str(branche or "").strip() or "main"
    qd = shlex.quote(dossier)
    qb = shlex.quote(branche)
    cible = shlex.quote("origin/" + branche)
    return (
        f"cd {qd} 2>/dev/null || {{ echo 'erreur=dossier introuvable'; "
        "exit 3; }; "
        f"git fetch --quiet origin {qb} >/dev/null 2>&1; "
        "fetch_code=$?; "
        'echo "fetch_code=$fetch_code"; '
        f"echo 'branche='{qb}; "
        'echo "installe_commit=$(git rev-parse --short HEAD 2>/dev/null)"; '
        'echo "installe_date=$(git log -1 --format=%cs 2>/dev/null)"; '
        f'echo "disponible_commit=$(git rev-parse --short {cible} '
        '2>/dev/null)"; '
        f'echo "disponible_date=$(git log -1 --format=%cs {cible} '
        '2>/dev/null)"; '
        'if [ "$fetch_code" -eq 0 ]; then '
        f'echo "ecart=$(git rev-list --count HEAD..{cible} 2>/dev/null)"; '
        "fi; true"
    )


def parse_ecart_version(sortie, code=0):
    """Lecture de `commande_ecart_version`, sans conclusion inventee.

    `ecart` vaut un entier seulement quand le fetch a reussi. Sinon il vaut
    None et `erreur` nomme la cause : l'appelant ne peut pas dire « a jour ».
    """
    valeurs = {}
    for ligne in (sortie or "").splitlines():
        cle, separateur, valeur = ligne.partition("=")
        if separateur:
            valeurs[cle.strip()] = valeur.strip()
    ecart = None
    if valeurs.get("fetch_code") == "0" and str(
        valeurs.get("ecart", "")
    ).isdigit():
        ecart = int(valeurs["ecart"])
    erreur = valeurs.get("erreur", "")
    if not erreur and ecart is None:
        if valeurs.get("fetch_code") not in (None, "0"):
            erreur = (
                "Le dépôt n'a pas pu être interrogé (réseau absent ou dépôt "
                "injoignable)."
            )
        else:
            erreur = f"La version disponible n'a pas pu être lue (code {code})."
    # Sans fetch reussi, `origin/<branche>` peut etre une vieille reference :
    # ses reperes ne sont pas « la version disponible » et restent vides.
    disponible = ecart is not None
    return {
        "branche": valeurs.get("branche", ""),
        "ecart": ecart,
        "installe_commit": valeurs.get("installe_commit", ""),
        "installe_date": valeurs.get("installe_date", ""),
        "disponible_commit": (
            valeurs.get("disponible_commit", "") if disponible else ""
        ),
        "disponible_date": valeurs.get("disponible_date", "") if disponible else "",
        "erreur": erreur,
    }


def _marqueur_version(date, commit):
    """« le 2026-12-08 (0f0fa3d) », jamais une valeur inventee."""
    date = str(date or "").strip()
    commit = str(commit or "").strip()
    if date and commit:
        return f"le {date} ({commit})"
    if date:
        return f"le {date}"
    if commit:
        return f"version {commit}"
    return ""


def marqueurs_version(verif):
    """Deux reperes lisibles : code installe, version disponible."""
    parties = []
    installe = _marqueur_version(
        (verif or {}).get("installe_date"), (verif or {}).get("installe_commit")
    )
    disponible = _marqueur_version(
        (verif or {}).get("disponible_date"),
        (verif or {}).get("disponible_commit"),
    )
    if installe:
        parties.append(f"installé {installe}")
    if disponible:
        parties.append(f"disponible {disponible}")
    return " · ".join(parties)


def _premiere_majuscule(texte):
    texte = str(texte or "")
    return texte[:1].upper() + texte[1:] if texte else ""

# Copie hors-site : tache planifiee du poste Windows (nom stable, utilise par
# schtasks et par la lecture d'etat). Heure proposee : debut d'apres-midi, un
# moment ou le poste de l'AED est generalement allume.
OFFSITE_TACHE_NOM = "FabSuite - copie hors-site"
OFFSITE_HEURE_DEFAUT = modes.HEURE_COPIE_HORS_SITE_DEFAUT
LOCAL_WORKSPACE_ENV = modes.ENV_LOCAL_WORKSPACE

# Identite du serveur (hote, utilisateur, port, methode et chemin de cle)
# enregistree dans la configuration locale : le premier ecran ne revient pas
# quand un serveur est deja connu. Le mot de passe n'est JAMAIS ecrit sur le
# disque : `_save_config` ne le connait pas, seule la session le garde.
PERSIST_SSH_IDENTITY = True

# Phrases affichees pour l'administration du serveur. Le helper et les scripts
# distants impriment la meme phrase d'action : le lanceur la reconnait pour
# remplacer une erreur technique par ce message clair.
MESSAGE_SUDO_COMPTE_REUSSI = "Administrateur : mot de passe du compte utilisé."
PHRASE_SUDO_CHAMP_AVANCE = (
    "Saisis le mot de passe administrateur dans le champ « Sudo » de la "
    "section Avancé, puis réessaie."
)
MESSAGE_SUDO_REFUSE_COMPTE = (
    "Le mot de passe du compte n'a pas permis l'administration du serveur. "
    + PHRASE_SUDO_CHAMP_AVANCE
)
MESSAGE_SUDO_REFUSE = (
    "Le mot de passe administrateur a été refusé. " + PHRASE_SUDO_CHAMP_AVANCE
)
MESSAGE_SUDO_REQUIS = (
    "Mot de passe administrateur requis. " + PHRASE_SUDO_CHAMP_AVANCE
)


def _dossier_parent_distant(chemin):
    """Dossier parent d'un chemin POSIX **distant**, sans `pathlib`.

    `pathlib.Path` suit le systeme local : sous Windows, il transformerait
    `/home/steven/backup-fabsuite/suite-...` en `\\home\\steven\\...`, chemin
    que le serveur Linux ne connait pas. Le chemin distant reste du texte.
    """
    texte = str(chemin or "").rstrip("/")
    if "/" not in texte:
        return ""
    parent = texte.rsplit("/", 1)[0]
    return parent or "/"


def _offsite_xml_tache(executable, script, heure, date):
    """Definition XML de la tache : quotidienne, rattrapage si l'heure manque."""
    from xml.sax.saxutils import escape

    quotes = {'"': "&quot;"}
    parent = str(Path(script).parent)
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.2" '
        'xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        "  <RegistrationInfo><Description>FabLab Suite - copie "
        "hors-site tiree par ce poste (lecture seule du serveur)"
        "</Description></RegistrationInfo>\n"
        "  <Triggers><CalendarTrigger>"
        f"<StartBoundary>{date}T{heure}:00</StartBoundary>"
        "<Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval>"
        "</ScheduleByDay></CalendarTrigger></Triggers>\n"
        '  <Principals><Principal id="Author">'
        "<LogonType>InteractiveToken</LogonType>"
        "<RunLevel>LeastPrivilege</RunLevel></Principal></Principals>\n"
        "  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>"
        "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>"
        "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>"
        "<StartWhenAvailable>true</StartWhenAvailable>"
        "<RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>"
        "<ExecutionTimeLimit>PT1H</ExecutionTimeLimit>"
        "<Enabled>true</Enabled></Settings>\n"
        '  <Actions Context="Author"><Exec>'
        f"<Command>{escape(executable, quotes)}</Command>"
        f"<Arguments>&quot;{escape(script, quotes)}&quot; --pull-backup</Arguments>"
        f"<WorkingDirectory>{escape(parent, quotes)}</WorkingDirectory>"
        "</Exec></Actions>\n"
        "</Task>\n"
    )


def _offsite_acces_refuse(sortie):
    """Vrai si Windows a refuse la creation de la tache faute de droits."""
    texte = str(sortie or "").lower()
    return any(
        motif in texte
        for motif in ("acc\u00e8s refus\u00e9", "acces refuse", "access is denied", "refus", "0x80070005")
    )


_OFFSITE_ETATS_LIBELLES = {
    "ready": "Prête",
    "running": "En cours",
    "disabled": "Désactivée",
    "queued": "En attente",
    "unknown": "Inconnue",
}

_OFFSITE_RESULTATS_LIBELLES = {
    0: ("réussie", "ok"),
    267008: ("prête", "ok"),
    267009: ("en cours", "ok"),
    267010: ("pas planifiée", "attention"),
    267011: ("jamais exécutée pour l'instant", "ok"),
    267012: ("plus d'exécution prévue", "attention"),
    267013: ("désactivée", "attention"),
    267014: ("arrêtée", "attention"),
    267015: ("aucun déclencheur valide", "attention"),
}


def _offsite_etat_libelle(etat):
    """Statut Windows (Ready, Running, Disabled...) traduit en francais."""
    texte = str(etat or "").strip()
    if not texte:
        return "Inconnue"
    return _OFFSITE_ETATS_LIBELLES.get(texte.casefold(), "Inconnue")


def _offsite_analyser_date(valeur):
    """Lit une date Windows (US, FR ou ISO) ; renvoie (datetime, date_zero)."""
    texte = str(valeur or "").strip()
    if not texte:
        return None, False
    texte = texte.replace("T", " ").strip()
    if texte.endswith("Z"):
        texte = texte[:-1].strip()
    texte = re.sub(r"[+-]\d{2}:?\d{2}$", "", texte).strip()
    texte = texte.split(".", 1)[0].strip()
    jour = mois = annee = None
    heure = minute = seconde = 0
    motif = re.match(
        r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})"
        r"(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$",
        texte,
    )
    if motif:
        a, b, annee_texte, h, mi, s = motif.groups()
        a, b = int(a), int(b)
        # Windows anglophone: mois/jour ; francophone: jour/mois.
        if a > 12 and b <= 12:
            jour, mois = a, b
        elif b > 12 and a <= 12:
            mois, jour = a, b
        else:
            jour, mois = a, b
        annee = int(annee_texte)
        heure, minute, seconde = int(h or 0), int(mi or 0), int(s or 0)
    else:
        motif = re.match(
            r"^(\d{4})-(\d{1,2})-(\d{1,2})"
            r"(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$",
            texte,
        )
        if not motif:
            return None, False
        annee_texte, mois_texte, jour_texte, h, mi, s = motif.groups()
        annee, mois, jour = int(annee_texte), int(mois_texte), int(jour_texte)
        heure, minute, seconde = int(h or 0), int(mi or 0), int(s or 0)
    try:
        moment = datetime(annee, mois, jour, heure, minute, seconde)
    except ValueError:
        return None, False
    # La date zero de Windows (30/11/1999) signifie « jamais executee ».
    if moment.year <= 1999:
        return moment, True
    return moment, False


def _offsite_date_lisible(valeur):
    """Date de tache a la francaise (31/12/2026 05:00), ou chaine vide."""
    moment, zero = _offsite_analyser_date(valeur)
    if moment is None or zero:
        return ""
    return moment.strftime("%d/%m/%Y %H:%M")


def _offsite_date_zero(valeur):
    """Vrai si la date Windows est la date zero (1999)."""
    moment, zero = _offsite_analyser_date(valeur)
    return bool(moment is not None and zero)


def _offsite_analyser_resultat(resultat):
    """Code entier du resultat de tache, ou None s'il est absent/illisible."""
    if resultat is None or isinstance(resultat, bool):
        return None
    texte = str(resultat).strip()
    if not texte:
        return None
    try:
        if texte.lower().startswith("0x"):
            return int(texte, 16)
        return int(texte)
    except ValueError:
        try:
            valeur = float(texte)
        except ValueError:
            return None
        if not valeur.is_integer():
            return None
        return int(valeur)


def _offsite_resultat_libelle(resultat):
    """Texte clair et niveau d'affichage pour un resultat de tache."""
    code = _offsite_analyser_resultat(resultat)
    if code is None:
        return "inconnu", "ok"
    if code in _OFFSITE_RESULTATS_LIBELLES:
        return _OFFSITE_RESULTATS_LIBELLES[code]
    return f"a échoué (code {code})", "erreur"


def _offsite_message_tache(donnees):
    """Message court et rassurant pour la carte Copie automatique.

    Traduit le statut et les dates, remplace la date zero et le code 267011
    par « jamais exécutée pour l'instant », et ne laisse jamais un code seul.
    """
    donnees = donnees if isinstance(donnees, dict) else {}
    etat = _offsite_etat_libelle(donnees.get("state"))
    code = _offsite_analyser_resultat(donnees.get("result"))
    resultat_texte, niveau = _offsite_resultat_libelle(donnees.get("result"))
    jamais = code == 267011 or _offsite_date_zero(donnees.get("last"))
    date_last = _offsite_date_lisible(donnees.get("last"))
    date_next = _offsite_date_lisible(donnees.get("next"))

    if jamais:
        avant = "jamais exécutée pour l'instant"
        if code not in (None, 0, 267011):
            avant += f" : {resultat_texte}"
            if code not in _OFFSITE_RESULTATS_LIBELLES:
                niveau = "erreur"
            elif niveau == "ok":
                niveau = "attention"
        else:
            niveau = "ok"
    else:
        avant = (
            f"dernière exécution {date_last}"
            if date_last
            else "dernière exécution inconnue"
        )
        if code == 0:
            avant += " (réussie)"
        elif code in (267009, 267014):
            avant += f" ({resultat_texte})"
        elif code in _OFFSITE_RESULTATS_LIBELLES:
            avant += f" (résultat : {resultat_texte})"
        elif code is not None:
            avant += f" : {resultat_texte}"
        else:
            avant += " (résultat inconnu)"

    apres = (
        f"prochaine exécution {date_next}"
        if date_next
        else "prochaine exécution inconnue"
    )
    return {
        "etat": etat,
        "derniere": avant,
        "prochaine": apres,
        "resultat": resultat_texte,
        "niveau": niveau,
        "message": f"Copie automatique : {etat} — {avant}, {apres}.",
    }


def _offsite_message_detail(detail, niveau="ok"):
    """Message court pour un etat indisponible ou une tache absente."""
    lignes = [ligne.strip() for ligne in str(detail or "").splitlines() if ligne.strip()]
    texte = lignes[0].rstrip(".") if lignes else ""
    if not texte:
        texte = "état indisponible (Windows n'a pas répondu)"
    return {
        "message": f"Copie automatique : {texte}.",
        "niveau": niveau,
    }


def helper_arguments(action, app_name=None, extra_args=None):
    """Tokens exacts envoyes au helper, sans shell ni quoting.

    Le GUI et le parseur bash partagent cette liste pour les tests croises :
    une action peut deja contenir ses flags (`reset-password --confirm`),
    l'application eventuelle vient ensuite, puis les arguments explicites.
    """
    arguments = shlex.split(str(action))
    if app_name:
        arguments.append(str(app_name))
    arguments.extend(str(argument) for argument in (extra_args or []))
    return arguments


class ConnexionSSHPerdue(RuntimeError):
    """Transport SSH tombe pendant une commande (ou juste avant).

    Sous-classe de RuntimeError : les appelants qui n'attendent qu'une erreur
    d'execution restent compatibles, mais les workers peuvent afficher une
    alerte dediee sans relire le message. `detail` porte la cause courte, pour
    que les lecteurs d'etat affichent « Connexion perdue : <detail> » sans
    repeter le message complet.
    """

    def __init__(self, detail, message=None):
        self.detail = str(detail)
        super().__init__(
            message or f"connexion SSH perdue pendant la commande ({self.detail})"
        )


class DelaiDepasse(RuntimeError):
    """Commande distante arretee apres le delai maximal."""

    def __init__(self, secondes):
        self.secondes = secondes
        super().__init__(
            f"timeout: le serveur n'a pas terminé la commande en "
            f"{secondes} s ; elle a été arrêtée."
        )

def message_helper_ancien(capacite):
    """Message francais, actionnable, sans ligne de shell brute."""
    libelle = HELPER_CAPACITES_RECENTES.get(capacite, "cette action")
    return (
        f"Impossible pour le moment : {libelle} n'est pas reconnue par le "
        "script fabsuite-ubuntu.sh présent sur le serveur (copie plus ancienne "
        "que ce GUI).\n\n"
        "Le GUI a tenté d'envoyer automatiquement la version courante, mais le "
        "serveur ne l'accepte pas encore.\n\n"
        "À faire ici : clique sur « ↑ Upload fichiers », puis relance "
        "l'action. Si le message revient, clique sur « Mettre à jour » pour "
        "installer la version courante sur le serveur.\n\n"
        "Rien n'a été déplacé, supprimé ni modifié."
    )


def message_argument_refuse(capacite, argument):
    """Message francais quand le parseur du helper refuse un argument.

    Nomme l'action, l'argument et le geste faisable dans la fenetre ; aucune
    ligne `ERROR: unknown argument` n'atteint la boite de dialogue.
    """
    libelle = HELPER_CAPACITES_RECENTES.get(capacite, f"l'action « {capacite} »")
    return (
        f"Le script fabsuite-ubuntu.sh du serveur a refusé l'argument "
        f"« {argument} » pour {libelle}.\n\n"
        "Le GUI a tenté de renvoyer ses fichiers et de relancer une seule "
        "fois : la forme de cet argument reste refusée par la copie présente "
        "sur le serveur.\n\n"
        "À faire ici : clique sur « ↑ Upload fichiers », puis relance l'action. "
        "Si le message revient, clique sur « Mettre à jour » pour installer la "
        "version courante sur le serveur.\n\n"
        "Rien n'a été déplacé, supprimé ni modifié."
    )


class HelperTropAncien(RuntimeError):
    """Le helper distant ne connait pas une action recente du GUI.

    Le message porte l'explication francaise et l'action faisable dans la
    fenetre ; la ligne technique du serveur reste dans le journal.
    """

    def __init__(self, capacite):
        self.capacite = capacite
        super().__init__(message_helper_ancien(capacite))


class ArgumentHelperRefuse(HelperTropAncien):
    """Le helper distant refuse un argument précis, même après mise à jour.

    Sous-classe de `HelperTropAncien` : tous les workers qui expliquent déjà
    un helper ancien affichent ce message plus précis sans code en plus.
    """

    def __init__(self, capacite, argument):
        self.argument = str(argument)
        RuntimeError.__init__(self, message_argument_refuse(capacite, self.argument))
        self.capacite = capacite


class SudoMotDePasseRefuse(RuntimeError):
    """Le mot de passe administrateur fourni a ete refuse par sudo.

    Sous-classe de RuntimeError : les workers qui affichent deja l'erreur d'une
    action gardent leur alerte, et le message dit ou saisir le mot de passe
    administrateur. Ne contient jamais le mot de passe.
    """


def _erreurs_transport():
    """Types d'erreur qui signifient « transport SSH tombe ».

    `OSError`/`EOFError` couvrent les sockets ; paramiko signale aussi une
    session deja fermee par `ssh_exception.SSHException`, qu'il faut convertir
    comme le reste pour ne pas retomber sur un message generique. Le module
    peut etre absent (ou remplace par un stub de test) : les getattr evitent
    alors toute AttributeError.
    """
    erreurs = (OSError, EOFError)
    exception_ssh = getattr(getattr(paramiko, "ssh_exception", None), "SSHException", None)
    if isinstance(exception_ssh, type) and issubclass(exception_ssh, BaseException):
        erreurs += (exception_ssh,)
    return erreurs


class NonConnecte(RuntimeError):
    """Precondition : aucune session SSH active.

    Distincte de `ConnexionSSHPerdue` : rien n'a ete perdu, il suffit de se
    connecter. `_run_async` en fait une alerte « Non connecte », et les
    workers qui ont une alerte d'echec dediee relancent ce type pour ne pas
    afficher « Sauvegarde impossible ».
    """


class GuiRemoteCommandExecutor(CommandExecutor):
    """Command executor bridge for deploy_core -> existing GUI SSH logger."""

    def __init__(self, run_command_logged, last_output=None):
        self.run_command_logged = run_command_logged
        self.last_output = last_output or (lambda: "")

    @staticmethod
    def _timeout_for_step(step: StepSpec) -> int:
        sid = (step.step_id or "").strip().lower()
        if sid in ("prepare-host", "install", "update"):
            return 900
        if sid in ("repair-env", "data-safety"):
            return 300
        return 180

    def run(self, step: StepSpec) -> CommandResult:
        timeout_sec = self._timeout_for_step(step)
        code = self.run_command_logged(
            step.command,
            allow_failure=True,
            timeout_sec=timeout_sec,
        )
        # La sortie du helper sert a nommer une cause precise (verrou deja
        # tenu, disque plein). Elle reste locale : rien n'est affiche brut.
        return CommandResult(
            step_id=step.step_id,
            label=step.label,
            command=step.command,
            exit_code=code,
            stdout=str(self.last_output() or "")[-4000:],
            stderr="",
        )


class FabSuiteBackend:
    """Backend logic — all SSH, deploy_core, config, and worker methods."""

    def __init__(self):
        self.client = None
        self.remote_home = None
        self._closing = False
        self._actions_locked = False
        # Etat reel du worker : contrairement a `_actions_locked`, que le bouton
        # « Debloquer » remet a False, il ne doit jamais etre libere tant qu'une
        # action tourne (sinon Connecter/Deconnecter pourraient la couper).
        self._action_running = False
        # Annulation demandee depuis le front : le worker en cours ferme son
        # canal a la prochaine lecture. Le helper peut continuer cote serveur.
        self._cancel_requested = threading.Event()
        # Une seule mise a jour du helper distant a la fois : deux clics sur
        # « Mettre de cote » ne doivent pas ecrire suite_backup.py en parallele
        # (un timer pourrait lire un fichier a moitie remplace).
        self._helper_repair_lock = threading.Lock()
        # Moteur de reparation du mode simple : un probleme deja tente n'est
        # pas retente tant qu'il n'a pas disparu. Le jeu est vide a chaque
        # nouvelle connexion.
        self._repair_attempted: set[str] = set()
        self._last_helper_output = ""
        self._repair_install_command = ""
        self._docker_host_override = ""
        # Derniere erreur brute d'une connexion : `demarrer_connexion` la
        # traduit en phrase simple, sans fenetre d'alerte au lancement.
        self._derniere_erreur_connexion = None
        # Mot de passe du compte utilise pour ouvrir la session (connexion par
        # mot de passe) : garde en memoire pour la session seulement, jamais
        # ecrit dans le fichier local. Il sert d'essai unique comme mot de
        # passe administrateur quand le champ « Sudo » est vide.
        self._session_account_password = ""
        # Le mode simple a son propre ecran de resultat : pas de boite d'alerte
        # en plus si sudo refuse le mot de passe du compte.
        self._simple_flow_active = False

        # State dict (replaces tk.StringVar)
        self.state = {
            "target": "",
            "host": "",
            "port": "22",
            "user": "",
            "auth": "password",
            "password": "",
            "key_path": "",
            "remote_dir": DEFAULT_REMOTE_DIR,
            "repo_url": DEFAULT_MONOREPO_URL,
            "sudo_password": "",
            "run_mode": "ssh",
            "logs_app": modes.APP_JOURNAUX_DEFAUT,
            "dir_root": "~",
            "dir_depth": "3",
            "advanced": False,
        }
        self._dir_rows = []
        # Dernier inventaire affiché : sert de référence pour refuser un
        # identifiant jamais proposé, tout en tolérant un élément disparu.
        self._cleanup_last_inventory = None
        self._load_config()
        self._register_exposed()

    # ─── Eel-exposed functions ───

    def _register_exposed(self):
        """Register all @eel.expose functions."""

        @eel.expose
        def get_state():
            etat = dict(self.state)
            # Le lanceur Windows dit quelle interface il execute vraiment :
            # telechargee depuis le canal ou secours hors ligne, et sa version.
            # Ces valeurs ne sont pas enregistrees dans les preferences du poste.
            etat["launch_channel"] = os.environ.get(modes.ENV_LAUNCH_CHANNEL, "").strip()
            etat["launch_source"] = os.environ.get(modes.ENV_LAUNCH_SOURCE, "").strip()
            etat["launch_version"] = os.environ.get(modes.ENV_LAUNCH_VERSION, "").strip()
            return etat

        @eel.expose
        def set_state(key, value):
            if key in self.state:
                if key == "run_mode":
                    run_mode = str(value).strip().lower()
                    self.state[key] = "local" if run_mode == "local" else "ssh"
                    self._refresh_actions_state()
                elif key == "advanced":
                    if isinstance(value, bool):
                        self.state[key] = value
                    else:
                        self.state[key] = str(value).strip().lower() in ("1", "true", "yes", "on")
                else:
                    self.state[key] = value
                self._save_config()

        @eel.expose
        def refresh_actions_state():
            self._refresh_actions_state()

        @eel.expose
        def connect_ssh():
            self.connect_ssh()

        @eel.expose
        def connexion_au_demarrage():
            return self.demarrer_connexion()

        @eel.expose
        def test_ssh_connection(host, user, port, auth, password, key_path):
            return self.test_ssh_connection(host, user, port, auth, password, key_path)

        @eel.expose
        def disconnect_ssh():
            self.disconnect_ssh()

        @eel.expose
        def oublier_serveur(retirer_cle=False):
            return self.oublier_serveur(bool(retirer_cle))

        @eel.expose
        def clear_output():
            pass  # Terminal clear is handled in JS

        @eel.expose
        def manual_unlock_ui():
            self.manual_unlock_ui()

        @eel.expose
        def action_upload_files():
            self.action_upload_files()

        @eel.expose
        def action_audit():
            self.action_audit()

        @eel.expose
        def action_cleanup_safe():
            self.action_cleanup_safe()

        @eel.expose
        def action_prepare_host():
            self.action_prepare_host()

        @eel.expose
        def action_repair_env():
            self.action_repair_env()

        @eel.expose
        def action_data_safety():
            self.action_data_safety()

        @eel.expose
        def action_install():
            self.action_install()

        @eel.expose
        def action_update():
            self.action_update()

        @eel.expose
        def simple_plan(canal=None):
            return self.simple_plan(canal)

        @eel.expose
        def simple_install_update(exposition, connexion, canal=None, domaine=""):
            return self.simple_install_update(exposition, connexion, canal, domaine)

        @eel.expose
        def simple_switch_preview(canal):
            return self.simple_switch_preview(canal)

        @eel.expose
        def simple_switch(canal, fusionner=False):
            return self.simple_switch(canal, fusionner)

        @eel.expose
        def simple_open_url(url):
            return self.simple_open_url(url)

        @eel.expose
        def choose_tls_file(kind):
            return self.choose_tls_file(kind)

        @eel.expose
        def import_tls_certificate(cert_path, key_path):
            return self.import_tls_certificate(cert_path, key_path)

        @eel.expose
        def desktop_shortcut_status():
            return self.desktop_shortcut_status()

        @eel.expose
        def create_desktop_shortcut():
            return self.create_desktop_shortcut()

        @eel.expose
        def launcher_channel_status():
            return self.launcher_channel_status()

        @eel.expose
        def repair_launcher_helper():
            return self.repair_launcher_helper()

        @eel.expose
        def action_install_beta(depuis_main=False):
            # `depuis_main` reste accepte pour un ancien app.js en cache : la
            # beta suit la branche `beta`, donc l'argument est sans effet.
            self.action_install_beta(bool(depuis_main))

        @eel.expose
        def action_back_to_stable():
            self.action_back_to_stable()

        @eel.expose
        def beta_status():
            return self.beta_status()

        @eel.expose
        def action_restart():
            self.action_restart()

        @eel.expose
        def action_status():
            self.action_status()

        @eel.expose
        def action_logs_all():
            self.action_logs_all()

        @eel.expose
        def action_logs_app():
            self.action_logs_app()

        @eel.expose
        def action_backup():
            self.action_backup()

        @eel.expose
        def action_reset_pretgo_password(
            mode, password="", password_confirm="", confirmation=""
        ):
            self.action_reset_pretgo_password(
                mode, password, password_confirm, confirmation
            )

        @eel.expose
        def action_verify_snapshots():
            self.action_verify_snapshots()

        @eel.expose
        def action_test_restore():
            self.action_test_restore()

        @eel.expose
        def quarantine_invalid_snapshots_preview():
            return self.quarantine_invalid_snapshots_preview()

        @eel.expose
        def action_quarantine_invalid_snapshots(names=None):
            self.action_quarantine_invalid_snapshots(names)

        @eel.expose
        def action_restore(snapshot, destination="", sources=None):
            self.action_restore(snapshot, destination, sources)

        @eel.expose
        def list_snapshots():
            return self.list_snapshots()

        @eel.expose
        def backup_freshness():
            return self.backup_freshness()

        @eel.expose
        def offsite_status():
            return self.offsite_status()

        @eel.expose
        def offsite_task_status():
            return self.offsite_task_status()

        @eel.expose
        def action_choose_offsite_dir():
            return self.action_choose_offsite_dir()

        @eel.expose
        def set_offsite_dir(path):
            return self.set_offsite_dir(path)

        @eel.expose
        def action_pull_backup():
            self.action_pull_backup()

        @eel.expose
        def action_enable_offsite_task(hour=""):
            self.action_enable_offsite_task(hour)

        @eel.expose
        def action_disable_offsite_task():
            self.action_disable_offsite_task()

        @eel.expose
        def cancel_current_action():
            return self.cancel_current_action()

        @eel.expose
        def list_volumes(snapshot):
            return self.list_volumes(snapshot)

        @eel.expose
        def remote_disk_space(path=""):
            return self.remote_disk_space(path)

        @eel.expose
        def maintenance_status():
            return self.maintenance_status()

        @eel.expose
        def cleanup_inventory():
            return self.cleanup_inventory()

        @eel.expose
        def action_cleanup_delete(ids):
            self.action_cleanup_delete(ids)

        @eel.expose
        def maintenance_logs(app=modes.APP_JOURNAUX_DEFAUT, tab="apps"):
            return self.maintenance_logs(app, tab)

        @eel.expose
        def verify_timer_status():
            return self.verify_timer_status()

        @eel.expose
        def backup_timer_status():
            return self.backup_timer_status()

        @eel.expose
        def entretien_status():
            return self.entretien_status()

        @eel.expose
        def entretien_run(dry_run=True):
            return self.entretien_run(dry_run)

        @eel.expose
        def entretien_save_settings(values):
            return self.entretien_save_settings(values)

        @eel.expose
        def notify_status():
            return self.notify_status()

        @eel.expose
        def notify_preview(selection=None):
            return self.notify_preview(selection)

        @eel.expose
        def notify_test(selection=None):
            return self.notify_test(selection)

        @eel.expose
        def simple_backup_settings():
            return self.simple_backup_settings()

        @eel.expose
        def simple_save_backup_settings(values):
            return self.simple_save_backup_settings(values)

        @eel.expose
        def health_set_timer(service, heure):
            return self.health_set_timer(service, heure)

        @eel.expose
        def action_install_verify_timer():
            self.action_install_verify_timer()

        @eel.expose
        def action_install_backup_timer():
            self.action_install_backup_timer()

        @eel.expose
        def action_disable_verify_timer():
            self.action_disable_verify_timer()

        @eel.expose
        def action_disable_backup_timer():
            self.action_disable_backup_timer()

        @eel.expose
        def action_clear_markers():
            self.action_clear_markers()

        @eel.expose
        def health_report():
            return self.health_report()

        @eel.expose
        def simple_repair_scan(force=False):
            return self.simple_repair_scan(force)

        @eel.expose
        def simple_repair_action(action, app_id="", problem_id=""):
            return self.simple_repair_action(action, app_id, problem_id)

        @eel.expose
        def suite_admin_state():
            return self.suite_admin_state()

        @eel.expose
        def suite_admin_reset(username="", password="", password_confirm=""):
            return self.suite_admin_reset(username, password, password_confirm)

        @eel.expose
        def keycloak_state():
            return self.keycloak_state()

        @eel.expose
        def keycloak_action(action, params=None):
            return self.keycloak_action(action, params)

        @eel.expose
        def action_health_restart_container(name):
            self.action_health_restart_container(name)

        @eel.expose
        def action_update_without_backup():
            self.action_update_without_backup()

        @eel.expose
        def action_register_apps():
            self.action_register_apps()

        @eel.expose
        def health_save_env(values):
            return self.health_save_env(values)

        @eel.expose
        def health_open_url(target):
            return self.health_open_url(target)

        @eel.expose
        def outils_status():
            return self.outils_status()

        @eel.expose
        def outils_restart(outil_id):
            return self.outils_restart(outil_id)

        @eel.expose
        def outils_backup(outil_id):
            return self.outils_backup(outil_id)

        @eel.expose
        def outils_reset_password(outil_id):
            return self.outils_reset_password(outil_id)

        @eel.expose
        def outils_credentials(outil_id):
            return self.outils_credentials(outil_id)

        @eel.expose
        def outils_open_url(outil_id):
            return self.outils_open_url(outil_id)

        @eel.expose
        def outils_open_logs(outil_id):
            return self.outils_open_logs(outil_id)

        @eel.expose
        def action_scan_dirs():
            self.action_scan_dirs()

        @eel.expose
        def action_inspect_selected_dir(path):
            self._run_async("Inspect dossier", lambda p=path: self._inspect_dir_worker(p))

        @eel.expose
        def action_fix_permissions_selected_dir(path):
            self._run_async("Correction permissions", lambda p=path: self._fix_permissions_dir_worker(p))

        @eel.expose
        def action_archive_selected_dir(path):
            self._run_async("Archive dossier", lambda p=path: self._archive_dir_worker(p))

        @eel.expose
        def action_delete_selected_dir(path, token):
            if (token or "").strip().upper() != "SUPPRIMER":
                self._log("Suppression annulee.")
                return
            self._run_async("Suppression dossier", lambda p=path: self._delete_dir_worker(p))

        @eel.expose
        def postes_list():
            return self.postes_list()

        @eel.expose
        def poste_add(nom):
            return self.poste_add(nom)

        @eel.expose
        def poste_revoke(poste_id):
            return self.poste_revoke(poste_id)

    # ─── Logging (direct Eel calls — thread-safe via WebSocket) ───

    def _classify_log_tag(self, line):
        txt = (line or "").strip()
        low = txt.lower()

        if txt.startswith("---") or txt.startswith("====="):
            return "log_section"
        if txt.startswith("[OK]") or txt.startswith("[SAFE]"):
            return "log_ok"
        if txt.startswith("[KO]") or txt.startswith("[RISK]") or txt.startswith("[ALERT]"):
            return "log_err"
        if txt.startswith("[WARN]") or "warning" in low or "avertissement" in low:
            return "log_warn"
        if "traceback" in low or "runtimeerror" in low or "exception" in low:
            return "log_err"
        if "error" in low and "0 error" not in low:
            return "log_err"
        if low.startswith("exit code:"):
            if low == "exit code: 0":
                return "log_ok"
            return "log_err"
        if txt.startswith("[INFO]") or low.startswith("connected to"):
            return "log_info"
        return "log_normal"

    def _masquer_mots_de_passe(self, texte):
        """Remplace les mots de passe connus par des etoiles dans un texte."""
        texte = str(texte or "")
        secrets = (
            str(self.state.get("sudo_password") or "").strip(),
            str(self.state.get("password") or ""),
            str(getattr(self, "_session_account_password", "") or ""),
        )
        for secret in secrets:
            if secret:
                texte = texte.replace(secret, "***")
        return texte

    def _verifier_refus_sudo(self, command, code, sortie):
        """Remplace un echec sudo par une phrase claire, sans le mot de passe."""
        if code == 0 or PHRASE_SUDO_CHAMP_AVANCE not in (sortie or ""):
            return
        if (
            "FABSUITE_SUDO_SOURCE=compte" in command
            or "sudo_compte=1" in command
        ):
            message = MESSAGE_SUDO_REFUSE_COMPTE
        elif "SUDO_PASSWORD=" in command or "sudo_fourni=1" in command:
            message = MESSAGE_SUDO_REFUSE
        else:
            message = MESSAGE_SUDO_REQUIS
        raise SudoMotDePasseRefuse(self._masquer_mots_de_passe(message))

    def _log(self, msg):
        for line in self._masquer_mots_de_passe(msg).splitlines():
            tag = self._classify_log_tag(line)
            try:
                eel.log_append(line, tag)()
            except Exception:
                # Ne jamais recopier la ligne sur la console : meme masquee,
                # un repli ne doit pas devenir un journal en clair.
                pass

    def _set_connection_status(self, text):
        connected = "Connect" in text
        try:
            eel.set_connection_status(text, connected)()
        except Exception:
            pass

    def _set_actions_enabled(self, enabled):
        try:
            eel.set_actions_enabled(bool(enabled))()
        except Exception:
            pass

    def _set_action_running(self, label=""):
        """Signale au front le libelle de l'action en cours (vide = terminee).

        Le front l'affiche dans la barre d'etat et s'en sert pour demander
        confirmation avant une fermeture de fenetre.
        """
        try:
            eel.set_action_running(str(label or ""))()
        except Exception:
            pass

    def _compute_actions_enabled(self):
        if self._actions_locked:
            return False
        return (self.client is not None) or self._is_local_mode()

    def _refresh_actions_state(self):
        self._set_actions_enabled(self._compute_actions_enabled())

    def manual_unlock_ui(self):
        """Debloque l'interface, sans jamais interrompre une action en cours.

        Le bouton sert a recuperer une interface figee : il libere
        `_actions_locked`, mais `_action_running` reste vrai tant que le worker
        tourne, donc Connecter et Deconnecter continuent de refuser.
        """
        en_cours = self._action_running
        self._actions_locked = False
        self._refresh_actions_state()
        if en_cours:
            self._show_alert(
                "Action en cours",
                "L'interface est debloquee, mais une action tourne encore "
                "(sauvegarde, restauration ou verification) : Connecter et "
                "Deconnecter restent bloques jusqu'a la fin.",
            )
            self._log("UI deverrouillee manuellement (action en cours)")
            return
        self._log("UI deverrouillee manuellement")

    def _set_dir_rows(self, rows):
        self._dir_rows = rows
        try:
            eel.set_dir_rows(rows)()
        except Exception:
            pass

    def _set_scan_info(self, text):
        try:
            eel.set_scan_info(text)()
        except Exception:
            pass

    def _show_alert(self, title, msg):
        try:
            eel.show_alert(title, msg)()
        except Exception:
            pass

    def _show_ssh_only_info(self, action_name):
        self._show_alert(
            "Mode local",
            f"L'action '{action_name}' est disponible uniquement en mode Serveur SSH.",
        )

    # ─── Config persistence ───

    def _load_config(self):
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return

        self.state["host"] = ""
        self.state["port"] = str(data.get("port", "22") or "22")
        self.state["user"] = ""
        self.state["target"] = ""
        self.state["auth"] = data.get("auth", "password")
        self.state["key_path"] = ""
        if PERSIST_SSH_IDENTITY:
            # Adresse deja connue : le premier ecran ne s'affiche plus.
            self.state["host"] = str(data.get("host", "") or "").strip()
            self.state["user"] = str(data.get("user", "") or "").strip()
            self.state["target"] = str(data.get("target", "") or "").strip()
            self.state["key_path"] = str(data.get("key_path", "") or "").strip()
        self.state["remote_dir"] = data.get("remote_dir", DEFAULT_REMOTE_DIR)
        saved_repo_url = (data.get("git_repo_url") or "").strip()
        if not saved_repo_url or "OWNER_OR_ORG" in saved_repo_url or "<owner>" in saved_repo_url:
            saved_repo_url = DEFAULT_MONOREPO_URL
        self.state["repo_url"] = saved_repo_url
        run_mode = str(data.get("run_mode", "ssh")).strip().lower()
        self.state["run_mode"] = "local" if run_mode == "local" else "ssh"
        self.state["logs_app"] = data.get(
            "logs_app", modes.APP_JOURNAUX_DEFAUT
        )
        self.state["dir_root"] = data.get("dir_root", "~")
        self.state["dir_depth"] = str(data.get("dir_depth", "3"))
        advanced_raw = data.get("advanced", False)
        if isinstance(advanced_raw, bool):
            self.state["advanced"] = advanced_raw
        else:
            self.state["advanced"] = str(advanced_raw).strip().lower() in ("1", "true", "yes", "on")
        # Signature de la derniere alerte de sauvegarde deja montree. Une meme
        # panne ne revient pas a chaque ouverture ; une nouvelle panne si.
        self.state["backup_alert_seen"] = str(
            data.get("backup_alert_seen", "") or ""
        ).strip()

    def _save_config(self):
        target_value = self.state.get("target", "").strip()
        host_value = self.state.get("host", "").strip()
        user_value = self.state.get("user", "").strip()
        key_path_value = self.state.get("key_path", "").strip()

        if not PERSIST_SSH_IDENTITY:
            target_value = ""
            host_value = ""
            user_value = ""
            key_path_value = ""

        data = {
            "target": target_value,
            "host": host_value,
            "port": self.state.get("port", "22").strip(),
            "user": user_value,
            "auth": self.state.get("auth", "password").strip(),
            "key_path": key_path_value,
            "remote_dir": self.state.get("remote_dir", DEFAULT_REMOTE_DIR).strip(),
            "git_repo_url": self.state.get("repo_url", DEFAULT_MONOREPO_URL).strip(),
            "run_mode": self.state.get("run_mode", "ssh").strip(),
            "logs_app": self.state.get(
                "logs_app", modes.APP_JOURNAUX_DEFAUT
            ).strip(),
            "dir_root": self.state.get("dir_root", "~").strip(),
            "dir_depth": self.state.get("dir_depth", "3").strip(),
            "advanced": bool(self.state.get("advanced", False)),
            "backup_alert_seen": str(
                self.state.get("backup_alert_seen", "") or ""
            ).strip(),
        }
        try:
            # Ecriture atomique : un arret brutal ne laisse jamais un fichier
            # a moitie ecrit, donc jamais un serveur oublie au lancement.
            temporaire = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
            temporaire.write_text(json.dumps(data, indent=2), encoding="utf-8")
            # Le fichier ne contient aucune phrase secrete, mais il dit ou est
            # le serveur : il reste lisible par le seul proprietaire.
            try:
                os.chmod(temporaire, 0o600)
            except OSError:
                pass
            os.replace(temporaire, CONFIG_PATH)
        except Exception as exc:
            self._log(f"Warning: cannot save config: {exc}")

    def _cle_locale_existante(self):
        """Chemin de la cle du poste si elle existe deja, sinon chaine vide.

        Ne cree jamais de cle : un oubli ne doit pas fabriquer de fichier.
        """
        try:
            privee = self._dossier_cle_locale() / CLE_SSH_NOM
            return str(privee) if privee.is_file() else ""
        except Exception:
            return ""

    @staticmethod
    def _script_retrait_cle(ligne):
        """Script distant : retire notre seule ligne de `authorized_keys`.

        Le fichier est sauvegarde avant modification. `cat >` garde le meme
        fichier, donc les permissions restent inchangees. Les autres lignes ne
        sont jamais touchees.
        """
        import base64 as _base64

        encodee = _base64.b64encode(ligne.encode("utf-8")).decode("ascii")
        return (
            "key=$(printf %s " + shlex.quote(encodee) + " | base64 -d) || exit 3\n"
            'f="$HOME/.ssh/authorized_keys"\n'
            'if [ ! -f "$f" ]; then echo ABSENTE; exit 0; fi\n'
            'if ! grep -qxF -- "$key" "$f" 2>/dev/null; then echo ABSENTE; exit 0; fi\n'
            'cp -p "$f" "$f.fabsuite-$(date +%Y%m%d-%H%M%S).bak" || exit 9\n'
            'tmp=$(mktemp) || exit 10\n'
            'grep -vxF -- "$key" "$f" > "$tmp" || true\n'
            'cat "$tmp" > "$f" || exit 11\n'
            'rm -f "$tmp"\n'
            "echo RETIREE\n"
        )

    def _retirer_cle_serveur(self):
        """Retire du serveur la cle du poste. Retourne (fait, message)."""
        try:
            dossier = self._dossier_cle_locale()
            privee = dossier / CLE_SSH_NOM
            publique = dossier / CLE_SSH_PUB_NOM
            if publique.is_file():
                ligne = publique.read_text(encoding="utf-8").strip()
            elif privee.is_file():
                # Cle privee deja la : le fichier public se reconstruit, sans
                # jamais ecraser de cle existante.
                _chemin, ligne = self._cle_locale()
                ligne = ligne.strip()
            else:
                ligne = ""
        except Exception:
            ligne = ""
        if not ligne:
            return False, (
                "La clé de ce poste est introuvable : rien n'a été retiré du serveur."
            )
        if self.client is None:
            return False, (
                "Aucune session SSH : la clé n'a pas pu être retirée du serveur."
            )
        try:
            sortie = self._exec_remote_simple(self._script_retrait_cle(ligne)).strip()
        except Exception:
            return False, (
                "Le retrait de la clé sur le serveur n'a pas abouti : "
                "la clé reste sur le serveur."
            )
        if "RETIREE" in sortie:
            return True, "La clé de ce poste a été retirée du serveur."
        if "ABSENTE" in sortie:
            return False, (
                "La clé de ce poste n'était pas dans authorized_keys : "
                "rien n'a été retiré du serveur."
            )
        return False, (
            "Le retrait de la clé sur le serveur n'a pas abouti : "
            "la clé reste sur le serveur."
        )

    def oublier_serveur(self, retirer_cle=False):
        """Oublie le serveur enregistre sur ce poste.

        Efface l'hote, l'utilisateur, le port et le chemin de la cle. Le mot de
        passe n'est jamais ecrit sur le disque. Les donnees du serveur et les
        journaux locaux ne sont pas touches. Le premier ecran revient ensuite.
        La cle du poste reste sur le disque ; `retirer_cle` retire seulement
        sa ligne de `authorized_keys` sur le serveur, avant la coupure.
        """
        resultat = {"ok": True, "cle_locale": self._cle_locale_existante()}
        if retirer_cle:
            fait, message = self._retirer_cle_serveur()
            resultat["cle_retiree"] = bool(fait)
            resultat["cle_message"] = message
        if self.client is not None:
            try:
                self.disconnect_ssh(silent=True)
            except Exception:
                # Une session deja coupee ne doit pas garder l'adresse.
                self.client = None
        self.state["host"] = ""
        self.state["user"] = ""
        self.state["target"] = ""
        self.state["password"] = ""
        self.state["key_path"] = ""
        self.state["port"] = "22"
        self.state["auth"] = "password"
        self._save_config()
        self._log("Serveur oublie : le premier ecran revient au prochain lancement.")
        resultat["state"] = dict(self.state)
        return resultat

    # ─── SSH target parsing ───

    def _parse_ssh_target(self):
        target = self.state.get("target", "").strip()
        host = self.state.get("host", "").strip()
        user = self.state.get("user", "").strip()
        port_str = self.state.get("port", "22").strip() or "22"

        if target:
            if "@" in target:
                user_part, host_part = target.split("@", 1)
                user = user_part.strip()
            else:
                host_part = target

            host_part = host_part.strip()
            if not user:
                raise RuntimeError("Format attendu: utilisateur@hote (ex: loritz@192.168.1.74)")

            if host_part.count(":") == 1:
                h, p = host_part.rsplit(":", 1)
                if p.isdigit():
                    host = h.strip()
                    port_str = p.strip()
                else:
                    host = host_part
            else:
                host = host_part

        if not host or not user:
            raise RuntimeError("Renseigne la cible SSH sous la forme utilisateur@hote")

        try:
            port = int(port_str)
        except ValueError as exc:
            raise RuntimeError("Port SSH invalide") from exc

        self.state["host"] = host
        self.state["user"] = user
        self.state["port"] = str(port)
        self.state["target"] = f"{user}@{host}"
        return host, user, port

    # ─── Async worker pattern ───

    def _run_async(self, label, target):
        if self._action_running:
            # Un « Debloquer » remet l'interface a zero : sans cette garde, un
            # second backup ou verify demarrerait en parallele du worker en
            # cours. Reverrouille l'interface et refuse le lancement.
            self._actions_locked = True
            self._refresh_actions_state()
            self._show_alert(
                "Action en cours",
                "Une action est deja en cours (sauvegarde, restauration ou "
                "verification). Attends qu'elle se termine avant d'en lancer "
                "une autre ; l'interface est reverrouillee.",
            )
            self._log(f"Action refusee ({label}): action deja en cours.")
            self._simple_flow_active = False
            return
        self._cancel_requested.clear()
        self._actions_locked = True
        self._action_running = True
        self._set_action_running(label)
        self._refresh_actions_state()

        def worker():
            self._log(f"--- {label} ---")
            try:
                target()
            except NonConnecte as exc:
                # Precondition, pas une coupure : les workers a alerte dediee
                # relancent ce type pour eviter « ... impossible ».
                self._show_alert(
                    "Non connecte",
                    "Aucune session SSH active. Clique sur Connecter, puis "
                    f"relance « {label} ».",
                )
                self._log(f"Action refusee ({label}): {exc}")
            except ConnexionSSHPerdue as exc:
                # Dernier filet pour les actions qui ne font pas d'alerte
                # dediee (journaux, cleanup, prepare-host, repair-env,
                # pre-check, upload, scan, inspection de dossiers) : sans ceci
                # une coupure ne laisserait qu'une ligne dans le terminal.
                self._alerter_connexion_perdue(
                    f"« {label} »", "du terminal", helper=False
                )
                self._log(f"Connexion perdue ({label}): {exc.detail}")
            except SudoMotDePasseRefuse as exc:
                self._log(f"ERROR: {exc}")
                if not getattr(self, "_simple_flow_active", False):
                    self._show_alert("Mot de passe administrateur", str(exc))
            except RuntimeError as exc:
                # Erreur metier deja expliquee par l'alerte : une traceback
                # Python dans la console du GUI n'aide pas l'operateur.
                self._log(f"ERROR: {exc}")
            except Exception as exc:
                self._log(f"ERROR inattendue: {exc}")
                # La trace reste disponible pour le diagnostic, mais jamais
                # dans la console de l'interface.
                try:
                    with (Path.home() / ".fabsuite_ssh_gui_traceback.log").open(
                        "a", encoding="utf-8"
                    ) as journal:
                        journal.write(
                            f"\n--- {datetime.now().astimezone().isoformat()} "
                            f"{label} ---\n{traceback.format_exc()}"
                        )
                except OSError:
                    pass
            finally:
                self._log(f"--- end: {label} ---")
                self._simple_flow_active = False
                self._actions_locked = False
                self._action_running = False
                self._set_action_running()
                self._refresh_actions_state()

        threading.Thread(target=worker, daemon=True).start()

    # ─── SSH connection ───

    def connect_ssh(self):
        if self._action_running:
            # `_connect_worker` commence par `disconnect_ssh(silent=True)` :
            # reconnecter pendant une action couperait le worker comme le ferait
            # le bouton Deconnecter.
            self._show_alert(
                "Action en cours",
                "Une action est en cours (sauvegarde, restauration ou verification). "
                "Attends qu'elle se termine avant de te reconnecter.",
            )
            self._log("Reconnexion refusee: action en cours.")
            return
        self._run_async("Connect SSH", self._connect_worker)

    # ─── Lancement : reprendre la connexion gardee sur le poste ───

    def demarrer_connexion(self):
        """Au lancement, une seule tentative avec la cle deja posee.

        Lit `self.state` (rempli une seule fois par `_load_config`) et ne
        demande rien : ni mot de passe, ni fenetre d'alerte. Le front affiche
        une phrase et propose « Se reconnecter ». Le mot de passe n'est jamais
        garde : s'il manque, la reponse le dit et le front ouvre l'ecran de
        connexion deja rempli.
        """
        base = {
            "host": str(self.state.get("host", "")).strip(),
            "user": str(self.state.get("user", "")).strip(),
            "port": str(self.state.get("port", "22")).strip() or "22",
        }
        if str(self.state.get("run_mode", "ssh")).strip().lower() == "local":
            return {"ok": False, "raison": "mode-local", **base}
        host, user, port = base["host"], base["user"], base["port"]
        if host or user:
            try:
                host, user, port = self._parse_ssh_target()
                base = {"host": host, "user": user, "port": str(port)}
                port = str(port)
            except RuntimeError:
                pass
        if not host or not user:
            return {"ok": False, "raison": "aucun-serveur", **base}
        if self._action_running:
            return {"ok": False, "raison": "action", **base}
        auth = str(self.state.get("auth", "password")).strip()
        cle = str(self.state.get("key_path", "")).strip()
        if auth != "key" or not cle:
            # Sans cle, il faudrait un mot de passe : il n'est pas garde.
            return {"ok": False, "raison": "mot-de-passe-requis", **base}
        if not Path(os.path.expanduser(cle)).is_file():
            return {"ok": False, "raison": "cle-absente", **base}
        self._derniere_erreur_connexion = None
        try:
            self._connect_worker(silencieux=True)
        except Exception:
            if self.client is not None:
                # La session est ouverte : seul un pas suivant a echoue.
                return {
                    "ok": True,
                    "raison": "connecte",
                    "message": f"Connecté à {user}@{host}.",
                    **base,
                }
            echec = self._derniere_erreur_connexion
            if echec is not None:
                try:
                    port_num = int(port)
                except (TypeError, ValueError):
                    port_num = 22
                classe = self._classer_echec_connexion(echec, host, user, port_num)
            else:
                classe = self._resultat_connexion(
                    "inconnu",
                    "Connexion impossible",
                    f"Le serveur {host} n'a pas répondu.",
                    "Vérifie que la machine est allumée, puis réessaie.",
                )
            raison = "injoignable"
            if classe.get("code") == "identifiants":
                raison = "cle-refusee"
            elif classe.get("code") == "securite":
                raison = "securite"
            return {
                "ok": False,
                "raison": raison,
                "code": classe.get("code", ""),
                "titre": classe.get("titre", ""),
                "detail": classe.get("message", ""),
                "action": classe.get("action", ""),
                **base,
            }
        self._log(f"Reconnexion au lancement: {user}@{host}:{port}")
        return {
            "ok": True,
            "raison": "connecte",
            "message": f"Connecté à {user}@{host}.",
            **base,
        }

    # ─── Premier ecran : test de connexion guide ───

    @staticmethod
    def _resultat_connexion(code, titre, message, action):
        """Reponse du test de connexion. Le front affiche titre, phrase, action."""
        return {
            "ok": False,
            "code": code,
            "titre": titre,
            "message": message,
            "action": action,
        }

    @staticmethod
    def _classer_echec_connexion(exc, host, user, port):
        """Traduit une erreur SSH en l'un des quatre cas de l'ecran de depart."""
        authentification = getattr(paramiko, "AuthenticationException", ())
        if authentification and isinstance(exc, authentification):
            return FabSuiteBackend._resultat_connexion(
                "identifiants",
                "Identifiants refusés",
                f"Le serveur {host} a refusé l'utilisateur « {user} » ou le mot de passe.",
                "Vérifie l'identifiant et le mot de passe, puis réessaie. "
                "Une clé SSH évite de ressaisir le mot de passe.",
            )
        if isinstance(exc, (socket.timeout, TimeoutError)):
            return FabSuiteBackend._resultat_connexion(
                "injoignable",
                "Serveur injoignable",
                f"Le serveur {host} ne répond pas.",
                "Vérifie que la machine est allumée, branchée au réseau, et que "
                "l'adresse IP est la bonne.",
            )
        if isinstance(exc, socket.gaierror):
            return FabSuiteBackend._resultat_connexion(
                "injoignable",
                "Adresse introuvable",
                f"Le nom « {host} » n'est pas reconnu sur le réseau.",
                "Écris l'adresse IP du serveur (par exemple 192.168.1.50), puis réessaie.",
            )
        if isinstance(exc, getattr(paramiko, "BadHostKeyException", ())):
            return FabSuiteBackend._resultat_connexion(
                "securite",
                "Serveur différent de la dernière fois",
                "La clé du serveur a changé : ce n'est peut-être pas la même machine.",
                "Vérifie que l'adresse est la bonne. Si le serveur a été réinstallé, "
                "recommence la connexion depuis l'interface avancée.",
            )
        message = str(exc or "").lower()
        if "banner" in message or "protocol" in message or isinstance(
            exc, getattr(paramiko, "SSHException", ())
        ):
            return FabSuiteBackend._resultat_connexion(
                "ssh_ferme",
                "SSH ne répond pas",
                f"Le serveur {host} répond sur le port {port}, mais pas en SSH.",
                "Active le service SSH sur le serveur (voir le tutoriel), puis réessaie.",
            )
        return FabSuiteBackend._resultat_connexion(
            "inconnu",
            "Connexion impossible",
            f"Le centre de contrôle n'a pas pu se connecter à {host}.",
            "Vérifie l'adresse et réessaie. Si cela continue, utilise une clé SSH.",
        )

    def _dossier_cle_locale(self):
        """Dossier de la cle dediee au GUI, dans le profil du poste."""
        return Path.home() / ".ssh"

    def _cle_locale(self):
        """Cle Ed25519 du poste : creee une fois, jamais ecrasee.

        La moitie privee reste dans le profil. Elle n'est relue que si le
        fichier public manque, pour le reconstruire.
        """
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519

        dossier = self._dossier_cle_locale()
        dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
        privee = dossier / CLE_SSH_NOM
        publique = dossier / CLE_SSH_PUB_NOM
        if privee.exists():
            if publique.exists():
                ligne = publique.read_text(encoding="utf-8").strip()
                if ligne:
                    return privee, ligne
            cle = serialization.load_ssh_private_key(
                privee.read_bytes(), password=None
            )
            ligne = cle.public_key().public_bytes(
                encoding=serialization.Encoding.OpenSSH,
                format=serialization.PublicFormat.OpenSSH,
            ).decode("ascii").strip()
            publique.write_text(ligne + "\n", encoding="utf-8")
            return privee, ligne

        cle = ed25519.Ed25519PrivateKey.generate()
        privee.write_bytes(
            cle.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.OpenSSH,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        try:
            os.chmod(privee, 0o600)
        except OSError:
            pass
        ligne = cle.public_key().public_bytes(
            encoding=serialization.Encoding.OpenSSH,
            format=serialization.PublicFormat.OpenSSH,
        ).decode("ascii").strip()
        publique.write_text(ligne + "\n", encoding="utf-8")
        return privee, ligne

    @staticmethod
    def _script_cle_publique(ligne):
        """Script distant : ajoute la ligne si absente, ne remplace rien."""
        import base64 as _base64

        encodee = _base64.b64encode(ligne.encode("utf-8")).decode("ascii")
        return (
            "key=$(printf %s " + shlex.quote(encodee) + " | base64 -d) || exit 3\n"
            'mkdir -p "$HOME/.ssh" || exit 4\n'
            'chmod 700 "$HOME/.ssh" || exit 5\n'
            'touch "$HOME/.ssh/authorized_keys" || exit 6\n'
            'chmod 600 "$HOME/.ssh/authorized_keys" || exit 7\n'
            'if grep -qxF -- "$key" "$HOME/.ssh/authorized_keys" 2>/dev/null; then echo DEJA; exit 0; fi\n'
            'if [ -s "$HOME/.ssh/authorized_keys" ] && [ "$(tail -c1 "$HOME/.ssh/authorized_keys" | wc -l)" -eq 0 ]; then printf "\\n" >> "$HOME/.ssh/authorized_keys"; fi\n'
            'printf "%s\\n" "$key" >> "$HOME/.ssh/authorized_keys" || exit 8\n'
            "echo AJOUTEE\n"
        )

    def _installer_cle_publique(self, client):
        """Pose la cle publique dans `authorized_keys`, sans bloquer la session."""
        try:
            privee, ligne = self._cle_locale()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"La clé du poste n'a pas pu être préparée : {exc}",
            }
        try:
            script = self._script_cle_publique(ligne)
            _, stdout, stderr = client.exec_command(
                "bash -c " + shlex.quote(script), timeout=15
            )
            sortie = stdout.read().decode("utf-8", errors="replace").strip()
            canal = getattr(stdout, "channel", None)
            code = canal.recv_exit_status() if canal is not None else 0
            if code != 0:
                detail = ""
                try:
                    detail = stderr.read().decode("utf-8", errors="replace").strip()[:160]
                except Exception:
                    detail = ""
                return {
                    "ok": False,
                    "error": "Le serveur n'a pas accepté la clé."
                    + (f" {detail}" if detail else ""),
                }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"La clé n'a pas pu être posée : {exc}",
            }
        if "AJOUTEE" in sortie:
            return {
                "ok": True,
                "installed": True,
                "already": False,
                "private_path": str(privee),
            }
        if "DEJA" in sortie:
            return {
                "ok": True,
                "installed": False,
                "already": True,
                "private_path": str(privee),
            }
        return {"ok": False, "error": "Le serveur n'a pas confirmé la clé."}

    @staticmethod
    def _message_cle(auth, resultat_cle):
        """Phrase de succes qui dit ce qui vient de se passer, sans jargon."""
        if not resultat_cle.get("ok"):
            return ""
        if auth == "key":
            return "Ce poste se connecte déjà par sa clé."
        if resultat_cle.get("installed"):
            return (
                "C'est bon. La prochaine fois, plus de mot de passe : "
                "ce poste a maintenant sa clé."
            )
        return (
            "C'est bon. Ce poste avait déjà sa clé : "
            "la prochaine fois, plus de mot de passe."
        )

    def test_ssh_connection(self, host, user, port, auth, password, key_path):
        """Teste une connexion sans rien enregistrer en cas d'echec.

        Quatre cas distincts : injoignable, SSH ferme, identifiants refuses,
        droits insuffisants. Au succes seulement, l'adresse est enregistree et
        la session remplace celle en cours ; le mot de passe reste en memoire.
        """
        host = str(host or "").strip()
        user = str(user or "").strip()
        port_brut = str(port or "22").strip() or "22"
        try:
            port_num = int(port_brut)
        except ValueError:
            port_num = 0
        if not host or not user:
            return self._resultat_connexion(
                "saisie",
                "Il manque une information",
                "Écris l'adresse du serveur et l'identifiant.",
                "Remplis les deux champs, puis clique sur « Tester la connexion ».",
            )
        if not 1 <= port_num <= 65535:
            return self._resultat_connexion(
                "saisie",
                "Port invalide",
                f"Le port « {port_brut} » n'est pas un numéro valide.",
                "Laisse 22, sauf si ton serveur utilise un autre port.",
            )
        auth = "key" if str(auth or "").strip() == "key" else "password"
        key_path = str(key_path or "").strip()
        password = str(password or "")
        if auth == "key" and not key_path:
            return self._resultat_connexion(
                "saisie",
                "Clé SSH manquante",
                "Indique le fichier de ta clé privée.",
                "Écris le chemin de la clé (par exemple ~/.ssh/id_ed25519), puis réessaie.",
            )
        if auth == "password" and not password:
            return self._resultat_connexion(
                "saisie",
                "Mot de passe manquant",
                "Écris le mot de passe du serveur.",
                "Le mot de passe n'est pas enregistré : il sert seulement à ouvrir la session.",
            )
        if paramiko is None:
            return self._resultat_connexion(
                "inconnu",
                "Module SSH absent",
                "Le module SSH (paramiko) n'est pas installé sur ce poste.",
                "Installe les dépendances du lanceur, puis réessaie.",
            )
        if self._action_running:
            return self._resultat_connexion(
                "action",
                "Action en cours",
                "Une sauvegarde ou une mise à jour tourne déjà.",
                "Attends la fin de l'action, puis teste la connexion.",
            )

        # 1. Le serveur repond-il sur le reseau ?
        try:
            socket.getaddrinfo(host, port_num, type=socket.SOCK_STREAM)
        except socket.gaierror:
            return self._classer_echec_connexion(
                socket.gaierror("nom introuvable"), host, user, port_num
            )
        try:
            with socket.create_connection((host, port_num), timeout=6):
                pass
        except ConnectionRefusedError:
            return self._resultat_connexion(
                "ssh_ferme",
                "SSH n'est pas ouvert",
                f"Le serveur {host} répond, mais rien n'écoute en SSH sur le port {port_num}.",
                "Active le service SSH sur le serveur (voir le tutoriel), puis réessaie.",
            )
        except (socket.timeout, TimeoutError, OSError) as exc:
            return self._classer_echec_connexion(exc, host, user, port_num)

        # 2. Les identifiants sont-ils acceptes ?
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = {
            "hostname": host,
            "port": port_num,
            "username": user,
            "timeout": 15,
            "allow_agent": False,
            "look_for_keys": False,
        }
        if auth == "key":
            kwargs["key_filename"] = key_path
            if password:
                kwargs["passphrase"] = password
        else:
            kwargs["password"] = password
        try:
            client.connect(**kwargs)
        except Exception as exc:
            try:
                client.close()
            except Exception:
                pass
            return self._classer_echec_connexion(exc, host, user, port_num)

        # 3. Ce compte peut-il installer la suite ? Lecture seule : on verifie
        #    que son dossier personnel est inscriptible, sans rien y creer.
        try:
            transport = client.get_transport()
            if transport is not None:
                transport.set_keepalive(30)
            _, sortie, _ = client.exec_command(
                'bash -lc \'test -w "$HOME" && echo OK\'', timeout=15
            )
            droits = sortie.read().decode("utf-8", errors="replace").strip()
        except Exception:
            droits = ""
        if droits != "OK":
            try:
                client.close()
            except Exception:
                pass
            return self._resultat_connexion(
                "droits",
                "Droits insuffisants",
                f"La connexion à {host} a réussi, mais le compte « {user} » "
                "n'a pas les droits nécessaires.",
                "Utilise un compte du groupe sudo (administrateur), puis réessaie.",
            )

        # 4. Succes : la session remplace l'ancienne et l'adresse est gardee.
        self.disconnect_ssh(silent=True)
        self.client = client
        try:
            self.remote_home = self._exec_remote_simple("echo $HOME").strip()
        except Exception:
            self.remote_home = None

        # Confort : avec un mot de passe, on pose la cle publique du poste.
        # Un echec ne ferme pas la session et ne change pas la connexion.
        if auth == "password":
            resultat_cle = self._installer_cle_publique(client)
        else:
            resultat_cle = {
                "ok": True,
                "installed": False,
                "already": True,
                "private_path": key_path,
            }

        self.state["host"] = host
        self.state["user"] = user
        self.state["target"] = f"{user}@{host}"
        self.state["port"] = str(port_num)
        self.state["auth"] = auth
        self.state["key_path"] = key_path
        self.state["run_mode"] = "ssh"
        self._repair_attempted.clear()
        self._docker_host_override = ""
        # En memoire pour la session seulement (mot de passe ou phrase de
        # passe de la cle) : jamais ecrit dans le fichier local.
        self.state["password"] = password
        # Memoire de session seulement : le mot de passe du compte pourra
        # servir une fois a sudo si le champ « Sudo » reste vide, meme si la
        # cle a ete posee et que `state["password"]` est ensuite vide.
        self._session_account_password = password if auth != "key" else ""
        if resultat_cle.get("ok"):
            # La cle est posee (ou deja presente) : la prochaine connexion
            # l'utilise. Le mot de passe reste accepte cote serveur.
            self.state["auth"] = "key"
            self.state["key_path"] = resultat_cle.get("private_path", "")
            self.state["password"] = ""
        self._save_config()
        self._set_connection_status(f"Connecte: {user}@{host}:{port_num}")
        self._refresh_actions_state()
        self._log(f"Connexion testee et ouverte: {user}@{host}:{port_num}")
        return {
            "ok": True,
            "code": "ok",
            "titre": "Connexion réussie",
            "message": f"Serveur {user}@{host} enregistré.",
            "action": "",
            "key": resultat_cle,
            "key_message": self._message_cle(auth, resultat_cle),
            "key_error": resultat_cle.get("error", ""),
        }

    def _connect_worker(self, silencieux=False):
        """Ouvre la session avec l'etat courant.

        `silencieux=True` sert au lancement : l'echec remonte au front sous
        forme de phrase, sans fenetre d'alerte.
        """
        if paramiko is None:
            raise RuntimeError(
                message_paquet_absent(
                    "paramiko",
                    "le composant SSH paramiko",
                    "La connexion SSH ne peut pas demarrer",
                )
            )

        host, user, port = self._parse_ssh_target()
        self.disconnect_ssh(silent=True)

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        kwargs = {
            "hostname": host,
            "port": port,
            "username": user,
            "timeout": 15,
            "allow_agent": False,
            "look_for_keys": False,
        }

        auth = self.state.get("auth", "password").strip()
        password = ""
        if auth == "key":
            key_path = self.state.get("key_path", "").strip()
            if not key_path:
                raise RuntimeError("Key path is required for key auth")
            kwargs["key_filename"] = key_path
            pwd = self.state.get("password", "").strip()
            if pwd:
                kwargs["passphrase"] = pwd
        else:
            password = self.state.get("password", "")
            if not password:
                raise RuntimeError("Password is required for password auth")
            kwargs["password"] = password

        try:
            client.connect(**kwargs)
        except Exception as exc:
            # Aucune session n'a existe : alerte dediee plutot qu'une simple
            # trace dans le terminal (le filet `_run_async` ne couvre que les
            # coupures d'une session deja etablie).
            try:
                client.close()
            except Exception:
                pass
            # Garde l'erreur brute : au lancement, `demarrer_connexion` la
            # traduit (cle refusee, serveur injoignable, ...) sans alerte.
            self._derniere_erreur_connexion = exc
            if not silencieux:
                self._alerter_connexion_impossible(exc, host, user, port)
            raise RuntimeError(f"connexion SSH impossible: {exc}") from exc
        transport = client.get_transport()
        if transport is not None:
            # Un backup ou une verification longue peut laisser la session
            # silencieuse ; sans keepalive, le serveur peut couper la connexion.
            transport.set_keepalive(30)
        self.client = client
        self._repair_attempted.clear()
        self._docker_host_override = ""
        self.remote_home = self._exec_remote_simple("echo $HOME").strip()
        self._save_config()
        self._session_account_password = password if auth != "key" else ""
        self._set_connection_status(f"Connecte: {user}@{host}:{port}")
        # La connexion automatique du lancement passe par ici, hors `_run_async` :
        # sans cette ligne, `actions_enabled` restait faux cote interface et les
        # boutons SSH (Analyser maintenant, Verifier, ...) restaient grises
        # jusqu'au prochain changement d'onglet.
        self._refresh_actions_state()
        self._log(f"Connected to {host}:{port} as {user}")

    def disconnect_ssh(self, silent=False):
        if not silent and self._action_running:
            # Couper la session pendant un backup, une restauration ou une
            # verification interrompt le worker en pleine operation (snapshot
            # partiel, staging incomplet). Seuls les appels internes (session
            # perdue, reconnexion, fermeture de la fenetre) restent autorises.
            self._show_alert(
                "Action en cours",
                "Une action est en cours (sauvegarde, restauration ou verification). "
                "Attends qu'elle se termine avant de te deconnecter.",
            )
            self._log("Deconnexion refusee: action en cours.")
            return
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                # Un client deja coupe ne doit pas empecher l'etat de revenir
                # a « non connecte ».
                pass
            finally:
                self.client = None
                self.remote_home = None
        # Une session fermee ne garde pas le mot de passe du compte : il ne
        # servira pas a sudo apres une reconnexion par cle.
        self._session_account_password = ""
        # Pendant la fermeture de la fenetre, le websocket Eel est deja parti :
        # un appel JS bloquerait le processus jusqu'au delai d'attente.
        if not self._closing:
            self._set_connection_status("Non connecte")
            self._refresh_actions_state()
            self._set_dir_rows([])
            self._set_scan_info("Aucun scan effectue")
            if not silent:
                self._log("Disconnected")

    # ─── Remote command execution ───

    def _require_connection(self):
        if self.client is None:
            raise NonConnecte("Non connecte : clique sur Connecter")

        try:
            transport = self.client.get_transport()
        except Exception:
            transport = None
        if transport is None or not transport.is_active():
            # La session a ete coupee cote serveur (timeout, redemarrage ou
            # quota de sessions) : afficher « non connecte » tout de suite
            # plutot que de laisser l'en-tete sur « Connecte » et d'echouer
            # action apres action.
            self.disconnect_ssh(silent=True)
            # Meme type que pendant une commande : les workers et les lecteurs
            # d'etat gardent leur alerte « Connexion perdue » au lieu d'un
            # message generique.
            raise ConnexionSSHPerdue(
                "session inactive, clique sur Connecter",
                "Session SSH perdue : clique sur Connecter",
            )

    def _resolve_remote_dir(self):
        remote_dir = self.state.get("remote_dir", DEFAULT_REMOTE_DIR).strip() or DEFAULT_REMOTE_DIR
        if remote_dir.startswith("~/"):
            if not self.remote_home:
                self.remote_home = self._exec_remote_simple("echo $HOME").strip()
            remote_dir = f"{self.remote_home}/{remote_dir[2:]}"
        return remote_dir

    @staticmethod
    def _commande_avec_delai(command, delai):
        """Encadre une commande distante par `timeout` (Tue le processus)."""
        secondes = max(1, int(delai))
        return (
            f"timeout --signal=TERM --kill-after=5 {secondes}s "
            f"bash -lc {shlex.quote(command)}"
        )

    def _exec_remote_simple(self, command):
        self._require_connection()
        wrapped = self._commande_avec_delai(command, 30)
        # `_require_connection` a deja valide le transport ; ce controle couvre
        # une coupure entre les deux appels.
        transport = self.client.get_transport()
        if transport is None or not transport.is_active():
            raise self._connexion_perdue("transport inactif")
        try:
            stdin, stdout, stderr = self.client.exec_command(wrapped, timeout=30)
        except _erreurs_transport() as exc:
            raise self._connexion_perdue(exc) from exc
        # Paramiko garde chaque canal ouvert dans le transport tant qu'il n'est
        # pas ferme : sans cette fermeture, le quota de sessions du serveur
        # (MaxSessions) s'epuise action apres action et la session tombe.
        channel = stdout.channel
        try:
            channel.settimeout(30)
            stderr.channel.settimeout(30)
            out = stdout.read().decode("utf-8", errors="replace")
            err = stderr.read().decode("utf-8", errors="replace")
            code = channel.recv_exit_status()
        # `socket.timeout` herite d'OSError : doit rester avant la branche
        # ci-dessous pour garder son message dedie.
        except (socket.timeout, TimeoutError) as exc:
            raise RuntimeError("Remote command timeout (simple).") from exc
        except _erreurs_transport() as exc:
            # Socket ferme ou deconnecte : meme alerte que pendant une capture.
            raise self._connexion_perdue(exc) from exc
        finally:
            channel.close()
        if code == 124:
            raise DelaiDepasse(30)
        if code != 0:
            raise RuntimeError(err.strip() or out.strip() or f"command failed with code {code}")
        return out

    def _code_sortie_si_termine(self, channel):
        """Code de sortie si le canal a termine, sinon `None`.

        Regroupe les appels d'etat du canal : paramiko peut y lever une
        `SSHException` de session fermee, a ne pas laisser remonter brute.
        """
        try:
            if not channel.exit_status_ready():
                return None
            if channel.recv_ready() or channel.recv_stderr_ready():
                return None
            return channel.recv_exit_status()
        except _erreurs_transport() as exc:
            raise self._connexion_perdue(exc) from exc

    def _connexion_perdue(self, detail):
        """Repasse la session a « Non connecte » puis rend l'erreur dediee.

        Appele pendant une capture : le worker garde son alerte, on remet
        seulement l'en-tete et le client a zero pour ne pas laisser « Connecte »
        sur une session morte. Best-effort : une erreur d'interface ne doit
        jamais masquer l'erreur d'origine.
        """
        try:
            self.disconnect_ssh(silent=True)
            self._log("Session SSH perdue: etat GUI repasse a Non connecte.")
        except Exception:
            self._log("Session SSH perdue: mise a jour de l'etat GUI impossible.")
        return ConnexionSSHPerdue(detail)

    def _alerter_connexion_impossible(self, exc, host, user, port):
        """Alerte dediee quand la connexion initiale n'aboutit pas.

        Distincte de « Connexion perdue » : rien n'a ete perdu, la session n'a
        jamais existe. La cause est traduite pour eviter un errno brut.
        """
        if isinstance(exc, getattr(paramiko, "AuthenticationException", ())):
            cause = (
                "Authentification refusee : verifie l'utilisateur, le mot de "
                "passe ou la cle."
            )
        elif isinstance(exc, getattr(paramiko, "BadHostKeyException", ())):
            cause = (
                "Cle d'hote inattendue : verifie que le serveur est bien "
                "celui attendu."
            )
        elif isinstance(exc, (socket.timeout, TimeoutError)):
            cause = "Delai depasse : le serveur ne repond pas (hote, port ou pare-feu)."
        elif isinstance(exc, socket.gaierror):
            cause = "Nom d'hote introuvable : verifie l'adresse du serveur."
        else:
            cause = f"Detail : {exc}"
        self._show_alert(
            "Connexion SSH impossible",
            f"Impossible de se connecter a {user}@{host}:{port}.\n\n{cause}\n\n"
            "Verifie la cible, les identifiants et le reseau, puis reessaie.",
        )

    def _exec_remote_capture(
        self, command, timeout_sec=180, stdin_data=None, log_output=True
    ):
        """Execute une commande en journalisant sa sortie et la retourne.

        Contrairement a `_exec_remote_simple`, un code non nul n'est pas une
        exception : l'appelant decide (par exemple une verification de
        snapshots degradee). Retourne `(code, sortie_stdout_et_stderr)`.

        `stdin_data` permet de transmettre un secret hors de la ligne de
        commande. `log_output=False` est obligatoire pour une sortie qui peut
        contenir ce secret (mot de passe temporaire).
        """
        self._require_connection()
        # Marge de 5 s seulement pour les longs delais : un appel de 10 ou
        # 15 s garde exactement le delai demande par l'appelant.
        if timeout_sec >= 60:
            delai_distant = max(1, int(timeout_sec) - 5)
        else:
            delai_distant = max(1, int(timeout_sec))
        wrapped = self._commande_avec_delai(command, delai_distant)
        # `_require_connection` a deja valide le transport ; ce controle couvre
        # une coupure entre les deux appels, avant qu'un canal existe.
        transport = self.client.get_transport()
        if transport is None or not transport.is_active():
            raise self._connexion_perdue("transport inactif")

        try:
            channel = transport.open_session()
        except _erreurs_transport() as exc:
            # Session refusee entre le controle `is_active` et l'ouverture :
            # meme message que pendant la capture, sans canal a fermer.
            raise self._connexion_perdue(exc) from exc
        # Comme `_exec_remote_simple`, le canal doit etre ferme dans tous les
        # cas : le transport le reference jusqu'a sa fermeture et le serveur
        # compte les sessions ouvertes.
        try:
            try:
                channel.settimeout(1.0)
                channel.exec_command(wrapped)
                if stdin_data is not None:
                    channel.sendall(stdin_data.encode("utf-8"))
                    channel.shutdown_write()
            except _erreurs_transport() as exc:
                # Session refusee ou transport tombe a l'ouverture : meme
                # message que pendant la capture (le canal sera ferme plus bas).
                raise self._connexion_perdue(exc) from exc

            start = time.time()
            morceaux = []

            while True:
                if self._cancel_requested.is_set():
                    raise RuntimeError("action annulee par l'operateur")
                # Le transport peut tomber pendant la commande : sans ce
                # controle, la boucle attendrait le timeout complet (jusqu'a
                # 900 s) au lieu de signaler la coupure tout de suite.
                if not transport.is_active():
                    raise self._connexion_perdue("transport inactif")
                had_data = False

                try:
                    if channel.recv_ready():
                        chunk = channel.recv(8192).decode("utf-8", errors="replace")
                        if chunk:
                            morceaux.append(chunk)
                            if log_output:
                                self._log(chunk.rstrip())
                                self._maj_progression_bascule(chunk)
                            had_data = True

                    if channel.recv_stderr_ready():
                        chunk = channel.recv_stderr(8192).decode("utf-8", errors="replace")
                        if chunk:
                            morceaux.append(chunk)
                            if log_output:
                                self._log(chunk.rstrip())
                                self._maj_progression_bascule(chunk)
                            had_data = True
                # `socket.timeout` herite d'OSError : doit rester avant.
                except (socket.timeout, TimeoutError):
                    pass
                except _erreurs_transport() as exc:
                    # Socket ferme ou deconnecte : message actionnable plutot
                    # qu'un errno brut remonte par le worker.
                    raise self._connexion_perdue(exc) from exc

                code = self._code_sortie_si_termine(channel)
                if code is not None:
                    break

                if (time.time() - start) > timeout_sec:
                    raise DelaiDepasse(timeout_sec)

                if not had_data:
                    time.sleep(0.1)
        finally:
            try:
                channel.close()
            except Exception:
                pass

        sortie = "".join(morceaux)
        # Une lecture silencieuse (log_output=False) n'ecrit rien dans le
        # journal, pas meme la ligne « Exit code » : seules les actions et les
        # commandes journalisees laissent une trace.
        if log_output:
            self._log(f"Exit code: {code}")
        if code == 124:
            raise DelaiDepasse(timeout_sec)
        self._verifier_refus_sudo(command, code, sortie)
        return code, sortie

    def cancel_current_action(self):
        """Demande l'arret de la capture en cours (le helper continue serveur)."""
        if not self._action_running:
            return {"cancelled": False}
        self._cancel_requested.set()
        self._log("Annulation demandee: fermeture du canal en cours...")
        return {"cancelled": True}

    def _exec_remote_logged(self, command, allow_failure=False, timeout_sec=180):
        code, sortie = self._exec_remote_capture(command, timeout_sec=timeout_sec)
        self._last_helper_output = sortie or ""
        if code != 0 and not allow_failure:
            raise RuntimeError("Remote command failed")
        return code

    # ─── Deployment helpers ───

    def _docker_distant(self, commande, moteur=""):
        """Commande Docker distante, prefixee par le moteur de l'installation.

        `moteur` vient de la fiche d'etat quand elle est lue : aucun socket
        n'est suppose. Sans fiche, le choix explicite de la session puis le
        prefixe de secours (socket present) restent inchanges.
        """
        prefixe = DOCKER_DISTANT
        cible = str(moteur or self._docker_host_override or "").strip()
        if cible:
            prefixe = f"export DOCKER_HOST={shlex.quote(cible)}; " + prefixe
        return prefixe + commande

    def _mot_de_passe_sudo(self):
        """Mot de passe administrateur de l'action et sa source.

        Ordre : mot de passe « Sudo » memorise, sinon mot de passe du compte
        utilise pour la connexion SSH (garde en memoire pour la session),
        sinon rien. Aucun essai n'ecrit dans le fichier de configuration et le
        mot de passe du compte n'est jamais recopie dans `sudo_password`.
        """
        sudo_pass = str(self.state.get("sudo_password") or "").strip()
        if sudo_pass:
            return sudo_pass, "sudo"
        compte = str(getattr(self, "_session_account_password", "") or "")
        if not compte and str(self.state.get("auth") or "").strip().lower() != "key":
            # En connexion par cle, `state["password"]` est la phrase de passe
            # de la cle privee : ce n'est pas un mot de passe de compte et il
            # ne doit jamais etre essaye pour sudo.
            compte = str(self.state.get("password") or "")
        if compte.strip():
            return compte, "compte"
        return "", ""

    def _helper_command(self, action, app_name=None, extra_args=None):
        remote_dir = self._resolve_remote_dir()
        sudo_pass, sudo_source = self._mot_de_passe_sudo()
        repo_url = self._effective_repo_url()
        register_host = self._registration_host_for_server()

        cmd_parts = [
            f"cd {shlex.quote(remote_dir)}",
            f"chmod +x ./{modes.SCRIPT_HELPER}",
        ]

        arguments = helper_arguments(
            action, app_name=app_name, extra_args=extra_args
        )
        helper_call = f"./{modes.SCRIPT_HELPER} " + " ".join(
            shlex.quote(argument) for argument in arguments
        )

        env_prefix = "NON_INTERACTIVE=1"
        if sudo_pass:
            env_prefix += f" SUDO_PASSWORD={shlex.quote(sudo_pass)}"
            if sudo_source == "compte":
                env_prefix += " FABSUITE_SUDO_SOURCE=compte"
        env_prefix += f" GIT_REPO_URL={shlex.quote(repo_url)}"
        if register_host:
            env_prefix += f" FABHOME_REGISTER_HOST={shlex.quote(register_host)}"
        helper_call = f"{env_prefix} {helper_call}"

        cmd_parts.append(helper_call)
        return " && ".join(cmd_parts)

    def _effective_repo_url(self):
        repo_url = (self.state.get("repo_url", "").strip() or DEFAULT_MONOREPO_URL)
        if "OWNER_OR_ORG" in repo_url or "<owner>" in repo_url:
            raise RuntimeError("URL monorepo invalide: remplace le placeholder par une vraie URL GitHub")
        self.state["repo_url"] = repo_url
        return repo_url

    def _core_env_prefix(self):
        sudo_pass, sudo_source = self._mot_de_passe_sudo()
        repo_url = self._effective_repo_url()
        register_host = self._registration_host_for_server()
        env_prefix = "NON_INTERACTIVE=1"
        if sudo_pass:
            env_prefix += f" SUDO_PASSWORD={shlex.quote(sudo_pass)}"
            if sudo_source == "compte":
                env_prefix += " FABSUITE_SUDO_SOURCE=compte"
        env_prefix += f" GIT_REPO_URL={shlex.quote(repo_url)}"
        if register_host:
            env_prefix += f" FABHOME_REGISTER_HOST={shlex.quote(register_host)}"
        return env_prefix

    def _registration_host_for_server(self):
        host = ""
        try:
            client = getattr(self, "client", None)
            if client is not None:
                transport = client.get_transport()
                if transport is not None:
                    peer = transport.getpeername()
                    if peer and len(peer) >= 1:
                        host = str(peer[0]).strip()
        except Exception:
            host = ""
        if not host:
            etat = getattr(self, "state", {}) or {}
            host = str(etat.get("host", "") or "").strip()
        return host

    def _is_local_mode(self):
        return self.state.get("run_mode", "ssh").strip().lower() == "local"

    def _is_valid_local_workspace(self, path: Path) -> bool:
        """Checks if a path looks like the FabSuite monorepo root for local compose mode."""
        if not path or not path.is_dir():
            return False
        if not (path / modes.FICHIER_COMPOSE).is_file():
            return False
        required_dirs = tuple(modes.APP_DOSSIERS.values())
        return all((path / d).is_dir() for d in required_dirs)

    def _resolve_local_workspace(self) -> str:
        """Resolve a valid local monorepo path used by docker compose local mode."""
        candidates = []

        env_ws = os.environ.get(LOCAL_WORKSPACE_ENV, "").strip()
        if env_ws:
            candidates.append(Path(env_ws).expanduser())

        try:
            candidates.append(Path.cwd())
        except Exception:
            pass

        script_dir = Path(__file__).resolve().parent
        candidates.append(script_dir)
        candidates.append(script_dir.parent)

        home = Path.home()
        candidates.extend([
            home / modes.DOSSIER_STABLE_NOM,
            home / "Fablab-Suite",
            home / "FabLab-Suite",
        ])

        seen = set()
        for c in candidates:
            key = str(c).lower()
            if key in seen:
                continue
            seen.add(key)
            if self._is_valid_local_workspace(c):
                resolved = str(c.resolve())
                os.environ[LOCAL_WORKSPACE_ENV] = resolved
                return resolved

        raise RuntimeError(
            f"Mode local indisponible: workspace FabSuite introuvable ({modes.FICHIER_COMPOSE} + apps). "
            f"Relance le lanceur depuis un dossier du monorepo ou définis {LOCAL_WORKSPACE_ENV} vers la racine du repo."
        )

    def _ensure_local_docker_ready(self):
        """Validate that Docker daemon is reachable before local operations."""
        try:
            proc = executer_capture(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                timeout=20,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "Docker CLI introuvable. Installe Docker Desktop puis relance la commande locale."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                "Timeout Docker. Vérifie que Docker Desktop est bien démarré puis relance."
            ) from exc

        if proc.returncode != 0:
            details = (proc.stderr or proc.stdout or "").strip()
            msg = "Docker n'est pas prêt pour le mode local."
            if os.name == "nt":
                msg += " Démarre Docker Desktop puis attends que le moteur soit lancé."
            if details:
                msg += f" Détail: {details}"
            raise RuntimeError(msg)

    def _cleanup_local_name_conflicts(self):
        """Remove legacy fixed-name containers that would block local compose up."""
        target_names = list(modes.APP_IDS)
        proc = executer_capture(
            ["docker", "ps", "-a", "--format", "{{.Names}}"],
            capture_output=True,
            timeout=20,
        )

        if proc.returncode != 0:
            details = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(
                f"Impossible de lister les conteneurs Docker locaux. Détail: {details}"
            )

        existing = {line.strip() for line in proc.stdout.splitlines() if line.strip()}
        conflicts = [name for name in target_names if name in existing]
        if not conflicts:
            return

        self._log(f"[WARN] Conflit de noms de conteneurs détecté: {', '.join(conflicts)}")
        self._log("[INFO] Suppression automatique des conteneurs conflictuels avant compose up...")

        rm_proc = executer_capture(
            ["docker", "container", "rm", "-f", *conflicts],
            capture_output=True,
            timeout=30,
        )

        if rm_proc.stdout.strip():
            self._log(rm_proc.stdout.rstrip())
        if rm_proc.stderr.strip():
            self._log(rm_proc.stderr.rstrip())

        if rm_proc.returncode != 0:
            details = (rm_proc.stderr or rm_proc.stdout or "").strip()
            raise RuntimeError(
                f"Impossible de supprimer les conteneurs conflictuels ({', '.join(conflicts)}). Détail: {details}"
            )

        self._log("[OK] Conflits de noms supprimés.")

    def _sync_local_workspace_from_git(self, workspace):
        """Synchronize local workspace from remote before update."""
        workspace_path = Path(workspace)
        if not (workspace_path / ".git").exists():
            raise RuntimeError(
                "Mise a jour locale indisponible: le workspace n'est pas un depot git. "
                "Utilise Installer pour deployer l'etat local actuel."
            )

        self._log("[INFO] MAJ locale: verification des changements locaux...")
        try:
            status_proc = executer_capture(
                ["git", "status", "--porcelain"],
                cwd=str(workspace_path),
                capture_output=True,
                timeout=30,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("Git introuvable. Installe Git puis relance la mise a jour.") from exc

        if status_proc.returncode != 0:
            details = (status_proc.stderr or status_proc.stdout or "").strip()
            raise RuntimeError(f"Impossible de verifier l'etat git local. Detail: {details}")

        if status_proc.stdout.strip():
            raise RuntimeError(
                "Mise a jour locale annulee: modifications locales detectees dans le workspace. "
                "Commit/stash ces changements puis relance, ou utilise Installer pour deployer l'etat local."
            )

        self._log("[INFO] MAJ locale: synchronisation GitHub (git pull --ff-only)...")
        pull_proc = executer_capture(
            ["git", "pull", "--ff-only"],
            cwd=str(workspace_path),
            capture_output=True,
            timeout=120,
        )

        if pull_proc.stdout.strip():
            self._log(pull_proc.stdout.rstrip())
        if pull_proc.stderr.strip():
            self._log(pull_proc.stderr.rstrip())

        if pull_proc.returncode != 0:
            details = (pull_proc.stderr or pull_proc.stdout or "").strip()
            raise RuntimeError(
                f"Mise a jour locale git echouee (git pull --ff-only). Detail: {details}"
            )

        self._log("[OK] MAJ locale: workspace git synchronise.")

    # ─── Deploy_core integration (local) ───

    def _run_operation_local_via_core(self, operation):
        workspace = self._resolve_local_workspace()
        self._log(f"[INFO] Workspace local: {workspace}")
        self._ensure_local_docker_ready()

        if operation == Operation.UPDATE:
            self._sync_local_workspace_from_git(workspace)

        if operation in (Operation.INSTALL, Operation.UPDATE):
            self._cleanup_local_name_conflicts()

        ctx = WorkflowContext(
            mode=DeploymentMode.LOCAL,
            workspace_dir=workspace,
        )
        service = DeploymentService(LocalCommandExecutor(working_dir=workspace))
        result = service.run(operation, ctx)

        for item in result.results:
            self._log(f"[{item.step_id}] {item.label}")
            if item.stdout.strip():
                self._log(item.stdout.rstrip())
            if item.stderr.strip():
                self._log(item.stderr.rstrip())
            self._log(f"Exit code: {item.exit_code}")

        if result.stopped_early and result.results:
            failed = result.results[-1]
            raise RuntimeError(
                f"Workflow local interrompu sur '{failed.label}' (code {failed.exit_code})"
            )
        return result

    def _run_operation_local_compose_logs_app(self, app_name):
        workspace = Path(self._resolve_local_workspace())
        self._log(f"[INFO] Workspace local: {workspace}")
        proc = executer_capture(
            f"docker compose logs --tail=300 {shlex.quote(app_name)}",
            cwd=str(workspace),
            shell=True,
            capture_output=True,
        )
        if proc.stdout.strip():
            self._log(proc.stdout.rstrip())
        if proc.stderr.strip():
            self._log(proc.stderr.rstrip())
        self._log(f"Exit code: {proc.returncode}")
        if proc.returncode != 0:
            raise RuntimeError(f"Logs local echoue pour {app_name} (code {proc.returncode})")

    # ─── Deploy_core integration (SSH) ───

    def _run_operation_via_core(self, operation, raise_on_failure=True, extra_env=""):
        try:
            self._ensure_remote_helper_ready()

            logs_app_brut = (
                self.state.get(
                    "logs_app", modes.APP_JOURNAUX_DEFAUT
                ).strip()
                or modes.APP_JOURNAUX_DEFAUT
            )
            ctx = WorkflowContext(
                mode=DeploymentMode.SSH,
                remote_dir=self._resolve_remote_dir(),
                helper_script=modes.SCRIPT_HELPER,
                logs_app=modes.dossier_app(logs_app_brut) or logs_app_brut,
            )
            prefix = self._core_env_prefix()
            if extra_env:
                prefix = f"{extra_env} {prefix}"
            ctx.extras["env_prefix"] = prefix

            service = DeploymentService(
                GuiRemoteCommandExecutor(
                    self._exec_remote_logged,
                    lambda: self._last_helper_output,
                )
            )
            result = service.run(operation, ctx)
        except ConnexionSSHPerdue as exc:
            # Une coupure ne doit pas devenir « Workflow interrompu » : l'alerte
            # et le tag de journal restent ceux des autres actions SSH.
            libelle = f"l'operation {operation.value}"
            self._alerter_connexion_perdue(libelle, f"de {libelle}")
            raise RuntimeError(f"operation interrompue: {exc}") from exc

        if raise_on_failure and result.stopped_early and result.results:
            failed = result.results[-1]
            raise RuntimeError(
                f"Workflow interrompu sur '{failed.label}' (code {failed.exit_code})"
            )
        return result

    # ─── File upload (local → remote) ───

    def _resolve_local_installer_file(self, filename):
        """Prefer workspace files over interface files when available."""
        candidates = []

        ws = os.environ.get(LOCAL_WORKSPACE_ENV, "").strip()
        if ws:
            candidates.append(Path(ws) / filename)

        try:
            candidates.append(Path.cwd() / filename)
        except Exception:
            pass

        candidates.append(Path(__file__).resolve().parent / filename)

        for p in candidates:
            if p.exists() and p.is_file():
                return p

        return candidates[-1]

    def _open_sftp(self):
        """Ouvre une session SFTP en gardant le type de coupure.

        Un transport tombe fait lever `OSError`/`EOFError`/`SSHException` a
        l'ouverture : on les convertit comme le reste des appels SSH, sinon le
        worker affiche « upload impossible » au lieu de « Connexion perdue ».
        Un delai borne aussi les lectures et ecritures SFTP bloquees.
        """
        try:
            sftp = self.client.open_sftp()
            try:
                canal = sftp.get_channel()
                if canal is not None:
                    canal.settimeout(60)
            except Exception:
                pass
            return sftp
        except _erreurs_transport() as exc:
            raise self._connexion_perdue(exc) from exc

    @staticmethod
    def _close_sftp(sftp):
        """Ferme la session SFTP sans masquer l'erreur d'origine.

        Sur une connexion perdue, `close()` leve a son tour : l'erreur reelle
        (coupure ou upload echoue) doit rester celle qui remonte.
        """
        try:
            sftp.close()
        except Exception:
            pass

    def _installer_local_files(self):
        # Liste explicite du paquet envoye au serveur : le test des modules
        # (test_launcher_cache_modules) et run_fabsuite_ssh.ps1 la lisent
        # comme manifeste ; les noms doivent y rester litteraux.
        return [
            self._resolve_local_installer_file("fabsuite-ubuntu.sh"),
            self._resolve_local_installer_file("fabsuite_modes.py"),
            self._resolve_local_installer_file("fabsuite_fiche.py"),
            self._resolve_local_installer_file("fabsuite_outils.py"),
            self._resolve_local_installer_file("fabsuite_adresses.py"),
            self._resolve_local_installer_file("fabsuite_sortie.py"),
            self._resolve_local_installer_file("suite_backup.py"),
            self._resolve_local_installer_file("suite_entretien.py"),
            self._resolve_local_installer_file("fabsuite_tls.py"),
            self._resolve_local_installer_file("fabsuite_demarrage.py"),
            self._resolve_local_installer_file("fabsuite-ubuntu.env.example"),
            self._resolve_local_installer_file("INSTALL_UBUNTU.md"),
        ]

    def _local_file_manquant_message(self, fichier):
        return (
            f"Fichier local manquant: {fichier}. "
            "L'interface locale est incomplete : relance le raccourci du Bureau "
            "pour recharger l'interface, puis réessaie depuis le GUI."
        )

    @staticmethod
    def _est_erreur_ecriture_sftp(exc):
        """Distingue un refus d'ecriture SFTP d'une coupure de transport."""
        if not isinstance(exc, OSError):
            return False
        if getattr(exc, "errno", None) in (2, 13, 28, 30):
            return True
        texte = str(exc).lower()
        return any(
            marque in texte
            for marque in (
                "permission denied",
                "read-only",
                "no space",
                "disk full",
            )
        )

    @staticmethod
    def _conseil_ecriture_sftp():
        return (
            "Dans le GUI : « Dossiers » → sélectionne le dossier affiché → "
            "« Permissions », ou choisis un « Dossier distant » sous ton HOME."
        )

    def _chmod_helper_executable(self, remote_dir):
        """Rend le helper exécutable et vérifie le droit effectivement posé."""
        helper = f"{remote_dir}/{modes.SCRIPT_HELPER}"
        commande = (
            f"chmod +x {shlex.quote(helper)} && "
            f"test -x {shlex.quote(helper)}"
        )
        try:
            self._exec_remote_simple(commande)
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception as exc:
            raise RuntimeError(
                f"Impossible de rendre {helper} exécutable (chmod +x / droit x) : "
                f"{exc}. {self._conseil_ecriture_sftp()}"
            ) from exc

    def _upload_installer_files(self, remote_dir):
        files = self._installer_local_files()
        for f in files:
            if not f.exists():
                raise RuntimeError(self._local_file_manquant_message(f))

        # Une interface locale peut contenir un helper plus ancien que celui
        # du serveur. Ne jamais le retrograder : le serveur garde sa version
        # recente, les autres fichiers sont envoyes normalement.
        version_locale = self._local_helper_version()
        version_distante = ""
        try:
            etat_serveur = self._remote_helper_state(remote_dir)
            version_distante = etat_serveur.get("helper_version", "")
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception:
            version_distante = ""
        if self._helper_version_obsolete(version_locale, version_distante):
            self._log(
                "Helper serveur plus recent "
                f"({version_distante} > {version_locale}) : "
                "copie locale non envoyee."
            )
            files = [f for f in files if f.name != modes.SCRIPT_HELPER]
            if not files:
                return

        self._exec_remote_simple(f"mkdir -p {shlex.quote(remote_dir)}")

        sftp = self._open_sftp()
        remote_path = remote_dir
        try:
            for f in files:
                remote_path = f"{remote_dir}/{f.name}"
                self._log(f"Upload {f.name} -> {remote_path}")
                sftp.put(str(f), remote_path)
        except _erreurs_transport() as exc:
            if self._est_erreur_ecriture_sftp(exc):
                raise RuntimeError(
                    f"Impossible d'écrire {remote_path}: {exc}. "
                    f"{self._conseil_ecriture_sftp()}"
                ) from exc
            raise self._connexion_perdue(exc) from exc
        finally:
            self._close_sftp(sftp)

        normalize_cmd = "sed -i 's/\\r$//' " + " ".join(
            shlex.quote(f"{remote_dir}/{f.name}") for f in files
        )
        self._exec_remote_simple(normalize_cmd)
        self._chmod_helper_executable(remote_dir)
        for module_name in (
            modes.SCRIPT_BACKUP,
            modes.SCRIPT_ENTRETIEN,
            modes.SCRIPT_TLS,
        ):
            module_path = f"{remote_dir}/{module_name}"
            self._exec_remote_simple(
                f"chmod 0644 {shlex.quote(module_path)} && "
                f"test -r {shlex.quote(module_path)}"
            )

    def _upload_module(self, filename, remote_path, label):
        """Envoie un module Python du depot, normalise et lisible."""
        module = self._resolve_local_installer_file(filename)
        if not module.exists():
            raise RuntimeError(self._local_file_manquant_message(module))

        parent = remote_path.rsplit("/", 1)[0] if "/" in remote_path else "."
        self._exec_remote_simple(f"mkdir -p {shlex.quote(parent)}")
        sftp = self._open_sftp()
        try:
            self._log(f"Sync {label} -> {remote_path}")
            sftp.put(str(module), remote_path)
        except _erreurs_transport() as exc:
            # Une erreur d'ecriture SFTP (droit, disque plein) n'est pas une
            # coupure SSH : garder la session ouverte et nommer le chemin.
            if self._est_erreur_ecriture_sftp(exc):
                raise RuntimeError(
                    f"Impossible d'envoyer {filename} vers {remote_path}: "
                    f"{exc}. {self._conseil_ecriture_sftp()}"
                ) from exc
            raise self._connexion_perdue(exc) from exc
        finally:
            self._close_sftp(sftp)

        self._exec_remote_simple(f"sed -i 's/\\r$//' {shlex.quote(remote_path)}")
        self._exec_remote_simple(
            f"chmod 0644 {shlex.quote(remote_path)} && "
            f"test -r {shlex.quote(remote_path)}"
        )
        self._log(f"{label} source local: {module}")

    def _upload_backup_module(self, remote_dir, remote_path=None):
        """Envoie le module de sauvegarde, au dossier des scripts par defaut."""
        self._upload_module(
            modes.SCRIPT_BACKUP,
            remote_path or f"{remote_dir}/{modes.SCRIPT_BACKUP}",
            "Module de sauvegarde",
        )

    def _upload_admin_module(self, remote_path):
        """Envoie suite_admin.py a l'emplacement exact utilise par le helper."""
        self._upload_module(modes.SCRIPT_ADMIN, remote_path, "Module compte admin")

    def _upload_helper_script_only(self, remote_dir, force_module=False, helper_path=None):
        """Envoie le helper courant, et le module de sauvegarde si demande.

        `force_module=True` sert aux actions recentes : un helper a jour ne
        suffit pas si le `suite_backup.py` distant ignore encore la commande.
        `helper_path` permet d'envoyer le helper du canal installe.
        """
        helper = (
            Path(helper_path)
            if helper_path
            else self._resolve_local_installer_file(modes.SCRIPT_HELPER)
        )
        if not helper.exists():
            raise RuntimeError(self._local_file_manquant_message(helper))

        self._exec_remote_simple(f"mkdir -p {shlex.quote(remote_dir)}")
        remote_path = remote_dir + "/" + modes.SCRIPT_HELPER
        sftp = self._open_sftp()
        try:
            self._log(f"Sync helper -> {remote_path}")
            sftp.put(str(helper), remote_path)
        except _erreurs_transport() as exc:
            if self._est_erreur_ecriture_sftp(exc):
                raise RuntimeError(
                    f"Impossible d'écrire {remote_path}: {exc}. "
                    f"{self._conseil_ecriture_sftp()}"
                ) from exc
            raise self._connexion_perdue(exc) from exc
        finally:
            self._close_sftp(sftp)

        self._exec_remote_simple(f"sed -i 's/\\r$//' {shlex.quote(remote_path)}")
        self._chmod_helper_executable(remote_dir)
        if force_module:
            etat = self._remote_helper_state(remote_dir)
            self._upload_backup_module(remote_dir, etat.get("module_path") or None)
        else:
            self._ensure_remote_backup_module(remote_dir)
        self._log(f"Helper source local: {helper}")

    def _enforce_remote_apps_list(self, remote_dir):
        """Force APPS to include FabInventory in remote env file for backward compatibility."""
        env_path = remote_dir + "/" + modes.FICHIER_ENV
        apps_liste = " ".join(app["dossier"] for app in modes.APPS)
        dernier_app = modes.APP_DOSSIERS[modes.APP_IDS[-1]]
        cmd = f"""
if [ -f {shlex.quote(env_path)} ]; then
  if grep -q '^APPS=' {shlex.quote(env_path)}; then
    if grep -q '^APPS=.*{dernier_app}' {shlex.quote(env_path)}; then
      echo '__APPS_OK__'
    else
      sed -i 's#^APPS=.*#APPS="{apps_liste}"#' {shlex.quote(env_path)}
      echo '__APPS_PATCHED__'
    fi
  else
    printf '\nAPPS="{apps_liste}"\n' >> {shlex.quote(env_path)}
    echo '__APPS_ADDED__'
  fi
else
  echo '__APPS_ENV_MISSING__'
fi
"""
        out = self._exec_remote_simple(cmd).strip()
        if "__APPS_PATCHED__" in out:
            self._log(
                f"Compat: APPS distant corrigé pour inclure {dernier_app}"
            )
        elif "__APPS_ADDED__" in out:
            self._log(
                f"Compat: APPS ajouté dans l'env distant avec {dernier_app}"
            )
        elif "__APPS_ENV_MISSING__" in out:
            self._log("Compat: env distant absent (normal avant première install)")

    @staticmethod
    def _parse_remote_helper_state(sortie):
        """Lit l'etat structure renvoye par le diagnostic distant."""
        debut = "__FABSUITE_HELPER_STATE_BEGIN__"
        fin = "__FABSUITE_HELPER_STATE_END__"
        champs = {}
        dans_etat = False
        for ligne in (sortie or "").splitlines():
            texte = ligne.strip()
            if texte == debut:
                dans_etat = True
                continue
            if texte == fin:
                break
            if dans_etat and "=" in texte:
                cle, _, valeur = texte.partition("=")
                champs[cle.strip()] = valeur

        for cle in (
            "helper_exists",
            "helper_exec",
            "module_install_exists",
            "module_install_readable",
            "module_script_exists",
            "module_script_readable",
            "module_readable",
            "remote_writable",
        ):
            if cle in champs:
                champs[cle] = champs[cle] == "1"
        return champs

    def _remote_helper_state(self, remote_dir):
        """Etat reel du helper : existence, droit x, module et dossier.

        Le helper accepte `suite_backup.py` dans `INSTALL_DIR` (lu depuis
        `fabsuite-ubuntu.env`) ou dans `SCRIPT_DIR`. Le diagnostic applique
        exactement la meme regle que `resolve_suite_backup_module`, sinon le
        GUI refuse un backup que le timer sait deja faire.
        """
        helper = f"{remote_dir}/{modes.SCRIPT_HELPER}"
        module_script = f"{remote_dir}/{modes.SCRIPT_BACKUP}"
        env_file = f"{remote_dir}/{modes.FICHIER_ENV}"
        commande = f"""set +e
HELPER={shlex.quote(helper)}
SCRIPTS_DIR={shlex.quote(remote_dir)}
MODULE_SCRIPT={shlex.quote(module_script)}
ENV_FILE={shlex.quote(env_file)}
INSTALL_DIR="$HOME/{modes.DOSSIER_STABLE_NOM}"
if [ -f "$ENV_FILE" ]; then
  . <(sed 's/\\r$//' "$ENV_FILE") >/dev/null 2>&1 || true
fi
INSTALL_DIR="${{INSTALL_DIR:-$HOME/{modes.DOSSIER_STABLE_NOM}}}"
MODULE_INSTALL="$INSTALL_DIR/{modes.SCRIPT_BACKUP}"

helper_exists=0
helper_exec=0
if [ -f "$HELPER" ]; then helper_exists=1; fi
if [ -x "$HELPER" ]; then helper_exec=1; fi

module_install_exists=0
module_install_readable=0
if [ -f "$MODULE_INSTALL" ]; then module_install_exists=1; fi
if [ -r "$MODULE_INSTALL" ]; then module_install_readable=1; fi

module_script_exists=0
module_script_readable=0
if [ -f "$MODULE_SCRIPT" ]; then module_script_exists=1; fi
if [ -r "$MODULE_SCRIPT" ]; then module_script_readable=1; fi

module_path=""
if [ "$module_install_exists" = "1" ]; then
  module_path="$MODULE_INSTALL"
elif [ "$module_script_exists" = "1" ]; then
  module_path="$MODULE_SCRIPT"
fi
module_readable=0
if [ -n "$module_path" ] && [ -r "$module_path" ]; then module_readable=1; fi

remote_writable=0
if [ -w "$SCRIPTS_DIR" ]; then remote_writable=1; fi

helper_mode=$(stat -c '%a' "$HELPER" 2>/dev/null || true)
helper_version=$(grep -m1 '^HELPER_VERSION=' "$HELPER" 2>/dev/null | cut -d'"' -f2)
module_mode="?"
if [ -n "$module_path" ]; then
  module_mode=$(stat -c '%a' "$module_path" 2>/dev/null || true)
fi

printf '%s\n' '__FABSUITE_HELPER_STATE_BEGIN__'
printf 'helper_path=%s\n' "$HELPER"
printf 'helper_exists=%s\n' "$helper_exists"
printf 'helper_exec=%s\n' "$helper_exec"
printf 'helper_mode=%s\n' "${{helper_mode:-?}}"
printf 'helper_version=%s\n' "${{helper_version:-}}"
printf 'install_dir=%s\n' "$INSTALL_DIR"
printf 'module_install=%s\n' "$MODULE_INSTALL"
printf 'module_install_exists=%s\n' "$module_install_exists"
printf 'module_install_readable=%s\n' "$module_install_readable"
printf 'module_script=%s\n' "$MODULE_SCRIPT"
printf 'module_script_exists=%s\n' "$module_script_exists"
printf 'module_script_readable=%s\n' "$module_script_readable"
printf 'module_path=%s\n' "$module_path"
printf 'module_readable=%s\n' "$module_readable"
printf 'module_mode=%s\n' "${{module_mode:-?}}"
printf 'remote_dir=%s\n' "$SCRIPTS_DIR"
printf 'remote_writable=%s\n' "$remote_writable"
printf '%s\n' '__FABSUITE_HELPER_STATE_END__'
"""
        try:
            sortie = self._exec_remote_simple(commande)
        except (ConnexionSSHPerdue, NonConnecte):
            # Une coupure ou une session absente doit garder son type : le
            # worker affiche l'alerte dediee au lieu d'un « Helper
            # indisponible ».
            raise
        except Exception as exc:
            raise RuntimeError(
                f"Helper indisponible: impossible de vérifier {helper} et "
                f"suite_backup.py ({exc}). Vérifie la connexion SSH, puis "
                "réessaie depuis le GUI."
            ) from exc

        etat = self._parse_remote_helper_state(sortie)
        if "helper_exists" not in etat:
            raise RuntimeError(
                "Helper indisponible: le serveur n'a pas renvoyé un état "
                f"lisible pour {helper} et suite_backup.py. Réessaie ; si le "
                "message persiste, clique sur « ↑ Upload fichiers »."
            )
        return etat

    @staticmethod
    def _helper_state_ready(etat):
        return bool(
            etat.get("helper_exists")
            and etat.get("helper_exec")
            and etat.get("module_path")
            and etat.get("module_readable")
        )

    def _helper_unavailable_message(self, etat, remote_dir):
        """Cause exacte (fichier, dossier, droit) et action faisable au GUI."""
        helper = etat.get("helper_path") or f"{remote_dir}/{modes.SCRIPT_HELPER}"
        install_dir = (
            etat.get("install_dir") or f"$HOME/{modes.DOSSIER_STABLE_NOM}"
        )
        module_install = (
            etat.get("module_install")
            or f"{install_dir}/{modes.SCRIPT_BACKUP}"
        )
        module_script = (
            etat.get("module_script") or f"{remote_dir}/{modes.SCRIPT_BACKUP}"
        )
        module_path = etat.get("module_path") or ""
        problemes = []

        if not etat.get("helper_exists"):
            problemes.append(f"- {helper} : absent.")
        elif not etat.get("helper_exec"):
            problemes.append(
                f"- {helper} : présent mais non exécutable "
                f"(droit x manquant, mode {etat.get('helper_mode') or '?'})."
            )

        if not module_path:
            problemes.append(
                f"- suite_backup.py : absent de {module_install} et de "
                f"{module_script}."
            )
        elif not etat.get("module_readable"):
            problemes.append(
                f"- {module_path} : présent mais illisible "
                f"(droit r manquant, mode {etat.get('module_mode') or '?'})."
            )

        if not etat.get("remote_writable"):
            problemes.append(
                f"- {remote_dir} : dossier non inscriptible "
                "(droit w manquant pour ton compte SSH)."
            )

        actions = [
            "Action depuis le GUI : clique sur « ↑ Upload fichiers » ; le GUI "
            "renvoie fabsuite-ubuntu.sh et suite_backup.py, applique chmod +x, "
            "puis refait le contrôle avant de dire que c'est prêt."
        ]
        if not etat.get("remote_writable"):
            actions.append(
                "Le dossier affiché n'est pas inscriptible : dans « Dossiers », "
                "sélectionne-le puis clique sur « Permissions » (mot de passe "
                "sudo si demandé). Pour le dossier des scripts, tu peux aussi "
                "choisir un « Dossier distant » sous ton HOME."
            )
        if module_path and not etat.get("module_readable"):
            actions.append(
                "Le module existe mais n'est pas lisible : le GUI tente de le "
                "réécrire à son emplacement. Si le message revient, dans "
                "« Dossiers », sélectionne le dossier du module puis clique sur "
                "« Permissions » ; ensuite « Mettre à jour » peut réinstaller "
                "le monorepo."
            )

        return (
            "Helper indisponible sur le serveur — cause exacte :\n"
            + "\n".join(problemes)
            + "\n\n"
            + "\n".join(actions)
        )

    def _ensure_remote_sortie_module(self, remote_dir):
        """Envoie fabsuite_sortie.py, utilise par le controle et les outils."""
        module = f"{str(remote_dir).rstrip('/')}/fabsuite_sortie.py"
        try:
            code, sortie = self._exec_remote_capture(
                f"test -r {shlex.quote(module)} && "
                f"grep -q -- {shlex.quote(SORTIE_API_MARKER)} "
                f"{shlex.quote(module)} && echo ok",
                timeout_sec=15,
                log_output=False,
            )
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception:
            code, sortie = 1, ""
        if code == 0 and "ok" in (sortie or ""):
            return module
        self._upload_module("fabsuite_sortie.py", module, "Lecture des sorties")
        return module

    def _ensure_remote_demarrage_module(self, remote_dir):
        """Envoie fabsuite_demarrage.py s'il manque ou s'il est plus ancien."""
        module = f"{str(remote_dir).rstrip('/')}/{modes.SCRIPT_DEMARRAGE}"
        try:
            code, sortie = self._exec_remote_capture(
                f"test -r {shlex.quote(module)} && "
                f"grep -q -- {shlex.quote(DEMARRAGE_API_MARKER)} "
                f"{shlex.quote(module)} && echo ok",
                timeout_sec=15,
                log_output=False,
            )
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception:
            code, sortie = 1, ""
        if code == 0 and "ok" in (sortie or ""):
            return module
        self._log(
            "Module de contrôle de démarrage absent ou plus ancien : "
            "mise à jour automatique..."
        )
        self._ensure_remote_sortie_module(remote_dir)
        self._upload_module(
            modes.SCRIPT_DEMARRAGE, module, "Contrôle de démarrage"
        )
        return module

    def _ensure_remote_empreintes_module(self, remote_dir, dossier):
        """Localise (ou envoie) le module des empreintes de bases."""
        candidats = [
            f"{str(dossier).rstrip('/')}/scripts/empreintes_bases.py",
            f"{str(remote_dir).rstrip('/')}/scripts/empreintes_bases.py",
            f"{str(remote_dir).rstrip('/')}/empreintes_bases.py",
        ]
        for candidat in candidats:
            code, sortie = self._exec_remote_capture(
                f"test -r {shlex.quote(candidat)} && echo ok",
                timeout_sec=15,
                log_output=False,
            )
            if code == 0 and "ok" in (sortie or ""):
                return candidat
        cible = f"{str(remote_dir).rstrip('/')}/empreintes_bases.py"
        self._log("Module des empreintes absent : mise à jour automatique...")
        self._upload_module(
            "scripts/empreintes_bases.py", cible, "Empreintes des bases"
        )
        return cible

    def _ensure_remote_fiche_module(self, remote_dir):
        """Envoie fabsuite_fiche.py s'il manque ou s'il est plus ancien."""
        module = f"{str(remote_dir).rstrip('/')}/{modes.SCRIPT_FICHE}"
        try:
            code, sortie = self._exec_remote_capture(
                f"test -r {shlex.quote(module)} && "
                f"grep -q -- {shlex.quote(FICHE_API_MARKER)} "
                f"{shlex.quote(module)} && echo ok",
                timeout_sec=15,
                log_output=False,
            )
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception:
            code, sortie = 1, ""
        if code == 0 and "ok" in (sortie or ""):
            return module
        self._log(
            "Module fiche d'état absent ou plus ancien : "
            "mise à jour automatique..."
        )
        self._upload_module(modes.SCRIPT_FICHE, module, "Fiche d'état")
        return module

    def _ensure_remote_outils_module(self, remote_dir):
        """Envoie fabsuite_outils.py s'il manque ou s'il est plus ancien."""
        module = f"{str(remote_dir).rstrip('/')}/{modes.SCRIPT_OUTILS}"
        try:
            code, sortie = self._exec_remote_capture(
                f"test -r {shlex.quote(module)} && "
                f"grep -q -- {shlex.quote(OUTILS_API_MARKER)} "
                f"{shlex.quote(module)} && echo ok",
                timeout_sec=15,
                log_output=False,
            )
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception:
            code, sortie = 1, ""
        if code == 0 and "ok" in (sortie or ""):
            return module
        self._log(
            "Module des outils absent ou plus ancien : "
            "mise à jour automatique..."
        )
        self._ensure_remote_sortie_module(remote_dir)
        self._upload_module(modes.SCRIPT_OUTILS, module, "Outils de diagnostic")
        return module

    def _ensure_remote_backup_module(self, remote_dir):
        """Envoie suite_backup.py s'il manque, ou repare une copie illisible."""
        etat = self._remote_helper_state(remote_dir)
        module_path = etat.get("module_path") or ""
        if module_path and etat.get("module_readable"):
            return module_path
        if module_path:
            # Le helper prefere INSTALL_DIR : reecrire cette copie est le seul
            # moyen de debloquer le backup sans demander une commande shell.
            self._upload_backup_module(remote_dir, module_path)
            return module_path
        self._upload_backup_module(remote_dir)
        return f"{remote_dir}/{modes.SCRIPT_BACKUP}"

    def _ensure_remote_admin_module(self, remote_dir):
        """Remplace le suite_admin.py du serveur s'il ne connait pas --data-dirs.

        Le helper prefere `${INSTALL_DIR}/suite_admin.py` et retombe sur
        `${SCRIPT_DIR}/suite_admin.py`. Une copie INSTALL_DIR laissee par un
        ancien `update` refuse `--data-dirs` : argparse sort alors en 2 sans
        ligne ERREUR. Retourne `(note, version_helper)`.
        """
        etat = self._remote_helper_state(remote_dir)
        version_helper = str(etat.get("helper_version") or "")
        install_dir = str(etat.get("install_dir") or "")
        module_install = str(etat.get("module_install") or "")
        if "/" in module_install:
            install_admin = (
                module_install.rsplit("/", 1)[0] + "/" + modes.SCRIPT_ADMIN
            )
        else:
            install_admin = f"{install_dir}/{modes.SCRIPT_ADMIN}"
        script_admin = f"{remote_dir}/{modes.SCRIPT_ADMIN}"

        sonde = f"""set +e
A={shlex.quote(install_admin)}
B={shlex.quote(script_admin)}
chemin=""
if [ -f "$A" ]; then chemin="$A"; elif [ -f "$B" ]; then chemin="$B"; fi
printf 'chemin=%s\\n' "$chemin"
if [ -n "$chemin" ] && grep -q -- '--data-dirs' "$chemin" 2>/dev/null && grep -q '{SUITE_ADMIN_API_MARKER}' "$chemin" 2>/dev/null; then
  echo admin_ok=1
else
  echo admin_ok=0
fi
"""
        _code, sortie = self._exec_remote_capture(
            sonde, timeout_sec=30, log_output=False
        )
        chemin = ""
        admin_ok = False
        for ligne in (sortie or "").splitlines():
            if ligne.startswith("chemin="):
                chemin = ligne[len("chemin="):].strip()
            elif ligne.strip() == "admin_ok=1":
                admin_ok = True
        if admin_ok:
            return "", version_helper

        # Meme choix que le helper : la copie INSTALL_DIR si elle existe,
        # sinon celle du dossier des scripts (que le helper utilisera).
        cible = chemin or script_admin
        try:
            self._upload_admin_module(cible)
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            return (
                f"suite_admin.py du serveur n'a pas pu être mis à jour "
                f"({cible}) : {exc}",
                version_helper,
            )
        self._log(
            "suite_admin.py du serveur absent ou plus ancien : "
            f"version à jour envoyée vers {cible} avant l'appel."
        )
        return (
            "Le centre de contrôle a mis à jour suite_admin.py du serveur "
            f"({cible}) avant l'appel.",
            version_helper,
        )

    def _ensure_beta_admin_module(self, remote_dir):
        """Envoie suite_admin.py au dossier du helper pour le canal beta.

        Le helper beta prefere la copie du dossier des scripts si elle porte
        la version compte de secours. Retourne `(note, chemin_distant)`.
        """
        script_admin = f"{remote_dir}/{modes.SCRIPT_ADMIN}"
        sonde = f"""set +e
B={shlex.quote(script_admin)}
if [ -f "$B" ] && grep -q '{SUITE_ADMIN_API_MARKER}' "$B" 2>/dev/null; then
  echo admin_ok=1
else
  echo admin_ok=0
fi
"""
        _code, sortie = self._exec_remote_capture(
            sonde, timeout_sec=30, log_output=False
        )
        if any(
            ligne.strip() == "admin_ok=1"
            for ligne in (sortie or "").splitlines()
        ):
            return "", script_admin
        try:
            self._upload_admin_module(script_admin)
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            return (
                "suite_admin.py beta n'a pas pu être mis à jour "
                f"({script_admin}) : {exc}",
                script_admin,
            )
        self._log(
            "suite_admin.py beta absent ou plus ancien : "
            f"version à jour envoyée vers {script_admin} avant l'appel."
        )
        return (
            "Le centre de contrôle a mis à jour suite_admin.py beta "
            f"({script_admin}) avant l'appel.",
            script_admin,
        )

    @staticmethod
    def _version_helper_fichier(chemin):
        """Version lue dans un fichier `fabsuite-ubuntu.sh`, ou vide."""
        if not chemin:
            return ""
        try:
            texte = Path(chemin).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        trouve = re.search(r'^HELPER_VERSION="([^"]+)"', texte, re.MULTILINE)
        return trouve.group(1) if trouve else ""

    @staticmethod
    def _interface_courante_dossier():
        """Dossier de l'interface en cours d'execution (temporaire ou secours)."""
        return Path(__file__).resolve().parent

    def _local_helper_version(self):
        """Version du helper livre avec cette version du GUI."""
        try:
            chemin_courant = self._interface_courante_dossier() / modes.SCRIPT_HELPER
            version_courante = self._version_helper_fichier(chemin_courant)
            if version_courante:
                return version_courante
        except Exception:
            pass
        try:
            chemin = self._resolve_local_installer_file(modes.SCRIPT_HELPER)
        except Exception:
            return ""
        return self._version_helper_fichier(chemin)

    def _helper_attendu_pour_canal(self, canal):
        """Version du helper du canal installe et fichier local a envoyer.

        1. Helper livre avec l'interface courante : telechargee a chaque
           lancement depuis le canal, ou secours hors ligne du meme canal.
        2. Copie du depot du canal sur le serveur (`fablab-suite-beta` ou
           `fablab-suite`) : c'est le helper livre avec l'installation.
        3. Repli : helper livre avec le GUI courant.
        """
        try:
            chemin_courant = self._interface_courante_dossier() / modes.SCRIPT_HELPER
            version_courante = self._version_helper_fichier(chemin_courant)
            if version_courante:
                return version_courante, chemin_courant
        except Exception:
            pass
        try:
            chemin_courant = self._resolve_local_installer_file(modes.SCRIPT_HELPER)
            version_courante = self._version_helper_fichier(chemin_courant)
            if version_courante:
                return version_courante, chemin_courant
        except Exception:
            pass
        try:
            if not self._is_local_mode():
                self._require_connection()
                racine = str(getattr(self, "remote_home", "") or "").rstrip("/")
                if not racine:
                    racine = self._exec_remote_simple("echo $HOME").strip().rstrip("/")
                if racine:
                    dossier = (
                        f"{racine}/{modes.DOSSIER_BETA_NOM}"
                        if canal == "beta"
                        else f"{racine}/{modes.DOSSIER_STABLE_NOM}"
                    )
                    etat_canal = self._remote_helper_state(dossier)
                    version_canal = str(etat_canal.get("helper_version") or "")
                    if version_canal:
                        return version_canal, None
        except Exception:
            pass
        try:
            chemin_local = self._resolve_local_installer_file(modes.SCRIPT_HELPER)
        except Exception:
            return "", ""
        return self._version_helper_fichier(chemin_local), chemin_local

    @staticmethod
    def _helper_version_obsolete(distante, locale):
        """Le helper du serveur est-il plus ancien que celui livre ?

        Les versions sont datees (`AAAA-MM-JJ-...-vNN`) : on compare d'abord la
        date, puis le suffixe `vNN`. Une version plus recente n'est jamais
        remplacee, pour ne pas retrograder un serveur deja a jour.
        """
        distante = str(distante or "").strip()
        locale = str(locale or "").strip()
        if not distante:
            return bool(locale)
        if not locale or distante == locale:
            return False
        if distante[:10] != locale[:10]:
            return distante[:10] < locale[:10]
        suffixe = re.compile(r"-v(\d+)$")
        numero_distant = suffixe.search(distante)
        numero_local = suffixe.search(locale)
        if numero_distant and numero_local:
            return int(numero_distant.group(1)) < int(numero_local.group(1))
        return True

    def _ensure_remote_helper_ready(self):
        remote_dir = self._resolve_remote_dir()

        etat = self._remote_helper_state(remote_dir)
        if self._helper_state_ready(etat):
            # Ne pas reecrire un helper sain : un dossier distant en lecture
            # seule ne doit pas bloquer une sauvegarde qui n'a rien a reparer.
            # Exception : un helper plus ancien que celui du GUI doit etre
            # remplace, sinon un correctif comme la copie hors-site non
            # bloquante n'arriverait jamais sur le serveur.
            version_locale = self._local_helper_version()
            version_distante = etat.get("helper_version", "")
            if self._helper_version_obsolete(version_distante, version_locale):
                if etat.get("remote_writable"):
                    self._log(
                        "Helper serveur plus ancien "
                        f"({version_distante or 'version inconnue'} < "
                        f"{version_locale}) : mise a jour automatique..."
                    )
                    # Le module de sauvegarde doit partir avec le helper :
                    # un correctif de suite_backup.py (lecture conteneur)
                    # n'atteindrait jamais un serveur dont le module existe
                    # deja et reste lisible.
                    self._upload_helper_script_only(remote_dir, force_module=True)
                    self._log("Helper serveur mis a jour.")
                else:
                    self._log(
                        "ATTENTION: helper serveur plus ancien "
                        f"({version_distante or 'version inconnue'} < "
                        f"{version_locale}) et dossier non inscriptible : "
                        "utilise « ↑ Upload fichiers »."
                    )
        elif not etat.get("helper_exists"):
            self._log("Helper absent sur le serveur: upload automatique en cours...")
            self._upload_installer_files(remote_dir)
            self._log("Upload automatique termine")
        elif not etat.get("helper_exec"):
            self._log("Helper présent mais non exécutable: chmod +x...")
            try:
                self._chmod_helper_executable(remote_dir)
            except RuntimeError as exc:
                if not etat.get("remote_writable"):
                    raise RuntimeError(
                        self._helper_unavailable_message(etat, remote_dir)
                    ) from exc
                # chmod a echoue mais le dossier est inscriptible : remplacer
                # le fichier reste une reparation possible depuis le GUI.
                self._upload_helper_script_only(remote_dir)
            else:
                if not (
                    etat.get("module_path") and etat.get("module_readable")
                ):
                    self._ensure_remote_backup_module(remote_dir)
        else:
            self._ensure_remote_backup_module(remote_dir)

        # Guard rail: keep remote env APPS list aligned even if remote helper is older.
        # Un env en lecture seule ne doit pas bloquer une sauvegarde deja
        # reparée : l'absence d'APPS est une compatibilite, pas un preflight.
        try:
            self._enforce_remote_apps_list(remote_dir)
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception as exc:
            self._log(f"Compat APPS ignoree (env non modifiable): {exc}")

        try:
            self._ensure_remote_demarrage_module(remote_dir)
            self._ensure_remote_fiche_module(remote_dir)
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception as exc:
            self._log(f"Contrôle de démarrage non envoyé : {exc}")

        etat = self._remote_helper_state(remote_dir)
        if not self._helper_state_ready(etat):
            raise RuntimeError(self._helper_unavailable_message(etat, remote_dir))
        return remote_dir

    def _require_helper_files(self, remote_dir):
        """Verifie le helper executable et le module, aux emplacements reels.

        `_ensure_remote_helper_ready` repare avant d'arriver ici. Ce controle
        reste un garde-fou : il refuse avec le chemin et le droit exacts, jamais
        un message qui renvoie vers un bouton deja sans effet.
        """
        etat = self._remote_helper_state(remote_dir)
        if not self._helper_state_ready(etat):
            raise RuntimeError(self._helper_unavailable_message(etat, remote_dir))

    def _run_helper_action_capture(
        self, action, app_name=None, extra_args=None, timeout_sec=None
    ):
        """Execute une action du helper et retourne `(code, sortie)`.

        La sortie permet de reprendre la ligne `[backup] ECHEC:` ou
        `[restore] ERROR:` dans l'alerte : le code seul ne distingue pas une
        destination non inscriptible d'un disque plein.
        """
        remote_dir = self._ensure_remote_helper_ready()
        if action in ("backup", "restore", "cleanup-safe"):
            self._require_helper_files(remote_dir)
        if timeout_sec is None:
            timeout_sec = HELPER_TIMEOUTS.get(action, HELPER_TIMEOUT_DEFAUT)
        # Les commandes de lecture d'etat ne doivent pas recopier leur sortie
        # brute dans le journal a chaque rafraichissement (timers, entretien,
        # HTTPS local) : seules les actions journalisent leur sortie.
        log_output = action not in ("maintenance-timer-status", "https-local-status")
        return self._exec_remote_capture(
            self._helper_command(action, app_name=app_name, extra_args=extra_args),
            timeout_sec=timeout_sec,
            log_output=log_output,
        )

    def _run_helper_action(
        self, action, app_name=None, allow_failure=False, extra_args=None
    ):
        code, _ = self._run_helper_action_capture(
            action, app_name=app_name, extra_args=extra_args
        )
        if code != 0 and not allow_failure:
            raise RuntimeError("Remote command failed")
        return code

    @staticmethod
    def _helper_error_detail(sortie, marqueur):
        """Premiere ligne du helper qui explique un echec (prefixe compris)."""
        for ligne in (sortie or "").splitlines():
            texte = ligne.strip()
            if texte.startswith(marqueur):
                return texte
        return ""

    def _exec_helper_action_capture(self, action, timeout_sec=180):
        """Alias de `_run_helper_action_capture` pour les actions de timer."""
        return self._run_helper_action_capture(action, timeout_sec=timeout_sec)

    @staticmethod
    def _reponse_helper_ancien(sortie):
        """Vrai si la sortie trahit un helper ou un module plus ancien."""
        texte = (sortie or "").lower()
        return any(
            signature.lower() in texte for signature in SIGNATURES_HELPER_ANCIEN
        )

    @staticmethod
    def _lignes_techniques(sortie, prefixes=("[quarantine]", "[verify]")):
        """Lignes brutes utiles au journal, jamais a une boite de dialogue."""
        lignes = []
        for ligne in (sortie or "").splitlines():
            texte = ligne.strip()
            if texte.startswith(prefixes):
                lignes.append(texte)
        return lignes[:6]

    @staticmethod
    def _cause_lisible(sortie, prefixes=("[verify]", "[quarantine]", "[cleanup-safe]")):
        """Cause courte et deja redigee, sans `ERROR:` ni signature technique.

        L'operateur a besoin du motif (« argument invalide », « snapshot
        invalide ») mais jamais d'un prefixe de shell ni du message d'un
        helper trop ancien : ces lignes-la restent dans le journal.
        """
        for ligne in (sortie or "").splitlines():
            texte = ligne.strip()
            if "ERROR" not in texte and "ECHEC" not in texte:
                continue
            if prefixes and not texte.startswith(prefixes):
                continue
            for prefixe in prefixes:
                if texte.startswith(prefixe):
                    texte = texte[len(prefixe):].strip()
                    break
            for entete in ("ERROR:", "ECHEC:", "ERROR inattendue:", "ECHEC"):
                if texte.startswith(entete):
                    texte = texte[len(entete):].strip(" :-\t")
            if not texte:
                continue
            if any(
                signature.lower() in texte.lower()
                for signature in SIGNATURES_HELPER_ANCIEN
            ):
                continue
            return texte[:300]
        return ""

    @staticmethod
    def _message_echec_action(consequence):
        """Message d'echec commun, en francais et sans ligne de shell."""
        return (
            "L'action n'a pas pu aboutir depuis le serveur.\n\n"
            "Vérifie la connexion SSH puis relance ; si le message revient, "
            "clique sur « ↑ Upload fichiers ».\n\n" + consequence
        )

    @staticmethod
    def _argument_refuse(sortie):
        """Argument cite par `ERROR: unknown argument '...'`, sinon vide."""
        correspondance = re.search(
            r"unknown argument ['\"]([^'\"]+)['\"]", sortie or "", re.IGNORECASE
        )
        return correspondance.group(1) if correspondance else ""

    def _exec_action_recente(self, action, extra_args=None, timeout_sec=None):
        """Execute une action recente en mettant le helper distant a jour.

        Un serveur qui garde une copie ancienne de `fabsuite-ubuntu.sh`
        repond « ERROR: unknown argument ». Le GUI pousse alors ses fichiers
        (helper + suite_backup.py) et relance **une seule fois** : aucun
        second clic n'est demande a l'operateur. Si la copie distante reste
        ancienne, `HelperTropAncien` porte le message francais a afficher.
        """
        remote_dir = self._ensure_remote_helper_ready()
        if timeout_sec is None:
            timeout_sec = HELPER_TIMEOUTS.get(action, HELPER_TIMEOUT_DEFAUT)
        code, sortie = self._exec_remote_capture(
            self._helper_command(action, extra_args=extra_args),
            timeout_sec=timeout_sec,
        )
        if not self._reponse_helper_ancien(sortie):
            return code, sortie
        argument_refuse = self._argument_refuse(sortie)

        self._log(
            f"Le serveur ne connait pas encore l'action '{action}' "
            "(helper ancien) : mise a jour automatique puis relance unique..."
        )
        for ligne in self._lignes_techniques(sortie) or [sortie.strip()[:300]]:
            if ligne:
                self._log(f"[helper-ancien] {ligne}")
        # Serialise : un seul upload a la fois, meme si deux actions recentes
        # (ou un double clic) arrivent ensemble.
        with self._helper_repair_lock:
            try:
                self._upload_helper_script_only(remote_dir, force_module=True)
            except (ConnexionSSHPerdue, NonConnecte):
                raise
            except Exception as exc:
                self._log(f"Upload automatique impossible: {exc}")
                if argument_refuse:
                    raise ArgumentHelperRefuse(action, argument_refuse) from exc
                raise HelperTropAncien(action) from exc

            code, sortie = self._exec_remote_capture(
                self._helper_command(action, extra_args=extra_args),
                timeout_sec=timeout_sec,
            )
            if self._reponse_helper_ancien(sortie):
                for ligne in (
                    self._lignes_techniques(sortie) or [sortie.strip()[:300]]
                ):
                    if ligne:
                        self._log(f"[helper-ancien] {ligne}")
                argument = self._argument_refuse(sortie)
                if argument:
                    raise ArgumentHelperRefuse(action, argument)
                raise HelperTropAncien(action)
        self._log("Helper distant mis a jour : action relancee.")
        return code, sortie

    # ─── Path safety ───

    def _ensure_safe_remote_path(self, path):
        p = (path or "").strip()
        if not p or p in ("/", ".", ".."):
            raise RuntimeError("Chemin invalide")
        if not p.startswith("/"):
            raise RuntimeError("Chemin non absolu refuse")
        if not self.remote_home:
            raise RuntimeError("Dossier HOME distant inconnu, reconnecte-toi")

        home = self.remote_home.rstrip("/")
        if p == home:
            raise RuntimeError("Suppression du HOME refusee")
        if not p.startswith(home + "/"):
            raise RuntimeError("Pour securite, seules les suppressions sous HOME sont autorisees")
        return p

    # ─── Action entry points ───

    def action_upload_files(self):
        if self._is_local_mode():
            self._show_ssh_only_info("↑ Upload fichiers")
            return
        self._run_async("Upload installer files", self._action_upload_files_worker)

    def _action_upload_files_worker(self):
        self._require_connection()
        remote_dir = self._resolve_remote_dir()
        self._upload_installer_files(remote_dir)
        etat = self._remote_helper_state(remote_dir)
        if not self._helper_state_ready(etat):
            raise RuntimeError(self._helper_unavailable_message(etat, remote_dir))
        self._log("Upload complete")

    def action_scan_dirs(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Scanner les dossiers")
            return
        self._run_async("Scan dossiers serveur", self._scan_dirs_worker)

    def _scan_dirs_worker(self):
        self._require_connection()
        root = self.state.get("dir_root", "~").strip() or "~"

        try:
            depth = int((self.state.get("dir_depth", "3").strip() or "3"))
        except ValueError as exc:
            raise RuntimeError("Profondeur invalide (entier attendu)") from exc
        depth = max(1, min(depth, 8))

        cmd = f"""
ROOT={shlex.quote(root)}
if [ "$ROOT" = "~" ]; then ROOT="$HOME"; fi
if [ ! -d "$ROOT" ]; then
  echo "__ERR__|Racine introuvable: $ROOT"
  exit 2
fi

tmp_file=$(mktemp)
find "$ROOT" -maxdepth {depth} -type d \
    \\( -iname 'fabhome' -o -iname 'fabtrack' -o -iname 'pretgo' -o -iname 'fabboard' -o -iname 'fabinventory' -o -iname 'fabsuite*' -o -iname 'fablab*' \\) -print >> "$tmp_file" 2>/dev/null || true

while IFS= read -r compose_file; do
  dirname "$compose_file"
done < <(find "$ROOT" -maxdepth {depth} -type f -name '{modes.FICHIER_COMPOSE}' -print 2>/dev/null) >> "$tmp_file"

sort -u "$tmp_file" | while IFS= read -r d; do
  [ -n "$d" ] || continue
  size=$(du -sh "$d" 2>/dev/null | awk '{{print $1}}')
  [ -n "$size" ] || size="?"
  mtime=$(date -r "$d" '+%Y-%m-%d %H:%M' 2>/dev/null || echo '-')
  printf '%s|%s|%s\\n' "$size" "$mtime" "$d"
done
rm -f "$tmp_file"
"""
        out = self._exec_remote_simple(cmd)
        rows = []
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("__ERR__|"):
                raise RuntimeError(line.split("|", 1)[1])
            parts = line.split("|", 2)
            if len(parts) != 3:
                continue
            rows.append({"size": parts[0], "mtime": parts[1], "path": parts[2]})

        self._set_dir_rows(rows)
        self._set_scan_info(f"Scan termine: {len(rows)} dossier(s)")
        self._log(f"Scan dossiers: {len(rows)} resultat(s)")

    def _inspect_dir_worker(self, path):
        self._require_connection()
        safe_path = self._ensure_safe_remote_path(path)
        cmd = f"""
set +e
target={shlex.quote(safe_path)}
if [ ! -d "$target" ]; then
  echo "Dossier introuvable: $target"
  exit 1
fi
echo "===== LS (niveau 1) ====="
ls -lah "$target" | sed -n '1,120p'
echo
echo "===== Sous-dossiers volumineux (max depth 2) ====="
du -h --max-depth=2 "$target" 2>/dev/null | sort -h | tail -n 30
"""
        self._exec_remote_logged(cmd, allow_failure=False)

    def _fix_permissions_dir_worker(self, path):
        self._require_connection()
        safe_path = self._ensure_safe_remote_path(path)
        sudo_pass_raw, sudo_source = self._mot_de_passe_sudo()
        sudo_pass = shlex.quote(sudo_pass_raw)
        sudo_compte = "1" if sudo_source == "compte" else "0"
        sudo_fourni = "1" if sudo_pass_raw else "0"
        cmd = f"""
set +e
target={shlex.quote(safe_path)}
sudo_pass={sudo_pass}
sudo_compte={sudo_compte}
sudo_fourni={sudo_fourni}
uid=$(id -u)
gid=$(id -g)
method=""

if [ ! -e "$target" ]; then
  echo "Chemin introuvable: $target"
  exit 1
fi

if chown -R "$uid:$gid" "$target" >/dev/null 2>&1; then
    method="sans sudo"
fi

if [ -z "$method" ] && [ -n "$sudo_pass" ]; then
    if ! printf '%s\\n' "$sudo_pass" | sudo -k -S -p '' -v >/dev/null 2>&1; then
        if [ "$sudo_compte" = "1" ]; then
            echo "Le mot de passe du compte n'a pas permis l'administration du serveur." >&2
        else
            echo "Le mot de passe administrateur a été refusé." >&2
        fi
        echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2
        exit 1
    fi
    if printf '%s\\n' "$sudo_pass" | sudo -S -p '' chown -R "$uid:$gid" "$target" >/dev/null 2>&1; then
        method="avec sudo"
    fi
fi

if [ -z "$method" ]; then
    if sudo -n chown -R "$uid:$gid" "$target" >/dev/null 2>&1; then
        method="avec sudo -n"
    fi
fi

if [ -z "$method" ]; then
    echo "Mot de passe administrateur requis."
    echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie."
    exit 1
fi

if [ "$method" = "sans sudo" ]; then
    chmod -R u+rwX "$target" >/dev/null 2>&1 || true
elif [ "$method" = "avec sudo" ]; then
    printf '%s\\n' "$sudo_pass" | sudo -S -p '' chmod -R u+rwX "$target" >/dev/null 2>&1 || true
else
    sudo -n chmod -R u+rwX "$target" >/dev/null 2>&1 || true
fi

if [ "$method" = "avec sudo" ] && [ "$sudo_compte" = "1" ]; then
    echo "Administrateur : mot de passe du compte utilisé."
fi
echo "Permissions corrigees ($method): $target"
exit 0
"""
        self._exec_remote_logged(cmd, allow_failure=False)
        try:
            self._scan_dirs_worker()
        except ConnexionSSHPerdue:
            # La commande a reussi, mais la session est tombee au
            # rafraichissement : l'alerte « Connexion perdue » doit rester.
            raise
        except Exception as exc:
            self._log(f"Avertissement: correction OK mais rafraichissement liste impossible: {exc}")

    def _archive_dir_worker(self, path):
        self._require_connection()
        safe_path = self._ensure_safe_remote_path(path)
        sudo_pass_raw, sudo_source = self._mot_de_passe_sudo()
        sudo_pass = shlex.quote(sudo_pass_raw)
        sudo_compte = "1" if sudo_source == "compte" else "0"
        sudo_fourni = "1" if sudo_pass_raw else "0"
        cmd = f"""
set +e
target={shlex.quote(safe_path)}
sudo_pass={sudo_pass}
sudo_compte={sudo_compte}
sudo_fourni={sudo_fourni}
if [ ! -d "$target" ]; then
  echo "Dossier introuvable: $target"
  exit 1
fi
backup_dir="$HOME/{modes.DOSSIER_BACKUP_HORS_SITE}/manual"
mkdir -p "$backup_dir"
base=$(basename "$target")
parent=$(dirname "$target")
ts=$(date +%F-%H%M%S)
archive="$backup_dir/${{base}}-${{ts}}.tgz"

if tar -czf "$archive" -C "$parent" "$base" 2>/dev/null; then
    echo "Archive creee (sans sudo): $archive"
    exit 0
fi

if [ -n "$sudo_pass" ]; then
    if ! printf '%s\\n' "$sudo_pass" | sudo -k -S -p '' -v >/dev/null 2>&1; then
        if [ "$sudo_compte" = "1" ]; then
            echo "Le mot de passe du compte n'a pas permis l'administration du serveur." >&2
        else
            echo "Le mot de passe administrateur a été refusé." >&2
        fi
        echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2
        exit 1
    fi
    if printf '%s\\n' "$sudo_pass" | sudo -S -p '' tar -czf "$archive" -C "$parent" "$base"; then
        sudo chown "$(id -u):$(id -g)" "$archive" 2>/dev/null || true
        if [ "$sudo_compte" = "1" ]; then
            echo "Administrateur : mot de passe du compte utilisé."
        fi
        echo "Archive creee (avec sudo): $archive"
        exit 0
    fi
    echo "Archivage echoue avec sudo."
    exit 1
fi

if sudo -n tar -czf "$archive" -C "$parent" "$base" 2>/dev/null; then
    sudo -n chown "$(id -u):$(id -g)" "$archive" 2>/dev/null || true
    echo "Archive creee (avec sudo -n): $archive"
    exit 0
fi

echo "Mot de passe administrateur requis."
echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie."
exit 1
"""
        self._exec_remote_logged(cmd, allow_failure=False)

    def _delete_dir_worker(self, path):
        self._require_connection()
        safe_path = self._ensure_safe_remote_path(path)
        sudo_pass_raw, sudo_source = self._mot_de_passe_sudo()
        sudo_pass = shlex.quote(sudo_pass_raw)
        sudo_compte = "1" if sudo_source == "compte" else "0"
        sudo_fourni = "1" if sudo_pass_raw else "0"
        cmd = f"""
set +e
target={shlex.quote(safe_path)}
sudo_pass={sudo_pass}
sudo_compte={sudo_compte}
sudo_fourni={sudo_fourni}
method=""
if [ ! -e "$target" ]; then
  echo "Deja absent: $target"
  exit 0
fi

rm -rf -- "$target" >/dev/null 2>&1 || true
if [ ! -e "$target" ]; then
    method="sans sudo"
fi

if [ -z "$method" ] && [ -n "$sudo_pass" ]; then
    if ! printf '%s\\n' "$sudo_pass" | sudo -k -S -p '' -v >/dev/null 2>&1; then
        if [ "$sudo_compte" = "1" ]; then
            echo "Le mot de passe du compte n'a pas permis l'administration du serveur." >&2
        else
            echo "Le mot de passe administrateur a été refusé." >&2
        fi
        echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2
        exit 1
    fi
    printf '%s\\n' "$sudo_pass" | sudo -S -p '' rm -rf -- "$target" >/dev/null 2>&1 || true
    if [ ! -e "$target" ]; then
        method="avec sudo"
    fi
fi

if [ -z "$method" ]; then
    sudo -n rm -rf -- "$target" >/dev/null 2>&1 || true
    if [ ! -e "$target" ]; then
        method="avec sudo -n"
    fi
fi

if [ -z "$method" ]; then
    echo "Mot de passe administrateur requis."
    echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie."
    exit 1
fi

if [ "$method" = "avec sudo" ] && [ "$sudo_compte" = "1" ]; then
    echo "Administrateur : mot de passe du compte utilisé."
fi
echo "Supprime ($method): $target"
exit 0
"""
        self._exec_remote_logged(cmd, allow_failure=False)
        try:
            self._scan_dirs_worker()
        except ConnexionSSHPerdue:
            # La suppression a reussi, mais la session est tombee au
            # rafraichissement : l'alerte « Connexion perdue » doit rester.
            raise
        except Exception as exc:
            self._log(f"Avertissement: suppression OK mais rafraichissement liste impossible: {exc}")

    # ─── Audit / Deploy / Status / Logs workers ───

    def _audit_worker(self):
        if self._is_local_mode():
            self._run_operation_local_via_core(Operation.AUDIT)
            return

        result = self._run_operation_via_core(Operation.AUDIT)

        code = None
        for step_result in result.results:
            if step_result.step_id == "data-safety":
                code = step_result.exit_code
                break

        if code is None:
            self._log("Pre-check securite donnees (post-audit): non execute.")
        elif code == 0:
            self._log("Pre-check securite donnees (post-audit): aucun ecrasement detecte.")
        elif code == 2:
            self._show_alert(
                "Alerte securite donnees",
                "Le pre-check post-audit a detecte un risque de changement de chemin data.\n\n"
                "L'installation/mise a jour sera bloquee tant que le risque persiste.",
            )
            self._log("Pre-check securite donnees (post-audit): risque detecte.")
        else:
            self._log(f"Pre-check securite donnees (post-audit): echec technique (code {code}).")

    def action_audit(self):
        label = "Audit local" if self._is_local_mode() else "Audit serveur"
        self._run_async(label, self._audit_worker)

    def _cleanup_safe_worker(self):
        self._log(
            "Cleanup prudent: snapshot vérifié puis suppression des conteneurs nommés..."
        )
        code, sortie = self._run_helper_action_capture(
            "cleanup-safe",
            extra_args=["--confirm"],
            timeout_sec=HELPER_TIMEOUTS["cleanup-safe"],
        )
        if code == 0:
            self._show_alert(
                "Cleanup terminé",
                "Un snapshot vérifié a été créé avant la suppression. "
                "Seuls les conteneurs FabSuite nommés ont été supprimés ; "
                "aucune donnée, aucun volume, aucune image et aucun réseau "
                "n'ont été touchés.",
            )
            return

        for ligne in self._lignes_techniques(sortie, ("[cleanup-safe]",)):
            self._log(ligne)
        detail = self._cause_lisible(sortie, ("[cleanup-safe]",))
        if code == 2:
            suite = (
                "Aucune suppression n'a été effectuée : le snapshot n'est pas "
                "valide. Consulte le journal [cleanup-safe]."
            )
        else:
            suite = (
                "Le cleanup s'est arrêté ; certains conteneurs ont pu être "
                "supprimés. Consulte le journal [cleanup-safe]."
            )
        self._show_alert(
            "Cleanup interrompu",
            (
                f"{detail}\n\n"
                if detail
                else f"Le cleanup a échoué (code {code}).\n\n"
            )
            + suite,
        )
        raise RuntimeError(f"cleanup-safe échoué (code {code})")

    def action_cleanup_safe(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Cleanup Docker prudent")
            return
        self._run_async("Cleanup prudent", self._cleanup_safe_worker)

    def action_prepare_host(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Preparer l'hote Ubuntu")
            return
        self._run_async("Prepare host", lambda: self._run_helper_action("prepare-host"))

    def _repair_env_worker(self):
        code = self._run_helper_action("repair-env", allow_failure=True)
        if code == 0:
            self._log("Reparer env monorepo: OK")
        else:
            self._log(f"Reparer env monorepo: echec (code {code}). Consulte les lignes [repair-env] ci-dessus.")

    def action_repair_env(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Reparer env monorepo")
            return
        self._run_async("Reparer env monorepo", self._repair_env_worker)

    def _data_safety_worker(self):
        code = self._run_helper_action("check-data-safety", allow_failure=True)
        if code == 0:
            self._log("Pre-check securite donnees: aucun ecrasement detecte.")
        elif code == 2:
            self._show_alert(
                "Alerte securite donnees",
                "Risque de changement de chemin data detecte.\n\nConsulte le journal pour les details avant install/update.",
            )
            self._log("Pre-check securite donnees: risque detecte.")
        else:
            self._log(f"Pre-check securite donnees: echec technique (code {code}).")

    def action_data_safety(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Pre-check securite donnees")
            return
        self._run_async("Pre-check securite donnees", self._data_safety_worker)

    def _install_worker(self):
        if self._is_local_mode():
            self._run_operation_local_via_core(Operation.INSTALL)
            return

        result = self._run_operation_via_core(Operation.INSTALL, raise_on_failure=False)

        if result.stopped_early and result.results:
            failed = result.results[-1]
            if failed.exit_code == 2 and _resultat_porte_marqueur(
                failed, OPERATION_LOCK_BUSY_MARKER
            ):
                self._show_alert(
                    "Installation deja en cours",
                    "Une autre installation ou mise a jour tourne sur ce serveur.\n\n"
                    "Attends qu'elle se termine, puis relance. Cette tentative n'a "
                    "rien modifie.",
                )
                raise RuntimeError("une autre installation est deja en cours: verrou")
            if failed.step_id == "data-safety" and failed.exit_code == 2:
                self._show_alert(
                    "Alerte securite donnees",
                    "Risque de changement de chemin data detecte.\n\n"
                    "Installation stoppee. Consulte le journal pour les details.",
                )
                raise RuntimeError("Alerte securite donnees: risque detecte, installation interrompue.")
            raise RuntimeError(
                f"Workflow install interrompu sur '{failed.label}' (code {failed.exit_code})"
            )

    def action_install(self):
        self._run_async("Install suite", self._install_worker)

    def _update_worker(self):
        if self._is_local_mode():
            self._run_operation_local_via_core(Operation.UPDATE)
            return

        result = self._run_operation_via_core(Operation.UPDATE, raise_on_failure=False)

        if result.stopped_early and result.results:
            failed = result.results[-1]
            detail = f"{failed.stderr or ''}\n{failed.stdout or ''}".lower()
            if failed.exit_code == 2 and _resultat_porte_marqueur(
                failed, OPERATION_LOCK_BUSY_MARKER
            ):
                self._show_alert(
                    "Mise a jour deja en cours",
                    "Une autre installation ou mise a jour tourne sur ce serveur.\n\n"
                    "Attends qu'elle se termine, puis relance. Cette tentative n'a "
                    "rien modifie.",
                )
                raise RuntimeError("une autre installation est deja en cours: verrou")
            if failed.step_id == "data-safety" and failed.exit_code == 2:
                self._show_alert(
                    "Alerte securite donnees",
                    "Risque de changement de chemin data detecte.\n\n"
                    "Mise a jour stoppee. Consulte le journal pour les details.",
                )
                raise RuntimeError("Alerte securite donnees: risque detecte, mise a jour interrompue.")
            if (
                failed.step_id == "update"
                and failed.exit_code == 2
                and (
                    _resultat_porte_marqueur(
                        failed, UPDATE_BACKUP_UNVERIFIED_MARKER
                    )
                    or "aucun snapshot de sauvegarde valide" in detail
                )
            ):
                # Le helper a refuse de continuer faute de snapshot valide :
                # nommer la cause et l'action evite un simple code 2 muet.
                self._show_alert(
                    "Mise a jour arretee : sauvegarde non verifiee",
                    "CAUSE : aucun snapshot valide n'a pu etre produit ; la mise "
                    "a jour s'arrete pour ne pas modifier des donnees non "
                    "sauvegardees.\n\n"
                    "ACTION : dans « Sante de la suite », clique sur « Relancer la "
                    "sauvegarde », puis relance la mise a jour. Pour continuer "
                    "malgre tout, utilise le bouton « Mettre a jour sans sauvegarde "
                    "verifiee » : il demande une confirmation explicite et n'est "
                    "jamais choisi par defaut.",
                )
                raise RuntimeError("sauvegarde non verifiee: mise a jour interrompue")
            raise RuntimeError(
                f"Workflow update interrompu sur '{failed.label}' (code {failed.exit_code})"
            )

    def action_update(self):
        self._run_async("Update suite", self._update_worker)

    # ─── Mode simple : mise en route en un seul geste ───

    SIMPLE_EXPOSITIONS = modes.EXPOSITIONS

    # Nom affiche, sous-domaine, cle de port, port HTTP par defaut, port TLS.
    # Source unique : fabsuite_modes.APPS.
    SIMPLE_APPS = tuple(
        (
            app["label"],
            app["sous_domaine"],
            app["port_key"],
            str(app["port"]),
            str(app["tls_port"]),
        )
        for app in modes.APPS
    )

    @staticmethod
    def _simple_progress(pourcentage, texte, etape=""):
        """Envoie l'etape en cours au mode simple. Sans page, rien ne casse."""
        try:
            eel.simple_progress(
                {
                    "etape": etape,
                    "pourcentage": max(0, min(100, int(pourcentage))),
                    "texte": texte,
                }
            )()
        except Exception:
            pass

    def _maj_progression_bascule(self, sortie):
        """Met la barre du mode simple a jour depuis les lignes de la bascule."""
        for ligne in (sortie or "").splitlines():
            texte = ligne.strip()
            if not texte.startswith("[bascule] progression:"):
                continue
            charge = texte[len("[bascule] progression:") :].strip()
            morceaux = charge.split("|", 2)
            if len(morceaux) < 2:
                continue
            try:
                pourcentage = int(morceaux[0])
            except ValueError:
                continue
            etape = morceaux[1].strip() or "bascule"
            libelle = morceaux[2].strip() if len(morceaux) > 2 else etape
            self._simple_progress(pourcentage, libelle, etape)

    @staticmethod
    def _simple_done(ok, titre, message, action="", compte=None):
        """Resultat final, en une phrase et une action. Jamais un code brut.

        `compte` porte le premier compte utilisable, et son mot de passe
        uniquement quand il vient d'etre cree (affiche une seule fois, jamais
        journalise).
        """
        charge = {
            "ok": bool(ok),
            "titre": titre,
            "message": message,
            "action": action,
        }
        if isinstance(compte, dict) and compte:
            charge["compte"] = compte
        try:
            eel.simple_done(charge)()
        except Exception:
            pass

    @staticmethod
    def _simple_failure(exc):
        """Traduit un echec en une phrase simple et l'action a faire."""
        texte = str(exc or "").lower()
        if isinstance(exc, DelaiDepasse) or "timeout" in texte or "délai dépassé" in texte:
            return (
                "Le serveur n'a pas terminé dans le délai prévu. La commande a été arrêtée.",
                "Relance l'action : le lanceur vérifie et répare la bascule interrompue "
                "avant de recommencer. Si le message revient, ouvre le journal et vérifie "
                "que le serveur n'est pas surchargé.",
            )
        if "bascule" in texte and ("déjà en cours" in texte or "deja en cours" in texte):
            return (
                "Une bascule est déjà en cours sur le serveur.",
                "Attends qu'elle se termine, puis relance « Changer de version ». "
                "Rien n'a été modifié par cette tentative.",
            )
        if OPERATION_LOCK_BUSY_MARKER.lower() in texte:
            return (
                "Une autre installation ou mise à jour est déjà en cours sur ce serveur.",
                "Attends qu'elle se termine, puis clique sur « Revérifier ». "
                "Rien n'a été modifié par cette tentative.",
            )
        if "adresse locale" in texte or modes.ENV_LOCAL_IP.lower() in texte:
            return (
                "L'adresse locale du serveur n'a pas pu être déterminée.",
                "Vérifie la connexion au serveur, ou règle une adresse IP locale "
                "dans l'interface avancée, puis réessaie.",
            )
        if isinstance(exc, SudoMotDePasseRefuse):
            return (
                str(exc),
                "Saisis le mot de passe administrateur dans le champ « Sudo » de "
                "la section Avancé, puis réessaie.",
            )
        if (
            "service de connexion" in texte
            or "premier compte" in texte
            or "compte administrateur" in texte
        ):
            return (
                str(exc),
                "Le compte admin local reste l'issue de secours : il permet "
                "toujours de se connecter. Pour réessayer, ouvre l'interface "
                "avancée, vue Connexion, vérifie l'état du service puis "
                "relance « Installer et préparer la connexion ».",
            )
        if (
            isinstance(exc, (NonConnecte, ConnexionSSHPerdue))
            or "connexion au serveur" in texte
            or "connexion ssh" in texte
        ):
            return (
                "La connexion au serveur a été coupée.",
                "Vérifie le réseau, reconnecte-toi, puis réessaie.",
            )
        if "fichier local manquant" in texte:
            return (
                "Un fichier d'installation manque sur ce poste.",
                f"Relance {modes.SCRIPT_LANCEUR} -Update sur le poste, puis réessaie.",
            )
        if "snapshot" in texte or "sauvegarde" in texte:
            return (
                "La sauvegarde de sécurité n'a pas pu être faite, donc rien n'a été modifié.",
                "Vérifie l'espace disque du serveur, puis réessaie.",
            )
        if (
            "no space" in texte
            or "disk full" in texte
            or "espace disque" in texte
            or "disque plein" in texte
            or "enospc" in texte
        ):
            return (
                "Le disque du serveur est plein : l'écriture s'est arrêtée.",
                "Libère de la place dans le mode avancé, vue Entretien, "
                "puis clique sur « Revérifier ». Aucune donnée n'a été supprimée.",
            )
        if (
            "not yet valid" in texte
            or "certificate is not yet" in texte
            or "clock" in texte
            or ("heure" in texte and "certificat" in texte)
        ):
            return (
                "L'heure du serveur a changé pendant l'opération : le certificat "
                "a été refusé.",
                "Clique sur « Revérifier » : le centre de contrôle propose de "
                "resynchroniser l'heure. Rien n'a été supprimé.",
            )
        if "donnee" in texte or "data" in texte or "chemin" in texte:
            return (
                "Le contrôle des données a bloqué l'action pour protéger vos fichiers.",
                "Ouvre l'interface avancée, corrige le chemin signalé, puis réessaie.",
            )
        if "sudo" in texte or "permission" in texte or "droit" in texte:
            return (
                "Le serveur a refusé les droits nécessaires.",
                "Vérifie le mot de passe administrateur dans les options avancées, puis réessaie.",
            )
        if "certificat" in texte or "caddy" in texte or "https local" in texte:
            return (
                "Le certificat local n'a pas pu être installé.",
                f"Vérifie que les ports {modes.plage_ports_tls()} sont libres, puis réessaie. "
                "Le mode avancé donne le journal de Caddy.",
            )
        if (
            "address already in use" in texte
            or "port is already allocated" in texte
            or "port already in use" in texte
            or ("port" in texte and ("bind" in texte or "listen" in texte))
        ):
            return (
                "Un port nécessaire est déjà utilisé par un autre programme.",
                "Ferme l'autre programme, ou change le port dans le mode avancé, puis réessaie.",
            )
        # Message du worker de verrou (sans marque brute) : reconnu seulement
        # après les causes précises, pour ne jamais masquer une sauvegarde,
        # des données ou un certificat.
        if "une autre installation" in texte or (
            "operation" in texte
            and ("deja en cours" in texte or "déjà en cours" in texte)
        ):
            return (
                "Une autre installation ou mise à jour est déjà en cours sur ce serveur.",
                "Attends qu'elle se termine, puis clique sur « Revérifier ». "
                "Rien n'a été modifié par cette tentative.",
            )
        return (
            "Une étape n'a pas abouti.",
            "Ouvre le journal pour voir la cause, corrige-la, puis réessaie.",
        )

    def simple_addresses(self, env, exposition=None, version=None):
        """Les cinq adresses reelles, calculees par ``fabsuite_modes``."""
        hote = str(self.state.get("host") or "").strip() or modes.LOOPBACK
        modele = modes.resoudre(
            env or {},
            version=version,
            exposition=exposition,
            hote_local=hote,
        )
        return modele["adresses"]

    @staticmethod
    def simple_open_url(url):
        """Ouvre une adresse dans le navigateur du poste, pas dans le GUI."""
        adresse = str(url or "").strip()
        if not re.match(r"^https?://[^\s]+", adresse):
            return {"ok": False, "error": "Adresse invalide."}
        try:
            webbrowser.open(adresse)
            return {"ok": True}
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Le navigateur n'a pas pu s'ouvrir : {exc}",
            }

    @classmethod
    def _parse_https_local_status(cls, sortie):
        """Lit l'etat du certificat local, sans jamais recevoir de cle privee."""
        valeurs = cls._parse_key_values(sortie, "[https-local] ")
        if "configured" not in valeurs:
            return {
                "available": False,
                "configured": False,
                "error": "Le contrôle du certificat local n'a pas répondu.",
            }
        try:
            jours = int(valeurs.get("days_left") or 0)
        except ValueError:
            jours = 0
        try:
            avant = int(valeurs.get("renew_before") or 30)
        except ValueError:
            avant = 30
        return {
            "available": True,
            "configured": valeurs.get("configured") == "1",
            "enabled": valeurs.get("enabled") == "1",
            "mode": valeurs.get("mode", "auto"),
            "timer": valeurs.get("timer") == "1",
            "fingerprint": valeurs.get("fingerprint", ""),
            "names": [
                nom.strip()
                for nom in valeurs.get("names", "").split(",")
                if nom.strip()
            ],
            "end_date": valeurs.get("end_date", ""),
            "days_left": jours,
            "renew_before": avant,
            "renew_now": valeurs.get("renew_now") == "1",
            "key_present": valeurs.get("key_present") == "1",
            "error": valeurs.get("error", ""),
        }

    def simple_https_local_status(self):
        """Etat du HTTPS local pour le mode simple, lu par le helper."""
        if self._is_local_mode():
            return {
                "available": False,
                "configured": False,
                "error": "Disponible uniquement en mode Serveur SSH.",
            }
        try:
            self._require_connection()
            code, sortie = self._run_helper_action_capture(
                "https-local-status", timeout_sec=60
            )
        except NonConnecte as exc:
            return {"available": False, "configured": False, "error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {
                "available": False,
                "configured": False,
                "error": f"Connexion perdue : {exc.detail}",
            }
        except Exception as exc:
            return {
                "available": False,
                "configured": False,
                "error": str(exc)[:200],
            }
        etat = self._parse_https_local_status(sortie)
        if not etat.get("available") and code != 0:
            etat["error"] = (
                "La copie du script sur le serveur ne connaît pas encore le "
                "certificat local. Clique sur « Upload fichiers », puis réessaie."
            )
        return etat

    @staticmethod
    def _bureau_windows():
        """Dossier Bureau reel demande a Windows (SHGetKnownFolderPath)."""
        if platform.system() != "Windows":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class _Guid(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            # FOLDERID_Desktop {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
            bureau_id = _Guid(
                0xB4BFCC3A,
                0xDB2C,
                0x424C,
                (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41),
            )
            shell32 = ctypes.windll.shell32
            ole32 = ctypes.windll.ole32
            shell32.SHGetKnownFolderPath.argtypes = [
                ctypes.c_void_p,
                wintypes.DWORD,
                wintypes.HANDLE,
                ctypes.POINTER(ctypes.c_wchar_p),
            ]
            shell32.SHGetKnownFolderPath.restype = ctypes.c_long
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            ole32.CoTaskMemFree.restype = None
            chemin = ctypes.c_wchar_p()
            resultat = shell32.SHGetKnownFolderPath(
                ctypes.byref(bureau_id), 0, None, ctypes.byref(chemin)
            )
            if resultat != 0 or not chemin.value:
                return None
            valeur = chemin.value
            ole32.CoTaskMemFree(ctypes.cast(chemin, ctypes.c_void_p))
            return Path(valeur)
        except Exception:
            return None

    def _dossier_bureau(self):
        """Dossier Bureau du poste : dossier connu de Windows, puis repli."""
        bureau = self._bureau_windows()
        if bureau is not None and bureau.is_dir():
            return bureau
        home = Path.home()
        candidats = []
        onedrive = os.environ.get("OneDrive")
        if onedrive:
            candidats.append(Path(onedrive) / "Desktop")
            candidats.append(Path(onedrive) / "Bureau")
        candidats.append(home / "Desktop")
        candidats.append(home / "Bureau")
        for candidat in candidats:
            if candidat.is_dir():
                return candidat
        return home / "Desktop"

    def _raccourci_path(self):
        return self._dossier_bureau() / modes.RACCOURCI_BUREAU_NOM

    @staticmethod
    def _dossiers_raccourcis_epingles():
        """Dossiers Windows des raccourcis épinglés du lanceur."""
        appdata = os.environ.get("APPDATA", "").strip()
        if not appdata:
            return []
        base = Path(appdata)

        def dossier(relatif):
            morceaux = relatif.replace("/", "\\").split("\\")
            return base.joinpath(*morceaux)

        return [
            (
                dossier(modes.RACCOURCI_BARRE_TACHES_DOSSIER),
                "Le raccourci épinglé (barre des tâches)",
            ),
            (
                dossier(modes.RACCOURCI_MENU_DEMARRER_DOSSIER),
                "Le raccourci épinglé (menu Démarrer)",
            ),
        ]

    def _raccourcis_epingles_paths(self):
        """Raccourcis épinglés existants du lanceur, avec leur libellé.

        Un ancien raccourci épinglé dans la barre des tâches ou le menu
        Démarrer peut viser un vieux script ou l'ancien canal bêta : il doit
        être réparé en même temps que le raccourci du Bureau.
        """
        chemins = []
        for dossier, libelle in self._dossiers_raccourcis_epingles():
            chemin = dossier / modes.RACCOURCI_BUREAU_NOM
            if chemin.is_file():
                chemins.append((chemin, libelle))
        return chemins

    def _canal_raccourci(self):
        """Canal que le raccourci du Bureau doit lancer.

        Le canal actif sur le serveur (dernier `beta_status`) : stable quand
        le stable est actif, même si une bêta reste installée à côté ; bêta
        seulement quand elle est active ou la seule installée. Sans serveur,
        le canal du lanceur ou stable.
        """
        serveur = getattr(self, "_raccourci_canal_serveur", "")
        if serveur in ("beta", "stable"):
            return serveur
        env = os.environ.get(modes.ENV_LAUNCH_CHANNEL, "").strip().lower()
        if env == "beta":
            return "beta"
        return "stable"

    def _secours_gui_dossier(self):
        """Dossier du secours hors ligne, utilise seulement sans reseau."""
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_appdata) if local_appdata else Path.home() / "AppData" / "Local"
        return base / modes.DOSSIER_CACHE_LANCEUR / modes.SOUS_DOSSIER_SECOURS_LANCEUR

    def _offsite_script_path(self):
        """Script persistant vise par la tache planifiee Windows.

        Le GUI tourne dans un dossier temporaire supprime a la sortie : la
        tache quotidienne doit viser le secours hors ligne, mis a jour a
        chaque lancement, ou le script courant si ce secours n'existe pas.
        """
        secours = self._secours_gui_dossier() / modes.SCRIPT_GUI
        if secours.is_file():
            return secours
        courant = Path(__file__).resolve()
        if courant.parent.name.startswith("FabSuite-lancement-"):
            # Le temporaire disparait a la fermeture : viser le secours, qui
            # sera rempli au prochain lancement en ligne.
            return secours
        return courant

    @staticmethod
    def _lire_raccourci_windows(chemin):
        """Propriétés du `.lnk` lues par Windows ; None si illisible."""
        if platform.system() != "Windows":
            return None

        def ps(valeur):
            return "'" + str(valeur).replace("'", "''") + "'"

        script = (
            "$ws = New-Object -ComObject WScript.Shell\n"
            f"$lnk = $ws.CreateShortcut({ps(str(chemin))})\n"
            "[pscustomobject]@{TargetPath=$lnk.TargetPath; Arguments=$lnk.Arguments; "
            "WorkingDirectory=$lnk.WorkingDirectory} | ConvertTo-Json -Compress\n"
        )
        try:
            encode = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
            proc = executer_capture(
                [
                    SHELL_COMMANDE,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-EncodedCommand",
                    encode,
                ],
                capture_output=True,
                timeout=20,
            )
            if proc.returncode != 0:
                return None
            texte = (proc.stdout or "").strip()
            if not texte:
                return None
            donnees = json.loads(texte)
            if not isinstance(donnees, dict):
                return None
            return {
                "TargetPath": str(donnees.get("TargetPath") or ""),
                "Arguments": str(donnees.get("Arguments") or ""),
                "WorkingDirectory": str(donnees.get("WorkingDirectory") or ""),
            }
        except Exception:
            return None

    def desktop_shortcut_status(self):
        chemin = self._raccourci_path()
        canal = self._canal_raccourci()
        existe = chemin.is_file()
        etat = {
            "available": platform.system() == "Windows",
            "exists": existe,
            "path": str(chemin),
            "channel": canal,
            "channel_label": nom_canal_lanceur(canal),
            "expected_script": url_script_lanceur(canal),
            "needs_repair": False,
            "reasons": [],
            "reason": "",
            "message": "",
            "repair_label": "Réparer le raccourci",
        }
        if etat["available"] and existe:
            try:
                taille = chemin.stat().st_size
            except OSError:
                taille = 0
            if taille <= 0:
                etat["check_error"] = "Le raccourci n'a pas pu être lu."
                return etat
            proprietes = self._lire_raccourci_windows(chemin)
            if proprietes is None:
                etat["check_error"] = "Le raccourci n'a pas pu être lu."
                return etat
            analyse = analyser_raccourci_lanceur(proprietes, canal, str(Path.home()))
            etat.update(analyse)
        if etat["available"]:
            epingles = []
            for chemin_epingle, libelle in self._raccourcis_epingles_paths():
                try:
                    proprietes_epingle = self._lire_raccourci_windows(chemin_epingle)
                except Exception:
                    proprietes_epingle = None
                if proprietes_epingle is None:
                    epingles.append({"path": str(chemin_epingle), "readable": False})
                    continue
                analyse_epingle = analyser_raccourci_lanceur(
                    proprietes_epingle, canal, str(Path.home()), libelle
                )
                analyse_epingle["path"] = str(chemin_epingle)
                epingles.append(analyse_epingle)
            etat["pinned"] = epingles
            premier_probleme = next(
                (e for e in epingles if e.get("needs_repair")), None
            )
            if premier_probleme:
                etat["needs_repair"] = True
                etat["pinned_shortcut"] = premier_probleme
                if not etat.get("reasons"):
                    for cle in (
                        "channel",
                        "channel_label",
                        "channel_ok",
                        "expected_channel",
                        "script",
                        "expected_script",
                        "folder_ok",
                        "working_directory",
                        "update_flag",
                        "reasons",
                        "reason",
                        "message",
                    ):
                        if cle in premier_probleme:
                            etat[cle] = premier_probleme[cle]
                else:
                    etat["message"] = (
                        str(etat.get("message") or "").strip()
                        + " "
                        + str(premier_probleme.get("message") or "").strip()
                    ).strip()
        return etat

    @staticmethod
    def _icone_fabsuite_bytes():
        """Contenu binaire du `.ico` embarque dans le lanceur."""
        return base64.b64decode(ICONE_FABSUITE_B64)

    @staticmethod
    def _dossier_icone_local():
        """Dossier local stable du poste pour l'icone du raccourci."""
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        if local_appdata:
            base = Path(local_appdata)
        else:
            base = Path.home() / "AppData" / "Local"
        return base / modes.DOSSIER_ICONE_LOCAL

    def _icone_path(self):
        return self._dossier_icone_local() / modes.ICONE_FABSUITE_NOM

    def _ecrire_icone_fabsuite(self):
        """Ecrit l'icone locale si elle manque ou differe ; rend son chemin.

        Un echec d'ecriture ne leve jamais : le raccourci doit pouvoir etre
        pose meme sans icone personnalisee, avec le repli PowerShell.
        """
        temporaire = None
        try:
            contenu = self._icone_fabsuite_bytes()
            chemin = self._icone_path()
            try:
                if chemin.is_file() and chemin.read_bytes() == contenu:
                    return chemin
            except OSError:
                pass
            chemin.parent.mkdir(parents=True, exist_ok=True)
            temporaire = chemin.with_name(chemin.name + ".tmp")
            temporaire.write_bytes(contenu)
            temporaire.replace(chemin)
            return chemin
        except Exception:
            if temporaire is not None:
                try:
                    temporaire.unlink(missing_ok=True)
                except OSError:
                    pass
            return None

    @staticmethod
    def _script_raccourci(chemin, icone=None, canal="stable"):
        """Script PowerShell qui cree ou met a jour le raccourci du canal."""
        branche = branche_pour_canal(canal)
        url = url_script_lanceur(canal)
        option_branche = " -Branch beta" if branche == "beta" else ""
        secours_relatif = (
            modes.DOSSIER_CACHE_LANCEUR
            + "\\"
            + modes.SOUS_DOSSIER_SECOURS_LANCEUR
            + "\\"
            + modes.SCRIPT_LANCEUR
        )
        arguments = (
            '-NoProfile -ExecutionPolicy Bypass -Command "'
            "try { $src = Invoke-RestMethod '"
            + url
            + "' -TimeoutSec 20 } catch { "
            "Write-Host '[RESEAU] Pas de reseau : lancement de l''interface locale de secours...' -ForegroundColor Yellow; "
            "$f = Join-Path $env:LOCALAPPDATA '"
            + secours_relatif
            + "'; "
            "if (Test-Path $f) { & $f"
            + option_branche
            + " -Offline; exit $LASTEXITCODE } else { "
            "Write-Host '[ERREUR] Pas de reseau et aucune interface locale de secours. Connecte le PC a Internet puis relance.' -ForegroundColor Red; exit 1 }; "
            "}; "
            "& ([scriptblock]::Create($src))"
            + option_branche
            + ' -Update"'
        )

        def ps(valeur):
            return "'" + str(valeur).replace("'", "''") + "'"

        if icone:
            emplacement_icone = ps(str(icone) + ",0")
        else:
            emplacement_icone = ps(SHELL_WINDOWS + ",0")

        return (
            "$ws = New-Object -ComObject WScript.Shell\n"
            f"$lnk = $ws.CreateShortcut({ps(chemin)})\n"
            f"$lnk.TargetPath = '{SHELL_WINDOWS}'\n"
            f"$lnk.Arguments = {ps(arguments)}\n"
            f"$lnk.WorkingDirectory = {ps(Path.home())}\n"
            "$lnk.Description = 'Ouvrir le centre de controle FabLab Suite'\n"
            f"$lnk.IconLocation = {emplacement_icone}\n"
            "$lnk.Save()\n"
        )

    def create_desktop_shortcut(self):
        """Cree le raccourci, ou met a jour celui qui existe deja."""
        if platform.system() != "Windows":
            return {
                "ok": False,
                "error": "Le raccourci n'est disponible que sur Windows.",
            }
        chemin = self._raccourci_path()
        icone = self._ecrire_icone_fabsuite()
        canal = self._canal_raccourci()
        chemins = [chemin] + [c for c, _ in self._raccourcis_epingles_paths()]
        try:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            for cible in chemins:
                script = self._script_raccourci(cible, icone, canal)
                encode = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
                proc = executer_capture(
                    [
                        SHELL_COMMANDE,
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-EncodedCommand",
                        encode,
                    ],
                    capture_output=True,
                    timeout=30,
                )
                if proc.returncode != 0:
                    detail = (proc.stderr or proc.stdout or "").strip()[:200]
                    return {
                        "ok": False,
                        "error": "Windows n'a pas pu créer le raccourci."
                        + (f" {detail}" if detail else ""),
                    }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Le raccourci n'a pas pu être posé : {exc}",
            }
        return {
            "ok": True,
            "path": str(chemin),
            "paths": [str(c) for c in chemins],
            "channel": canal,
        }

    def launcher_channel_status(self):
        """Verification au demarrage : raccourci et helper du canal.

        L'interface n'a plus de cache local : elle est toujours telechargee
        depuis le canal installe. Sans serveur ni connexion, le raccourci reste
        lu et la reponse reste valide : le GUI ne bloque jamais son demarrage.
        """
        if not getattr(self, "_raccourci_canal_serveur", ""):
            # Le canal attendu suit l'installation beta du serveur : on le lit
            # ici si aucun etat precedent ne l'a encore fait.
            try:
                if not self._is_local_mode():
                    self.beta_status()
            except Exception:
                pass
        canal = self._canal_raccourci()
        try:
            raccourci = self.desktop_shortcut_status()
        except Exception as exc:
            raccourci = {
                "available": False,
                "exists": False,
                "channel": canal,
                "channel_label": nom_canal_lanceur(canal),
                "needs_repair": False,
                "reasons": [],
                "reason": "",
                "message": "",
                "check_error": str(exc)[:160],
            }
        local_version = ""
        try:
            local_version = self._local_helper_version()
        except Exception:
            local_version = ""
        attendue = ""
        try:
            attendue, _ = self._helper_attendu_pour_canal(canal)
        except Exception:
            attendue = local_version
        helper = {
            "checked": False,
            "needs_repair": False,
            "remote_version": "",
            "local_version": local_version,
            "expected_version": attendue,
            "reason": "",
            "message": "",
        }
        try:
            if not self._is_local_mode():
                self._require_connection()
                etat = self._remote_helper_state(self._resolve_remote_dir())
                distante = str(etat.get("helper_version") or "")
                helper["checked"] = True
                helper["remote_version"] = distante
                if attendue and self._helper_version_obsolete(distante, attendue):
                    helper["needs_repair"] = True
                    helper["reason"] = "obsolete"
                    helper["message"] = (
                        f"Le helper du serveur ({distante or 'version inconnue'}) ne "
                        f"correspond pas au canal {nom_canal_lanceur(canal)} "
                        f"(attendu : {attendue})."
                    )
        except Exception as exc:
            helper["error"] = str(exc)[:160]

        problemes = []
        if raccourci.get("needs_repair"):
            problemes.append("shortcut")
        if helper.get("needs_repair"):
            problemes.append("helper")
        return {
            "ok": True,
            "expected_channel": canal,
            "channel_label": nom_canal_lanceur(canal),
            "shortcut": raccourci,
            "helper": helper,
            "needs_repair": bool(problemes),
            "problems": problemes,
        }

    def repair_launcher_helper(self):
        """Envoie le helper du canal installé quand celui du serveur est ancien."""
        try:
            if self._is_local_mode():
                return {
                    "ok": False,
                    "error": "Le helper se met à jour en mode Serveur SSH.",
                }
            self._require_connection()
            canal = self._canal_raccourci()
            remote_dir = self._resolve_remote_dir()
            etat = self._remote_helper_state(remote_dir)
            attendue, chemin = self._helper_attendu_pour_canal(canal)
            distante = str(etat.get("helper_version") or "")
            if not attendue or not self._helper_version_obsolete(distante, attendue):
                return {
                    "ok": True,
                    "message": "Le helper du serveur correspond déjà au canal installé.",
                    "remote_version": distante,
                    "expected_version": attendue,
                    "channel": canal,
                }
            if not etat.get("remote_writable"):
                return {
                    "ok": False,
                    "error": "Le dossier du helper n'est pas modifiable sur le serveur.",
                }
            if not chemin or self._version_helper_fichier(chemin) != attendue:
                return {
                    "ok": False,
                    "error": (
                        "Le helper du canal installé est introuvable dans "
                        "l'interface locale. Relance le lanceur depuis le "
                        "raccourci du Bureau."
                    ),
                }
            self._upload_helper_script_only(remote_dir, helper_path=chemin)
            self._ensure_remote_backup_module(remote_dir)
            apres = self._remote_helper_state(remote_dir)
            return {
                "ok": True,
                "channel": canal,
                "message": (
                    f"Helper du serveur mis à jour ({apres.get('helper_version') or attendue})."
                ),
                "remote_version": str(apres.get("helper_version") or ""),
                "expected_version": attendue,
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Le helper n'a pas pu être mis à jour : {exc}",
            }

    @staticmethod
    def _note_beta_a_cote(etat, actif):
        """Phrase qui nomme la beta qui tourne, quand elle differe du stable.

        Le bouton « Mettre à jour la suite » parle du dossier installe
        (`~/fablab-suite`). Une beta qui tourne a cote garde sa propre version :
        la taire laissait croire que « deja a jour » parlait de la suite.
        """
        if actif != "stable":
            return ""
        if int((etat or {}).get("beta_containers") or 0) <= 0:
            return ""
        etat = etat or {}
        beta = str(etat.get("beta_commit") or "").strip()
        stable = str(etat.get("stable_commit") or "").strip()
        if not beta or not stable or beta == stable:
            return ""
        return (
            f"La bêta qui tourne ({beta}) n'est pas le dossier installé "
            f"({stable}) : la version de la suite est celle du stable."
        )

    def _ecart_avec_origine(self, dossier, branche):
        """Ecart reel avec la branche distante, apres un fetch.

        Appele au moment d'une mise a jour, jamais a l'ouverture de l'ecran :
        la lecture d'etat reste sans ecriture. Un echec du fetch ne leve pas :
        il rend `ecart=None` et `erreur`, pour que la mise a jour parte quand
        meme et que le journal nomme la cause.
        """
        commande = commande_ecart_version(dossier, branche)
        try:
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=120, log_output=False
            )
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            return {
                "branche": branche,
                "ecart": None,
                "installe_commit": "",
                "installe_date": "",
                "disponible_commit": "",
                "disponible_date": "",
                "erreur": f"Le dépôt n'a pas pu être interrogé : {exc}",
            }
        return parse_ecart_version(sortie, code)

    @staticmethod
    def _simple_canal_demande(canal):
        """Canal explicite, ou vide si l'appelant n'a rien choisi."""
        valeur = str(canal or "").strip().lower()
        return valeur if valeur in ("stable", "beta") else ""

    @classmethod
    def _simple_target_channel(cls, canal, etat):
        """Canal visé par une action du mode simple.

        Un canal explicite (`stable` ou `beta`) gagne toujours. Sans choix
        (ancien appel), on garde la règle historique : la bêta seulement si
        elle est installée et que la stable manque.
        """
        explicite = cls._simple_canal_demande(canal)
        if explicite:
            return explicite
        if etat.get("beta_installed") and not etat.get("stable_installed"):
            return "beta"
        return "stable"

    @staticmethod
    def _simple_channel_label(canal):
        return "la bêta" if canal == "beta" else "la stable"

    def _simple_beta_dir(self, etat=None):
        etat = etat or {}
        dossier = str(etat.get("beta_dir") or "").strip()
        if dossier:
            return dossier
        racine = str(getattr(self, "remote_home", "") or "").rstrip("/")
        if not racine:
            racine = self._exec_remote_simple("echo $HOME").strip().rstrip("/")
        return f"{racine}/{modes.DOSSIER_BETA_NOM}"

    def _simple_env_path(self, canal="stable", etat=None):
        """Fichier d'environnement de la version visée, jamais celui de l'autre."""
        if self._simple_canal_demande(canal) == "beta":
            return f"{self._simple_beta_dir(etat)}/.env"
        return self._health_env_path(self._resolve_remote_dir())

    def _simple_read_env(self, canal="stable", etat=None):
        chemin = self._simple_env_path(canal, etat)
        return parse_env(self._read_remote_text(chemin))

    @staticmethod
    def _simple_channels_info(etat):
        """Etat des deux canaux pour les cartes de choix du mode simple."""
        canal_lu = str(etat.get("active_channel") or "").strip().lower()
        actif = canal_lu if canal_lu in ("stable", "beta") else ""
        canaux = {}
        for canal in ("stable", "beta"):
            canaux[canal] = {
                "installed": bool(etat.get(f"{canal}_installed")),
                "active": canal == actif,
                "commit": str(etat.get(f"{canal}_commit") or ""),
                "date": str(etat.get(f"{canal}_date") or ""),
                "version": str(etat.get(f"{canal}_version") or ""),
                "versions": dict(etat.get(f"{canal}_versions") or {}),
            }
        return actif, canaux

    def simple_plan(self, canal=None):
        """Etat lu sur le serveur pour la version choisie : exposition, SSO."""
        if self._is_local_mode():
            return {"error": "La mise en route se fait en mode Serveur SSH."}
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            return {"error": str(exc)}

        etat = self.beta_status()
        if etat.get("error"):
            return {"error": etat["error"]}

        active, channels = self._simple_channels_info(etat)
        explicite = self._simple_canal_demande(canal)
        if explicite:
            canal_cible = explicite
        elif active in channels and channels[active]["installed"]:
            canal_cible = active
        elif channels["stable"]["installed"]:
            canal_cible = "stable"
        elif channels["beta"]["installed"]:
            canal_cible = "beta"
        else:
            canal_cible = "stable"
        env_path = self._simple_env_path(canal_cible, etat)
        env = {}
        env_error = ""
        try:
            texte = self._read_remote_text(env_path)
            env = parse_env(texte)
        except Exception as exc:
            env_error = str(exc)

        exposition, explicite = deduce_exposition(env)
        oidc = str(env.get(modes.ENV_OIDC_ENABLED, "")).strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        hote_local_plan = self._registration_host_for_server().strip()
        manquantes = [
            cle for cle in OIDC_REQUIRED if not str(env.get(cle, "")).strip()
        ]
        actif = canal_cible
        installe = bool(etat.get(f"{canal_cible}_installed"))
        canal_lu = canal_cible
        local_commit = str(
            etat.get("stable_commit" if canal_lu == "stable" else "beta_commit") or ""
        ).strip()
        beta_commit = str(etat.get("beta_commit") or "").strip()
        beta_tourne = int(etat.get("beta_containers") or 0) > 0
        # Deux sources qui se contredisent : l'etat reel gagne, et l'ecran le
        # dit au lieu de laisser croire a une autre version installee.
        state_mismatch = bool(
            canal_lu == "stable"
            and beta_tourne
            and beta_commit
            and local_commit
            and beta_commit != local_commit
        )
        state_mismatch_message = ""
        if state_mismatch:
            state_mismatch_message = (
                f"L'état enregistré ({beta_commit}, bêta qui tourne) ne "
                f"correspond pas au dossier installé ({local_commit}). La "
                "suite installée est celle du stable."
            )
        # Serveur neuf sans cle ni domaine : le choix le plus sur est « local
        # seulement ». Une installation existante sans cle reste en reseau,
        # son fichier n'a pas change.
        if (
            not explicite
            and not installe
            and not str(env.get(adresses.ENV_DOMAINE, "")).strip()
        ):
            exposition = "local-only"
        # Ecart entre les deux copies locales : il ne prouve pas la fraicheur.
        ecart = int(etat.get(f"{actif}_local_seulement") or 0)

        # Version distante : lecture seule (`ls-remote`), sans fetch ni
        # modification. Sans reponse, l'ecran ne pretend pas que tout est a
        # jour : il propose la mise a jour et le dit.
        remote_commit = ""
        remote_error = ""
        try:
            dossier = (
                str(etat.get("stable_dir") or "").strip()
                if canal_lu == "stable"
                else str(etat.get("beta_dir") or "").strip()
            )
            if not dossier:
                raise RuntimeError("Le dossier de la suite n'a pas pu être lu.")
            code, sortie = self._exec_remote_capture(
                "cd %s && b=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) && "
                'git ls-remote origin "refs/heads/$b" 2>/dev/null | cut -c1-7'
                % shlex.quote(dossier),
                timeout_sec=20,
                log_output=False,
            )
            if code == 0 and (sortie or "").strip():
                remote_commit = (sortie or "").strip().splitlines()[0].strip()
            else:
                remote_error = "La version distante n'a pas pu etre lue."
        except Exception as exc:
            remote_error = str(exc)

        tls = (
            self.simple_https_local_status()
            if installe and canal_cible == "stable"
            else {
                "available": False,
                "configured": False,
                "enabled": False,
            }
        )
        # Service de connexion et applications : etat reel, pour le
        # recapitulatif du mode simple. Une lecture en echec ne casse pas le
        # plan : elle dit simplement « pas encore pret ».
        kc = {}
        try:
            kc = self.keycloak_state() or {}
        except Exception as exc:
            kc = {"ok": False, "error": str(exc)}
        keycloak_ready = bool(kc.get("ok") and kc.get("etat") == "pret")
        keycloak_joignable = None
        if kc.get("ok") is False:
            keycloak_joignable = False
        elif kc.get("etat") == "erreur":
            keycloak_joignable = False
        modele_plan = modes.resoudre(
            env,
            version=canal_cible,
            exposition=exposition,
            connexion="sso" if oidc else "local",
            hote_local=hote_local_plan,
        )
        controles_plan = modes.controler(
            modele_plan,
            keycloak_joignable=keycloak_joignable,
            keycloak_message=str(kc.get("message") or kc.get("error") or ""),
        )
        if oidc and not keycloak_ready and keycloak_joignable is not False:
            controles_plan.append(
                {
                    "code": "keycloak_a_installer",
                    "message": (
                        "Le service de connexion n'est pas encore prêt : il sera "
                        "installé ou démarré quand tu appliqueras ce mode."
                    ),
                    "bloquant": False,
                }
            )
        clefs_apps = (
            tuple(cle for cle in OIDC_REQUIRED if cle.startswith("FABHOME_"))
            if str(kc.get("mode") or "") == "externe"
            else tuple(OIDC_REQUIRED)
        )
        apps_connected = bool(
            oidc and all(str(env.get(cle, "")).strip() for cle in clefs_apps)
        )
        return {
            "ok": True,
            "installed": installe,
            "tls": tls,
            "active": active,
            "actif": actif,
            "canal": canal_cible,
            "canal_label": self._simple_channel_label(canal_cible),
            "channels": channels,
            "env_path": env_path,
            "domaine": str(env.get(adresses.ENV_DOMAINE, "")).strip(),
            "installed_channel": canal_lu,
            "installed_commit": local_commit,
            "beta_commit": beta_commit,
            "beta_running": beta_tourne,
            "state_mismatch": state_mismatch,
            "state_mismatch_message": state_mismatch_message,
            "bascule_incomplete": bool(etat.get("bascule_incomplete")),
            "update_available": bool(
                installe
                and remote_commit
                and local_commit
                and remote_commit != local_commit
            ),
            "remote_error": remote_error,
            "local_seulement": ecart,
            "exposition": exposition,
            "addresses": modele_plan["adresses"],
            "avertissements": [
                p["message"] for p in controles_plan if not p.get("bloquant")
            ],
            "controles": controles_plan,
            "connexion": "sso" if oidc else "local",
            "connexion_suggeree": "sso" if (oidc or not installe) else "local",
            "sso_available": not manquantes,
            "sso_missing": manquantes,
            "keycloak_ready": keycloak_ready,
            "keycloak_etat": str(kc.get("etat") or ""),
            "keycloak_mode": str(kc.get("mode") or "local"),
            "keycloak_message": str(kc.get("message") or kc.get("error") or ""),
            "apps_connected": apps_connected,
            "first_account_ready": keycloak_ready,
            "first_account_username": str(
                kc.get("shared_username") or "admin"
            ),
            "env_error": env_error,
        }

    def simple_install_update(self, exposition, connexion, canal=None, domaine=""):
        """Un seul geste, appliqué à la version choisie uniquement."""
        exposition = str(exposition or "").strip().lower()
        connexion = str(connexion or "").strip().lower()
        domaine = str(domaine or "").strip()
        if exposition not in self.SIMPLE_EXPOSITIONS:
            return {
                "ok": False,
                "titre": "Choix incomplet",
                "message": "Choisis comment la suite est jointe.",
                "action": "Sélectionne une des quatre options, puis réessaie.",
            }
        if connexion not in ("local", "sso"):
            return {
                "ok": False,
                "titre": "Choix incomplet",
                "message": "Choisis comment on se connecte.",
                "action": (
                    "Sélectionne le compte admin local ou « Un compte pour "
                    "tout le monde », puis réessaie."
                ),
            }
        if self._is_local_mode():
            return {
                "ok": False,
                "titre": "Serveur non connecté",
                "message": "La mise en route se fait sur un serveur SSH.",
                "action": "Connecte-toi au serveur, puis réessaie.",
            }
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue):
            return {
                "ok": False,
                "titre": "Serveur non connecté",
                "message": "La connexion au serveur n'est pas ouverte.",
                "action": "Connecte-toi au serveur, puis réessaie.",
            }
        if getattr(self, "_action_running", False):
            return {
                "ok": False,
                "titre": "Action en cours",
                "message": "Une autre action est déjà en cours.",
                "action": "Attends la fin, puis réessaie.",
            }

        try:
            etat = self.beta_status()
        except Exception:
            etat = {}
        canal_cible = self._simple_target_channel(canal, etat or {})
        try:
            env = self._simple_read_env(canal_cible, etat or {})
        except Exception:
            env = {}

        if canal_cible == "beta" and exposition == "https-local":
            return {
                "ok": False,
                "titre": "Option réservée à la stable",
                "message": "Le certificat HTTPS local est réservé à la stable. Pour la bêta, choisis « Nom de domaine ».",
                "action": "Choisis une autre façon de joindre la bêta, puis réessaie.",
            }
        if domaine:
            erreur_domaine = adresses.erreur_domaine(domaine)
            if erreur_domaine:
                return {
                    "ok": False,
                    "titre": "Nom de domaine invalide",
                    "message": erreur_domaine,
                    "action": "Corrige le nom de domaine, puis réessaie.",
                }
            domaine = adresses.normaliser_domaine(domaine)
        if exposition == "domaine" and not (
            domaine or str(env.get(adresses.ENV_DOMAINE, "")).strip()
        ):
            return {
                "ok": False,
                "titre": "Nom de domaine manquant",
                "message": f"Le mode « Nom de domaine » demande un nom public pour {self._simple_channel_label(canal_cible)}.",
                "action": "Écris le nom de domaine (par exemple mawheart.fr ou beta.mawheart.fr), puis réessaie.",
            }

        active = str((etat or {}).get("active_channel") or "").strip().lower()
        if active not in ("stable", "beta"):
            return {
                "ok": False,
                "titre": "Version active inconnue",
                "message": (
                    "Le canal actif n'a pas pu être lu : marqueur et fiche "
                    "d'état absents ou illisibles."
                ),
                "action": "Rafraîchis l'état, puis réessaie.",
            }
        if (
            canal_cible != active
            and (etat or {}).get(f"{canal_cible}_installed")
        ):
            nom = "la bêta" if canal_cible == "beta" else "la stable"
            nom_active = "la bêta" if active == "beta" else "la stable"
            return {
                "ok": False,
                "titre": "Version inactive",
                "message": f"{nom} n'est pas la version active : {nom_active} tourne en ce moment.",
                "action": "Utilise d'abord « Basculer sur la bêta » ou « Revenir à la stable », puis applique les réglages.",
            }

        # « Un compte pour tout le monde » n'est plus refuse quand le service
        # de connexion n'est pas pret : le worker l'installe, le branche et
        # cree (ou reutilise) le premier compte.

        hote_local = self._registration_host_for_server().strip()
        modele = modes.resoudre(
            env,
            version=canal_cible,
            exposition=exposition,
            connexion=connexion,
            domaine=domaine or None,
            hote_local=hote_local,
        )
        keycloak_joignable = None
        keycloak_message = ""
        if connexion == "sso":
            try:
                kc = self.keycloak_state() or {}
            except Exception as exc:
                kc = {"ok": False, "error": str(exc)}
            if kc.get("ok") is False:
                keycloak_joignable = False
            elif kc.get("etat") == "erreur":
                # Docker indisponible ou conteneur en erreur : le mode simple
                # ne peut pas preparer le service tant que ce n'est pas regle.
                keycloak_joignable = False
            keycloak_message = str(kc.get("message") or kc.get("error") or "")
        problemes = modes.controler(
            modele,
            keycloak_joignable=keycloak_joignable,
            keycloak_message=keycloak_message,
        )
        bloquants = [p for p in problemes if p.get("bloquant")]
        if bloquants:
            premier = bloquants[0]
            if premier["code"] == "hote_local_introuvable":
                titre = "Adresse locale introuvable"
                action = (
                    "Vérifie la connexion au serveur, puis réessaie. Si le "
                    "problème revient, règle une adresse IP locale dans "
                    "l'interface avancée."
                )
            elif premier["code"] == "keycloak_injoignable":
                titre = "Service de connexion injoignable"
                action = (
                    "Choisis « Compte admin local », ou vérifie que Docker et "
                    "Keycloak tournent sur le serveur, puis réessaie."
                )
            elif premier["code"] in ("domaine_manquant", "domaine_invalide"):
                titre = (
                    "Nom de domaine manquant"
                    if premier["code"] == "domaine_manquant"
                    else "Nom de domaine invalide"
                )
                action = (
                    "Corrige le nom de domaine (par exemple mawheart.fr ou "
                    "beta.mawheart.fr), puis réessaie."
                )
            elif premier["code"] == "https_local_beta_interdit":
                titre = "Option réservée à la stable"
                action = (
                    "Choisis une autre façon de joindre la bêta, puis réessaie."
                )
            else:
                titre = "Choix incompatibles"
                action = "Corrige les réglages indiqués, puis réessaie."
            return {
                "ok": False,
                "titre": titre,
                "message": premier["message"],
                "action": action,
            }

        self._simple_flow_active = True
        self._run_async(
            "Installer / mettre à jour",
            lambda: self._simple_install_update_worker(
                exposition, connexion, canal_cible, domaine
            ),
        )
        return {"ok": True, "started": True}

    def _simple_switch_verifier(self, canal):
        """Contrôles communs avant aperçu et exécution d'une bascule."""
        cible = self._simple_canal_demande(canal)
        if not cible:
            return None, None, None, {
                "ok": False,
                "titre": "Choix incomplet",
                "message": "Choisis la stable ou la bêta.",
                "action": "Sélectionne une version, puis réessaie.",
            }
        if self._is_local_mode():
            return None, None, None, {
                "ok": False,
                "titre": "Serveur non connecté",
                "message": "La bascule se fait sur un serveur SSH.",
                "action": "Connecte-toi au serveur, puis réessaie.",
            }
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue):
            return None, None, None, {
                "ok": False,
                "titre": "Serveur non connecté",
                "message": "La connexion au serveur n'est pas ouverte.",
                "action": "Connecte-toi au serveur, puis réessaie.",
            }
        try:
            etat = self.beta_status()
        except Exception as exc:
            return None, None, None, {
                "ok": False,
                "titre": "État du serveur illisible",
                "message": str(exc),
                "action": "Réessaie dans un instant.",
            }
        if etat.get("error"):
            return None, None, None, {
                "ok": False,
                "titre": "État du serveur illisible",
                "message": str(etat["error"]),
                "action": "Réessaie dans un instant.",
            }
        if not etat.get(f"{cible}_installed"):
            return None, None, None, {
                "ok": False,
                "titre": "Version non installée",
                "message": f"{self._simple_channel_label(cible)} n'est pas installée sur ce serveur.",
                "action": "Installe-la d'abord avec le bouton de mise en route.",
            }
        active = str(etat.get("active_channel") or "").strip().lower()
        if active not in ("stable", "beta"):
            return None, None, None, {
                "ok": False,
                "titre": "Version active inconnue",
                "message": (
                    "Le canal actif n'a pas pu être lu : marqueur et fiche "
                    "d'état absents ou illisibles."
                ),
                "action": "Rafraîchis l'état, puis réessaie.",
            }
        if active == cible:
            return None, None, None, {
                "ok": False,
                "titre": "Version déjà active",
                "message": f"{self._simple_channel_label(cible)} est déjà la version active.",
                "action": "Choisis l'autre version pour basculer.",
            }
        if self._action_running:
            return None, None, None, {
                "ok": False,
                "titre": "Action en cours",
                "message": "Une autre action est déjà en cours.",
                "action": "Attends la fin, puis réessaie.",
            }
        return cible, etat, active, None

    def simple_switch_preview(self, canal):
        """Contrôle en lecture seule avant confirmation : versions, bases, sauvegarde."""
        cible, etat, active, erreur = self._simple_switch_verifier(canal)
        if erreur:
            return erreur
        if self._action_running:
            return {
                "ok": False,
                "titre": "Action en cours",
                "message": "Une autre action est déjà en cours.",
                "action": "Attends la fin, puis réessaie.",
            }
        sauvegarde = (
            "Les deux versions seront sauvegardées automatiquement avant tout changement."
        )
        if etat.get("bascule_incomplete"):
            return {
                "ok": True,
                "source": active,
                "cible": cible,
                "reparation_requise": True,
                "versions": [],
                "bases": [],
                "messages": [
                    "Une bascule interrompue sera d'abord annulée proprement, "
                    "puis les contrôles seront refaits avant de changer de version."
                ],
                "sauvegarde": sauvegarde,
            }
        source = active
        dossier_stable = str(etat.get("stable_dir") or "").strip()
        dossier_beta = str(etat.get("beta_dir") or "").strip()
        if not dossier_stable or not dossier_beta:
            return {
                "ok": False,
                "titre": "Dossiers illisibles",
                "message": "Les dossiers stable et bêta n'ont pas pu être lus.",
                "action": "Rafraîchis l'état, puis réessaie.",
            }
        try:
            self._require_connection()
            home = self._exec_remote_simple("echo $HOME").strip().rstrip("/")
            racine_etat = f"{home}/.fabsuite-bascule"
            marqueur = f"{home}/{modes.FICHIER_MARQUEUR_CANAL}"
            fiche = f"{home}/{modes.FICHIER_FICHE_INSTALLATION}"
            self._beta_remote_script()
            remote_dir = self._ensure_remote_helper_ready()
            self._upload_bascule_modules(remote_dir)
            env_stable = self._simple_env_path("stable", etat)
            env_beta = self._simple_env_path("beta", etat)
            dossiers = {"stable": dossier_stable, "beta": dossier_beta}
            envs = {"stable": env_stable, "beta": env_beta}
            commande = (
                f"cd {shlex.quote(remote_dir)} && NON_INTERACTIVE=1 "
                f"python3 {shlex.quote(remote_dir + '/' + modes.SCRIPT_BASCULE)} preflight "
                f"--source {source} --cible {cible} "
                f"--dossier-source {shlex.quote(dossiers[source])} "
                f"--dossier-cible {shlex.quote(dossiers[cible])} "
                f"--env-source {shlex.quote(envs[source])} "
                f"--env-cible {shlex.quote(envs[cible])} "
                f"--scripts-dir {shlex.quote(remote_dir)} "
                f"--marqueur {shlex.quote(marqueur)} "
                f"--fiche {shlex.quote(fiche)} "
                f"--racine-etat {shlex.quote(racine_etat)}"
            )
            commande = self._docker_distant(commande)
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=180, log_output=False
            )
        except Exception as exc:
            return {
                "ok": False,
                "titre": "Contrôle impossible",
                "message": str(exc),
                "action": "Vérifie la connexion au serveur, puis relance « Changer de version ». Rien n'a été modifié.",
            }
        resultat = self._resultat_bascule(sortie, code)
        apercu = self._simple_switch_preview_data(resultat, source, cible)
        if not resultat.get("ok"):
            erreurs = [str(e) for e in (resultat.get("errors") or []) if str(e).strip()]
            message = " ".join(erreurs[:3]) or str(
                resultat.get("message") or "Le contrôle avant bascule a échoué."
            )
            return {
                "ok": False,
                "titre": "Changement refusé avant la bascule",
                "message": message,
                "action": (
                    "Corrige le problème indiqué, puis relance « Changer de version ». "
                    "Rien n'a été modifié."
                ),
                "errors": erreurs,
                "preflight": apercu,
            }
        apercu["ok"] = True
        apercu["source"] = source
        apercu["cible"] = cible
        return apercu

    @staticmethod
    def _simple_switch_preview_data(resultat, source, cible):
        """Traduit le JSON de preflight en lignes simples pour la confirmation."""
        apps = resultat.get("apps") or {}
        changements = resultat.get("changements") or {}
        donnees_info = changements.get("donnees") or {}
        donnees_messages = [
            str(m)
            for m in (donnees_info.get("messages") or [])
            if str(m).strip()
        ]
        sauvegarde = resultat.get("sauvegarde") or changements.get("sauvegarde") or {}
        messages_sauvegarde = str(
            sauvegarde.get("message")
            or "Les deux versions seront sauvegardées automatiquement avant tout changement."
        )
        versions = []
        bases = []
        for app in modes.APP_IDS:
            info = apps.get(app) or {}
            if not info:
                continue
            libelle = modes.APP_LABELS.get(app, app)
            source_version = str(info.get("version_source") or "").strip()
            cible_version = str(info.get("version_cible") or "").strip()
            if source_version or cible_version:
                versions.append(
                    {
                        "app": libelle,
                        "source": source_version or "non lue",
                        "cible": cible_version or "non lue",
                    }
                )
            else:
                versions.append(
                    {
                        "app": libelle,
                        "source": f"schéma {info.get('schema_source', 'inconnu')}",
                        "cible": f"schéma {info.get('schema_cible', 'inconnu')}",
                    }
                )
            etat = str(info.get("etat_bases") or "inconnu")
            raisons = list(info.get("structure_raisons") or [])
            if not info.get("structure_ok", True) or etat == "incompatible":
                etat_gui = "incompatible"
                detail = "; ".join(raisons[:2]) or "structure différente"
                message = f"Incompatible : {detail}"
            elif etat == "mise_a_jour":
                etat_gui = "mise_a_jour"
                message = (
                    f"Compatible : mise à jour du schéma "
                    f"{info.get('schema_source', '?')} vers "
                    f"{info.get('schema_cible', '?')} au démarrage de la cible"
                )
            elif etat == "compatible":
                etat_gui = "compatible"
                message = "Compatible : aucune mise à jour de la base prévue"
            else:
                etat_gui = "inconnu"
                message = "Compatibilité non vérifiée avant la bascule"
            bases.append(
                {
                    "app": libelle,
                    "etat": etat_gui,
                    "compatible": etat_gui in ("compatible", "mise_a_jour"),
                    "message": message,
                    "ecriture": str(info.get("ecriture") or ""),
                }
            )
        espace = changements.get("espace_disque") or {}
        espace_message = str(espace.get("message") or "").strip()
        fusion_proposee = bool(donnees_info.get("fusion_proposee"))
        ecarts = []
        for app_info in (donnees_info.get("apps") or {}).values():
            for ecart in app_info.get("ecarts") or []:
                if isinstance(ecart, dict):
                    ecarts.append(dict(ecart))
        return {
            "versions": versions,
            "bases": bases,
            "donnees": donnees_messages,
            "ecarts": ecarts,
            "fusion_proposee": fusion_proposee,
            "donnees_bloquees": False,
            "messages": [str(m) for m in (resultat.get("errors") or [])]
            + [str(m) for m in (resultat.get("avertissements") or [])],
            "espace_disque": espace_message,
            "sauvegarde": messages_sauvegarde,
            "sauvegarde_prevue": True,
        }

    def simple_switch(self, canal, fusionner=False):
        """Bascule stable <-> bêta depuis le mode simple, sans perte."""
        cible, etat, active, erreur = self._simple_switch_verifier(canal)
        if erreur:
            return erreur
        self._simple_flow_active = True
        self._run_async(
            "Changer de version",
            lambda: self._simple_switch_worker(cible, bool(fusionner)),
        )
        return {"ok": True, "started": True}

    def choose_tls_file(self, kind):
        """Ouvre le selecteur de fichier du poste pour un certificat ou sa cle."""
        genre = "key" if str(kind or "") == "key" else "cert"
        titre = (
            "Choisir la clé privée du certificat"
            if genre == "key"
            else "Choisir le certificat (PEM)"
        )
        try:
            import tkinter
            from tkinter import filedialog

            fenetre = tkinter.Tk()
            fenetre.withdraw()
            try:
                fenetre.attributes("-topmost", True)
            except Exception:
                pass
            chemin = filedialog.askopenfilename(
                parent=fenetre,
                title=titre,
                filetypes=[
                    ("Certificat ou clé PEM", "*.pem *.crt *.cer *.key"),
                    ("Tous les fichiers", "*.*"),
                ],
            )
            fenetre.destroy()
            return {"path": chemin} if chemin else {"cancelled": True}
        except Exception as exc:
            return {
                "error": "Le sélecteur de fichier n'a pas pu s'ouvrir "
                f"({exc}). Saisis le chemin complet dans le champ."
            }

    def import_tls_certificate(self, cert_path, key_path):
        """Envoie un certificat et sa cle, sans jamais lire ni afficher la cle."""
        if self._is_local_mode():
            return {"ok": False, "error": "Disponible uniquement en mode Serveur SSH."}
        cert = str(cert_path or "").strip()
        key = str(key_path or "").strip()
        if not cert or not key:
            return {
                "ok": False,
                "error": "Choisis le certificat et sa clé privée.",
            }
        for libelle, chemin in (("certificat", cert), ("clé privée", key)):
            if not os.path.isfile(chemin):
                return {
                    "ok": False,
                    "error": f"Le fichier {libelle} est introuvable : {chemin}",
                }
            if os.path.getsize(chemin) > 1024 * 1024:
                return {
                    "ok": False,
                    "error": f"Le fichier {libelle} dépasse 1 Mo. Vérifie le fichier choisi.",
                }
        try:
            self._require_connection()
            remote_dir = self._resolve_remote_dir()
            jeton = os.urandom(6).hex()
            temp_cert = f"{remote_dir}/.tls-import-{jeton}.crt"
            temp_key = f"{remote_dir}/.tls-import-{jeton}.key"
            self._exec_remote_simple(f"mkdir -p {shlex.quote(remote_dir)}")
            sftp = self._open_sftp()
            try:
                sftp.put(cert, temp_cert)
                sftp.put(key, temp_key)
            finally:
                self._close_sftp(sftp)
            self._exec_remote_simple(
                "chmod 0600 "
                + shlex.quote(temp_cert)
                + " "
                + shlex.quote(temp_key)
            )
            try:
                code, sortie = self._run_helper_action_capture(
                    "import-tls-certificate",
                    extra_args=[
                        "--cert-source",
                        temp_cert,
                        "--key-source",
                        temp_key,
                    ],
                    timeout_sec=120,
                )
            finally:
                self._exec_remote_simple(
                    "rm -f " + shlex.quote(temp_cert) + " " + shlex.quote(temp_key)
                )
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            return {
                "ok": False,
                "error": f"L'envoi du certificat a échoué : {str(exc)[:200]}",
            }
        if code != 0:
            detail = self._helper_error_detail(sortie, "[https-local] ERROR:")
            return {
                "ok": False,
                "error": detail
                or "Le certificat et sa clé n'ont pas pu être installés. "
                "Vérifie que les deux fichiers vont ensemble.",
            }
        valeurs = self._parse_key_values(sortie, "[https-local] ")
        resultat = self.health_save_env(
            {
                EXPOSITION_KEY: "https-local",
                adresses.ENV_DOMAINE: "",
                modes.ENV_TLS_CERT_FILE: modes.CHEMIN_CERT_LOCAL,
                modes.ENV_TLS_KEY_FILE: modes.CHEMIN_KEY_LOCAL,
            }
        )
        if resultat.get("error"):
            return {"ok": False, "error": resultat["error"]}
        try:
            message, action = self._simple_enable_https_local()
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc)
                or "Le certificat est installé, mais Caddy n'a pas démarré.",
            }
        return {
            "ok": True,
            "message": message,
            "action": action,
            "fingerprint": valeurs.get("fingerprint", ""),
            "names": valeurs.get("names", ""),
        }

    def _simple_enable_https_local(self):
        """Fabrique le certificat et demarre Caddy, sans redemarrer les apps."""
        hote = (
            self._registration_host_for_server()
            or self.state.get("host", "")
        ).strip()
        args = ["--host", hote] if hote else []
        try:
            code, sortie = self._run_helper_action_capture(
                "enable-https-local", extra_args=args, timeout_sec=300
            )
        except (NonConnecte, ConnexionSSHPerdue, SudoMotDePasseRefuse):
            raise
        except Exception as exc:
            raise RuntimeError(f"certificat local : {exc}") from exc
        if code != 0:
            detail = self._helper_error_detail(
                sortie, "[https-local] ERROR:"
            )
            raise RuntimeError(
                detail
                or "Le certificat local n'a pas pu être installé. "
                f"Vérifie que les ports {modes.plage_ports_tls()} sont libres."
            )
        etat = self._parse_https_local_status(sortie)
        if not etat.get("configured"):
            raise RuntimeError(
                etat.get("error")
                or "Le certificat local n'a pas été fabriqué. Réessaie."
            )
        if etat.get("mode") == "custom":
            message = (
                "Le certificat fourni par l'établissement est installé et "
                "Caddy l'utilise. Les adresses HTTPS sont affichées ci-dessous."
            )
        else:
            message = (
                "Le certificat local est prêt pour localhost, l'adresse IP et le "
                "nom du serveur. Les adresses HTTPS sont affichées ci-dessous."
            )
        if MESSAGE_SUDO_COMPTE_REUSSI in (sortie or ""):
            message += " " + MESSAGE_SUDO_COMPTE_REUSSI
        action = ""
        if not etat.get("timer"):
            if PHRASE_SUDO_CHAMP_AVANCE in (sortie or ""):
                refus = ""
                for motif in (
                    MESSAGE_SUDO_REFUSE_COMPTE,
                    MESSAGE_SUDO_REFUSE,
                    MESSAGE_SUDO_REQUIS,
                ):
                    if motif in (sortie or ""):
                        refus = motif.replace(PHRASE_SUDO_CHAMP_AVANCE, "").strip()
                        break
                message += " " + refus if refus else ""
                message += " Le certificat reste valable un an."
                action = PHRASE_SUDO_CHAMP_AVANCE
            else:
                message += (
                    " Le renouvellement automatique n'est pas encore armé : "
                    "le certificat reste valable un an."
                )
                action = (
                    "Ajoute le mot de passe administrateur dans les options "
                    "avancées, puis clique de nouveau sur Appliquer les choix."
                )
        return message, action

    def _simple_keycloak_app_env(self, canal, issuer, apps):
        """Branche les cinq apps sur Keycloak, dans l'environnement du canal choisi.

        Pour la bêta, le module Keycloak partagé écrit ses secrets uniquement
        dans `~/fablab-suite-beta/.env` et ajoute ses URL de retour aux clients
        sans retirer celles de la stable.
        """
        if canal != "beta":
            return self.keycloak_action(
                "app_env", {"issuer": issuer, "apps": apps}
            ) or {}
        try:
            self._require_connection()
            etat = self.beta_status()
            remote_dir = self._ensure_remote_helper_ready()
            for local_name, remote_rel, label in (
                (
                    modes.SCRIPT_KEYCLOAK,
                    modes.SCRIPT_KEYCLOAK,
                    "Module Keycloak",
                ),
                (
                    modes.SCRIPT_MODES,
                    modes.SCRIPT_MODES,
                    "Module des modes",
                ),
                (
                    modes.SCRIPT_ADRESSES,
                    modes.SCRIPT_ADRESSES,
                    "Adresses publiques",
                ),
                (
                    f"keycloak/{COMPOSE_KEYCLOAK_FILE}",
                    f"keycloak/{COMPOSE_KEYCLOAK_FILE}",
                    "Compose Keycloak",
                ),
            ):
                local_kc = self._resolve_local_installer_file(local_name)
                if local_kc.exists():
                    self._upload_module(local_name, f"{remote_dir}/{remote_rel}", label)
            env_beta = self._simple_env_path("beta", etat)
            dossier_stable = str(etat.get("stable_dir") or "").strip()
            base = f"{dossier_stable}/keycloak" if dossier_stable else f"{self._resolve_remote_dir()}/keycloak"
            script = f"{remote_dir}/{modes.SCRIPT_KEYCLOAK}"
            commande = (
                f"cd {shlex.quote(remote_dir)} && python3 {shlex.quote(script)} "
                f"--base {shlex.quote(base)} --env-file {shlex.quote(env_beta)} "
                f"app-env --issuer {shlex.quote(issuer)} "
                f"--apps {shlex.quote(','.join(apps))}"
            )
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=HELPER_TIMEOUTS.get("keycloak-app-env", 120), log_output=False
            )
            reponse = self._parse_keycloak_output(sortie, code)
            if isinstance(reponse, dict):
                reponse["command"] = commande
            return reponse
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _simple_beta_action(self, action, timeout_sec=300):
        """Lance une action de `fabsuite_beta.sh` (start, stop, backup)."""
        script = self._beta_remote_script()
        code, sortie = self._beta_run(script, action, timeout_sec=timeout_sec)
        if code != 0:
            raise RuntimeError(
                self._beta_echec_texte(sortie)
                if hasattr(self, "_beta_echec_texte")
                else (sortie or "").strip()[:300]
            )
        return sortie

    def _simple_preparer_connexion(self, canal="stable"):
        """Prépare le service de connexion et branche les cinq applications.

        Enchaînement : état réel, installation ou démarrage ou réparation,
        branchement des applications, redémarrage. Rend le premier compte,
        avec son mot de passe seulement s'il vient d'être créé (affiché une
        seule fois, jamais journalisé). Les erreurs sont traduites en phrase
        simple, sans jargon ; le détail brut reste dans le journal.
        """
        self._simple_progress(
            62, "On prépare le service de connexion…", "connexion"
        )
        try:
            kc = self.keycloak_state() or {}
        except Exception as exc:
            kc = {"ok": False, "error": str(exc)}
        pret = bool(kc.get("ok") and kc.get("etat") == "pret")
        mot_de_passe = ""
        etat = str(kc.get("etat") or "").strip().lower()
        if not pret:
            if not bool(kc.get("installe")):
                action = "install"
                libelle = "installation"
            elif etat == "arrete":
                action = "start"
                libelle = "démarrage"
            else:
                action = "repair"
                libelle = "réparation"
            reponse = self.keycloak_action(action) or {}
            if not reponse.get("ok"):
                detail = str(reponse.get("error") or "")
                if detail:
                    self._log("[connexion] " + detail[:300])
                raise RuntimeError(
                    "Le service de connexion n'a pas pu être préparé "
                    f"(étape : {libelle})."
                )
            if action == "install":
                mot_de_passe = str(reponse.get("password") or "")
            try:
                kc = self.keycloak_state() or {}
            except Exception as exc:
                kc = {"ok": False, "error": str(exc)}
            if not (kc.get("ok") and kc.get("etat") == "pret"):
                detail = str(kc.get("message") or kc.get("error") or "")
                if detail:
                    self._log("[connexion] " + detail[:300])
                raise RuntimeError(
                    "Le service de connexion n'est pas prêt après l'étape : "
                    f"{libelle}."
                )
        mode_externe = str(kc.get("mode") or "") == "externe"
        apps = ["fabhome"] if mode_externe else list(modes.APP_IDS)
        # L'émetteur résolu par le backend suit le domaine public réglé ;
        # l'émetteur local n'est qu'un repli quand aucun émetteur n'est réglé.
        issuer_choisi = (
            str(kc.get("issuer") or "").strip()
            or str(kc.get("issuer_local") or "").strip()
        )
        try:
            env_connexion = self._simple_read_env(canal)
        except Exception:
            env_connexion = {}
        if not issuer_choisi:
            issuer_choisi = str(
                env_connexion.get(modes.ENV_OIDC_ISSUER) or ""
            ).strip()
        if not issuer_choisi:
            raise RuntimeError(
                "Le service de connexion n'a pas donné son adresse aux applications."
            )
        hote_local = self._registration_host_for_server().strip()
        modele_connexion = modes.resoudre(
            env_connexion,
            version=canal,
            connexion="sso",
            issuer=issuer_choisi,
            hote_local=hote_local,
        )
        issuer = modele_connexion["emetteur_keycloak"]
        bloquants = [
            p
            for p in modele_connexion["problemes"]
            if p.get("bloquant") and p.get("code") != "hote_local_introuvable"
        ]
        if bloquants:
            raise RuntimeError(bloquants[0]["message"])
        self._simple_progress(
            74,
            "On relie les applications au service de connexion…",
            "applications",
        )
        reponse = self._simple_keycloak_app_env(canal, issuer, apps) or {}
        if not reponse.get("ok"):
            detail = str(reponse.get("error") or "")
            if detail:
                self._log("[connexion] " + detail[:300])
            raise RuntimeError(
                "Les applications n'ont pas pu être reliées au service de connexion."
            )
        clefs = (
            tuple(cle for cle in OIDC_REQUIRED if cle.startswith("FABHOME_"))
            if mode_externe
            else tuple(OIDC_REQUIRED)
        )
        try:
            env = self._simple_read_env(canal)
        except Exception:
            env = {}
        if not (
            str(env.get(modes.ENV_OIDC_ENABLED, "")).strip().lower()
            in ("1", "true", "yes", "on")
            and all(str(env.get(cle, "")).strip() for cle in clefs)
        ):
            raise RuntimeError(
                "Les applications ne sont pas encore reliées au service de "
                "connexion."
            )
        self._simple_progress(
            84,
            f"On redémarre les applications de la {'bêta' if canal == 'beta' else 'stable'} pour activer le compte unique…",
            "redemarrage",
        )
        if canal == "beta":
            self._simple_beta_action("start", timeout_sec=300)
        else:
            self._run_operation_via_core(Operation.RESTART)
        compte_existant = not mot_de_passe
        username = str(kc.get("shared_username") or "admin") or "admin"
        compte = {"utilisateur": username, "nouveau": not compte_existant}
        resume = (
            "La connexion est prête : les cinq applications partagent le "
            f"compte « {username} »."
        )
        if mot_de_passe:
            compte["mot_de_passe"] = mot_de_passe
            resume += (
                " Le mot de passe de ce premier compte est affiché ci-dessous, "
                "une seule fois : note-le maintenant."
            )
        else:
            resume += (
                " Le compte existant est conservé : utilise son mot de passe "
                "habituel."
            )
        return {"resume": resume, "compte": compte}

    def _simple_verifier_maj(self, canal, dossier, etat, exiger_donnees=True):
        """Vérifie après mise à jour : apps, versions et bases non vides."""
        try:
            remote_dir = self._ensure_remote_helper_ready()
            env_path = self._simple_env_path(canal, etat)
            self._ensure_remote_demarrage_module(remote_dir)
            module = f"{str(remote_dir).rstrip('/')}/{modes.SCRIPT_DEMARRAGE}"
            commande = (
                f"python3 {shlex.quote(module)} --json --timeout 4 "
                f"--env-file {shlex.quote(env_path)}"
            )
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=120, log_output=False
            )
            rapport = None
            for ligne in reversed((sortie or "").splitlines()):
                ligne = ligne.strip()
                if not ligne.startswith("{"):
                    continue
                try:
                    element = json.loads(ligne)
                except ValueError:
                    continue
                if isinstance(element, dict):
                    rapport = element
                    break
            details = []
            if rapport is None or code not in (0, 1):
                details.append(
                    (sortie or f"lecture impossible (code {code})").strip()[:200]
                )
            else:
                for canal_rap in rapport.get("channels") or []:
                    for app in canal_rap.get("apps") or []:
                        if str(app.get("state") or "") == "ok":
                            continue
                        libelle = str(app.get("label") or app.get("id") or "application")
                        raison = str(
                            app.get("cause") or app.get("detail") or "contrôle en échec"
                        )
                        details.append(f"{libelle} : {raison}")
                if str(rapport.get("state") or "") != "ok" and not details:
                    details.append(
                        str(rapport.get("summary") or "démarrage non conforme")
                    )
            try:
                script_emp = self._ensure_remote_empreintes_module(
                    remote_dir, dossier
                )
                commande_bases = (
                    f"python3 {shlex.quote(script_emp)} relever "
                    f"--install-dir {shlex.quote(str(dossier))} "
                    f"--env-file {shlex.quote(env_path)} --sortie -"
                )
                code_bases, sortie_bases = self._exec_remote_capture(
                    commande_bases, timeout_sec=120, log_output=False
                )
                donnees_bases = None
                if code_bases in (0, 1):
                    try:
                        donnees_bases = json.loads(sortie_bases or "")
                    except ValueError:
                        donnees_bases = None
                if not isinstance(donnees_bases, dict):
                    details.append(
                        "Bases non vérifiées : "
                        + (sortie_bases or f"lecture impossible (code {code_bases})")
                        .strip()[:160]
                    )
                else:
                    bases = donnees_bases.get("bases") or {}
                    if not bases:
                        details.append(
                            "Aucune base de données SQLite lue dans cette installation."
                        )
                    for cle_base, base in sorted(bases.items()):
                        if str(base.get("integrite") or "") != "ok":
                            details.append(
                                f"{cle_base} : intégrité SQLite en échec "
                                f"({base.get('integrite')})"
                            )
                        total = sum(
                            int(table.get("lignes") or 0)
                            for table in (base.get("tables") or {}).values()
                        )
                        if exiger_donnees and total == 0:
                            details.append(
                                f"{cle_base} : base vide (0 ligne dans ses tables)"
                            )
            except Exception as exc:
                details.append(f"Bases non vérifiées ({exc})")
            if details:
                message = (
                    f"La vérification après mise à jour a trouvé "
                    f"{len(details)} problème(s) : " + " ".join(details[:6])
                )
                return {
                    "ok": False,
                    "titre": "Vérification après mise à jour en échec",
                    "message": message,
                    "details": details,
                    "action": (
                        "Ouvre le journal pour le détail, corrige le problème indiqué, "
                        "puis relance l'installation ou la mise à jour."
                    ),
                }
            return {
                "ok": True,
                "titre": "Vérification réussie",
                "message": "Les cinq applications répondent avec la bonne version et les bases sont saines.",
                "details": [],
                "action": "",
            }
        except Exception as exc:
            message = f"Vérification après mise à jour impossible : {exc}"
            return {
                "ok": False,
                "titre": "Vérification après mise à jour impossible",
                "message": message,
                "details": [str(exc)],
                "action": (
                    "Vérifie la connexion au serveur et le journal, puis relance l'action."
                ),
            }

    def _simple_install_update_worker(self, exposition, connexion, canal=None, domaine=""):
        """Ordre impose : choix, fichiers, audit, puis install ou update.

        Toutes les écritures et actions visent le canal choisi. L'autre canal
        n'est ni modifié ni redémarré.
        """
        try:
            etat = self.beta_status()
            if etat.get("error"):
                raise RuntimeError(etat["error"])
            actif = self._simple_target_channel(canal, etat)
            est_beta = actif == "beta"
            canal_explicite = bool(self._simple_canal_demande(canal))
            libelle_canal = "la bêta" if est_beta else "la stable"

            def sauver(valeurs):
                if est_beta and canal_explicite:
                    return self.health_save_env(valeurs, actif)
                return self.health_save_env(valeurs)
            self._simple_progress(4, "On enregistre vos choix…", "choix")
            env_avant = {}
            try:
                env_avant = self._simple_read_env(actif, etat)
            except Exception:
                pass
            exposition_avant, _ = deduce_exposition(env_avant)
            oidc_avant = str(
                env_avant.get(modes.ENV_OIDC_ENABLED, "")
            ).strip().lower() in ("1", "true", "yes", "on")

            hote_local = self._registration_host_for_server().strip()
            modele = modes.resoudre(
                env_avant,
                version=actif,
                exposition=exposition,
                connexion=connexion,
                domaine=domaine or None,
                hote_local=hote_local,
            )
            valeurs = modes.valeurs_env_gui(modele)
            resultat = sauver(valeurs)
            if resultat.get("error"):
                raise RuntimeError(resultat["error"])

            self._simple_progress(
                14, "On envoie les fichiers d'installation…", "fichiers"
            )
            self._action_upload_files_worker()

            self._simple_progress(32, "On vérifie le serveur…", "audit")
            self._audit_worker()

            installe = bool(etat.get(f"{actif}_installed"))
            # Ecart avec la branche distante : un fetch explicite, uniquement
            # ici (une mise a jour), pour que la lecture d'etat reste sans
            # ecriture. Sans lecture, l'ecart est inconnu : on ne dit pas « a
            # jour » et l'update part, `bootstrap_repo` tranche.
            verif = {"ecart": None, "erreur": ""}
            if installe:
                dossier = (
                    (etat.get("beta_dir") or "").strip()
                    if actif == "beta"
                    else str(etat.get("stable_dir") or "").strip()
                )
                branche = (
                    "beta"
                    if actif == "beta"
                    else (str(env_avant.get("GIT_BRANCH", "")).strip() or "main")
                )
                self._simple_progress(
                    40, "On vérifie la version disponible…", "version"
                )
                if dossier:
                    verif = self._ecart_avec_origine(dossier, branche)
                    if verif.get("erreur"):
                        self._log("Vérification de version : " + verif["erreur"])
                else:
                    verif = {
                        "branche": branche,
                        "ecart": None,
                        "installe_commit": "",
                        "installe_date": "",
                        "disponible_commit": "",
                        "disponible_date": "",
                        "erreur": "Le dossier de la suite n'a pas pu être lu.",
                    }
                    self._log("Vérification de version : " + verif["erreur"])
            ecart = verif.get("ecart")
            reperes = marqueurs_version(verif)
            # Une beta qui tourne n'est pas la suite installee : sans cette
            # phrase, « deja a jour » parle d'une autre version que celle du
            # dossier de la suite.
            note_beta = self._note_beta_a_cote(etat, actif)
            domaine_change = bool(
                exposition == "domaine"
                and domaine
                and domaine != str(env_avant.get(adresses.ENV_DOMAINE, "")).strip()
            )
            choix_change = (
                (exposition != exposition_avant)
                or ((connexion == "sso") != oidc_avant)
                or domaine_change
            )

            if not installe:
                self._simple_progress(50, f"On installe {'la bêta' if est_beta else 'la suite'}…", "suite")
                if est_beta:
                    self._install_beta_worker()
                    if canal_explicite and not getattr(self, "_beta_install_ok", False):
                        raise RuntimeError("La bêta n'a pas pu être installée.")
                    resultat = sauver(valeurs)
                    if resultat.get("error"):
                        raise RuntimeError(resultat["error"])
                else:
                    self._install_worker()
                resume = f"{'La bêta est installée' if est_beta else 'La suite est installée'}."
            elif ecart != 0:
                self._simple_progress(50, f"On met à jour {'la bêta' if est_beta else 'la suite'}…", "suite")
                if est_beta:
                    self._install_beta_worker()
                    if canal_explicite and not getattr(self, "_beta_install_ok", False):
                        raise RuntimeError("La bêta n'a pas pu être mise à jour.")
                    # La mise à jour régénère l'environnement : on remet les
                    # réglages choisis pour la bêta (domaine, exposition, SSO).
                    resultat = sauver(valeurs)
                    if resultat.get("error"):
                        raise RuntimeError(resultat["error"])
                else:
                    self._update_worker()
                if ecart is None:
                    resume = (
                        f"{'La bêta' if est_beta else 'La suite'} a été mise à jour. La version disponible "
                        "n'a pas pu être lue avant la mise à jour."
                    )
                else:
                    resume = f"{'La bêta' if est_beta else 'La suite'} a été mise à jour."
                    if reperes:
                        resume += f" Avant : {reperes}."
                if note_beta and not est_beta:
                    resume += " " + note_beta
            else:
                self._simple_progress(50, f"{'La bêta' if est_beta else 'La suite'} est déjà à jour.", "suite")
                resume = f"{'La bêta' if est_beta else 'La suite'} était déjà à jour."
                if reperes:
                    resume = (
                        f"{'La bêta' if est_beta else 'La suite'} est déjà à jour. "
                        + _premiere_majuscule(reperes)
                        + "."
                    )
                if note_beta and not est_beta:
                    resume += " " + note_beta
                if choix_change and connexion != "sso":
                    # Le choix « Un compte pour tout le monde » redémarre
                    # juste après, dans la préparation de la connexion :
                    # inutile de redémarrer deux fois.
                    self._simple_progress(
                        78,
                        f"On redémarre les applications de {libelle_canal} pour appliquer vos choix…",
                        "redemarrage",
                    )
                    if est_beta:
                        self._simple_beta_action("start", timeout_sec=300)
                    else:
                        self._run_operation_via_core(Operation.RESTART)
                    resume = "Vos choix sont appliqués."

            etat_verif = etat
            try:
                etat_relu = self.beta_status()
                if isinstance(etat_relu, dict) and not etat_relu.get("error"):
                    etat_verif = etat_relu
            except Exception:
                pass
            dossier_installe = (
                (etat_verif.get("beta_dir") or "").strip()
                if est_beta
                else str(etat_verif.get("stable_dir") or "").strip()
            )
            self._simple_progress(
                72,
                f"On vérifie les applications et les bases de {libelle_canal}…",
                "verification",
            )
            verification_maj = self._simple_verifier_maj(
                actif, dossier_installe, etat_verif, exiger_donnees=bool(installe)
            )
            if not verification_maj.get("ok"):
                details = verification_maj.get("details") or []
                message = str(
                    verification_maj.get("message")
                    or "La vérification après mise à jour a échoué."
                )
                if details:
                    self._log(
                        "Vérification après mise à jour : "
                        + " | ".join(str(d) for d in details)
                    )
                    visibles = [str(d) for d in details[:6]]
                    if not all(d in message for d in visibles):
                        message += " Détail : " + " ".join(
                            f"• {d}" for d in visibles
                        )
                self._simple_progress(100, "La vérification a échoué.", "fin")
                self._simple_done(
                    False,
                    str(
                        verification_maj.get("titre")
                        or "Vérification après mise à jour en échec"
                    ),
                    message,
                    str(
                        verification_maj.get("action")
                        or "Ouvre le journal pour le détail, puis relance l'action."
                    ),
                )
                return

            compte = {}
            if connexion == "sso":
                if est_beta and canal_explicite:
                    resultat_connexion = self._simple_preparer_connexion(actif)
                else:
                    resultat_connexion = self._simple_preparer_connexion()
                resume += " " + resultat_connexion["resume"]
                compte = resultat_connexion["compte"]

            action = ""
            if exposition == "https-local" and not est_beta:
                self._simple_progress(
                    88,
                    "On fabrique le certificat local et on l'installe…",
                    "certificat",
                )
                message, action = self._simple_enable_https_local()
                resume += " " + message
            elif exposition_avant == "https-local" and not est_beta:
                # Retour a HTTP : Caddy s'arrete, les ports HTTP restent ouverts.
                try:
                    self._run_helper_action_capture(
                        "disable-https-local", timeout_sec=120
                    )
                except Exception as exc:
                    self._log(
                        "[https-local] arret de Caddy non confirme : "
                        + str(exc)[:160]
                    )

            if not installe and connexion == "local":
                resume += (
                    " Prochaine étape : ouvre FabHome et connecte-toi avec ton "
                    "compte Keycloak. Si Keycloak n'est pas encore prêt, "
                    "utilise le compte de secours local réglé dans le lanceur."
                )

            resume += f" Réglages appliqués à {libelle_canal} uniquement."
            self._simple_progress(100, "C'est prêt.", "fin")
            self._simple_done(True, "C'est prêt", resume, action, compte=compte)
        except Exception as exc:
            message, action = self._simple_failure(exc)
            self._simple_done(False, "L'action n'a pas abouti", message, action)
            raise

    def _upload_bascule_modules(self, remote_dir):
        """Envoie les trois modules necessaires a la bascule."""
        for local_name, label in (
            (modes.SCRIPT_BASCULE, "Module de bascule"),
            (modes.SCRIPT_MODES, "Module des modes"),
            (modes.SCRIPT_FICHE, "Fiche d'état"),
        ):
            local_module = self._resolve_local_installer_file(local_name)
            if not local_module.exists():
                raise RuntimeError(
                    f"{local_name} est absent de l'installation locale."
                )
            self._upload_module(
                local_name,
                f"{remote_dir}/{local_name}",
                label,
            )
        self._upload_module(
            "scripts/empreintes_bases.py",
            f"{remote_dir}/empreintes_bases.py",
            "Empreintes des bases",
        )

    @staticmethod
    def _resultat_bascule(sortie, code=0):
        """Lit la ligne JSON finale de la bascule, ou rend un echec lisible."""
        resultat = {}
        for ligne in (sortie or "").splitlines():
            if ligne.strip().startswith("[bascule] JSON: "):
                try:
                    resultat = json.loads(
                        ligne.strip()[len("[bascule] JSON: ") :]
                    )
                except ValueError:
                    resultat = {}
        if not resultat:
            resultat = {
                "ok": False,
                "message": (
                    "La bascule n'a pas rendu de résultat lisible. "
                    "Vérifie le journal avant de continuer."
                ),
                "detail": "\n".join((sortie or "").splitlines()[-4:]),
            }
        if code != 0 and resultat.get("ok"):
            resultat["ok"] = False
        return resultat

    def _simple_switch_worker(self, cible, fusionner=False):
        """Exécute la bascule sur le serveur via `fabsuite_bascule.py`."""
        try:
            self._require_connection()
            home = self._exec_remote_simple("echo $HOME").strip().rstrip("/")
            racine_etat = f"{home}/.fabsuite-bascule"
            marqueur = f"{home}/{modes.FICHIER_MARQUEUR_CANAL}"
            fiche = f"{home}/{modes.FICHIER_FICHE_INSTALLATION}"
            code_etat, _ = self._exec_remote_capture(
                f"test -f {shlex.quote(racine_etat + '/' + BASCULE_ETAT_NOM)}",
                timeout_sec=15,
                log_output=False,
            )
            modules_prets = False
            remote_dir = ""
            if code_etat == 0:
                self._log(
                    "Une bascule interrompue a été trouvée : réparation "
                    "avant de continuer..."
                )
                self._simple_progress(
                    20,
                    "On répare la bascule interrompue avant de continuer…",
                    "reparation",
                )
                self._beta_remote_script()
                remote_dir = self._ensure_remote_helper_ready()
                self._upload_bascule_modules(remote_dir)
                modules_prets = True
                commande_reparer = (
                    f"cd {shlex.quote(remote_dir)} && NON_INTERACTIVE=1 "
                    f"python3 {shlex.quote(remote_dir + '/' + modes.SCRIPT_BASCULE)} reparer "
                    f"--racine-etat {shlex.quote(racine_etat)} "
                    f"--scripts-dir {shlex.quote(remote_dir)} "
                    f"--marqueur {shlex.quote(marqueur)} "
                    f"--fiche {shlex.quote(fiche)}"
                )
                sudo_pass, sudo_source = self._mot_de_passe_sudo()
                if sudo_pass:
                    commande_reparer = (
                        f"SUDO_PASSWORD={shlex.quote(sudo_pass)} "
                        + ("FABSUITE_SUDO_SOURCE=compte " if sudo_source == "compte" else "")
                        + commande_reparer
                    )
                commande_reparer = self._docker_distant(commande_reparer)
                code_rep, sortie_rep = self._exec_remote_capture(
                    commande_reparer,
                    timeout_sec=BASCULE_REPARATION_TIMEOUT,
                    log_output=True,
                )
                resultat_rep = self._resultat_bascule(sortie_rep, code_rep)
                if not resultat_rep.get("ok"):
                    raise RuntimeError(
                        str(
                            resultat_rep.get("message")
                            or "La réparation de la bascule interrompue a échoué."
                        )
                    )
                self._log(
                    str(
                        resultat_rep.get("message")
                        or "Bascule interrompue réparée."
                    )
                )

            etat = self.beta_status()
            if etat.get("error"):
                raise RuntimeError(etat["error"])
            canal_lu = str(etat.get("active_channel") or "").strip().lower()
            if canal_lu not in ("stable", "beta"):
                raise RuntimeError(
                    "Le canal actif n'a pas pu être lu (marqueur et fiche "
                    "d'état absents ou illisibles). Rien n'a été modifié."
                )
            active = canal_lu
            if active == cible:
                raise RuntimeError(
                    f"{self._simple_channel_label(cible)} est déjà la version active."
                )
            source = active
            dossier_stable = str(etat.get("stable_dir") or "").strip()
            dossier_beta = str(etat.get("beta_dir") or "").strip()
            if not dossier_stable or not dossier_beta:
                raise RuntimeError("Les dossiers stable et bêta n'ont pas pu être lus.")
            if not modules_prets:
                self._beta_remote_script()
                remote_dir = self._ensure_remote_helper_ready()
                self._upload_bascule_modules(remote_dir)
            env_stable = self._simple_env_path("stable", etat)
            env_beta = self._simple_env_path("beta", etat)
            dossiers = {"stable": dossier_stable, "beta": dossier_beta}
            envs = {"stable": env_stable, "beta": env_beta}
            commande = (
                f"cd {shlex.quote(remote_dir)} && NON_INTERACTIVE=1 "
                f"python3 {shlex.quote(remote_dir + '/' + modes.SCRIPT_BASCULE)} basculer "
                f"--source {source} --cible {cible} "
                f"--dossier-source {shlex.quote(dossiers[source])} "
                f"--dossier-cible {shlex.quote(dossiers[cible])} "
                f"--env-source {shlex.quote(envs[source])} "
                f"--env-cible {shlex.quote(envs[cible])} "
                f"--scripts-dir {shlex.quote(remote_dir)} "
                f"--marqueur {shlex.quote(marqueur)} "
                f"--fiche {shlex.quote(fiche)} "
                f"--racine-etat {shlex.quote(racine_etat)}"
                + (" --fusion-donnees" if fusionner else "")
            )
            sudo_pass, sudo_source = self._mot_de_passe_sudo()
            if sudo_pass:
                commande = (
                    f"SUDO_PASSWORD={shlex.quote(sudo_pass)} "
                    + ("FABSUITE_SUDO_SOURCE=compte " if sudo_source == "compte" else "")
                    + commande
                )
            # Meme prefixe que les autres commandes Docker du lanceur : les
            # scripts de la bascule visent le demon snap (Keycloak) quand
            # DOCKER_HOST n'est pas deja fixe par la session.
            commande = self._docker_distant(commande)
            self._simple_progress(
                25,
                f"On prépare le passage sur {self._simple_channel_label(cible)} (sauvegardes et contrôles)…",
                "bascule",
            )
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=BASCULE_TIMEOUT, log_output=True
            )
            resultat = self._resultat_bascule(sortie, code)
            if resultat.get("ok"):
                resume = str(resultat.get("message") or "La bascule est terminée.")
                try:
                    plan = self.simple_plan(cible) or {}
                    adresses_txt = plan.get("addresses") or []
                    if isinstance(adresses_txt, dict):
                        adresses_txt = [
                            {"nom": nom, "url": url}
                            for nom, url in adresses_txt.items()
                        ]
                    lignes = "\n".join(
                        f"{item.get('nom', '')} : {item.get('url', '')}"
                        for item in adresses_txt
                        if isinstance(item, dict) and item.get("url")
                    )
                    if lignes:
                        resume += "\n\n" + lignes
                except Exception:
                    pass
                self._simple_progress(100, "C'est prêt.", "fin")
                self._simple_done(True, "Version changée", resume)
            else:
                detail = str(resultat.get("detail") or "")
                if detail:
                    self._log("[bascule] " + detail[:300])
                erreurs_bascule = [
                    str(e) for e in (resultat.get("errors") or []) if str(e).strip()
                ]
                message_echec = str(
                    resultat.get("message") or "La bascule a échoué."
                )
                if erreurs_bascule:
                    message_echec += "\n\nDétail : " + " ".join(
                        f"• {e}" for e in erreurs_bascule[:6]
                    )
                    self._log("[bascule] " + " | ".join(erreurs_bascule))
                self._simple_progress(100, "La bascule n'a pas abouti.", "fin")
                self._simple_done(
                    False,
                    "La bascule n'a pas abouti",
                    message_echec,
                    "Vérifie le journal, puis réessaie. Les sauvegardes automatiques sont conservées.",
                )
        except Exception as exc:
            message, action = self._simple_failure(exc)
            self._simple_progress(100, "La bascule n'a pas abouti.", "fin")
            self._simple_done(False, "La bascule n'a pas abouti", message, action)
            raise

    # ─── Canal beta (branche beta, dossier separe) ───

    def action_install_beta(self, depuis_main=False):
        """Installe le code de `beta` a cote du stable, sans le modifier.

        `depuis_main` est conserve pour un ancien app.js en cache ; sans effet.
        """
        if self._is_local_mode():
            self._show_ssh_only_info("Installer la beta")
            return
        self._run_async(
            "Install beta", lambda: self._install_beta_worker(bool(depuis_main))
        )

    def action_back_to_stable(self):
        """Arrete la beta et relance le stable ; les donnees beta restent."""
        if self._is_local_mode():
            self._show_ssh_only_info("Revenir au stable")
            return
        self._run_async("Back to stable", self._back_to_stable_worker)

    def _beta_remote_script(self):
        """Envoie fabsuite_beta.sh et rend son chemin distant.

        Le script est renvoye a chaque action : un GUI mis a jour ne peut pas
        rester bloque sur une copie distante ancienne.
        """
        remote_dir = self._ensure_remote_helper_ready()
        script = self._resolve_local_installer_file(BETA_SCRIPT_NAME)
        if not script.exists():
            raise RuntimeError(self._local_file_manquant_message(script))

        remote_path = f"{remote_dir}/{BETA_SCRIPT_NAME}"
        self._exec_remote_simple(f"mkdir -p {shlex.quote(remote_dir)}")
        sftp = self._open_sftp()
        try:
            self._log(f"Sync script beta -> {remote_path}")
            sftp.put(str(script), remote_path)
        except _erreurs_transport() as exc:
            if self._est_erreur_ecriture_sftp(exc):
                raise RuntimeError(
                    f"Impossible d'écrire {remote_path}: {exc}. "
                    f"{self._conseil_ecriture_sftp()}"
                ) from exc
            raise self._connexion_perdue(exc) from exc
        finally:
            self._close_sftp(sftp)

        self._exec_remote_simple(f"sed -i 's/\\r$//' {shlex.quote(remote_path)}")
        self._exec_remote_simple(
            f"chmod 0755 {shlex.quote(remote_path)} && "
            f"test -x {shlex.quote(remote_path)}"
        )
        return remote_path

    def _beta_run(self, script, action, timeout_sec=300):
        commande = f"bash {shlex.quote(script)} {action}"
        return self._exec_remote_capture(commande, timeout_sec=timeout_sec)

    def _beta_preflight(self, script):
        """Etat du serveur pour le canal beta (lignes beta_cle=valeur)."""
        code, sortie = self._beta_run(script, "preflight", timeout_sec=120)
        faits = fabsuite_beta.parse_preflight(sortie)
        if code != 0 or not faits:
            raise RuntimeError(
                "Le contrôle beta n'a pas répondu sur le serveur. Vérifie la "
                "connexion SSH puis relance « Installer la beta »."
            )
        return faits

    def _beta_stable_env(self, faits):
        chemin = (faits.get("beta_stable_env") or "").strip()
        if not chemin:
            return ""
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(chemin)}", timeout_sec=60
        )
        return sortie if code == 0 else ""

    def _write_beta_env(self, dossier, contenu):
        """Ecrit $BETA_DIR/.env par l'entree standard, secret hors de `ps`."""
        chemin = shlex.quote(dossier + "/" + modes.FICHIER_ENV_BETA)
        texte = contenu if contenu.endswith("\n") else contenu + "\n"
        code, _ = self._exec_remote_capture(
            f"mkdir -p {shlex.quote(dossier)} && umask 077 && cat > {chemin}",
            timeout_sec=60,
            stdin_data=texte,
            log_output=False,
        )
        if code == 0:
            code, _ = self._exec_remote_capture(
                f"chmod 600 {chemin} && test -r {chemin}", timeout_sec=60
            )
        if code != 0:
            raise RuntimeError(
                f"écriture de l'environnement beta impossible dans {dossier}"
            )

    def _beta_echec_texte(self, sortie):
        """Cause du dernier echec beta, et geste faisable depuis le GUI."""
        cause = fabsuite_beta.cause_echec(sortie) or (
            "le serveur n'a pas terminé l'opération beta (voir les lignes "
            "« [beta] » du journal)."
        )
        return (
            f"CAUSE : {cause}\n\n"
            "ACTION : lis les lignes « [beta] » du journal, corrige la cause "
            "indiquée, puis relance « Installer la beta ». Le stable n'est pas "
            "touché ; « Revenir au stable » arrête une beta à moitié démarrée."
        )

    def _install_beta_worker(self, depuis_main=False):
        self._require_connection()
        self._beta_install_ok = False
        try:
            script = self._beta_remote_script()
            faits = self._beta_preflight(script)
        except RuntimeError as exc:
            self._show_alert(
                "Bêta impossible : contrôle du serveur",
                f"CAUSE : {exc}\n\n"
                "ACTION : vérifie la connexion SSH, puis relance "
                "« Installer la beta ». Rien n'a été modifié.",
            )
            return
        refus = fabsuite_beta.refus(faits)
        if refus:
            self._show_alert(*refus)
            self._log(f"Bêta refusée : {refus[0]}")
            return

        branche = fabsuite_beta.branche_a_installer(faits)
        if fabsuite_beta.beta_deja_a_jour(faits, branche):
            # La beta existe deja, sur la bonne branche et au bon commit :
            # ne rien reconstruire, le dire, et laisser les donnees en place.
            self._beta_install_ok = True
            self._show_alert(
                "Bêta déjà à jour", fabsuite_beta.message_beta_a_jour(faits)
            )
            self._log("Bêta déjà à jour : aucune action.")
            return
        env_stable = self._beta_stable_env(faits)
        if not env_stable.strip():
            self._show_alert(
                "Bêta impossible : environnement stable illisible",
                "CAUSE : le fichier "
                f"{faits.get('beta_stable_env', modes.FICHIER_ENV)} "
                "n'a pas pu être lu sur le serveur.\n\n"
                "ACTION : clique sur « Repair env », puis relance "
                "« Installer la beta ». Rien n'a été modifié.",
            )
            return

        dossier = (faits.get("beta_dir") or "").strip()
        if not dossier:
            raise RuntimeError("Le serveur n'a pas indiqué le dossier beta.")

        self._log(
            f"Canal beta : préparation du code ({branche}) dans {dossier}..."
        )
        code, sortie = self._beta_run(
            script, f"prepare {branche}", timeout_sec=BETA_PREPARE_TIMEOUT
        )
        if code != 0:
            self._show_alert(
                "Bêta impossible : préparation du code",
                self._beta_echec_texte(sortie),
            )
            return

        self._log("Canal beta : écriture de l'environnement beta...")
        contenu = fabsuite_beta.beta_env(env_stable, dossier, branche)
        # Conserve le domaine, l'exposition et le SSO déjà choisis pour la bêta.
        try:
            ancien_beta = self._exec_remote_capture(
                f"cat {shlex.quote(dossier + '/.env')}", timeout_sec=30, log_output=False
            )
            if ancien_beta[0] == 0 and ancien_beta[1]:
                contenu = fabsuite_beta.fusionner_env_beta(contenu, ancien_beta[1])
        except Exception:
            pass
        self._write_beta_env(dossier, contenu)

        self._log("Canal beta : copie des données puis démarrage des services...")
        code, sortie = self._beta_run(
            script, "install", timeout_sec=BETA_INSTALL_TIMEOUT
        )
        if code != 0:
            self._show_alert(
                "Bêta non démarrée",
                self._beta_echec_texte(sortie),
            )
            return

        ports = fabsuite_beta.beta_ports(env_stable)
        urls = fabsuite_beta.urls_navigateur(
            self.state.get("host", ""), ports
        )
        lignes = "\n".join(f"{nom} : {url}" for nom, url in urls.items())
        self._beta_install_ok = True
        self._show_alert(
            "Bêta installée",
            f"La beta tourne dans {dossier}, sur les ports du stable + 100,\n"
            "avec le code de main.\n\n"
            f"{lignes}\n\n"
            "Les applications beta affichent un bandeau « version beta ». Le "
            "stable et ses données n'ont pas été modifiés.\n\n"
            "Pour arrêter la beta : « Revenir au stable ». Les données beta "
            "restent dans le dossier beta.",
        )

    def _back_to_stable_worker(self):
        self._require_connection()
        try:
            script = self._beta_remote_script()
        except RuntimeError as exc:
            self._show_alert(
                "Retour au stable impossible",
                f"CAUSE : {exc}\n\n"
                "ACTION : vérifie la connexion SSH, puis relance "
                "« Revenir au stable ». Le stable n'a pas été modifié.",
            )
            return
        code, sortie = self._beta_run(
            script, "stop", timeout_sec=BETA_STOP_TIMEOUT
        )
        if code != 0:
            self._show_alert(
                "Arrêt de la bêta incomplet",
                self._beta_echec_texte(sortie),
            )
            return

        self._log("Canal beta arrêté : relance du stable...")
        try:
            self._run_helper_action("restart")
        except Exception as exc:
            self._show_alert(
                "Bêta arrêtée, stable non relancé",
                "CAUSE : la relance du stable a échoué "
                f"({exc}).\n\n"
                "ACTION : clique sur « Relancer la suite » puis vérifie l'état avec "
                "« Status ». Les données du stable et de la beta sont intactes.",
            )
            return

        self._show_alert(
            "Retour au stable",
            "La beta est arrêtée ; la relance du stable a répondu sans "
            "erreur (vérifie l'état avec « Status » si besoin).\n\n"
            "Les données beta restent dans son dossier ; la prochaine "
            "« Installer la beta » les réutilise. Le stable n'a pas été "
            "modifié.",
        )

    def beta_status(self):
        """Lit le canal beta sans rien modifier : commits, ref et conteneurs.

        Les champs `*_local_seulement` comparent les deux dossiers locaux : ce
        ne sont pas des preuves de fraicheur (aucun fetch ici, et l'autre
        dossier peut etre en retard). L'ecart avec le depot se lit a part, par
        `_ecart_avec_origine`, au moment d'une mise a jour.
        """
        if self._is_local_mode():
            return {"error": "Le canal beta se lit en mode Serveur SSH."}
        paires_version = " ".join(
            f"{app_id}:{chemin}"
            for app_id, chemin in modes.APP_VERSION_FILES.items()
        )
        commande = DOCKER_DISTANT + (
            f'beta="$HOME/{modes.DOSSIER_BETA_NOM}"; '
            f'stable="$HOME/{modes.DOSSIER_STABLE_NOM}"; '
            'printf "beta_dir=%s\\n" "$beta"; '
            'printf "stable_dir=%s\\n" "$stable"; '
            'printf "beta_commit=%s\\n" "$(git -C "$beta" rev-parse --short HEAD 2>/dev/null)"; '
            'printf "beta_branch=%s\\n" "$(git -C "$beta" rev-parse --abbrev-ref HEAD 2>/dev/null)"; '
            'printf "stable_commit=%s\\n" "$(git -C "$stable" rev-parse --short HEAD 2>/dev/null)"; '
            f'for couple in "{paires_version}"; do '
            'id=${couple%%:*}; rel=${couple#*:}; '
            'v=$(sed -n \'s/^APP_VERSION *= *"\\([^"]*\\)".*/\\1/p\' "$stable/$rel" 2>/dev/null | head -n 1); '
            'printf "stable_app_%s=%s\\n" "$id" "$v"; '
            'v=$(sed -n \'s/^APP_VERSION *= *"\\([^"]*\\)".*/\\1/p\' "$beta/$rel" 2>/dev/null | head -n 1); '
            'printf "beta_app_%s=%s\\n" "$id" "$v"; done; '
            'printf "docker_ok=%s\\n" '
            '"$(docker info >/dev/null 2>&1 && echo 1 || echo 0)"; '
            'printf "beta_containers=%s\\n" '
            '"$(docker ps --filter name=-beta --format "{{.Names}}" 2>/dev/null | wc -l)"; '
            # Dates et ecarts lus dans les deux copies deja presentes. Aucune
            # commande n'ecrit : pas de fetch, checkout ni reset. Un ecart
            # « local seulement » dit ce qu'un dossier a et que l'autre n'a
            # pas ; il ne dit jamais si le depot a avance.
            'echo "beta_date=$(git -C "$beta" log -1 --format=%cs 2>/dev/null)"; '
            'echo "stable_date=$(git -C "$stable" log -1 --format=%cs 2>/dev/null)"; '
            'echo "beta_local_seulement=$(git -C "$beta" rev-list --count '
            '"$(git -C "$stable" rev-parse HEAD 2>/dev/null)"..HEAD 2>/dev/null)"; '
            'echo "stable_local_seulement=$(git -C "$stable" rev-list --count '
            '"$(git -C "$beta" rev-parse HEAD 2>/dev/null)"..HEAD 2>/dev/null)"; '
            'echo "stable_installed=$([ -f "$stable/'
            + modes.FICHIER_COMPOSE
            + '" ] && echo 1 || echo 0)"; '
            'echo "beta_installed=$([ -f "$beta/'
            + modes.FICHIER_COMPOSE
            + '" ] && echo 1 || echo 0)"; '
            # Canal actif : marqueur d'abord, fiche d'etat ensuite. Sans
            # marqueur ni fiche, le canal reste vide (inconnu).
            'marqueur=$(cat "$HOME/'
            + modes.FICHIER_MARQUEUR_CANAL
            + '" 2>/dev/null | tr -d "\\r\\n"); '
            'fiche_canal=$(python3 -c "import json,sys; '
            'print(str(json.load(open(sys.argv[1])).get(\'channel\',\'\'))) " '
            '"$HOME/'
            + modes.FICHIER_FICHE_INSTALLATION
            + '" 2>/dev/null || true); '
            'if [ "$marqueur" = "stable" ] || [ "$marqueur" = "beta" ]; then '
            'actif="$marqueur"; '
            'elif [ "$fiche_canal" = "stable" ] || [ "$fiche_canal" = "beta" ]; then '
            'actif="$fiche_canal"; '
            'else actif=""; fi; '
            'printf "active_channel=%s\\n" "$actif"; '
            'printf "bascule_incomplete=%s\\n" '
            '"$([ -f "$HOME/.fabsuite-bascule/bascule-etat.json" ] && echo 1 || echo 0)"; '
            'true'
        )
        try:
            self._require_connection()
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=30, log_output=False
            )
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            return {"error": str(exc)}
        except Exception as exc:
            return {"error": f"Lecture du canal beta impossible : {exc}"}

        valeurs = {}
        for ligne in (sortie or "").splitlines():
            cle, separateur, valeur = ligne.partition("=")
            if separateur:
                valeurs[cle.strip()] = valeur.strip()
        if code != 0 and not valeurs.get("beta_dir"):
            return {"error": (sortie or f"lecture impossible (code {code})").strip()[:300]}
        # Le raccourci du Bureau suit le canal actif/installe : stable quand
        # le stable est actif (meme si une beta reste installee a cote), beta
        # seulement quand la beta est active ou seule installee.
        actif = valeurs.get("active_channel", "").strip().lower()
        stable_installe = valeurs.get("stable_installed") == "1"
        beta_installee = valeurs.get("beta_installed") == "1"
        if actif in ("stable", "beta"):
            self._raccourci_canal_serveur = actif
        elif stable_installe:
            self._raccourci_canal_serveur = "stable"
        elif beta_installee:
            self._raccourci_canal_serveur = "beta"
        else:
            self._raccourci_canal_serveur = "stable"
        stable_apps = {
            app: valeurs.get(f"stable_app_{app}", "") for app in modes.APP_IDS
        }
        beta_apps = {
            app: valeurs.get(f"beta_app_{app}", "") for app in modes.APP_IDS
        }
        return {
            "stable_versions": stable_apps,
            "beta_versions": beta_apps,
            "stable_version": stable_apps.get("fabhome", ""),
            "beta_version": beta_apps.get("fabhome", ""),
            "beta_dir": valeurs.get("beta_dir", ""),
            "stable_dir": valeurs.get("stable_dir", ""),
            "beta_commit": valeurs.get("beta_commit", ""),
            "beta_branch": valeurs.get("beta_branch", ""),
            "beta_date": valeurs.get("beta_date", ""),
            "stable_commit": valeurs.get("stable_commit", ""),
            "stable_date": valeurs.get("stable_date", ""),
            "stable_installed": valeurs.get("stable_installed") == "1",
            "beta_installed": valeurs.get("beta_installed") == "1",
            "beta_local_seulement": _entier_ou_zero(
                valeurs.get("beta_local_seulement")
            ),
            "stable_local_seulement": _entier_ou_zero(
                valeurs.get("stable_local_seulement")
            ),
            "beta_containers": _entier_ou_zero(valeurs.get("beta_containers")),
            "active_channel": valeurs.get("active_channel", "").strip().lower(),
            "bascule_incomplete": valeurs.get("bascule_incomplete") == "1",
            "docker_ok": valeurs.get("docker_ok", "1") == "1",
            "error": "",
        }

    def action_restart(self):
        if self._is_local_mode():
            self._run_async("Relancer la suite (local)", lambda: self._run_operation_local_via_core(Operation.RESTART))
            return
        self._run_async("Relancer la suite (serveur)", lambda: self._run_operation_via_core(Operation.RESTART))

    def action_status(self):
        if self._is_local_mode():
            self._run_async("Status local", lambda: self._run_operation_local_via_core(Operation.STATUS))
            return
        self._run_async("Status suite", lambda: self._run_operation_via_core(Operation.STATUS))

    def action_logs_all(self):
        if self._is_local_mode():
            self._run_async("Logs local", lambda: self._run_operation_local_via_core(Operation.LOGS))
            return
        self._run_async("Logs all", lambda: self._run_helper_action("logs"))

    @staticmethod
    def _logs_app_canonique(app):
        """Libelle affiche exact, tolerant a la casse ; None si inconnu."""
        return modes.libelle_app(app) or None

    @staticmethod
    def _logs_apps_valides():
        return ", ".join(MAINTENANCE_APPS)

    def action_logs_app(self):
        app = self.state.get("logs_app", "").strip()
        if not app:
            self._show_alert(
                "Logs : application manquante",
                "Renseigne un nom d'application.\n\n"
                f"Applications valides : {self._logs_apps_valides()}.",
            )
            return
        canonique = self._logs_app_canonique(app)
        if canonique is None:
            if app.casefold() in MAINTENANCE_TIMER_ALIASES:
                self._show_alert(
                    "Logs : Timer n'est pas une application",
                    f"« {app} » n'est pas une application FabSuite.\n\n"
                    f"Applications valides : {self._logs_apps_valides()}.\n\n"
                    f"Pour le journal des unites {modes.SERVICE_BACKUP} et "
                    f"{modes.SERVICE_VERIFY}, ouvre « Journaux recents » puis "
                    "l'onglet « Timers » (journalctl).",
                )
                return
            self._show_alert(
                "Logs : application inconnue",
                f"« {app} » n'est pas une application FabSuite.\n\n"
                f"Applications valides : {self._logs_apps_valides()}.",
            )
            return
        app_id = MAINTENANCE_APPS[canonique]
        app_technique = modes.dossier_app(canonique)
        if self._is_local_mode():
            self._run_async(
                f"Logs {canonique} (local)",
                lambda a=app_id: self._run_operation_local_compose_logs_app(a),
            )
            return
        self._run_async(
            f"Logs {canonique}",
            lambda a=app_technique: self._run_helper_action("logs", app_name=a),
        )


    # ─── Sauvegarde / restauration (via le helper) ───

    @staticmethod
    def _request_front_refresh(fonction):
        """Demande au front de relire une ligne d'etat, sans jamais propager
        d'erreur : un rafraichissement rate ne doit pas masquer le resultat de
        l'action qui vient de s'executer."""
        rafraichir = getattr(eel, fonction, None)
        if rafraichir is None:
            return
        try:
            rafraichir()()
        except Exception:
            pass

    def _request_backup_state_refresh(self):
        """Demande au front de relire l'etat du timer de sauvegarde."""
        self._request_front_refresh("refreshBackupTimerState")

    def _request_notify_state_refresh(self):
        """Demande au front de relire l'etat des notifications (destinations et
        anti-rebond), qui peut changer apres un backup, un verify ou un
        acquittement."""
        self._request_front_refresh("refreshNotificationState")

    def _reset_notify_rebond(self, service):
        """Reinitialise l'anti-rebond du service via l'action `notify-reset`.

        Best-effort : un echec est journalise mais ne remet jamais en cause le
        backup ou le verify qui vient d'etre valide. Une coupure garde son
        alerte « Connexion perdue » sans faire echouer l'action.
        """
        try:
            code, sortie = self._exec_remote_capture(
                self._helper_command(
                    "notify-reset", extra_args=["--notify-service", service]
                ),
                timeout_sec=60,
            )
        except ConnexionSSHPerdue as exc:
            # Le backup/verify est deja valide : on alerte sans faire echouer
            # l'action (`_connexion_perdue` a deja remis la session a
            # « Non connecte ») ; le reset reste simplement non fait.
            self._alerter_connexion_perdue(
                f"la reinitialisation de l'anti-rebond des notifications ({service})",
                "[notify]",
                helper=False,
            )
            self._log(f"[notify] reinitialisation interrompue ({service}): {exc.detail}")
            return False
        except Exception as exc:
            self._log(f"[notify] reinitialisation impossible ({service}): {exc}")
            return False

        if code != 0:
            detail = next(
                (ligne.strip() for ligne in sortie.splitlines() if "ERROR" in ligne),
                "",
            )
            self._log(
                f"[notify] reinitialisation refusee ({service}, code {code})"
                + (f": {detail}" if detail else "")
            )
            return False
        return True

    def _alerter_connexion_perdue(self, action, journal, helper=True):
        """Alerte dediee : le canal est ferme, le helper peut continuer.

        `action` est une formule complete (« la sauvegarde », « l'operation
        install ») : le texte reste lisible pour les workers et les operations.
        `helper=False` pour les actions qui n'appellent que des commandes
        ponctuelles : on ne promet pas qu'un helper continue sur le serveur.
        """
        consequence = (
            "Le canal a ete ferme cote GUI ; le helper peut continuer sur le serveur."
            if helper
            else "Le canal a ete ferme cote GUI ; l'action a ete interrompue."
        )
        self._show_alert(
            "Connexion perdue",
            f"La connexion SSH a ete coupee pendant {action}. {consequence}\n\n"
            f"Verifie le journal {journal} apres reconnexion avant de relancer.",
        )

    def _backup_worker(self):
        try:
            self._backup_worker_run()
        finally:
            self._request_backup_state_refresh()
            self._request_notify_state_refresh()

    def _backup_worker_run(self):
        self._log("Sauvegarde suite: snapshot verifie en cours...")
        try:
            code, sortie = self._run_helper_action_capture("backup")
        except NonConnecte:
            # Precondition, pas une coupure : l'alerte vient de `_run_async`.
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la sauvegarde", "[backup]")
            raise RuntimeError(f"sauvegarde interrompue: {exc}") from exc
        except Exception as exc:
            if "annulee" in str(exc):
                self._show_alert(
                    "Sauvegarde interrompue",
                    "Action annulee cote GUI. Le helper peut continuer sur le "
                    "serveur : verifie le journal [backup] avant de relancer.",
                )
                raise RuntimeError(f"sauvegarde annulee: {exc}") from exc
            # Session perdue, timeout ou helper absent : sans alerte, l'action
            # se terminerait uniquement par une trace dans le terminal.
            conseil = (
                "Corrige la cause indiquée ci-dessus, puis relance la sauvegarde."
                if "Helper indisponible" in str(exc)
                or "Impossible d'écrire" in str(exc)
                or "Impossible d'envoyer" in str(exc)
                else "Verifie la connexion SSH puis relance la sauvegarde."
            )
            self._show_alert(
                "Sauvegarde impossible",
                f"Impossible de lancer la sauvegarde: {exc}\n\n{conseil}",
            )
            raise RuntimeError(f"sauvegarde impossible: {exc}") from exc
        if code == 0:
            # Un snapshot valide remet la situation a zero : la prochaine panne
            # planifiee doit de nouveau declencher une notification.
            self._reset_notify_rebond("backup")
            self._log("Sauvegarde suite: snapshot valide (chemin et rotation dans [backup]).")
            self._show_alert(
                "Sauvegarde terminee",
                "Snapshot verifie cree.\n\n"
                "Le chemin du snapshot et le bilan de rotation sont dans le journal ([backup]).",
            )
            return
        detail = self._helper_error_detail(
            sortie, "[backup] ERREUR:"
        ) or self._helper_error_detail(sortie, "[backup] ECHEC:")
        conseil = (
            "ACTION : corrige la cause ci-dessus (base illisible, espace disque, "
            "permission), puis clique de nouveau sur « Sauvegarder ». Le journal "
            "[backup] donne la source ou la base en cause ; la carte Sante propose "
            "aussi « Relancer la sauvegarde »."
        )
        if detail and "SQLite" in detail and "conteneur" in detail:
            conseil = (
                "ACTION : clique sur « Status » pour vérifier que le conteneur "
                "indiqué tourne. S'il est arrêté, clique sur « Relancer la suite », puis "
                "de nouveau sur « Sauvegarder ». Le journal [backup] donne la "
                "base et le conteneur en cause."
            )
        self._show_alert(
            "Sauvegarde invalide",
            (
                f"CAUSE : {detail}\n\n"
                if detail
                else f"CAUSE : le snapshot n'a pas ete valide (code {code}).\n\n"
            )
            + conseil,
        )
        raise RuntimeError(f"snapshot invalide (code {code})")

    def action_backup(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Sauvegarde de la suite")
            return
        self._run_async("Sauvegarde suite", self._backup_worker)

    @staticmethod
    def _suite_admin_username_error(username):
        """Même règle simple que suite_admin.py, pour un retour immédiat."""
        texte = str(username or "").strip()
        if not texte:
            return "Saisissez un identifiant."
        if not SUITE_ADMIN_USERNAME_RE.fullmatch(texte):
            return (
                "L'identifiant doit commencer par une lettre ou un chiffre et "
                "ne contenir que des lettres, chiffres, points, tirets, "
                "underscores ou @ (64 caractères maximum)."
            )
        return ""

    def _suite_admin_channel_info(self):
        """Canal actif lu dans le marqueur ou la fiche, jamais devine."""
        try:
            etat = self.beta_status()
        except Exception as exc:
            return "", {}, f"Lecture du canal actif impossible : {exc}"
        if etat.get("error"):
            return "", etat, f"Lecture du canal actif impossible : {etat['error']}"
        if etat.get("docker_ok") is False:
            return "", etat, (
                "Lecture du canal actif impossible : Docker ne répond pas, "
                "impossible de savoir si la bêta est active. Rien n'a été modifié."
            )
        canal_lu = str(etat.get("active_channel") or "").strip().lower()
        if canal_lu not in ("stable", "beta"):
            return "", etat, (
                "Lecture du canal actif impossible : marqueur et fiche d'état "
                "absents ou illisibles. Rien n'a été modifié."
            )
        return canal_lu, etat, ""

    def _suite_admin_read_sso(self, canal, etat):
        """Lit FABSUITE_OIDC_ENABLED dans le .env du canal, jamais l'autre."""
        try:
            if canal == "beta":
                chemin = self._simple_env_path("beta", etat)
            else:
                chemin = self._health_env_path(self._resolve_remote_dir())
            code, sortie = self._exec_remote_capture(
                f"cat {shlex.quote(chemin)}", timeout_sec=15, log_output=False
            )
            if code != 0:
                return False
            env = parse_env(sortie)
            return str(env.get(modes.ENV_OIDC_ENABLED) or "").strip().lower() in (
                "1",
                "true",
                "oui",
                "yes",
                "on",
            )
        except Exception:
            return False

    @classmethod
    def _parse_suite_admin_state(cls, sortie, code):
        """Lit le JSON de `auth state` : identifiant et unification, sans secret."""
        marqueur = "[suite-admin] "
        lignes = [
            ligne[len(marqueur):]
            for ligne in (sortie or "").splitlines()
            if ligne.startswith(marqueur)
        ]
        donnees = {}
        texte = "\n".join(lignes).strip()
        debut = texte.find("{")
        fin = texte.rfind("}")
        if debut >= 0 and fin > debut:
            texte = texte[debut : fin + 1]
        if texte:
            try:
                donnees = json.loads(texte)
            except (TypeError, ValueError):
                donnees = {}
        if not isinstance(donnees, dict):
            donnees = {}
        apps = []
        for entree in donnees.get("apps") or []:
            if not isinstance(entree, dict):
                continue
            apps.append(
                {
                    "app": str(entree.get("app") or ""),
                    "exists": bool(entree.get("exists")),
                    "username": str(entree.get("username") or ""),
                    "error": str(entree.get("error") or ""),
                }
            )
        errors = [
            {
                "app": str(e.get("app") or ""),
                "error": str(e.get("error") or "erreur inconnue"),
            }
            for e in donnees.get("errors") or []
            if isinstance(e, dict)
        ]
        unified = bool(donnees.get("unified"))
        different = bool(donnees.get("different", not unified))
        username = str(donnees.get("username") or "")
        ok = code == 0 and bool(apps) and not errors and bool(donnees)
        message = ""
        if not ok:
            if errors:
                message = "\n".join(
                    f"{e['app']} : {e['error']}".strip(" :") for e in errors
                )
            else:
                lignes_erreur = []
                for ligne in (sortie or "").splitlines():
                    texte_ligne = ligne.strip()
                    if texte_ligne.startswith(marqueur):
                        texte_ligne = texte_ligne[len(marqueur):].strip()
                    if "ERREUR" in texte_ligne.upper() or "error:" in texte_ligne.lower():
                        lignes_erreur.append(texte_ligne)
                if lignes_erreur:
                    message = "\n".join(lignes_erreur[-4:])
                elif donnees:
                    message = (
                        "Le serveur a répondu sans état exploitable "
                        f"(code {code})."
                    )
                else:
                    message = (
                        "La lecture de l'état des comptes a échoué "
                        f"(code {code}) : le serveur n'a pas renvoyé de JSON."
                    )
        return {
            "ok": ok,
            "unified": unified and ok,
            "different": different or not ok,
            "username": username if ok else "",
            "apps": apps,
            "errors": errors,
            "accounts_ok": ok,
            "accounts_error": message,
            "code": code,
        }

    def suite_admin_state(self):
        """État du compte de secours du canal actif, sans aucun secret."""
        base = {
            "connected": False,
            "sso": False,
            "channel": "",
            "channel_label": "",
            "unified": False,
            "different": True,
            "username": "",
            "apps": [],
            "accounts_ok": False,
            "accounts_error": "",
        }
        if self._is_local_mode():
            base["accounts_error"] = (
                "La lecture du compte de secours se fait en mode Serveur SSH."
            )
            return base
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue):
            return base
        base["connected"] = True
        canal, etat, erreur = self._suite_admin_channel_info()
        if erreur:
            base["accounts_error"] = erreur
            return base
        base["channel"] = canal
        base["channel_label"] = "bêta" if canal == "beta" else "stable"
        base["sso"] = self._suite_admin_read_sso(canal, etat)
        sortie = ""
        code = 1
        commande = ""
        try:
            if canal == "beta":
                remote_dir = self._ensure_remote_helper_ready()
                beta_script = self._beta_remote_script()
                note, _chemin = self._ensure_beta_admin_module(remote_dir)
                commande = (
                    f"NON_INTERACTIVE=1 bash {shlex.quote(beta_script)} "
                    "suite-admin-state --json"
                )
            else:
                remote_dir = self._ensure_remote_helper_ready()
                note, _version = self._ensure_remote_admin_module(remote_dir)
                commande = self._helper_command(
                    "suite-admin-state", extra_args=["--json"]
                )
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=120, log_output=False
            )
            if note:
                base["preflight"] = note
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            base["accounts_ok"] = False
            base["accounts_error"] = (
                f"Lecture de l'état des comptes impossible : {exc}"
            )
            return base
        resultat = self._parse_suite_admin_state(sortie, code)
        base.update(
            {
                "unified": bool(resultat.get("unified")),
                "different": bool(resultat.get("different")),
                "username": str(resultat.get("username") or ""),
                "apps": resultat.get("apps") or [],
                "accounts_ok": bool(resultat.get("accounts_ok")),
                "accounts_error": str(resultat.get("accounts_error") or ""),
            }
        )
        return base

    @staticmethod
    def _mask_suite_admin_secrets(texte, secret=""):
        """Retire le mot de passe et le mot de passe sudo d'un texte affiche."""
        texte = str(texte or "")
        # Un mot de passe sudo peut contenir une apostrophe : shlex.quote
        # produit alors plusieurs morceaux colles ('a'"'"'b'). On consomme le
        # mot shell entier, pas seulement le premier morceau.
        texte = re.sub(
            r"(SUDO_PASSWORD=)(?:'[^']*'|\"[^\"]*\"|[^\s'\"]+)+",
            r"\1***",
            texte,
        )
        texte = re.sub(
            r'("password"\s*:\s*)"(?:[^"\\]|\\.)*"', r'\1"***"', texte
        )
        texte = re.sub(r"(Mot de passe g[ée]n[ée]r[ée][^\n:]*:\s*)\S+", r"\1***", texte)
        if secret:
            texte = texte.replace(secret, "***")
        return texte

    @staticmethod
    def _suite_admin_cause(sortie):
        """Cause lisible d'un code non nul, quand le serveur n'a pas d'ERREUR."""
        texte = (sortie or "").lower()
        if (
            "unrecognized arguments" in texte
            or f"{modes.SCRIPT_ADMIN}: error" in texte
        ):
            return (
                "le suite_admin.py du serveur ne connaît pas une option de "
                "cette action : il est plus ancien que le centre de contrôle. "
                "Le centre de contrôle envoie sa version à jour avant l'appel ; "
                "si ce message revient, ce fichier n'a pas pu être remplacé "
                "(droits du dossier)."
            )
        if "syntax error" in texte or "unexpected token" in texte:
            return (
                "le helper du serveur est incomplet (envoi interrompu). "
                "Action : clique sur « ↑ Upload fichiers », puis réessaie."
            )
        if "no space left on device" in texte:
            return (
                "le disque du serveur est plein. "
                "Action : libère de la place, puis réessaie."
            )
        if "cd:" in texte or "no such file or directory" in texte:
            return (
                "le dossier distant du helper est absent ou illisible. "
                "Action : vérifie « Dossier distant » dans les réglages, puis "
                "réessaie."
            )
        if "docker est absent" in texte:
            return (
                "le compte SSH ne peut pas écrire dans les dossiers de données "
                "et docker n'est pas installé. Action : un administrateur doit "
                "rendre ces dossiers à ton compte (sudo chown -R), ou installer "
                "docker et t'ajouter au groupe docker."
            )
        if "groupe docker" in texte or "lancer sans sudo" in texte:
            return (
                "docker est installé mais ton compte n'a pas le droit de le "
                "lancer. Action : un administrateur t'ajoute au groupe docker "
                "(sudo usermod -aG docker ton-compte), puis tu te reconnectes."
            )
        if "aucune image" in texte:
            return (
                "docker répond, mais aucune image des applications n'est "
                "disponible pour lancer la réinitialisation en root. Action : "
                "lance une installation ou une mise à jour pour construire les "
                "images, puis réessaie."
            )
        if "readonly database" in texte or "read-only" in texte:
            return (
                "la base FabInventory est en lecture seule pour ton compte. "
                "Action : la réinitialisation passe par Docker en root ; si ce "
                "message revient, un administrateur doit rendre le dossier de "
                "données à ton compte."
            )
        if "permission denied" in texte:
            return (
                "un fichier du serveur refuse l'écriture, même depuis Docker en "
                "root. Le chemin exact est dans les lignes ci-dessous. Action : "
                "un administrateur doit rendre ce dossier à ton compte "
                "(sudo chown -R), ou vérifier qu'il n'est pas monté en lecture "
                "seule."
            )
        if "command not found" in texte:
            return (
                "une commande attendue manque sur le serveur (par exemple "
                "python3 ou docker). Action : installe-la, puis réessaie."
            )
        if not texte.strip():
            return (
                "le serveur n'a pas démarré le script : la session SSH a "
                "peut-être fermé le canal avant le premier écho. Action : "
                "reconnecte-toi, puis réessaie."
            )
        return ""

    @staticmethod
    def _suite_admin_failure_message(derniere, code, commande, cause):
        """Message de secours : cause, commande, code et fin de sortie."""
        morceaux = [f"La commande a échoué (code {code})."]
        if cause:
            morceaux.append("Cause probable : " + cause)
        if commande:
            morceaux.append("Commande : " + commande)
        if derniere:
            morceaux.append("Dernières lignes du serveur :")
            morceaux.extend("  " + ligne.strip() for ligne in derniere)
        else:
            morceaux.append("Le serveur n'a renvoyé aucun texte.")
        return "\n".join(morceaux)

    @classmethod
    def _parse_suite_admin_output(cls, sortie, code, commande="", secret=""):
        """Lit le JSON prefixe du helper, sans jamais renvoyer le secret."""
        marqueur = "[suite-admin] "
        lignes = [
            ligne[len(marqueur):]
            for ligne in (sortie or "").splitlines()
            if ligne.startswith(marqueur)
        ]
        donnees = {}
        texte = "\n".join(lignes).strip()
        # Le helper prefixe aussi ses phrases de suivi : le JSON commence au
        # premier « { » et finit au dernier « } ».
        debut = texte.find("{")
        fin = texte.rfind("}")
        if debut >= 0 and fin > debut:
            texte = texte[debut : fin + 1]
        if texte:
            try:
                donnees = json.loads(texte)
            except (TypeError, ValueError):
                donnees = {}
        if not isinstance(donnees, dict):
            donnees = {}
        results = [r for r in donnees.get("results") or [] if isinstance(r, dict)]
        errors = [
            {
                "app": str(e.get("app") or ""),
                "error": str(e.get("error") or "erreur inconnue"),
            }
            for e in donnees.get("errors") or []
            if isinstance(e, dict)
        ]
        warnings = []
        for resultat in results:
            audit = str(resultat.get("audit_error") or "").strip()
            if audit:
                warnings.append(
                    {"app": str(resultat.get("app") or ""), "error": audit}
                )
            # Ecriture faite en root mais fichier non rendu a son proprietaire :
            # l'application ne peut plus le lire. La carte doit le dire.
            proprietaire = str(resultat.get("owner_error") or "").strip()
            if proprietaire:
                warnings.append(
                    {"app": str(resultat.get("app") or ""), "error": proprietaire}
                )
        apps = [
            {
                "app": str(resultat.get("app") or ""),
                "version": resultat.get("session_version"),
                "ok": True,
            }
            for resultat in results
        ]
        # Aucun secret ne sort de la carte, ni dans le texte ni dans la sortie
        # complète que Steven peut copier.
        sortie_affichee = cls._mask_suite_admin_secrets(sortie, secret)
        commande_affichee = cls._mask_suite_admin_secrets(commande, secret)
        # Méthode lue dans la sortie du helper : « hôte » ou « Docker en root ».
        methode = ""
        for ligne in sortie_affichee.splitlines():
            texte_ligne = ligne.strip()
            if texte_ligne.startswith(marqueur):
                texte_ligne = texte_ligne[len(marqueur):].strip()
            if texte_ligne.lower().startswith(("méthode :", "methode :")):
                methode = texte_ligne
                break
        derniere_sortie = [
            ligne for ligne in sortie_affichee.splitlines() if ligne.strip()
        ][-15:]
        ok = code == 0 and bool(results) and not errors
        message = ""
        cause = ""
        if errors:
            lignes_message = [
                f"{e['app']} : {e['error']}".strip(" :") for e in errors
            ]
            # Le helper nomme l'action faisable sur une ligne ACTION, meme
            # quand le JSON contient deja les erreurs app par app.
            for ligne in sortie_affichee.splitlines():
                texte_action = ligne.strip()
                if texte_action.startswith(marqueur):
                    texte_action = texte_action[len(marqueur):].strip()
                if texte_action.upper().startswith("ACTION"):
                    lignes_message.append(texte_action)
                    break
            message = "\n".join(lignes_message)
        elif code != 0:
            # Pre-vol du helper : la cause est sur une ligne ERREUR, parfois
            # sans JSON. On remonte le bloc entier qui suit (dossiers,
            # propriétaires, ACTION) : la carte doit nommer l'action faisable.
            lignes_erreur = []
            lignes_utiles = []
            for ligne in sortie_affichee.splitlines():
                texte = ligne.strip()
                if texte.startswith(marqueur):
                    texte = texte[len(marqueur):].strip()
                if "lis les lignes" in texte.lower():
                    continue
                lignes_utiles.append(texte)
            for index, texte in enumerate(lignes_utiles):
                if "ERREUR" in texte.upper():
                    lignes_erreur = lignes_utiles[index:]
                    break
            while lignes_erreur and "réinitialisation incomplète" in (
                lignes_erreur[-1].lower()
            ):
                lignes_erreur.pop()
            lignes_erreur = [texte for texte in lignes_erreur if texte]
            if lignes_erreur:
                message = "\n".join(lignes_erreur)
            else:
                # Aucune erreur structuree : jamais un code nu. La carte
                # montre la cause probable, la commande et la fin de sortie.
                cause = cls._suite_admin_cause(sortie_affichee)
                message = cls._suite_admin_failure_message(
                    derniere_sortie, code, commande_affichee, cause
                )
        elif not results:
            message = (
                "Le serveur a répondu sans confirmer la modification ; "
                "vérifie l'état avant de réessayer."
            )
        return {
            "ok": ok,
            "apps": apps,
            "errors": errors,
            "warnings": warnings,
            "error": message,
            "code": code,
            "method": methode,
            "command": commande_affichee,
            "output": sortie_affichee.strip(),
            "output_tail": derniere_sortie,
        }

    KEYCLOAK_ACTIONS = {
        "install": "keycloak-install",
        "reinstall": "keycloak-reinstall",
        "start": "keycloak-start",
        "stop": "keycloak-stop",
        "repair": "keycloak-repair",
        "reset_password": "keycloak-reset-password",
        "console_password": "keycloak-console-password",
        "console_reset_password": "keycloak-console-reset-password",
        "backup": "keycloak-backup",
        "restore": "keycloak-restore",
        "update": "keycloak-update",
        "logs": "keycloak-logs",
        "external": "keycloak-external",
        "app_env": "keycloak-app-env",
        "status": "keycloak-status",
    }

    @staticmethod
    def _parse_keycloak_output(sortie, code):
        """Lit la derniere ligne `[keycloak] JSON: ...` du module."""
        marqueur = "[keycloak] JSON: "
        derniere = ""
        for ligne in str(sortie or "").splitlines():
            texte = ligne.strip()
            position = texte.find(marqueur)
            if position >= 0:
                derniere = texte[position + len(marqueur):]
        if derniere:
            try:
                reponse = json.loads(derniere)
                if isinstance(reponse, dict):
                    reponse.setdefault("ok", int(code) == 0)
                    if int(code) != 0 and reponse.get("ok"):
                        reponse["ok"] = False
                    reponse["code"] = int(code)
                    return reponse
            except ValueError:
                pass
        lignes = [
            ligne.strip()
            for ligne in str(sortie or "").splitlines()
            if ligne.strip() and "[keycloak] JSON:" not in ligne
        ]
        detail = lignes[-1] if lignes else "sortie vide"
        if code == 127:
            detail = "Docker ou Python est absent sur le serveur."
        return {
            "ok": False,
            "error": f"Keycloak n'a pas répondu correctement (code {code}) : {detail}",
            "code": int(code),
            "output": "\n".join(lignes[-8:]),
        }

    def _keycloak_local_dir(self):
        return Path(self._resolve_local_workspace()) / "keycloak"

    def _keycloak_appel(self, action, extra_args=None, stdin_data=None):
        """Appelle le module Keycloak en local ou via le helper SSH."""
        extra_args = list(extra_args or [])
        try:
            if self._is_local_mode():
                script = (
                    Path(self._resolve_local_workspace()) / modes.SCRIPT_KEYCLOAK
                )
                if not script.is_file():
                    return {
                        "ok": False,
                        "error": (
                            f"{modes.SCRIPT_KEYCLOAK} est absent. "
                            "Mets à jour la suite, puis réessaie."
                        ),
                    }
                sous_action = action.replace("keycloak-", "", 1)
                commande = [
                    sys.executable,
                    str(script),
                    "--base",
                    str(self._keycloak_local_dir()),
                    sous_action,
                    *extra_args,
                ]
                process = executer_capture(
                    commande,
                    input=stdin_data,
                    capture_output=True,
                    timeout=900,
                )
                sortie = (process.stdout or "") + (process.stderr or "")
                return self._parse_keycloak_output(sortie, process.returncode)
            self._require_connection()
            remote_dir = self._ensure_remote_helper_ready()
            # Le module et son compose propre partent ensemble : Keycloak ne
            # depend plus du docker-compose.yml de la suite installee.
            for local_name, remote_rel, label in (
                (
                    modes.SCRIPT_KEYCLOAK,
                    modes.SCRIPT_KEYCLOAK,
                    "Module Keycloak",
                ),
                (
                    modes.SCRIPT_MODES,
                    modes.SCRIPT_MODES,
                    "Module des modes",
                ),
                (
                    modes.SCRIPT_ADRESSES,
                    modes.SCRIPT_ADRESSES,
                    "Adresses publiques",
                ),
                (
                    f"keycloak/{COMPOSE_KEYCLOAK_FILE}",
                    f"keycloak/{COMPOSE_KEYCLOAK_FILE}",
                    "Compose Keycloak",
                ),
            ):
                try:
                    local_kc = self._resolve_local_installer_file(local_name)
                    if local_kc.exists():
                        self._upload_module(
                            local_name,
                            f"{remote_dir}/{remote_rel}",
                            label,
                        )
                except Exception as exc:
                    self._log(f"{label} non envoye : {exc}")
            commande = self._helper_command(action, extra_args=extra_args)
            kwargs = {
                "timeout_sec": HELPER_TIMEOUTS.get(action, HELPER_TIMEOUT_DEFAUT),
                "log_output": False,
            }
            if stdin_data is not None:
                kwargs["stdin_data"] = stdin_data
            code, sortie = self._exec_remote_capture(commande, **kwargs)
            reponse = self._parse_keycloak_output(sortie, code)
            if isinstance(reponse, dict):
                reponse["command"] = commande
            return reponse
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"Keycloak n'a pas pu être joint : {exc}"}

    def keycloak_state(self):
        reponse = self._keycloak_appel("keycloak-status")
        if not isinstance(reponse, dict):
            return {"ok": False, "error": "Réponse Keycloak illisible."}
        if reponse.get("ok"):
            mode = reponse.get("mode") or "local"
            if mode != "externe":
                port = str(reponse.get("port") or modes.KEYCLOAK_PORT_DEFAUT)
                hote = modes.LOOPBACK if self._is_local_mode() else str(
                    self.state.get("host") or ""
                ).strip()
                if hote:
                    reponse["console_url"] = f"http://{hote}:{port}"
                    realm = str(reponse.get("realm") or "fabsuite")
                    # Émetteur local par défaut, utilisable aujourd'hui sans
                    # DNS ni certificat publics (ex. http://192.168.1.65:8080/...).
                    reponse["issuer_local"] = (
                        f"http://{hote}:{port}/realms/{realm}"
                    )
        return reponse

    def keycloak_action(self, action, params=None):
        """Pilote Keycloak : aucune donnée sensible dans le journal."""
        action = str(action or "").strip()
        params = params if isinstance(params, dict) else {}
        if action not in self.KEYCLOAK_ACTIONS:
            return {"ok": False, "error": f"Action Keycloak inconnue : {action}."}
        if getattr(self, "_keycloak_en_cours", False):
            return {
                "ok": False,
                "error": "Une action Keycloak est déjà en cours. Attends la fin, puis réessaie.",
            }
        self._keycloak_en_cours = True
        try:
            if action == "external":
                url = str(params.get("url") or "").strip()
                realm = str(params.get("realm") or "").strip()
                client_id = str(params.get("client_id") or "").strip()
                secret = str(params.get("secret") or "").strip()
                if not url.startswith(("http://", "https://")):
                    return {
                        "ok": False,
                        "error": "URL invalide : elle doit commencer par http:// ou https://.",
                    }
                if not realm or not client_id or not secret:
                    return {
                        "ok": False,
                        "error": "URL, realm, client et secret sont obligatoires.",
                    }
                reponse = self._keycloak_appel(
                    "keycloak-external",
                    [
                        "--url",
                        url,
                        "--realm",
                        realm,
                        "--client-id",
                        client_id,
                        "--secret-stdin",
                    ],
                    stdin_data=secret + "\n",
                )
            elif action == "app_env":
                issuer = str(params.get("issuer") or "").strip()
                redirect_url = str(params.get("redirect_url") or "").strip()
                if not issuer.startswith(("http://", "https://")):
                    return {
                        "ok": False,
                        "error": "Émetteur OIDC invalide : il doit commencer par http:// ou https://.",
                    }
                if any(c in issuer for c in " \t\r\n") or len(issuer) > 300:
                    return {"ok": False, "error": "Émetteur OIDC invalide."}
                if redirect_url and (
                    not redirect_url.startswith(("http://", "https://"))
                    or any(c in redirect_url for c in " \t\r\n")
                ):
                    return {"ok": False, "error": "URL de retour invalide."}
                extra = ["--issuer", issuer]
                if redirect_url:
                    extra += ["--redirect-url", redirect_url]
                apps_param = params.get("apps")
                if apps_param is not None:
                    if isinstance(apps_param, str):
                        apps_param = [a for a in apps_param.split(",") if a.strip()]
                    if not isinstance(apps_param, (list, tuple)):
                        return {
                            "ok": False,
                            "error": "Applications à brancher invalides.",
                        }
                    apps_valides = tuple(modes.APP_IDS)
                    apps = []
                    for valeur in apps_param:
                        app_id = str(valeur or "").strip().lower()
                        if app_id and app_id not in apps:
                            if app_id not in apps_valides:
                                return {
                                    "ok": False,
                                    "error": f"Application inconnue : {app_id}.",
                                }
                            apps.append(app_id)
                    if apps:
                        extra += ["--apps", ",".join(apps)]
                reponse = self._keycloak_appel(
                    self.KEYCLOAK_ACTIONS[action], extra
                )
            else:
                extra = []
                mot_de_passe_stdin = None
                if action == "update":
                    version = str(params.get("version") or "").strip()
                    if version:
                        if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._-]{0,40}", version):
                            return {
                                "ok": False,
                                "error": "Version Keycloak invalide (exemple : 26.0).",
                            }
                        extra = ["--version", version]
                elif action in ("install", "reinstall"):
                    mot_de_passe = str(params.get("password") or "")
                    if mot_de_passe:
                        if any(c in mot_de_passe for c in "\r\n"):
                            return {
                                "ok": False,
                                "error": "Le mot de passe initial ne doit pas contenir de retour à la ligne.",
                            }
                        extra = ["--admin-password-stdin"]
                        mot_de_passe_stdin = mot_de_passe + "\n"
                reponse = self._keycloak_appel(
                    self.KEYCLOAK_ACTIONS[action],
                    extra,
                    stdin_data=mot_de_passe_stdin,
                )
        finally:
            self._keycloak_en_cours = False
        if reponse.get("ok"):
            messages = {
                "install": "Keycloak installé.",
                "reinstall": "Keycloak réinstallé, volumes conservés.",
                "start": "Keycloak démarré.",
                "stop": "Keycloak arrêté.",
                "repair": "Keycloak réparé.",
                "reset_password": "Mot de passe du compte partagé Keycloak changé.",
                "console_password": "Mot de passe de la console Keycloak lu.",
                "console_reset_password": "Mot de passe de la console Keycloak changé.",
                "backup": "Sauvegarde Keycloak exportée (base et realm).",
                "restore": "Keycloak restauré depuis la sauvegarde.",
                "update": "Keycloak mis à jour.",
                "external": "Bascule vers le Keycloak existant enregistrée.",
                "app_env": "Applications branchées sur Keycloak (redémarre-les pour appliquer).",
            }
            self._log(messages.get(action, "Action Keycloak terminée."))
        else:
            self._log(
                "Action Keycloak en échec : "
                + str(reponse.get("error") or "erreur inconnue")
            )
        # Le mot de passe partagé n'est jamais journalisé ni conservé ici.
        return reponse

    def suite_admin_reset(self, username="", password="", password_confirm=""):
        """Applique le même identifiant et mot de passe aux cinq apps du canal actif.

        Le travail est fait par `suite_admin.py` sur le serveur, même quand les
        applications sont arrêtées : aucun conteneur n'est touché ici. Le mot
        de passe part par stdin, n'est jamais placé dans la commande, ni dans
        le journal, ni dans la réponse au GUI.
        """
        if self._is_local_mode():
            return {
                "ok": False,
                "error": (
                    "Connecte-toi au serveur (mode SSH) pour changer le compte "
                    "de secours."
                ),
            }
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            return {"ok": False, "error": str(exc)}
        username = str(username or "").strip()
        password = str(password or "")
        password_confirm = str(password_confirm or "")
        erreur_nom = self._suite_admin_username_error(username)
        if erreur_nom:
            return {"ok": False, "error": erreur_nom}
        if not password:
            return {"ok": False, "error": "Saisissez un mot de passe."}
        if password != password_confirm:
            return {
                "ok": False,
                "error": "Les deux mots de passe ne correspondent pas.",
            }
        if len(password) < SUITE_ADMIN_MIN_PASSWORD:
            return {
                "ok": False,
                "error": (
                    "Le mot de passe doit contenir au moins "
                    f"{SUITE_ADMIN_MIN_PASSWORD} caractères."
                ),
            }
        # Un seul reset à la fois.
        if getattr(self, "_suite_admin_en_cours", False):
            return {
                "ok": False,
                "error": (
                    "La réinitialisation est déjà en cours. Attends la fin, puis "
                    "réessaie."
                ),
            }
        self._suite_admin_en_cours = True
        preflight = ""
        version_helper = ""
        commande = ""
        try:
            canal, etat, erreur = self._suite_admin_channel_info()
            if erreur:
                return {"ok": False, "error": erreur}
            remote_dir = self._ensure_remote_helper_ready()
            if canal == "beta":
                beta_script = self._beta_remote_script()
                try:
                    preflight, _chemin = self._ensure_beta_admin_module(remote_dir)
                except (NonConnecte, ConnexionSSHPerdue):
                    raise
                except Exception as exc:
                    preflight = (
                        "Contrôle de suite_admin.py beta impossible avant "
                        f"l'appel : {exc}"
                    )
                commande = (
                    f"NON_INTERACTIVE=1 bash {shlex.quote(beta_script)} "
                    "reset-suite-admin --confirm --username "
                    f"{shlex.quote(username)} --password-stdin"
                )
            else:
                try:
                    preflight, version_helper = self._ensure_remote_admin_module(
                        remote_dir
                    )
                except (NonConnecte, ConnexionSSHPerdue):
                    raise
                except Exception as exc:
                    preflight = (
                        "Contrôle de suite_admin.py impossible avant l'appel : "
                        f"{exc}"
                    )
                commande = self._helper_command(
                    "reset-suite-admin",
                    extra_args=[
                        "--confirm",
                        "--username",
                        username,
                        "--password-stdin",
                    ],
                )
            code, sortie = self._exec_remote_capture(
                commande,
                timeout_sec=300,
                stdin_data=password + "\n",
                log_output=False,
            )
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            return {
                "ok": False,
                "error": f"La réinitialisation n'a pas pu être faite : {exc}",
            }
        finally:
            self._suite_admin_en_cours = False
        resultat = self._parse_suite_admin_output(
            sortie, code, commande, secret=password
        )
        resultat.pop("password", None)
        resultat["preflight"] = preflight
        resultat["helper_version"] = version_helper
        resultat["channel"] = canal
        resultat["channel_label"] = "bêta" if canal == "beta" else "stable"
        resultat["username"] = username
        if resultat["ok"]:
            self._log(
                "Compte de secours des cinq applications réinitialisé "
                f"({resultat['channel_label']}, identifiant {username})."
            )
        else:
            detail = resultat.get("error") or "erreur inconnue"
            self._log(
                "Réinitialisation du compte de secours en échec : "
                + self._mask_suite_admin_secrets(detail, password)
            )
        for avertissement in resultat.get("warnings") or []:
            self._log(
                f"Compte de secours : {avertissement['app']} : "
                f"{avertissement['error']}"
            )
        return resultat

    def action_reset_pretgo_password(
        self, mode, password="", password_confirm="", confirmation=""
    ):
        """Réinitialise le compte admin PretGo, comme le CLI de secours.

        L'action est réservée à une session SSH active. Le mot de passe saisi
        n'est jamais placé dans la commande : il part par stdin, et la sortie
        distante est capturée sans être journalisée.
        """
        if self._is_local_mode():
            self._show_alert(
                "Réinitialisation du compte admin PretGo",
                "Cette action est disponible uniquement en mode SSH, avec la "
                "session du serveur.",
            )
            return
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            self._show_alert("Non connecté", str(exc))
            return

        mode = (mode or "").strip()
        confirmation = (confirmation or "").strip()
        password = password or ""
        password_confirm = password_confirm or ""
        if mode not in ("generated", "typed"):
            self._show_alert(
                "Réinitialisation refusée", "Type de mot de passe inconnu."
            )
            return
        if confirmation != PRETGO_APP_NAME:
            self._show_alert(
                "Confirmation refusée",
                f"Saisissez exactement « {PRETGO_APP_NAME} » pour confirmer. "
                "Aucune modification n'a été faite.",
            )
            return
        if mode == "typed":
            if not password:
                self._show_alert(
                    "Réinitialisation refusée", "Saisissez un mot de passe."
                )
                return
            if password != password_confirm:
                self._show_alert(
                    "Réinitialisation refusée",
                    "Les deux mots de passe ne correspondent pas.",
                )
                return
            if password == "1234" or len(password) < 6:
                self._show_alert(
                    "Réinitialisation refusée",
                    "Le mot de passe doit contenir au moins 6 caractères et "
                    "ne pas être « 1234 ».",
                )
                return

        self._run_async(
            "Réinitialisation admin PretGo",
            lambda: self._reset_pretgo_password_worker(mode, password),
        )

    @staticmethod
    def _parse_pretgo_reset_output(sortie, code, mode):
        """Extrait le résultat utile de `reset-password` sans journaliser la sortie."""
        version = ""
        sauvegarde = ""
        mot_de_passe = ""
        erreurs = []
        for ligne in (sortie or "").splitlines():
            ligne = ligne.strip()
            if not ligne:
                continue
            if ligne.startswith("[OK] pretgo :"):
                reste = ligne.split(":", 1)[1].strip()
                correspondance = re.match(
                    r"version\s+([^,]+?)\s*,\s*sauvegarde\s+(.+)$", reste
                )
                if correspondance:
                    version = correspondance.group(1).strip()
                    sauvegarde = correspondance.group(2).strip()
            elif ligne.startswith("Mot de passe généré"):
                _, separateur, valeur = ligne.partition(":")
                if separateur:
                    mot_de_passe = valeur.strip()
            elif ligne.startswith("ERREUR") or ligne.startswith("[ERREUR]"):
                erreurs.append(ligne)
            elif ligne.startswith("Restaurez une sauvegarde"):
                erreurs.append(ligne)

        ok = code == 0 and bool(version)
        if ok and mode == "generated" and not mot_de_passe:
            ok = False
            erreurs.append(
                "Le mot de passe temporaire n'a pas été reçu ; aucune valeur "
                "n'est affichée par sécurité."
            )
        if not ok and code == 0 and not erreurs:
            erreurs.append(
                "La commande a répondu sans confirmer la modification ; "
                "vérifiez l'état du serveur avant de réessayer."
            )
        if not ok and code != 0 and not erreurs:
            erreurs.append(f"La commande a échoué (code {code}).")
        if not ok:
            mot_de_passe = ""
        return {
            "ok": ok,
            "mode": mode,
            "version": version,
            "sauvegarde": sauvegarde,
            "password": mot_de_passe,
            "detail": "\n".join(erreurs),
        }

    def _reset_pretgo_password_worker(self, mode, password):
        self._log("Réinitialisation du compte admin PretGo...")
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            option = "--generate" if mode == "generated" else "--password-stdin"
            commande = self._helper_command(f"reset-password --confirm {option}")
            code, sortie = self._exec_remote_capture(
                commande,
                timeout_sec=300,
                stdin_data=(password + "\n") if mode == "typed" else None,
                log_output=False,
            )
        except (NonConnecte, ConnexionSSHPerdue):
            raise
        except Exception as exc:
            self._show_alert(
                "Réinitialisation impossible",
                f"Impossible de réinitialiser le compte admin PretGo : {exc}",
            )
            raise RuntimeError("réinitialisation admin PretGo impossible") from exc

        resultat = self._parse_pretgo_reset_output(sortie, code, mode)
        if resultat["ok"]:
            self._log(
                "Compte admin PretGo réinitialisé"
                + (f" (version {resultat['version']})" if resultat["version"] else "")
                + (
                    f", sauvegarde {resultat['sauvegarde']}"
                    if resultat["sauvegarde"]
                    else ""
                )
                + "."
            )
        else:
            self._log("Réinitialisation admin PretGo en échec.")
        self._show_pretgo_reset_result(resultat)

    @staticmethod
    def _show_pretgo_reset_result(resultat):
        """Affiche le résultat une seule fois, sans journaliser le mot de passe."""
        try:
            eel.show_pretgo_reset_result(resultat)()
        except Exception:
            # Ne jamais recopier le résultat dans les logs : il peut contenir
            # le mot de passe temporaire affiché une seule fois.
            pass

    @staticmethod
    def _parse_verify_output(sortie):
        """Extrait le bilan et les snapshots invalides de `verify --all`."""
        bilan = ""
        invalides = {}
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if not ligne.startswith("[verify] "):
                continue
            texte = ligne[len("[verify] "):]
            if texte.startswith("bilan:"):
                bilan = texte.split("bilan:", 1)[1].strip()
                continue
            if texte.endswith(": ok") or ": ok (" in texte:
                continue
            nom, separateur, detail = texte.partition(":")
            if not separateur:
                continue
            nom = nom.strip()
            detail = detail.strip()
            if not nom:
                continue
            if detail.startswith("INVALIDE"):
                invalides.setdefault(nom, [])
                continue
            invalides.setdefault(nom, []).append(detail)
        return {"bilan": bilan, "invalides": invalides}

    @staticmethod
    def _verify_a_aucun_snapshot(sortie):
        """Vrai si `verify --all` s'est arrete faute de snapshot a controler."""
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if ligne.startswith("[verify] ") and "aucun snapshot" in ligne.lower():
                return True
        return False

    def _request_verify_state_refresh(self):
        """Demande au front de relire l'etat du timer apres une verification."""
        self._request_front_refresh("refreshVerifyTimerState")

    def _verify_worker(self):
        try:
            self._verify_worker_run()
        finally:
            self._request_verify_state_refresh()
            self._request_notify_state_refresh()

    def _verify_worker_run(self):
        self._log("Verification des snapshots: verify --all en cours...")
        try:
            self._require_connection()
            code, sortie = self._exec_action_recente(
                "verify",
                extra_args=["--all", "--manual"],
                timeout_sec=900,
            )
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la verification", "[verify]")
            raise RuntimeError(f"verification interrompue: {exc}") from exc
        except HelperTropAncien as exc:
            self._show_alert("Verification impossible", str(exc))
            raise RuntimeError("verification indisponible (helper ancien)") from exc
        except Exception as exc:
            self._log(f"Verification: echec technique ({exc})")
            self._show_alert(
                "Verification impossible",
                self._message_echec_action(
                    "Aucun marqueur de dégradation n'est posé."
                ),
            )
            raise RuntimeError("verification impossible") from exc

        resultat = self._parse_verify_output(sortie)
        bilan = resultat["bilan"]
        if code == 0:
            # Verification saine : l'anti-rebond `verify` est reinitialise pour
            # qu'une nouvelle degradation soit notifiee.
            self._reset_notify_rebond("verify")
            self._log(f"Verification terminee: {bilan or 'snapshots valides'}.")
            self._show_alert(
                "Snapshots valides",
                f"Verification terminee : {bilan or 'tous les snapshots sont valides'}.\n\n"
                "Toutes les archives et bases SQLite sont saines.",
            )
            return

        # Le module reserve le code 3 aux snapshots reellement degrades ; 2
        # signifie « verification impossible » (aucun snapshot, arguments,
        # module ancien) et ne doit pas etre presente comme une degradation.
        if code != 3:
            # Le code 2 couvre aussi le cas courant d'un serveur sans snapshot :
            # ce n'est pas une verification impossible a diagnostiquer, il suffit
            # de lancer une sauvegarde.
            if self._verify_a_aucun_snapshot(sortie):
                self._show_alert(
                    "Aucun snapshot",
                    "Aucun snapshot a verifier : lance d'abord une sauvegarde, "
                    "puis relance la verification.\n\n"
                    "Aucun marqueur de degradation n'est pose.",
                )
                raise RuntimeError("aucun snapshot a verifier")
            for ligne in self._lignes_techniques(sortie, ("[verify]",)):
                self._log(f"[verify] {ligne}")
            cause = self._cause_lisible(sortie)
            message = f"La verification n'a pas pu s'executer (code {code})."
            if cause:
                message += f"\n\nCause : {cause}."
            self._show_alert(
                "Verification impossible",
                message + "\n\n"
                "Corrige la cause (dossier de sauvegarde, arguments ou module "
                "a jour), puis relance. Si le message revient, clique sur "
                "« ↑ Upload fichiers ».\n\n"
                "Aucun marqueur de degradation n'est pose.",
            )
            raise RuntimeError(f"verification impossible (code {code})")

        lignes = []
        for nom, details in resultat["invalides"].items():
            lignes.append(f"- {nom}")
            lignes.extend(f"  {detail}" for detail in details[:3])
        detail_txt = "\n".join(lignes) or "Consulte le journal [verify] pour le detail."
        self._show_alert(
            "Snapshots degrades",
            f"Verification terminee : {bilan or f'code {code}'}.\n\n"
            f"{detail_txt}\n\n"
            "Ces snapshots ne seront jamais supprimes. Clique sur « Mettre de "
            "cote les snapshots invalides » pour les deplacer dans "
            "<racine>/invalides (confirmation et inventaire avant), puis "
            "relance « Verifier les snapshots » : le marqueur jaune disparaitra "
            "si la verification complete est saine.",
        )
        raise RuntimeError(f"snapshots degrades ({bilan or code})")

    def action_verify_snapshots(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Verification des snapshots")
            return
        self._run_async("Verification snapshots", self._verify_worker)

    @staticmethod
    def _parse_drill_output(sortie):
        """Extrait le resultat de `suite_backup.py drill` (aucune supposition)."""
        resultat = {
            "snapshot": "",
            "name": "",
            "root": "",
            "duration": None,
            "volumes": [],
            "databases": None,
            "ok": False,
            "aucun_snapshot": False,
            "errors": [],
            "echec": "",
        }
        for ligne in (sortie or "").splitlines():
            texte = ligne.strip()
            if not texte.startswith("[drill] "):
                continue
            texte = texte[len("[drill] "):].strip()
            if texte.startswith("racine: "):
                resultat["root"] = texte[len("racine: "):].strip()
                continue
            if texte.startswith("snapshot: "):
                resultat["snapshot"] = texte[len("snapshot: "):].strip()
                resultat["name"] = resultat["snapshot"].rstrip("/").rsplit("/", 1)[-1]
                continue
            if texte.startswith("volume: "):
                volume = texte[len("volume: "):].strip()
                if volume:
                    resultat["volumes"].append(volume)
                continue
            if texte.startswith("bases: "):
                nombre = re.search(r"\d+", texte)
                if nombre:
                    resultat["databases"] = int(nombre.group(0))
                continue
            if texte.startswith("duree: "):
                duree = re.search(r"\d+(?:[.,]\d+)?", texte)
                if duree:
                    resultat["duration"] = float(
                        duree.group(0).replace(",", ".")
                    )
                continue
            if texte == "statut: ok":
                resultat["ok"] = True
                continue
            if "aucun snapshot valide" in texte.lower():
                resultat["aucun_snapshot"] = True
            if texte.startswith("ERROR:"):
                erreur = texte[len("ERROR:"):].strip()
                if erreur:
                    resultat["errors"].append(erreur)
                continue
            if texte.startswith("ECHEC"):
                detail = texte[len("ECHEC"):].strip(" :\t")
                if detail:
                    resultat["echec"] = detail
        return resultat

    @staticmethod
    def _date_snapshot_drill(nom):
        """Date lisible d'un snapshot `suite-AAAA-MM-JJ-HHMMSS`."""
        correspondance = re.match(
            r"^suite-(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})(\d{2})"
            r"(?:-[A-Za-z0-9._-]+)?$",
            nom or "",
        )
        if not correspondance:
            return ""
        try:
            cree = datetime(*(int(valeur) for valeur in correspondance.groups()))
        except ValueError:
            return ""
        return cree.strftime("%d/%m/%Y à %H:%M")

    @classmethod
    def _message_drill_reussi(cls, resultat):
        """Resultat du test en clair : snapshot, volumes, bases, duree."""
        nom = resultat["name"] or "snapshot"
        date = cls._date_snapshot_drill(nom)
        lignes = [f"Snapshot testé : {nom}" + (f" — {date}" if date else "")]
        if resultat["volumes"]:
            lignes.append(
                "Applications / rôles restaurés : "
                + ", ".join(resultat["volumes"])
            )
        else:
            lignes.append("Applications / rôles restaurés : aucun volume listé")
        if resultat["databases"] is not None:
            lignes.append(f"Bases SQLite vérifiées : {resultat['databases']}")
        if resultat["duration"] is not None:
            lignes.append(
                "Durée : " + f"{resultat['duration']:.2f} s".replace(".", ",")
            )
        lignes.append(
            "Le dossier temporaire d'essai a été supprimé : les données en "
            "service n'ont pas été touchées."
        )
        lignes.append("Statut : OK")
        return "\n".join(lignes)

    @classmethod
    def _message_drill_echec(cls, resultat, code):
        """Echec du test en clair : code, snapshot teste et cause lisible."""
        raison = ""
        if resultat["errors"]:
            raison = resultat["errors"][0]
        elif resultat["echec"]:
            raison = resultat["echec"]
        elif code == 0:
            raison = "sortie du helper incomplète"
        message = f"Le test de restauration n'a pas abouti (code {code})."
        if resultat["name"]:
            date = cls._date_snapshot_drill(resultat["name"])
            message += "\n\nSnapshot testé : " + resultat["name"]
            if date:
                message += f" — {date}"
        if raison:
            message += f"\n\nCause : {raison}."
        message += (
            "\n\nAucune donnée en service n'a été modifiée : l'essai se fait "
            "dans un dossier temporaire, supprimé après le contrôle.\n\n"
            "Vérifie le journal [drill], corrige la cause (snapshot dégradé, "
            "espace disque) puis relance. Si le message revient, clique sur "
            "« ↑ Upload fichiers »."
        )
        return message

    def _drill_worker(self):
        """Restaure pour de vrai le dernier snapshot valide, sans toucher a la prod."""
        self._log(
            "Test de restauration: restauration d'essai du dernier snapshot "
            "valide..."
        )
        try:
            self._require_connection()
            code, sortie = self._exec_action_recente(
                "drill", timeout_sec=HELPER_TIMEOUTS["drill"]
            )
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("le test de restauration", "[drill]")
            raise RuntimeError(f"test de restauration interrompu: {exc}") from exc
        except HelperTropAncien as exc:
            self._show_alert("Test de restauration impossible", str(exc))
            raise RuntimeError(
                "test de restauration indisponible (helper ancien)"
            ) from exc
        except Exception as exc:
            if "annulee" in str(exc):
                self._show_alert(
                    "Test de restauration interrompu",
                    "Action annulée côté GUI. Le helper peut continuer sur le "
                    "serveur : vérifie le journal [drill] avant de relancer.\n\n"
                    "Aucune donnée en service n'a été modifiée.",
                )
                raise RuntimeError(f"test de restauration annule: {exc}") from exc
            self._log(f"Test de restauration: echec technique ({exc})")
            self._show_alert(
                "Test de restauration impossible",
                self._message_echec_action(
                    "Aucune donnée en service n'a été modifiée."
                ),
            )
            raise RuntimeError("test de restauration impossible") from exc

        resultat = self._parse_drill_output(sortie)
        if resultat["aucun_snapshot"]:
            racine = resultat["root"] or "(dossier de sauvegarde du serveur)"
            self._show_alert(
                "Aucun snapshot valide à tester",
                "Aucun snapshot valide à tester — lance une sauvegarde "
                "d'abord.\n\n"
                "Clique sur « Sauvegarder » dans la carte « Sauvegarde & "
                "restauration », attends la fin du snapshot, puis relance "
                "« Tester la restauration ».\n\n"
                f"Dossier des sauvegardes : {racine}\n\n"
                "Rien n'a été modifié.",
            )
            raise RuntimeError("aucun snapshot valide a tester")

        if code == 0 and resultat["ok"]:
            self._log("Test de restauration reussi.")
            self._show_alert(
                "Test de restauration réussi",
                self._message_drill_reussi(resultat),
            )
            return

        self._show_alert(
            "Test de restauration en échec",
            self._message_drill_echec(resultat, code),
        )
        raise RuntimeError(f"test de restauration en echec (code {code})")

    def action_test_restore(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Test de restauration")
            return
        self._run_async("Test de restauration", self._drill_worker)

    @staticmethod
    def _parse_quarantine_inventory(sortie):
        """Lit l'inventaire JSON emis par `suite_backup.py quarantine`."""
        snapshots = []
        racine = ""
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if ligne.startswith("[quarantine] racine:"):
                racine = ligne.split(":", 1)[1].strip()
                continue
            if not ligne.startswith("[quarantine] snapshot:"):
                continue
            try:
                entree = json.loads(ligne.split(":", 1)[1].strip())
            except (TypeError, ValueError):
                continue
            if isinstance(entree, dict):
                snapshots.append(entree)
        return racine, snapshots

    def quarantine_invalid_snapshots_preview(self):
        """Inventaire lecture seule affiche avant toute mise de cote."""
        if self._is_local_mode():
            return {
                "error": "La mise de cote est disponible uniquement en mode "
                "Serveur SSH."
            }
        try:
            self._require_connection()
            code, sortie = self._exec_action_recente(
                "quarantine",
                extra_args=["--inventory"],
                timeout_sec=900,
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except HelperTropAncien as exc:
            return {"error": str(exc)}
        except Exception as exc:
            # Le detail (shell, droits, chemin) va au journal ; la fenetre
            # destinee a Steven ne montre qu'un message utilisable.
            self._log(f"Inventaire des snapshots invalides: {exc}")
            return {
                "error": self._message_echec_action(
                    "Rien n'a été déplacé ni supprimé."
                )
            }

        racine, snapshots = self._parse_quarantine_inventory(sortie)
        if code != 0 and not snapshots:
            for ligne in self._lignes_techniques(sortie):
                self._log(ligne)
            return {
                "error": "L'inventaire des snapshots invalides n'a pas pu être "
                "lu.\n\n"
                + self._message_echec_action(
                    "Rien n'a été déplacé ni supprimé."
                )
            }
        return {"root": racine, "snapshots": snapshots}

    def action_quarantine_invalid_snapshots(self, names=None):
        if self._is_local_mode():
            self._show_ssh_only_info("Mise de cote des snapshots invalides")
            return
        # La confirmation porte sur l'inventaire affiche : seuls ces noms
        # seront transmis. Une liste vide (appel direct) laisse le helper
        # recalculer l'inventaire, comme en ligne de commande.
        noms = [str(nom) for nom in (names or []) if str(nom).strip()]
        self._run_async(
            "Mise de cote des snapshots invalides",
            lambda: self._quarantine_worker(noms),
        )

    def _quarantine_worker(self, names=None):
        self._log(
            "Mise de cote des snapshots invalides (deplacement, aucune suppression)..."
        )
        extra = ["--confirm"]
        for nom in (names or []):
            if str(nom).strip():
                extra.extend(["--name", str(nom)])
        try:
            self._require_connection()
            code, sortie = self._exec_action_recente(
                "quarantine",
                extra_args=extra,
                timeout_sec=900,
            )
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la mise de cote", "[quarantine]")
            raise RuntimeError(f"mise de cote interrompue: {exc}") from exc
        except HelperTropAncien as exc:
            self._show_alert("Mise de cote impossible", str(exc))
            raise RuntimeError("mise de cote impossible (argument ou helper)") from exc
        except Exception as exc:
            self._log(f"Mise de cote: echec technique ({exc})")
            self._show_alert(
                "Mise de cote impossible",
                self._message_echec_action(
                    "Aucun snapshot, aucun fichier et aucune donnée n'ont été "
                    "supprimés."
                ),
            )
            raise RuntimeError("mise de cote impossible") from exc

        deplaces = []
        refuses = []
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if ligne.startswith("[quarantine] deplace="):
                deplaces.append(ligne.split("=", 1)[1])
            elif ligne.startswith("[quarantine] refuse="):
                refuses.append(ligne.split("=", 1)[1])

        self._request_verify_state_refresh()
        self._request_backup_state_refresh()
        self._request_notify_state_refresh()

        if code != 0:
            details = []
            if deplaces:
                details.append(
                    "Deplaces :\n" + "\n".join(f"- {item}" for item in deplaces)
                )
            if refuses:
                details.append(
                    "Refuses :\n" + "\n".join(f"- {item}" for item in refuses)
                )
            self._show_alert(
                "Mise de cote incomplete",
                "Certains snapshots n'ont pas pu etre deplaces.\n\n"
                + ("\n\n".join(details) or "Consulte le journal [quarantine].")
                + "\n\nAucun fichier n'a ete supprime. Corrige la cause "
                "indiquee (destination deja presente, droits) puis relance.",
            )
            raise RuntimeError(f"mise de cote incomplete (code {code})")

        if not deplaces:
            self._show_alert(
                "Aucun snapshot invalide",
                "Aucun snapshot invalide n'est reste a mettre de cote.\n\n"
                "Relance « Verifier les snapshots » pour confirmer que la "
                "verification complete est saine.",
            )
            return

        self._show_alert(
            "Snapshots mis de cote",
            "Deplaces dans <racine>/invalides (aucune suppression) :\n"
            + "\n".join(f"- {item}" for item in deplaces)
            +             "\n\nACTION : clique maintenant sur « Verifier les snapshots ». "
            "Si le bilan est sain, le marqueur degrade disparait ; le voyant "
            "passe au vert quand le timer de verification est actif, et le "
            "bilan manuel reste date sinon. « Acquitter les alertes » n'est "
            "plus necessaire.",
        )

    def _clear_markers_worker(self):
        self._log("Acquittement des marqueurs backup-failed / verify-degrade...")
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            code, sortie = self._exec_remote_capture(
                self._helper_command("clear-markers"), timeout_sec=300
            )
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("l'acquittement", "[markers]")
            raise RuntimeError(f"acquittement interrompu: {exc}") from exc
        except Exception as exc:
            self._show_alert(
                "Acquittement impossible",
                f"Impossible d'acquitter les alertes: {exc}",
            )
            raise RuntimeError("acquittement impossible") from exc

        supprimes = []
        refuses = []
        conserves = []
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if ligne.startswith("[markers] supprime="):
                supprimes.append(ligne.split("=", 1)[1])
            elif ligne.startswith("[markers] refuse="):
                refuses.append(ligne.split("=", 1)[1])
            elif ligne.startswith("[markers] conserve="):
                conserves.append(ligne.split("=", 1)[1])

        # Les lignes d'etat doivent refleter la disparition des marqueurs et
        # l'anti-rebond des notifications.
        self._request_verify_state_refresh()
        self._request_backup_state_refresh()
        self._request_notify_state_refresh()

        if code != 0:
            details = []
            if supprimes:
                details.append("Supprimes : " + ", ".join(supprimes))
            if conserves:
                details.append(
                    "Conserves (condition non remplie) :\n"
                    + "\n".join(f"- {item}" for item in conserves)
                )
            if refuses:
                details.append(
                    "Refuses (securite) :\n"
                    + "\n".join(f"- {item}" for item in refuses)
                )
            if not details:
                details.append("Consulte le journal [markers].")
            verify_conserve = any("verify-degrade" in item for item in conserves)
            backup_conserve = any("backup-failed" in item for item in conserves)
            verify_impossible = any(
                "verification impossible" in item or "code 2" in item
                for item in conserves
            )
            explication = []
            if verify_conserve:
                explication.append(
                    "Le marqueur verify-degrade reste car la verification "
                    "complete n'est pas saine : "
                    + (
                        "verification impossible (aucun snapshot valide ou "
                        "erreur serveur), aucun snapshot invalide a mettre de "
                        "cote."
                        if verify_impossible
                        else "des snapshots invalides sont encore actifs."
                    )
                )
            if backup_conserve:
                explication.append(
                    "Le marqueur backup-failed reste car aucun snapshot valide "
                    "n'a ete cree depuis l'echec."
                )
            self._show_alert(
                "Acquittement partiel",
                ("\n".join(explication) + "\n\n" if explication else "")
                + "Details :\n"
                + "\n".join(f"- {item}" for item in conserves + refuses)
                + "\n\nACTION :"
                + (
                    (
                        " corrige la cause de la verification impossible "
                        "(cree un snapshot avec « Sauvegarder »), puis relance "
                        "« Verifier les snapshots »."
                        if verify_impossible
                        else " clique sur « Mettre de cote les snapshots "
                        "invalides », puis sur « Verifier les snapshots »."
                    )
                    if verify_conserve
                    else ""
                )
                + (
                    " clique sur « Sauvegarder » pour creer un snapshot valide."
                    if backup_conserve
                    else ""
                )
                + " Aucun marqueur n'a ete supprime par cette tentative.",
            )
            raise RuntimeError(f"acquittement refuse (code {code})")

        if supprimes:
            detail = "\n".join(f"- {chemin}" for chemin in supprimes)
            suffixe = (
                "\n\nNon supprimes (securite) : " + ", ".join(refuses)
                if refuses
                else ""
            )
            self._show_alert(
                "Alertes acquittees",
                f"Marqueurs supprimes :\n{detail}{suffixe}\n\n"
                "Relance une verification ou un backup avant de te fier a nouveau a l'etat.",
            )
            return

        if refuses:
            self._show_alert(
                "Acquittement refuse",
                "Les marqueurs suivants sont des liens symboliques et n'ont pas "
                "ete supprimes :\n" + "\n".join(f"- {chemin}" for chemin in refuses),
            )
            return

        self._show_alert(
            "Aucun marqueur",
            "Aucun marqueur backup-failed ou verify-degrade a acquitter.",
        )

    def action_clear_markers(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Acquittement des alertes")
            return
        self._run_async("Acquittement des alertes", self._clear_markers_worker)

    @staticmethod
    def _parse_key_values(sortie, prefixe):
        """Dictionnaire des lignes `[prefixe] cle=valeur` du helper."""
        valeurs = {}
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if not ligne.startswith(prefixe) or "=" not in ligne:
                continue
            cle, valeur = ligne[len(prefixe):].split("=", 1)
            valeurs[cle.strip()] = valeur.strip()
        return valeurs

    @classmethod
    def _parse_timer_status(cls, sortie, prefixe="[verify-timer] "):
        """Parse les lignes `[prefixe] cle=valeur` du helper."""
        valeurs = cls._parse_key_values(sortie, prefixe)
        return {
            "installed": valeurs.get("installed") == "1",
            "active": valeurs.get("active", ""),
            "enabled": valeurs.get("enabled", ""),
            "next": valeurs.get("next", ""),
            "calendar": valeurs.get("calendar", ""),
            "randomized": valeurs.get("randomized", ""),
            "last_trigger": valeurs.get("last_trigger", ""),
            "last_result": valeurs.get("result", ""),
            "last_code": valeurs.get("result_code", ""),
            "last_run": valeurs.get("result_at", ""),
            "marker": valeurs.get("marker", ""),
            "marker_at": valeurs.get("marker_at", ""),
            "manual_at": valeurs.get("manual_at", ""),
            "manual_result": valeurs.get("manual_result", ""),
            "manual_code": valeurs.get("manual_code", ""),
            "manual_bilan": valeurs.get("manual_bilan", ""),
            "backup_dir": valeurs.get("backup_dir", ""),
            "hint": valeurs.get("hint", ""),
        }

    def verify_timer_status(self):
        """Etat du timer de verification : prochaine execution, dernier
        resultat et marqueur `verify-degrade`, lus par le helper."""
        if self._is_local_mode():
            return {
                "error": "L'etat du timer est disponible uniquement en mode Serveur SSH."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            code, sortie = self._exec_remote_capture(
                self._helper_command("verify-timer-status"),
                timeout_sec=60,
                log_output=False,
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de lire l'etat du timer: {exc}"}

        etat = self._parse_timer_status(sortie, "[verify-timer] ")
        if code != 0 and not etat["installed"]:
            return {"error": f"Impossible de lire l'etat du timer (code {code})."}
        return etat

    def backup_timer_status(self):
        """Etat du timer de snapshots : prochaine execution et dernier resultat."""
        if self._is_local_mode():
            return {
                "error": "L'etat du timer est disponible uniquement en mode Serveur SSH."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            code, sortie = self._exec_remote_capture(
                self._helper_command("backup-timer-status"),
                timeout_sec=60,
                log_output=False,
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de lire l'etat du timer: {exc}"}

        etat = self._parse_timer_status(sortie, "[backup-timer] ")
        if code != 0 and not etat["installed"]:
            return {"error": f"Impossible de lire l'etat du timer (code {code})."}
        return etat

    # ─── Entretien hebdomadaire (onglet Sante) ───

    def entretien_status(self):
        """Dernier passage, prochain passage et reglages de l'entretien."""
        if self._is_local_mode():
            return {"error": "L'entretien se lit en mode Serveur SSH."}
        try:
            self._require_connection()
            code, sortie = self._run_helper_action_capture(
                "maintenance-timer-status", timeout_sec=60
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de lire l'entretien : {exc}"}

        valeurs = self._parse_key_values(sortie, "[maintenance-timer] ")
        if not valeurs:
            return {
                "error": "Le helper ne connait pas encore l'entretien : mets le "
                "lanceur a jour, puis reessaie."
            }
        timer = self._parse_timer_status(sortie, "[maintenance-timer] ")
        dernier = {}
        try:
            dernier = json.loads(valeurs.get("state_content") or "{}")
        except ValueError:
            dernier = {}
        if code != 0 and not timer.get("installed"):
            return {"error": f"Impossible de lire l'entretien (code {code})."}
        return {
            "installed": bool(timer.get("installed")),
            "active": timer.get("active", ""),
            "enabled": timer.get("enabled", ""),
            "next": timer.get("next", ""),
            "last_trigger": timer.get("last_trigger", ""),
            "last_result": timer.get("last_result", ""),
            "last_run": timer.get("last_run", ""),
            "calendar": valeurs.get("calendar", ""),
            "invalid_age_days": valeurs.get("invalid_age_days", ""),
            "journal_max": valeurs.get("journal_max", ""),
            "dernier": dernier if isinstance(dernier, dict) else {},
            "error": "",
        }

    @staticmethod
    def _parse_entretien_rapport(sortie):
        """Derniere ligne JSON du module d'entretien, sinon un rapport vide."""
        for ligne in reversed((sortie or "").splitlines()):
            texte = ligne.strip()
            if texte.startswith("{") and texte.endswith("}"):
                try:
                    return json.loads(texte)
                except ValueError:
                    continue
        return {}

    @staticmethod
    def _conseil_entretien(refus):
        """Phrase d'action quand des etapes demandent le mot de passe."""
        if not refus:
            return ""
        etapes = {
            item.get("etape")
            for item in refus
            if isinstance(item, dict) and item.get("etape")
        }
        if etapes and etapes <= {"journaux", "services"}:
            return (
                "Les journaux et les services demandent le mot de passe "
                "administrateur du serveur. Le passage automatique du dimanche "
                "les fera. Pour les faire maintenant, clique sur « Mettre à jour "
                "la suite » : le lanceur demandera ce mot de passe. Rien d'autre "
                "n'a échoué."
            )
        return (
            "Certaines étapes n'ont pas été faites : le détail est dans le "
            "journal de l'entretien. Rien d'autre n'a été modifié."
        )

    def entretien_run(self, dry_run=True):
        """Analyse ou menage, lance maintenant. Aucun conteneur n'est arrete."""
        if self._is_local_mode():
            return {
                "ok": False,
                "message": "L'entretien se pilote en mode Serveur SSH.",
                "action": "Connecte-toi au serveur, puis réessaie.",
            }
        try:
            self._require_connection()
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            return {
                "ok": False,
                "message": str(exc),
                "action": "Vérifie la connexion, puis réessaie.",
            }
        if self._action_running:
            return {
                "ok": False,
                "message": "Une autre action est en cours.",
                "action": "Attends la fin, puis réessaie.",
            }
        try:
            remote_dir = self._ensure_remote_helper_ready()
            self._upload_module(
                modes.SCRIPT_ENTRETIEN,
                f"{remote_dir}/{modes.SCRIPT_ENTRETIEN}",
                "Module d'entretien",
            )
            action = "entretien-analyse" if dry_run else "entretien-appliquer"
            code, sortie = self._run_helper_action_capture(action, timeout_sec=900)
        except NonConnecte as exc:
            return {"ok": False, "message": str(exc), "action": "Reconnecte-toi, puis réessaie."}
        except ConnexionSSHPerdue as exc:
            return {
                "ok": False,
                "message": f"Connexion perdue : {exc.detail}",
                "action": "Reconnecte-toi, puis réessaie.",
            }
        except SudoMotDePasseRefuse as exc:
            return {
                "ok": False,
                "message": str(exc),
                "action": (
                    "Saisis le mot de passe administrateur dans le champ « Sudo » "
                    "de la section Avancé, puis réessaie."
                ),
            }
        except Exception as exc:
            return {
                "ok": False,
                "message": f"L'entretien n'a pas pu démarrer : {exc}",
                "action": "Vérifie la connexion, puis réessaie.",
            }

        rapport = self._parse_entretien_rapport(sortie)
        if not rapport:
            raison = self._cause_lisible(sortie, prefixes=("[entretien]",))
            return {
                "ok": False,
                "message": raison or "La routine d'entretien n'a pas répondu.",
                "action": "Vérifie que le lanceur est à jour, puis réessaie.",
            }
        refus = rapport.get("refusees") or []
        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "message": (
                "Analyse terminée : rien n'a été supprimé."
                if dry_run
                else "Entretien fait."
            ),
            "action": self._conseil_entretien(refus),
            "refus": refus,
            "lignes": [
                ligne.strip()
                for ligne in sortie.splitlines()
                if ligne.strip().startswith("[entretien]")
            ][:10],
            "rapport": rapport,
            "code": code,
        }

    def entretien_save_settings(self, values):
        """Enregistre les reglages, puis reinstalle le timer d'entretien."""
        valeurs = values if isinstance(values, dict) else {}
        a_enregistrer = {}
        age = str(valeurs.get("invalid_age_days", "")).strip()
        if age:
            if not age.isdigit() or not 0 <= int(age) <= 3650:
                return {
                    "ok": False,
                    "message": "L'âge doit être un nombre de jours.",
                    "action": "Écris un nombre entre 0 et 3650, puis réessaie.",
                }
            a_enregistrer["FABSUITE_MAINTENANCE_INVALID_AGE_DAYS"] = age
        taille = str(valeurs.get("journal_max", "")).strip().upper()
        if taille:
            if not re.fullmatch(r"[0-9]+[KMG]", taille):
                return {
                    "ok": False,
                    "message": "La taille des journaux n'est pas valide.",
                    "action": "Écris un nombre suivi de K, M ou G (par exemple 300M), puis réessaie.",
                }
            a_enregistrer["FABSUITE_MAINTENANCE_JOURNAL_MAX"] = taille
        heure = str(valeurs.get("heure", "")).strip()
        if heure:
            if not re.fullmatch(r"([01]?[0-9]|2[0-3]):[0-5][0-9]", heure):
                return {
                    "ok": False,
                    "message": "L'heure doit être au format HH:MM.",
                    "action": "Choisis une heure, puis réessaie.",
                }
            heures, minutes = heure.split(":")
            a_enregistrer["FABSUITE_MAINTENANCE_ON_CALENDAR"] = (
                f"Sun *-*-* {int(heures):02d}:{minutes}:00"
            )
        if not a_enregistrer:
            return {"ok": False, "message": "Rien à enregistrer.", "action": "Change une valeur, puis réessaie."}
        try:
            resultat = self.health_save_env(a_enregistrer)
        except Exception as exc:
            return {"ok": False, "message": f"Enregistrement impossible : {exc}", "action": "Réessaie dans un instant."}
        if resultat.get("error"):
            return {"ok": False, "message": resultat["error"], "action": "Vérifie le fichier d'environnement, puis réessaie."}
        try:
            self._require_connection()
            code, sortie = self._run_helper_action_capture(
                "install-maintenance-timer", timeout_sec=180
            )
        except (NonConnecte, ConnexionSSHPerdue) as exc:
            return {"ok": False, "message": str(exc), "action": "Reconnecte-toi, puis réessaie."}
        except SudoMotDePasseRefuse as exc:
            return {
                "ok": False,
                "message": str(exc),
                "action": (
                    "Saisis le mot de passe administrateur dans le champ « Sudo » "
                    "de la section Avancé, puis réessaie."
                ),
            }
        except Exception as exc:
            return {"ok": False, "message": f"Le timer n'a pas pu être installé : {exc}", "action": "Réessaie dans un instant."}
        if code != 0:
            raison = self._cause_lisible(sortie, prefixes=("[maintenance-timer]",))
            return {
                "ok": False,
                "message": raison or "Le timer d'entretien n'a pas pu être installé.",
                "action": "Vérifie les droits du lanceur, puis réessaie.",
            }
        message = "Réglages enregistrés, prochain passage planifié."
        if MESSAGE_SUDO_COMPTE_REUSSI in (sortie or ""):
            message += " " + MESSAGE_SUDO_COMPTE_REUSSI
        return {"ok": True, "message": message, "action": ""}

    @classmethod
    def _parse_notify_status(cls, sortie):
        """Parse les lignes `[notify-status] cle=valeur` du helper.

        Retourne None si le helper ne connait pas encore l'action, pour que
        l'appelant invite a le mettre a jour plutot que d'afficher un etat vide.
        """
        valeurs = cls._parse_key_values(sortie, "[notify-status] ")
        if "backup_dir" not in valeurs:
            return None

        etat = {
            "backup_dir": valeurs.get("backup_dir", ""),
            "webhook": valeurs.get("webhook", "absent") == "configured",
            "email": valeurs.get("email", "absent") == "configured",
            "format": valeurs.get("format", "generic") or "generic",
            "webhook_kind": valeurs.get("webhook_kind", "generic") or "generic",
            "mention": valeurs.get("mention", "none") or "none",
            "prefix": valeurs.get("prefix", ""),
            "suffix": valeurs.get("suffix", ""),
            "test_at": valeurs.get("test_at", ""),
            "test_ok": valeurs.get("test_ok", "0") == "1",
            "test_code": valeurs.get("test_code", ""),
            "test_detail": valeurs.get("test_detail", ""),
        }
        for service in ("backup", "verify"):
            presence = valeurs.get(f"{service}_state_present", "0")
            etat[service] = {
                "state": valeurs.get(f"{service}_state", ""),
                "present": presence == "1",
                "symlink": presence == "lien symbolique",
                "alert_at": valeurs.get(f"{service}_alert_at", ""),
            }
        return etat

    def notify_status(self):
        """Destinations de notification et anti-rebond des alertes, lus par le
        helper (`notify-status`) : aucune logique dupliquee cote GUI."""
        if self._is_local_mode():
            return {
                "error": "L'etat des notifications est disponible uniquement "
                "en mode Serveur SSH."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            code, sortie = self._exec_remote_capture(
                self._helper_command("notify-status"),
                timeout_sec=60,
                log_output=False,
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de lire l'etat des notifications: {exc}"}

        etat = self._parse_notify_status(sortie)
        if etat is None:
            return {
                "error": "Helper trop ancien pour lire l'etat des notifications "
                "(relance Upload fichiers puis update)."
            }
        if code != 0:
            return {
                "error": f"Impossible de lire l'etat des notifications (code {code})."
            }
        return etat

    @staticmethod
    def _parse_notify_preview(sortie):
        """Texte exact entre les marqueurs `[notify-preview] begin/end`.

        Les en-tetes portent le format effectif (selection ou fichier), les
        valeurs enregistrees et l'origine (`source`) : le GUI peut dire
        honnetement si l'apercu montre une selection pas encore enregistree.
        """
        valeurs = {}
        lignes = []
        dedans = False
        prefixe = "[notify-preview] "
        for ligne in sortie.splitlines():
            depouillee = ligne.strip()
            if depouillee == "[notify-preview] end":
                dedans = False
                continue
            if dedans:
                lignes.append(ligne)
                continue
            if depouillee == "[notify-preview] begin":
                dedans = True
                continue
            if depouillee.startswith(prefixe) and not lignes and "=" in depouillee:
                cle, _, valeur = depouillee[len(prefixe):].partition("=")
                if cle:
                    valeurs[cle.strip()] = valeur
        format_value = valeurs.get("format", "generic") or "generic"
        mention = valeurs.get("mention", "none") or "none"
        apercu = {
            "format": format_value,
            "mention": mention,
            "prefix": valeurs.get("prefix", ""),
            "suffix": valeurs.get("suffix", ""),
            "source": valeurs.get("source", "saved") or "saved",
            "saved_format": valeurs.get("saved_format", format_value) or format_value,
            "saved_mention": valeurs.get("saved_mention", mention) or mention,
            "saved_prefix": valeurs.get("saved_prefix", valeurs.get("prefix", "")),
            "saved_suffix": valeurs.get("saved_suffix", valeurs.get("suffix", "")),
            "text": "\n".join(lignes).strip(),
        }
        # « Pas encore enregistree » seulement si la selection differe du
        # fichier : sinon la phrase serait fausse.
        apercu["unsaved"] = apercu["source"] == "selection" and any(
            apercu[cle] != apercu[f"saved_{cle}"]
            for cle in ("format", "mention", "prefix", "suffix")
        )
        return apercu

    @staticmethod
    def _notify_selection_arguments(selection):
        """Arguments du helper pour la selection affichee dans la modale.

        Sans selection, aucun argument n'est envoye : le helper relit le
        fichier, comportement inchange. Les valeurs sont validees ici avec les
        regles de `health_save_env`, avant tout appel SSH.
        """
        if not isinstance(selection, dict):
            return [], None
        propres = {}
        for cle, valeur in selection.items():
            texte = "" if valeur is None else str(valeur).strip()
            if any(ord(caractere) < 32 for caractere in texte) or len(texte) > 500:
                return [], {"error": f"Valeur invalide pour {cle}."}
            propres[str(cle)] = texte
        args = []
        for cle, option in (
            ("FABSUITE_NOTIFY_FORMAT", "--format"),
            ("FABSUITE_NOTIFY_MENTION", "--mention"),
            ("FABSUITE_NOTIFY_PREFIX", "--prefix"),
            ("FABSUITE_NOTIFY_SUFFIX", "--suffix"),
        ):
            if cle not in propres:
                continue
            erreur = validate_notify_setting(cle, propres[cle])
            if erreur:
                return [], {"error": erreur}
            args.extend([option, propres[cle]])
        return args, None

    def notify_preview(self, selection=None):
        """Apercu du message exact, construit par le helper (source unique).

        `selection` porte le format, la mention, le prefixe et le suffixe
        actuellement affiches : l'apercu montre ce que le test enverrait, meme
        avant l'enregistrement.
        """
        args, erreur = self._notify_selection_arguments(selection)
        if erreur:
            return erreur
        if self._is_local_mode():
            return {
                "error": "L'apercu des alertes est disponible uniquement en "
                "mode Serveur SSH."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            code, sortie = self._exec_remote_capture(
                self._helper_command("notify-preview", extra_args=args), timeout_sec=60
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de construire l'apercu : {exc}"}

        apercu = self._parse_notify_preview(sortie)
        if not apercu["text"]:
            if code != 0:
                return {
                    "error": f"Apercu impossible (code {code}). Mets le helper "
                    "a jour puis reessaie."
                }
            return {
                "error": "Helper trop ancien pour construire l'apercu "
                "(lance Upload fichiers puis Mettre a jour)."
            }
        return apercu

    def notify_test(self, selection=None):
        """Envoie un vrai message de test, sans jamais armer l'anti-rebond.

        `selection` (format, mention, prefixe, suffixe, URL) vient de la modale :
        le test part avec les valeurs affichees. L'URL est transmise par stdin,
        jamais en argument (elle resterait visible dans `ps`).
        """
        args, erreur = self._notify_selection_arguments(selection)
        if erreur:
            return erreur
        stdin_data = None
        if isinstance(selection, dict):
            url = str(selection.get("FABSUITE_NOTIFY_WEBHOOK_URL") or "").strip()
            if url:
                invalide = validate_webhook_url(url)
                if invalide:
                    return {"error": invalide}
                args.append("--webhook-stdin")
                stdin_data = url + "\n"
        if self._is_local_mode():
            return {
                "error": "Le test des alertes est disponible uniquement en "
                "mode Serveur SSH."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            code, sortie = self._exec_remote_capture(
                self._helper_command("notify-test", extra_args=args),
                timeout_sec=120,
                stdin_data=stdin_data,
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible d'envoyer le test : {exc}"}

        valeurs = self._parse_key_values(sortie, "[notify-test] ")
        if not valeurs:
            return {
                "error": f"Le helper n'a pas repondu au test (code {code}). "
                "Mets-le a jour puis reessaie."
            }
        return {
            "ok": valeurs.get("ok") == "1",
            "http_code": valeurs.get("http_code", ""),
            "detail": valeurs.get("detail", ""),
            "state": valeurs.get("state", ""),
            "error": valeurs.get("state_error", ""),
            "format": valeurs.get("format", ""),
            "source": valeurs.get("source", "saved"),
        }

    # ─── Alertes de sauvegarde du mode simple ───

    def simple_backup_settings(self):
        """Etat des alertes et des deux heures, pour la section du mode simple."""
        if self._is_local_mode():
            return {
                "error": "Les alertes de sauvegarde sont disponibles uniquement "
                "en mode Serveur SSH."
            }
        try:
            self._require_connection()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        return {
            "ok": True,
            "notify": self.notify_status(),
            "backup_timer": self.backup_timer_status(),
            "verify_timer": self.verify_timer_status(),
        }

    def simple_save_backup_settings(self, values):
        """Enregistre les alertes et les deux heures avec un seul bouton.

        Une case decochee ou le choix « aucune alerte » efface les cibles :
        c'est un choix explicite, jamais un effet de bord. Un champ de cible
        laisse vide garde la valeur deja enregistree (elle n'est jamais relue).
        """
        if not isinstance(values, dict):
            return {"error": "Valeurs invalides."}
        if self._is_local_mode():
            return {
                "error": "Les alertes de sauvegarde sont disponibles uniquement "
                "en mode Serveur SSH."
            }
        actif = bool(values.get("enabled"))
        canal = str(values.get("channel") or "none").strip().lower()
        if not actif:
            canal = "none"
        if canal not in ("discord", "email", "none"):
            return {"error": "Choix d'alerte inconnu : choisis Discord, e-mail ou aucune."}

        heures = {}
        for service, cle, libelle in (
            ("backup", "backup_time", "sauvegarde"),
            ("verify", "verify_time", "contrôle"),
        ):
            heure = str(values.get(cle) or "").strip()
            calendrier, erreur = calendar_for_time(heure)
            if erreur:
                return {
                    "error": f"Heure de {libelle} invalide : {erreur} "
                    "Rien n'a été modifié."
                }
            heures[service] = (heure, calendrier)

        prefixe = str(values.get("prefix") or "").strip()[:200]
        suffixe = str(values.get("suffix") or "").strip()[:200]
        notify_values = {
            "FABSUITE_NOTIFY_PREFIX": prefixe,
            "FABSUITE_NOTIFY_SUFFIX": suffixe,
        }
        if canal == "none":
            notify_values.update(
                {
                    "FABSUITE_NOTIFY_WEBHOOK_URL": "",
                    "FABSUITE_NOTIFY_EMAIL": "",
                    "FABSUITE_NOTIFY_FORMAT": "generic",
                }
            )
        elif canal == "discord":
            webhook = str(values.get("webhook") or "").strip()
            if webhook:
                erreur = validate_webhook_url(webhook)
                if erreur:
                    return {"error": erreur}
                notify_values["FABSUITE_NOTIFY_WEBHOOK_URL"] = webhook
            else:
                etat = self.notify_status()
                if etat.get("error") or not etat.get("webhook"):
                    return {
                        "error": "Colle l'adresse du webhook Discord : aucune "
                        "adresse n'est encore enregistrée."
                    }
            notify_values["FABSUITE_NOTIFY_EMAIL"] = ""
            notify_values["FABSUITE_NOTIFY_FORMAT"] = "discord"
        else:
            email = str(values.get("email") or "").strip()
            if email:
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    return {
                        "error": "Adresse e-mail invalide : écris une adresse "
                        "complète, par exemple admin@lycee.fr."
                    }
                notify_values["FABSUITE_NOTIFY_EMAIL"] = email
            else:
                etat = self.notify_status()
                if etat.get("error") or not etat.get("email"):
                    return {
                        "error": "Écris l'adresse e-mail : aucune adresse n'est "
                        "encore enregistrée."
                    }
            notify_values["FABSUITE_NOTIFY_WEBHOOK_URL"] = ""
            notify_values["FABSUITE_NOTIFY_FORMAT"] = "generic"

        enregistrement = self.health_save_env(notify_values)
        if enregistrement.get("error"):
            return {"error": enregistrement["error"]}

        parts = {}
        for service, (heure, _calendrier) in heures.items():
            resultat = self.health_set_timer(service, heure)
            if resultat.get("error"):
                # Le fichier d'environnement est deja ecrit : l'alerte est
                # gardee. `saved` le dit explicitement, pour que l'ecran
                # n'annonce pas un enregistrement perdu alors que seul un
                # timer a echoue.
                return {
                    "ok": False,
                    "saved": True,
                    "error": resultat["error"],
                    "timer_error": resultat["error"],
                    "timer_service": service,
                    "notify": enregistrement,
                    "parts": parts,
                }
            parts[service] = resultat
        return {"ok": True, "notify": enregistrement, "parts": parts}

    # ─── Heure des timers planifies ───

    def health_set_timer(self, service, heure):
        """Regle l'heure d'un timer depuis le GUI, puis relit l'etat reel.

        L'heure est validee ici (refus explicite), ecrite dans le fichier
        d'environnement puis le timer correspondant est reinstallе/active. La
        prochaine execution renvoyee est celle que systemd calcule apres coup.
        """
        service = str(service or "").strip().lower()
        if service not in self._TIMERS:
            return {"error": "Service inconnu : choisis sauvegarde ou verification."}
        calendrier, erreur = calendar_for_time(str(heure or ""))
        if erreur:
            return {"error": erreur}
        libelle = self._TIMERS[service]
        cle = f"FABSUITE_{service.upper()}_ON_CALENDAR"

        enregistrement = self.health_save_env({cle: calendrier})
        if enregistrement.get("error"):
            return {"error": enregistrement["error"]}

        action = f"install-{service}-timer"
        try:
            code, sortie = self._exec_helper_action_capture(action)
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except SudoMotDePasseRefuse as exc:
            return {"error": str(exc)}
        except Exception as exc:
            return {
                "error": "Impossible de reinstaller le timer "
                f"de {libelle} : {exc}. Verifie la connexion SSH et le mot de "
                "passe sudo (section Avance)."
            }

        prefixe = f"[{service}-timer] "
        etat = self._parse_timer_status(sortie, prefixe)
        if not etat.get("installed") or code != 0:
            detail = (sortie or "").strip().splitlines()
            cause = detail[-1] if detail else f"code {code}"
            return {
                "error": f"L'heure a ete enregistree mais le timer de {libelle} "
                f"n'a pas pu etre reinstalle : {cause}. Corrige la cause puis "
                "rouvre « Regler les heures »."
            }

        prochain = describe_next_run(etat.get("next", ""))
        message = (
            f"Timer de {libelle} regle sur tous les jours a "
            f"{time_from_calendar(calendrier) or heure}. "
        )
        if prochain:
            message += f"Prochaine execution reelle : {prochain}."
        else:
            message += (
                "Prochaine execution : systemd ne l'a pas encore calculee, "
                "rouvre « Regler les heures » pour la relire."
            )
        if MESSAGE_SUDO_COMPTE_REUSSI in (sortie or ""):
            message += " " + MESSAGE_SUDO_COMPTE_REUSSI
        return {
            "ok": True,
            "service": service,
            "calendar": etat.get("calendar") or calendrier,
            "next": prochain,
            "message": message,
        }

    # ─── Mise en service / desactivation des timers planifies ───

    _TIMERS = {"verify": "verification", "backup": "sauvegarde"}

    def _timer_worker(self, service, action):
        """Met en service ou desactive un timer via le helper, puis relit son etat.

        `action` est une action du helper (`install-<service>-timer`, qui
        installe/actualise et active, ou `disable-<service>-timer`). Le code et
        la sortie du helper sont conserves pour expliquer un echec (sudo
        manquant, dossier d'unites invalide, systemctl absent).
        """
        libelle = self._TIMERS[service]
        desactivation = action.startswith("disable-")
        verbe = "Desactivation" if desactivation else "Mise en service"
        rafraichir = (
            self._request_verify_state_refresh
            if service == "verify"
            else self._request_backup_state_refresh
        )
        self._log(f"{verbe} du timer de {libelle}...")

        try:
            code, sortie = self._exec_helper_action_capture(action)
        except NonConnecte:
            # Precondition : `_run_async` affiche « Non connecte ».
            raise
        except ConnexionSSHPerdue as exc:
            # Une coupure garde l'alerte et le tag de journal des timers ; le
            # rafraichissement est inutile puisque la session est deja fermee.
            interruption = f"{verbe.lower()} du timer de {libelle}"
            self._alerter_connexion_perdue(
                f"la {interruption}", f"[{service}-timer]"
            )
            raise RuntimeError(f"{interruption} interrompue: {exc}") from exc
        except Exception as exc:
            self._show_alert(
                f"{verbe} impossible",
                f"Impossible d'executer '{action}' pour le timer de {libelle} :\n"
                f"{exc}\n\n"
                "Verifie la connexion SSH, l'URL du monorepo et le mot de passe "
                "sudo (section Avance), puis reessaie.",
            )
            if isinstance(exc, SudoMotDePasseRefuse):
                # L'alerte est deja affichee : ne pas declencher la boite
                # generique de `_run_async` une seconde fois.
                raise RuntimeError(str(exc)) from exc
            raise

        # Le helper a repondu : l'etat a pu changer, meme en echec partiel.
        rafraichir()

        if code != 0:
            erreur = next(
                (
                    ligne.strip()
                    for ligne in reversed(sortie.splitlines())
                    if "ERROR" in ligne
                ),
                "",
            )
            conseil = (
                "Renseigne le mot de passe sudo dans la section Avance "
                "(ou autorise sudo sans mot de passe), puis reessaie."
                if "sudo" in sortie.lower()
                else "Consulte le journal du terminal, corrige la cause, "
                "puis reessaie."
            )
            self._show_alert(
                f"{verbe} impossible",
                f"Le timer de {libelle} n'a pas pu etre "
                f"{'desactive' if desactivation else 'mis en service'} "
                f"(code {code})."
                + (f"\n\n{erreur}" if erreur else "")
                + f"\n\n{conseil}",
            )
            raise RuntimeError(f"{action} echoue (code {code})")

        suffixe_admin = (
            "\n\n" + MESSAGE_SUDO_COMPTE_REUSSI
            if MESSAGE_SUDO_COMPTE_REUSSI in (sortie or "")
            else ""
        )
        if desactivation:
            self._log(f"Timer de {libelle} desactive.")
            self._show_alert(
                "Timer desactive",
                f"Le timer de {libelle} est desactive : plus aucune execution "
                "planifiee.\n\n"
                "Le bouton Réactiver permet de le remettre en service."
                + suffixe_admin,
            )
            return

        self._log(f"Timer de {libelle} en service.")
        self._show_alert(
            "Timer en service",
            f"Le timer de {libelle} est actif.\n\n"
            "La ligne d'etat de la carte se met a jour automatiquement."
            + suffixe_admin,
        )

    def _start_timer_action(self, service, action):
        libelle = self._TIMERS[service]
        verbe = "Desactivation" if action.startswith("disable-") else "Mise en service"
        libelle_action = f"{verbe} du timer de {libelle}"
        if self._is_local_mode():
            self._show_ssh_only_info(libelle_action)
            return
        self._run_async(
            libelle_action,
            lambda: self._timer_worker(service, action),
        )

    def action_install_verify_timer(self):
        self._start_timer_action("verify", "install-verify-timer")

    def action_install_backup_timer(self):
        self._start_timer_action("backup", "install-backup-timer")

    def action_disable_verify_timer(self):
        self._start_timer_action("verify", "disable-verify-timer")

    def action_disable_backup_timer(self):
        self._start_timer_action("backup", "disable-backup-timer")

    def _restore_worker(self, snapshot, destination, sources=None):
        args = ["--snapshot", snapshot]
        if destination:
            args.extend(["--dest", destination])
        volumes = [str(volume).strip() for volume in (sources or []) if str(volume).strip()]
        for volume in volumes:
            args.extend(["--source", volume])
        try:
            code, sortie = self._run_helper_action_capture(
                "restore", extra_args=args
            )
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la restauration", "[restore]")
            raise RuntimeError(f"restauration interrompue: {exc}") from exc
        except Exception as exc:
            if "annulee" in str(exc):
                self._show_alert(
                    "Restauration interrompue",
                    "Action annulee cote GUI. Le helper peut continuer sur le "
                    "serveur : verifie le journal [restore] avant de relancer.",
                )
                raise RuntimeError(f"restauration annulee: {exc}") from exc
            self._show_alert(
                "Restauration impossible",
                f"Impossible de lancer la restauration: {exc}\n\n"
                "Verifie la connexion SSH puis rouvre le dialogue de restauration.",
            )
            raise RuntimeError(f"restauration impossible: {exc}") from exc
        if code == 0:
            staging = destination or "le staging par defaut du helper (voir [restore])"
            self._log(f"Restauration: snapshot extrait dans {staging}.")
            detail = (
                f"Volumes demandes: {', '.join(volumes)}.\n\n"
                if volumes
                else ""
            )
            self._show_alert(
                "Restauration terminee",
                f"Snapshot verifie et extrait dans {staging}.\n\n"
                f"{detail}"
                "Arrete la suite, copie les fichiers vers les chemins de donnees, puis redemarre.",
            )
            return
        detail = self._helper_error_detail(sortie, "[restore] ERROR:")
        self._show_alert(
            "Restauration refusee",
            (
                f"{detail}\n\n"
                if detail
                else f"La restauration a ete refusee ou interrompue (code {code}).\n\n"
            )
            + "Consulte le journal [restore]: manifeste, marqueur ou sha256 invalide.",
        )
        raise RuntimeError(f"restauration refusee (code {code})")

    @staticmethod
    def _valider_destination_restauration(destination, home=""):
        """Refuse une destination dangereuse avant de lancer le helper."""
        dest = (destination or "").strip()
        if not dest:
            return ""
        if not dest.startswith("/"):
            return "La destination de restauration doit etre un chemin absolu."
        if ".." in Path(dest).parts or dest.rstrip("/") == "":
            return (
                "Destination de restauration refusee: ni la racine ni une "
                "remontee de chemin ne sont acceptees."
            )
        if home and dest.rstrip("/") == home.rstrip("/"):
            return (
                "Destination de restauration refusee: choisis un sous-dossier "
                "de staging, pas le HOME distant."
            )
        return ""

    def action_restore(self, snapshot, destination="", sources=None):
        if self._is_local_mode():
            self._show_ssh_only_info("Restauration d'un snapshot")
            return
        snapshot = (snapshot or "").strip()
        destination = (destination or "").strip()
        volumes = [str(volume).strip() for volume in (sources or []) if str(volume).strip()]
        if not snapshot:
            self._show_alert("Restauration", "Choisis un snapshot a restaurer.")
            return
        erreur = self._valider_destination_restauration(
            destination, self.remote_home or ""
        )
        if erreur:
            self._show_alert("Restauration refusee", erreur)
            return
        self._run_async(
            "Restauration snapshot",
            lambda: self._restore_worker(snapshot, destination, volumes),
        )

    def backup_freshness(self):
        """Age du snapshot valide le plus recent, pour signaler une serie perimee."""
        etat = self.list_snapshots()
        if etat.get("error"):
            return etat
        snapshots = etat.get("snapshots") or []
        if not snapshots:
            return {
                "snapshots": 0,
                "last": "",
                "created_at": "",
                "age_seconds": None,
            }
        dernier = max(snapshots, key=lambda s: s.get("created_at") or "")
        age = None
        try:
            cree = datetime.fromisoformat(str(dernier.get("created_at") or ""))
            if cree.tzinfo is None:
                cree = cree.astimezone()
            age = max(0, int((datetime.now().astimezone() - cree).total_seconds()))
        except (TypeError, ValueError):
            age = None
        return {
            "snapshots": len(snapshots),
            "last": dernier.get("name", ""),
            "created_at": dernier.get("created_at", ""),
            "age_seconds": age,
        }

    def list_snapshots(self):
        if self._is_local_mode():
            return {
                "error": "La restauration est disponible uniquement en mode Serveur SSH."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            sortie = self._exec_remote_simple(self._helper_command("snapshots"))
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            if "MISE A JOUR REQUISE" in str(exc):
                return {
                    "error": (
                        f"Le serveur utilise un ancien {modes.SCRIPT_BACKUP} sans "
                        f"la commande list : lance './{modes.SCRIPT_HELPER} update' "
                        "(ou le bouton Mettre a jour), puis rouvre ce modal."
                    )
                }
            return {"error": f"Impossible de lister les snapshots: {exc}"}

        snapshots = []
        for ligne in sortie.splitlines():
            morceaux = [morceau.strip() for morceau in ligne.strip().split("|")]
            if len(morceaux) != 3 or not morceaux[0]:
                continue
            chemin, statut, cree = morceaux
            if statut != "ok":
                continue
            snapshots.append(
                {
                    "path": chemin,
                    "name": Path(chemin).name,
                    "created_at": cree,
                }
            )
        return {"snapshots": snapshots}

    def list_volumes(self, snapshot):
        """Volumes restaurables d'un snapshot, via l'action helper `volumes`.

        Le helper delegue a `suite_backup.py volumes` : la validite du snapshot
        et de son manifeste est verifiee par le module, pas par le GUI.
        """
        if self._is_local_mode():
            return {
                "error": "La restauration est disponible uniquement en mode Serveur SSH."
            }
        snapshot = (snapshot or "").strip()
        if not snapshot:
            return {"volumes": []}
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            sortie = self._exec_remote_simple(
                self._helper_command("volumes", extra_args=["--snapshot", snapshot])
            )
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            if "MISE A JOUR REQUISE" in str(exc):
                return {
                    "error": (
                        f"Le serveur utilise un ancien {modes.SCRIPT_BACKUP} sans "
                        f"la commande volumes : lance './{modes.SCRIPT_HELPER} "
                        "update' (ou le bouton Mettre a jour), puis rouvre ce modal "
                        "pour choisir les volumes."
                    )
                }
            return {"error": f"Impossible de lister les volumes: {exc}"}

        volumes = []
        for ligne in sortie.splitlines():
            morceaux = [morceau.strip() for morceau in ligne.strip().split("|")]
            if len(morceaux) != 2 or not morceaux[0] or "/" not in morceaux[0]:
                continue
            label, taille = morceaux
            try:
                octets = int(taille)
            except ValueError:
                octets = 0
            volumes.append({"path": label, "bytes": octets})
        return {"volumes": volumes}

    def remote_disk_space(self, path=""):
        """Espace libre du systeme de fichiers qui accueillera la restauration.

        `df -Pk` est portable (POSIX) et ne demande aucun privilege. Le chemin
        peut ne pas exister encore : on remonte jusqu'au premier parent existant.
        """
        if self._is_local_mode():
            return {
                "error": (
                    "L'espace disque distant est disponible uniquement en mode "
                    "Serveur SSH."
                )
            }
        chemin = (path or "").strip() or (self.remote_home or "/")
        if (
            not chemin.startswith("/")
            or any(caractere in chemin for caractere in "\n\r\x00")
            or ".." in Path(chemin).parts
        ):
            return {
                "error": "Chemin invalide pour l'espace disque (chemin absolu attendu)."
            }
        try:
            self._require_connection()
            self._ensure_remote_helper_ready()
            commande = (
                f"p={shlex.quote(chemin)}; "
                'while [ ! -e "$p" ] && [ "$p" != / ]; do p=$(dirname -- "$p"); done; '
                'df -Pk -- "$p"'
            )
            sortie = self._exec_remote_simple(commande)
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de lire l'espace disque: {exc}"}

        lignes = [ligne for ligne in sortie.splitlines() if ligne.strip()]
        if len(lignes) < 2:
            return {"error": "Reponse df illisible (sortie vide)."}
        # Filesystem  1024-blocks  Used  Available  Capacity  Mounted on
        morceaux = lignes[-1].split(None, 5)
        if len(morceaux) != 6 or not morceaux[1].isdigit() or not morceaux[3].isdigit():
            return {"error": "Reponse df illisible (colonnes inattendues)."}
        return {
            "path": chemin,
            "device": morceaux[0],
            "total_bytes": int(morceaux[1]) * 1024,
            "free_bytes": int(morceaux[3]) * 1024,
            "mount": morceaux[5],
        }

    # ─── Espace & maintenance (lecture seule) ───

    @staticmethod
    def _parse_size_bytes(value):
        """Convertit une taille Docker (`1.2GB`, `0B`) en octets."""
        if value is None:
            return 0
        texte = str(value).strip().replace(",", ".")
        correspondance = re.search(
            r"([0-9]+(?:\.[0-9]+)?)\s*([KMGTPE]?i?B)", texte, re.IGNORECASE
        )
        if not correspondance:
            return 0
        nombre = float(correspondance.group(1))
        unite = correspondance.group(2).upper()
        exposants = {
            "B": 0,
            "KB": 1,
            "KIB": 1,
            "MB": 2,
            "MIB": 2,
            "GB": 3,
            "GIB": 3,
            "TB": 4,
            "TIB": 4,
            "PB": 5,
            "PIB": 5,
            "EB": 6,
            "EIB": 6,
        }
        return int(nombre * (1024 ** exposants.get(unite, 0)))

    @staticmethod
    def _format_bytes(nombre):
        """Affichage compact et stable des octets, sans dependance externe."""
        try:
            valeur = float(nombre)
        except (TypeError, ValueError):
            valeur = 0
        if valeur <= 0:
            return "0 o"
        unites = ("o", "Kio", "Mio", "Gio", "Tio", "Pio")
        index = 0
        while valeur >= 1024 and index < len(unites) - 1:
            valeur /= 1024
            index += 1
        if index == 0:
            return f"{int(valeur)} o"
        return f"{valeur:.1f} {unites[index]}"

    @staticmethod
    def _parse_docker_system_df_plain(sortie):
        """Fallback pour les Docker qui refusent `system df --format`.

        La sortie classique a quatre colonnes par ligne : TOTAL, ACTIVE,
        SIZE, RECLAIMABLE. On ne devine jamais une ligne inconnue : elle est
        ignoree et l'appelant affichera le texte brut si rien n'est reconnu.
        """
        rows = []
        for ligne in sortie.splitlines():
            propre = ligne.strip()
            for libelle in ("Images", "Containers", "Local Volumes", "Build Cache"):
                if not propre.startswith(libelle):
                    continue
                morceaux = propre[len(libelle):].split()
                if len(morceaux) >= 4:
                    rows.append(
                        {
                            "type": libelle,
                            "count": morceaux[0],
                            "active": morceaux[1],
                            "size": morceaux[2],
                            "reclaimable": morceaux[3],
                        }
                    )
                break
        return rows

    def _maintenance_docker_df(self):
        """Occupation Docker via JSON, puis fallback texte si necessaire."""
        code, sortie = self._exec_remote_capture(
            self._docker_distant("docker system df --format '{{json .}}'"),
            timeout_sec=MAINTENANCE_TIMEOUT,
            log_output=False,
        )
        rows = []
        mode = ""
        if code == 0:
            for ligne in sortie.splitlines():
                ligne = ligne.strip()
                if not ligne.startswith("{"):
                    continue
                try:
                    element = json.loads(ligne)
                except (TypeError, ValueError):
                    continue
                if not isinstance(element, dict) or not element.get("Type"):
                    continue
                rows.append(
                    {
                        "type": str(element.get("Type", "")),
                        "count": str(element.get("TotalCount", "")),
                        "active": str(element.get("Active", "")),
                        "size": str(element.get("Size", "")),
                        "reclaimable": str(element.get("Reclaimable", "")),
                    }
                )
            if rows:
                mode = "json"

        if not rows:
            code_plain, sortie_plain = self._exec_remote_capture(
                self._docker_distant("docker system df"),
                timeout_sec=MAINTENANCE_TIMEOUT,
                log_output=False,
            )
            if code_plain == 0:
                rows = self._parse_docker_system_df_plain(sortie_plain)
                if rows:
                    mode = "compatibilite"
            if not rows:
                detail = (sortie_plain or sortie or "").strip()
                return {
                    "error": detail or f"docker system df a echoue (code {code_plain or code}).",
                    "mode": "indisponible",
                    "rows": [],
                    "total_bytes": 0,
                    "total_label": "0 o",
                }

        total = sum(self._parse_size_bytes(row.get("size", "")) for row in rows)
        return {
            "mode": mode,
            "rows": rows,
            "total_bytes": total,
            "total_label": self._format_bytes(total),
        }

    def _maintenance_stopped_containers(self):
        def erreur(message):
            return {"error": message, "rows": [], "count": 0}

        commande = self._docker_distant(
            "docker ps -a --filter status=exited --filter status=dead "
            "--filter status=created --size --format '{{json .}}'"
        )
        code, sortie = self._exec_remote_capture(
            commande, timeout_sec=MAINTENANCE_TIMEOUT, log_output=False
        )
        if code != 0:
            return erreur((sortie or "docker ps a echoue").strip())

        # Une sortie vide est un vrai etat vide. Une sortie non vide sans
        # ligne JSON est au contraire une erreur de lecture (Docker ancien) :
        # ne pas l'afficher comme « aucun conteneur arrete ».
        if not sortie.strip():
            return {"rows": [], "count": 0}
        lignes_json = [
            ligne.strip()
            for ligne in sortie.splitlines()
            if ligne.strip().startswith("{")
        ]
        if not lignes_json:
            return erreur("Reponse docker ps illisible (JSON attendu).")

        rows = []
        for ligne in lignes_json:
            try:
                element = json.loads(ligne)
            except (TypeError, ValueError):
                return erreur("Reponse docker ps illisible (JSON invalide).")
            if not isinstance(element, dict):
                return erreur("Reponse docker ps illisible (objet JSON attendu).")
            rows.append(
                {
                    "name": str(element.get("Names", "")),
                    "state": str(element.get("State", "")),
                    "status": str(element.get("Status", "")),
                    "image": str(element.get("Image", "")),
                    "size": str(element.get("Size", "")),
                }
            )
        return {"rows": rows, "count": len(rows)}

    def _maintenance_disk(self, chemin):
        """Espace disque sans `_ensure_remote_helper_ready` (aucun upload)."""
        if (
            not chemin
            or not chemin.startswith("/")
            or any(caractere in chemin for caractere in "\n\r\x00")
            or ".." in Path(chemin).parts
        ):
            return {"error": "Chemin invalide pour l'espace disque."}
        commande = (
            f"p={shlex.quote(chemin)}; "
            'while [ ! -e "$p" ] && [ "$p" != / ]; do p=$(dirname -- "$p"); done; '
            'df -Pk -- "$p"'
        )
        try:
            sortie = self._exec_remote_simple(commande)
        except Exception as exc:
            return {"error": f"Impossible de lire l'espace disque: {exc}"}
        lignes = [ligne for ligne in sortie.splitlines() if ligne.strip()]
        if len(lignes) < 2:
            return {"error": "Reponse df illisible (sortie vide)."}
        morceaux = lignes[-1].split(None, 5)
        if len(morceaux) != 6 or not morceaux[1].isdigit() or not morceaux[3].isdigit():
            return {"error": "Reponse df illisible (colonnes inattendues)."}
        return {
            "path": chemin,
            "device": morceaux[0],
            "total_bytes": int(morceaux[1]) * 1024,
            "free_bytes": int(morceaux[3]) * 1024,
            "mount": morceaux[5],
        }

    @staticmethod
    def _parse_backup_report(sortie):
        """Lit uniquement les lignes publiees par `suite_backup.py report`."""
        etat = {
            "snapshots": 0,
            "valid": 0,
            "invalid": 0,
            "quarantined": 0,
            "root": "",
            "last": "",
            "last_name": "",
            "last_size": "",
            "age_days": None,
            "volume": "",
            "offsite": "",
            "stale": "",
            "status": "",
            "broken_since": "",
        }
        vu = False
        for ligne in sortie.splitlines():
            if not ligne.startswith("[report] "):
                continue
            vu = True
            cle, _, valeur = ligne[len("[report] "):].partition(":")
            cle = cle.strip()
            valeur = valeur.strip()
            if cle == "snapshots":
                correspondance = re.search(
                    r"(\d+)\s*\((\d+)\s+valide\(s\),\s*(\d+)\s+invalide\(s\)\)",
                    valeur,
                )
                if correspondance:
                    etat["snapshots"] = int(correspondance.group(1))
                    etat["valid"] = int(correspondance.group(2))
                    etat["invalid"] = int(correspondance.group(3))
            elif cle == "mis de cote":
                correspondance = re.search(r"(\d+)", valeur)
                if correspondance:
                    etat["quarantined"] = int(correspondance.group(1))
            elif cle == "racine":
                etat["root"] = valeur
            elif cle == "dernier valide":
                if valeur and valeur.lower() != "aucun":
                    etat["last"] = valeur
                    etat["last_name"] = Path(valeur).name
            elif cle == "age":
                correspondance = re.search(r"([0-9]+(?:\.[0-9]+)?)", valeur)
                if correspondance:
                    etat["age_days"] = float(correspondance.group(1))
            elif cle == "volume":
                etat["volume"] = valeur
            elif cle == "copie hors-site":
                etat["offsite"] = valeur
            elif cle == "perime":
                correspondance = re.search(r"(\d+)", valeur)
                etat["stale"] = correspondance.group(1) if correspondance else valeur
            elif cle == "sauvegardes cassees depuis":
                etat["broken_since"] = "" if valeur.lower() in ("aucune",) else valeur
            elif cle == "statut":
                etat["status"] = valeur
        return etat if vu else None

    def _maintenance_backup(self, remote_dir):
        helper = f"{remote_dir}/{modes.SCRIPT_HELPER}"
        controle = (
            f"if [ ! -f {shlex.quote(helper)} ]; then echo __ERR__helper_absent; exit 2; fi; "
            f"if ! grep -q '^load_env_readonly()' {shlex.quote(helper)}; then "
            "echo __ERR__helper_ancien; exit 3; fi; "
            f"if ! grep -q 'Commandes de lecture : aucun env cree' {shlex.quote(helper)}; then "
            "echo __ERR__helper_ancien; exit 4; fi"
        )
        code, sortie = self._exec_remote_capture(
            controle, timeout_sec=15, log_output=False
        )
        if code != 0:
            if "__ERR__helper_absent" in sortie:
                return {"error": "Helper absent sur le serveur : lance Installer/Mettre a jour."}
            if "__ERR__helper_ancien" in sortie:
                return {
                    "error": "Helper trop ancien pour une lecture passive : lance Mettre a jour."
                }
            return {"error": (sortie or "Controle du helper impossible.").strip()}

        commande = (
            f"cd {shlex.quote(remote_dir)} && "
            f"NON_INTERACTIVE=1 bash ./{modes.SCRIPT_HELPER} report"
        )
        code, sortie = self._exec_remote_capture(
            commande, timeout_sec=60, log_output=False
        )
        etat = self._parse_backup_report(sortie)
        if etat is None:
            return {
                "error": (sortie or f"Rapport de sauvegarde illisible (code {code}).").strip()
            }
        if code != 0 and not etat.get("snapshots"):
            return {"error": (sortie or f"Rapport de sauvegarde en echec (code {code}).").strip()}

        if etat.get("last"):
            code_du, sortie_du = self._exec_remote_capture(
                f"du -sh -- {shlex.quote(etat['last'])}",
                timeout_sec=15,
                log_output=False,
            )
            if code_du == 0 and sortie_du.strip():
                etat["last_size"] = sortie_du.split()[0]
        return etat

    @staticmethod
    def _parse_backup_failure(texte):
        """Lit le marqueur `backup-failed`, sans jamais lever d'exception."""
        correspondance = re.search(
            r"ECHEC\s+(\S+)\s+code\s+(\d+)\s*-\s*(.*)",
            str(texte or ""),
        )
        if not correspondance:
            return {}
        return {
            "date": correspondance.group(1).strip(),
            "code": correspondance.group(2).strip(),
            "detail": correspondance.group(3).strip()[:200],
        }

    def _repair_backup(self, remote_dir, env=None):
        """Etat de sauvegarde du mode simple : rapport + marqueur d'echec."""
        etat = self._maintenance_backup(remote_dir)
        if etat.get("error"):
            return etat
        racine = str(etat.get("root") or "").strip()
        if not racine:
            racine = str((env or {}).get("FABSUITE_BACKUP_DIR") or "").strip()
        if not racine:
            racine = f"$HOME/{modes.DOSSIER_BACKUP_HORS_SITE}"
        marqueur = f"{racine.rstrip('/')}/backup-failed"
        # `$HOME` doit etre expanse par le shell, pas cite comme un nom litteral.
        cible = marqueur if marqueur.startswith("$HOME") else shlex.quote(marqueur)
        code, sortie = self._exec_remote_capture(
            f"cat {cible} 2>/dev/null || true",
            timeout_sec=15,
            log_output=False,
        )
        if code == 0 and sortie.strip():
            echec = self._parse_backup_failure(sortie)
            if echec:
                etat["failed"] = echec
        try:
            etat["max_age_days"] = int(
                (env or {}).get("FABSUITE_BACKUP_MAX_AGE_DAYS") or 7
            )
        except (TypeError, ValueError):
            etat["max_age_days"] = 7
        return etat

    def _maintenance_journal(self):
        code, sortie = self._exec_remote_capture(
            "journalctl --disk-usage", timeout_sec=20, log_output=False
        )
        if code != 0:
            return {"error": (sortie or "journalctl --disk-usage a echoue").strip()}
        if not sortie.strip():
            return {"error": "journalctl n'a retourne aucune donnee."}
        correspondance = re.search(
            r"([0-9]+(?:\.[0-9]+)?\s*[KMGTP]?i?B?)", sortie, re.IGNORECASE
        )
        if not correspondance:
            return {
                "error": "Reponse journalctl illisible: " + sortie.strip()
            }
        return {"size": correspondance.group(1)}

    def maintenance_status(self):
        """Etat passif de l'espace serveur : aucune action, aucun upload."""
        if self._is_local_mode():
            return {
                "error": "Espace & maintenance est disponible uniquement en mode Serveur SSH."
            }
        try:
            self._require_connection()
            remote_dir = self._resolve_remote_dir()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de preparer la lecture: {exc}"}

        resultat = {
            "read_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "remote_dir": remote_dir,
        }
        blocs = (
            ("disk", lambda: self._maintenance_disk(remote_dir)),
            ("docker", self._maintenance_docker_df),
            ("containers", self._maintenance_stopped_containers),
            ("backup", lambda: self._maintenance_backup(remote_dir)),
            ("journal", self._maintenance_journal),
        )
        for cle, lecture in blocs:
            try:
                resultat[cle] = lecture()
            except ConnexionSSHPerdue as exc:
                return {"error": f"Connexion perdue : {exc.detail}"}
            except NonConnecte as exc:
                return {"error": str(exc)}
            except Exception as exc:
                resultat[cle] = {"error": str(exc)}
        return resultat

    def maintenance_logs(self, app=modes.APP_JOURNAUX_DEFAUT, tab="apps"):
        """Dernieres lignes Applications/Timers, sans aucune commande d'ecriture."""
        if self._is_local_mode():
            return {"error": "Les logs sont disponibles uniquement en mode Serveur SSH."}
        try:
            self._require_connection()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}

        if tab == "timers":
            commande = (
                f"journalctl --no-pager -n {MAINTENANCE_LOG_LINES} "
                f"-u {modes.SERVICE_BACKUP} -u {modes.SERVICE_VERIFY}"
            )
            code, sortie = self._exec_remote_capture(commande, timeout_sec=30)
            if code != 0:
                return {
                    "error": (sortie or "journalctl a echoue").strip(),
                    "tab": "timers",
                    "text": "",
                }
            return {"tab": "timers", "source": "journalctl", "text": sortie}

        app_demande = (app or "").strip()
        app_canonique = self._logs_app_canonique(app_demande) or modes.APP_JOURNAUX_DEFAUT
        conteneur = MAINTENANCE_APPS.get(
            app_canonique, MAINTENANCE_APPS[modes.APP_JOURNAUX_DEFAUT]
        )
        commande = self._docker_distant(
            f"docker logs --tail {MAINTENANCE_LOG_LINES} --timestamps "
            + shlex.quote(conteneur)
        )
        code, sortie = self._exec_remote_capture(commande, timeout_sec=30)
        if code != 0:
            return {
                "error": (sortie or f"Logs indisponibles pour {app_demande}.").strip(),
                "tab": "apps",
                "app": app_demande,
                "container": conteneur,
                "text": "",
            }
        return {
            "tab": "apps",
            "app": app_demande,
            "container": conteneur,
            "source": "docker logs",
            "text": sortie,
        }

    # ─── Nettoyage de l'installation (inventaire puis suppression explicite) ───

    @staticmethod
    def _cleanup_remote_command(remote_dir):
        """Commande de lecture seule : aucune suppression, aucun demarrage."""
        script_dir = shlex.quote(str(remote_dir).rstrip("/"))
        return f"""
set +e
HOME_DIR="$HOME"
SCRIPT_DIR={script_dir}
ENV_FILE="$SCRIPT_DIR/{modes.FICHIER_ENV}"
INSTALL_DIR=""
if [ -r "$ENV_FILE" ]; then
  INSTALL_DIR=$(sed -n 's/^[[:space:]]*INSTALL_DIR=//p' "$ENV_FILE" | tail -n 1 | tr -d '\\r')
fi
INSTALL_DIR="${{INSTALL_DIR:-$HOME_DIR/{modes.DOSSIER_STABLE_NOM}}}"
INSTALL_DIR=$(printf '%s' "$INSTALL_DIR" | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")
case "$INSTALL_DIR" in
  '$HOME/'*) INSTALL_DIR="$HOME_DIR/${{INSTALL_DIR#'$HOME/'}}" ;;
  '${{HOME}}/'*) INSTALL_DIR="$HOME_DIR/${{INSTALL_DIR#'${{HOME}}/'}}" ;;
  "~/"*) INSTALL_DIR="$HOME_DIR/${{INSTALL_DIR#\\~/}}" ;;
esac
BACKUP_DIR="$HOME_DIR/{modes.DOSSIER_BACKUP_HORS_SITE}"
if [ -z "${{DOCKER_HOST:-}}" ] && [ -S {_SOCKET_DOCKER_SNAP.removeprefix("unix://")} ]; then
  export DOCKER_HOST={_SOCKET_DOCKER_SNAP}
fi

emit_dir() {{
  p="$1"
  [ -n "$p" ] || return 0
  if [ -L "$p" ]; then
    size=$(stat -c '%s' "$p" 2>/dev/null)
    mtime=$(stat -c '%Y' "$p" 2>/dev/null)
    printf 'DIR|%s|%s|%s|1\\n' "$p" "${{size:-}}" "${{mtime:-}}"
  elif [ -d "$p" ]; then
    size=$(du -sb "$p" 2>/dev/null | awk '{{print $1}}')
    mtime=$(stat -c '%Y' "$p" 2>/dev/null)
    printf 'DIR|%s|%s|%s|0\\n' "$p" "${{size:-}}" "${{mtime:-}}"
  fi
}}

emit_file() {{
  p="$1"
  [ -n "$p" ] || return 0
  if [ -L "$p" ]; then
    size=$(stat -c '%s' "$p" 2>/dev/null)
    mtime=$(stat -c '%Y' "$p" 2>/dev/null)
    printf 'FILE|%s|%s|%s|%s|1\\n' "$p" "${{size:-}}" "${{mtime:-}}" ""
  elif [ -f "$p" ]; then
    size=$(stat -c '%s' "$p" 2>/dev/null)
    mtime=$(stat -c '%Y' "$p" 2>/dev/null)
    empreinte=$(sha256sum "$p" 2>/dev/null | awk '{{print $1}}')
    printf 'FILE|%s|%s|%s|%s|0\\n' "$p" "${{size:-}}" "${{mtime:-}}" "${{empreinte:-}}"
  fi
}}

printf 'BASE|%s|%s|%s|%s\\n' "$HOME_DIR" "$INSTALL_DIR" "$SCRIPT_DIR" "$BACKUP_DIR"
for p in "$HOME_DIR/fabsuite" "$INSTALL_DIR" "$SCRIPT_DIR" "$BACKUP_DIR"; do
  emit_dir "$p"
done
for p in \\
  "$INSTALL_DIR/{modes.SCRIPT_HELPER}" \\
  "$SCRIPT_DIR/{modes.SCRIPT_HELPER}" \\
  "$INSTALL_DIR/{modes.SCRIPT_BACKUP}" \\
  "$SCRIPT_DIR/{modes.SCRIPT_BACKUP}"; do
  emit_file "$p"
done

for d in /etc/systemd/system /lib/systemd/system "$HOME_DIR/.config/systemd/user"; do
  [ -d "$d" ] || continue
  find "$d" -maxdepth 1 \\( -type f -o -type l \\) -name 'fabsuite*' -print0 2>/dev/null \\
    | while IFS= read -r -d '' unit; do
        grep -nF "$HOME_DIR/" "$unit" 2>/dev/null | while IFS= read -r ligne; do
          printf 'UNIT|%s|%s\\n' "$unit" "$ligne"
        done
      done
done

if ! command -v docker >/dev/null 2>&1; then
  printf 'DOCKER|absent\\n'
  exit 0
fi
if ! timeout 15 docker info >/dev/null 2>&1; then
  printf 'DOCKER|Docker inaccessible pour cet utilisateur (droits ou service arrete).\\n'
  exit 0
fi

if timeout 15 docker inspect fabstock >/dev/null 2>&1; then
  timeout 15 docker inspect fabstock --format 'CONTAINER|{{{{.Id}}}}|{{{{.Name}}}}|{{{{.State.Status}}}}|{{{{.State.ExitCode}}}}|{{{{index .Config.Labels "com.docker.compose.project"}}}}|{{{{index .Config.Labels "com.docker.compose.project.working_dir"}}}}|{{{{.Created}}}}|{{{{.State.FinishedAt}}}}' 2>/dev/null \\
    || printf 'DOCKER|Inspection du conteneur fabstock impossible.\\n'
fi

montees=$(timeout 15 docker inspect fabstock --format '{{{{range .Mounts}}}}{{{{if .Name}}}}{{{{.Name}}}}\\n{{{{end}}}}{{{{end}}}}' 2>/dev/null)
volumes=$( {{ printf '%s\\n' "$montees"; timeout 15 docker volume ls -q --filter label=com.docker.compose.project=fabsuite 2>/dev/null; }} | sort -u )
for vol in $volumes; do
  [ -n "$vol" ] || continue
  mp=$(timeout 15 docker volume inspect "$vol" --format '{{{{.Mountpoint}}}}' 2>/dev/null)
  size=""
  mtime=""
  if [ -n "$mp" ]; then
    size=$(du -sb "$mp" 2>/dev/null | awk '{{print $1}}')
    mtime=$(stat -c '%Y' "$mp" 2>/dev/null)
  fi
  utilise=0
  if printf '%s\\n' "$montees" | grep -Fxq "$vol"; then utilise=1; fi
  printf 'VOLUME|%s|%s|%s|%s|%s\\n' "$vol" "${{size:-}}" "${{mtime:-}}" "${{mp:-}}" "$utilise"
done
exit 0
"""

    def _cleanup_remote_facts(self):
        remote_dir = self._resolve_remote_dir()
        sortie = self._exec_remote_simple(self._cleanup_remote_command(remote_dir))
        return suite_cleanup.parse_remote_facts(sortie)

    def cleanup_inventory(self):
        """Lit l'inventaire sans rien modifier ; jamais d'exception vers Eel."""
        if self._is_local_mode():
            return {
                "error": "Nettoyage est disponible uniquement en mode Serveur SSH.",
                "items": [],
                "deletable_count": 0,
                "protected_count": 0,
                "errors": [],
                "log_path": "",
            }
        try:
            self._require_connection()
            remote = self._cleanup_remote_facts()
            local = suite_cleanup.collect_local_facts()
        except NonConnecte as exc:
            return {"error": str(exc), "items": [], "deletable_count": 0, "protected_count": 0, "errors": [], "log_path": ""}
        except ConnexionSSHPerdue as exc:
            return {
                "error": f"Connexion perdue : {exc.detail}",
                "items": [],
                "deletable_count": 0,
                "protected_count": 0,
                "errors": [],
                "log_path": "",
            }
        except Exception as exc:
            # Le detail technique reste dans le journal : la page Nettoyage
            # n'affiche qu'une cause et une action faisable.
            self._log(f"Nettoyage: lecture de l'inventaire impossible ({exc})")
            return {
                "error": self._message_echec_action(
                    "Rien n'a été supprimé."
                ),
                "items": [],
                "deletable_count": 0,
                "protected_count": 0,
                "errors": [],
                "log_path": "",
            }
        resultat = suite_cleanup.build_inventory(remote, local)
        self._cleanup_last_inventory = resultat
        return resultat

    def action_cleanup_delete(self, ids):
        if self._is_local_mode():
            self._show_ssh_only_info("Nettoyage")
            return
        self._run_async("Nettoyage", lambda: self._cleanup_delete_worker(ids))

    def _cleanup_delete_worker(self, ids):
        # Mémorisé avant le rafraîchissement : c'est l'inventaire que
        # l'utilisateur a vu et sur lequel il a coché ses éléments.
        reference = self._cleanup_last_inventory
        inventaire = self.cleanup_inventory()
        if inventaire.get("error"):
            self._show_alert("Nettoyage impossible", str(inventaire["error"]))
            raise RuntimeError(inventaire["error"])

        # L'inventaire affiché fait référence : un identifiant qui n'y figurait
        # pas est refusé, alors qu'un élément connu et disparu est « déjà absent ».
        reference = reference or inventaire
        try:
            elements, absents = suite_cleanup.selection(reference, ids or [])
        except suite_cleanup.CleanupRefused as exc:
            self._show_alert("Suppression refusée", str(exc))
            raise RuntimeError(str(exc)) from exc

        if not elements and not absents:
            self._show_alert("Nettoyage", "Aucun élément sélectionné : coche au moins une ligne supprimable.")
            raise RuntimeError("aucun element selectionne")

        journal = inventaire.get("log_path") or suite_cleanup.cleanup_log_path()
        try:
            suite_cleanup.append_cleanup_log(
                journal,
                "selection",
                ", ".join(item["id"] for item in elements) or "(aucun)",
                "confirmation explicite",
            )
        except suite_cleanup.CleanupRefused as exc:
            self._show_alert("Nettoyage impossible", str(exc))
            raise RuntimeError(str(exc)) from exc

        resultats = []
        erreurs = []
        for identifiant in absents:
            try:
                suite_cleanup.append_cleanup_log(journal, "deja-absent", identifiant, "ignore")
            except suite_cleanup.CleanupRefused as exc:
                erreurs.append(f"Journal indisponible pour {identifiant} : {exc}")
                continue
            resultats.append(f"Déjà absent : {identifiant}")
        for element in elements:
            try:
                action = element.get("delete") or {}
                if action.get("kind") == "docker_container":
                    resultats.append(self._cleanup_delete_container(element, journal))
                else:
                    resultat = suite_cleanup.remove_local_item(element, log_path=journal)
                    resultats.append(f"{element['label']} : {resultat['message']}")
            except suite_cleanup.CleanupRefused as exc:
                suite_cleanup.append_cleanup_log(journal, "echec", element.get("id", ""), str(exc))
                erreurs.append(f"{element.get('label') or element.get('id')} : {exc}")
            except ConnexionSSHPerdue as exc:
                erreurs.append(f"Connexion perdue : {exc.detail}")
                break

        if erreurs:
            detail = "\n".join(f"- {erreur}" for erreur in erreurs)
            self._show_alert(
                "Nettoyage incomplet",
                detail + "\n\nAucun élément non sélectionné n'a été touché. Journal : " + journal,
            )
            raise RuntimeError("nettoyage incomplet")

        self._show_alert(
            "Nettoyage terminé",
            "\n".join(resultats) + "\n\nAucun volume Docker ni dossier de données n'a été supprimé."
            + "\nJournal : " + journal,
        )

    def _cleanup_delete_container(self, element, journal):
        """Revalide le conteneur juste avant `docker rm`, sans `-v`."""
        if not suite_cleanup.container_delete_allowed(element):
            raise suite_cleanup.CleanupRefused("Ce conteneur n'est pas un reste legacy supprimable.")
        faits = self._cleanup_remote_facts()
        conteneur = faits.get("container")
        identifiant = str((conteneur or {}).get("id") or "")
        nom = (conteneur or {}).get("name") or ""
        projet = (conteneur or {}).get("project") or ""
        dossier = str((conteneur or {}).get("working_dir") or "").rstrip("/")
        statut = (conteneur or {}).get("status") or ""
        if not conteneur:
            suite_cleanup.append_cleanup_log(journal, "deja-absent", element["id"], "conteneur")
            return f"{element['label']} : déjà absent."
        action = element.get("delete") or {}
        if identifiant != action.get("id"):
            raise suite_cleanup.CleanupRefused(
                "Le conteneur a été recréé depuis l'analyse (identifiant différent) ; rien n'a été supprimé."
            )
        if nom != suite_cleanup.LEGACY_CONTAINER_NAME or projet != suite_cleanup.LEGACY_DOCKER_PROJECT:
            raise suite_cleanup.CleanupRefused("Le conteneur a changé de nom ou de projet ; rien n'a été supprimé.")
        dossier_attendu = f"{str(faits.get('home') or '').rstrip('/')}/fabsuite"
        if not dossier_attendu or dossier != dossier_attendu:
            raise suite_cleanup.CleanupRefused(
                "Le dossier de projet du conteneur ne correspond plus à l'ancien dossier ; rien n'a été supprimé."
            )
        if statut in ("running", "restarting", "paused"):
            raise suite_cleanup.CleanupRefused("Le conteneur tourne encore ; arrête-le depuis Docker puis relance l'analyse.")

        suite_cleanup.append_cleanup_log(journal, "debut-suppression", element["id"], "docker rm sans -v")
        code, sortie = self._exec_remote_capture(
            self._docker_distant(f"timeout 30 docker rm {shlex.quote(identifiant)}"),
            timeout_sec=60,
        )
        if code != 0:
            detail = (sortie or "docker rm a echoue").strip()
            self._log(f"[cleanup] docker rm {element['id']}: {detail}")
            suite_cleanup.append_cleanup_log(journal, "echec-suppression", element["id"], detail)
            raise suite_cleanup.CleanupRefused(
                "Le conteneur n'a pas pu être supprimé.\n\n"
                "Vérifie qu'il est bien arrêté, puis relance « Analyser » et la "
                "suppression. Le détail technique est dans le journal."
            )
        suite_cleanup.append_cleanup_log(journal, "supprime", element["id"], "conteneur, volumes conserves")
        return f"{element['label']} : conteneur supprimé, volumes conservés."

    # ─── Copie hors-site tiree par le poste Windows ───
    #
    # Le serveur ne pousse rien : ce poste lit en SFTP le dernier snapshot
    # VALIDE et le recopie chez lui. Aucune ecriture distante, aucun marqueur
    # serveur : l'etat du voyant vit dans le dossier personnel du poste.

    @staticmethod
    def _offsite_config_path():
        return Path.home() / fabsuite_offsite.CONFIG_FILENAME

    @staticmethod
    def _offsite_state_path():
        return Path.home() / fabsuite_offsite.ETAT_FILENAME

    def _offsite_config(self):
        return fabsuite_offsite.lire_json(self._offsite_config_path())

    def _offsite_enregistrer_config(self, donnees):
        return fabsuite_offsite.ecrire_json(self._offsite_config_path(), donnees)

    def offsite_status(self):
        """Etat local du voyant : lisible sans aucune connexion SSH."""
        config = self._offsite_config()
        etat = fabsuite_offsite.lire_etat(self._offsite_state_path())
        destination = str(config.get("dest_dir") or "").strip()
        snapshot = str(etat.get("snapshot") or "") if etat.get("ok") else ""
        voyant = fabsuite_offsite.fraicheur(
            etat.get("at") if etat.get("ok") else "", snapshot=snapshot
        )
        # Une tentative recente en echec doit se voir tout de suite : sinon le
        # voyant resterait vert pendant une semaine alors que plus rien ne part.
        if etat.get("last_error") and voyant["state"] == "ok":
            voyant["state"] = "attention"
            voyant["echec"] = True
        copies = []
        if destination:
            try:
                copies = fabsuite_offsite.lister_copies(
                    fabsuite_offsite.dossier_copies(destination), avec_taille=False
                )
            except Exception as exc:
                # Disque retire entre deux lectures : le voyant reste lisible.
                self._log(f"Copie hors-site: lecture du dossier impossible ({exc}).")
        return {
            "dest": destination,
            "hour": str(config.get("hour") or OFFSITE_HEURE_DEFAUT),
            "freshness": voyant,
            "last_ok": bool(etat.get("ok")),
            "last_at": str(etat.get("at") or ""),
            "snapshot": snapshot,
            "last_attempt": str(etat.get("last_attempt") or ""),
            "last_error": str(etat.get("last_error") or ""),
            "copies": [copie["name"] for copie in copies],
        }

    def set_offsite_dir(self, chemin):
        """Memorise le dossier de destination choisi (ou saisi) par l'operateur."""
        texte = str(chemin or "").strip()
        if not texte:
            return {"error": "Indique un dossier de destination."}
        dossier = Path(texte).expanduser()
        config = self._offsite_config()
        config["dest_dir"] = str(dossier)
        if not self._offsite_enregistrer_config(config):
            return {
                "error": "Le dossier n'a pas pu etre enregistre dans ta "
                "configuration. Verifie les droits de ton dossier personnel."
            }
        if not dossier.exists():
            return {
                "dir": str(dossier),
                "warning": f"Le dossier « {dossier} » n'existe pas encore. "
                "Branche le disque USB ; la copie le signalera clairement.",
            }
        if not dossier.is_dir():
            return {
                "dir": str(dossier),
                "warning": f"« {dossier} » n'est pas un dossier.",
            }
        return {"dir": str(dossier)}

    def action_choose_offsite_dir(self):
        """Ouvre le selecteur de dossier du poste (aucune connexion requise)."""
        choix = self._choisir_dossier_natif()
        if choix.get("error"):
            self._show_alert("Dossier non choisi", choix["error"])
            return choix
        if choix.get("cancelled"):
            self._log("Choix du dossier de copie hors-site annule.")
            return choix
        resultat = self.set_offsite_dir(choix["dir"])
        if resultat.get("error"):
            self._show_alert("Dossier non enregistre", resultat["error"])
        elif resultat.get("warning"):
            self._show_alert("Dossier enregistre", resultat["warning"])
        else:
            self._log(f"Dossier de copie hors-site: {resultat['dir']}")
        self._request_front_refresh("refreshOffsiteState")
        return resultat

    def _choisir_dossier_natif(self):
        """Selecteur de dossier : tkinter si present, sinon Windows Forms."""
        try:
            import tkinter
            from tkinter import filedialog

            fenetre = tkinter.Tk()
            fenetre.withdraw()
            try:
                fenetre.attributes("-topmost", True)
            except Exception:
                pass
            chemin = filedialog.askdirectory(
                parent=fenetre,
                title="Dossier de la copie hors-site",
                mustexist=True,
            )
            fenetre.destroy()
            return {"dir": chemin} if chemin else {"cancelled": True}
        except Exception as exc:
            self._log(f"Selecteur tkinter indisponible ({exc}); essai Windows Forms.")
        if os.name != "nt":
            return {
                "error": "Aucun selecteur de dossier n'est disponible ici. "
                "Saisis le chemin dans le champ, puis appuie sur Entree."
            }
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$d.Description = 'Dossier de la copie hors-site'; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) "
            "{ $d.SelectedPath }"
        )
        try:
            proc = executer_capture(
                [SHELL_COMMANDE, "-NoProfile", "-STA", "-Command", script],
                capture_output=True,
                timeout=300,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {
                "error": "Le selecteur de dossier n'a pas pu s'ouvrir "
                f"({exc}). Saisis le chemin dans le champ, puis appuie sur Entree."
            }
        chemin = (proc.stdout or "").strip()
        if chemin:
            return {"dir": chemin}
        return {"cancelled": True}

    def action_pull_backup(self):
        if self._is_local_mode():
            self._show_ssh_only_info("Copie hors-site")
            return
        config = self._offsite_config()
        if not str(config.get("dest_dir") or "").strip():
            self._show_alert(
                "Dossier de destination manquant",
                "Choisis d'abord le dossier qui doit recevoir la copie "
                "(disque USB, dossier OneDrive/Nextcloud ou NAS monte), "
                "avec le bouton « Choisir un dossier… ».",
            )
            return
        try:
            self._require_connection()
        except NonConnecte as exc:
            self._show_alert("Non connecte", f"{exc}. Clique sur Connecter, puis relance la copie.")
            return
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la copie hors-site", "[offsite]")
            self._log(f"Copie hors-site refusee: {exc.detail}")
            return
        self._run_async("Copie hors-site", self._pull_backup_worker)

    def _pull_backup_worker(self):
        config = self._offsite_config()
        destination = str(config.get("dest_dir") or "")
        self._log(
            "Copie hors-site: lecture seule du serveur, "
            f"destination {destination or '(aucun dossier)'}..."
        )
        try:
            resultat = self._pull_backup_run(destination)
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la copie hors-site", "[offsite]")
            raise RuntimeError(f"copie hors-site interrompue: {exc}") from exc
        except OffsiteError as exc:
            fabsuite_offsite.noter_echec(self._offsite_state_path(), str(exc))
            self._request_front_refresh("refreshOffsiteState")
            self._show_alert("Copie hors-site impossible", str(exc))
            raise RuntimeError("copie hors-site impossible") from exc
        except Exception as exc:
            self._log(f"Copie hors-site: echec technique ({exc})")
            message = (
                "La copie hors-site n'a pas pu aboutir.\n\n"
                "Verifie la connexion SSH puis relance. Aucun fichier du "
                "serveur n'a ete modifie."
            )
            fabsuite_offsite.noter_echec(self._offsite_state_path(), message)
            self._request_front_refresh("refreshOffsiteState")
            self._show_alert("Copie hors-site impossible", message)
            raise RuntimeError("copie hors-site impossible") from exc

        self._request_front_refresh("refreshOffsiteState")
        self._show_alert(
            "Copie hors-site terminee",
            self._message_copie_reussie(resultat),
        )

    @staticmethod
    def _message_copie_reussie(resultat):
        taille = fabsuite_offsite.taille_lisible(resultat.get("bytes", 0))
        lignes = [
            f"Snapshot : {resultat.get('snapshot', 'inconnu')}",
            f"Date du snapshot : {resultat.get('created_at') or 'inconnue'}",
            f"Taille : {taille} ({resultat.get('files', 0)} fichier(s))",
            f"Destination : {resultat.get('dest', '')}",
            f"Temps pris : {resultat.get('duration_s', 0)} s",
            "Integrite : empreinte SHA-256 identique au manifeste du serveur.",
        ]
        if resultat.get("reused"):
            lignes.append(
                "Cette copie etait deja presente et intacte : rien n'a ete "
                "retelecharge."
            )
        supprimees = resultat.get("deleted") or []
        if supprimees:
            lignes.append(
                "Anciennes copies locales supprimees (conservation "
                f"{fabsuite_offsite.CONSERVATION_DEFAUT}) : "
                + ", ".join(supprimees)
            )
        lignes.append("")
        lignes.append(
            "Le serveur n'a pas ete modifie (lecture seule, aucun deplacement, "
            "aucun marqueur)."
        )
        return "\n".join(lignes)

    def _pull_backup_run(self, destination):
        """Copie le dernier snapshot valide ; retourne le bilan affiche."""
        self._require_connection()
        depart = time.time()
        config = self._offsite_config()
        dossier = fabsuite_offsite.verifier_destination(
            destination or config.get("dest_dir")
        )
        racine = self._remote_backup_root()
        try:
            sftp = self.client.open_sftp()
        except Exception as exc:
            raise OffsiteError(
                "La connexion SFTP au serveur a echoue.\n\n"
                "Verifie la connexion SSH puis relance la copie."
            ) from exc
        # Un transfert ne doit pas attendre indefiniment un serveur muet : le
        # canal SFTP rend la main apres 120 s sans octet.
        try:
            sftp.get_channel().settimeout(120)
        except Exception:
            pass
        try:
            snapshot = self._choisir_snapshot_distant(sftp, racine)
            dossier = fabsuite_offsite.verifier_destination(
                dossier, snapshot["bytes"]
            )
            copies = fabsuite_offsite.dossier_copies(dossier)
            try:
                copies.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise OffsiteError(
                    f"Le dossier de copies « {copies} » n'a pas pu etre cree.\n\n"
                    "Choisis un autre dossier de destination."
                ) from exc

            finale = copies / snapshot["name"]
            verifie = None
            reprise = False
            if finale.is_dir() and not finale.is_symlink():
                try:
                    verifie = fabsuite_offsite.verifier_copie(snapshot, finale)
                    reprise = True
                except OffsiteError:
                    # Copie locale abimee : elle porte notre nom, dans notre
                    # dossier de copies. La refaire est sans risque.
                    fabsuite_offsite.supprimer_copie(copies, snapshot["name"])

            if verifie is None:
                # Restes d'un arret brutal (limite d'une heure, fermeture du
                # poste) : ils portent le nom du snapshot et notre prefixe.
                for reste in copies.glob(f".{snapshot['name']}.partiel-*"):
                    shutil.rmtree(reste, ignore_errors=True)
                temporaire = copies / f".{snapshot['name']}.partiel-{os.getpid()}"
                shutil.rmtree(temporaire, ignore_errors=True)
                try:
                    verifie = self._telecharger_snapshot(
                        sftp, snapshot, racine, temporaire
                    )
                except BaseException:
                    # Seul le dossier partiel cree par cette copie est efface :
                    # aucun fichier du serveur, aucune autre copie locale.
                    shutil.rmtree(temporaire, ignore_errors=True)
                    raise
                fabsuite_offsite.supprimer_copie(copies, snapshot["name"])
                try:
                    os.replace(temporaire, finale)
                except OSError as exc:
                    shutil.rmtree(temporaire, ignore_errors=True)
                    raise OffsiteError(
                        "La copie a ete telechargee mais n'a pas pu etre "
                        "installee dans le dossier de destination (fichier "
                        "verrouille ou disque retire).\n\n"
                        "Rebranche le disque puis relance la copie."
                    ) from exc

            supprimees = fabsuite_offsite.appliquer_retention(
                copies,
                fabsuite_offsite.CONSERVATION_DEFAUT,
                proteger=snapshot["name"],
            )
            duree = max(0, int(time.time() - depart))
            maintenant = datetime.now().astimezone().isoformat(timespec="seconds")
            etat = {
                "ok": True,
                "at": maintenant,
                "snapshot": snapshot["name"],
                "created_at": snapshot["created_at"],
                "bytes": verifie["bytes"],
                "files": verifie["files"],
                "dest": str(finale),
                "verified": "sha256",
                "duration_s": duree,
                "last_attempt": maintenant,
                "last_error": "",
            }
            fabsuite_offsite.ecrire_etat(self._offsite_state_path(), etat)
            self._log(
                "Copie hors-site terminee: "
                f"{snapshot['name']} -> {finale} "
                f"({fabsuite_offsite.taille_lisible(verifie['bytes'])})"
            )
            return {
                "snapshot": snapshot["name"],
                "created_at": snapshot["created_at"],
                "dest": str(finale),
                "bytes": verifie["bytes"],
                "files": verifie["files"],
                "duration_s": duree,
                "deleted": supprimees,
                "reused": reprise,
            }
        finally:
            try:
                sftp.close()
            except Exception:
                pass

    def _remote_backup_root(self):
        """Dossier des snapshots, lu sans rien modifier sur le serveur."""
        remote_dir = self._resolve_remote_dir()
        commande = (
            f"cd {shlex.quote(remote_dir)} && "
            f"NON_INTERACTIVE=1 bash ./{modes.SCRIPT_HELPER} report"
        )
        try:
            code, sortie = self._exec_remote_capture(commande, timeout_sec=60)
            etat = self._parse_backup_report(sortie)
            if etat and etat.get("root"):
                return str(etat["root"])
            if etat and etat.get("last"):
                return _dossier_parent_distant(etat["last"])
        except Exception as exc:
            self._log(
                "Copie hors-site: rapport serveur illisible "
                f"({exc}); dossier de sauvegarde par defaut utilise."
            )
        home = self.remote_home or ""
        if not home:
            try:
                home = self._exec_remote_simple("echo $HOME").strip()
            except Exception:
                home = ""
        if home:
            return f"{home}/{modes.DOSSIER_BACKUP_HORS_SITE}"
        raise OffsiteError(
            "Le dossier des sauvegardes du serveur n'a pas pu etre trouve.\n\n"
            "Verifie que la suite est installee, puis relance la copie."
        )

    @staticmethod
    def _sftp_lire(sftp, chemin, limite):
        """Petit fichier distant en memoire (manifeste, marqueur)."""
        try:
            with sftp.open(chemin, "rb") as flux:
                donnees = flux.read(limite + 1)
        except Exception:
            return None
        if not donnees or len(donnees) > limite:
            return None
        return donnees

    def _choisir_snapshot_distant(self, sftp, racine):
        try:
            attributs = sftp.listdir_attr(racine)
        except Exception as exc:
            raise OffsiteError(
                f"Impossible de lire le dossier des sauvegardes du serveur "
                f"({racine}).\n\n"
                "Verifie que la suite est installee et que la session SSH est "
                "active, puis relance."
            ) from exc
        noms = [
            attribut.filename
            for attribut in attributs
            if stat.S_ISDIR(attribut.st_mode)
            and fabsuite_offsite.est_nom_snapshot(attribut.filename)
        ]
        snapshot = fabsuite_offsite.choisir_snapshot(
            noms,
            lambda nom: self._sftp_lire(
                sftp, f"{racine}/{nom}/manifest.json", 4 * 1024 * 1024
            ),
            lambda nom: self._sftp_lire(sftp, f"{racine}/{nom}/snapshot.ok", 8192),
        )
        if snapshot is None:
            if noms:
                self._log(
                    "Copie hors-site: aucun candidat valide parmi "
                    + ", ".join(sorted(noms)[-5:])
                )
            raise OffsiteError(
                "Aucun snapshot valide n'est disponible sur le serveur.\n\n"
                "Lance d'abord « Sauvegarder » (ou « Verifier les snapshots » "
                "puis « Mettre de cote les invalides »), puis relance la copie. "
                "Les dossiers invalides ne sont jamais copies."
            )
        self._log(
            f"Copie hors-site: snapshot choisi {snapshot['name']} "
            f"({fabsuite_offsite.taille_lisible(snapshot['bytes'])})."
        )
        return snapshot

    def _telecharger_snapshot(self, sftp, snapshot, racine, destination):
        destination = Path(destination)
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OffsiteError(
                f"Le dossier temporaire « {destination} » n'a pas pu etre cree.\n\n"
                "Verifie l'espace libre et les droits du dossier de destination."
            ) from exc
        for nom in fabsuite_offsite.fichiers_snapshot(snapshot):
            if not fabsuite_offsite.nom_fichier_sur(nom):
                raise OffsiteError(
                    "Le manifeste du serveur contient un nom de fichier "
                    "invalide : aucun fichier n'a ete copie."
                )
            if self._cancel_requested.is_set():
                raise RuntimeError("action annulee par l'operateur")
            distant = f"{racine}/{snapshot['name']}/{nom}"
            local = destination / nom
            self._log(f"Copie hors-site: {nom}...")
            try:
                sftp.get(distant, str(local))
            except Exception as exc:
                raise OffsiteError(
                    f"Le telechargement de « {nom} » a echoue.\n\n"
                    "Verifie la connexion et l'espace libre du disque, puis "
                    "relance la copie. Aucun fichier du serveur n'a ete "
                    "modifie."
                ) from exc
        return fabsuite_offsite.verifier_copie(snapshot, destination)

    # ── Connexion silencieuse pour la tache planifiee ──

    def pull_backup_cli(self):
        """Entree `--pull-backup` : copie silencieuse, sans interface."""
        config = self._offsite_config()
        destination = str(config.get("dest_dir") or "").strip()
        serveur = config.get("server") or {}
        if not destination or not serveur.get("host"):
            message = (
                "La copie automatique n'est pas configuree. Ouvre le GUI, "
                "connecte-toi au serveur, choisis un dossier puis clique sur "
                "« Activer la copie automatique »."
            )
            fabsuite_offsite.noter_echec(self._offsite_state_path(), message)
            print(f"[offsite] ECHEC: {message}", flush=True)
            return 2
        try:
            self._offsite_connecter(serveur)
            resultat = self._pull_backup_run(destination)
        except OffsiteError as exc:
            fabsuite_offsite.noter_echec(self._offsite_state_path(), str(exc))
            print(f"[offsite] ECHEC: {exc}", flush=True)
            return 3
        except Exception as exc:
            self._journaliser_traceback("copie automatique hors-site")
            message = (
                "La copie automatique a echoue (detail technique dans "
                ".fabsuite_ssh_gui_traceback.log). Verifie la connexion au "
                "serveur puis relance depuis le GUI."
            )
            fabsuite_offsite.noter_echec(self._offsite_state_path(), message)
            print(f"[offsite] ECHEC: {message}", flush=True)
            self._log(f"Copie automatique: {exc}")
            return 3
        finally:
            client = self.client
            self.client = None
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
        print(
            "[offsite] ok: "
            f"{resultat['snapshot']} -> {resultat['dest']} "
            f"({fabsuite_offsite.taille_lisible(resultat['bytes'])})",
            flush=True,
        )
        return 0

    def _journaliser_traceback(self, label):
        try:
            with (Path.home() / ".fabsuite_ssh_gui_traceback.log").open(
                "a", encoding="utf-8"
            ) as journal:
                journal.write(
                    f"\n--- {datetime.now().astimezone().isoformat()} "
                    f"{label} ---\n{traceback.format_exc()}"
                )
        except OSError:
            pass

    def _offsite_connecter(self, serveur):
        if paramiko is None:
            raise OffsiteError(
                "Le module SSH (paramiko) n'est pas disponible sur ce poste : "
                "lance de nouveau le lanceur FabSuite."
            )
        host = str(serveur.get("host") or "").strip()
        user = str(serveur.get("user") or "").strip()
        if not host or not user:
            raise OffsiteError(
                "La connexion enregistree pour la copie automatique est "
                "incomplete.\n\nOuvre le GUI, connecte-toi au serveur, puis "
                "clique de nouveau sur « Activer la copie automatique »."
            )
        try:
            port = int(serveur.get("port") or 22)
        except (TypeError, ValueError):
            port = 22
        auth = str(serveur.get("auth") or "password").strip()
        secret = ""
        chiffre = str(serveur.get("secret") or "")
        if chiffre:
            secret = self._offsite_dechiffrer(chiffre)
        kwargs = {
            "hostname": host,
            "port": port,
            "username": user,
            "timeout": 15,
            "banner_timeout": 15,
            "auth_timeout": 15,
            "allow_agent": False,
            "look_for_keys": False,
        }
        if auth == "key":
            chemin = str(serveur.get("key_path") or "").strip()
            if not chemin:
                raise OffsiteError(
                    "La cle SSH enregistree pour la copie automatique est "
                    "absente. Reactive la copie automatique depuis le GUI."
                )
            kwargs["key_filename"] = chemin
            if secret:
                kwargs["passphrase"] = secret
        else:
            if not secret:
                raise OffsiteError(
                    "Le mot de passe enregistre pour la copie automatique est "
                    "absent.\n\nOuvre le GUI, connecte-toi, puis clique de "
                    "nouveau sur « Activer la copie automatique »."
                )
            kwargs["password"] = secret

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(**kwargs)
        except Exception as exc:
            try:
                client.close()
            except Exception:
                pass
            self._log(f"Copie automatique: connexion SSH impossible ({exc})")
            if isinstance(exc, (socket.timeout, TimeoutError)):
                cause = "le serveur ne repond pas (eteint ou hors du reseau du lycee)"
            elif isinstance(exc, socket.gaierror):
                cause = "le nom du serveur est introuvable"
            elif isinstance(exc, getattr(paramiko, "AuthenticationException", ())):
                cause = "le mot de passe ou la cle a ete refuse"
            else:
                cause = "la session n'a pas pu s'ouvrir"
            raise OffsiteError(
                f"Connexion au serveur impossible ({user}@{host}:{port}) : "
                f"{cause}.\n\nLa copie reprendra a la prochaine occasion ; "
                "aucune donnee n'est perdue sur le serveur."
            ) from exc
        self.client = client
        try:
            self.remote_home = self._exec_remote_simple("echo $HOME").strip()
        except Exception:
            self.remote_home = None
        return client

    # ── Protection du secret local (DPAPI Windows) ──

    @staticmethod
    def _dpapi(donnees, proteger):
        """CryptProtectData / CryptUnprotectData, lies au compte Windows."""
        if os.name != "nt":
            return None
        try:
            import ctypes
            from ctypes import wintypes
        except Exception:
            return None

        class DonneesBlob(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        tampon = ctypes.create_string_buffer(donnees, len(donnees))
        entree = DonneesBlob(
            len(donnees),
            ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char)),
        )
        sortie = DonneesBlob()
        try:
            crypt32 = ctypes.windll.crypt32
            kernel32 = ctypes.windll.kernel32
        except Exception:
            return None
        fonction = (
            crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
        )
        ok = fonction(
            ctypes.byref(entree),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(sortie),
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(sortie.pbData, sortie.cbData)
        finally:
            try:
                kernel32.LocalFree(ctypes.cast(sortie.pbData, ctypes.c_void_p))
            except Exception:
                pass

    def _offsite_proteger(self, secret):
        chiffre = self._dpapi(str(secret or "").encode("utf-8"), True)
        if chiffre is None:
            raise OffsiteError(
                "Windows n'a pas pu proteger le mot de passe pour la copie "
                "automatique.\n\nLa copie manuelle reste disponible ; pour "
                "l'automatiser, relance ce GUI depuis le poste Windows."
            )
        return base64.b64encode(chiffre).decode("ascii")

    def _offsite_dechiffrer(self, chiffre):
        try:
            brut = base64.b64decode(chiffre.encode("ascii"), validate=True)
        except Exception:
            brut = b""
        clair = self._dpapi(brut, False) if brut else None
        if clair is None:
            raise OffsiteError(
                "Le mot de passe enregistre pour la copie automatique ne peut "
                "plus etre lu (compte Windows different ou fichier modifie).\n\n"
                "Ouvre le GUI, connecte-toi, puis reactive la copie automatique."
            )
        return clair.decode("utf-8", errors="replace")

    # ── Tache planifiee Windows ──

    @staticmethod
    def _offsite_windows():
        return os.name == "nt"

    def _offsite_commande(self, args, timeout=60):
        """Commande locale Windows, sans jamais laisser passer une trace brute."""
        try:
            proc = executer_capture(
                args, capture_output=True, timeout=timeout
            )
        except FileNotFoundError as exc:
            raise OffsiteError(
                "La commande Windows necessaire (schtasks ou PowerShell) est "
                "introuvable sur ce poste.\n\nLa copie automatique se configure "
                "depuis un poste Windows standard."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise OffsiteError(
                "Windows n'a pas repondu dans le delai prevu.\n\n"
                "Ferme la fenetre des taches planifiees si elle est ouverte, "
                "puis reessaie."
            ) from exc
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")

    def offsite_task_status(self):
        """Etat de la tache planifiee, interroge separement du voyant."""
        return self._offsite_task_state()

    def _offsite_task_state(self):
        """Etat de la tache planifiee, lu sans connexion SSH."""
        if not self._offsite_windows():
            detail = "disponible seulement sur le poste Windows"
            return {
                "available": False,
                "installed": False,
                "detail": detail,
                **_offsite_message_detail(detail),
            }
        nom = OFFSITE_TACHE_NOM.replace("'", "''")
        script = (
            f"$n='{nom}'; try {{ "
            "$t=Get-ScheduledTask -TaskName $n -ErrorAction Stop; "
            "$i=Get-ScheduledTaskInfo -TaskName $n; "
            "$inv=[Globalization.CultureInfo]::InvariantCulture; "
            "$last=if ($i.LastRunTime) { $i.LastRunTime.ToString('yyyy-MM-ddTHH:mm:ss', $inv) } else { '' }; "
            "$next=if ($i.NextRunTime) { $i.NextRunTime.ToString('yyyy-MM-ddTHH:mm:ss', $inv) } else { '' }; "
            "[pscustomobject]@{installed=$true; state=[string]$t.State; "
            "last=$last; next=$next; "
            "result=[int]$i.LastTaskResult} | ConvertTo-Json -Compress "
            "} catch { '{\"installed\":false}' }"
        )
        try:
            code, sortie = self._offsite_commande(
                [
                    SHELL_COMMANDE,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    script,
                ],
                timeout=30,
            )
        except OffsiteError as exc:
            return {
                "available": False,
                "installed": False,
                "detail": str(exc),
                **_offsite_message_detail(str(exc)),
            }
        except Exception as exc:
            detail = f"lecture de la tache impossible ({exc})"
            return {
                "available": False,
                "installed": False,
                "detail": detail,
                **_offsite_message_detail(detail),
            }
        for ligne in reversed((sortie or "").strip().splitlines()):
            ligne = ligne.strip()
            if not ligne.startswith("{"):
                continue
            try:
                donnees = json.loads(ligne)
            except ValueError:
                continue
            if not isinstance(donnees, dict):
                continue
            if not donnees.get("installed"):
                return {
                    "available": True,
                    "installed": False,
                    **_offsite_message_detail(
                        "inactive (aucune tâche planifiée Windows)",
                        "attention",
                    ),
                }
            champs = {
                "state": str(donnees.get("state") or ""),
                "last": str(donnees.get("last") or ""),
                "next": str(donnees.get("next") or ""),
                "result": donnees.get("result"),
            }
            message = _offsite_message_tache(champs)
            return {
                "available": True,
                "installed": True,
                **champs,
                "next_label": _offsite_date_lisible(champs["next"]),
                "message": message["message"],
                "niveau": message["niveau"],
            }
        detail = "etat de la tache illisible (PowerShell muet)"
        return {
            "available": False,
            "installed": False,
            "detail": detail,
            **_offsite_message_detail(detail),
        }

    def _offsite_creer_tache(self, heure):
        if not self._offsite_windows():
            raise OffsiteError(
                "La copie automatique se cree depuis le poste Windows uniquement."
            )
        executable = Path(sys.executable)
        pythonw = executable.with_name("pythonw.exe")
        if pythonw.is_file():
            executable = pythonw
        script = self._offsite_script_path()
        xml = _offsite_xml_tache(
            str(executable), str(script), heure, datetime.now().strftime("%Y-%m-%d")
        )
        chemin = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".xml", delete=False, encoding="utf-16"
            ) as fichier:
                fichier.write(xml)
                chemin = fichier.name
            code, sortie = self._offsite_commande(
                [
                    "schtasks",
                    "/Create",
                    "/TN",
                    OFFSITE_TACHE_NOM,
                    "/XML",
                    chemin,
                    "/F",
                ],
                timeout=60,
            )
        except OSError as exc:
            raise OffsiteError(
                "Windows n'a pas pu preparer la tache planifiee.\n\n"
                "Verifie que le dossier temporaire est accessible, puis reessaie."
            ) from exc
        finally:
            if chemin:
                try:
                    os.unlink(chemin)
                except OSError:
                    pass
        if code != 0:
            detail = sortie.strip()[:400]
            self._log(f"Copie automatique: schtasks a echoue ({code}): {detail}")
            if _offsite_acces_refuse(sortie):
                raise OffsiteError(
                    "La tache planifiee Windows n'a pas pu etre creee "
                    f"(code {code}) : Windows a refuse l'acces.\n\n"
                    "Le lanceur n'a pas les droits necessaires pour creer une "
                    "tache sur ce poste (controle de compte utilisateur ou "
                    "droits du compte). La copie manuelle « Récupérer la "
                    "derniere sauvegarde » reste disponible."
                )
            raise OffsiteError(
                "La tache planifiee Windows n'a pas pu etre creee "
                f"(code {code}).\n\n"
                f"Message de Windows : {detail}\n\n"
                "Une strategie du lycee peut interdire les taches planifiees. "
                "Dans ce cas, la copie manuelle « Récupérer la dernière "
                "sauvegarde » reste disponible."
            )
        return True

    def _offsite_serveur_actuel(self):
        """Serveur et secret protege, prets pour la tache planifiee."""
        if not self._offsite_windows():
            raise OffsiteError(
                "La copie automatique se configure depuis le poste Windows."
            )
        config = self._offsite_config()
        if not str(config.get("dest_dir") or "").strip():
            raise OffsiteError(
                "Choisis d'abord le dossier de destination de la copie "
                "(bouton « Choisir un dossier… »)."
            )
        host = str(self.state.get("host") or "").strip()
        user = str(self.state.get("user") or "").strip()
        if not host or not user:
            raise OffsiteError(
                "Connecte-toi d'abord au serveur : la copie automatique "
                "enregistre cette connexion pour se lancer sans toi."
            )
        auth = str(self.state.get("auth") or "password").strip()
        secret = ""
        cle = ""
        if auth == "key":
            cle = str(self.state.get("key_path") or "").strip()
            if not cle:
                raise OffsiteError(
                    "La cle SSH n'est pas renseignee dans les options de "
                    "connexion : la tache ne pourrait pas se connecter."
                )
            pwd = str(self.state.get("password") or "")
            if pwd:
                secret = self._offsite_proteger(pwd)
        else:
            pwd = str(self.state.get("password") or "")
            if not pwd:
                raise OffsiteError(
                    "Le mot de passe SSH n'est pas disponible : reconnecte-toi "
                    "au serveur, puis reactive la copie automatique."
                )
            secret = self._offsite_proteger(pwd)
        try:
            port = int(str(self.state.get("port") or "22"))
        except ValueError:
            port = 22
        return {
            "host": host,
            "port": port,
            "user": user,
            "auth": auth,
            "key_path": cle,
            "secret": secret,
        }

    def action_enable_offsite_task(self, hour=""):
        if self._is_local_mode():
            self._show_ssh_only_info("Copie automatique hors-site")
            return
        heure = str(hour or OFFSITE_HEURE_DEFAUT).strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", heure):
            self._show_alert(
                "Heure invalide",
                "Choisis une heure au format HH:MM (par exemple 12:30).",
            )
            return
        try:
            self._require_connection()
        except NonConnecte as exc:
            self._show_alert(
                "Non connecte", f"{exc}. Clique sur Connecter, puis reactive la copie automatique."
            )
            return
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("l'activation de la copie", "[offsite]")
            self._log(f"Copie automatique refusee: {exc.detail}")
            return
        try:
            serveur = self._offsite_serveur_actuel()
        except OffsiteError as exc:
            self._show_alert("Copie automatique impossible", str(exc))
            return
        self._run_async(
            "Activation de la copie automatique",
            lambda: self._enable_offsite_worker(heure, serveur),
        )

    def _enable_offsite_worker(self, heure, serveur):
        config = self._offsite_config()
        config["hour"] = heure
        config["server"] = serveur
        try:
            if not self._offsite_enregistrer_config(config):
                raise OffsiteError(
                    "La configuration de la copie automatique n'a pas pu etre "
                    "enregistree. Verifie les droits de ton dossier personnel."
                )
            self._offsite_creer_tache(heure)
        except OffsiteError as exc:
            self._show_alert("Copie automatique impossible", str(exc))
            raise
        etat = self._offsite_task_state()
        self._request_front_refresh("refreshOffsiteState")
        if not etat.get("installed"):
            self._show_alert(
                "Tache creee mais introuvable",
                "Windows a accepte la creation, mais la tache « "
                f"{OFFSITE_TACHE_NOM} » reste illisible.\n\n"
                "Ouvre le Planificateur de taches Windows pour verifier son "
                "etat, puis rafraichis cette carte.",
            )
            return
        prochaine = etat.get("next_label") or "prochaine execution inconnue"
        self._show_alert(
            "Copie automatique activee",
            f"Windows copiera le dernier snapshot valide chaque jour a "
            f"{heure}, et rattrapera l'heure manquee au prochain demarrage.\n\n"
            f"Prochaine execution : {prochaine}\n\n"
            "Si le serveur est eteint ou hors du reseau, la tache se termine "
            "proprement et reessaiera le lendemain. Le serveur n'est jamais "
            "modifie.",
        )

    def action_disable_offsite_task(self):
        if not self._offsite_windows():
            self._show_alert(
                "Copie automatique",
                "La tache planifiee se pilote depuis le poste Windows.",
            )
            return
        self._run_async("Desactivation de la copie automatique", self._disable_offsite_worker)

    def _disable_offsite_worker(self):
        try:
            code, sortie = self._offsite_commande(
                ["schtasks", "/Delete", "/TN", OFFSITE_TACHE_NOM, "/F"],
                timeout=60,
            )
        except OffsiteError as exc:
            self._show_alert("Desactivation impossible", str(exc))
            raise
        etat = self._offsite_task_state()
        if etat.get("installed"):
            self._log(f"Copie automatique: suppression impossible ({sortie.strip()[:300]})")
            self._request_front_refresh("refreshOffsiteState")
            self._show_alert(
                "Desactivation impossible",
                "La tache planifiee est encore active.\n\n"
                "Ouvre le Planificateur de taches Windows, supprime « "
                f"{OFFSITE_TACHE_NOM} », puis rafraichis cette carte.",
            )
            return
        config = self._offsite_config()
        config.pop("server", None)
        self._offsite_enregistrer_config(config)
        self._request_front_refresh("refreshOffsiteState")
        self._show_alert(
            "Copie automatique desactivee",
            "La tache planifiee est supprimee et la connexion enregistree "
            "pour la copie automatique est effacee.\n\n"
            "Les copies deja presentes dans le dossier de destination sont "
            "conservees ; la copie manuelle reste disponible.",
        )

    # ─── Centre de controle : journal de sante et actions ───

    # Ports et pages des applications ouvertes depuis un bouton du journal.
    HEALTH_APP_PORTS = {
        app_id: (modes.PORTS_PAR_APP[app_id][1], chemin)
        for app_id, chemin in modes.PAGES_SANTE_APP.items()
    }

    @staticmethod
    def _health_env_path(remote_dir):
        return f"{str(remote_dir).rstrip('/')}/{modes.FICHIER_ENV}"

    @staticmethod
    def _health_home(remote_dir, remote_home=""):
        home = str(remote_home or "").rstrip("/")
        if home:
            return home
        dossier = str(remote_dir or "").rstrip("/")
        if dossier.rsplit("/", 1)[-1] == modes.DOSSIER_DISTANT_DEFAUT.strip("~/"):
            return dossier.rsplit("/", 1)[0]
        return dossier

    def _health_fichier(self, remote_dir, nom):
        home = self._health_home(remote_dir, getattr(self, "remote_home", ""))
        return f"{home}/{nom}"

    def _health_canal_reel(self, marker_path, env_text):
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(marker_path)}", timeout_sec=10, log_output=False
        )
        if code == 0:
            canal = str(sortie or "").strip().lower()
            if canal in ("stable", "beta"):
                return canal, True
        canal_env = str(parse_env(env_text).get("FABSUITE_CHANNEL") or "").lower()
        return ("beta" if canal_env == "beta" else "stable"), False

    def _health_fiche(self, remote_dir, env_path, env_text, force=False):
        """Lit la fiche d'état ; la régénère si elle manque, si le canal
        diffère, ou à la demande (`force=True`) pour relire `outils.json`."""
        fiche_path = self._health_fichier(
            remote_dir, modes.FICHIER_FICHE_INSTALLATION
        )
        marker_path = self._health_fichier(remote_dir, modes.FICHIER_MARQUEUR_CANAL)
        canal_reel, marqueur_present = self._health_canal_reel(
            marker_path, env_text
        )
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(fiche_path)}", timeout_sec=15, log_output=False
        )
        if code == 0:
            fiche, _erreur = fabsuite_fiche.lire_fiche_texte(sortie)
        else:
            fiche = None
        moteur_env = str(parse_env(env_text).get("DOCKER_HOST") or "").strip()
        moteur_fiche = (
            str(fiche.get("docker_host") or "").strip()
            if isinstance(fiche, dict)
            else ""
        )
        moteur_divergent = bool(moteur_env and moteur_fiche != moteur_env)
        deja_valide = (
            isinstance(fiche, dict)
            and (fiche.get("channel") == canal_reel or not marqueur_present)
            and not moteur_divergent
        )
        if deja_valide and not force:
            return fiche, ""
        motif = "en retard" if isinstance(fiche, dict) else "absente ou illisible"
        try:
            module = self._ensure_remote_fiche_module(remote_dir)
            commande = (
                f"python3 {shlex.quote(module)} regenerer "
                f"--env-file {shlex.quote(env_path)} "
                f"--channel {shlex.quote(canal_reel)} "
                f"--marqueur {shlex.quote(marker_path)} "
                f"--fiche {shlex.quote(fiche_path)}"
            )
            code2, sortie2 = self._exec_remote_capture(
                commande, timeout_sec=30, log_output=False
            )
            if code2 != 0:
                raise RuntimeError((sortie2 or f"code {code2}").strip()[:160])
            code3, sortie3 = self._exec_remote_capture(
                f"cat {shlex.quote(fiche_path)}", timeout_sec=15, log_output=False
            )
            fiche2, erreur2 = (
                fabsuite_fiche.lire_fiche_texte(sortie3)
                if code3 == 0
                else (None, "fichier absent")
            )
            if not isinstance(fiche2, dict):
                raise RuntimeError(erreur2 or "fiche régénérée illisible")
            if deja_valide:
                return fiche2, ""
            return fiche2, (
                f"La fiche d'état de l'installation était {motif} : "
                "elle a été régénérée depuis l'état réel du serveur."
            )
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception as exc:
            if deja_valide:
                return fiche, (
                    "La fiche d'état n'a pas pu être actualisée "
                    f"({exc}) : les informations affichées peuvent dater."
                )
            return None, (
                "État inconnu : la fiche d'état de l'installation est "
                f"absente ou illisible et n'a pas pu être régénérée ({exc}). "
                "Clique sur « Rafraîchir l'état » pour réessayer."
            )

    @staticmethod
    def _health_find(conteneurs, app_id, fiche=None):
        if isinstance(fiche, dict):
            entree = (fiche.get("apps") or {}).get(app_id) or {}
            attendu = str(entree.get("container") or "").strip().lower()
            if attendu:
                motif = re.compile(
                    rf"(^|[-_]){re.escape(attendu)}(-[0-9]+)?$"
                )
                for conteneur in conteneurs or []:
                    nom = str(conteneur.get("name", "")).lower().lstrip("/")
                    if nom == attendu or motif.search(nom):
                        return conteneur
                return None
        motif = container_pattern(app_id)
        for conteneur in conteneurs or []:
            if motif.search(str(conteneur.get("name", "")).lower()):
                return conteneur
        return None

    def _health_containers(self, fiche=None):
        """Tous les conteneurs du moteur de la fiche, pour distinguer les états."""
        moteur = ""
        if isinstance(fiche, dict):
            moteur = str(fiche.get("docker_host") or "").strip()
        if moteur:
            commande = self._docker_distant(
                f"docker -H {shlex.quote(moteur)} ps -a --format '{{{{json .}}}}'"
            )
        else:
            commande = self._docker_distant("docker ps -a --format '{{json .}}'")
        code, sortie = self._exec_remote_capture(
            commande,
            timeout_sec=30,
            log_output=False,
        )
        if code != 0:
            return [], (sortie or "docker ps a echoue").strip()[:300]
        conteneurs = []
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if not ligne.startswith("{"):
                continue
            try:
                element = json.loads(ligne)
            except (TypeError, ValueError):
                continue
            if not isinstance(element, dict):
                continue
            conteneurs.append(
                {
                    "name": str(element.get("Names", "")),
                    "state": str(element.get("State", "")),
                    "status": str(element.get("Status", "")),
                    "image": str(element.get("Image", "")),
                }
            )
        return conteneurs, ""

    def _health_demarrage(self, env_path, fiche_path="", fiche_present=True):
        """Contrôle de démarrage (ports, moteur, versions) depuis la fiche.

        Le module `fabsuite_demarrage.py` est mis à jour si besoin par
        `health_report` avant ce contrôle ; ici, on lit le rapport.
        """
        if not fiche_present or not fiche_path:
            return None, (
                "état inconnu : la fiche d'état de l'installation est "
                "absente ou illisible."
            )
        try:
            remote_dir = self._resolve_remote_dir()
        except Exception as exc:
            return None, f"dossier distant illisible ({exc})"
        module = f"{str(remote_dir).rstrip('/')}/{modes.SCRIPT_DEMARRAGE}"
        code, sortie = self._exec_remote_capture(
            f"test -r {shlex.quote(module)} && echo ok",
            timeout_sec=15,
            log_output=False,
        )
        if code != 0 or "ok" not in (sortie or ""):
            return None, (
                f"module {modes.SCRIPT_DEMARRAGE} absent ou illisible sur le "
                "serveur. Clique sur « ↑ Upload fichiers » puis relance."
            )
        commande = (
            f"python3 {shlex.quote(module)} --json --timeout 4 "
            f"--fiche {shlex.quote(fiche_path)}"
        )
        code, sortie = self._exec_remote_capture(
            commande, timeout_sec=60, log_output=False
        )
        rapport = None
        for ligne in reversed((sortie or "").splitlines()):
            ligne = ligne.strip()
            if not ligne.startswith("{"):
                continue
            try:
                element = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(element, dict):
                rapport = element
                break
        if rapport is None or code not in (0, 1):
            return None, (sortie or f"lecture impossible (code {code})").strip()[:200]
        return rapport, ""

    def _health_timer(self, action, prefixe):
        """Lit un timer sans `_ensure_remote_helper_ready` (aucun upload)."""
        code, sortie = self._exec_remote_capture(
            self._helper_command(action), timeout_sec=45, log_output=False
        )
        etat = self._parse_timer_status(sortie, prefixe)
        if code != 0 and not etat.get("installed"):
            return {
                "error": (sortie or f"lecture impossible (code {code})").strip()[:300]
            }
        return etat

    def _health_notify(self):
        code, sortie = self._exec_remote_capture(
            self._helper_command("notify-status"), timeout_sec=45, log_output=False
        )
        etat = self._parse_notify_status(sortie)
        if etat is None:
            return {
                "error": "Helper trop ancien pour lire les notifications "
                "(relance Upload fichiers puis Mettre a jour)."
            }
        if code != 0:
            return {"error": f"Lecture des notifications impossible (code {code})."}
        return etat

    def _health_apps(self, env_text="", fiche=None):
        """Liste des sources FabHome, a l'adresse de la fiche si elle existe."""
        base = ""
        if isinstance(fiche, dict):
            entree = (fiche.get("apps") or {}).get("fabhome") or {}
            base = str(entree.get("local_url") or "").rstrip("/")
            if not base and entree.get("port"):
                base = f"http://{modes.LOOPBACK}:{int(entree['port'])}"
        if not base:
            cle_port = f"{modes.APPS_ENV_PREFIXES['fabhome']}_PORT"
            port = modes.PORTS_PAR_APP["fabhome"][1]
            configure = parse_env(env_text).get(cle_port, "").strip()
            if configure.isdigit():
                port = int(configure)
            base = f"http://{modes.LOOPBACK}:{port}"
        code, sortie = self._exec_remote_capture(
            f"curl -fsS --max-time 6 {base}{modes.CHEMIN_SOURCES_APPS}",
            timeout_sec=15,
            log_output=False,
        )
        if code != 0:
            return None, (
                sortie or f"{modes.APP_LABELS['fabhome']} n'a pas repondu"
            ).strip()[:300]
        try:
            donnees = json.loads(sortie)
        except (TypeError, ValueError):
            return None, (
                f"Reponse {modes.APP_LABELS['fabhome']} illisible (JSON attendu)."
            )
        if not isinstance(donnees, list):
            return None, f"Reponse {modes.APP_LABELS['fabhome']} inattendue."
        return [element for element in donnees if isinstance(element, dict)], ""

    def _health_pretgo_logs(self, conteneurs, fiche=None):
        conteneur = self._health_find(conteneurs, "pretgo", fiche)
        if not conteneur or str(conteneur.get("state", "")).lower() != "running":
            return ""
        # Fenetre limitee : un ancien refus ne doit pas bloquer le journal
        # des mois plus tard, et les motifs ci-dessous restent specifiques a
        # Pronote (jamais un 403 generique d'une autre source).
        code, sortie = self._exec_remote_capture(
            self._docker_distant(
                f"docker logs --since 24h --tail 300 {shlex.quote(str(conteneur['name']))}"
            ),
            timeout_sec=30,
            log_output=False,
        )
        return sortie if code == 0 else ""

    def _health_icons(self, conteneurs, fiche=None):
        conteneur = self._health_find(conteneurs, "fabhome", fiche)
        if not conteneur or str(conteneur.get("state", "")).lower() != "running":
            return None, ""
        code, sortie = self._exec_remote_capture(
            self._docker_distant(
                f"docker exec {shlex.quote(str(conteneur['name']))} "
                "sh -c 'ls -1 /app/static/icons 2>/dev/null | wc -l'"
            ),
            timeout_sec=20,
            log_output=False,
        )
        if code != 0:
            return None, (sortie or "lecture impossible").strip()[:200]
        try:
            return int(sortie.strip().split()[-1]), ""
        except (AttributeError, IndexError, ValueError):
            return None, "Reponse illisible."

    # ─── Mode simple : verification et reparations sures ───

    @staticmethod
    def _repair_app_ports(env, fiche=None):
        ports = {}
        for app_id in REPAIR_APP_IDS:
            if isinstance(fiche, dict):
                entree = (fiche.get("apps") or {}).get(app_id) or {}
                if entree.get("port"):
                    ports[app_id] = int(entree["port"])
                    continue
            cle = f"{app_id.upper()}_PORT"
            valeur = str(env.get(cle) or "").strip()
            ports[app_id] = (
                int(valeur) if valeur.isdigit() else REPAIR_DEFAULT_PORTS[app_id]
            )
        return ports

    @staticmethod
    def _repair_hosts(env, fiche=None):
        """Adresses du moteur a essayer : fiche d'etat, fichier, puis candidats."""
        hosts = []
        if isinstance(fiche, dict):
            moteur = str(fiche.get("docker_host") or "").strip()
            if moteur:
                hosts.append(moteur)
        courant = str((env or {}).get("DOCKER_HOST") or "").strip()
        if courant and courant not in hosts:
            hosts.append(courant)
        for hote in modes.SOCKETS_DOCKER:
            if hote not in hosts:
                hosts.append(hote)
        return hosts

    @staticmethod
    def _repair_containers_fiche(fiche):
        """Noms de conteneurs attendus par la fiche d'etat (minuscules)."""
        if not isinstance(fiche, dict):
            return set()
        return {
            str((entree or {}).get("container") or "").strip().lower()
            for entree in (fiche.get("apps") or {}).values()
            if str((entree or {}).get("container") or "").strip()
        }

    def _repair_docker_candidates(self, env, fiche=None):
        """Quels moteurs repondent, et lequel voit les conteneurs de la suite."""
        env = env or {}
        hosts = self._repair_hosts(env, fiche)
        noms_fiche = self._repair_containers_fiche(fiche)
        liste = " ".join(shlex.quote(hote) for hote in hosts)
        script = (
            "if ! command -v docker >/dev/null 2>&1; then echo 'DOCKER|0'; exit 0; fi; "
            "echo 'DOCKER|1'; "
            f"for h in {liste}; do "
            'p="${h#unix://}"; '
            'if [ -S "$p" ]; then '
            'if docker -H "$h" info >/dev/null 2>&1; then '
            'n=$(docker -H "$h" ps -a --format "{{.Names}}" 2>/dev/null | tr "\\n" ","); '
            'echo "CAND|$h|1|1|$n"; '
            'else echo "CAND|$h|1|0|"; fi; '
            'else echo "CAND|$h|0|0|"; fi; '
            "done"
        )
        code, sortie = self._exec_remote_capture(
            script, timeout_sec=30, log_output=False
        )
        candidats = []
        installed = None
        for ligne in sortie.splitlines():
            morceaux = ligne.strip().split("|", 4)
            if len(morceaux) == 2 and morceaux[0] == "DOCKER":
                installed = morceaux[1] == "1"
                continue
            if len(morceaux) != 5 or morceaux[0] != "CAND":
                continue
            noms = [nom for nom in morceaux[4].split(",") if nom]
            suite = sum(
                1
                for nom in noms
                if nom.lower() in noms_fiche
                or any(
                    container_pattern(app_id).search(nom.lower())
                    for app_id in REPAIR_APP_IDS
                )
            )
            candidats.append(
                {
                    "host": morceaux[1],
                    "exists": morceaux[2] == "1",
                    "reachable": morceaux[3] == "1",
                    "suite_count": suite,
                    "names": noms,
                }
            )
        courant = ""
        if isinstance(fiche, dict):
            courant = str(fiche.get("docker_host") or "").strip()
        if not courant:
            courant = str(env.get("DOCKER_HOST") or "").strip()
        if not courant:
            snap = next(
                (
                    c
                    for c in candidats
                    if c["host"] == modes.SOCKETS_DOCKER[0]
                    and c["exists"]
                ),
                None,
            )
            courant = (
                snap["host"] if snap else modes.SOCKET_DOCKER_DEFAUT
            )
        if not any(c["host"] == courant for c in candidats):
            candidats.append(
                {
                    "host": courant,
                    "exists": False,
                    "reachable": False,
                    "suite_count": 0,
                    "names": [],
                }
            )
        return {
            "current": courant,
            "candidates": candidats,
            "installed": installed,
            "error": "" if code == 0 else (sortie or "lecture impossible").strip()[:200],
        }

    def _repair_app_du_conteneur(self, nom, fiche=None):
        """Identifiant d'application d'un conteneur : fiche d'etat, puis motif."""
        bas = str(nom or "").strip().lower()
        if isinstance(fiche, dict):
            for app_id, entree in (fiche.get("apps") or {}).items():
                if str((entree or {}).get("container") or "").strip().lower() == bas:
                    return app_id if app_id in REPAIR_APP_IDS else ""
        return next(
            (
                app
                for app in REPAIR_APP_IDS
                if container_pattern(app).search(bas)
            ),
            "",
        )

    def _repair_container_details(self, conteneurs, fiche=None):
        """Etat, sante, politique de redemarrage et ports des conteneurs de la suite."""
        noms_fiche = self._repair_containers_fiche(fiche)
        noms = []
        for conteneur in conteneurs:
            nom = str(conteneur.get("name") or "")
            if nom and (
                nom.lower() in noms_fiche
                or any(
                    container_pattern(app_id).search(nom.lower())
                    for app_id in REPAIR_APP_IDS
                )
            ):
                noms.append(nom)
        if not noms:
            return [], []
        moteur = ""
        if isinstance(fiche, dict):
            moteur = str(fiche.get("docker_host") or "").strip()
        commande = self._docker_distant(
            "docker inspect --format '{{json .}}' "
            + " ".join(shlex.quote(nom) for nom in noms),
            moteur=moteur,
        )
        code, sortie = self._exec_remote_capture(
            commande, timeout_sec=45, log_output=False
        )
        if code != 0:
            return [], []
        details = []
        par_port = {}
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if not ligne.startswith("{"):
                continue
            try:
                donnees = json.loads(ligne)
            except (TypeError, ValueError):
                continue
            if not isinstance(donnees, dict):
                continue
            nom = str(donnees.get("Name") or "").lstrip("/")
            if not nom:
                continue
            app_id = self._repair_app_du_conteneur(nom, fiche)
            etat = donnees.get("State") or {}
            sante = (etat.get("Health") or {}).get("Status") or ""
            politique = (donnees.get("HostConfig") or {}).get("RestartPolicy") or {}
            labels = (donnees.get("Config") or {}).get("Labels") or {}
            ports = []
            for liaisons in (
                (donnees.get("HostConfig") or {}).get("PortBindings") or {}
            ).values():
                for liaison in liaisons or []:
                    port = str(liaison.get("HostPort") or "").strip()
                    if port:
                        ports.append(port)
            details.append(
                {
                    "name": nom,
                    "app": app_id,
                    "image": str((donnees.get("Config") or {}).get("Image") or ""),
                    "state": str(etat.get("Status") or ""),
                    "status": str(etat.get("Status") or ""),
                    "health": str(sante),
                    "restart_policy": str(politique.get("Name") or ""),
                    "project": str(
                        labels.get("com.docker.compose.project") or ""
                    ),
                    "working_dir": str(
                        labels.get("com.docker.compose.project.working_dir")
                        or ""
                    ),
                    "ports": ports,
                }
            )
            for port in ports:
                par_port.setdefault(port, []).append(
                    {
                        "name": nom,
                        "project": str(
                            labels.get("com.docker.compose.project") or ""
                        ),
                        "state": str(etat.get("Status") or ""),
                    }
                )
        ports = [
            {"port": port, "containers": conteneurs}
            for port, conteneurs in sorted(par_port.items())
        ]
        return details, ports

    def _repair_all_container_ports(self, fiche=None):
        """Ports publies par tous les conteneurs, meme hors de la suite."""
        moteur = ""
        if isinstance(fiche, dict):
            moteur = str(fiche.get("docker_host") or "").strip()
        code, sortie = self._exec_remote_capture(
            self._docker_distant(
                "docker ps -a --format '{{json .}}'", moteur=moteur
            ),
            timeout_sec=30,
            log_output=False,
        )
        if code != 0:
            return []
        ports = []
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if not ligne.startswith("{"):
                continue
            try:
                donnees = json.loads(ligne)
            except (TypeError, ValueError):
                continue
            if not isinstance(donnees, dict):
                continue
            nom = str(donnees.get("Names") or "")
            if not nom:
                continue
            labels = {}
            for morceau in str(donnees.get("Labels") or "").split(","):
                if "=" in morceau:
                    cle, valeur = morceau.split("=", 1)
                    labels[cle] = valeur
            projet = str(labels.get("com.docker.compose.project") or "")
            etat = str(donnees.get("State") or "")
            for port in re.findall(
                r"(?:^|,)\s*(?:[0-9.]+|\[::\]|:::)?:?(\d+)->",
                str(donnees.get("Ports") or ""),
            ):
                ports.append(
                    {
                        "port": port,
                        "name": nom,
                        "image": str(donnees.get("Image") or ""),
                        "project": projet,
                        "working_dir": str(
                            labels.get(
                                "com.docker.compose.project.working_dir"
                            )
                            or ""
                        ),
                        "state": etat,
                    }
                )
        return ports

    def _repair_listening_ports(self):
        """Ports en ecoute sur l'hote, avec le programme quand il est lisible."""
        script = (
            "if command -v ss >/dev/null 2>&1; then "
            "sudo -n ss -ltnp 2>/dev/null || ss -ltnp 2>/dev/null || ss -ltn 2>/dev/null; "
            "elif command -v netstat >/dev/null 2>&1; then "
            "sudo -n netstat -ltnp 2>/dev/null || netstat -ltnp 2>/dev/null || netstat -ltn 2>/dev/null; "
            "fi"
        )
        code, sortie = self._exec_remote_capture(
            script, timeout_sec=30, log_output=False
        )
        if code != 0:
            return []
        ports = []
        for ligne in sortie.splitlines():
            if "LISTEN" not in ligne:
                continue
            morceaux = ligne.split()
            if len(morceaux) < 4:
                continue
            local = morceaux[3]
            port = local.rsplit(":", 1)[-1]
            if not port.isdigit():
                continue
            process = ""
            pid = ""
            marqueur = 'users:(("'
            debut = ligne.find(marqueur)
            if debut >= 0:
                process = ligne[debut + len(marqueur):].split('"', 1)[0]
            trouve = re.search(r"pid=(\d+)", ligne)
            if trouve:
                pid = trouve.group(1)
            if not process and len(morceaux) >= 7 and "/" in morceaux[-1]:
                pid, process = morceaux[-1].split("/", 1)
            ports.append(
                {"port": port, "process": process, "pid": pid}
            )
        return ports

    def _repair_current_project(self, details, env=None, fiche=None):
        """Projet de la suite active, jamais celui d'une ancienne installation."""
        explicite = str((env or {}).get("COMPOSE_PROJECT_NAME") or "").strip()
        if not explicite and isinstance(fiche, dict):
            explicite = str(fiche.get("project") or "").strip()
        if explicite:
            return explicite
        ports = self._repair_app_ports(env or {}, fiche)
        scores = {}
        for conteneur in details:
            projet = str(conteneur.get("project") or "")
            if not conteneur.get("app") or not projet:
                continue
            score = 1
            if str(ports.get(conteneur.get("app"))) in (
                conteneur.get("ports") or []
            ):
                # Le projet qui publie les ports du fichier d'environnement
                # est la suite active, meme s'il n'a qu'une application.
                score += 10
            scores[projet] = scores.get(projet, 0) + score
        if not scores:
            return ""
        return max(scores, key=scores.get)

    def _repair_current_container_names(self, details, env=None, fiche=None):
        noms_fiche = self._repair_containers_fiche(fiche)
        if noms_fiche:
            trouves = {
                str(c.get("name") or "")
                for c in details
                if str(c.get("name") or "").lower() in noms_fiche
            }
            if trouves:
                return trouves
        projet = self._repair_current_project(details, env, fiche)
        if projet:
            return {
                str(c.get("name") or "")
                for c in details
                if str(c.get("project") or "") == projet
            }
        attendus = {f"{modes.PROJET_STABLE}-{app}-1" for app in REPAIR_APP_IDS}
        attendus.update(REPAIR_APP_IDS)
        attendus.update(
            f"{app}{modes.CONTAINER_BETA_SUFFIX}" for app in REPAIR_APP_IDS
        )
        return {
            str(c.get("name") or "")
            for c in details
            if str(c.get("name") or "").lower() in {
                nom.lower() for nom in attendus
            }
        }

    @staticmethod
    def _repair_choisir_port_libre(port, used):
        """Premier port libre, jamais un port deja vu ou deja configure."""
        try:
            depart = int(port)
        except (TypeError, ValueError):
            depart = 3000
        for base in (depart + 1000, 20000):
            for candidat in range(max(base, 1024), 65536):
                if candidat not in used:
                    return candidat
        return 0

    @classmethod
    def _repair_est_suite(cls, occupant, fiche=None):
        """Vrai si l'occupant est une application FabLab Suite.

        Un conteneur de la suite reste la suite meme quand il vit dans un
        autre dossier : ses noms viennent de la fiche d'etat quand elle est
        lue, sinon du registre des modes. L'image, le projet Compose et le
        dossier sont compares aux marques derivees du registre.
        """
        nom = str(occupant.get("name") or "").lower()
        if isinstance(fiche, dict):
            attendus = cls._repair_containers_fiche(fiche)
            if nom in attendus:
                return True
        if any(container_pattern(app).search(nom) for app in REPAIR_APP_IDS):
            return True
        image = str(occupant.get("image") or "").lower()
        projet = str(occupant.get("project") or "").strip().lower()
        dossier = cls._repair_chemin_normalise(occupant.get("working_dir"))
        base = os.path.basename(dossier).lower() if dossier else ""
        marques = modes.MARQUES_SUITE
        if any(marque in image for marque in marques):
            return True
        if any(marque in projet for marque in marques):
            return True
        return any(base.startswith(marque) for marque in marques)

    @classmethod
    def _repair_installation_kind(
        cls, occupant, projet_courant, dossier_courant, projet_dossier
    ):
        """« same », « other » ou « unknown » pour un conteneur qui tient un port.

        « other » demande une preuve : un projet connu qui differe, ou un dossier
        connu qui differe. Sans preuve, on ne parle jamais d'ancienne installation.
        """
        projet = str(occupant.get("project") or "").strip()
        dossier = cls._repair_chemin_normalise(occupant.get("working_dir"))
        if dossier and dossier_courant:
            base = dossier_courant.rstrip("/\\")
            if (
                dossier == dossier_courant
                or dossier.startswith(base + "/")
                or dossier.startswith(base + "\\")
            ):
                return "same"
        if (
            (projet and projet_courant and projet == projet_courant)
            or (projet and projet_dossier and projet == projet_dossier)
        ):
            return "same"
        if (projet and projet_courant and projet != projet_courant) or (
            dossier and dossier_courant and dossier != dossier_courant
        ):
            return "other"
        return "unknown"

    @staticmethod
    def _repair_chemin_normalise(chemin):
        """Chemin comparable : sans slash final, vide si inconnu.

        Les chemins du serveur sont POSIX meme quand le GUI tourne sous
        Windows : ne jamais les transformer en chemins avec antislashs.
        """
        texte = str(chemin or "").strip()
        if not texte:
            return ""
        if texte.startswith("/"):
            return posixpath.normpath(texte).rstrip("/")
        return os.path.normpath(texte).rstrip("/")

    def _repair_port_conflicts(
        self, env, details, all_ports, listeners, remote_dir="", fiche=None
    ):
        """Un conflit par port configure, avec son origine et un port libre."""
        ports = self._repair_app_ports(env, fiche)
        projet_courant = self._repair_current_project(details, env, fiche)
        noms_courants = self._repair_current_container_names(details, env, fiche)
        noms_fiche = self._repair_containers_fiche(fiche)
        dossier_courant = self._repair_chemin_normalise(remote_dir)
        projet_dossier = os.path.basename(dossier_courant) if dossier_courant else ""

        def installation(occupant):
            """Meme dossier, meme projet, autre projet, ou identite inconnue."""
            return self._repair_installation_kind(
                occupant, projet_courant, dossier_courant, projet_dossier
            )

        domaine = str(env.get(modes.ENV_DOMAINE) or "").strip()
        ports_routeur = {
            str(env.get(modes.ENV_TLS_HTTP_PORT) or modes.PORT_HTTP_DEFAUT),
            str(env.get(modes.ENV_TLS_HTTPS_PORT) or modes.PORT_HTTPS_DEFAUT),
        }
        ports_routeur.update(
            str(
                env.get(
                    f"{modes.TLS_PORT_ENV_PREFIX}{app['env_prefix']}"
                )
                or app["tls_port"]
            )
            for app in modes.APPS
        )
        used = set(ports.values())
        for port_routeur in ports_routeur:
            if port_routeur.isdigit():
                used.add(int(port_routeur))
        for entree in all_ports:
            try:
                used.add(int(entree.get("port")))
            except (TypeError, ValueError):
                pass
        for entree in listeners:
            try:
                used.add(int(entree.get("port")))
            except (TypeError, ValueError):
                pass
        ports_actifs = [
            p
            for p in all_ports
            if str(p.get("state") or "").lower() in ("running", "")
        ]
        conflits = []
        for app_id, port in ports.items():
            port_s = str(port)
            # L'application elle-meme tourne sur ce port : rien a signaler,
            # meme si seul le proxy Docker apparait a l'ecoute.
            if any(
                str(c.get("app") or "") == app_id
                and str(c.get("state") or "").lower() == "running"
                and port_s in {str(p) for p in (c.get("ports") or [])}
                and (
                    str(c.get("name") or "") in noms_courants
                    or installation(c) == "same"
                )
                for c in details
            ):
                continue
            hits = [
                p
                for p in ports_actifs
                if str(p.get("port")) == port_s
                and str(p.get("name") or "") not in noms_courants
            ]
            if not hits:
                if any(
                    str(p.get("port")) == port_s
                    and str(p.get("name") or "") in noms_courants
                    for p in ports_actifs
                ):
                    continue
                proc_hits = [
                    l for l in listeners if str(l.get("port")) == port_s
                ]
                if not proc_hits:
                    continue
                process = next(
                    (
                        str(l.get("process") or "")
                        for l in proc_hits
                        if l.get("process")
                    ),
                    "",
                )
                pid = next(
                    (str(l.get("pid") or "") for l in proc_hits if l.get("pid")),
                    "",
                )
                moteur = process.lower() in (
                    "docker-proxy",
                    "containerd-shim",
                    "dockerd",
                )
                kind = "other" if process and not moteur else "unknown"
                details_port = []
                if process:
                    details_port.append(
                        f"Programme : {process}"
                        + (f" (pid {pid})" if pid else "")
                        + "."
                    )
                else:
                    details_port.append(
                        f"Le programme qui tient le port {port_s} n'a pas pu être identifié."
                    )
                if domaine and port_s in ports_routeur:
                    details_port.append(
                        "Ce port est publié par le routeur du domaine : change-le aussi dans le routeur."
                    )
                libre = (
                    self._repair_choisir_port_libre(port, used)
                    if kind == "other"
                    else 0
                )
                if libre:
                    used.add(libre)
                conflits.append(
                    {
                        "app": app_id,
                        "port": port_s,
                        "kind": kind,
                        "name": process,
                        "pid": pid,
                        "project": projet_courant,
                        "container": "",
                        "working_dir": "",
                        "free_port": libre,
                        "details": details_port,
                    }
                )
                continue
            anciens = [
                p
                for p in hits
                if str(p.get("name") or "").lower() in noms_fiche
                or any(
                    container_pattern(app).search(
                        str(p.get("name") or "").lower()
                    )
                    for app in REPAIR_APP_IDS
                )
            ]
            hit = anciens[0] if anciens else hits[0]
            nom = str(hit.get("name") or "")
            projet = str(hit.get("project") or "")
            dossier = self._repair_chemin_normalise(hit.get("working_dir"))
            if anciens or self._repair_est_suite(hit, fiche):
                # C'est FabLab Suite elle-meme, meme si le dossier differe du
                # dossier inspecte (stable contre beta, par exemple). Une
                # suite qui tourne n'est jamais arretee : on propose la mise a
                # jour, et on dit ou elle est installee.
                identite = f"Conteneur : {nom}"
                if projet:
                    identite += f" (projet {projet})"
                if dossier:
                    identite += f", dossier {dossier}"
                details_suite = [identite + "."]
                if dossier:
                    details_suite.append(
                        f"Dossier de l'installation : {dossier}."
                    )
                conflits.append(
                    {
                        "app": app_id,
                        "port": port_s,
                        "kind": "running-suite",
                        "name": nom,
                        "project": projet,
                        "container": nom,
                        "working_dir": dossier,
                        "free_port": 0,
                        "same_installation": installation(hit) == "same",
                        "details": details_suite,
                    }
                )
                continue
            libre = self._repair_choisir_port_libre(port, used)
            if libre:
                used.add(libre)
            details_port = [
                f"Conteneur : {nom}"
                + (f" (projet {projet})" if projet else "")
                + "."
            ]
            if domaine and port_s in ports_routeur:
                details_port.append(
                    "Ce port est publié par le routeur du domaine : change-le aussi dans le routeur."
                )
            conflits.append(
                {
                    "app": app_id,
                    "port": port_s,
                    "kind": "other",
                    "name": nom,
                    "project": projet_courant,
                    "container": nom,
                    "free_port": libre,
                    "details": details_port,
                }
            )
        return conflits

    def _repair_app_health(self, env, conteneurs, fiche=None):
        """Reponse HTTP locale de chaque application qui tourne.

        Un 2xx, une redirection (3xx) ou un 401 prouve que l'application
        repond : FabInventory est admin-only et son API de sante renvoie 401
        sans session, sans que l'application soit en panne.
        """
        ports = self._repair_app_ports(env, fiche)
        paires = []
        for app_id in REPAIR_APP_IDS:
            conteneur = next(
                (c for c in conteneurs if c.get("app") == app_id), None
            )
            if conteneur and str(conteneur.get("state")).lower() == "running":
                entree = (
                    (fiche.get("apps") or {}).get(app_id) or {}
                    if isinstance(fiche, dict)
                    else {}
                )
                if entree.get("health_url"):
                    paires.append(f"{app_id}|{entree['health_url']}")
                else:
                    chemin = modes.SONDES_PUBLIQUES.get(app_id, "")
                    paires.append(f"{app_id}:{ports[app_id]}:{chemin}")
        if not paires:
            return []
        liste = " ".join(shlex.quote(paire) for paire in paires)
        if isinstance(fiche, dict) and all("|" in paire for paire in paires):
            script = (
                f"for entree in {liste}; do "
                'id="${entree%%|*}"; url="${entree#*|}"; ok=0; '
                'code=$(curl -sS -o /dev/null -w \'%{http_code}\' '
                '--max-time 4 "$url" 2>/dev/null || true); '
                'case "$code" in 2??|3??|401) ok=1;; esac; '
                'echo "APP|$id|$ok"; '
                "done"
            )
        else:
            script = (
                f"for entree in {liste}; do "
                'id="${entree%%:*}"; reste="${entree#*:}"; '
                'port="${reste%%:*}"; chemin="${reste#*:}"; ok=0; '
                'url="http://'
                + modes.LOOPBACK
                + ':$port${chemin:-'
                + modes.CHEMIN_SANTE_SUITE
                + '}"; '
                'code=$(curl -sS -o /dev/null -w \'%{http_code}\' '
                '--max-time 4 "$url" 2>/dev/null || true); '
                'case "$code" in 2??|3??|401) ok=1;; esac; '
                'if [ "$ok" = 0 ] && [ -z "$chemin" ]; then '
                'url="http://'
                + modes.LOOPBACK
                + ':$port'
                + modes.CHEMIN_SANTE_APP
                + '"; '
                'code=$(curl -sS -o /dev/null -w \'%{http_code}\' '
                '--max-time 4 "$url" 2>/dev/null || true); '
                'case "$code" in 2??|3??|401) ok=1;; esac; fi; '
                'echo "APP|$id|$ok"; '
                "done"
            )
        code, sortie = self._exec_remote_capture(
            script, timeout_sec=45, log_output=False
        )
        if code != 0:
            return []
        resultat = []
        for ligne in sortie.splitlines():
            morceaux = ligne.strip().split("|")
            if len(morceaux) != 3 or morceaux[0] != "APP":
                continue
            resultat.append(
                {
                    "id": morceaux[1],
                    "ok": morceaux[2] == "1",
                    "port": ports.get(morceaux[1], 0),
                }
            )
        return resultat

    def _repair_uptime_days(self):
        try:
            code, sortie = self._exec_remote_capture(
                "cat /proc/uptime", timeout_sec=10, log_output=False
            )
            if code != 0:
                return None
            return float(sortie.split()[0]) / 86400
        except (AttributeError, IndexError, TypeError, ValueError):
            return None

    def _repair_server_ip(self):
        """Adresse IPv4 du serveur, pour comparer avec le domaine."""
        code, sortie = self._exec_remote_capture(
            "hostname -I 2>/dev/null || true", timeout_sec=10, log_output=False
        )
        if code == 0:
            for morceau in sortie.split():
                if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", morceau) and not morceau.startswith(
                    "127."
                ):
                    return morceau
        code, sortie = self._exec_remote_capture(
            "ip -4 route get 1.1.1.1 2>/dev/null | awk '{print $7; exit}'",
            timeout_sec=10,
            log_output=False,
        )
        if code == 0:
            for morceau in sortie.split():
                if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", morceau):
                    return morceau
        return ""

    @staticmethod
    def _repair_npm_port(env=None):
        """Port d'administration du routeur NPM : env, sinon registre."""
        brut = str((env or {}).get(modes.ENV_NPM_ADMIN_PORT) or "").strip()
        if brut.isdigit() and 0 < int(brut) < 65536:
            return int(brut)
        return int(modes.PORT_ADMIN_NPM)

    def _repair_router_container(self, fiche=None):
        """Nom du conteneur du routeur du domaine, s'il existe."""
        moteur = ""
        if isinstance(fiche, dict):
            moteur = str(fiche.get("docker_host") or "").strip()
        code, sortie = self._exec_remote_capture(
            self._docker_distant(
                "docker ps -a --format '{{.Names}}'", moteur=moteur
            ),
            timeout_sec=20,
            log_output=False,
        )
        if code != 0:
            return ""
        motif = re.compile(
            r"nginx[-_]?proxy[-_]?manager|proxy[-_]?manager|(^|[-_])npm($|[-_])"
        )
        for nom in sortie.splitlines():
            nom = nom.strip()
            if nom and motif.search(nom.lower()):
                return nom
        return ""

    def _repair_public_ip(self):
        """Adresse publique du serveur, vue depuis le serveur lui-meme.

        Aucun service payant : deux URL publiques, puis une chaine vide si le
        serveur n'a pas Internet. Une adresse vide ne doit jamais declencher
        d'alerte a elle seule. Deux lectures rapprochees (scan et ouverture de
        l'onglet) partagent la meme reponse : la page n'attend pas deux fois.
        """
        maintenant = time.monotonic()
        cache = getattr(self, "_public_ip_cache", None)
        if (
            cache
            and maintenant - cache[0] < modes.CACHE_ADRESSE_PUBLIQUE_SECONDES
        ):
            return cache[1]
        commande = (
            "curl -s --max-time 5 https://api.ipify.org 2>/dev/null || "
            "curl -s --max-time 5 https://ifconfig.me/ip 2>/dev/null || true"
        )
        code, sortie = self._exec_remote_capture(
            commande, timeout_sec=15, log_output=False
        )
        if code != 0:
            self._public_ip_cache = (maintenant, "")
            return ""
        for ligne in sortie.splitlines():
            morceau = ligne.strip()
            if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", morceau):
                continue
            try:
                adresse = ipaddress.ip_address(morceau)
            except ValueError:
                continue
            # Une page d'erreur, un portail captif ou une adresse privée ne
            # doivent jamais servir de preuve : mieux vaut ne rien affirmer.
            if adresse.is_private or adresse.is_loopback or adresse.is_reserved:
                continue
            self._public_ip_cache = (maintenant, morceau)
            return morceau
        self._public_ip_cache = (maintenant, "")
        return ""

    def _repair_dns(self, noms):
        """Adresses A de chaque nom, lues depuis le serveur."""
        noms = [str(nom) for nom in noms if str(nom or "").strip()]
        if not noms:
            return {}
        liste = " ".join(shlex.quote(nom) for nom in noms)
        script = (
            f"for nom in {liste}; do echo \"== $nom\"; "
            "if command -v getent >/dev/null 2>&1; then "
            "getent ahostsv4 \"$nom\" 2>/dev/null | awk '{print $1}' | sort -u; "
            "elif command -v dig >/dev/null 2>&1; then "
            "dig +short A \"$nom\" 2>/dev/null; fi; done"
        )
        code, sortie = self._exec_remote_capture(
            script, timeout_sec=20, log_output=False
        )
        resultat = {nom: [] for nom in noms}
        if code != 0:
            return resultat
        courant = ""
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if ligne.startswith("== "):
                courant = ligne[3:].strip()
                continue
            if courant and re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", ligne):
                resultat.setdefault(courant, []).append(ligne)
        return resultat

    def _repair_domain(self, env, fiche=None):
        """Domaine, resolution, routeur NPM et suite derriere le routeur."""
        domaine = str(env.get(modes.ENV_DOMAINE) or "").strip()
        if not domaine:
            return {"configured": False}
        serveur = self._repair_server_ip()
        sous_domaine = modes.sous_domaine_public("fabhome", domaine)
        adresses = self._repair_dns([domaine, sous_domaine])
        resolved = adresses.get(domaine) or []
        sous_resolu = adresses.get(sous_domaine) or []
        public = self._repair_public_ip()
        resolves_local = bool(serveur and serveur in resolved)
        resolves_public = bool(public and public in resolved)
        sous_rejoint = bool(public and sous_resolu and public in sous_resolu)
        router_container = (
            self._repair_router_container(fiche)
            if fiche is not None
            else self._repair_router_container()
        )
        router_port = self._repair_npm_port(env)
        code_http, http = self._exec_remote_capture(
            "curl -sS -o /dev/null -w '%{http_code}' --max-time 5 "
            f"http://{modes.LOOPBACK}:{router_port}/ 2>/dev/null || true",
            timeout_sec=10,
            log_output=False,
        )
        http_code = http.strip()
        router_running = code_http == 0 and http_code not in ("", "000")
        port = (
            self._repair_app_ports(env, fiche)["fabhome"]
            if fiche is not None
            else self._repair_app_ports(env)["fabhome"]
        )
        entree = (
            ((fiche or {}).get("apps") or {}).get("fabhome") or {}
            if isinstance(fiche, dict)
            else {}
        )
        sonde_fiche = str(entree.get("health_url") or "").strip()
        if sonde_fiche:
            commande_suite = f"curl -fsS --max-time 5 {shlex.quote(sonde_fiche)} >/dev/null 2>&1"
        else:
            commande_suite = (
                f"curl -fsS --max-time 5 http://{modes.LOOPBACK}:{port}"
                f"{modes.CHEMIN_SANTE_SUITE} >/dev/null 2>&1 || curl -fsS "
                f"--max-time 5 http://{modes.LOOPBACK}:{port}"
                f"{modes.CHEMIN_SANTE_APP} >/dev/null 2>&1"
            )
        code_suite, _ = self._exec_remote_capture(
            commande_suite,
            timeout_sec=15,
            log_output=False,
        )
        return {
            "configured": True,
            "domain": domaine,
            "server_ip": serveur,
            "resolved": resolved,
            "resolves_here": resolves_local,
            "public_ip": public,
            "public_ip_known": bool(public),
            "resolves_public": resolves_public,
            # Le domaine public doit pointer vers l'adresse publique :
            # derriere une box, l'adresse locale n'est jamais celle du A.
            # Sans adresse publique lisible, None dit « je ne conclus pas ».
            "reaches_server": resolves_public if public else None,
            "subdomain": sous_domaine,
            "subdomain_resolved": sous_resolu,
            "subdomain_reaches_server": sous_rejoint if public else None,
            "checked": [
                {"name": domaine, "addresses": resolved},
                {"name": sous_domaine, "addresses": sous_resolu},
            ],
            "router_running": router_running,
            "router_http": http_code,
            "router_container": router_container,
            "router_port": router_port,
            "suite_ok": code_suite == 0,
            "suite_port": port,
        }

    def _repair_certificate(self, env, domain):
        """Date d'expiration du certificat, sans lire la cle privee."""
        if str(env.get(modes.EXPOSITION_KEY) or "").strip().lower() == "https-local":
            try:
                code, sortie = self._run_helper_action_capture(
                    "https-local-status", timeout_sec=60
                )
            except Exception as exc:
                return {
                    "configured": True,
                    "local": True,
                    "error": f"Le certificat local n'a pas pu être lu : {str(exc)[:160]}",
                }
            etat = self._parse_https_local_status(sortie)
            if not etat.get("configured"):
                return {
                    "configured": True,
                    "local": True,
                    "error": etat.get("error")
                    or "Le certificat local est absent.",
                }
            jours = int(etat.get("days_left") or 0)
            return {
                "configured": True,
                "local": True,
                "days_left": jours,
                "expired": jours <= 0,
                "soon": 0 < jours <= 14,
                "end_date_label": etat.get("end_date", ""),
                "fingerprint": etat.get("fingerprint", ""),
                "names": etat.get("names") or [],
            }
        if not domain.get("configured"):
            return {"configured": False}
        if not domain.get("resolves_here") or not domain.get("router_running"):
            return {"configured": True, "skipped": True}
        nom = str(domain.get("domain") or "")
        commande = (
            "timeout 10 sh -c "
            f"'echo | openssl s_client -servername {shlex.quote(nom)} "
            f"-connect {shlex.quote(nom)}:{modes.PORT_HTTPS_DEFAUT} 2>/dev/null' | "
            "openssl x509 -noout -enddate 2>/dev/null"
        )
        code, sortie = self._exec_remote_capture(
            commande, timeout_sec=20, log_output=False
        )
        if code != 0 or "notAfter=" not in sortie:
            return {"configured": True, "error": "Le certificat n'a pas pu être lu."}
        valeur = sortie.split("notAfter=", 1)[1].strip().splitlines()[0]
        try:
            expiration = datetime.strptime(
                valeur, "%b %d %H:%M:%S %Y %Z"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            return {
                "configured": True,
                "error": "La date du certificat n'a pas pu être lue.",
            }
        maintenant = datetime.now(timezone.utc)
        secondes = (expiration - maintenant).total_seconds()
        jours = max(1, int((secondes + 86399) // 86400)) if secondes > 0 else 0
        return {
            "configured": True,
            "days_left": jours,
            "expired": secondes <= 0,
            "soon": 0 < secondes <= 14 * 86400,
            "end_date_label": expiration.strftime("%d/%m/%Y"),
        }

    def _repair_time_offset(self):
        """Ecart de l'heure du serveur avec l'horloge de reference."""
        script = (
            "if command -v timedatectl >/dev/null 2>&1; then "
            "sync=$(timedatectl show -p NTPSynchronized --value 2>/dev/null || true); "
            "off=$(timedatectl timesync-status --property=OffsetUSec --value "
            "2>/dev/null || true); "
            'echo "TIME|$sync|$off"; fi; '
            "if command -v chronyc >/dev/null 2>&1; then "
            "chronyc tracking 2>/dev/null | awk '/System time/ {print \"CHRONY|\"$3}'; fi"
        )
        code, sortie = self._exec_remote_capture(
            script, timeout_sec=20, log_output=False
        )
        if code != 0:
            return {"synchronized": None, "offset_seconds": None}
        synchronise = None
        offset = None
        for ligne in sortie.splitlines():
            if ligne.startswith("TIME|"):
                morceaux = ligne.split("|", 2)
                if len(morceaux) == 3:
                    if morceaux[1] in ("yes", "no"):
                        synchronise = morceaux[1] == "yes"
                    if morceaux[2].strip():
                        try:
                            offset = int(morceaux[2].strip()) / 1_000_000
                        except ValueError:
                            pass
            elif ligne.startswith("CHRONY|"):
                try:
                    offset = float(ligne.split("|", 1)[1])
                except (IndexError, ValueError):
                    pass
        return {"synchronized": synchronise, "offset_seconds": offset}

    def _repair_pronote(self, conteneurs, env=None):
        """Dernier etat Pronote, sans jamais recopier les journaux bruts."""
        from fabsuite_health import pronote_enabled
        if not pronote_enabled(env):
            return {"unreachable": False}
        logs = self._health_pretgo_logs(conteneurs)
        if not logs:
            return {"unreachable": False}
        texte = logs.lower()
        motifs = (
            "pronote injoignable",
            "serveur pronote injoignable",
            "pronote_unavailable",
            "connexion pronote impossible",
            "pronote est injoignable",
            "pronote indisponible",
            "pronote inaccessible",
            "pronote timeout",
            "pronote: timeout",
            "pronote : connexion impossible",
            "pronote: connexion impossible",
        )
        if any(motif in texte for motif in motifs):
            return {"unreachable": True, "last_state": "injoignable"}
        return {"unreachable": False}

    @staticmethod
    def _backup_alert_signature(backup):
        """Identifie une panne precise, pas l'age qui change chaque jour."""
        if not backup or backup.get("error"):
            return ""
        failed = dict(backup.get("failed") or {})
        if failed or backup.get("broken_since"):
            return "failed:" + str(
                failed.get("date") or backup.get("broken_since") or ""
            )
        try:
            snapshots = int(backup.get("snapshots") or 0)
            invalid = int(backup.get("invalid") or 0)
            age = float(backup.get("age_days"))
            seuil = int(backup.get("max_age_days") or 7)
        except (TypeError, ValueError):
            return ""
        if snapshots <= 0 or invalid > 0 or age <= seuil:
            return ""
        return "stale:" + str(
            backup.get("last") or backup.get("last_name") or ""
        )

    def _mark_backup_alert_seen(self, observations):
        backup = dict((observations or {}).get("backup") or {})
        signature = str(backup.get("alert_signature") or "")
        if signature and not backup.get("acknowledged"):
            self.state["backup_alert_seen"] = signature
            self._save_config()

    def _repair_observations(self):
        """Toutes les lectures du moteur, sans aucune action."""
        remote_dir = self._resolve_remote_dir()
        env_path = self._health_env_path(remote_dir)
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(env_path)}", timeout_sec=15, log_output=False
        )
        env = parse_env(sortie if code == 0 else "")
        fiche, fiche_note = self._health_fiche(
            remote_dir, env_path, sortie if code == 0 else ""
        )
        docker = self._repair_docker_candidates(env, fiche)
        docker["install_command"] = self._repair_install_command
        conteneurs, _ = self._health_containers(fiche)
        details, _ = self._repair_container_details(conteneurs, fiche)
        all_ports = self._repair_all_container_ports(fiche)
        listeners = self._repair_listening_ports()
        port_conflicts = self._repair_port_conflicts(
            env, details, all_ports, listeners, remote_dir=remote_dir, fiche=fiche
        )
        apps = self._repair_app_health(env, details, fiche)
        domain = self._repair_domain(env, fiche)
        exposition, _ = deduce_exposition(env)
        certificate = self._repair_certificate(env, domain)
        temps = self._repair_time_offset()
        pronote = self._repair_pronote(conteneurs, env)
        try:
            disk = self._maintenance_disk(remote_dir)
        except Exception as exc:  # une lecture ponctuelle, pas une coupure
            disk = {"error": str(exc)[:200]}
        try:
            backup = self._repair_backup(remote_dir, env)
        except Exception as exc:  # une lecture ponctuelle, pas une coupure
            backup = {"error": str(exc)[:200]}
        signature = self._backup_alert_signature(backup)
        backup["alert_signature"] = signature
        backup["acknowledged"] = bool(
            signature and signature == self.state.get("backup_alert_seen")
        )
        return {
            "env": env,
            "fiche": fiche,
            "fiche_note": fiche_note,
            "docker": docker,
            "containers": details,
            "apps": apps,
            "disk": disk,
            "backup": backup,
            "port_conflicts": port_conflicts,
            "domain": domain,
            "exposition": exposition,
            "certificate": certificate,
            "time": temps,
            "pronote": pronote,
            "uptime_days": self._repair_uptime_days(),
        }

    def _repair_start_docker(self, observations):
        """Relance le moteur, avec le mot de passe administrateur s'il est connu."""
        mdp, source = self._mot_de_passe_sudo()
        script = (
            "read -r SUDO_PASS || true; "
            "sudo_etat=0; sudo_fourni=" + ("1" if mdp else "0") + "; "
            "sudo_compte=" + ("1" if source == "compte" else "0") + "; "
            'run() { '
            'if [ "$sudo_etat" = "2" ]; then return 1; fi; '
            'if [ -n "$SUDO_PASS" ]; then '
            'if [ "$sudo_etat" = "0" ]; then '
            'if ! printf \'%s\\n\' "$SUDO_PASS" | sudo -k -S -p \'\' -v >/dev/null 2>&1; then '
            'sudo_etat=2; '
            'if [ "$sudo_compte" = "1" ]; then '
            'echo "Le mot de passe du compte n\'a pas permis l\'administration du serveur." >&2; '
            'else echo "Le mot de passe administrateur a été refusé." >&2; fi; '
            'echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2; '
            'return 1; fi; sudo_etat=1; fi; '
            'printf \'%s\\n\' "$SUDO_PASS" | sudo -S -p \'\' "$@"; '
            'else sudo -n "$@"; fi; }; '
            "ok=0; "
            "if command -v snap >/dev/null 2>&1; then "
            "run snap start docker && ok=1; fi; "
            "if command -v systemctl >/dev/null 2>&1; then "
            "run systemctl start docker && ok=1; fi; "
            "if command -v service >/dev/null 2>&1; then "
            "run service docker start && ok=1; fi; "
            '[ "$ok" = 1 ] && exit 0; '
            'if [ -z "$SUDO_PASS" ]; then '
            'echo "Mot de passe administrateur requis." >&2; '
            'echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2; '
            'fi; exit 1'
        )
        try:
            code, _ = self._exec_remote_capture(
                script,
                timeout_sec=90,
                stdin_data=(mdp + "\n") if mdp else "",
                log_output=False,
            )
        except SudoMotDePasseRefuse as exc:
            return False, str(exc)
        if code != 0:
            return (
                False,
                "Le moteur ne démarre pas. Ouvre le mode avancé pour voir son état, "
                "ou vérifie le mot de passe administrateur.",
            )
        hosts = [
            str(c.get("host") or "")
            for c in (observations.get("docker") or {}).get("candidates") or []
            if c.get("host")
        ]
        liste = " ".join(shlex.quote(hote) for hote in hosts)
        attendre = (
            "i=0; while [ $i -lt 20 ]; do "
            f"for h in {liste}; do docker -H \"$h\" info >/dev/null 2>&1 && exit 0; done; "
            "sleep 1; i=$((i+1)); done; exit 1"
        )
        code, _ = self._exec_remote_capture(
            attendre, timeout_sec=35, log_output=False
        )
        if code != 0:
            return (
                False,
                "Le moteur ne répond toujours pas. Ouvre le mode avancé pour voir son état.",
            )
        message = "Le moteur des applications a été relancé."
        if source == "compte":
            message += " " + MESSAGE_SUDO_COMPTE_REUSSI
        return True, message

    def _repair_switch_docker(self, observations):
        """Garde l'adresse qui voit la suite et l'ecrit dans le fichier d'environnement."""
        candidats = [
            c
            for c in (observations.get("docker") or {}).get("candidates") or []
            if c.get("reachable") and int(c.get("suite_count") or 0) > 0
        ]
        if not candidats:
            return False, "Aucune autre adresse ne répond avec les applications."
        cible = max(candidats, key=lambda c: int(c.get("suite_count") or 0))[
            "host"
        ]
        remote_dir = self._resolve_remote_dir()
        env_path = self._health_env_path(remote_dir)
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(env_path)}", timeout_sec=15, log_output=False
        )
        if code != 0:
            return False, "Le fichier de configuration n'a pas pu être lu."
        lignes = [
            ligne
            for ligne in sortie.splitlines()
            if not re.match(r"^\s*DOCKER_HOST\s*=", ligne)
        ]
        lignes.append(f"DOCKER_HOST={cible}")
        try:
            self._write_remote_env(env_path, "\n".join(lignes) + "\n")
        except Exception:
            return False, "Le fichier de configuration n'a pas pu être enregistré."
        self._docker_host_override = cible
        code, _ = self._exec_remote_capture(
            self._docker_distant("docker info --format '{{.ServerVersion}}'"),
            timeout_sec=20,
            log_output=False,
        )
        if code != 0:
            self._docker_host_override = ""
            try:
                self._write_remote_env(env_path, sortie)
            except Exception:
                pass
            return False, "L'autre adresse ne répond plus. Le changement n'a pas été gardé."
        try:
            self._health_fiche(remote_dir, env_path, "\n".join(lignes) + "\n")
        except (ConnexionSSHPerdue, NonConnecte):
            raise
        except Exception:
            pass
        return True, "Les applications utilisent maintenant le bon moteur."

    def _repair_fix_restart_policy(self, observations):
        """Regle le redemarrage au boot, sans redemarrer aucune application."""
        noms = [
            str(c.get("name") or "")
            for c in observations.get("containers") or []
            if str(c.get("restart_policy") or "").lower()
            not in ("always", "unless-stopped")
        ]
        noms = [nom for nom in noms if nom]
        if not noms:
            return True, "Les applications redémarreront après un redémarrage du serveur."
        commande = self._docker_distant(
            "docker update --restart unless-stopped "
            + " ".join(shlex.quote(nom) for nom in noms)
        )
        code, _ = self._exec_remote_capture(commande, timeout_sec=60)
        if code != 0:
            return (
                False,
                "Le réglage n'a pas pu être appliqué. Ouvre le mode avancé pour le vérifier.",
            )
        return True, "Les applications redémarreront après un redémarrage du serveur."

    def _repair_restart_app(self, nom, observations):
        """Redemarre une application une seule fois, puis attend qu'elle tourne."""
        nom = str(nom or "").strip()
        if not nom:
            return False, "Aucune application n'a été transmise."
        cible = next(
            (c for c in observations.get("containers") or [] if c.get("name") == nom),
            None,
        )
        etat = str(cible.get("state") if cible else "").lower()
        commande = (
            "docker restart" if etat in ("running", "restarting") else "docker start"
        )
        fiche = observations.get("fiche")
        moteur = (
            str(fiche.get("docker_host") or "").strip()
            if isinstance(fiche, dict)
            else ""
        )
        docker_cmd = f"{commande} {shlex.quote(nom)}"
        if moteur:
            docker_cmd = f"docker -H {shlex.quote(moteur)} " + docker_cmd[len("docker "):]
        code, _ = self._exec_remote_capture(
            self._docker_distant(docker_cmd),
            timeout_sec=120,
        )
        if code != 0:
            return (
                False,
                f"{nom} n'a pas pu être redémarrée. Ouvre le mode avancé pour lire ses journaux.",
            )
        attendre = (
            "i=0; while [ $i -lt 30 ]; do "
            f"etat=$(docker inspect -f '{{{{.State.Status}}}}' {shlex.quote(nom)} 2>/dev/null || true); "
            '[ "$etat" = "running" ] && exit 0; '
            "sleep 2; i=$((i+1)); done; exit 1"
        )
        code, _ = self._exec_remote_capture(
            self._docker_distant(attendre), timeout_sec=75, log_output=False
        )
        if code != 0:
            return (
                False,
                f"{nom} ne reste pas démarrée. Ouvre le mode avancé pour lire ses journaux.",
            )
        label = next(
            (
                REPAIR_APP_LABELS[app_id]
                for app_id in REPAIR_APP_IDS
                if container_pattern(app_id).search(nom.lower())
            ),
            nom,
        )
        return True, f"{label} a été redémarrée."

    def _repair_progress(self, texte):
        """Montre l'etape en cours dans le bandeau, sans bloquer la reparation."""
        try:
            eel.simple_repair_progress(str(texte))()
        except Exception:
            pass

    def _repair_install_docker(self, observations):
        """Installe le moteur, ou donne la ligne exacte si les droits manquent."""
        remote_dir = self._resolve_remote_dir()
        commande = (
            f"cd {shlex.quote(remote_dir)} && "
            f"NON_INTERACTIVE=1 ./{modes.SCRIPT_HELPER} prepare-host"
        )
        self._repair_install_command = commande
        self._repair_progress(
            "On installe le moteur des applications, ça prend deux minutes."
        )
        self._log(
            "[réparation] On installe le moteur des applications, ça prend deux minutes."
        )
        try:
            self._ensure_remote_helper_ready()
        except Exception:
            self._repair_install_command = (
                "sudo apt-get update && "
                "sudo apt-get install -y docker.io docker-compose-plugin"
            )
            return (
                False,
                "L'installation demande les droits d'administrateur. Demande à une "
                "personne qui les a de lancer la ligne affichée, puis reviens vérifier.",
            )
        try:
            commande_helper = self._helper_command("prepare-host")
        except Exception:
            return (
                False,
                "L'installation n'a pas abouti. Demande à une personne qui a les "
                "droits d'administrateur de lancer la ligne affichée, puis reviens "
                "vérifier.",
            )
        try:
            code, sortie = self._exec_remote_capture(commande_helper, timeout_sec=900)
        except SudoMotDePasseRefuse as exc:
            return False, str(exc)
        if code != 0:
            return (
                False,
                "L'installation n'a pas abouti. Demande à une personne qui a les "
                "droits d'administrateur de lancer la ligne affichée, puis reviens "
                "vérifier.",
            )
        message = "Le moteur des applications est installé."
        if MESSAGE_SUDO_COMPTE_REUSSI in (sortie or ""):
            message += " " + MESSAGE_SUDO_COMPTE_REUSSI
        self._repair_progress(
            "Le moteur des applications est installé. Je revérifie."
        )
        return True, message

    def _repair_stop_old_suite(self, noms):
        """Arrete proprement des conteneurs de l'ancienne suite, sans rien supprimer."""
        noms = [str(nom).strip() for nom in noms if str(nom).strip()]
        if not noms:
            return False, "Aucune ancienne installation n'a été trouvée."
        commande = self._docker_distant(
            "docker stop " + " ".join(shlex.quote(nom) for nom in noms)
        )
        code, _ = self._exec_remote_capture(commande, timeout_sec=120)
        if code != 0:
            return (
                False,
                "L'ancienne installation n'a pas pu être arrêtée. Ouvre le mode "
                "avancé pour voir son état.",
            )
        return (
            True,
            "L'ancienne installation a été arrêtée. Ses données restent en place.",
        )

    def _repair_change_port(self, app_id, port, project=""):
        """Ecrit le nouveau port, recree l'application, puis attend son ecoute."""
        try:
            nouveau_port = int(port)
        except (TypeError, ValueError):
            return False, "Aucun port libre n'a été trouvé. Ouvre le mode avancé."
        remote_dir = self._resolve_remote_dir()
        env_path = self._health_env_path(remote_dir)
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(env_path)}", timeout_sec=15, log_output=False
        )
        if code != 0:
            return False, "Le fichier de configuration n'a pas pu être lu."
        cle = f"{app_id.upper()}_PORT"
        lignes = [
            ligne
            for ligne in sortie.splitlines()
            if not re.match(rf"^\s*{re.escape(cle)}\s*=", ligne)
        ]
        lignes.append(f"{cle}={nouveau_port}")
        try:
            self._write_remote_env(env_path, "\n".join(lignes) + "\n")
        except Exception:
            return False, "Le fichier de configuration n'a pas pu être enregistré."
        compose = (
            f"cd {shlex.quote(remote_dir)} && docker compose "
            f"--env-file {shlex.quote(env_path)}"
        )
        if project:
            compose += f" -p {shlex.quote(project)}"
        compose += f" up -d --no-build {shlex.quote(app_id)}"
        code, _ = self._exec_remote_capture(
            self._docker_distant(compose), timeout_sec=300
        )
        if code != 0:
            try:
                self._write_remote_env(env_path, sortie)
            except Exception:
                pass
            return (
                False,
                "Le port a été choisi, mais l'application n'a pas pu redémarrer. "
                "Ouvre le mode avancé pour la relancer.",
            )
        try:
            module = self._ensure_remote_fiche_module(remote_dir)
            marqueur = self._health_fichier(
                remote_dir, modes.FICHIER_MARQUEUR_CANAL
            )
            cible_fiche = self._health_fichier(
                remote_dir, modes.FICHIER_FICHE_INSTALLATION
            )
            self._exec_remote_capture(
                f"python3 {shlex.quote(module)} regenerer "
                f"--env-file {shlex.quote(env_path)} "
                f"--install-dir {shlex.quote(remote_dir)} "
                f"--marqueur {shlex.quote(marqueur)} "
                f"--fiche {shlex.quote(cible_fiche)}",
                timeout_sec=30,
                log_output=False,
            )
        except Exception as exc:
            self._log(f"[réparation] fiche d'état non régénérée : {exc}")
        attendre = (
            "i=0; while [ $i -lt 30 ]; do "
            f"ss -ltn 2>/dev/null | grep -qE '[:.]{nouveau_port}[[:space:]]' && exit 0; "
            "sleep 2; i=$((i+1)); done; exit 1"
        )
        code, _ = self._exec_remote_capture(
            attendre, timeout_sec=75, log_output=False
        )
        if code != 0:
            return (
                False,
                f"Le port {nouveau_port} est choisi, mais l'application n'a pas "
                "encore démarré. Ouvre le mode avancé pour la relancer.",
            )
        label = REPAIR_APP_LABELS.get(app_id, app_id)
        return (
            True,
            f"Le port de {label} est maintenant {nouveau_port}. "
            "Les adresses sont mises à jour.",
        )

    def _repair_restart_router(self, observations):
        """Relance le routeur du domaine, puis attend son port d'administration."""
        domaine = observations.get("domain") or {}
        fiche = observations.get("fiche") if isinstance(observations, dict) else None
        moteur = ""
        if isinstance(fiche, dict):
            moteur = str(fiche.get("docker_host") or "").strip()
        conteneur = str(domaine.get("router_container") or "").strip()
        if not conteneur:
            conteneur = self._repair_router_container(fiche)
        if not conteneur:
            return (
                False,
                "Le routeur du domaine n'a pas été trouvé. Ouvre le mode avancé.",
            )
        code, _ = self._exec_remote_capture(
            self._docker_distant(
                f"docker restart {shlex.quote(conteneur)}", moteur=moteur
            ),
            timeout_sec=120,
            log_output=False,
        )
        if code != 0:
            return (
                False,
                "Le routeur n'a pas pu être relancé. Ouvre le mode avancé.",
            )
        router_port = self._repair_npm_port(
            observations.get("env") if isinstance(observations, dict) else None
        )
        attendre = (
            "i=0; while [ $i -lt 30 ]; do "
            "code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 2 "
            f"http://{modes.LOOPBACK}:{router_port}/ 2>/dev/null || true); "
            '[ -n "$code" ] && [ "$code" != "000" ] && exit 0; '
            "sleep 2; i=$((i+1)); done; exit 1"
        )
        code, _ = self._exec_remote_capture(
            attendre, timeout_sec=75, log_output=False
        )
        if code != 0:
            return (
                False,
                "Le routeur ne répond pas encore. Ouvre le mode avancé.",
            )
        return True, "Le routeur du domaine a été relancé."

    def _repair_renew_certificate(self, observations):
        """Lance le renouvellement, sans lire ni afficher la cle privee."""
        if str(observations.get("exposition") or "") == "https-local":
            try:
                code, sortie = self._run_helper_action_capture(
                    "renew-https-local", timeout_sec=300
                )
            except (NonConnecte, ConnexionSSHPerdue):
                raise
            except Exception as exc:
                return False, f"Le certificat local n'a pas pu être renouvelé : {exc}"
            if code != 0:
                detail = self._helper_error_detail(sortie, "[https-local] ERROR:")
                return (
                    False,
                    detail
                    or "Le certificat local n'a pas pu être renouvelé. "
                    "Ouvre le mode avancé pour voir Caddy.",
                )
            return (
                True,
                "Le certificat local a été vérifié. S'il était proche de la fin, "
                "il a été renouvelé et Caddy l'a rechargé sans redémarrer.",
            )
        domaine = observations.get("domain") or {}
        conteneur = str(domaine.get("router_container") or "").strip()
        if not conteneur:
            conteneur = self._repair_router_container()
        if not conteneur:
            return (
                False,
                "Le routeur du domaine n'a pas été trouvé. Ouvre le mode avancé.",
            )
        code, _ = self._exec_remote_capture(
            self._docker_distant(
                f"docker exec {shlex.quote(conteneur)} certbot renew --quiet"
            ),
            timeout_sec=300,
            log_output=False,
        )
        if code != 0:
            code, _ = self._exec_remote_capture(
                self._docker_distant(f"docker restart {shlex.quote(conteneur)}"),
                timeout_sec=120,
                log_output=False,
            )
            if code != 0:
                return (
                    False,
                    "Le certificat n'a pas pu être renouvelé. Ouvre le mode avancé.",
                )
            return (
                True,
                "Le routeur a été relancé pour renouveler le certificat. "
                "Vérifie dans quelques minutes.",
            )
        return (
            True,
            "Le renouvellement du certificat est lancé. Vérifie dans quelques minutes.",
        )

    def _repair_resync_time(self, observations):
        """Remet l'heure sur une horloge de reference, puis redit l'ecart."""
        mdp, source = self._mot_de_passe_sudo()
        script = (
            "read -r SUDO_PASS || true; "
            "sudo_etat=0; sudo_fourni=" + ("1" if mdp else "0") + "; "
            "sudo_compte=" + ("1" if source == "compte" else "0") + "; "
            'run() { '
            'if [ "$sudo_etat" = "2" ]; then return 1; fi; '
            'if [ -n "$SUDO_PASS" ]; then '
            'if [ "$sudo_etat" = "0" ]; then '
            'if ! printf \'%s\\n\' "$SUDO_PASS" | sudo -k -S -p \'\' -v >/dev/null 2>&1; then '
            'sudo_etat=2; '
            'if [ "$sudo_compte" = "1" ]; then '
            'echo "Le mot de passe du compte n\'a pas permis l\'administration du serveur." >&2; '
            'else echo "Le mot de passe administrateur a été refusé." >&2; fi; '
            'echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2; '
            'return 1; fi; sudo_etat=1; fi; '
            'printf \'%s\\n\' "$SUDO_PASS" | sudo -S -p \'\' "$@"; '
            'else sudo -n "$@"; fi; }; '
            "ok=0; "
            "if command -v timedatectl >/dev/null 2>&1; then "
            "run timedatectl set-ntp true && ok=1; fi; "
            "if command -v systemctl >/dev/null 2>&1; then "
            "run systemctl restart systemd-timesyncd && ok=1; fi; "
            "if command -v chronyc >/dev/null 2>&1; then "
            "run chronyc makestep && ok=1; fi; "
            '[ "$ok" = 1 ] && exit 0; '
            'if [ -z "$SUDO_PASS" ]; then '
            'echo "Mot de passe administrateur requis." >&2; '
            'echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2; '
            'fi; exit 1'
        )
        try:
            code, _ = self._exec_remote_capture(
                script,
                timeout_sec=90,
                stdin_data=(mdp + "\n") if mdp else "",
                log_output=False,
            )
        except SudoMotDePasseRefuse as exc:
            return False, str(exc)
        if code != 0:
            return (
                False,
                "L'heure n'a pas pu être resynchronisée. Ouvre le mode avancé.",
            )
        time.sleep(3)
        temps = self._repair_time_offset()
        offset = temps.get("offset_seconds")
        suffixe_admin = (
            " " + MESSAGE_SUDO_COMPTE_REUSSI if source == "compte" else ""
        )
        if offset is None:
            return (
                True,
                "L'heure a été resynchronisée. La vérification reprendra au "
                "prochain contrôle."
                + suffixe_admin,
            )
        secondes = abs(float(offset))
        if secondes > 60:
            return (
                True,
                f"L'heure a été resynchronisée, mais l'écart reste de "
                f"{secondes:.0f} secondes. Ouvre le mode avancé."
                + suffixe_admin,
            )
        return (
            True,
            f"L'heure est resynchronisée. L'écart est maintenant de "
            f"{secondes:.0f} secondes."
            + suffixe_admin,
        )

    def _repair_run_backup(self, observations):
        """Lance une sauvegarde depuis le mode simple, une seule fois.

        Aucun snapshot n'est supprime, aucun horaire n'est reecrit et rien
        n'est restaure. Le helper fait le snapshot et sa verification.
        """
        self._log("[réparation] Sauvegarde demandée depuis le mode simple.")
        try:
            code, sortie = self._run_helper_action_capture("backup")
        except ConnexionSSHPerdue as exc:
            return False, f"La connexion a été perdue pendant la sauvegarde : {exc.detail}"
        except Exception as exc:
            return False, f"La sauvegarde n'a pas pu être lancée : {exc}"
        if code == 0:
            return True, "La sauvegarde a été créée et vérifiée."
        detail = self._helper_error_detail(
            sortie, "[backup] ERREUR:"
        ) or self._helper_error_detail(sortie, "[backup] ECHEC:")
        if detail:
            return False, f"La sauvegarde n'a pas abouti : {detail[:200]}"
        return (
            False,
            "La sauvegarde n'a pas abouti. Le mode avancé, onglet Sauvegardes, "
            "donne le journal complet.",
        )

    def _executer_reparation(self, action, observations):
        nom = str(action.get("action") or "")
        if nom == "install-docker":
            return self._repair_install_docker(observations)
        if nom == "start-docker":
            return self._repair_start_docker(observations)
        if nom == "switch-docker":
            return self._repair_switch_docker(observations)
        if nom == "restart-app":
            return self._repair_restart_app(action.get("container", ""), observations)
        if nom == "fix-restart-policy":
            return self._repair_fix_restart_policy(observations)
        if nom == "restart-router":
            return self._repair_restart_router(observations)
        if nom == "renew-cert":
            return self._repair_renew_certificate(observations)
        if nom == "resync-time":
            return self._repair_resync_time(observations)
        return False, "Réparation inconnue : rien n'a été fait."

    def simple_repair_scan(self, force=False):
        """Verifie, repare ce qui est sur, et rend un seul probleme principal."""
        if self._is_local_mode():
            return {
                "error": "La vérification est disponible uniquement en mode Serveur SSH."
            }
        try:
            self._require_connection()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}

        if force:
            # Relance demandee par l'operateur apres avoir lance la ligne
            # d'installation a la main : ce n'est pas une relance automatique.
            self._repair_attempted.discard("docker-missing")

        repaired = []
        journal = []
        try:
            observations = self._repair_observations()
            for _ in range(6):
                rapport = build_repair_report(
                    observations,
                    attempted=self._repair_attempted,
                    repaired=repaired,
                    journal=journal,
                )
                actions = rapport.get("auto_actions") or []
                if not actions:
                    break
                action = actions[0]
                problem_id = action["problem_id"]
                ok, message = self._executer_reparation(action, observations)
                self._repair_attempted.add(problem_id)
                journal.append(message)
                self._log(f"[réparation] {message}")
                observations = self._repair_observations()
                apres = build_repair_report(
                    observations, attempted=self._repair_attempted
                )
                if ok and not any(
                    p["id"] == problem_id for p in apres.get("problems") or []
                ):
                    repaired.append(
                        {
                            "id": problem_id,
                            "message": message,
                            "kind": (
                                "port"
                                if action.get("action") == "change-port"
                                else ""
                            ),
                        }
                    )
            rapport = build_repair_report(
                observations,
                attempted=self._repair_attempted,
                repaired=repaired,
                journal=journal,
            )
            restants = {p["id"] for p in rapport.get("problems") or []}
            for problem_id in list(self._repair_attempted):
                if problem_id not in restants:
                    self._repair_attempted.discard(problem_id)
            self._mark_backup_alert_seen(observations)
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except NonConnecte as exc:
            return {"error": str(exc)}
        except Exception as exc:
            return {"error": f"Vérification impossible : {exc}"}
        return rapport

    def simple_repair_action(self, action, app_id="", problem_id=""):
        """Execute une reparation qui demandait l'accord de l'operateur."""
        if self._is_local_mode():
            return {
                "error": "La réparation est disponible uniquement en mode Serveur SSH."
            }
        try:
            self._require_connection()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        action = str(action or "").strip()
        if action not in (
            "restart-app",
            "restart-apps",
            "stop-old-suite",
            "change-port",
            "restart-router",
            "renew-cert",
            "resync-time",
            "run-backup",
        ):
            return {"error": "Action de réparation inconnue."}
        try:
            observations = self._repair_observations()
            rapport = build_repair_report(
                observations, attempted=self._repair_attempted
            )
            repaired = []
            if action == "run-backup":
                ok, message = self._repair_run_backup(observations)
                self._log(f"[réparation] {message}")
                observations = self._repair_observations()
                if ok:
                    repaired.append(
                        {"id": "backup", "message": message, "kind": "backup"}
                    )
            elif action in ("restart-router", "renew-cert", "resync-time"):
                if action == "restart-router":
                    ok, message = self._repair_restart_router(observations)
                    ident = problem_id or "router-stopped"
                    kind = "router"
                elif action == "renew-cert":
                    ok, message = self._repair_renew_certificate(observations)
                    ident = problem_id or "cert-expired"
                    kind = "cert"
                    self._repair_attempted.add("cert-soon")
                    self._repair_attempted.add("cert-expired")
                else:
                    ok, message = self._repair_resync_time(observations)
                    ident = problem_id or "time-drift"
                    kind = "time"
                    self._repair_attempted.add("time-drift")
                    self._repair_attempted.add("time-unsynced")
                self._repair_attempted.add(ident)
                self._log(f"[réparation] {message}")
                observations = self._repair_observations()
                apres = build_repair_report(
                    observations, attempted=self._repair_attempted
                )
                if ok and not any(
                    p["id"] == ident for p in apres.get("problems") or []
                ):
                    repaired.append(
                        {"id": ident, "message": message, "kind": kind}
                    )
            elif action in ("stop-old-suite", "change-port"):
                conflits = observations.get("port_conflicts") or []
                cible = next(
                    (
                        c
                        for c in conflits
                        if str(c.get("app") or "") == str(app_id)
                    ),
                    None,
                )
                if not cible:
                    return build_repair_report(
                        observations, attempted=self._repair_attempted
                    )
                if action == "stop-old-suite":
                    noms = [
                        str(c.get("container") or "")
                        for c in conflits
                        if str(c.get("app") or "") == str(app_id)
                        and str(c.get("kind") or "") == "old-suite"
                    ]
                    ok, message = self._repair_stop_old_suite(noms)
                    problem_id = f"port-old-suite-{app_id}"
                    kind = "stop"
                else:
                    if str(cible.get("kind") or "") != "other" or not cible.get(
                        "free_port"
                    ):
                        return {
                            "error": "Aucun port libre n'a été trouvé. Ouvre le mode avancé."
                        }
                    ok, message = self._repair_change_port(
                        str(app_id),
                        cible.get("free_port"),
                        str(cible.get("project") or ""),
                    )
                    problem_id = f"port-other-{app_id}"
                    kind = "port"
                self._repair_attempted.add(problem_id)
                self._log(f"[réparation] {message}")
                observations = self._repair_observations()
                apres = build_repair_report(
                    observations, attempted=self._repair_attempted
                )
                if ok and not any(
                    p["id"] == problem_id for p in apres.get("problems") or []
                ):
                    repaired.append(
                        {"id": problem_id, "message": message, "kind": kind}
                    )
            else:
                ids = [
                    p.get("app")
                    for p in rapport.get("problems") or []
                    if p.get("confirm")
                    and p.get("app")
                    and p.get("repair") == "restart-app"
                ]
                if app_id:
                    # Une application deja redemarree sans succes n'a plus de
                    # confirmation : la relancer encore serait une boucle.
                    # On rend le rapport tel quel, avec « Revérifier ».
                    candidat = next(
                        (
                            p
                            for p in rapport.get("problems") or []
                            if p.get("app") == str(app_id)
                            and p.get("confirm")
                            and p.get("repair") == "restart-app"
                        ),
                        None,
                    )
                    if not candidat:
                        return rapport
                    ids = [str(app_id)]
                for ident in ids:
                    conteneur = next(
                        (
                            c
                            for c in observations.get("containers") or []
                            if c.get("app") == ident
                        ),
                        None,
                    )
                    if not conteneur:
                        continue
                    ok, message = self._repair_restart_app(
                        conteneur.get("name", ""), observations
                    )
                    problem_id = (
                        f"app-unresponsive-{ident}"
                        if str(conteneur.get("state")).lower() == "running"
                        else f"app-stopped-{ident}"
                    )
                    self._repair_attempted.add(problem_id)
                    self._log(f"[réparation] {message}")
                observations = self._repair_observations()
            rapport = build_repair_report(
                observations,
                attempted=self._repair_attempted,
                repaired=repaired,
            )
            restants = {p["id"] for p in rapport.get("problems") or []}
            for problem_id in list(self._repair_attempted):
                if problem_id not in restants:
                    self._repair_attempted.discard(problem_id)
            self._mark_backup_alert_seen(observations)
            return build_repair_report(
                observations,
                attempted=self._repair_attempted,
                repaired=repaired,
            )
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except NonConnecte as exc:
            return {"error": str(exc)}
        except Exception as exc:
            return {"error": f"Réparation impossible : {exc}"}

    def health_report(self):
        """Journal de sante : une lecture par controle, aucune action."""
        if self._is_local_mode():
            return {
                "error": "Le centre de controle est disponible uniquement "
                "en mode Serveur SSH."
            }
        try:
            self._require_connection()
            remote_dir = self._resolve_remote_dir()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de preparer la lecture : {exc}"}

        env_path = self._health_env_path(remote_dir)
        try:
            env_text, env_error = "", ""
            code, sortie = self._exec_remote_capture(
                f"cat {shlex.quote(env_path)}",
                timeout_sec=15,
                log_output=False,
            )
            if code != 0:
                env_error = (sortie or f"{env_path} illisible").strip()[:200]
            else:
                env_text = sortie

            fiche, fiche_note = self._health_fiche(remote_dir, env_path, env_text)
            fiche_path = self._health_fichier(
                remote_dir, modes.FICHIER_FICHE_INSTALLATION
            )
            if isinstance(fiche, dict):
                conteneurs, conteneurs_erreur = self._health_containers(fiche)
            else:
                conteneurs, conteneurs_erreur = [], (
                    "état inconnu : fiche d'état de l'installation absente "
                    "ou illisible."
                )
            try:
                backup = self._maintenance_backup(remote_dir)
            except Exception as exc:  # lecture ponctuelle, pas une coupure
                backup = {"error": str(exc)[:200]}

            backup_timer = self._health_timer("backup-timer-status", "[backup-timer] ")
            verify_timer = self._health_timer("verify-timer-status", "[verify-timer] ")
            notify = self._health_notify()
            if isinstance(fiche, dict):
                apps, apps_error = self._health_apps(env_text, fiche)
            else:
                apps, apps_error = None, (
                    "état inconnu : fiche d'état de l'installation absente "
                    "ou illisible."
                )
            pretgo_logs = self._health_pretgo_logs(conteneurs, fiche)
            icons, icon_error = self._health_icons(conteneurs, fiche)
            try:
                self._ensure_remote_demarrage_module(remote_dir)
            except (ConnexionSSHPerdue, NonConnecte):
                raise
            except Exception as exc:
                self._log(f"Contrôle de démarrage non mis à jour : {exc}")
            demarrage, demarrage_erreur = self._health_demarrage(
                env_path, fiche_path, isinstance(fiche, dict)
            )
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except NonConnecte as exc:
            return {"error": str(exc)}
        except Exception as exc:
            # Une lecture inattendue ne doit jamais laisser la carte vide :
            # mieux vaut un message lisible qu'une exception remontee au front.
            return {"error": f"Lecture du journal de sante impossible : {exc}"}

        rapport = build_health_report(
            env_text=env_text,
            env_file=env_path,
            env_error=env_error,
            fiche=fiche,
            fiche_note=fiche_note,
            containers=conteneurs,
            containers_error=conteneurs_erreur,
            demarrage=demarrage,
            demarrage_error=demarrage_erreur,
            backup=backup,
            backup_timer=backup_timer,
            verify_timer=verify_timer,
            notify=notify,
            apps=apps,
            apps_error=apps_error,
            pretgo_logs=pretgo_logs,
            icons_count=icons,
            icon_error=icon_error,
            hote=str(self.state.get("host") or ""),
            offsite=self.offsite_status(),
        )
        rapport["remote_dir"] = remote_dir
        rapport["env_file"] = env_path
        return rapport

    # ─── Postes de comptoir ───
    #
    # Le registre vit dans <installation>/comptoir/postes.json. Le GUI ne
    # l'écrit jamais directement : il appelle comptoir_admin.py, seul auteur,
    # en local ou par SSH. Les deux liens d'activation sont bâtis ici, à
    # partir du domaine public ou de l'hôte et du port réel.

    def _poste_racine(self):
        """Dossier du registre, ou ``None`` s'il est distant."""
        override = os.environ.get(modes.ENV_COMPTOIR_DIR, "").strip()
        if override:
            return Path(override).expanduser()
        if self._is_local_mode():
            return Path(self._resolve_local_workspace()) / modes.DOSSIER_COMPTOIR
        return None

    def _poste_install_dir(self):
        """Dossier du monorepo sur le serveur, pour lancer comptoir_admin.py."""
        etat = self._remote_helper_state(self._resolve_remote_dir())
        dossier = str(etat.get("install_dir") or "").strip()
        if dossier:
            return dossier
        home = (self.remote_home or self._exec_remote_simple("echo $HOME")).strip()
        return f"{home}/{modes.DOSSIER_STABLE_NOM}"

    @staticmethod
    def _poste_reponse(sortie, code):
        """Dernière ligne JSON de comptoir_admin.py, ou une erreur lisible."""
        for ligne in reversed(str(sortie or "").splitlines()):
            ligne = ligne.strip()
            if not ligne.startswith("{"):
                continue
            try:
                donnees = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(donnees, dict):
                return donnees
        if code == 0:
            return {"ok": True, "postes": []}
        return {
            "ok": False,
            "error": f"Le registre des postes n'a pas répondu ({modes.SCRIPT_COMPTOIR_ADMIN}).",
        }

    def _poste_commande(self, arguments):
        """Exécute comptoir_admin.py en local ou par SSH. Retourne son JSON."""
        try:
            if self._is_local_mode():
                racine = self._poste_racine()
                script = Path(self._resolve_local_workspace()) / modes.SCRIPT_COMPTOIR_ADMIN
                if not script.is_file():
                    return {
                        "ok": False,
                        "error": f"{modes.SCRIPT_COMPTOIR_ADMIN} est absent. Mets à jour la suite, puis réessaie.",
                    }
                process = executer_capture(
                    [sys.executable, str(script), "--root", str(racine), "--json", *arguments],
                    capture_output=True,
                    timeout=30,
                )
                return self._poste_reponse(process.stdout or process.stderr, process.returncode)

            self._require_connection()
            install = self._poste_install_dir()
            commande = " ".join(
                [
                    "python3",
                    shlex.quote(f"{install}/{modes.SCRIPT_COMPTOIR_ADMIN}"),
                    "--root",
                    shlex.quote(f"{install}/{modes.DOSSIER_COMPTOIR}"),
                    "--json",
                    *(shlex.quote(str(valeur)) for valeur in arguments),
                ]
            )
            code, sortie = self._exec_remote_capture(
                commande, timeout_sec=30, log_output=False
            )
            return self._poste_reponse(sortie, code)
        except NonConnecte as exc:
            return {"ok": False, "error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"ok": False, "error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"ok": False, "error": f"Registre des postes illisible : {exc}"}

    @staticmethod
    def _poste_env(texte):
        """Lit un fichier .env simple (KEY=VALUE), sans dépendance."""
        valeurs = {}
        for ligne in str(texte or "").splitlines():
            ligne = ligne.strip()
            if not ligne or ligne.startswith("#") or "=" not in ligne:
                continue
            cle, valeur = ligne.split("=", 1)
            cle = cle.strip().removeprefix("export ").strip()
            valeur = valeur.strip().strip('"').strip("'").strip()
            if cle:
                valeurs[cle] = valeur
        return valeurs

    def _poste_bases(self):
        """Adresses des deux applications, pour les liens d'activation."""
        env = {}
        if self._is_local_mode():
            hote = modes.LOOPBACK
            try:
                env = self._poste_env(
                    (Path(self._resolve_local_workspace()) / modes.FICHIER_ENV_BETA).read_text(
                        encoding="utf-8"
                    )
                )
            except OSError:
                env = {}
        else:
            hote = str(self.state.get("host") or "").strip()
            try:
                code, sortie = self._exec_remote_capture(
                    f"cat {shlex.quote(self._health_env_path(self._resolve_remote_dir()))}",
                    timeout_sec=15,
                    log_output=False,
                )
                env = self._poste_env(sortie) if code == 0 else {}
            except Exception:
                env = {}

        domaine = str(env.get(adresses.ENV_DOMAINE, "")).strip()
        bases = {}
        for app_id in modes.APPS_POSTE:
            variable, defaut = modes.PORTS_PAR_APP[app_id]
            defaut = str(defaut)
            if domaine:
                bases[app_id] = adresses.url_app(app_id, domaine)
            elif hote:
                port = str(env.get(variable, "") or defaut).strip()
                bases[app_id] = f"http://{hote}:{port}"
            else:
                bases[app_id] = ""
        return bases

    @staticmethod
    def _poste_liens(poste, bases):
        """Deux liens d'activation, un par application (cookie par origine)."""
        if poste.get("revoque_le"):
            return []
        identifiant = quote(str(poste.get("id") or ""), safe="")
        secret = quote(str(poste.get("secret") or ""), safe="")
        liens = []
        for app_id in modes.APPS_POSTE:
            libelle = modes.APP_LABELS[app_id]
            base = str((bases or {}).get(app_id) or "").rstrip("/")
            if not base:
                continue
            liens.append(
                {
                    "app": libelle,
                    "url": f"{base}{modes.CHEMIN_ACTIVATION_POSTE}{identifiant}&code={secret}",
                }
            )
        return liens

    def _poste_operateur(self):
        if not self._is_local_mode():
            utilisateur = str(self.state.get("user") or "").strip()
            if utilisateur:
                return utilisateur
        return os.environ.get("USER") or os.environ.get("USERNAME") or ""

    def postes_list(self):
        """Liste les postes et joint leurs liens d'activation."""
        reponse = self._poste_commande(["list"])
        if not reponse.get("ok"):
            return reponse
        bases = self._poste_bases()
        postes = reponse.get("postes") or []
        for poste in postes:
            if isinstance(poste, dict):
                poste["liens"] = self._poste_liens(poste, bases)
        return {"ok": True, "postes": postes, "bases": bases}

    def poste_add(self, nom):
        """Déclare un poste. Le nom est le seul champ demandé."""
        nom = str(nom or "").strip()
        if not nom:
            return {"ok": False, "error": "Donnez un nom au poste."}
        reponse = self._poste_commande(
            ["--operateur", self._poste_operateur(), "add", "--nom", nom]
        )
        if reponse.get("ok"):
            poste = reponse.get("poste") or {}
            if isinstance(poste, dict):
                poste["liens"] = self._poste_liens(poste, self._poste_bases())
        return reponse

    def poste_revoke(self, poste_id):
        """Révoque un poste : son accès tombe à la requête suivante."""
        poste_id = str(poste_id or "").strip()
        if not poste_id:
            return {"ok": False, "error": "Identifiant de poste manquant."}
        return self._poste_commande(["revoke", "--id", poste_id])

    def action_health_restart_container(self, name):
        if self._is_local_mode():
            self._show_ssh_only_info("Redémarrer un conteneur")
            return
        nom = (name or "").strip()
        if not nom:
            self._show_alert(
                "Redémarrage impossible",
                "CAUSE : aucun conteneur n'a ete transmis.\n\n"
                "ACTION : rafraichis le journal de sante puis reclique sur Redémarrer.",
            )
            return
        self._run_async(f"Redémarrer {nom}", lambda: self._health_restart_worker(nom))

    def _health_restart_worker(self, nom):
        try:
            remote_dir = self._resolve_remote_dir()
            env_path = self._health_env_path(remote_dir)
            code_env, env_text = self._exec_remote_capture(
                f"cat {shlex.quote(env_path)}", timeout_sec=15, log_output=False
            )
            fiche, _note = self._health_fiche(
                remote_dir, env_path, env_text if code_env == 0 else ""
            )
            conteneurs, erreur = self._health_containers(fiche)
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue("la relance du conteneur", "[health]")
            raise RuntimeError(f"relance interrompue: {exc}") from exc
        if erreur:
            self._show_alert(
                "Redémarrage impossible",
                f"CAUSE : l'etat des conteneurs n'a pas pu etre lu ({erreur}).\n\n"
                "ACTION : clique sur Audit serveur, puis relance.",
            )
            raise RuntimeError(f"conteneurs illisibles: {erreur}")

        cible = next((c for c in conteneurs if c.get("name") == nom), None)
        if cible is None:
            self._show_alert(
                "Redémarrage impossible",
                f"CAUSE : le conteneur {nom} n'existe plus sur le serveur.\n\n"
                "ACTION : clique sur « Installer la suite » ou « Rafraichir l'etat ».",
            )
            raise RuntimeError(f"conteneur absent: {nom}")

        # Garde-fou : seuls les conteneurs FabSuite connus peuvent etre relances
        # depuis ce bouton, jamais un conteneur arbitraire du serveur.
        if not any(container_pattern(motif).search(nom.lower()) for motif, _ in APP_CONTAINERS):
            self._show_alert(
                "Redémarrage refusé",
                f"CAUSE : {nom} n'est pas un conteneur FabSuite reconnu.\n\n"
                "ACTION : utilise le bouton correspondant dans la carte Sante.",
            )
            raise RuntimeError(f"conteneur non autorise: {nom}")

        commande = (
            f"docker restart {shlex.quote(nom)}"
            if str(cible.get("state", "")).lower() == "running"
            else f"docker start {shlex.quote(nom)}"
        )
        moteur = (
            str(fiche.get("docker_host") or "").strip()
            if isinstance(fiche, dict)
            else ""
        )
        if moteur:
            commande = f"docker -H {shlex.quote(moteur)} " + commande[len("docker "):]
        code, sortie = self._exec_remote_capture(
            self._docker_distant(commande), timeout_sec=120
        )
        if code != 0:
            detail = (sortie or "docker a echoue").strip()[:300]
            self._show_alert(
                "Redémarrage impossible",
                f"CAUSE : {detail}\n\n"
                f"ACTION : ouvre « Espace & maintenance » et lis les journaux de {nom}, "
                "puis relance. Si le conteneur reste arrete, utilise « Mettre a jour ».",
            )
            raise RuntimeError(f"relance echouee: {nom}")

        self._log(f"[health] conteneur {nom} redémarré.")
        self._show_alert(
            "Conteneur redémarré",
            f"{nom} a été redémarré. Le journal de sante est relu automatiquement.",
        )

    def action_register_apps(self):
        """Redéclare les applications auprès de FabHome (sources manquantes)."""
        if self._is_local_mode():
            self._show_ssh_only_info("Réenregistrer les sources")
            return
        self._run_async("Réenregistrement des sources", self._register_apps_worker)

    def _register_apps_worker(self):
        try:
            code, sortie = self._run_helper_action_capture(
                "register-apps", timeout_sec=240
            )
        except NonConnecte:
            raise
        except ConnexionSSHPerdue as exc:
            self._alerter_connexion_perdue(
                "le réenregistrement des sources", "[register-apps]"
            )
            raise RuntimeError(f"réenregistrement interrompu: {exc}") from exc
        except Exception as exc:
            self._show_alert(
                "Réenregistrement impossible",
                f"CAUSE : {exc}\n\n"
                "ACTION : vérifie la connexion SSH, puis réessaie. Si le helper "
                "est ancien, clique sur « Mettre à jour ».",
            )
            raise RuntimeError(f"réenregistrement impossible: {exc}") from exc
        if code != 0:
            detail = (
                self._helper_error_detail(sortie, "[register-apps] ERREUR:")
                or (sortie or "").strip().splitlines()[-1:]
                or ["le helper a échoué"]
            )
            if isinstance(detail, list):
                detail = detail[0] if detail else "le helper a échoué"
            self._show_alert(
                "Réenregistrement impossible",
                f"CAUSE : {detail}\n\n"
                "ACTION : vérifie que FabHome tourne (relance son conteneur ci-dessus), "
                "puis réessaie. Le journal [register-apps] donne le détail.",
            )
            raise RuntimeError(f"réenregistrement échoué (code {code})")
        self._log("[health] sources réenregistrées dans FabHome.")
        self._show_alert(
            "Sources réenregistrées",
            "Les applications ont été redéclarées dans FabHome. "
            "Le journal de santé est relu automatiquement.",
        )

    def action_update_without_backup(self):
        if self._is_local_mode():
            self._run_async(
                "Update local",
                lambda: self._run_operation_local_via_core(Operation.UPDATE),
            )
            return
        self._run_async(
            "Mise à jour sans sauvegarde vérifiée",
            self._update_without_backup_worker,
        )

    def _update_without_backup_worker(self):
        """Derogation explicite : jamais lancee sans confirmation du GUI."""
        result = self._run_operation_via_core(
            Operation.UPDATE,
            raise_on_failure=False,
            extra_env=f"{modes.ENV_UPDATE_ALLOW_UNVERIFIED_BACKUP}=1",
        )
        if result.stopped_early and result.results:
            failed = result.results[-1]
            self._show_alert(
                "Mise a jour arretee",
                f"CAUSE : l'etape « {failed.label} » a echoue (code {failed.exit_code}).\n\n"
                "ACTION : lis le journal, corrige la cause, puis relance la mise a jour.",
            )
            raise RuntimeError(
                f"mise a jour sans sauvegarde interrompue: {failed.label}"
            )
        self._show_alert(
            "Mise a jour terminee",
            "La mise a jour a ete faite sans sauvegarde verifiee, comme demande. "
            "Relance une sauvegarde des maintenant pour revenir a un etat protege.",
        )

    def _read_remote_text(self, path):
        sftp = self._open_sftp()
        try:
            with sftp.open(path, "r") as fichier:
                return fichier.read().decode("utf-8")
        except IOError as exc:
            if getattr(exc, "errno", None) == 2 or "No such file" in str(exc):
                raise FileNotFoundError(path) from exc
            raise
        finally:
            sftp.close()

    def _write_remote_env(self, path, contenu):
        """Ecrit le fichier d'environnement en gardant une copie horodatee."""
        sftp = self._open_sftp()
        try:
            horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                with sftp.open(path, "r") as source:
                    ancien = source.read()
                sauvegarde = f"{path}.bak-{horodatage}"
                with sftp.open(sauvegarde, "w") as copie:
                    copie.write(ancien)
                # Le fichier contient des secrets : la copie garde les droits
                # du fichier d'origine, jamais un 0644 cree par l'umask.
                try:
                    mode = sftp.stat(path).st_mode & 0o777
                except IOError:
                    mode = 0o600
                sftp.chmod(sauvegarde, mode or 0o600)
            except IOError:
                pass
            with sftp.open(path, "w") as fichier:
                fichier.write(contenu.encode("utf-8"))
        finally:
            sftp.close()

    def health_save_env(self, values, canal="stable"):
        """Ecrit uniquement les cles whitelistees, dans l'env du canal choisi."""
        if self._is_local_mode():
            return {
                "error": "L'enregistrement de configuration est disponible "
                "uniquement en mode Serveur SSH."
            }
        if not isinstance(values, dict):
            return {"error": "Valeurs invalides."}

        propres = {}
        refusees = []
        for cle, valeur in values.items():
            cle = str(cle or "").strip()
            if cle not in EDITABLE_ENV_KEYS:
                refusees.append(cle)
                continue
            texte = "" if valeur is None else str(valeur).strip()
            # Aucun caractere de controle : le helper `source` ce fichier.
            if any(ord(caractere) < 32 for caractere in texte) or len(texte) > 500:
                return {"error": f"Valeur invalide pour {cle}."}
            erreur = validate_notify_setting(cle, texte)
            if erreur:
                return {"error": erreur}
            erreur = validate_maintenance_setting(cle, texte)
            if erreur:
                return {"error": erreur}
            if cle == adresses.ENV_DOMAINE:
                # Une valeur vide est un choix : elle revient au repli local.
                # Un schema ou un chemin est refuse, pas nettoye en silence.
                erreur = validate_domain_setting(texte)
                if erreur:
                    return {"error": erreur}
                texte = adresses.normaliser_domaine(texte)
            elif cle == modes.ENV_LOCAL_IP:
                if texte and not modes.est_hote_local(texte):
                    return {
                        "error": "Adresse locale invalide : écris une adresse IP locale ou un nom de serveur, jamais un nom de domaine public."
                    }
                texte = modes.normaliser_hote_local(texte)
            elif cle == EXPOSITION_KEY:
                erreur = validate_exposition_setting(texte)
                if erreur:
                    return {"error": erreur}
                texte = texte.lower()
            elif cle == modes.ENV_TLS_HOST:
                erreur = validate_tls_host_setting(texte)
                if erreur:
                    return {"error": erreur}
                texte = texte.lower().rstrip(".")
            elif cle in (modes.ENV_TLS_CERT_FILE, modes.ENV_TLS_KEY_FILE):
                erreur = validate_tls_path_setting(texte)
                if erreur:
                    return {"error": erreur}
            propres[cle] = texte
        if EXPOSITION_KEY in propres:
            # Le mode local n'ecoute que sur la boucle locale du serveur. La
            # valeur est derivee, jamais saisie : elle ne peut pas contredire
            # le mode choisi.
            propres[modes.ENV_BIND_IP] = bind_ip_for_exposition(
                propres[EXPOSITION_KEY]
            )
        if refusees:
            return {"error": "Cles non modifiables : " + ", ".join(refusees) + "."}
        if not propres:
            return {"error": "Aucune valeur a enregistrer."}

        try:
            self._require_connection()
            remote_dir = self._resolve_remote_dir()
        except NonConnecte as exc:
            return {"error": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Impossible de preparer l'ecriture : {exc}"}

        if self._simple_canal_demande(canal) == "beta":
            try:
                etat_canal = self.beta_status()
            except Exception:
                etat_canal = {}
            chemin = self._simple_env_path("beta", etat_canal or {})
        else:
            chemin = self._health_env_path(remote_dir)
        try:
            contenu = self._read_remote_text(chemin)
        except FileNotFoundError:
            return {
                "error": f"{chemin} est absent. Clique sur « Reparer "
                "l'environnement », puis rouvre ce formulaire."
            }
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Lecture impossible : {exc}"}

        lignes = contenu.splitlines()
        vues = set()
        nouvelles = []
        for ligne in lignes:
            depouillee = ligne.strip()
            cle = ""
            if depouillee and not depouillee.startswith("#") and "=" in depouillee:
                cle = depouillee.split("=", 1)[0].strip()
            if cle in propres:
                nouvelles.append(f"{cle}={env_literal(propres[cle])}")
                vues.add(cle)
            else:
                nouvelles.append(ligne)
        for cle, valeur in propres.items():
            if cle not in vues:
                nouvelles.append(f"{cle}={env_literal(valeur)}")

        try:
            self._write_remote_env(chemin, "\n".join(nouvelles) + "\n")
        except ConnexionSSHPerdue as exc:
            return {"error": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"error": f"Ecriture impossible : {exc}"}

        # Relire le fichier : une ecriture acceptee ne prouve pas que la valeur
        # a pris. Un faux « enregistre » ferait croire que les alertes sont
        # pretes alors que le format n'a pas change.
        try:
            relu = parse_env(self._read_remote_text(chemin))
        except ConnexionSSHPerdue as exc:
            return {
                "error": f"Connexion perdue pendant la relecture : {exc.detail}. "
                "Rouvre cette fenetre pour verifier la configuration."
            }
        except Exception as exc:
            return {
                "error": "Configuration ecrite mais relecture impossible : "
                f"{exc}. Rouvre cette fenetre pour verifier la configuration."
            }
        for cle, valeur in propres.items():
            # Une valeur avec apostrophe est stockee echappee : elle n'est pas
            # comparable telle quelle, et l'ecriture est deja verifiee par mise
            # a jour en place des lignes existantes.
            if any(caractere in valeur for caractere in ("'", "\\")):
                continue
            if relu.get(cle, "") != valeur:
                return {
                    "error": (
                        f"{cle} n'a pas ete enregistre : {chemin} contient "
                        f"« {relu.get(cle, '') or 'rien'} » au lieu de « {valeur} ». "
                        "La configuration n'est pas appliquee : verifie les droits "
                        "du fichier, puis relance l'enregistrement."
                    )
                }

        # Les valeurs ne sont jamais journalisees : seules les cles le sont.
        self._log(
            "[health] configuration enregistree : " + ", ".join(sorted(propres))
        )
        return {
            "ok": True,
            "file": chemin,
            "changed": sorted(propres),
            "saved": {cle: relu.get(cle, "") for cle in propres},
        }

    def health_open_url(self, target):
        """Ouvre la page utile dans le navigateur, sans action serveur."""
        cible = (target or "").strip().lower()
        if cible not in self.HEALTH_APP_PORTS:
            return {"error": "Cible inconnue."}
        port, chemin = self.HEALTH_APP_PORTS[cible]
        hote = self._registration_host_for_server()
        if not hote:
            return {
                "error": "Hote du serveur inconnu : reconnecte-toi en SSH, "
                "puis rouvre la page."
            }
        url = f"http://{hote}:{port}{chemin}"
        try:
            webbrowser.open(url)
        except Exception as exc:
            return {"error": f"Ouverture impossible : {exc}"}
        return {"ok": True, "url": url}

    # ─── Carte Outils de l'onglet Entretien ───

    @staticmethod
    def _parse_outils_rapport(sortie):
        """Derniere ligne JSON du module des outils, sinon None."""
        for ligne in reversed((sortie or "").splitlines()):
            texte = ligne.strip()
            if texte.startswith("{") and texte.endswith("}"):
                try:
                    element = json.loads(texte)
                except ValueError:
                    continue
                if isinstance(element, dict):
                    return element
        return None

    def _outils_fiche_seule(self):
        remote_dir = self._resolve_remote_dir()
        env_path = self._health_env_path(remote_dir)
        code, sortie = self._exec_remote_capture(
            f"cat {shlex.quote(env_path)}", timeout_sec=15, log_output=False
        )
        fiche, note = self._health_fiche(
            remote_dir, env_path, sortie if code == 0 else "", force=True
        )
        if not isinstance(fiche, dict):
            return None, "", (
                note
                or "État inconnu : la fiche d'état de l'installation est "
                "absente ou illisible. Clique sur « Rafraîchir » pour la régénérer."
            )
        return fiche, remote_dir, note or ""

    def _outils_preparer_fiche(self):
        fiche, remote_dir, note = self._outils_fiche_seule()
        if fiche is None:
            return None, note
        module = self._ensure_remote_outils_module(remote_dir)
        fiche_path = self._health_fichier(
            remote_dir, modes.FICHIER_FICHE_INSTALLATION
        )
        comptes_path = (
            f"{str(remote_dir).rstrip('/')}/{modes.FICHIER_COMPTES_OUTILS}"
        )
        return {
            "fiche": fiche,
            "remote_dir": remote_dir,
            "module": module,
            "fiche_path": fiche_path,
            "comptes_path": comptes_path,
            "note": note,
        }, ""

    @staticmethod
    def _reponse_outils_inconnu(message, action=""):
        return {
            "ok": False,
            "unknown": True,
            "tools": [],
            "error": message,
            "action": action
            or "Clique sur « Rafraîchir » pour régénérer la fiche d'état.",
        }

    def outils_status(self):
        """Etat des outils declares dans la fiche, lus par le module serveur."""
        if self._is_local_mode():
            return self._reponse_outils_inconnu(
                "Les outils de diagnostic se lisent en mode Serveur SSH.",
                "Connecte-toi au serveur, puis rafraîchis la carte.",
            )
        try:
            self._require_connection()
            prep, erreur = self._outils_preparer_fiche()
            if prep is None:
                return self._reponse_outils_inconnu(erreur)
            commande = (
                f"python3 {shlex.quote(prep['module'])} status "
                f"--fiche {shlex.quote(prep['fiche_path'])} "
                f"--comptes {shlex.quote(prep['comptes_path'])}"
            )
            _code, sortie = self._exec_remote_capture(
                commande, timeout_sec=60, log_output=False
            )
            rapport = self._parse_outils_rapport(sortie)
            if not isinstance(rapport, dict):
                return self._reponse_outils_inconnu(
                    "État inconnu : le module des outils n'a pas répondu "
                    "correctement. Aucun outil n'est déclaré en panne.",
                    "Clique sur « Rafraîchir » pour réessayer.",
                )
            if prep.get("note"):
                rapport["fiche_note"] = prep["note"]
            return rapport
        except NonConnecte as exc:
            return self._reponse_outils_inconnu(
                str(exc), "Connecte-toi au serveur, puis rafraîchis la carte."
            )
        except ConnexionSSHPerdue as exc:
            return self._reponse_outils_inconnu(
                f"Connexion perdue : {exc.detail}",
                "Reconnecte-toi, puis rafraîchis la carte.",
            )
        except Exception as exc:
            return self._reponse_outils_inconnu(
                f"État inconnu : lecture des outils impossible ({exc}).",
                "Clique sur « Rafraîchir » pour réessayer.",
            )

    def _outils_action(self, outil_id, action, timeout_sec=180):
        identifiant = str(outil_id or "").strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", identifiant) or action not in (
            "restart",
            "backup",
            "reset-password",
        ):
            return {
                "ok": False,
                "message": "Action ou outil inconnu.",
                "action": "Rafraîchis la liste des outils.",
            }
        if self._is_local_mode():
            return {
                "ok": False,
                "message": "Les outils se pilotent en mode Serveur SSH.",
                "action": "Connecte-toi au serveur, puis réessaie.",
            }
        try:
            self._require_connection()
            prep, erreur = self._outils_preparer_fiche()
            if prep is None:
                return {
                    "ok": False,
                    "message": erreur,
                    "action": "Clique sur « Rafraîchir » pour régénérer la fiche d'état.",
                }
            outils = prep["fiche"].get("outils")
            if not any(
                isinstance(outil, dict)
                and str(outil.get("id") or "") == identifiant
                for outil in (outils if isinstance(outils, list) else [])
            ):
                return {
                    "ok": False,
                    "message": "Outil absent de la fiche d'état.",
                    "action": "Rafraîchis la liste des outils.",
                }
            commande = (
                f"python3 {shlex.quote(prep['module'])} {action} "
                f"--fiche {shlex.quote(prep['fiche_path'])} "
                f"--outil {shlex.quote(identifiant)}"
            )
            if action == "reset-password":
                commande += f" --comptes {shlex.quote(prep['comptes_path'])}"
            _code, sortie = self._exec_remote_capture(
                commande, timeout_sec=timeout_sec, log_output=False
            )
            rapport = self._parse_outils_rapport(sortie)
            if not isinstance(rapport, dict):
                return {
                    "ok": False,
                    "message": "L'outil n'a pas répondu.",
                    "action": "Vérifie la connexion, puis réessaie.",
                }
            rapport.pop("password", None)
            return rapport
        except NonConnecte as exc:
            return {"ok": False, "message": str(exc), "action": "Reconnecte-toi, puis réessaie."}
        except ConnexionSSHPerdue as exc:
            return {
                "ok": False,
                "message": f"Connexion perdue : {exc.detail}",
                "action": "Reconnecte-toi, puis réessaie.",
            }
        except Exception as exc:
            return {
                "ok": False,
                "message": f"Action impossible : {exc}",
                "action": "Vérifie la connexion, puis réessaie.",
            }

    def outils_restart(self, outil_id):
        return self._outils_action(outil_id, "restart", timeout_sec=180)

    def outils_backup(self, outil_id):
        return self._outils_action(outil_id, "backup", timeout_sec=300)

    def outils_reset_password(self, outil_id):
        return self._outils_action(outil_id, "reset-password", timeout_sec=300)

    def outils_credentials(self, outil_id):
        """Compte et mot de passe d'un outil, lus a la demande (jamais journalises)."""
        identifiant = str(outil_id or "").strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", identifiant):
            return {"ok": False, "message": "Outil inconnu."}
        if self._is_local_mode():
            return {
                "ok": False,
                "message": "Les outils de diagnostic se lisent en mode Serveur SSH.",
            }
        try:
            self._require_connection()
            prep, erreur = self._outils_preparer_fiche()
            if prep is None:
                return {"ok": False, "message": erreur}
            outils_fiche = prep["fiche"].get("outils")
            outil = next(
                (
                    element
                    for element in (outils_fiche if isinstance(outils_fiche, list) else [])
                    if isinstance(element, dict)
                    and str(element.get("id") or "") == identifiant
                ),
                None,
            )
            if outil is None:
                return {"ok": False, "message": "Outil absent de la fiche d'état."}
            commande = (
                f"python3 {shlex.quote(prep['module'])} credentials "
                f"--comptes {shlex.quote(prep['comptes_path'])} "
                f"--outil {shlex.quote(identifiant)}"
            )
            _code, sortie = self._exec_remote_capture(
                commande, timeout_sec=30, log_output=False
            )
            rapport = self._parse_outils_rapport(sortie)
            if not isinstance(rapport, dict):
                return {"ok": False, "message": "L'outil n'a pas répondu."}
            if not rapport.get("ok"):
                return rapport
            url = self._outils_url_publique(
                outil.get("local_url")
            ) or str(outil.get("local_url") or "")
            return {
                "ok": True,
                "outil": identifiant,
                "label": outil.get("label") or identifiant,
                "url": url,
                "identifiant": rapport.get("identifiant") or "",
                "mot_de_passe": rapport.get("mot_de_passe") or "",
                "cree_le": rapport.get("cree_le") or "",
                "note": rapport.get("note") or "",
            }
        except NonConnecte as exc:
            return {"ok": False, "message": str(exc)}
        except ConnexionSSHPerdue as exc:
            return {"ok": False, "message": f"Connexion perdue : {exc.detail}"}
        except Exception as exc:
            return {"ok": False, "message": f"Lecture des identifiants impossible : {exc}"}

    def _outils_outil_fiche(self, outil_id):
        identifiant = str(outil_id or "").strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", identifiant):
            return None, "Outil inconnu."
        try:
            self._require_connection()
            fiche, _remote_dir, note = self._outils_fiche_seule()
        except NonConnecte as exc:
            return None, str(exc)
        except ConnexionSSHPerdue as exc:
            return None, f"Connexion perdue : {exc.detail}"
        except Exception as exc:
            return None, f"Lecture de la fiche impossible : {exc}"
        if not isinstance(fiche, dict):
            return None, note
        for outil in fiche.get("outils") or []:
            if isinstance(outil, dict) and str(outil.get("id") or "") == identifiant:
                return {"fiche": fiche, "outil": outil}, ""
        return None, "Outil absent de la fiche d'état."

    def _outils_url_publique(self, url_locale):
        texte = str(url_locale or "").strip()
        hote = self._registration_host_for_server()
        if not texte or not hote:
            return ""
        try:
            morceaux = urlsplit(texte)
            port = morceaux.port
        except ValueError:
            return ""
        if morceaux.scheme not in ("http", "https") or not morceaux.hostname:
            return ""
        hote_url = f"[{hote}]" if ":" in hote and not hote.startswith("[") else hote
        netloc = hote_url + (f":{port}" if port else "")
        return urlunsplit(
            (
                morceaux.scheme,
                netloc,
                morceaux.path or "/",
                morceaux.query,
                morceaux.fragment,
            )
        )

    def outils_open_url(self, outil_id):
        """Ouvre la page de l'outil, a l'adresse lue dans la fiche."""
        entree, erreur = self._outils_outil_fiche(outil_id)
        if entree is None:
            return {"ok": False, "error": erreur}
        outil = entree["outil"]
        url = self._outils_url_publique(outil.get("local_url"))
        if not url:
            if not str(outil.get("local_url") or "").strip():
                return {"ok": False, "error": "Cet outil n'a pas de page web."}
            return {
                "ok": False,
                "error": "Adresse du serveur inconnue : reconnecte-toi en SSH, puis réessaie.",
            }
        try:
            webbrowser.open(url)
        except Exception as exc:
            return {"ok": False, "error": f"Ouverture impossible : {exc}"}
        return {"ok": True, "url": url}

    def outils_open_logs(self, outil_id):
        """Ouvre les journaux de l'outil dans le lecteur declare dans la fiche."""
        entree, erreur = self._outils_outil_fiche(outil_id)
        if entree is None:
            return {"ok": False, "error": erreur}
        fiche = entree["fiche"]
        outil = entree["outil"]
        journal = next(
            (
                element
                for element in (fiche.get("outils") or [])
                if isinstance(element, dict) and element.get("logs_viewer") is True
            ),
            None,
        )
        if not isinstance(journal, dict) or not str(
            journal.get("local_url") or ""
        ).strip():
            return {
                "ok": False,
                "error": "Aucun lecteur de journaux n'est déclaré dans la fiche d'état.",
            }
        conteneurs = [str(nom) for nom in (outil.get("containers") or [])]
        cible = str(outil.get("log_container") or (conteneurs[0] if conteneurs else ""))
        if cible not in conteneurs:
            return {
                "ok": False,
                "error": "Conteneur de journaux absent de la fiche pour cet outil.",
            }
        try:
            base = urlsplit(str(journal.get("local_url") or "").strip())
        except ValueError:
            base = None
        if base is None or base.scheme not in ("http", "https") or not base.hostname:
            return {
                "ok": False,
                "error": "URL du lecteur de journaux invalide dans la fiche d'état.",
            }
        chemin = (base.path.rstrip("/") if base.path else "") + "/show"
        url_locale = urlunsplit(
            (base.scheme, base.netloc, chemin, f"name={quote(cible, safe='')}", "")
        )
        url = self._outils_url_publique(url_locale)
        if not url:
            return {
                "ok": False,
                "error": "Adresse du serveur inconnue : reconnecte-toi en SSH, puis réessaie.",
            }
        try:
            webbrowser.open(url)
        except Exception as exc:
            return {"ok": False, "error": f"Ouverture impossible : {exc}"}
        return {"ok": True, "url": url}


GUI_CLOSE_DISCONNECT_TIMEOUT = 1.0


def quitter_gui(backend):
    """Ferme la fenetre et le processus, meme si la deconnexion SSH bloque."""
    backend._closing = True
    try:
        fermeture = threading.Thread(
            target=backend.disconnect_ssh,
            kwargs={"silent": True},
            daemon=True,
        )
        fermeture.start()
        fermeture.join(timeout=GUI_CLOSE_DISCONNECT_TIMEOUT)
    finally:
        # Eel appelle ce rappel dans une greenlet : sys.exit() n'arrete que
        # la greenlet, pas Python. os._exit ferme vraiment le processus,
        # donc PowerShell rend la main et la console du raccourci se ferme.
        os._exit(0)


def message_paquet_absent(nom, libelle, contexte="Le lanceur FabLab Suite n'a pas pu demarrer"):
    """Message clair quand une dependance du lanceur n'a pas pu etre chargee."""
    detail = _ERREURS_PAQUETS.get(nom, "")
    morceaux = [f"{contexte} : {libelle} est introuvable."]
    if detail:
        morceaux.append("Detail de l'installation :")
        morceaux.append(detail)
    morceaux.append(
        "Que faire : verifie que le PC est connecte a Internet, puis relance "
        "le raccourci FabLab Suite. Si le message reste, montre ce texte a la "
        "personne qui installe la suite."
    )
    return "\n".join(morceaux)


def main():
    if eel is None:
        print(message_paquet_absent("eel", "le composant d'interface Eel"))
        sys.exit(1)

    if "--pull-backup" in sys.argv:
        # Entree silencieuse de la tache planifiee Windows : aucune fenetre,
        # aucune traceback a l'ecran, un code de sortie exploitable.
        backend = FabSuiteBackend()
        sys.exit(backend.pull_backup_cli())

    if not acquerir_instance_unique():
        print("[INFO] Le centre de controle FabLab Suite est deja ouvert.")
        return

    web_dir = str(Path(__file__).resolve().parent / "web")
    eel.init(web_dir)

    backend = FabSuiteBackend()

    def on_close(page, sockets):
        quitter_gui(backend)

    try:
        eel.start("index.html", size=(1200, 900), mode="edge",
                  close_callback=on_close, port=0)
    except EnvironmentError:
        try:
            eel.start("index.html", size=(1200, 900), mode="default",
                      close_callback=on_close, port=0)
        except Exception as exc:
            print(f"Cannot open browser: {exc}")
            print("Install Microsoft Edge or Google Chrome.")
            sys.exit(1)


if __name__ == "__main__":
    main()
