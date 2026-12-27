"""Source unique des modes de connexion et d'exposition de la FabLab Suite.

Un seul endroit calcule, pour chaque combinaison :

- version : ``stable`` ou ``beta`` (les ports beta valent ceux du stable + 100) ;
- exposition : ``local-only``, ``local``, ``https-local`` ou ``domaine`` ;
- connexion : ``local`` (compte admin local) ou ``sso`` (Keycloak/OIDC).

Le resultat contient l'hote des applications, l'emetteur Keycloak attendu,
les URL de retour OIDC, les ports, et les valeurs a ecrire dans
l'environnement de la version active. Le GUI, l'ecriture des environnements,
la configuration Keycloak et la bascule stable <-> beta lisent tous ce
module : aucune adresse, URL, port ou nom d'hote n'est recalcule ailleurs.

Regles de coherence :

- l'hote des applications et l'URL de retour OIDC derivent du meme calcul :
  l'URL de retour est toujours ``<adresse de l'application>/oidc/callback`` ;
- en mode ``domaine``, les adresses sont ``https://<app>.<domaine>`` sans
  port local, et l'emetteur attendu est
  ``https://keycloak.<domaine>/realms/<realm>`` ;
- en mode ``https-local``, les adresses et les retours OIDC utilisent
  ``https://<hote local>:<port TLS>`` (certificat local, jamais un nom public) ;
- en SSO, un emetteur public deja configure (par exemple
  ``https://keycloak.mawheart.fr/realms/fabsuite``) reste tel quel, meme en
  mode reseau HTTP ou HTTPS local : il n'est jamais remplace par un hote local ;
- ``FABSUITE_LOCAL_IP`` ne recoit jamais un domaine public ;
- un domaine public n'est jamais combine avec un port local, ni une IP locale
  avec un nom public.

Aucune dependance hors bibliotheque standard : le module est envoye avec le
GUI, le helper, Keycloak et la bascule.
"""

from __future__ import annotations

import ipaddress
import re
import urllib.parse

try:
    import fabsuite_adresses as adresses
except ImportError:  # pragma: no cover - module lance seul
    adresses = None

VERSIONS = ("stable", "beta")
EXPOSITIONS = ("local-only", "local", "https-local", "domaine")
CONNEXIONS = ("local", "sso")

EXPOSITION_KEY = "FABSUITE_EXPOSITION"
ENV_DOMAINE = "FABSUITE_DOMAINE"
ENV_DOMAINE_LEGACY = "TLS_DOMAIN"
ENV_TLS_HOST = "TLS_HOST"
ENV_BIND_IP = "FABSUITE_BIND_IP"
ENV_LOCAL_IP = "FABSUITE_LOCAL_IP"
ENV_OIDC_ENABLED = "FABSUITE_OIDC_ENABLED"
ENV_OIDC_ISSUER = "FABSUITE_OIDC_ISSUER"
ENV_KEYCLOAK_PORT = "KEYCLOAK_PORT"
ENV_KEYCLOAK_REALM = "KEYCLOAK_REALM"

EXPOSITION_LABELS = {
    "local-only": "Local (serveur seulement)",
    "local": "Réseau local (HTTP)",
    "https-local": "HTTPS local (certificat maison)",
    "domaine": "Nom de domaine",
}

KEYCLOAK_PORT_DEFAUT = "8080"
KEYCLOAK_REALM_DEFAUT = "fabsuite"
CHEMIN_RETOUR_OIDC = getattr(adresses, "CHEMIN_RETOUR_OIDC", "/oidc/callback")
PORT_OFFSET_BETA = 100
# Version du manifeste du secours hors ligne du lanceur Windows. Doit rester
# identique a `$cacheSchemaVersion` dans `run_fabsuite_ssh.ps1` (verifie par
# les tests). L'interface en ligne est toujours retéléchargée dans un dossier
# temporaire, sans cache persistant.
CACHE_SCHEMA_LANCEUR = 70
SCHEMA_HTTP = "http"
SCHEMA_HTTPS = "https"
LOOPBACK = "127.0.0.1"
LOOPBACK_V6 = "::1"
BIND_ALL = "0.0.0.0"
HOST_LOCAL_DEFAUT = "localhost"

