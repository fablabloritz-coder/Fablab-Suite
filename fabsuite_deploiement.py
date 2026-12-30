"""Source unique des valeurs de deploiement (scripts shell et Compose).

Les scripts ``fabsuite-ubuntu.sh`` et ``fabsuite_beta.sh`` tournent sur le
serveur sans le depot Python : ils restent donc autonomes. Leur contenu est
genere depuis les modeles de ``scripts/modeles/`` et versionne tel quel, comme
les fichiers Compose.

Toutes les valeurs techniques viennent de ce module (ou de ``fabsuite_modes``
dont il derive) : applications, ports, conteneurs, chemins, images, versions,
sous-reseaux, fichiers et services. Les modeles ne contiennent que la structure
et des jetons ``@@NOM@@`` remplaces par ``scripts/generer_deploiement.py``.

Aucune dependance hors bibliotheque standard.
"""

from __future__ import annotations

import fabsuite_modes as modes

# ── Version du helper et depot ─────────────────────────────────────────────
HELPER_VERSION = "2026-12-30-sauvegarde-root-v53"
REPO_URL = modes.DEPOT_GIT_URL
REPO_GITHUB = modes.DEPOT_GITHUB
REPO_OWNER = modes.DEPOT_GITHUB.split("/", 1)[0]
# Le script beta utilise la casse historique FabLab-Suite : on la reproduit
# depuis le nom du depot des modes pour qu'un changement de depot suive.
_NOM_DEPOT = modes.DEPOT_GITHUB.rsplit("/", 1)[-1]
_NOM_DEPOT_BETA = _NOM_DEPOT.replace("Fablab-", "FabLab-")
REPO_URL_BETA = modes.DEPOT_GIT_URL.replace(
    f"/{_NOM_DEPOT}.git", f"/{_NOM_DEPOT_BETA}.git"
)

# ── Fichiers et dossiers ───────────────────────────────────────────────────
FICHIER_ENV = modes.FICHIER_ENV
FICHIER_ENV_EXEMPLE = modes.FICHIER_ENV_EXEMPLE
FICHIER_ENV_BETA = modes.FICHIER_ENV_BETA
FICHIER_COMPOSE = modes.FICHIER_COMPOSE
FICHIER_COMPOSE_BETA = "docker-compose.beta.yml"
FICHIER_COMPOSE_DEV = "docker-compose.dev.yml"
FICHIER_COMPOSE_TLS_ACME = "docker-compose.tls-acme.yml"
FICHIER_COMPOSE_TLS_INTERNE = "docker-compose.tls-interne.yml"
FICHIER_COMPOSE_KEYCLOAK = modes.FICHIER_COMPOSE_KEYCLOAK
SCRIPT_HELPER = modes.SCRIPT_HELPER
SCRIPT_BETA = modes.SCRIPT_BETA
SCRIPT_KEYCLOAK = modes.SCRIPT_KEYCLOAK
SCRIPT_BACKUP = modes.SCRIPT_BACKUP
SCRIPT_ADMIN = modes.SCRIPT_ADMIN
SCRIPT_TLS = modes.SCRIPT_TLS

DOSSIER_STABLE_NOM = modes.DOSSIER_STABLE_NOM
DOSSIER_BETA_NOM = modes.DOSSIER_BETA_NOM
DOSSIER_INSTALLATEUR = modes.DOSSIER_INSTALLATEUR
DOSSIER_BACKUP = modes.DOSSIER_BACKUP
DOSSIER_BACKUP_BETA = modes.DOSSIER_BACKUP_BETA
DOSSIER_RESTORE = modes.DOSSIER_RESTORE
DOSSIER_RESTORE_BETA = modes.DOSSIER_RESTORE_BETA
JOURNAL_ADMIN_AGENT = "fabsuite-admin-agent.log"
JOURNAL_ADMIN_AGENT_BETA = "fabsuite-admin-agent-beta.log"
JOURNAL_KEYCLOAK_EXPORT = "/tmp/fabsuite-keycloak-export.log"
HOME_DEFAUT = "/home/steven"
TZ_DEFAUT = "Europe/Paris"
PRONOTE_SPACE_DEFAUT = "viescolaire"

