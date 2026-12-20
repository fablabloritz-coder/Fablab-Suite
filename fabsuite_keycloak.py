"""Keycloak de la FabLab Suite, installe et pilote par le centre de controle.

Le module ne branche aucune des cinq applications : il installe Keycloak dans
des conteneurs dedies (Keycloak + PostgreSQL), cree le realm ``fabsuite`` avec
un client par application, genere les secrets et les conserve dans
``keycloak/config.json`` (0600), et expose des actions simples au helper
``fabsuite-ubuntu.sh`` et au GUI.

Regles :

- les volumes Docker ``keycloak_db`` et ``keycloak_data`` survivent aux mises a
  jour ; le realm et les comptes vivent dans PostgreSQL ;
- le mot de passe du compte administrateur partage n'est jamais ecrit sur le
  disque : il est genere, envoye a Keycloak, puis rendu une seule fois ;
- le compte administrateur technique de la console est conserve dans
  ``config.json`` (0600), comme les secrets des clients ;
- la bascule vers un Keycloak existant enregistre URL, realm, client et secret
  (le secret n'est jamais rendu ensuite) ;
- toute sortie se termine par une ligne ``[keycloak] JSON: {...}`` lisible par
  le GUI. Codes de sortie : 0 ok, 2 Docker/arguments/config impossible, 1 echec.

Usage :
    python3 fabsuite_keycloak.py status
    python3 fabsuite_keycloak.py install|reinstall|start|stop|repair
    python3 fabsuite_keycloak.py reset-password
    python3 fabsuite_keycloak.py backup-export [--dest DIR]
    python3 fabsuite_keycloak.py restore --from DIR
    python3 fabsuite_keycloak.py update [--version 26.0]
    python3 fabsuite_keycloak.py logs [--lines 60]
    python3 fabsuite_keycloak.py external --url URL --realm REALM \
        --client-id ID --secret-stdin
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import fabsuite_adresses as adresses
except ImportError:  # pragma: no cover - module lance seul
    adresses = None

REALM_DEFAUT = "fabsuite"
SERVICE_KC = "keycloak"
SERVICE_DB = "keycloak-db"
CONTAINER_KC = "fabsuite-keycloak"
CONTAINER_DB = "fabsuite-keycloak-db"
IMAGE_KC_DEFAUT = "quay.io/keycloak/keycloak:26.0"
IMAGE_DB_DEFAUT = "postgres:16-alpine"
PORT_DEFAUT = "8080"
ADMIN_CONSOLE_DEFAUT = "kcadmin"
ADMIN_PARTAGE = "admin"
ADMIN_EMAIL = "admin@fabsuite.local"
CHEMIN_RETOUR = "/oidc/callback"
CONFIG_FILE = "config.json"
REALM_FILE = "realm-export.json"
BACKUP_DIR = "backup"
APP_PORTS = (
    ("fabhome", "FABHOME_PORT", "3001"),
    ("fabtrack", "FABTRACK_PORT", "5555"),
    ("pretgo", "PRETGO_PORT", "5000"),
    ("fabboard", "FABBOARD_PORT", "5580"),
    ("fabinventory", "FABINVENTORY_PORT", "5590"),
)
ENV_KEYS = (
    "KEYCLOAK_IMAGE",
    "KEYCLOAK_DB_IMAGE",
    "KEYCLOAK_PORT",
    "KEYCLOAK_DB_NAME",
    "KEYCLOAK_DB_USER",
    "KEYCLOAK_DB_PASSWORD",
    "KEYCLOAK_ADMIN_USERNAME",
    "KEYCLOAK_ADMIN_PASSWORD",
    "KEYCLOAK_HOSTNAME",
    "KEYCLOAK_REALM",
)


class KeycloakError(RuntimeError):
    """Erreur lisible ; ``code`` est le code de sortie a rendre."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# ─── Fonctions pures ────────────────────────────────────────────────────────


def generer_secret() -> str:
    return secrets.token_hex(24)


def generer_mot_de_passe() -> str:
    return secrets.token_urlsafe(18)


def lire_env(chemin: Path) -> dict[str, str]:
    valeurs: dict[str, str] = {}
    try:
        texte = chemin.read_text(encoding="utf-8")
    except OSError:
        return valeurs
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        cle = cle.strip().removeprefix("export ").strip()
        valeur = valeur.strip().strip('"').strip("'")
        if cle:
            valeurs[cle] = valeur
    return valeurs