# Noms techniques partages par le lanceur, ses scripts et ses modules.
FICHIER_COMPOSE = "docker-compose.yml"
FICHIER_COMPOSE_KEYCLOAK = "docker-compose.keycloak.yml"
FICHIER_ENV = "fabsuite-ubuntu.env"
FICHIER_ENV_BETA = ".env"
FICHIER_MARQUEUR_CANAL = "fabsuite-active-channel"
FICHIER_FICHE_INSTALLATION = "fabsuite-install-state.json"
FICHIER_OUTILS = "outils.json"
FICHIER_COMPTES_OUTILS = "outils-entretien.json"
SCRIPT_FICHE = "fabsuite_fiche.py"
SCRIPT_OUTILS = "fabsuite_outils.py"
FICHIER_ENV_EXEMPLE = "fabsuite-ubuntu.env.example"
SCRIPT_HELPER = "fabsuite-ubuntu.sh"
SCRIPT_BETA = "fabsuite_beta.sh"
SCRIPT_LANCEUR = "run_fabsuite_ssh.ps1"
SCRIPT_GUI = "fabsuite_ssh_gui.py"
SCRIPT_ADRESSES = "fabsuite_adresses.py"
SCRIPT_MODES = "fabsuite_modes.py"
SCRIPT_BASCULE = "fabsuite_bascule.py"
# Le module fiche est envoye avec la bascule et le controle de demarrage.
SCRIPT_DEMARRAGE = "fabsuite_demarrage.py"
SCRIPT_KEYCLOAK = "fabsuite_keycloak.py"
SCRIPT_ADMIN = "suite_admin.py"
SCRIPT_BACKUP = "suite_backup.py"
SCRIPT_ENTRETIEN = "suite_entretien.py"
SCRIPT_TLS = "fabsuite_tls.py"
DOSSIER_DISTANT_DEFAUT = "~/fabsuite-installer"
DOSSIER_INSTALLATEUR = "fabsuite-installer"
DOSSIER_STABLE_NOM = "fablab-suite"
DOSSIER_BETA_NOM = "fablab-suite-beta"
DEPOT_GITHUB = "fablabloritz-coder/Fablab-Suite"
DEPOT_GIT_URL = f"https://github.com/{DEPOT_GITHUB}.git"
LAUNCHER_RAW_BASE = f"https://raw.githubusercontent.com/{DEPOT_GITHUB}"
SERVICE_BACKUP = "fabsuite-backup.service"
SERVICE_VERIFY = "fabsuite-verify.service"
TLS_PORT_ENV_PREFIX = "TLS_PORT_"
# Projet Compose et marques techniques de la suite : un seul endroit pour
# reconnaitre l'installation stable et la beta (conteneurs, images, dossiers).
PROJET_STABLE = "fabsuite"
CONTAINER_ADMIN_AGENT = "fabsuite-admin-agent"
CONTAINER_ADMIN_AGENT_BETA = "fabsuite-admin-agent-beta"
CONTAINER_KEYCLOAK = "fabsuite-keycloak"
CONTAINER_KEYCLOAK_DB = "fabsuite-keycloak-db"
CONTAINER_BETA_SUFFIX = "-beta"
DOSSIER_BACKUP = "backup-fabsuite"
DOSSIER_BACKUP_BETA = "backup-fabsuite-beta"
DOSSIER_RESTORE = "restore-fabsuite"
DOSSIER_RESTORE_BETA = "restore-fabsuite-beta"
MARQUES_SUITE = tuple(
    dict.fromkeys(
        (
            PROJET_STABLE,
            DOSSIER_STABLE_NOM.lower(),
            DOSSIER_BETA_NOM.lower(),
        )
    )
)
# Port d'administration de Nginx Proxy Manager, routeur du domaine installe
# hors de la suite. Surchargeable par FABSUITE_NPM_ADMIN_PORT s'il a ete change.
PORT_ADMIN_NPM = 81
ENV_NPM_ADMIN_PORT = "FABSUITE_NPM_ADMIN_PORT"
SOCKETS_DOCKER = (
    "unix:///run/snap.docker/docker.sock",
    "unix:///var/snap/docker/current/run/docker.sock",
    "unix:///var/run/docker.sock",
    "unix:///run/docker.sock",
)
SOCKET_DOCKER_DEFAUT = "unix:///var/run/docker.sock"

# Resultat du cache d'adresse publique du mode simple : duree de validite
# (secondes) avant de relire, et affichage associe.
CACHE_ADRESSE_PUBLIQUE_SECONDES = 60

# Identifiants techniques du poste, du serveur et du lanceur Windows : un seul
# endroit a changer, verifie par les tests de synchronisation du GUI.
GUI_MUTEX_NAME = r"Local\FabLabSuiteGui"
DOSSIER_CACHE_LANCEUR = "FabSuite"
SOUS_DOSSIER_SECOURS_LANCEUR = "secours-hors-ligne"
DOSSIER_ICONE_LOCAL = "FabLabSuite"
MANIFESTE_SECOURS_LANCEUR = "secours.json"
FICHIER_CONFIG_GUI = ".fabsuite_ssh_gui.json"
FICHIER_INDEX_WEB = "web/index.html"
FICHIER_APP_JS = "web/js/app.js"
RACCOURCI_BUREAU_NOM = "FabLab Suite.lnk"
RACCOURCI_BARRE_TACHES_DOSSIER = r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"
RACCOURCI_MENU_DEMARRER_DOSSIER = r"Microsoft\Windows\Start Menu\Programs"
ICONE_FABSUITE_NOM = "fabsuite.ico"
CLE_SSH_NOM = "fabsuite_ed25519"
DOSSIER_BACKUP_HORS_SITE = "backup-fabsuite"
HEURE_COPIE_HORS_SITE_DEFAUT = "12:30"
CHEMIN_CERT_LOCAL = "/etc/caddy/custom/cert.pem"
CHEMIN_KEY_LOCAL = "/etc/caddy/custom/key.pem"
SCRIPT_COMPTOIR_ADMIN = "comptoir_admin.py"
DOSSIER_COMPTOIR = "comptoir"
CHEMIN_ACTIVATION_POSTE = "/fabsuite/poste/activer?poste="
PORT_HTTP_DEFAUT = 80
PORT_HTTPS_DEFAUT = 443
ENV_LOCAL_WORKSPACE = "FABSUITE_LOCAL_WORKSPACE"
ENV_LAUNCH_CHANNEL = "FABSUITE_LAUNCH_CHANNEL"
ENV_LAUNCH_SOURCE = "FABSUITE_LAUNCH_SOURCE"
ENV_LAUNCH_VERSION = "FABSUITE_LAUNCH_VERSION"
ENV_COMPTOIR_DIR = "FABSUITE_COMPTOIR_DIR"
ENV_UPDATE_ALLOW_UNVERIFIED_BACKUP = "FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP"
ENV_TLS_CERT_FILE = "TLS_CERT_FILE"
ENV_TLS_KEY_FILE = "TLS_KEY_FILE"
ENV_TLS_HTTP_PORT = "TLS_HTTP_PORT"
ENV_TLS_HTTPS_PORT = "TLS_HTTPS_PORT"
# Marqueur commun des cinq comptes de secours (voir suite_admin.py).
SUITE_ADMIN_CAPACITES = "compte-secours-v2"