# ── Conteneurs, projets et images ──────────────────────────────────────────
PROJET_STABLE = modes.PROJET_STABLE
PROJET_BETA = f"{modes.PROJET_STABLE}-beta"
PROJET_BETA_AGENT = f"{modes.PROJET_STABLE}-beta-agent"
CONTAINER_CADDY = "fabsuite-caddy"
CONTAINER_KEYCLOAK = modes.CONTAINER_KEYCLOAK
CONTAINER_KEYCLOAK_DB = modes.CONTAINER_KEYCLOAK_DB
CONTAINER_ADMIN_AGENT = modes.CONTAINER_ADMIN_AGENT
CONTAINER_ADMIN_AGENT_BETA = modes.CONTAINER_ADMIN_AGENT_BETA
CONTAINER_BETA_SUFFIX = modes.CONTAINER_BETA_SUFFIX
IMAGE_CADDY = "caddy:2.11.9-alpine"
IMAGE_KEYCLOAK = "quay.io/keycloak/keycloak:26.0"
IMAGE_POSTGRES = "postgres:16-alpine"
KEYCLOAK_DB_SERVICE = "keycloak-db"

# ── Valeurs Keycloak par defaut ────────────────────────────────────────────
KEYCLOAK_PORT = modes.KEYCLOAK_PORT_DEFAUT
KEYCLOAK_REALM = modes.KEYCLOAK_REALM_DEFAUT
KEYCLOAK_DB_NOM = "keycloak"
KEYCLOAK_DB_UTILISATEUR = "keycloak"
KEYCLOAK_DB_MOT_DE_PASSE = "keycloak"
KEYCLOAK_ADMIN_UTILISATEUR = "kcadmin"
KEYCLOAK_ADMIN_MOT_DE_PASSE = "keycloak"

# ── Reseau Docker ──────────────────────────────────────────────────────────
SUBNET_STABLE = "10.83.0.0/24"
SUBNET_STABLE_PASSERELLE = "10.83.0.1"
TRUSTED_PROXIES = "10.83.0.0/16"
TRUSTED_PROXIES_ANCIENS = (
    "10.83.0.0/24",
    "10.83.1.0/24",
    "10.83.2.0/24",
    "10.83.3.0/24",
    "10.83.4.0/24",
    "10.83.5.0/24",
    "172.16.0.0/12",
    "192.168.0.0/16",
)
# Un sous-reseau stable par application lancee seule, puis un par application
# beta (plages 21 a 25) pour que les deux canaux cohabitent sans conflit.
SUBNETS_STABLES_APPS = {
    app["id"]: f"10.83.{index + 1}.0/24"
    for index, app in enumerate(modes.APPS)
}
PASSERELLES_STABLES_APPS = {
    app["id"]: f"10.83.{index + 1}.1"
    for index, app in enumerate(modes.APPS)
}
SUBNETS_BETA_APPS = {
    app["id"]: f"10.83.{index + 21}.0/24"
    for index, app in enumerate(modes.APPS)
}

# ── Services systemd et timers ─────────────────────────────────────────────
SERVICES_BASE = {
    "backup": "fabsuite-backup",
    "verify": "fabsuite-verify",
    "maintenance": "fabsuite-maintenance",
    "tls": "fabsuite-tls",
}
SERVICES_UNITS = {
    "backup": modes.SERVICE_BACKUP,
    "verify": modes.SERVICE_VERIFY,
    "maintenance": "fabsuite-maintenance.service",
    "tls": "fabsuite-tls.service",
}
TIMERS_UNITS = {
    nom: f"{base}.timer" for nom, base in SERVICES_BASE.items()
}