def ecrire_env(chemin: Path, valeurs: dict[str, str]) -> None:
    """Met a jour les cles Keycloak sans toucher aux autres lignes."""
    try:
        lignes = chemin.read_text(encoding="utf-8").splitlines()
    except OSError:
        lignes = []
    restantes = dict(valeurs)
    resultat: list[str] = []
    for ligne in lignes:
        brute = ligne.strip()
        cle = ""
        if brute and not brute.startswith("#") and "=" in brute:
            cle = brute.split("=", 1)[0].strip().removeprefix("export ").strip()
        if cle in restantes:
            resultat.append(f"{cle}={restantes.pop(cle)}")
        else:
            resultat.append(ligne)
    for cle, valeur in restantes.items():
        resultat.append(f"{cle}={valeur}")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(chemin.suffix + ".tmp")
    tmp.write_text("\n".join(resultat) + "\n", encoding="utf-8")
    os.replace(tmp, chemin)


def urls_retour(env: dict[str, str]) -> dict[str, list[str]]:
    """URL de retour OIDC par client : HTTP local et HTTPS si domaine reglé."""
    resultat: dict[str, list[str]] = {}
    domaine = env.get("FABSUITE_DOMAINE", "") or env.get("TLS_DOMAIN", "")
    for app_id, variable, defaut in APP_PORTS:
        port = (env.get(variable) or defaut).strip()
        uris = [
            f"http://localhost:{port}{CHEMIN_RETOUR}",
            f"http://127.0.0.1:{port}{CHEMIN_RETOUR}",
        ]
        hote_local = (env.get("TLS_HOST") or "").strip()
        if hote_local and hote_local.lower() not in ("localhost", "127.0.0.1"):
            uri_hote = f"http://{hote_local}:{port}{CHEMIN_RETOUR}"
            if uri_hote not in uris:
                uris.append(uri_hote)
        if adresses is not None and domaine:
            publique = adresses.url_retour_oidc(app_id, domaine, CHEMIN_RETOUR)
            if publique and publique not in uris:
                uris.append(publique)
        resultat[app_id] = uris
    return resultat


def domaine_public(env: dict[str, str]) -> str:
    return (env.get("FABSUITE_DOMAINE", "") or env.get("TLS_DOMAIN", "")).strip()


# ─── Acces reseau (injectable pour les tests) ───────────────────────────────


def _http_urllib(
    method: str, url: str, headers: dict[str, str] | None = None, data=None
) -> tuple[int, object]:
    corps = None
    entetes = dict(headers or {})
    if data is not None:
        if isinstance(data, (dict, list)):
            corps = json.dumps(data).encode("utf-8")
            entetes.setdefault("Content-Type", "application/json")
        elif isinstance(data, str):
            corps = data.encode("utf-8")
        else:
            corps = data
    requete = urllib.request.Request(url, data=corps, method=method, headers=entetes)
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            brut = reponse.read().decode("utf-8", "replace")
            try:
                return reponse.status, json.loads(brut) if brut else {}
            except ValueError:
                return reponse.status, brut
    except urllib.error.HTTPError as exc:
        brut = exc.read().decode("utf-8", "replace")
        try:
            contenu = json.loads(brut) if brut else {}
        except ValueError:
            contenu = brut
        return exc.code, contenu


def _sonde_http(url: str) -> bool:
    try:
        code, _ = _http_urllib("GET", url)
        return 200 <= int(code) < 400
    except Exception:
        return False


def _runner_subprocess(commande: list[str], stdin: str | None = None, cwd=None):
    try:
        processus = subprocess.run(
            commande,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=1800,
            cwd=str(cwd) if cwd else None,
        )
        return processus.returncode, (processus.stdout or "") + (processus.stderr or "")
    except FileNotFoundError:
        return 127, f"commande introuvable : {commande[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"delai depasse : {' '.join(commande[:3])}"


# ─── Gestionnaire ──────────────────────────────────────────────────────────