# Registre unique des cinq applications. Les libelles ``label`` sont ceux
# affiches a un humain dans le GUI et la bascule (FabTrack partout) ;
# ``dossier`` garde le nom technique du dossier du depot, jamais affiche.
# ``label_keycloak`` reste un alias historique du libelle affiche.
APPS = (
    {
        "id": "fabhome",
        "label": "FabHome",
        "dossier": "FabHome",
        "label_keycloak": "FabHome",
        "sous_domaine": "fabhome",
        "env_prefix": "FABHOME",
        "port_key": "FABHOME_PORT",
        "port": 3001,
        "tls_port": 3443,
    },
    {
        "id": "fabtrack",
        "label": "FabTrack",
        "dossier": "Fabtrack",
        "label_keycloak": "FabTrack",
        "sous_domaine": "fabtrack",
        "env_prefix": "FABTRACK",
        "port_key": "FABTRACK_PORT",
        "port": 5555,
        "tls_port": 3444,
    },
    {
        "id": "pretgo",
        "label": "PretGo",
        "dossier": "PretGo",
        "label_keycloak": "PretGo",
        "sous_domaine": "pretgo",
        "env_prefix": "PRETGO",
        "port_key": "PRETGO_PORT",
        "port": 5000,
        "tls_port": 3445,
    },
    {
        "id": "fabboard",
        "label": "FabBoard",
        "dossier": "FabBoard",
        "label_keycloak": "FabBoard",
        "sous_domaine": "fabboard",
        "env_prefix": "FABBOARD",
        "port_key": "FABBOARD_PORT",
        "port": 5580,
        "tls_port": 3446,
    },
    {
        "id": "fabinventory",
        "label": "FabInventory",
        "dossier": "FabInventory",
        "label_keycloak": "FabInventory",
        "sous_domaine": "fabinventory",
        "env_prefix": "FABINVENTORY",
        "port_key": "FABINVENTORY_PORT",
        "port": 5590,
        "tls_port": 3447,
    },
)