# ── Applications : valeurs derivees du registre modes.APPS ─────────────────
APP_IDS = modes.APP_IDS
APP_DIRS = tuple(app["dossier"] for app in modes.APPS)
APP_PORTS = {app["id"]: app["port"] for app in modes.APPS}
APP_PORT_KEYS = {app["id"]: app["port_key"] for app in modes.APPS}
APP_TLS_PORTS = dict(modes.PORTS_TLS)
APP_CONTAINERS_BETA = {
    app["id"]: f"{app['id']}{CONTAINER_BETA_SUFFIX}" for app in modes.APPS
}
APP_PROJETS_BETA = {
    app["id"]: f"{PROJET_BETA}-{app['id']}" for app in modes.APPS
}
# Port interne du conteneur FabHome : l'hote publie 3001 vers 3000.
APP_CONTAINER_PORTS = {
    app["id"]: (3000 if app["id"] == "fabhome" else app["port"])
    for app in modes.APPS
}
APP_HEALTHCHECK_PATHS = {
    "fabhome": "/",
    "fabtrack": "/api/reference",
    "pretgo": "/",
    "fabboard": "/",
    "fabinventory": "/admin/login",
}
APP_MEMORY_LIMITS = {
    app["id"]: ("640m" if app["id"] == "fabhome" else "768m")
    for app in modes.APPS
}
APP_DATA = {
    cle: {"dossier": dossier, "defaut": defaut, "base": base}
    for cle, dossier, defaut, base in modes.APP_DONNEES
}
APP_DATA_KEYS = tuple(APP_DATA)

# Volume Compose a la racine : le dossier de l'app est prefixe (./FabHome/data).
APP_VOLUMES_COMPOSE = {
    cle: (
        f"{cle}:-./{donnees['dossier']}/"
        f"{donnees['defaut'][2:] if donnees['defaut'].startswith('./') else donnees['defaut']}"
    )
    for cle, donnees in APP_DATA.items()
}
# Volume Compose d'une application lancee seule : defaut relatif a son dossier.
APP_VOLUMES_APP = {
    cle: f"{cle}:-{donnees['defaut']}" for cle, donnees in APP_DATA.items()
}
DEFAUT_DATA = "./data"
DEFAUT_ICONS = "./icons"
DEFAUT_DOCKER_DATA = "./docker-data/data"
DEFAUT_DOCKER_UPLOADS = "./docker-data/uploads"
DEFAUT_DOCKER_UPLOADS_MATERIEL = "./docker-data/uploads/materiel"
if not all(
    donnees["defaut"]
    in (
        DEFAUT_DATA,
        DEFAUT_ICONS,
        DEFAUT_DOCKER_DATA,
        DEFAUT_DOCKER_UPLOADS,
        DEFAUT_DOCKER_UPLOADS_MATERIEL,
    )
    for donnees in APP_DATA.values()
):  # pragma: no cover - garde-fou de coherence
    raise AssertionError("Defaut de donnees hors sources centralisees")

# Fichiers de base SQLite derives du registre APP_DONNEES.
_BASES_PAR_DOSSIER = {
    dossier: base
    for _cle, dossier, _defaut, base in modes.APP_DONNEES
    if base
}
APP_BASES_SQLITE = {
    app["id"]: _BASES_PAR_DOSSIER.get(app["dossier"], "")
    for app in modes.APPS
}

# ── Valeurs d'environnement et options communes ────────────────────────────
BIND_ALL = modes.BIND_ALL
LOOPBACK = modes.LOOPBACK
HOST_LOCAL_DEFAUT = modes.HOST_LOCAL_DEFAUT
HOST_DOCKER_INTERNAL = "host.docker.internal"
HOST_GATEWAY = "host-gateway"
PORT_HTTP = modes.PORT_HTTP_DEFAUT
PORT_HTTPS = modes.PORT_HTTPS_DEFAUT
PORT_OFFSET_BETA = modes.PORT_OFFSET_BETA
TLS_PLAGE = modes.plage_ports_tls()
FICHIER_CERT_LOCAL = "/etc/caddy/local/cert.pem"
FICHIER_KEY_LOCAL = "/etc/caddy/local/key.pem"
MEMORY_CADDY = "512m"
MEMORY_KEYCLOAK = "768m"
MEMORY_KEYCLOAK_DB = "256m"
MEMORY_ADMIN_AGENT = "192m"
SUITE_ADMIN_DIR_STABLE = "./suite-admin"
SUITE_ADMIN_DIR_APP = "../suite-admin"
SUITE_ADMIN_DIR_APP_NID = "../../suite-admin"