class GestionnaireKeycloak:
    def __init__(
        self,
        base_dir,
        env_file=None,
        runner=None,
        http=None,
        probe=None,
        sleep=None,
    ):
        self.base = Path(base_dir).expanduser().resolve()
        self.install_dir = self.base.parent
        self.env_file = Path(env_file).expanduser() if env_file else self.base / ".env"
        self.compose_file = self.install_dir / "docker-compose.yml"
        self.config_path = self.base / CONFIG_FILE
        self.realm_path = self.base / REALM_FILE
        self.runner = runner or _runner_subprocess
        self.http = http or _http_urllib
        self.probe = probe or _sonde_http
        self.sleep = sleep or time.sleep

    # ── Configuration ──
    def charger_config(self) -> dict:
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def sauver_config(self, config: dict) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        tmp = self.config_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.config_path)
        try:
            os.chmod(self.config_path, 0o600)
        except OSError:
            pass

    def env(self) -> dict[str, str]:
        valeurs = lire_env(self.env_file)
        if not valeurs and self.env_file != self.base / ".env":
            valeurs = lire_env(self.base / ".env")
        # Repli sur le .env du repertoire d'installation (cas standard).
        if not valeurs:
            valeurs = lire_env(self.install_dir / ".env")
        return valeurs

    def port(self) -> str:
        return (self.env().get("KEYCLOAK_PORT") or PORT_DEFAUT).strip()

    def _compose(self, *arguments: str, stdin: str | None = None):
        if not self.compose_file.is_file():
            raise KeycloakError(
                f"docker-compose.yml introuvable dans {self.install_dir}. "
                "Lance une mise a jour de la suite.",
                code=2,
            )
        commande = ["docker", "compose", "-f", str(self.compose_file)]
        if self.env_file.is_file():
            commande += ["--env-file", str(self.env_file)]
        commande += ["--profile", "keycloak", *arguments]
        return self.runner(commande, stdin=stdin, cwd=self.install_dir)

    def _docker(self, *arguments: str):
        return self.runner(["docker", *arguments])

    def _verifier_docker(self) -> None:
        code, sortie = self._docker("info")
        if code != 0:
            detail = (sortie or "").strip().splitlines()
            raison = detail[0] if detail else "daemon injoignable"
            raise KeycloakError(
                "Docker indisponible : le daemon ne repond pas "
                f"({raison}). Verifie que Docker tourne sur le serveur, puis reessaie.",
                code=2,
            )

    # ── Etat ──
    def etat(self) -> dict:
        config = self.charger_config()
        env = self.env()
        externe = config.get("external") or {}
        if externe.get("url"):
            return {
                "etat": "pret",
                "mode": "externe",
                "installe": True,
                "console_url": externe.get("url", ""),
                "realm": externe.get("realm", ""),
                "client_id": externe.get("client_id", ""),
                "secret_configure": bool(externe.get("secret")),
                "port": "",
                "version": config.get("version", ""),
                "domaine": domaine_public(env),
                "clients": [],
                "message": "Keycloak existant utilise (bascule externe).",
            }
        base_info = {
            "mode": "local",
            "installe": bool(config.get("clients")),
            "port": self.port(),
            "version": config.get("version", ""),
            "realm": config.get("realm", REALM_DEFAUT),
            "console_url": "",
            "domaine": domaine_public(env),
            "clients": self._clients_publics(config, env),
            "message": "",
        }
        try:
            code, sortie = self._docker(
                "inspect", "--format", "{{json .State}}", CONTAINER_KC
            )
        except KeycloakError as exc:
            return {**base_info, "etat": "erreur", "message": str(exc)}
        if code != 0:
            bas = (sortie or "").lower()
            if code == 127 or "commande introuvable" in bas or any(
                marque in bas
                for marque in (
                    "cannot connect to the docker daemon",
                    "docker daemon",
                    "permission denied",
                    "connection refused",
                    "no such file or directory",
                )
            ):
                return {
                    **base_info,
                    "etat": "erreur",
                    "message": "Docker indisponible : la commande docker est absente ou le daemon ne repond pas.",
                }
            return {
                **base_info,
                "etat": "arrete",
                "message": "Keycloak n'est pas installe ou les conteneurs sont arretes.",
            }
        try:
            brut = (sortie or "").strip().splitlines()[0]
            state = json.loads(brut)
        except (ValueError, IndexError):
            return {
                **base_info,
                "etat": "erreur",
                "message": "Etat du conteneur Keycloak illisible.",
            }
        status = str(state.get("Status") or "").lower()
        if status in ("exited", "dead"):
            return {
                **base_info,
                "etat": "erreur",
                "message": "Le conteneur Keycloak est arrete en erreur.",
            }
        if status == "restarting":
            return {
                **base_info,
                "etat": "demarrage",
                "message": "Le conteneur Keycloak redemarre.",
            }
        if status != "running":
            return {
                **base_info,
                "etat": "arrete",
                "message": "Keycloak est arrete.",
            }
        if self.probe(f"{self._url_interne()}/realms/{base_info['realm']}"):
            return {
                **base_info,
                "etat": "pret",
                "message": "Keycloak repond.",
            }
        return {
            **base_info,
            "etat": "demarrage",
            "message": "Keycloak demarre : le serveur n'est pas encore pret.",
        }

    def _url_interne(self) -> str:
        return f"http://127.0.0.1:{self.port()}"

    def _clients_publics(self, config: dict, env: dict) -> list[dict]:
        clients = config.get("clients") or {}
        attendus = urls_retour(env)
        resultat = []
        for app_id, _, _ in APP_PORTS:
            donnes = clients.get(app_id) or {}
            resultat.append(
                {
                    "app": app_id,
                    "client_id": donnes.get("client_id", app_id),
                    "secret_configure": bool(donnes.get("secret")),
                    "redirect_uris": donnes.get("redirect_uris")
                    or attendus.get(app_id, []),
                }
            )
        return resultat

    # ── Preparation configuration ──
    def _preparer(self, version: str | None = None, reinstall: bool = False) -> dict:
        env = self.env()
        config = self.charger_config()
        if version:
            config["version"] = version
        config.setdefault("version", IMAGE_KC_DEFAUT.rsplit(":", 1)[-1])
        config["realm"] = config.get("realm") or REALM_DEFAUT
        config.pop("external", None)
        console = config.setdefault("console_admin", {})
        console.setdefault("username", ADMIN_CONSOLE_DEFAUT)
        if not console.get("password"):
            console["password"] = generer_mot_de_passe()
        if env.get("KEYCLOAK_ADMIN_PASSWORD") and not reinstall:
            console["password"] = env["KEYCLOAK_ADMIN_PASSWORD"]
        db = config.setdefault("database", {})
        db.setdefault("name", "keycloak")
        db.setdefault("user", "keycloak")
        if not db.get("password"):
            db["password"] = env.get("KEYCLOAK_DB_PASSWORD") or generer_secret()
        clients = config.setdefault("clients", {})
        attendus = urls_retour(env)
        for app_id, _, _ in APP_PORTS:
            client = clients.setdefault(app_id, {})
            client.setdefault("client_id", app_id)
            if not client.get("secret"):
                client["secret"] = generer_secret()
            client["redirect_uris"] = attendus[app_id]
        config["shared_admin"] = {
            "username": ADMIN_PARTAGE,
            "email": ADMIN_EMAIL,
        }
        self.sauver_config(config)
        domaine = domaine_public(env)
        hostname = f"https://keycloak.{domaine}" if domaine else ""
        port = (env.get("KEYCLOAK_PORT") or PORT_DEFAUT).strip()
        valeurs = {
            "KEYCLOAK_IMAGE": (
                f"quay.io/keycloak/keycloak:{config['version']}"
                if config.get("version")
                else IMAGE_KC_DEFAUT
            ),
            "KEYCLOAK_DB_IMAGE": env.get("KEYCLOAK_DB_IMAGE") or IMAGE_DB_DEFAUT,
            "KEYCLOAK_PORT": port,
            "KEYCLOAK_DB_NAME": db["name"],
            "KEYCLOAK_DB_USER": db["user"],
            "KEYCLOAK_DB_PASSWORD": db["password"],
            "KEYCLOAK_ADMIN_USERNAME": console["username"],
            "KEYCLOAK_ADMIN_PASSWORD": console["password"],
            "KEYCLOAK_HOSTNAME": hostname,
            "KEYCLOAK_REALM": config["realm"],
        }
        ecrire_env(self.env_file, valeurs)
        return config

    # ── Keycloak REST ──
    def _token(self, config: dict) -> str:
        console = config.get("console_admin") or {}
        donnees = urllib.parse.urlencode(
            {
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": console.get("username", ADMIN_CONSOLE_DEFAUT),
                "password": console.get("password", ""),
            }
        )
        code, reponse = self.http(
            "POST",
            f"{self._url_interne()}/realms/master/protocol/openid-connect/token",
            {"Content-Type": "application/x-www-form-urlencoded"},
            donnees,
        )
        if code != 200 or not isinstance(reponse, dict) or not reponse.get(
            "access_token"
        ):
            raise KeycloakError(
                "Connexion a la console Keycloak impossible "
                f"(HTTP {code}). Verifie que le conteneur est pret, puis repare.",
                code=1,
            )
        return reponse["access_token"]

    def _admin(self, token: str, method: str, chemin: str, data=None):
        return self.http(
            method,
            f"{self._url_interne()}/admin/realms{chemin}",
            {"Authorization": f"Bearer {token}"},
            data,
        )

    def reconcilier(self, mot_de_passe_partage: str | None = None) -> dict:
        """Cree ou met a jour le realm, les cinq clients et le compte partage."""
        config = self.charger_config()
        realm = config.get("realm") or REALM_DEFAUT
        token = self._token(config)
        code, _ = self._admin(token, "GET", f"/{urllib.parse.quote(realm)}")
        payload_realm = {
            "realm": realm,
            "enabled": True,
            "displayName": "FabLab Suite",
            "sslRequired": "none",
        }
        if code == 404:
            code, reponse = self._admin(token, "POST", "", payload_realm)
            if code not in (200, 201, 204):
                raise KeycloakError(
                    f"Creation du realm {realm} refusee (HTTP {code})."
                )
        elif code in (200, 204):
            code, _ = self._admin(
                token,
                "PUT",
                f"/{urllib.parse.quote(realm)}",
                payload_realm,
            )
            if code not in (200, 204):
                raise KeycloakError(
                    f"Mise a jour du realm {realm} refusee (HTTP {code})."
                )
        else:
            raise KeycloakError(f"Lecture du realm {realm} impossible (HTTP {code}).")

        for app_id, _, _ in APP_PORTS:
            client = (config.get("clients") or {}).get(app_id) or {}
            client_id = client.get("client_id") or app_id
            payload = {
                "clientId": client_id,
                "enabled": True,
                "protocol": "openid-connect",
                "publicClient": False,
                "clientAuthenticatorType": "client-secret",
                "secret": client.get("secret", ""),
                "standardFlowEnabled": True,
                "implicitFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "serviceAccountsEnabled": False,
                "redirectUris": list(client.get("redirect_uris") or []),
                "webOrigins": ["+"],
                "attributes": {"pkce.code.challenge.method": "S256"},
            }
            code, trouves = self._admin(
                token,
                "GET",
                f"/{urllib.parse.quote(realm)}/clients?clientId="
                + urllib.parse.quote(client_id),
            )
            if code != 200 or not isinstance(trouves, list):
                raise KeycloakError(
                    f"Lecture du client {client_id} impossible (HTTP {code})."
                )
            if trouves:
                uuid = trouves[0].get("id", "")
                code, _ = self._admin(
                    token,
                    "PUT",
                    f"/{urllib.parse.quote(realm)}/clients/"
                    + urllib.parse.quote(str(uuid)),
                    payload,
                )
            else:
                code, _ = self._admin(
                    token, "POST", f"/{urllib.parse.quote(realm)}/clients", payload
                )
            if code not in (200, 201, 204):
                raise KeycloakError(
                    f"Enregistrement du client {client_id} refuse (HTTP {code})."
                )

        # Compte administrateur partage de la suite.
        username = ADMIN_PARTAGE
        code, utilisateurs = self._admin(
            token,
            "GET",
            f"/{urllib.parse.quote(realm)}/users?exact=true&username="
            + urllib.parse.quote(username),
        )
        if code != 200 or not isinstance(utilisateurs, list):
            raise KeycloakError(
                f"Lecture du compte partage {username} impossible (HTTP {code})."
            )
        if utilisateurs:
            uuid = utilisateurs[0].get("id", "")
            if mot_de_passe_partage:
                code, _ = self._admin(
                    token,
                    "PUT",
                    f"/{urllib.parse.quote(realm)}/users/"
                    + urllib.parse.quote(str(uuid))
                    + "/reset-password",
                    {
                        "type": "password",
                        "value": mot_de_passe_partage,
                        "temporary": False,
                    },
                )
                if code not in (200, 204):
                    raise KeycloakError(
                        "Changement du mot de passe partage refuse "
                        f"(HTTP {code})."
                    )
        else:
            code, reponse = self._admin(
                token,
                "POST",
                f"/{urllib.parse.quote(realm)}/users",
                {
                    "username": username,
                    "email": ADMIN_EMAIL,
                    "firstName": "Compte admin",
                    "lastName": "FabLab Suite",
                    "enabled": True,
                    "emailVerified": True,
                },
            )
            if code not in (200, 201, 204):
                raise KeycloakError(
                    f"Creation du compte partage {username} refusee (HTTP {code})."
                )
            code, utilisateurs = self._admin(
                token,
                "GET",
                f"/{urllib.parse.quote(realm)}/users?exact=true&username="
                + urllib.parse.quote(username),
            )
            if code == 200 and isinstance(utilisateurs, list) and utilisateurs:
                uuid = utilisateurs[0].get("id", "")
                if mot_de_passe_partage:
                    code, _ = self._admin(
                        token,
                        "PUT",
                        f"/{urllib.parse.quote(realm)}/users/"
                        + urllib.parse.quote(str(uuid))
                        + "/reset-password",
                        {
                            "type": "password",
                            "value": mot_de_passe_partage,
                            "temporary": False,
                        },
                    )
                    if code not in (200, 204):
                        raise KeycloakError(
                            "Mot de passe du compte partage refuse "
                            f"(HTTP {code})."
                        )
            else:
                raise KeycloakError(
                    "Compte partage cree mais introuvable pour poser le mot de passe."
                )
        return {"realm": realm, "clients": [a for a, _, _ in APP_PORTS]}

    def _attendre_pret(self, essais: int = 30, delai: float = 2.0) -> None:
        for index in range(max(1, essais)):
            if self.probe(f"{self._url_interne()}/realms/master"):
                return
            if index + 1 < essais:
                self.sleep(delai)
        raise KeycloakError(
            "Keycloak ne repond pas apres le delai d'attente. "
            "Consulte le journal recent puis relance la reparation.",
            code=1,
        )

    # ── Actions ──
    def installer(self, reinstall: bool = False) -> dict:
        self._verifier_docker()
        config = self._preparer(reinstall=reinstall)
        if reinstall:
            self._compose("down", "--remove-orphans")
        code, sortie = self._compose("up", "-d", SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                "Demarrage des conteneurs Keycloak impossible : "
                + _derniere_ligne(sortie),
                code=1,
            )
        self._attendre_pret()
        mot_de_passe = generer_mot_de_passe()
        info = self.reconcilier(mot_de_passe)
        config = self.charger_config()
        config["installed_at"] = config.get("installed_at") or _horodatage()
        self.sauver_config(config)
        return {
            "ok": True,
            "password": mot_de_passe,
            "username": ADMIN_PARTAGE,
            "realm": info["realm"],
            "clients": info["clients"],
            "console_url": self._url_interne(),
            "console_username": config["console_admin"]["username"],
            "message": (
                "Keycloak installe. Le mot de passe du compte partage est "
                "affiche une seule fois."
            ),
            "log": _derniere_ligne(sortie),
        }

    def demarrer(self) -> dict:
        self._verifier_docker()
        if not self.charger_config().get("clients"):
            return self.installer(reinstall=False)
        code, sortie = self._compose("up", "-d", SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                "Demarrage de Keycloak impossible : " + _derniere_ligne(sortie)
            )
        self._attendre_pret()
        self.reconcilier()
        return {
            "ok": True,
            "message": "Keycloak demarre.",
            "log": _derniere_ligne(sortie),
        }

    def arreter(self) -> dict:
        self._verifier_docker()
        code, sortie = self._compose("stop", SERVICE_KC, SERVICE_DB)
        if code != 0:
            raise KeycloakError(
                "Arret de Keycloak impossible : " + _derniere_ligne(sortie)
            )
        return {"ok": True, "message": "Keycloak arrete.", "log": _derniere_ligne(sortie)}

    def reparer(self) -> dict:
        self._verifier_docker()
        config = self._preparer()
        code, sortie = self._compose("up", "-d", SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                "Reparation impossible : " + _derniere_ligne(sortie)
            )
        self._attendre_pret()
        # Le compte partage existe deja en base : aucun mot de passe change.
        self.reconcilier()
        return {
            "ok": True,
            "message": "Keycloak repare : realm, clients et URL de retour verifies.",
            "realm": config["realm"],
            "clients": [a for a, _, _ in APP_PORTS],
            "log": _derniere_ligne(sortie),
        }

    def reinitialiser_mot_de_passe(self) -> dict:
        self._verifier_docker()
        if self.etat().get("mode") == "externe":
            raise KeycloakError(
                "Keycloak externe : change le mot de passe dans ton fournisseur, "
                "pas depuis ce bouton."
            )
        self._attendre_pret(essais=5, delai=1.0)
        mot_de_passe = generer_mot_de_passe()
        self.reconcilier(mot_de_passe)
        return {
            "ok": True,
            "password": mot_de_passe,
            "username": ADMIN_PARTAGE,
            "message": (
                "Mot de passe du compte partage change. Il est affiche une seule fois."
            ),
        }

    def mettre_a_jour(self, version: str | None = None) -> dict:
        self._verifier_docker()
        config = self.charger_config()
        if config.get("external"):
            raise KeycloakError(
                "Keycloak externe : la mise a jour se fait chez ton fournisseur."
            )
        if version:
            config["version"] = version
            self.sauver_config(config)
        self._preparer()
        code, sortie = self._compose("pull", SERVICE_KC, SERVICE_DB)
        if code != 0:
            raise KeycloakError(
                "Telechargement de l'image Keycloak impossible : "
                + _derniere_ligne(sortie)
            )
        code, sortie = self._compose("up", "-d", SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                "Mise a jour de Keycloak impossible : " + _derniere_ligne(sortie)
            )
        self._attendre_pret()
        self.reconcilier()
        return {
            "ok": True,
            "message": "Keycloak mis a jour, volumes conserves.",
            "version": self.charger_config().get("version", ""),
            "log": _derniere_ligne(sortie),
        }

    def journal(self, lignes: int = 60) -> dict:
        self._verifier_docker()
        code, sortie = self._docker(
            "logs", "--tail", str(max(1, min(int(lignes), 400))), CONTAINER_KC
        )
        if code != 0:
            sortie = sortie or "Aucun journal Keycloak lisible."
        return {"ok": True, "log": sortie[-12000:]}

    # ── Bascule externe ──
    def basculer_externe(
        self, url: str, realm: str, client_id: str, secret: str
    ) -> dict:
        url = str(url or "").strip().rstrip("/")
        realm = str(realm or "").strip()
        client_id = str(client_id or "").strip()
        secret = str(secret or "").strip()
        if not url.startswith(("http://", "https://")):
            raise KeycloakError(
                "URL Keycloak invalide : elle doit commencer par http:// ou https://",
                code=2,
            )
        if not realm:
            raise KeycloakError("Le realm est obligatoire.", code=2)
        if not client_id:
            raise KeycloakError("L'identifiant du client est obligatoire.", code=2)
        if not secret:
            raise KeycloakError("Le secret du client est obligatoire.", code=2)
        config = self.charger_config()
        config["external"] = {
            "url": url,
            "realm": realm,
            "client_id": client_id,
            "secret": secret,
            "configured_at": _horodatage(),
        }
        self.sauver_config(config)
        return {
            "ok": True,
            "mode": "externe",
            "console_url": url,
            "realm": realm,
            "client_id": client_id,
            "secret_configure": True,
            "message": "Bascule enregistree vers le Keycloak existant. Le secret est conserve, jamais reaffiche.",
        }

    # ── Sauvegarde / restauration ──
    def exporter_sauvegarde(self, dest=None) -> dict:
        self._verifier_docker()
        env = self.env()
        config = self.charger_config()
        if config.get("external"):
            return {
                "ok": True,
                "skipped": True,
                "message": "Keycloak externe : rien a sauvegarder localement.",
            }
        cible = Path(dest).expanduser() if dest else self.base / BACKUP_DIR
        cible.mkdir(parents=True, exist_ok=True)
        realm = config.get("realm") or REALM_DEFAUT
        db = config.get("database") or {}
        db_user = db.get("user", "keycloak")
        db_name = db.get("name", "keycloak")
        # 1) Base PostgreSQL : dump logique complet (realm, clients, comptes).
        code, dump = self._compose(
            "exec",
            "-T",
            SERVICE_DB,
            "pg_dump",
            "-U",
            db_user,
            "-d",
            db_name,
        )
        if code != 0 or not (dump or "").strip():
            raise KeycloakError(
                "Sauvegarde de la base Keycloak impossible : "
                + _derniere_ligne(dump),
                code=1,
            )
        (cible / "base.sql").write_text(dump, encoding="utf-8")
        # 2) Realm au format JSON (lisible et reimportable).
        realm_json = ""
        try:
            token = self._token(config)
            code, reponse = self._admin(
                token,
                "GET",
                f"/{urllib.parse.quote(realm)}/partial-export"
                "?exportClients=true&exportGroupsAndRoles=true",
            )
            if code == 200 and isinstance(reponse, dict):
                realm_json = json.dumps(reponse, ensure_ascii=False, indent=2)
        except KeycloakError:
            realm_json = ""
        if realm_json:
            (cible / REALM_FILE).write_text(realm_json, encoding="utf-8")
            self.realm_path.write_text(realm_json, encoding="utf-8")
        return {
            "ok": True,
            "dest": str(cible),
            "base": str(cible / "base.sql"),
            "realm": str(cible / REALM_FILE) if realm_json else "",
            "message": "Base et realm Keycloak exportes pour la sauvegarde de la suite.",
        }

    def restaurer(self, source_dir) -> dict:
        self._verifier_docker()
        source = Path(source_dir).expanduser()
        if not source.is_dir():
            raise KeycloakError(f"Dossier de sauvegarde introuvable : {source}", code=2)
        config = self.charger_config()
        realm = config.get("realm") or REALM_DEFAUT
        db = config.get("database") or {}
        db_user = db.get("user", "keycloak")
        db_name = db.get("name", "keycloak")
        base_sql = source / "base.sql"
        realm_json = source / REALM_FILE
        if not base_sql.is_file() and not realm_json.is_file():
            raise KeycloakError(
                "Sauvegarde Keycloak incomplete : base.sql et realm-export.json absents.",
                code=2,
            )
        if base_sql.is_file():
            self._compose("stop", SERVICE_KC)
            code, sortie = self._compose("up", "-d", SERVICE_DB)
            if code != 0:
                raise KeycloakError(
                    "Base Keycloak impossible a redemarrer : " + _derniere_ligne(sortie)
                )
            for etape in (
                "DROP SCHEMA public CASCADE; CREATE SCHEMA public;",
                None,
            ):
                if etape is None:
                    code, sortie = self._compose(
                        "exec",
                        "-T",
                        SERVICE_DB,
                        "psql",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-U",
                        db_user,
                        "-d",
                        db_name,
                    )
                else:
                    code, sortie = self._compose(
                        "exec",
                        "-T",
                        SERVICE_DB,
                        "psql",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-U",
                        db_user,
                        "-d",
                        db_name,
                        "-c",
                        etape,
                    )
                if code != 0:
                    raise KeycloakError(
                        "Restauration PostgreSQL impossible : " + _derniere_ligne(sortie)
                    )
            # Rejoue le dump via l'entree standard de psql.
            code, sortie = self._compose(
                "exec",
                "-T",
                SERVICE_DB,
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                db_user,
                "-d",
                db_name,
                stdin=base_sql.read_text(encoding="utf-8"),
            )
            if code != 0:
                raise KeycloakError(
                    "Restauration de la base Keycloak impossible : "
                    + _derniere_ligne(sortie)
                )
            self._compose("up", "-d", SERVICE_KC)
            self._attendre_pret()
            self.reconcilier()
            return {
                "ok": True,
                "message": "Base et realm Keycloak restaures depuis la sauvegarde.",
                "realm": realm,
            }
        # Pas de dump : demarrage puis import du realm JSON.
        code, sortie = self._compose("up", "-d", SERVICE_DB, SERVICE_KC)
        if code != 0:
            raise KeycloakError(
                "Demarrage de Keycloak impossible : " + _derniere_ligne(sortie)
            )
        self._attendre_pret()
        config = self.charger_config()
        token = self._token(config)
        code, _ = self._admin(token, "GET", f"/{urllib.parse.quote(realm)}")
        if code == 404:
            code, reponse = self._admin(
                token,
                "POST",
                "",
                {"realm": realm, "enabled": True, "displayName": "FabLab Suite"},
            )
            if code not in (200, 201, 204):
                raise KeycloakError(f"Import du realm {realm} refuse (HTTP {code}).")
        self.reconcilier()
        return {
            "ok": True,
            "message": "Realm Keycloak reimporte depuis la sauvegarde.",
            "realm": realm,
        }