APP_IDS = tuple(app["id"] for app in APPS)
APP_LABELS = {app["id"]: app["label"] for app in APPS}
APP_LABELS_KEYCLOAK = {app["id"]: app["label_keycloak"] for app in APPS}
NOMS_APPLICATIONS = dict(APP_LABELS_KEYCLOAK)
APPS_BRANCHEES = APP_IDS
APPS_ENV_PREFIXES = {app["id"]: app["env_prefix"] for app in APPS}
APP_PORTS = tuple(
    (app["id"], app["port_key"], str(app["port"])) for app in APPS
)
PORTS_STABLES = {app["port_key"]: app["port"] for app in APPS}
PORTS_TLS = {app["id"]: app["tls_port"] for app in APPS}
PORTS_PAR_APP = {app["id"]: (app["port_key"], app["port"]) for app in APPS}
SOUS_DOMAINES = tuple((app["id"], app["sous_domaine"]) for app in APPS)
APP_DOSSIERS = {app["id"]: app["dossier"] for app in APPS}
APP_VERSION_FILES = {
    "fabhome": "FabHome/routes/__init__.py",
    "fabtrack": "Fabtrack/routes/__init__.py",
    "pretgo": "PretGo/routes/__init__.py",
    "fabboard": "FabBoard/routes/__init__.py",
    "fabinventory": "FabInventory/FabInventory/app.py",
}
APP_SCHEMA_FILES = {
    "fabhome": ("FabHome", "FabHome/models.py", r"FABHOME_SCHEMA_VERSION\s*=\s*(\d+)"),
    "fabtrack": ("Fabtrack", "Fabtrack/models.py", r"FABTRACK_SCHEMA_VERSION\s*=\s*(\d+)"),
    "pretgo": ("PretGo", "PretGo/database.py", r"PRETGO_SCHEMA_VERSION\s*=\s*(\d+)"),
    "fabboard": ("FabBoard", "FabBoard/models.py", r"FABBOARD_SCHEMA_VERSION\s*=\s*(\d+)"),
    "fabinventory": ("FabInventory", "FabInventory/FabInventory/app.py", r"(?m)^SCHEMA_VERSION\s*=\s*(\d+)"),
}
# Cle d'environnement du dossier de donnees, dossier d'app, defaut, base connue.
APP_DONNEES = (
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
APP_DATA_PATHS = {
    cle: (dossier, defaut) for cle, dossier, defaut, _base in APP_DONNEES
}
APP_MEMORY_KEYS = {
    app["id"]: f"{app['env_prefix']}_MEM_LIMIT" for app in APPS
}
APP_JOURNAUX_DEFAUT = APP_LABELS["fabtrack"]
PAGES_SANTE_APP = {
    "fabhome": "/",
    "pretgo": "/admin/reglages",
}
CHEMIN_SANTE_SUITE = "/api/fabsuite/health"
CHEMIN_SANTE_APP = "/api/health"
# FabInventory exige une session admin sur ses API d'inventaire et sur
# /api/fabsuite/health (401 sans session). Son manifeste est public depuis la
# v2.25.1 pour la decouverte FabHome ; la page de connexion, publique, sert de
# sonde de demarrage (meme choix que smoke_test_apps.py et le healthcheck Docker).
SONDES_PUBLIQUES = {"fabinventory": "/admin/login"}
CHEMIN_SOURCES_APPS = "/api/suite/apps"
CHEMIN_MANIFESTE_SUITE = "/api/fabsuite/manifest"
APPS_POSTE = ("fabtrack", "pretgo")


def plage_ports_tls() -> str:
    """Plage lisible des ports TLS des applications, derivee du registre."""
    ports = sorted(PORTS_TLS.values())
    return f"{ports[0]} à {ports[-1]}"

_LIBELLE_DNS = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_SUFFIXES_LOCAUX = (".local", ".lan", ".home", ".internal", ".localdomain")
_TLD_PUBLICS = {
    "com", "org", "net", "edu", "gov", "mil", "int", "info", "biz",
    "name", "pro", "aero", "coop", "museum", "io", "dev", "app", "xyz",
    "online", "site", "tech", "cloud", "example", "test", "invalid",
}


def _texte(valeur) -> str:
    return str(valeur if valeur is not None else "").strip()


def app_par_nom(valeur):
    """Application du registre designee par son id, son libelle ou son dossier."""
    cle = _texte(valeur).casefold()
    if not cle:
        return None
    for app in APPS:
        if cle in (
            app["id"].casefold(),
            app["label"].casefold(),
            app["dossier"].casefold(),
        ):
            return app
    return None


def libelle_app(valeur) -> str:
    """Libelle humain d'une application, ou chaine vide si inconnue."""
    app = app_par_nom(valeur)
    return app["label"] if app else ""


def dossier_app(valeur) -> str:
    """Dossier technique d'une application, ou chaine vide si inconnue."""
    app = app_par_nom(valeur)
    return app["dossier"] if app else ""


def _vrai(valeur) -> bool:
    return _texte(valeur).lower() in ("1", "true", "yes", "on", "oui")


def normaliser_version(version) -> str:
    texte = _texte(version).lower()
    return "beta" if texte == "beta" else "stable"


def normaliser_domaine(valeur) -> str:
    """Domaine nu et valide, ou chaine vide."""
    if adresses is not None:
        return adresses.normaliser_domaine(valeur)
    texte = _texte(valeur).lower()
    if "://" in texte:
        texte = texte.split("://", 1)[1]
    for separateur in ("/", "?", "#", ":"):
        texte = texte.split(separateur, 1)[0]
    texte = texte.rstrip(".")
    if not texte or len(texte) > 253:
        return ""
    libelles = texte.split(".")
    if len(libelles) < 2 or all(l.isdigit() for l in libelles):
        return ""
    if not all(_LIBELLE_DNS.match(libelle) for libelle in libelles):
        return ""
    return texte


def erreur_domaine(valeur) -> str:
    if adresses is not None:
        return adresses.erreur_domaine(valeur)
    texte = _texte(valeur)
    if not texte:
        return ""
    if "://" in texte:
        return (
            "Retire http:// ou https:// : écris seulement le nom de domaine, "
            "par exemple mawheart.fr."
        )
    if any(c.isspace() for c in texte):
        return "Retire les espaces : un nom de domaine n'en contient pas."
    if "/" in texte:
        return "Retire le / : écris seulement le nom de domaine, sans chemin."
    if ":" in texte:
        return "Retire le port : écris seulement le nom de domaine, sans « : »."
    if not normaliser_domaine(texte):
        return (
            "Nom de domaine invalide. Utilise des lettres, des chiffres et des "
            "traits d'union, avec au moins un point (par exemple mawheart.fr)."
        )
    return ""


def est_loopback(hote) -> bool:
    texte = _texte(hote).lower().rstrip(".")
    if texte.startswith("[") and texte.endswith("]"):
        texte = texte[1:-1]
    return texte in (HOST_LOCAL_DEFAUT, LOOPBACK, LOOPBACK_V6)


def est_adresse_ip(hote) -> bool:
    texte = _texte(hote)
    if texte.startswith("[") and texte.endswith("]"):
        texte = texte[1:-1]
    try:
        ipaddress.ip_address(texte)
        return True
    except ValueError:
        return False


def est_hote_local(hote) -> bool:
    """Vrai si l'hote designe la machine locale, jamais un domaine public."""
    texte = _texte(hote).lower().rstrip(".")
    if not texte or "://" in texte or any(c.isspace() for c in texte):
        return False
    if "/" in texte or "\\" in texte:
        return False
    if est_loopback(texte):
        return True
    if est_adresse_ip(texte):
        return True
    if ":" in texte:
        return False
    if "." not in texte:
        return True
    if texte.endswith(_SUFFIXES_LOCAUX):
        return True
    tld = texte.rsplit(".", 1)[-1]
    # Un suffixe a deux lettres est un pays (fr, be, ch...), donc public.
    # Les suffixes locaux ci-dessus sont deja acceptes.
    if len(tld) == 2 or tld in _TLD_PUBLICS:
        return False
    return bool(_LIBELLE_DNS.match(texte.replace(".", "-")))



def normaliser_hote_local(hote) -> str:
    texte = _texte(hote).lower().rstrip(".")
    if not texte or not est_hote_local(texte):
        return ""
    return texte


def hote_pour_url(hote) -> str:
    """Hote pret pour une URL (IPv6 entre crochets)."""
    texte = _texte(hote)
    if ":" in texte and not (texte.startswith("[") and texte.endswith("]")):
        return f"[{texte}]"
    return texte


def sous_domaine_public(app_id, domaine) -> str:
    if adresses is not None:
        return adresses.domaine_app(app_id, domaine)
    base = normaliser_domaine(domaine)
    sous = dict(SOUS_DOMAINES).get(str(app_id or "").strip().lower(), "")
    if not base or not sous:
        return ""
    return f"{sous}.{base}"


def url_publique_app(app_id, domaine) -> str:
    if adresses is not None:
        return adresses.url_app(app_id, domaine)
    nom = sous_domaine_public(app_id, domaine)
    return f"{SCHEMA_HTTPS}://{nom}" if nom else ""


def url_retour_publique(app_id, domaine, chemin=CHEMIN_RETOUR_OIDC) -> str:
    if adresses is not None:
        return adresses.url_retour_oidc(app_id, domaine, chemin)
    base = url_publique_app(app_id, domaine)
    if not base:
        return ""
    return base + ("/" + str(chemin or "").lstrip("/") if chemin else "")


def domaine_public(env) -> str:
    env = env or {}
    return _texte(env.get(ENV_DOMAINE) or env.get(ENV_DOMAINE_LEGACY))


def normaliser_domaine_env(env) -> tuple[str, str]:
    """(domaine normalise, valeur brute) lus dans l'environnement."""
    brut = domaine_public(env)
    return normaliser_domaine(brut), brut


def url_keycloak_public(env) -> str:
    domaine, _ = normaliser_domaine_env(env)
    return f"{SCHEMA_HTTPS}://keycloak.{domaine}" if domaine else ""


def hostname_public_keycloak(env) -> str:
    return url_keycloak_public(env)


def bind_ip_for_exposition(exposition) -> str:
    mode = _texte(exposition).lower()
    return LOOPBACK if mode == "local-only" else BIND_ALL


def valider_exposition(valeur) -> str:
    if _texte(valeur).lower() in EXPOSITIONS:
        return ""
    return (
        "Mode d'exposition inconnu : choisis « Local (serveur seulement) », "
        "« Réseau local (HTTP) », « HTTPS local (certificat maison) » ou "
        "« Nom de domaine »."
    )


def deduce_exposition(env) -> tuple[str, bool]:
    """Mode d'exposition lu dans l'environnement, ou deduit du domaine."""
    env = env or {}
    valeur = _texte(env.get(EXPOSITION_KEY)).lower()
    if valeur in EXPOSITIONS:
        return valeur, True
    if domaine_public(env):
        return "domaine", False
    return "local", False


def ports_apps(env=None, version=None) -> dict[str, int]:
    """Ports HTTP des applications : valeur de l'environnement ou defaut.

    En beta, les cles absentes prennent le port stable + 100. Une cle presente
    (par exemple 3101 dans le .env beta) est gardee telle quelle.
    """
    env = env or {}
    version = normaliser_version(
        version if version is not None else env.get("FABSUITE_CHANNEL", "stable")
    )
    decalage = PORT_OFFSET_BETA if version == "beta" else 0
    ports = {}
    for app in APPS:
        brut = _texte(env.get(app["port_key"]))
        try:
            port = int(brut)
        except (TypeError, ValueError):
            port = app["port"] + decalage
        if port <= 0 or port > 65535:
            port = app["port"] + decalage
        ports[app["id"]] = port
    return ports


def ports_env_cles(env=None, version=None) -> dict[str, int]:
    """Ports HTTP indexes par cle d'environnement (FABHOME_PORT, ...)."""
    env = env or {}
    ports = ports_apps(env, version=version)
    return {app["port_key"]: ports[app["id"]] for app in APPS}


def beta_ports_depuis_stable(env_stable) -> dict[str, int]:
    """Ports beta : port stable + 100, avec repli sur le defaut + 100."""
    base = ports_apps(env_stable or {}, version="stable")
    resultat = {}
    for app in APPS:
        port = base[app["id"]] + PORT_OFFSET_BETA
        if port > 65535:
            port = app["port"] + PORT_OFFSET_BETA
        resultat[app["port_key"]] = port
    return resultat


def url_app_locale(env, app_id, hote, version=None) -> str:
    """Adresse HTTP locale d'une application (affichage sante, sans mode)."""
    ports = ports_apps(env or {}, version=version)
    port = ports.get(app_id)
    if port is None:
        return ""
    return f"{SCHEMA_HTTP}://{hote_pour_url(_texte(hote) or HOST_LOCAL_DEFAUT)}:{port}"


def urls_navigateur(hote, ports) -> dict[str, str]:
    """URLs HTTP des cinq applications pour un hote et des ports par cle env."""
    hote_url = hote_pour_url(_texte(hote) or HOST_LOCAL_DEFAUT)
    resultat = {}
    for app in APPS:
        try:
            port = int((ports or {}).get(app["port_key"], app["port"]))
        except (TypeError, ValueError):
            port = app["port"]
        resultat[app["label"]] = f"{SCHEMA_HTTP}://{hote_url}:{port}"
    return resultat


def _hote_candidat(valeur, domaine="") -> str:
    """Hote local acceptable (IP, nom court, suffixe local).

    Un nom public (point sans suffixe local) est refuse : c'est un melange
    domaine public + port local ou certificat public + adresse locale.
    """
    texte = _texte(valeur).lower().rstrip(".")
    if not texte or "://" in texte or any(c.isspace() for c in texte):
        return ""
    if "/" in texte or "\\" in texte:
        return ""
    if ":" in texte and not est_adresse_ip(texte):
        return ""
    if est_loopback(texte) or est_adresse_ip(texte):
        return texte
    base = normaliser_domaine(domaine)
    if base and (texte == base or texte.endswith("." + base)):
        return ""
    if est_hote_local(texte):
        return texte
    return ""


def _local_ip_pour_env(hote) -> str:
    """Valeur de FABSUITE_LOCAL_IP : jamais la boucle locale ni un domaine."""
    texte = normaliser_hote_local(hote)
    if not texte or est_loopback(texte):
        return ""
    return texte


def hote_local_applications(
    env, hote_issuer="", ip_locale="", defaut=HOST_LOCAL_DEFAUT
) -> str:
    """Hote local des applications (URL locales et retours OIDC).

    Ordre : hote local de l'emetteur, ``FABSUITE_LOCAL_IP``, ``TLS_HOST``
    local, IP locale du serveur, puis repli. Un emetteur public n'est jamais
    retenu comme hote des applications.
    """
    env = env or {}
    issu = normaliser_hote_local(hote_issuer)
    if issu and not est_loopback(issu):
        return issu
    for valeur in (env.get(ENV_LOCAL_IP), env.get(ENV_TLS_HOST)):
        norm = normaliser_hote_local(valeur)
        if norm and not est_loopback(norm):
            return norm
    norm_ip = normaliser_hote_local(ip_locale)
    if norm_ip and not est_loopback(norm_ip):
        return norm_ip
    if issu:
        return issu
    for valeur in (env.get(ENV_LOCAL_IP), env.get(ENV_TLS_HOST)):
        norm = normaliser_hote_local(valeur)
        if norm:
            return norm
    return defaut


def hote_admin_derive(env, ip_locale="") -> str:
    """Hote local de la console Keycloak, sans surcharge manuelle."""
    env = env or {}
    candidat = normaliser_hote_local(env.get(ENV_LOCAL_IP))
    if candidat and not est_loopback(candidat):
        return candidat
    if _texte(ip_locale) and est_hote_local(ip_locale):
        texte_ip = _texte(ip_locale).lower()
        if not est_loopback(texte_ip):
            return texte_ip
    tls = _texte(env.get(ENV_TLS_HOST)).lower()
    if not tls or est_loopback(tls):
        return ""
    if est_adresse_ip(tls):
        return tls
    if "." not in tls:
        return tls
    return ""


def config_hote_applications(
    env, hote_issuer="", domaine=None, ip_locale=""
) -> tuple[str, str]:
    """(hote des applications, valeur FABSUITE_LOCAL_IP) pour Keycloak."""
    env = env or {}
    if domaine is None:
        domaine, _ = normaliser_domaine_env(env)
    else:
        domaine = normaliser_domaine(domaine)
    if domaine:
        return "", ""
    exposition, _ = deduce_exposition(env)
    if exposition == "local-only":
        return LOOPBACK, ""
    hote = hote_local_applications(env, hote_issuer, ip_locale)
    if not est_hote_local(hote) or est_loopback(hote):
        return hote, ""
    return hote, hote


def urls_retour_oidc_autorisees(
    env, hote_local="", ip_locale="", version=None
) -> dict[str, list[str]]:
    """URL de retour OIDC a declarer par client Keycloak.

    La liste couvre les essais locaux (boucle locale), l'hote local HTTP et,
    en HTTPS local ou quand ``TLS_HOST`` est local, les ports TLS. En mode
    domaine, l'URL publique HTTPS est ajoutee. Aucun nom public n'est combine
    a un port local.
    """
    env = env or {}
    domaine, _ = normaliser_domaine_env(env)
    exposition, _ = deduce_exposition(env)
    ports = ports_apps(env, version=version)
    hotes: list[str] = []

    def ajouter_hote(valeur):
        candidat = _hote_candidat(valeur, domaine)
        if not candidat or est_loopback(candidat):
            return
        if candidat not in hotes:
            hotes.append(candidat)

    ajouter_hote(normaliser_hote_local(env.get(ENV_LOCAL_IP)))
    ajouter_hote(env.get(ENV_TLS_HOST))
    ajouter_hote(normaliser_hote_local(hote_local))
    ajouter_hote(normaliser_hote_local(ip_locale))

    resultat: dict[str, list[str]] = {}
    for app in APPS:
        app_id = app["id"]
        port = ports[app_id]
        tls_port = app["tls_port"]
        uris = [
            f"{SCHEMA_HTTP}://{HOST_LOCAL_DEFAUT}:{port}{CHEMIN_RETOUR_OIDC}",
            f"{SCHEMA_HTTP}://{LOOPBACK}:{port}{CHEMIN_RETOUR_OIDC}",
        ]
        for hote in hotes:
            hote_url = hote_pour_url(hote)
            uri_http = f"{SCHEMA_HTTP}://{hote_url}:{port}{CHEMIN_RETOUR_OIDC}"
            if uri_http not in uris:
                uris.append(uri_http)
            if exposition == "https-local" or env.get(ENV_TLS_HOST):
                uri_https = (
                    f"{SCHEMA_HTTPS}://{hote_url}:{tls_port}{CHEMIN_RETOUR_OIDC}"
                )
                if uri_https not in uris:
                    uris.append(uri_https)
        if domaine:
            publique = url_retour_publique(app_id, domaine, CHEMIN_RETOUR_OIDC)
            if publique and publique not in uris:
                uris.append(publique)
        resultat[app_id] = uris
    return resultat


def resoudre(
    env=None,
    *,
    version=None,
    exposition=None,
    connexion=None,
    domaine=None,
    hote_local=None,
    hote_issuer="",
    ip_locale="",
    issuer="",
    keycloak_port=None,
    realm=None,
) -> dict:
    """Calcule toutes les valeurs d'une combinaison version x exposition x connexion."""
    env = dict(env or {})
    problemes: list[dict] = []
    version = normaliser_version(
        version if version is not None else env.get("FABSUITE_CHANNEL", "stable")
    )

    if exposition is None:
        mode_exposition, _ = deduce_exposition(env)
    else:
        mode_exposition = _texte(exposition).lower()
    if mode_exposition not in EXPOSITIONS:
        problemes.append(
            {
                "code": "exposition_inconnue",
                "message": valider_exposition(mode_exposition),
                "bloquant": True,
            }
        )
        mode_exposition = "local"

    if connexion is None:
        mode_connexion = (
            "sso" if _vrai(env.get(ENV_OIDC_ENABLED)) else "local"
        )
    else:
        mode_connexion = _texte(connexion).lower()
    if mode_connexion not in CONNEXIONS:
        problemes.append(
            {
                "code": "connexion_inconnue",
                "message": "Mode de connexion inconnu : choisis « Compte admin local » ou « Un compte pour tout le monde ».",
                "bloquant": True,
            }
        )
        mode_connexion = "local"

    domaine_brut = (
        _texte(domaine)
        if domaine is not None
        else (env.get(ENV_DOMAINE) or env.get(ENV_DOMAINE_LEGACY) or "")
    )
    domaine_norm = normaliser_domaine(domaine_brut)
    if mode_exposition == "domaine":
        if not _texte(domaine_brut):
            problemes.append(
                {
                    "code": "domaine_manquant",
                    "message": "Le mode « Nom de domaine » demande un nom public pour la version choisie.",
                    "bloquant": True,
                }
            )
        elif not domaine_norm:
            problemes.append(
                {
                    "code": "domaine_invalide",
                    "message": erreur_domaine(domaine_brut)
                    or "Nom de domaine invalide.",
                    "bloquant": True,
                }
            )
        domaine_effectif = domaine_norm
    else:
        # Les modes locaux ne cumulent jamais un domaine public.
        domaine_effectif = ""

    if version == "beta" and mode_exposition == "https-local":
        problemes.append(
            {
                "code": "https_local_beta_interdit",
                "message": "Le certificat HTTPS local est réservé à la stable. Pour la bêta, choisis « Nom de domaine ».",
                "bloquant": True,
            }
        )

    tls_brut = _texte(env.get(ENV_TLS_HOST))
    if mode_exposition == "https-local" and tls_brut:
        if not _hote_candidat(tls_brut, domaine_effectif):
            problemes.append(
                {
                    "code": "tls_hote_public",
                    "message": (
                        f"TLS_HOST (« {tls_brut} ») n'est pas une adresse locale : "
                        "un certificat public ne se mélange pas avec une adresse "
                        "locale. Retire TLS_HOST ou choisis le mode « Nom de domaine »."
                    ),
                    "bloquant": True,
                }
            )

    hote_reel = ""
    if mode_exposition == "local-only":
        hote_reel = LOOPBACK
        hote_affichage = LOOPBACK
        hote_determine = True
    elif mode_exposition == "domaine":
        hote_affichage = ""
        hote_determine = True
    else:
        candidats: list[str] = []
        explicite = _hote_candidat(hote_local, domaine_effectif)
        if explicite:
            candidats.append(explicite)
        if mode_exposition == "https-local":
            ordre = (
                (env.get(ENV_TLS_HOST),),
                (env.get(ENV_LOCAL_IP),),
                (hote_issuer,),
                (ip_locale,),
            )
        else:
            ordre = (
                (env.get(ENV_LOCAL_IP),),
                (env.get(ENV_TLS_HOST),),
                (hote_issuer,),
                (ip_locale,),
            )
        for (valeur,) in ordre:
            candidat = _hote_candidat(valeur, domaine_effectif)
            if candidat and candidat not in candidats:
                candidats.append(candidat)
        # FABSUITE_LOCAL_IP pollue par un domaine public : ignore, jamais retenu.
        hote_reel = candidats[0] if candidats else ""
        hote_determine = bool(hote_reel)
        if not hote_reel:
            problemes.append(
                {
                    "code": "hote_local_introuvable",
                    "message": (
                        "L'adresse locale du serveur n'a pas pu être déterminée. "
                        "Vérifie la connexion au serveur, ou règle FABSUITE_LOCAL_IP "
                        "(une adresse IP locale, jamais un nom de domaine public)."
                    ),
                    "bloquant": True,
                }
            )
            hote_affichage = LOOPBACK
            hote_reel = ""
        else:
            hote_affichage = hote_reel

    ports = ports_apps(env, version=version)
    local_ip = ""
    if mode_exposition in ("local", "https-local"):
        local_ip = _local_ip_pour_env(hote_reel)

    urls_apps: dict[str, str] = {}
    urls_retour: dict[str, str] = {}
    for app in APPS:
        app_id = app["id"]
        if mode_exposition == "local-only":
            base = f"{SCHEMA_HTTP}://{LOOPBACK}:{ports[app_id]}"
        elif mode_exposition == "domaine":
            base = url_publique_app(app_id, domaine_effectif) if domaine_effectif else ""
        elif mode_exposition == "https-local":
            base = (
                f"{SCHEMA_HTTPS}://{hote_pour_url(hote_affichage)}:{app['tls_port']}"
            )
        else:
            base = f"{SCHEMA_HTTP}://{hote_pour_url(hote_affichage)}:{ports[app_id]}"
        urls_apps[app_id] = base
        urls_retour[app_id] = (
            base + CHEMIN_RETOUR_OIDC if base else ""
        )

    keycloak_port = _texte(
        keycloak_port or env.get(ENV_KEYCLOAK_PORT) or KEYCLOAK_PORT_DEFAUT
    )
    realm = _texte(realm or env.get(ENV_KEYCLOAK_REALM) or KEYCLOAK_REALM_DEFAUT)
    public_keycloak = (
        f"{SCHEMA_HTTPS}://keycloak.{domaine_effectif}"
        if mode_exposition == "domaine" and domaine_effectif
        else ""
    )
    issuer_brut = _texte(issuer or env.get(ENV_OIDC_ISSUER))
    emetteur = ""
    if mode_connexion == "sso":
        if mode_exposition == "domaine" and domaine_effectif:
            attendu = f"{public_keycloak}/realms/{realm}"
            if issuer_brut and issuer_brut.rstrip("/") != attendu:
                problemes.append(
                    {
                        "code": "melange_domaine_emetteur_local",
                        "message": (
                            f"Domaine public réglé : Keycloak s'annonce sur "
                            f"{public_keycloak}. Utilise l'émetteur {attendu}, ou "
                            "retire le domaine pour faire un essai local."
                        ),
                        "bloquant": True,
                    }
                )
            emetteur = attendu
        elif issuer_brut:
            if not issuer_brut.startswith(("http://", "https://")):
                problemes.append(
                    {
                        "code": "emetteur_invalide",
                        "message": "Émetteur OIDC invalide : il doit commencer par http:// ou https://.",
                        "bloquant": True,
                    }
                )
            else:
                parties = urllib.parse.urlsplit(issuer_brut)
                hote_emetteur = parties.hostname or ""
                try:
                    port_emetteur = parties.port
                except ValueError:
                    port_emetteur = -1
                if port_emetteur == -1 or (
                    hote_emetteur
                    and not est_hote_local(hote_emetteur)
                    and (
                        parties.scheme != "https"
                        or port_emetteur not in (None, 443)
                    )
                ):
                    problemes.append(
                        {
                            "code": "emetteur_public_invalide",
                            "message": (
                                "Émetteur OIDC public invalide : un domaine public "
                                "reste en https:// sans port local (par exemple "
                                f"https://keycloak.mawheart.fr/realms/{realm})."
                            ),
                            "bloquant": True,
                        }
                    )
            emetteur = issuer_brut.rstrip("/")
        else:
            if mode_exposition == "local-only":
                hote_kc = LOOPBACK
            elif mode_exposition == "https-local":
                hote_kc = hote_affichage
            else:
                hote_kc = (
                    hote_affichage if hote_determine else HOST_LOCAL_DEFAUT
                )
            emetteur = (
                f"{SCHEMA_HTTP}://{hote_pour_url(hote_kc)}:{keycloak_port}"
                f"/realms/{realm}"
            )

    valeurs_env = {
        EXPOSITION_KEY: mode_exposition,
        ENV_DOMAINE: domaine_effectif if mode_exposition == "domaine" else "",
        ENV_BIND_IP: bind_ip_for_exposition(mode_exposition),
        ENV_LOCAL_IP: local_ip,
        ENV_OIDC_ENABLED: "1" if mode_connexion == "sso" else "0",
    }
    if mode_exposition == "https-local" and hote_reel:
        valeurs_env[ENV_TLS_HOST] = hote_reel
    if mode_connexion == "sso" and emetteur:
        valeurs_env[ENV_OIDC_ISSUER] = emetteur

    valeurs_oidc = {}
    if mode_connexion == "sso":
        valeurs_oidc = {
            ENV_OIDC_ENABLED: "1",
            ENV_OIDC_ISSUER: emetteur,
            ENV_LOCAL_IP: local_ip,
        }
        for app in APPS:
            cle = f"{app['env_prefix']}_OIDC_REDIRECT_URL"
            valeurs_oidc[cle] = urls_retour[app["id"]]

    adresses = [
        {"nom": app["label"], "url": urls_apps[app["id"]], "note": ""}
        for app in APPS
    ]

    return {
        "version": version,
        "exposition": mode_exposition,
        "exposition_label": EXPOSITION_LABELS.get(mode_exposition, ""),
        "connexion": mode_connexion,
        "domaine": domaine_effectif if mode_exposition == "domaine" else "",
        "hote_local": hote_reel if mode_exposition in ("local", "https-local") else "",
        "hote_local_determine": hote_determine,
        "hote_applications": hote_affichage if mode_exposition != "domaine" else "",
        "local_ip": local_ip,
        "bind_ip": bind_ip_for_exposition(mode_exposition),
        "ports": ports,
        "tls_ports": dict(PORTS_TLS),
        "urls_apps": urls_apps,
        "urls_retour_oidc": urls_retour,
        "emetteur_keycloak": emetteur,
        "keycloak_public": public_keycloak,
        "keycloak_port": keycloak_port,
        "realm": realm,
        "adresses": adresses,
        "valeurs_env": valeurs_env,
        "valeurs_oidc": valeurs_oidc,
        "problemes": problemes,
    }


def valeurs_env_gui(modele: dict) -> dict[str, str]:
    """Valeurs de mode a passer au GUI pour l'ecriture du .env actif.

    ``FABSUITE_BIND_IP`` est derive par ``health_save_env`` a partir de
    l'exposition ; l'emetteur et les URL OIDC sont ecrits par Keycloak.
    """
    valeurs = {
        EXPOSITION_KEY: modele["exposition"],
        ENV_OIDC_ENABLED: "1" if modele["connexion"] == "sso" else "0",
        ENV_DOMAINE: modele["domaine"] if modele["exposition"] == "domaine" else "",
        ENV_LOCAL_IP: modele["valeurs_env"].get(ENV_LOCAL_IP, ""),
    }
    if modele["exposition"] == "https-local":
        hote = modele["valeurs_env"].get(ENV_TLS_HOST, "")
        if hote:
            valeurs[ENV_TLS_HOST] = hote
    return valeurs


def controler(
    modele: dict,
    *,
    keycloak_joignable=None,
    keycloak_message="",
) -> list[dict]:
    """Controles d'une combinaison, avec messages comprehensibles.

    ``keycloak_joignable`` vaut ``False`` quand le service de connexion est
    explicitement injoignable (Docker indisponible, erreur de lecture). Un
    service simplement arrete ou pas encore installe reste installable par le
    mode simple : ce n'est pas un blocage.
    """
    problemes = list(modele.get("problemes") or [])
    if modele.get("connexion") == "sso" and keycloak_joignable is False:
        detail = _texte(keycloak_message)
        message = (
            "Le service de connexion Keycloak n'est pas joignable pour le moment."
        )
        if detail:
            message += f" ({detail})"
        message += (
            " Choisis « Compte admin local » pour continuer, ou vérifie que "
            "Docker et Keycloak tournent sur le serveur puis réessaie."
        )
        problemes.append(
            {
                "code": "keycloak_injoignable",
                "message": message,
                "bloquant": True,
            }
        )
    return problemes


def avertissements(modele: dict) -> list[str]:
    return [
        p["message"]
        for p in (modele.get("problemes") or [])
        if not p.get("bloquant")
    ]


def resume_combinaison(modele: dict) -> dict:
    """Vue courte et stable d'une combinaison (documentation et tests)."""
    return {
        "version": modele["version"],
        "exposition": modele["exposition"],
        "connexion": modele["connexion"],
        "hote_applications": modele["hote_applications"]
        or (modele["domaine"] and f"https://<app>.{modele['domaine']}"),
        "emetteur_keycloak": modele["emetteur_keycloak"],
        "urls_retour_oidc": dict(modele["urls_retour_oidc"]),
        "valeurs_env": dict(modele["valeurs_env"]),
    }