def _jetons_applications() -> dict[str, str]:
    jetons: dict[str, str] = {}
    for app in modes.APPS:
        app_id = app["id"]
        prefix = app_id.upper()
        port_key = app["port_key"]
        port = app["port"]
        tls_port = app["tls_port"]
        jetons[f"APP_ID_{prefix}"] = app_id
        jetons[f"APP_DIR_{prefix}"] = app["dossier"]
        jetons[f"APP_BETA_CONTAINER_{prefix}"] = APP_CONTAINERS_BETA[app_id]
        jetons[f"APP_BETA_PROJECT_{prefix}"] = APP_PROJETS_BETA[app_id]
        jetons[f"APP_PORT_KEY_{prefix}"] = port_key
        jetons[f"APP_PORT_FRAGMENT_{prefix}"] = f"{port_key}:-{port}"
        jetons[f"APP_PORT_{prefix}"] = str(port)
        # Le port interne du conteneur n'a de jeton propre que s'il differe du
        # port HTTP publie (FabHome : 3001 -> 3000).
        if APP_CONTAINER_PORTS[app_id] != port:
            jetons[f"APP_CONTAINER_PORT_{prefix}"] = str(
                APP_CONTAINER_PORTS[app_id]
            )
        jetons[f"APP_TLS_PORT_KEY_{prefix}"] = f"{modes.TLS_PORT_ENV_PREFIX}{prefix}"
        jetons[f"APP_TLS_PORT_{prefix}"] = str(tls_port)
        jetons[f"APP_MEM_FRAGMENT_{prefix}"] = (
            f"{prefix}_MEM_LIMIT:-{APP_MEMORY_LIMITS[app_id]}"
        )
        jetons[f"APP_HEALTH_URL_{prefix}"] = (
            f"http://localhost:{APP_CONTAINER_PORTS[app_id]}"
            f"{APP_HEALTHCHECK_PATHS[app_id]}"
        )
        if app_id in modes.SONDES_PUBLIQUES:
            jetons[f"APP_PROBE_PATH_{prefix}"] = modes.SONDES_PUBLIQUES[app_id]
        jetons[f"SUBNET_STABLE_APP_{prefix}"] = SUBNETS_STABLES_APPS[app_id]
        jetons[f"GATEWAY_STABLE_APP_{prefix}"] = PASSERELLES_STABLES_APPS[app_id]
        jetons[f"SUBNET_BETA_APP_{prefix}"] = SUBNETS_BETA_APPS[app_id]
        if app_id in ("fabhome", "fabinventory"):
            jetons[f"APP_DB_FILE_{prefix}"] = APP_BASES_SQLITE[app_id]
    return jetons