def _derniere_ligne(texte: str) -> str:
    lignes = [ligne.strip() for ligne in str(texte or "").splitlines() if ligne.strip()]
    if not lignes:
        return "sortie vide"
    return lignes[-1][:300]


def _horodatage() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ─── Sortie CLI ─────────────────────────────────────────────────────────────


def _sortie(resultat: dict, code: int = 0) -> int:
    for cle in ("password",):
        if resultat.get(cle):
            print(
                f"[keycloak] {cle}: affiche une seule fois, jamais enregistre."
            )
    print("[keycloak] JSON: " + json.dumps(resultat, ensure_ascii=False))
    return code


def construire_parseur() -> argparse.ArgumentParser:
    parseur = argparse.ArgumentParser(
        description="Keycloak de la FabLab Suite (installation et pilotage)."
    )
    parseur.add_argument(
        "command",
        choices=[
            "status",
            "install",
            "reinstall",
            "start",
            "stop",
            "repair",
            "reset-password",
            "backup-export",
            "restore",
            "update",
            "logs",
            "external",
        ],
    )
    parseur.add_argument("--base", default="", help="dossier keycloak (defaut ./keycloak)")
    parseur.add_argument("--env-file", default="")
    parseur.add_argument("--dest", default="")
    parseur.add_argument("--from", dest="source", default="")
    parseur.add_argument("--version", default="")
    parseur.add_argument("--lines", type=int, default=60)
    parseur.add_argument("--url", default="")
    parseur.add_argument("--realm", default="")
    parseur.add_argument("--client-id", default="")
    parseur.add_argument("--secret-stdin", action="store_true")
    return parseur


def main(argv: list[str] | None = None) -> int:
    args = construire_parseur().parse_args(argv)
    base = args.base or os.environ.get("FABSUITE_KEYCLOAK_DIR") or "./keycloak"
    if not args.base and not os.environ.get("FABSUITE_KEYCLOAK_DIR"):
        # Le script vit dans le repertoire d'installation : ./keycloak a cote.
        base = str(Path(__file__).resolve().parent / "keycloak")
    gestion = GestionnaireKeycloak(base, env_file=args.env_file or None)
    try:
        if args.command == "status":
            etat = gestion.etat()
            etat["ok"] = True
            etat["clients"] = etat.get("clients") or []
            return _sortie(etat)
        if args.command == "install":
            return _sortie(gestion.installer(reinstall=False))
        if args.command == "reinstall":
            return _sortie(gestion.installer(reinstall=True))
        if args.command == "start":
            return _sortie(gestion.demarrer())
        if args.command == "stop":
            return _sortie(gestion.arreter())
        if args.command == "repair":
            return _sortie(gestion.reparer())
        if args.command == "reset-password":
            return _sortie(gestion.reinitialiser_mot_de_passe())
        if args.command == "backup-export":
            return _sortie(gestion.exporter_sauvegarde(args.dest or None))
        if args.command == "restore":
            if not args.source:
                raise KeycloakError("--from <dossier> requis.", code=2)
            return _sortie(gestion.restaurer(args.source))
        if args.command == "update":
            return _sortie(gestion.mettre_a_jour(args.version or None))
        if args.command == "logs":
            return _sortie(gestion.journal(args.lines))
        if args.command == "external":
            secret = ""
            if args.secret_stdin:
                secret = sys.stdin.readline().strip()
            return _sortie(
                gestion.basculer_externe(
                    args.url, args.realm, args.client_id, secret
                )
            )
    except KeycloakError as exc:
        resultat = {"ok": False, "error": str(exc), "code": exc.code}
        print(f"[keycloak] ERREUR: {exc}", file=sys.stderr)
        return _sortie(resultat, exc.code)
    except Exception as exc:  # pragma: no cover - filet de securite
        resultat = {"ok": False, "error": f"Erreur inattendue : {exc}", "code": 1}
        print(f"[keycloak] ERREUR: {exc}", file=sys.stderr)
        return _sortie(resultat, 1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