def jetons() -> dict[str, str]:
    """Table ``jeton -> valeur`` des modeles de ``scripts/modeles/``."""
    jetons: dict[str, str] = {}
    jetons.update(
        {
            "REPO_OWNER": REPO_OWNER,
            "REPO_URL": REPO_URL,
            "REPO_URL_BETA": REPO_URL_BETA,
            "HELPER_VERSION": HELPER_VERSION,
            "ENV_EXEMPLE": FICHIER_ENV_EXEMPLE,
            "ENV_FILE": FICHIER_ENV,
            "ENV_BETA": FICHIER_ENV_BETA,
            "COMPOSE_TLS_ACME": FICHIER_COMPOSE_TLS_ACME,
            "COMPOSE_TLS_INTERNE": FICHIER_COMPOSE_TLS_INTERNE,
            "COMPOSE_BETA": FICHIER_COMPOSE_BETA,
            "COMPOSE": FICHIER_COMPOSE,
            "SCRIPT_HELPER": SCRIPT_HELPER,
            "SCRIPT_BETA": SCRIPT_BETA,
            "SCRIPT_KEYCLOAK": SCRIPT_KEYCLOAK,
            "SCRIPT_BACKUP": SCRIPT_BACKUP,
            "SCRIPT_ADMIN": SCRIPT_ADMIN,
            "SCRIPT_TLS": SCRIPT_TLS,
            "DIR_STABLE": DOSSIER_STABLE_NOM,
            "DIR_BETA": DOSSIER_BETA_NOM,
            "DIR_INSTALLER": DOSSIER_INSTALLATEUR,
            "BACKUP_STABLE": DOSSIER_BACKUP,
            "BACKUP_BETA": DOSSIER_BACKUP_BETA,
            "RESTORE_STABLE": DOSSIER_RESTORE,
            "RESTORE_BETA": DOSSIER_RESTORE_BETA,
            "PROJET_BETA": PROJET_BETA,
            "PROJET_BETA_AGENT": PROJET_BETA_AGENT,
            "CONTAINER_CADDY": CONTAINER_CADDY,
            "CONTAINER_KEYCLOAK": CONTAINER_KEYCLOAK,
            "CONTAINER_KEYCLOAK_DB": CONTAINER_KEYCLOAK_DB,
            "CONTAINER_ADMIN_AGENT_BETA": CONTAINER_ADMIN_AGENT_BETA,
            "CONTAINER_ADMIN_AGENT_FRAGMENT": (
                f"FABSUITE_ADMIN_AGENT_CONTAINER_NAME:-{CONTAINER_ADMIN_AGENT}"
            ),
            "JOURNAL_ADMIN_AGENT": JOURNAL_ADMIN_AGENT,
            "JOURNAL_ADMIN_AGENT_BETA": JOURNAL_ADMIN_AGENT_BETA,
            "JOURNAL_KEYCLOAK_EXPORT": JOURNAL_KEYCLOAK_EXPORT,
            "HOME_DEFAUT": HOME_DEFAUT,
            "TZ_DEFAUT": TZ_DEFAUT,
            "PRONOTE_SPACE_DEFAUT": PRONOTE_SPACE_DEFAUT,
            "IMAGE_CADDY": IMAGE_CADDY,
            "IMAGE_POSTGRES": IMAGE_POSTGRES,
            "KC_DB_IMAGE_FRAGMENT": f"KEYCLOAK_DB_IMAGE:-{IMAGE_POSTGRES}",
            "KC_IMAGE_FRAGMENT": f"KEYCLOAK_IMAGE:-{IMAGE_KEYCLOAK}",
            "KC_DB_SERVICE": KEYCLOAK_DB_SERVICE,
            "KC_PORT": KEYCLOAK_PORT,
            "KC_PORT_FRAGMENT": f"KEYCLOAK_PORT:-{KEYCLOAK_PORT}",
            "KC_REALM_PATH": f"realms/{KEYCLOAK_REALM}",
            "KC_DB_NOM_FRAGMENT": f"KEYCLOAK_DB_NAME:-{KEYCLOAK_DB_NOM}",
            "KC_DB_USER_FRAGMENT": f"KEYCLOAK_DB_USER:-{KEYCLOAK_DB_UTILISATEUR}",
            "KC_DB_PASSWORD_FRAGMENT": (
                f"KEYCLOAK_DB_PASSWORD:-{KEYCLOAK_DB_MOT_DE_PASSE}"
            ),
            "KC_ADMIN_USER_FRAGMENT": (
                f"KEYCLOAK_ADMIN_USERNAME:-{KEYCLOAK_ADMIN_UTILISATEUR}"
            ),
            "KC_ADMIN_PASSWORD_FRAGMENT": (
                f"KEYCLOAK_ADMIN_PASSWORD:-{KEYCLOAK_ADMIN_MOT_DE_PASSE}"
            ),
            "SUBNET_STABLE_FRAGMENT": f"FABSUITE_SUBNET:-{SUBNET_STABLE}",
            "SUBNET_STABLE": SUBNET_STABLE,
            "GATEWAY_STABLE": SUBNET_STABLE_PASSERELLE,
            "TRUSTED_PROXIES_FRAGMENT": (
                f"TRUSTED_PROXIES:-{TRUSTED_PROXIES}"
            ),
            "TRUSTED_PROXIES": TRUSTED_PROXIES,
            "TRUSTED_PROXIES_ANCIENS": " ".join(TRUSTED_PROXIES_ANCIENS),
            "BIND_FRAGMENT": f"FABSUITE_BIND_IP:-{BIND_ALL}",
            "BIND_ALL": BIND_ALL,
            "LOOPBACK": LOOPBACK,
            "HOST_LOCAL_DEFAUT": HOST_LOCAL_DEFAUT,
            "HOST_DOCKER_INTERNAL": HOST_DOCKER_INTERNAL,
            "HOST_GATEWAY": HOST_GATEWAY,
            "PORTS_HTTP_HTTPS": f"ports {PORT_HTTP} et {PORT_HTTPS}",
            "NI_HTTP_HTTPS": f"ni {PORT_HTTP} ni {PORT_HTTPS}",
            "PORTS_ACME_HTTP": f'"${{TLS_HTTP_PORT:-{PORT_HTTP}}}:{PORT_HTTP}"',
            "PORTS_ACME_HTTPS": f'"${{TLS_HTTPS_PORT:-{PORT_HTTPS}}}:{PORT_HTTPS}"',
            "TLS_PLAGE": TLS_PLAGE,
            "PORT_OFFSET_BETA_PLUS": f"base + {PORT_OFFSET_BETA}",
            "PORT_OFFSET_BETA_MOINS": f"beta_p - {PORT_OFFSET_BETA}",
            "MEM_KEYCLOAK": f"KEYCLOAK_MEM_LIMIT:-{MEMORY_KEYCLOAK}",
            "MEM_KEYCLOAK_DB": f"KEYCLOAK_DB_MEM_LIMIT:-{MEMORY_KEYCLOAK_DB}",
            "MEM_ADMIN_AGENT": f"FABSUITE_ADMIN_MEM_LIMIT:-{MEMORY_ADMIN_AGENT}",
            "MEM_CADDY": MEMORY_CADDY,
            "CERT_LOCAL": FICHIER_CERT_LOCAL,
            "KEY_LOCAL": FICHIER_KEY_LOCAL,
            "ADMIN_DIR_STABLE_FRAGMENT": (
                f"FABSUITE_ADMIN_DIR:-{SUITE_ADMIN_DIR_STABLE}"
            ),
            "ADMIN_DIR_APP_FRAGMENT": (
                f"FABSUITE_ADMIN_DIR:-{SUITE_ADMIN_DIR_APP}"
            ),
            "ADMIN_DIR_APP_NID_FRAGMENT": (
                f"FABSUITE_ADMIN_DIR:-{SUITE_ADMIN_DIR_APP_NID}"
            ),
            "KEYCLOAK_DIR_STABLE_FRAGMENT": "FABSUITE_KEYCLOAK_DIR:-./keycloak",
            "KEYCLOAK_DIR_APP_FRAGMENT": "FABSUITE_KEYCLOAK_DIR:-../keycloak",
            "COMPTOIR_FRAGMENT": f"FABSUITE_COMPTOIR_PATH:-./{modes.DOSSIER_COMPTOIR}",
            "DEFAUT_DATA": DEFAUT_DATA,
            "DEFAUT_ICONS": DEFAUT_ICONS,
            "DEFAUT_DOCKER_DATA": DEFAUT_DOCKER_DATA,
            "APPS_LIST": " ".join(APP_DIRS),
            "DATA_KEYS_LIST": " ".join(APP_DATA_KEYS),
            "DATA_APPS_LIST": " ".join(
                donnees["dossier"] for donnees in APP_DATA.values()
            ),
            "DATA_DEFAULTS_LIST": " ".join(
                donnees["defaut"] for donnees in APP_DATA.values()
            ),
            "CONTAINERS_BETA_LIST": " ".join(
                [APP_CONTAINERS_BETA[app_id] for app_id in APP_IDS]
                + [CONTAINER_ADMIN_AGENT_BETA]
            ),
            "CONTAINERS_STABLE_LIST": " ".join(
                list(APP_IDS) + [CONTAINER_ADMIN_AGENT]
            ),
            "SOCKETS_LIST": " ".join(modes.SOCKETS_DOCKER),
        }
    )
    # Jetons individuels pour les deux sockets cites dans les messages des
    # scripts (snap et defaut) ; la liste complete reste SOCKETS_LIST.
    for index, socket in ((1, modes.SOCKETS_DOCKER[0]), (3, modes.SOCKETS_DOCKER[2])):
        jetons[f"SOCKET_DOCKER_{index}"] = socket
    for nom, base in SERVICES_BASE.items():
        prefix = nom.upper()
        jetons[f"SERVICE_BASE_{prefix}"] = base
        jetons[f"SERVICE_UNIT_{prefix}"] = SERVICES_UNITS[nom]
        jetons[f"SERVICE_TIMER_{prefix}"] = TIMERS_UNITS[nom]
    for cle, donnees in APP_DATA.items():
        jetons[f"ENV_DATA_{cle}"] = cle
        if cle != "FABHOME_ICONS_PATH":
            jetons[f"VOLUME_COMPOSE_{cle}"] = APP_VOLUMES_COMPOSE[cle]
        jetons[f"VOLUME_APP_{cle}"] = APP_VOLUMES_APP[cle]
    jetons.update(_jetons_applications())
    return jetons


# Dossier du compose local de FabInventory (projet imbrique).
DOSSIER_FABINVENTORY_IMBRIQUE = f"{modes.APP_DOSSIERS['fabinventory']}/FabInventory"


def cibles_generation() -> tuple[tuple[str, str], ...]:
    """Fichiers versionnes regeneres et leur modele sous scripts/modeles."""
    cibles = [
        (SCRIPT_HELPER, f"{SCRIPT_HELPER}.in"),
        (SCRIPT_BETA, f"{SCRIPT_BETA}.in"),
        (FICHIER_COMPOSE, f"{FICHIER_COMPOSE}.in"),
        (FICHIER_COMPOSE_TLS_ACME, f"{FICHIER_COMPOSE_TLS_ACME}.in"),
        (FICHIER_COMPOSE_TLS_INTERNE, f"{FICHIER_COMPOSE_TLS_INTERNE}.in"),
        (
            f"keycloak/{FICHIER_COMPOSE_KEYCLOAK}",
            f"keycloak/{FICHIER_COMPOSE_KEYCLOAK}.in",
        ),
    ]
    for dossier in APP_DIRS:
        cibles.append(
            (f"{dossier}/{FICHIER_COMPOSE}", f"{dossier}/{FICHIER_COMPOSE}.in")
        )
        cibles.append(
            (
                f"{dossier}/{FICHIER_COMPOSE_BETA}",
                f"{dossier}/{FICHIER_COMPOSE_BETA}.in",
            )
        )
    dossier_pretgo = modes.APP_DOSSIERS["pretgo"]
    cibles.append(
        (
            f"{dossier_pretgo}/{FICHIER_COMPOSE_DEV}",
            f"{dossier_pretgo}/{FICHIER_COMPOSE_DEV}.in",
        )
    )
    cibles.append(
        (
            f"{DOSSIER_FABINVENTORY_IMBRIQUE}/{FICHIER_COMPOSE}",
            f"{DOSSIER_FABINVENTORY_IMBRIQUE}/{FICHIER_COMPOSE}.in",
        )
    )
    for outil in ("glitchtip", "dozzle", "healthchecks", "beszel", "diun"):
        cibles.append(
            (
                f"outils/{outil}/{FICHIER_COMPOSE}",
                f"outils/{outil}/{FICHIER_COMPOSE}.in",
            )
        )
    return tuple(cibles)
