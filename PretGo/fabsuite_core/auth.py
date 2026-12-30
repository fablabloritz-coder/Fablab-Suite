"""fabsuite_core.auth — compte administrateur commun à la suite FabLab.

Chaque application embarque une copie identique de ce module. Il fournit le
même contrat d'administration partout :

- aucun compte local créé automatiquement : le compte de secours local
  (identifiant et mot de passe) est celui réglé dans le lanceur / le CLI ;
- la connexion passe d'abord par Keycloak dès qu'il est configuré ; le compte
  local reste la porte de secours (lien discret ou panne de Keycloak) ;
- un cookie de session et une clé de signature propres à l'application ;
- le décorateur ``admin_required`` pour les pages et API d'administration.

L'administration ne bloque jamais l'usage courant : seules les pages et les
actions d'administration demandent une connexion.

Le mot de passe est stocké haché (werkzeug) dans ``<data_dir>/admin_auth.json``
avec des droits restreints. En l'absence de fichier, aucun mot de passe par
defaut n'est installé : le compte se configure depuis le lanceur ou par
``suite_admin.py``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import partial, wraps
from urllib.parse import quote, urlsplit

from flask import (
    Blueprint,
    Response,
    current_app,
    g,
    has_request_context,
    jsonify,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

try:  # package normal des cinq applications
    from . import suite_password
    from .security import chemin_interne
except ImportError:  # chargé comme fichier isolé (tests du noyau)
    import importlib.util as _importlib_util

    _spec = _importlib_util.spec_from_file_location(
        "fabsuite_suite_password",
        os.path.join(os.path.dirname(__file__), "suite_password.py"),
    )
    suite_password = _importlib_util.module_from_spec(_spec)
    _spec.loader.exec_module(suite_password)

    _spec_securite = _importlib_util.spec_from_file_location(
        "fabsuite_securite",
        os.path.join(os.path.dirname(__file__), "security.py"),
    )
    _securite = _importlib_util.module_from_spec(_spec_securite)
    sys.modules["fabsuite_securite"] = _securite
    _spec_securite.loader.exec_module(_securite)
    chemin_interne = _securite.chemin_interne

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "1234"
MIN_PASSWORD_LENGTH = 6
# Mots de passe courts et courants : refuses avec une phrase simple. La liste
# reste volontairement courte ; elle ne remplace pas une vraie politique.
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
    "Ce mot de passe est trop simple. Choisissez une phrase que vous seul "
    "connaissez, avec plusieurs mots."
)

def password_policy_error(new_password, current_password=None):
    """Règle unique des cinq applications, ou None si le mot de passe convient."""
    if not new_password or len(new_password) < MIN_PASSWORD_LENGTH:
        return (
            f"Le nouveau mot de passe doit faire au moins "
            f"{MIN_PASSWORD_LENGTH} caractères."
        )
    if new_password == DEFAULT_ADMIN_PASSWORD:
        return "Choisissez un mot de passe différent de 1234."
    if new_password.strip().lower() in COMMON_WEAK_PASSWORDS:
        return WEAK_PASSWORD_MESSAGE
    if current_password is not None and new_password == current_password:
        return "Le nouveau mot de passe doit être différent de l'actuel."
    return None


AUTH_FILENAME = "admin_auth.json"
SESSION_SECRET_CONTEXT = "fabsuite-session"
AUDIT_FILENAME = "audit.log"
AUDIT_MAX_BYTES = 2 * 1024 * 1024

# Limitation des tentatives de connexion : 5 échecs par IP et par quart
# d'heure. C'est la règle la plus stricte des deux historiques (FabInventory
# bloquait déjà 15 minutes) ; elle s'applique maintenant aux cinq applications.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_WINDOW_MINUTES = LOGIN_WINDOW_SECONDS // 60

# Expiration de session par inactivité. Un poste se connecte une fois pour la
# journée et reste connecté jusqu'à « Quitter le poste » : 24 h par défaut,
# le temps de couvrir une journée de travail sans nouvelle demande. Les
# réglages sensibles ont leur propre verrou court.
# La valeur est lue à chaque requête : 0 désactive l'expiration.
SESSION_IDLE_ENV = "FABSUITE_SESSION_IDLE_MINUTES"
SESSION_IDLE_DEFAULT_MINUTES = 24 * 60
SESSION_IDLE_MESSAGE = "Session expirée après inactivité. Reconnectez-vous."
_LAST_ACTIVITY_KEY = "last_activity"

# Verrou court de la zone des réglages d'administration : y entrer redemande
# le mot de passe, et le déverrouillage expire après 30 minutes même si la
# session normale reste ouverte. Les pages courantes ne demandent rien.
ADMIN_UNLOCK_ENV = "FABSUITE_ADMIN_UNLOCK_MINUTES"
ADMIN_UNLOCK_DEFAULT_MINUTES = 30
ADMIN_UNLOCK_MESSAGE = (
    "Confirmez votre mot de passe pour ouvrir les paramètres d'administration."
)
_UNLOCK_KEY = "admin_unlocked_at"

_STORE_LOCK = threading.RLock()
_FAILED_LOGINS = {}
_FAILED_LOCK = threading.Lock()
_AUDIT_LOCK = threading.Lock()

# Méthodes qui modifient l'état : elles exigent un jeton CSRF quand la
# requête porte un cookie de session.
CSRF_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


# ═══════════════════════════════════════════════════════════════════════════════
#  STOCKAGE DU COMPTE
# ═══════════════════════════════════════════════════════════════════════════════

def _is_werkzeug_hash(value):
    """Vrai pour un hash que ``check_password_hash`` sait vérifier."""
    return isinstance(value, str) and value.startswith(
        ("scrypt:", "pbkdf2:", "argon2:")
    )


def empreinte_reprise(password) -> str:
    """Empreinte vérifiable du mot de passe retapé pour une reprise.

    La session de reprise ne garde que ce hachage (werkzeug), jamais le mot
    de passe : il sert seulement à vérifier que la personne retape le même
    mot de passe pendant les quinze minutes de la reprise.
    """
    return generate_password_hash(password or "")


def reprise_correspond(retry, password) -> bool:
    """Vrai si le mot de passe retapé correspond à l'empreinte de reprise.

    L'ancien format (SHA-256 sans sel) n'est plus accepté : il ne permet pas
    de vérifier un mot de passe avec un vrai hachage, et il est impossible de
    le migrer sans le mot de passe. Une reprise ouverte avant la mise à jour
    demande donc de recommencer le changement.
    """
    empreinte = str((retry or {}).get("hash") or "")
    if not _is_werkzeug_hash(empreinte):
        return False
    try:
        return bool(check_password_hash(empreinte, password or ""))
    except (ValueError, TypeError):
        return False


class AdminAuth:
    """Compte administrateur unique, persisté dans un fichier JSON local."""

    def __init__(self, data_dir):
        self.data_dir = data_dir or "."
        self.path = os.path.join(self.data_dir, AUTH_FILENAME)

    # ── Lecture / écriture ──────────────────────────────────────────────────

    def _read(self):
        """Charge le compte ; retourne ``None`` si le fichier n'existe pas."""
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return None
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Fichier d'authentification illisible : {self.path}. "
                "Restaurez une sauvegarde ou réinitialisez le compte de secours "
                "depuis le lanceur (suite_admin.py)."
            ) from exc
        if not isinstance(data, dict) or not data.get("password_hash"):
            raise RuntimeError(
                f"Fichier d'authentification invalide : {self.path}. "
                "Restaurez une sauvegarde ou réinitialisez le compte de secours "
                "depuis le lanceur (suite_admin.py)."
            )
        return data

    def _load(self):
        """Charge le compte ; ``None`` s'il n'est pas encore configuré."""
        return self._read()

    def configured(self):
        """Vrai si un compte de secours local existe (aucun compte par défaut)."""
        try:
            return self._read() is not None
        except RuntimeError:
            return False

    def _write(self, data):
        """Écrit le compte de façon atomique, en lecture seule pour les autres."""
        os.makedirs(self.data_dir, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".admin_auth-", suffix=".tmp", dir=self.data_dir
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, self.path)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

    # ── Initialisation ──────────────────────────────────────────────────────

    def ensure_account(self, legacy_hash=None, legacy_must_change=None):
        """Reprend un compte existant lors d'une migration, jamais un défaut.

        Sans fichier local et sans hash existant repris, aucun compte n'est
        créé : le mot de passe de secours est celui réglé dans le lanceur ou
        par ``suite_admin.py``. Un ancien hash non vérifiable n'est pas
        remplacé par ``1234``.
        """
        with _STORE_LOCK:
            if self._read() is not None:
                return
            if not _is_werkzeug_hash(legacy_hash):
                return
            must_change = bool(legacy_must_change) if legacy_must_change is not None else False
            now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            self._write(
                {
                    "username": DEFAULT_ADMIN_USERNAME,
                    "password_hash": legacy_hash,
                    "must_change_password": must_change,
                    "session_version": 0,
                    "password_changed_at": now,
                    "updated_at": now,
                }
            )

    # ── Contrat public ──────────────────────────────────────────────────────

    def username(self):
        """Identifiant du compte de secours (stocké, sinon ``admin``)."""
        data = self._load()
        if not data:
            return DEFAULT_ADMIN_USERNAME
        return str(data.get("username") or DEFAULT_ADMIN_USERNAME).strip() or DEFAULT_ADMIN_USERNAME

    def must_change_password(self):
        data = self._load()
        return bool(data and data.get("must_change_password", False))

    def session_version(self):
        """Version de session persistée (0 pour un fichier antérieur)."""
        data = self._load()
        if not data:
            return 0
        try:
            return max(0, int(data.get("session_version", 0)))
        except (TypeError, ValueError):
            return 0

    def credential_changed_at(self):
        """Horodatage POSIX du dernier changement de mot de passe (0 si inconnu).

        Sert à la session partagée : un cookie émis avant ce changement ne doit
        pas rouvrir cette application. Les valeurs anciennes (sans fuseau) sont
        lues en UTC.
        """
        data = self._load()
        if not data:
            return 0.0
        raw = str(data.get("password_changed_at") or "").strip()
        if not raw:
            return 0.0
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return 0.0
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.timestamp()

    def verify(self, username, password):
        """Vérifie un couple identifiant / mot de passe.

        Un hash d'une ancienne méthode (``pbkdf2:`` d'une version antérieure
        de werkzeug) reste accepté, puis réenregistré avec la méthode
        courante à la première connexion réussie. Le mot de passe lui-même
        n'est jamais conservé.
        """
        data = self._load()
        if not data:
            return False
        expected = str(data.get("username") or DEFAULT_ADMIN_USERNAME)
        if (username or "").strip().lower() != expected.lower():
            return False
        try:
            valide = check_password_hash(data["password_hash"], password or "")
        except (ValueError, TypeError):
            return False
        if not valide:
            return False
        # 1234 n'ouvre jamais une application sans changement : un ancien
        # compte local resté sur ce mot de passe voit le changement réarmé.
        if password == DEFAULT_ADMIN_PASSWORD and not data.get(
            "must_change_password"
        ):
            with _STORE_LOCK:
                data["must_change_password"] = True
                data["updated_at"] = datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                )
                try:
                    self._write(data)
                except OSError:
                    pass
        self._reenregistrer_hash(data, password or "")
        return True

    def _reenregistrer_hash(self, data, password):
        """Réenregistre un hash d'ancienne méthode au format courant."""
        empreinte = str(data.get("password_hash") or "")
        if empreinte.startswith("scrypt:"):
            return
        try:
            nouveau = generate_password_hash(password)
        except (ValueError, TypeError):
            return
        with _STORE_LOCK:
            data["password_hash"] = nouveau
            data["updated_at"] = datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            )
            try:
                self._write(data)
            except OSError:
                pass

    def change_password(self, current_password, new_password):
        """Change le mot de passe. Retourne ``(ok, message)``."""
        with _STORE_LOCK:
            data = self._load()
            if not data:
                return False, (
                    "Aucun compte de secours local n'est configuré. "
                    "Configurez-le depuis le lanceur (suite_admin.py)."
                )
            try:
                valid_current = check_password_hash(
                    data["password_hash"], current_password or ""
                )
            except (ValueError, TypeError):
                valid_current = False
            if not valid_current:
                return False, "Le mot de passe actuel est incorrect."
            problem = password_policy_error(new_password, current_password)
            if problem:
                return False, problem
            now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            data["password_hash"] = generate_password_hash(new_password)
            data["must_change_password"] = False
            data["session_version"] = self.session_version() + 1
            data["password_changed_at"] = now
            data["updated_at"] = now
            # Changement local : le compte n'est plus celui écrit par le
            # lanceur pour les cinq applications.
            data.pop("suite_credential_id", None)
            self._write(data)
            return True, "Mot de passe modifié."

    def reset_password(self, new_password):
        """Remplace le mot de passe sans connaitre l'ancien.

        Réservé aux parcours de récupération déjà authentifiés par un jeton
        (ou par le CLI local). Incrémente ``session_version`` : toutes les
        sessions ouvertes sont révoquées. Retourne ``(ok, message)``.
        """
        problem = password_policy_error(new_password)
        if problem:
            return False, problem
        with _STORE_LOCK:
            data = self._load()
            now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            if not data:
                data = {
                    "username": DEFAULT_ADMIN_USERNAME,
                    "session_version": 0,
                    "password_changed_at": now,
                }
            data["password_hash"] = generate_password_hash(new_password)
            data["must_change_password"] = False
            data["session_version"] = self.session_version() + 1
            data["password_changed_at"] = now
            data["updated_at"] = now
            # Réinitialisation locale : le compte diverge des autres apps.
            data.pop("suite_credential_id", None)
            self._write(data)
        return True, "Mot de passe réinitialisé."


class AuditLog:
    """Journal JSONL append-only des actions sensibles, une ligne par événement.

    Le fichier reste dans le dossier de données de l'application, avec les
    mêmes droits restreints que le compte administrateur. Une seule rotation
    est conservée (``audit.log.1``) pour borner la place occupée.
    """

    def __init__(self, data_dir, app_name):
        self.data_dir = data_dir or "."
        self.path = os.path.join(self.data_dir, AUDIT_FILENAME)
        self.app_name = app_name

    def record(self, event, **fields):
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "app": self.app_name,
            "event": event,
        }
        entry.update(
            {key: value for key, value in fields.items() if value not in (None, "")}
        )
        try:
            line = json.dumps(entry, ensure_ascii=False, sort_keys=True)
            self._append(line + "\n")
        except (OSError, TypeError, ValueError):
            # Le journal ne doit jamais faire échouer une requête applicative.
            current_app.logger.warning(
                "Journal d'audit indisponible : %s", self.path, exc_info=True
            )

    def _append(self, line):
        os.makedirs(self.data_dir, exist_ok=True)
        with _AUDIT_LOCK:
            try:
                if os.path.getsize(self.path) >= AUDIT_MAX_BYTES:
                    os.replace(self.path, self.path + ".1")
            except OSError:
                pass
            fd = os.open(
                self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600
            )
            try:
                os.write(fd, line.encode("utf-8"))
            finally:
                os.close(fd)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass


# ═══════════════════════════════════════════════════════════════════════════════
#  SESSION
# ═══════════════════════════════════════════════════════════════════════════════

def _derive_app_secret(base_secret, app_name):
    """Dérive une clé de signature propre à l'application.

    Les applications peuvent partager ``FLASK_SECRET_KEY`` : chacune signe
    toutefois ses cookies avec une sous-clé différente. Un cookie PretGo
    copié sous le nom FabInventory est alors rejeté pour signature invalide,
    avant même la lecture des données de session.
    """
    material = f"{SESSION_SECRET_CONTEXT}:{app_name}".encode("utf-8")
    return hmac.new(
        str(base_secret).encode("utf-8"), material, hashlib.sha256
    ).hexdigest()


def _is_logged_in():
    return bool(session.get("admin_logged_in"))


def _session_version_value():
    """Version portée par le cookie ; 0 pour un cookie antérieur au champ."""
    try:
        return int(session.get("session_version", 0))
    except (TypeError, ValueError):
        return 0


def _store():
    store = current_app.extensions.get("fabsuite_auth")
    if store is None:
        raise RuntimeError(
            "Authentification FabSuite non initialisée : appeler init_admin_auth()."
        )
    return store


def change_current_password(current_password, new_password):
    """Change le mot de passe du compte connecté. Retourne ``(ok, message)``."""
    return _store().change_password(current_password, new_password)


def confirmer_mot_de_passe_admin(password):
    """Vérifie le mot de passe admin pour une action, sans toucher la session.

    Retourne ``(ok, message)``. La limitation des tentatives de connexion par
    IP s'applique aussi à ces confirmations ponctuelles.
    """
    ip = _client_ip()
    if _login_limited(ip):
        _audit("access_confirm_blocked")
        return False, (
            "Trop de tentatives. Réessayez dans "
            f"{LOGIN_WINDOW_MINUTES} minutes."
        )
    try:
        ok = bool(_store().verify(_store().username(), password or ""))
    except Exception:
        ok = False
    if ok:
        _clear_login_failures(ip)
        _audit("access_action_confirmed")
        return True, ""
    _record_login_failure(ip)
    _audit("access_action_confirm_failure")
    return False, "Mot de passe administrateur incorrect."


def _safe_next(value):
    """N'accepte qu'un chemin interne, jamais une redirection externe."""
    return chemin_interne(value or "")


def _requested_next():
    if request.method == "GET" and request.query_string:
        return request.full_path.rstrip("?")
    return request.path


def _frame_ancestors_from_env():
    """Origines autorisées à intégrer l'application (vide : même origine)."""
    raw = os.environ.get("FRAME_ANCESTORS", "")
    return tuple(
        origin for origin in raw.replace(",", " ").split() if origin
    )


def _wants_json():
    # Fabtrack expose aussi /missions/api et /stock/api : tout chemin qui
    # contient un segment api est appelé en JSON par le navigateur.
    if request.path == "/api" or "/api/" in request.path:
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _admin_login_url(next_url):
    """URL de connexion admin, avec repli pour les apps sans blueprint auth."""
    from werkzeug.routing import BuildError

    try:
        return url_for("fabsuite_admin.login", next=next_url)
    except BuildError:
        target = quote(next_url or "", safe="/")
        return f"/admin/login?next={target}"


def _sso_login_url(next_url):
    """URL FabDesk si le SSO est configure, sinon ``None`` (sans reseau)."""
    try:
        from . import oidc

        if oidc.configuration_depuis_env() is None:
            return None
        parametres = {"next": next_url}
        # « Changer de profil » demande la saisie d'un compte (prompt=login)
        # pour ne pas reconnecter silencieusement le compte précédent.
        if request.values.get("changer") == "1":
            parametres["prompt"] = "login"
        try:
            return url_for("oidc_sso.login", **parametres)
        except Exception:
            target = quote(next_url or "", safe="/")
            suffixe = "&prompt=login" if parametres.get("prompt") else ""
            return f"/oidc/login?next={target}{suffixe}"
    except Exception:
        return None


def _sso_logout_url():
    """Fin de session fournisseur, seulement si le SSO est reellement actif."""
    try:
        from . import oidc

        config = oidc.configuration_depuis_env()
        if config is None:
            return None
        try:
            from . import sso_mode

            if sso_mode.etat_actuel() != sso_mode.STATE_SSO:
                return None
        except Exception:
            return None
        from . import oidc_routes

        return oidc_routes.url_deconnexion_fournisseur(config)
    except Exception:
        return None


def admin_required(view):
    """Protège une page ou une API d'administration.

    Une page renvoie vers la connexion ; une API répond 401 en JSON.
    """
    @wraps(view)
    def decorated(*args, **kwargs):
        if not _is_logged_in():
            if _wants_json():
                return jsonify(error="Authentification administrateur requise"), 401
            return redirect(_admin_login_url(_requested_next()))
        return view(*args, **kwargs)

    # Marqueur lu par la garde de politique d'accès : un poste de comptoir ne
    # doit pas être invité à confirmer une action qui reste réservée à
    # l'administrateur ; le refus d'authentification existant garde la main.
    decorated.fabsuite_admin_required = True
    return decorated


# ═══════════════════════════════════════════════════════════════════════════════
#  LIMITATION DES TENTATIVES
# ═══════════════════════════════════════════════════════════════════════════════

def _client_ip():
    return request.remote_addr or "0.0.0.0"


def _audit(event, **fields):
    """Écrit un événement sans jamais inclure de secret ni de corps de requête."""
    store = current_app.extensions.get("fabsuite_audit")
    if store is None:
        return
    g.fabsuite_audit_done = True
    payload = {"ip": _client_ip(), "method": request.method, "path": request.path}
    if _is_logged_in():
        payload["user"] = (
            session.get("admin_username")
            or _store().username()
            or DEFAULT_ADMIN_USERNAME
        )
    payload.update(fields)
    store.record(event, **payload)


def _login_limited(ip):
    now = time.monotonic()
    with _FAILED_LOCK:
        hits = [
            stamp
            for stamp in _FAILED_LOGINS.get(ip, [])
            if now - stamp < LOGIN_WINDOW_SECONDS
        ]
        if hits:
            _FAILED_LOGINS[ip] = hits
        else:
            _FAILED_LOGINS.pop(ip, None)
        return len(hits) >= LOGIN_MAX_FAILURES


def _record_login_failure(ip):
    with _FAILED_LOCK:
        _FAILED_LOGINS.setdefault(ip, []).append(time.monotonic())


def _clear_login_failures(ip):
    with _FAILED_LOCK:
        _FAILED_LOGINS.pop(ip, None)


# ═══════════════════════════════════════════════════════════════════════════════
#  PAGES HTML (autonomes, même rendu dans toutes les applications)
# ═══════════════════════════════════════════════════════════════════════════════

_BASE_STYLE = """
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
padding:24px;background:#0f172a;background-image:radial-gradient(circle at 20% 10%,#1e3a8a55,transparent 45%),radial-gradient(circle at 85% 90%,#0f766e44,transparent 40%);
font-family:system-ui,-apple-system,"Segoe UI",Roboto,Inter,sans-serif;color:#0f172a}
.card{width:100%;max-width:420px;background:#fff;border-radius:18px;padding:32px 28px;
box-shadow:0 24px 60px -20px #0009}
.brand{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:22px}
.logo{height:40px;width:auto;display:flex;align-items:center;justify-content:flex-start}
.logo img{display:block;width:auto;height:40px;max-width:100%;object-fit:contain}
.logo--image{height:40px;width:auto;background:none}
@media(max-width:699.98px){.brand{gap:10px}.logo,.logo--image,.logo img{height:34px}h1{font-size:19px}}
h1{font-size:20px;margin:0}
.sub{font-size:13px;color:#64748b;margin:2px 0 0}
label{display:block;font-size:13px;font-weight:600;margin:0 0 6px;color:#334155}
input{width:100%;padding:12px 14px;border:1px solid #d5dbe5;border-radius:10px;font-size:15px;
background:#f8fafc;transition:border-color .15s,box-shadow .15s}
input:focus{outline:none;border-color:#2563eb;box-shadow:0 0 0 3px #2563eb22;background:#fff}
.field{margin-bottom:16px}
button{width:100%;padding:13px;border:0;border-radius:10px;background:#2563eb;color:#fff;
font-size:15px;font-weight:600;cursor:pointer;transition:background .15s}
button:hover{background:#1d4ed8}
.alert{border-radius:10px;padding:11px 13px;font-size:13px;margin-bottom:16px;line-height:1.45}
.error{background:#fef2f2;color:#b91c1c;border:1px solid #fecaca}
.info{background:#eff6ff;color:#1e40af;border:1px solid #bfdbfe}
.ok{background:#ecfdf5;color:#047857;border:1px solid #a7f3d0}
.warn{background:#fff7ed;color:#c2410c;border:1px solid #fed7aa}
.alert ul{margin:8px 0 0;padding-left:18px}
.alert li{margin:3px 0}
.back{display:block;text-align:center;margin-top:20px;font-size:13px;color:#64748b;text-decoration:none}
.back:hover{color:#2563eb}
.forgot{display:block;text-align:center;margin-top:14px;font-size:13px;color:#2563eb;text-decoration:none}
.forgot:hover{text-decoration:underline}
.note{text-align:center;font-size:12px;color:#94a3b8;margin:18px 0 0;line-height:1.5}
.hint{font-size:12px;color:#64748b;margin:6px 0 0}
.logout{display:block;text-align:center;margin-top:14px;font-size:13px;color:#b91c1c;text-decoration:none}
.sso-btn{display:block;text-align:center;padding:13px;border-radius:10px;background:#2563eb;color:#fff;font-size:15px;font-weight:600;text-decoration:none;transition:background .15s}
.sso-btn:hover{background:#1d4ed8}
.secours-lien{display:block;text-align:center;margin-top:16px;font-size:12px;color:#64748b;text-decoration:underline}
.secours-lien:hover{color:#2563eb}
"""

_LOGIN_TEMPLATE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Administration — {{ brand }}</title><style>{{ style }}</style></head>
<body>
<main class="card">
{# Bandeau partagé : visible seulement en mode secours (fournisseur SSO muet). #}
{% if fs_sso %}{% include "fabsuite_sso/bandeau.html" %}{% endif %}
  <div class="brand">{% if logo_url %}<div class="logo logo--image"><img src="{{ logo_url }}" alt="{{ brand }}"></div>{% endif %}
    <div><h1>Administration</h1><p class="sub">{{ brand }} · FabLab Suite</p></div></div>
  {% if notice %}<div class="alert info">{{ notice }}</div>{% endif %}
  {% if error %}<div class="alert error">{{ error }}</div>{% endif %}
  {% macro local_form() %}
  <form method="post" action="{{ action }}">
    <input type="hidden" name="next" value="{{ next }}">
    {% if local_secours %}<input type="hidden" name="secours" value="1">{% endif %}
    {% if csrf %}<input type="hidden" name="_csrf_token" value="{{ csrf }}">{% endif %}
    <div class="field"><label for="username">Identifiant</label>
      <input id="username" name="username" value="{{ username }}" autocomplete="username"
             autocapitalize="none" spellcheck="false" required autofocus></div>
    <div class="field"><label for="password">Mot de passe</label>
      <input id="password" type="password" name="password" autocomplete="current-password" required></div>
    <button type="submit">Se connecter</button>
  </form>
  {% if forgot_url %}<a class="forgot" href="{{ forgot_url }}">Mot de passe oublié ?</a>{% endif %}
  {% endmacro %}
  {% if auth_mode == 'sso' and not local_visible %}
  <div data-fabsuite-sso="page" data-fs-keycloak-only="1">
    <p class="sub" style="margin:0 0 16px">Connectez-vous avec votre compte FabDesk (Keycloak).</p>
    <a class="sso-btn" href="{{ sso_url }}">Se connecter avec FabDesk (Keycloak)</a>
    <a class="secours-lien" href="{{ secours_url }}" data-fs-secours-link="1">Keycloak indisponible ?</a>
  </div>
  {% elif auth_mode == 'sso' and local_visible %}
  <div class="alert warn" data-fs-local-rescue="1"><strong>Connexion locale de secours</strong> —
    ce formulaire utilise le compte de secours local, sans passer par Keycloak.</div>
  {% if local_configured %}{{ local_form() }}{% else %}
  <div class="alert info">Aucun compte de secours local n'est configuré. Réglez-le depuis
    le lanceur (« compte de secours ») ou avec <code>suite_admin.py</code>.</div>{% endif %}
  <a class="forgot" href="{{ sso_url }}">Retour à la connexion Keycloak</a>
  {% elif auth_mode == 'secours' %}
  <div class="alert warn" data-fs-secours-badge="1"><strong>Mode secours</strong> — Keycloak ne répond pas.
    Vous pouvez vous connecter avec le compte de secours local ; le mode normal revient
    automatiquement dès que Keycloak répond.</div>
  {% if local_configured %}{{ local_form() }}{% else %}
  <div class="alert info">Aucun compte de secours local n'est configuré. Réglez-le depuis
    le lanceur (« compte de secours ») ou avec <code>suite_admin.py</code>.</div>{% endif %}
  {% if sso_url %}<a class="forgot" href="{{ sso_url }}">Réessayer la connexion Keycloak</a>{% endif %}
  {% else %}
  <div class="alert warn" data-fs-local-badge="1" data-fs-keycloak-missing="1"><strong>Keycloak non configuré</strong> —
    l'application reste utilisable en mode secours local.</div>
  {% if local_configured %}{{ local_form() }}{% else %}
  <div class="alert info">Aucun compte de secours local n'est configuré. Réglez-le depuis
    le lanceur (« compte de secours ») ou avec <code>suite_admin.py</code>.</div>{% endif %}
  {% endif %}
  <a class="back" href="{{ back_url }}">← Retour à l'application</a>
  <p class="note">L'administration sert à configurer {{ brand }}.<br>Son usage courant reste accessible sans connexion.</p>
</main>
<script>
(function () {
  // La sortie du poste revient ici avec deconnexion=1 : aucun brouillon
  // de saisie ne doit rester pour la personne suivante.
  if (!/[?&]deconnexion=1/.test(location.search)) return;
  [window.sessionStorage, window.localStorage].forEach(function (mem) {
    try {
      Object.keys(mem).forEach(function (key) {
        if (key.indexOf('fabsuite:brouillon:') === 0) mem.removeItem(key);
      });
    } catch (e) {}
  });
  try {
    var propre = location.search
      .replace(/([?&])deconnexion=1&?/, '$1')
      .replace(/[?&]$/, '');
    history.replaceState(null, '', location.pathname + propre + location.hash);
  } catch (e) {}
})();
</script>
{{ csrf_form_script }}
</body></html>
"""

_PASSWORD_TEMPLATE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mot de passe — {{ brand }}</title><style>{{ style }}</style>
<link rel="stylesheet" href="/fabsuite/profil/profil.css"></head>
<body>
<main class="card">
{# Bandeau partagé : visible seulement en mode secours (fournisseur SSO muet). #}
{% if fs_sso %}{% include "fabsuite_sso/bandeau.html" %}{% endif %}
  <div class="brand">{% if logo_url %}<div class="logo logo--image"><img src="{{ logo_url }}" alt="{{ brand }}"></div>{% endif %}
    <div><h1>{{ title }}</h1><p class="sub">{{ brand }} · FabLab Suite</p></div></div>
  {% if suite_ok %}
  <div class="alert ok"><strong>✅ Mot de passe enregistré.</strong><br>
    {% if sso_active %}Ce changement touche seulement le compte de secours local de {{ brand }}.
    {% else %}Les sessions ouvertes sur les cinq applications sont fermées.{% endif %}</div>
  <a class="back" href="{{ next }}">Continuer vers {{ brand }} →</a>
  {% else %}
  {% if forced %}<div class="alert info">🔐 Pour terminer la première connexion, choisissez
    votre propre mot de passe. Le compte restera <strong>{{ username }}</strong>.</div>{% endif %}
  {% if sso_active %}<div class="alert info">🛡️ Le SSO est actif. Ce changement ne touche que les comptes de secours locaux.</div>
  {% else %}<div class="alert info">🔑 Ce mot de passe sera celui des cinq applications.</div>{% endif %}
  {% if error %}<div class="alert error">⚠️ {{ error }}</div>{% endif %}
  {% if suite_failed %}
  <div class="alert warn"><strong>⚠️ Certaines applications n'ont pas accepté le mot de passe.</strong>
    <ul>{% for echec in suite_failed %}<li><strong>{{ echec.label }}</strong> : {{ echec.cause }}</li>{% endfor %}</ul></div>
  <form method="post" action="{{ retry_action }}">
    <input type="hidden" name="next" value="{{ next }}">
    {% if csrf %}<input type="hidden" name="_csrf_token" value="{{ csrf }}">{% endif %}
    <div class="field"><label for="retry_new">Le même nouveau mot de passe</label>
      <input id="retry_new" type="password" name="new_password" autocomplete="new-password"
             minlength="{{ min_length }}" required>
      <p class="hint">Tape exactement le mot de passe que tu viens de choisir.</p></div>
    <div class="field"><label for="retry_confirm">Confirmer</label>
      <input id="retry_confirm" type="password" name="confirm_password" autocomplete="new-password"
             minlength="{{ min_length }}" required></div>
    <button type="submit">Réessayer ces applications</button>
  </form>
  <p class="hint">Tu peux aussi recommencer le changement complet ci-dessous.</p>
  {% endif %}
  <form method="post" action="{{ action }}">
    <input type="hidden" name="next" value="{{ next }}">
    {% if csrf %}<input type="hidden" name="_csrf_token" value="{{ csrf }}">{% endif %}
    <div class="field"><label for="current">Mot de passe actuel</label>
      <input id="current" type="password" name="current_password" autocomplete="current-password" required autofocus>
          {% if forced %}<p class="hint">Choisissez un mot de passe personnel pour terminer la première connexion.</p>{% endif %}</div>
    <div class="field"><label for="new">Nouveau mot de passe</label>
      <input id="new" type="password" name="new_password" autocomplete="new-password"
             minlength="{{ min_length }}" required>
      <p class="hint">Choisissez une phrase facile à retenir, avec au moins {{ min_length }} signes.</p></div>
    <div class="field"><label for="confirm">Confirmer le nouveau mot de passe</label>
      <input id="confirm" type="password" name="confirm_password" autocomplete="new-password"
             minlength="{{ min_length }}" required>
      <p class="hint">Tapez le même mot de passe une seconde fois.</p></div>
    <button type="submit">Enregistrer</button>
  </form>
  <a class="logout" href="{{ logout_url }}" data-fs-quitter-poste>Quitter le poste</a>
  {% endif %}
</main>
<script src="/fabsuite/profil/profil.js" defer></script>
{{ csrf_form_script }}
</body></html>
"""

_UNLOCK_TEMPLATE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Paramètres — {{ brand }}</title><style>{{ style }}</style></head>
<body>
<main class="card">
{# Bandeau partagé : visible seulement en mode secours (fournisseur SSO muet). #}
{% if fs_sso %}{% include "fabsuite_sso/bandeau.html" %}{% endif %}
  <div class="brand">{% if logo_url %}<div class="logo logo--image"><img src="{{ logo_url }}" alt="{{ brand }}"></div>{% endif %}
    <div><h1>Paramètres d'administration</h1><p class="sub">{{ brand }} · FabLab Suite</p></div></div>
  <p class="sub" style="margin:2px 0 18px">Saisissez le mot de passe administrateur. Le déverrouillage
    dure {{ minutes }} minutes. Vos pages habituelles ne demandent rien.</p>
  {% if error %}<div class="alert error">{{ error }}</div>{% endif %}
  <form method="post" action="{{ action }}">
    <input type="hidden" name="next" value="{{ next }}">
    {% if csrf %}<input type="hidden" name="_csrf_token" value="{{ csrf }}">{% endif %}
    <div class="field"><label for="password">Mot de passe</label>
      <input id="password" type="password" name="password" autocomplete="current-password" required autofocus></div>
    <button type="submit">Ouvrir les paramètres</button>
  </form>
  <a class="back" href="{{ back_url }}">← Retour à l'application</a>
</main>
{{ csrf_form_script }}
</body></html>
"""

_CSRF_ERROR_TEMPLATE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Formulaire expiré — {{ brand }}</title><style>{{ style }}</style></head>
<body>
<main class="card">
{# Bandeau partagé : visible seulement en mode secours (fournisseur SSO muet). #}
{% if fs_sso %}{% include "fabsuite_sso/bandeau.html" %}{% endif %}
  <h1>Formulaire expiré</h1>
  <p class="sub">La page a été ouverte trop longtemps ou le jeton de sécurité manque.</p>
  <p class="sub">Rechargez la page puis réessayez.</p>
  <a class="back" href="/">← Retour à l'application</a>
</main></body></html>
"""

# Formulaires de connexion, de mot de passe et de déverrouillage : le jeton
# caché peut venir d'une session expirée pendant que la page restait ouverte.
# Avant l'envoi, un jeton frais est demandé sans recharger la page ; si la
# demande échoue, le formulaire part comme avant et le serveur reste juge.
_CSRF_FORM_SCRIPT = Markup(r"""<script>
(function () {
  var forms = document.querySelectorAll('form');
  var refreshing = null;
  var sending = false;
  function refreshToken() {
    if (refreshing) return refreshing;
    refreshing = new Promise(function (resolve) {
      var fini = false;
      var minuteur = setTimeout(function () { terminer(null); }, 5000);
      function terminer(token) {
        if (fini) return;
        fini = true;
        clearTimeout(minuteur);
        resolve(token);
      }
      fetch('/admin/csrf-token', {
        method: 'GET',
        credentials: 'same-origin',
        headers: {'Accept': 'application/json'}
      }).then(function (response) {
        return response && response.ok ? response.json() : null;
      }).then(function (data) {
        terminer(data && data.csrf_token ? data.csrf_token : null);
      }).catch(function () {
        terminer(null);
      });
    });
    refreshing.then(function () { refreshing = null; });
    return refreshing;
  }
  Array.prototype.forEach.call(forms, function (form) {
    form.addEventListener('submit', function (event) {
      var input = form.querySelector('input[name="_csrf_token"]');
      if (!input || !window.fetch) return;
      event.preventDefault();
      // Un double clic pendant la demande de jeton ne soumet qu'une fois.
      if (sending) return;
      sending = true;
      refreshToken().then(function (token) {
        if (token) input.value = token;
        HTMLFormElement.prototype.submit.call(form);
      });
    });
  });
})();
</script>""")

# Injecté dans les pages : ajoute le jeton aux formulaires et aux appels
# fetch/jQuery de même origine. Le serveur reste seul juge de la validité.
_CSRF_SCRIPT = Markup(r"""<script>
(function () {
  var meta = document.querySelector('meta[name="csrf-token"]');
  if (!meta) return;
  var token = meta.getAttribute('content');
  function inject(root) {
    (root || document).querySelectorAll('form').forEach(function (form) {
      var method = (form.getAttribute('method') || 'get').toLowerCase();
      if (method !== 'post' || form.querySelector('input[name="_csrf_token"]')) return;
      var input = document.createElement('input');
      input.type = 'hidden';
      input.name = '_csrf_token';
      input.value = token;
      form.appendChild(input);
    });
  }
  function scan(node) {
    if (!node || node.nodeType !== 1) return;
    if (node.tagName === 'FORM') inject(node.parentNode || document);
    else if (node.querySelectorAll) inject(node);
  }
  inject(document);
  if (window.MutationObserver) {
    new MutationObserver(function (mutations) {
      mutations.forEach(function (m) {
        Array.prototype.forEach.call(m.addedNodes, scan);
      });
    }).observe(document.documentElement, {childList: true, subtree: true});
  }
  var originalFetch = window.fetch;
  var refreshingToken = null;
  function updateToken(value) {
    if (!value) return;
    token = value;
    if (meta) meta.setAttribute('content', token);
  }
  function refreshToken() {
    // Une seule demande de jeton frais pour toutes les requêtes rejetées en
    // même temps (plusieurs widgets rendus en parallèle).
    if (refreshingToken) return refreshingToken;
    refreshingToken = originalFetch.call(window, '/admin/csrf-token', {
      method: 'GET',
      credentials: 'same-origin',
      headers: {'Accept': 'application/json'}
    }).then(function (response) {
      return response && response.ok ? response.json() : null;
    }).then(function (data) {
      if (data && data.csrf_token) {
        updateToken(data.csrf_token);
        return data.csrf_token;
      }
      return null;
    }).catch(function () {
      return null;
    }).then(function (value) {
      refreshingToken = null;
      return value;
    });
    return refreshingToken;
  }
  function bodyReplayable(input, init) {
    if (!init || !init.body) {
      return !(typeof Request !== 'undefined' && input instanceof Request
               && input.body);
    }
    var body = init.body;
    if (typeof body === 'string') return true;
    if (typeof URLSearchParams !== 'undefined' && body instanceof URLSearchParams) return true;
    if (typeof FormData !== 'undefined' && body instanceof FormData) return true;
    if (typeof Blob !== 'undefined' && body instanceof Blob) return true;
    if (typeof ArrayBuffer !== 'undefined'
        && (body instanceof ArrayBuffer || ArrayBuffer.isView(body))) return true;
    return false;
  }
  function isCsrfFailure(response) {
    if (!response || response.status !== 403 || !response.clone) {
      return Promise.resolve(false);
    }
    return response.clone().json().then(function (data) {
      return !!(data && data.error && /jeton csrf/i.test(String(data.error)));
    }).catch(function () {
      return false;
    });
  }
  function retryWithFreshToken(input, init, freshToken) {
    var nextInit = {};
    Object.keys(init).forEach(function (key) { nextInit[key] = init[key]; });
    var sourceHeaders = nextInit.headers
      || (typeof Request !== 'undefined' && input instanceof Request ? input.headers : undefined);
    var headers = new Headers(sourceHeaders);
    headers.set('X-CSRF-Token', freshToken);
    nextInit.headers = headers;
    return originalFetch.call(window, input, nextInit);
  }
  function handleWriteResponse(response) {
    // Une écriture réussie vide le brouillon de la page.
    if (response && response.ok && window.FabSuiteBrouillon) {
      window.FabSuiteBrouillon.clear();
    }
    // Connexion admin demandée : garder la saisie avant la redirection.
    if (response && response.status === 401 && window.FabSuiteBrouillon
        && window.FabSuiteBrouillon.save) {
      window.FabSuiteBrouillon.save();
    }
    // Réglages verrouillés : la page suit le lien de déverrouillage.
    if (response && response.status === 403 && response.clone) {
      response.clone().json().then(function (data) {
        if (data && data.unlock_url) window.location.href = data.unlock_url;
      }).catch(function () {});
    }
    return response;
  }
  if (originalFetch) {
    window.fetch = function (input, init) {
      init = init || {};
      var method = (init.method || (input && input.method) || 'GET').toUpperCase();
      var safeMethod = method === 'GET' || method === 'HEAD' || method === 'OPTIONS';
      if (!safeMethod) {
        var headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
        if (!headers.has('X-CSRF-Token')) headers.set('X-CSRF-Token', token);
        init.headers = headers;
      }
      var sent = originalFetch.call(this, input, init);
      if (safeMethod) return sent;
      return sent.then(function (response) {
        // Jeton CSRF périmé (session expirée ou renouvelée pendant que la
        // page restait ouverte) : un jeton frais est demandé, puis la requête
        // est rejouée une seule fois. Pas de rejeu si le corps n'est pas
        // réutilisable ; le serveur reste seul juge de la validité.
        return isCsrfFailure(response).then(function (csrfFailure) {
          if (!csrfFailure || !bodyReplayable(input, init)) return response;
          return refreshToken().then(function (freshToken) {
            if (!freshToken) return response;
            return retryWithFreshToken(input, init, freshToken);
          });
        });
      }).then(handleWriteResponse);
    };
  }
  function setupJQuery() {
    if (!window.jQuery || !window.jQuery.ajaxSetup) return false;
    window.jQuery.ajaxSetup({headers: {'X-CSRF-Token': token}});
    window.jQuery(document).on('ajaxSend', function (_event, xhr) {
      xhr.setRequestHeader('X-CSRF-Token', token);
    });
    return true;
  }
  if (!setupJQuery()) {
    document.addEventListener('DOMContentLoaded', setupJQuery);
  }
})();
</script>
<script>
/*
 * Brouillon de saisie : ne jamais perdre un formulaire à cause d'une
 * connexion expirée. Les valeurs sont gardées dans le stockage de l'onglet
 * (sessionStorage), puis restaurées au retour sur la même page, y compris les
 * champs créés après coup (cartes d'action, lignes ajoutées). Le brouillon
 * disparaît après une écriture réussie et au plus tard après deux heures.
 */
(function () {
  var PREFIX = 'fabsuite:brouillon:';
  var MAX_AGE = 2 * 60 * 60 * 1000;
  var SKIP = ['password', 'file', 'hidden', 'submit', 'button', 'reset',
              'image', 'search'];
  var timer = null;
  var soumis = false;
  var entry = null;
  var restaureDiffuse = false;
  var noticeShown = false;
  var observer = null;
  var observerTimer = null;
  var observerStop = null;
  var touched = typeof WeakSet === 'function' ? new WeakSet() : null;

  function storage() {
    try { return window.sessionStorage; } catch (e) { return null; }
  }
  function storageKey() { return PREFIX + location.pathname + location.search; }
  function consumeServerMarker() {
    // Formulaire pleine page : le serveur depose un marqueur apres une
    // ecriture reussie, et le brouillon de la page envoyee disparait.
    var marque = document.cookie.match(
      /(?:^|;\s*)fabsuite_brouillon_soumis=([^;]*)/);
    if (!marque) return;
    var cible = PREFIX + decodeURIComponent(marque[1]);
    var mem = storage();
    if (mem) {
      try { mem.removeItem(cible); } catch (e) {}
    }
    document.cookie = 'fabsuite_brouillon_soumis=; Max-Age=0; path=/';
    // Seule la page d'origine de l'ecriture est marquee : une autre page
    // (destination de la redirection) garde son propre brouillon.
    if (cible === storageKey()) {
      entry = null;
      soumis = true;
    }
  }
  function usable(el) {
    if (!el || !el.tagName) return false;
    var tag = el.tagName.toLowerCase();
    if (tag !== 'input' && tag !== 'select' && tag !== 'textarea') return false;
    if (el.disabled || el.readOnly) return false;
    if (el.hasAttribute('data-no-draft')) return false;
    if (!el.id && !el.name && !el.getAttribute('data-draft-key')) return false;
    if (tag === 'input' && SKIP.indexOf((el.type || '').toLowerCase()) !== -1) {
      // Un champ caché ne peut entrer dans le brouillon que sur demande
      // explicite : un identifiant de fiche doit survivre à la reconnexion.
      if (!(el.type === 'hidden' && (el.hasAttribute('data-draft-keep') ||
          el.hasAttribute('data-draft-key')))) return false;
    }
    return true;
  }
  function draftKeyOf(el, indexes) {
    var dk = el.getAttribute('data-draft-key');
    if (dk) return 'key:' + dk;
    if (el.id) return el.id;
    var name = el.name || '';
    if (!name) return '';
    var type = (el.type || '').toLowerCase();
    if (el.tagName.toLowerCase() === 'input' && type === 'radio') {
      return 'radio:' + name;
    }
    // Champs répétés (lignes d'objets, cases à cocher) : clé stable par rang.
    var base = 'name:' + name;
    var idx = indexes ? (indexes[base] || 0) : 0;
    if (indexes) indexes[base] = idx + 1;
    return idx === 0 ? base : base + ':' + idx;
  }
  function fieldMap() {
    var map = [];
    var indexes = {};
    Array.prototype.forEach.call(
      document.querySelectorAll('input, select, textarea'),
      function (el) {
        if (!usable(el)) return;
        var key = draftKeyOf(el, indexes);
        if (key) map.push({el: el, key: key});
      }
    );
    return map;
  }
  function isDone(el) {
    return el.getAttribute('data-fs-draft-done') === '1' ||
      (touched && touched.has(el));
  }
  function markDone(el) {
    try { el.setAttribute('data-fs-draft-done', '1'); } catch (e) {}
    if (touched) { try { touched.add(el); } catch (e) {} }
  }
  function collect() {
    var data = {};
    var seen = 0;
    fieldMap().forEach(function (item) {
      var el = item.el;
      var key = item.key;
      var type = (el.type || '').toLowerCase();
      if (type === 'radio') {
        if (!el.checked) return;
        data[key] = el.value;
        seen += 1;
        return;
      }
      if (type === 'checkbox') {
        if (!el.checked) return;
        data[key] = true;
        seen += 1;
        return;
      }
      if (el.value === '') return;
      data[key] = el.value;
      seen += 1;
    });
    return seen ? {ts: Date.now(), data: data} : null;
  }
  function save() {
    var mem = storage();
    if (!mem || soumis) return;
    if (timer) { clearTimeout(timer); timer = null; }
    try {
      var snapshot = collect();
      if (snapshot) {
        mem.setItem(storageKey(), JSON.stringify(snapshot));
        entry = snapshot;
      } else {
        mem.removeItem(storageKey());
        entry = null;
      }
    } catch (e) {}
  }
  function schedule() {
    soumis = false;
    if (timer) clearTimeout(timer);
    timer = setTimeout(save, 400);
  }
  function clear() {
    // Une écriture a réussi : ce brouillon ne doit jamais revenir, sinon le
    // formulaire ressusciterait une fiche déjà enregistrée (doublon).
    soumis = true;
    entry = null;
    if (timer) { clearTimeout(timer); timer = null; }
    var mem = storage();
    if (!mem) return;
    try { mem.removeItem(storageKey()); } catch (e) {}
  }
  function clearAll() {
    entry = null;
    [window.sessionStorage, window.localStorage].forEach(function (mem) {
      if (!mem) return;
      try {
        Object.keys(mem).forEach(function (key) {
          if (key.indexOf(PREFIX) === 0) mem.removeItem(key);
        });
      } catch (e) {}
    });
  }
  function purgeAfterLogout() {
    // La sortie du poste revient avec deconnexion=1 : rien ne reste pour le
    // prochain utilisateur du poste.
    if (!/[?&]deconnexion=1/.test(location.search)) return;
    clearAll();
    try {
      var propre = location.search
        .replace(/([?&])deconnexion=1&?/, '$1')
        .replace(/[?&]$/, '');
      history.replaceState(null, '', location.pathname + propre + location.hash);
    } catch (e) {}
  }
  function notice(el) {
    if (typeof window.showToast === 'function') {
      window.showToast('Saisie restaurée après reconnexion.', 'info');
      return;
    }
    if (!document.body) return;
    var box = document.createElement('div');
    box.setAttribute('role', 'status');
    box.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2000;' +
      'max-width:320px;padding:12px 14px;border-radius:10px;background:#0f172a;' +
      'color:#fff;font:14px/1.4 system-ui,sans-serif;box-shadow:0 8px 24px #0006';
    box.textContent = 'Saisie restaurée après reconnexion.';
    document.body.appendChild(box);
    setTimeout(function () { box.remove(); }, 9000);
  }
  function openHost(el) {
    if (!el || !el.closest) return;
    var host = el.closest('.modal, dialog, [role="dialog"]');
    if (!host) return;
    if (host.classList.contains('show') || host.hasAttribute('open')) return;
    if (window.bootstrap && window.bootstrap.Modal) {
      try { window.bootstrap.Modal.getOrCreateInstance(host).show(); return; }
      catch (e) {}
    }
    host.classList.add('show');
    host.style.display = 'block';
    host.removeAttribute('aria-hidden');
  }
  function estCache(el) {
    return el.tagName.toLowerCase() === 'input' &&
      (el.type || '').toLowerCase() === 'hidden';
  }
  function applyEntry(targetEntry) {
    var first = null;
    var visibleFirst = null;
    var filled = [];
    fieldMap().forEach(function (item) {
      var el = item.el;
      var key = item.key;
      if (!Object.prototype.hasOwnProperty.call(targetEntry.data, key)) return;
      var value = targetEntry.data[key];
      var type = (el.type || '').toLowerCase();
      if (isDone(el)) return;
      if (type === 'radio') {
        if (el.value === value) {
          if (!el.checked) {
            el.checked = true;
            filled.push(el);
            first = first || el;
            if (!estCache(el)) visibleFirst = visibleFirst || el;
          }
          markDone(el);
        }
        return;
      }
      if (type === 'checkbox') {
        if (value === true && !el.checked) {
          el.checked = true;
          filled.push(el);
          first = first || el;
          if (!estCache(el)) visibleFirst = visibleFirst || el;
          markDone(el);
        } else if (value === true || value === false) {
          markDone(el);
        }
        return;
      }
      if (el.tagName.toLowerCase() === 'select') {
        if (el.value === value) { markDone(el); return; }
        var trouve = false;
        Array.prototype.forEach.call(el.options, function (option) {
          if (option.value === value) trouve = true;
        });
        // Liste encore vide ou remplie après coup : on réessaiera.
        if (!trouve) return;
        el.value = value;
        markDone(el);
        filled.push(el);
        first = first || el;
        if (!estCache(el)) visibleFirst = visibleFirst || el;
        return;
      }
      if (el.value === value) { markDone(el); return; }
      el.value = value;
      markDone(el);
      filled.push(el);
      first = first || el;
      if (!estCache(el)) visibleFirst = visibleFirst || el;
    });
    return {first: first, visibleFirst: visibleFirst, filled: filled};
  }
  function diffuser(nom, result) {
    try {
      document.dispatchEvent(new CustomEvent(nom, {
        detail: {data: entry ? entry.data : {}, first: result.visibleFirst || result.first}
      }));
    } catch (e) {}
  }
  function traiter(result) {
    if (!result || !result.filled.length) return;
    if (result.visibleFirst && !noticeShown) {
      noticeShown = true;
      // Un champ peut être dans une fenêtre fermée : on la rouvre.
      openHost(result.visibleFirst);
      notice(result.visibleFirst);
      try { result.visibleFirst.focus({preventScroll: true}); } catch (e) {}
    }
    if (!restaureDiffuse && result.visibleFirst) {
      restaureDiffuse = true;
      diffuser('fabsuite:brouillon-restaure', result);
    } else {
      diffuser('fabsuite:brouillon-applique', result);
    }
  }
  function restaurerDynamique() {
    if (!entry || soumis) return false;
    var result = applyEntry(entry);
    traiter(result);
    return result.filled.length > 0;
  }
  function surveiller() {
    if (observer || !window.MutationObserver || !document.documentElement) return;
    observer = new MutationObserver(function () {
      if (observerTimer) return;
      observerTimer = setTimeout(function () {
        observerTimer = null;
        restaurerDynamique();
      }, 60);
    });
    observer.observe(document.documentElement, {childList: true, subtree: true});
    if (!observerStop) observerStop = setTimeout(function () {
      if (observer) { observer.disconnect(); observer = null; }
    }, 15000);
  }
  function loadEntry() {
    var mem = storage();
    if (!mem) return;
    var raw = null;
    try { raw = mem.getItem(storageKey()); } catch (e) { return; }
    if (!raw) return;
    var parsed = null;
    try { parsed = JSON.parse(raw); } catch (e) { clear(); return; }
    if (!parsed || !parsed.data || !parsed.ts || Date.now() - parsed.ts > MAX_AGE) {
      clear();
      return;
    }
    entry = parsed;
  }
  function restore() {
    if (!entry) return;
    restaurerDynamique();
    surveiller();
    // Les listes sont parfois remplies après coup (catégories, services).
    setTimeout(restaurerDynamique, 300);
    setTimeout(restaurerDynamique, 1200);
    setTimeout(restaurerDynamique, 3000);
  }
  function valeur(el) {
    if (!entry || !entry.data || !el) return undefined;
    var map = fieldMap();
    for (var i = 0; i < map.length; i += 1) {
      if (map[i].el === el) return entry.data[map[i].key];
    }
    return undefined;
  }
  function nombreValeursNom(name) {
    if (!entry || !entry.data || !name) return 0;
    var base = 'name:' + name;
    var max = 0;
    Object.keys(entry.data).forEach(function (key) {
      if (key === base) max = Math.max(max, 1);
      else if (key.indexOf(base + ':') === 0) {
        var n = parseInt(key.slice(base.length + 1), 10);
        if (!isNaN(n)) max = Math.max(max, n + 1);
      }
    });
    return max;
  }

  function surFrappe(event) {
    var cible = event.target;
    if (cible && cible.setAttribute) markDone(cible);
    schedule();
  }
  document.addEventListener('input', surFrappe, true);
  document.addEventListener('change', surFrappe, true);
  document.addEventListener('submit', function () {
    // Le brouillon est garde au cas ou la session expire pendant l'envoi,
    // mais la navigation qui suit ne le reecrit pas : sinon il reviendrait
    // apres une ecriture reussie (le marqueur serveur l'a deja efface).
    save();
    soumis = true;
  }, true);
  window.addEventListener('pagehide', save);
  window.addEventListener('beforeunload', save);
  consumeServerMarker();
  purgeAfterLogout();
  loadEntry();
  window.FabSuiteBrouillon = {
    clear: clear,
    clearAll: clearAll,
    save: save,
    appliquer: restaurerDynamique,
    valeur: valeur,
    nombreValeursNom: nombreValeursNom,
    data: function () { return entry && entry.data ? entry.data : null; }
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', restore);
  } else {
    restore();
  }
})();
</script>""")


# Nom public : les applications qui gardent leur propre gabarit injectent le
# même script sans en recopier le contenu.
CSRF_SCRIPT = _CSRF_SCRIPT


def mark_draft_saved(response):
    """Efface le brouillon d'un formulaire pleine page après une écriture.

    Un POST classique ne passe pas par ``fetch`` : le serveur dépose un
    marqueur court que le script de brouillon consomme au chargement suivant.
    La clé est la page d'origine (``Referer`` de même origine, chemin et
    requête), pas l'action du formulaire : une page peut envoyer vers une autre
    route. Une redirection vers la connexion ou le déverrouillage, ou qui porte
    un message d'erreur, ne compte pas comme une écriture réussie.
    """
    if request.method not in CSRF_METHODS or not (300 <= response.status_code < 400):
        return response
    # La connexion et le déverrouillage ne sont pas des saisies de formulaire.
    if (request.endpoint or "").startswith("fabsuite_admin."):
        return response
    location = response.headers.get("Location", "")
    if "login" in location or "unlock" in location:
        return response
    for category, _message in session.get("_flashes") or ():
        if category in ("error", "danger"):
            return response
    referrer = urlsplit(request.referrer or "")
    if referrer.netloc and referrer.netloc != request.host:
        return response
    page = referrer.path or request.path
    if referrer.query:
        page += "?" + referrer.query
    response.set_cookie(
        "fabsuite_brouillon_soumis",
        quote(page),
        max_age=60,
        path="/",
        samesite="Lax",
        httponly=False,
    )
    return response


def _csrf_value():
    """Token CSRF partagé avec les applications qui en utilisent un (PretGo)."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def _render_login(
    brand,
    back_url,
    next_url,
    error=None,
    forgot_url=None,
    logo_url=None,
    notice=None,
):
    sso_url = _sso_login_url(next_url)
    try:
        from . import sso_mode

        etat = sso_mode.etat_actuel()
    except Exception:
        etat = "local"
    if sso_url and etat == "sso":
        auth_mode = "sso"
        # Le formulaire local ne s'affiche que par le lien discret
        # « Keycloak indisponible ? » ou après un POST local en échec.
        local_visible = (
            request.args.get("secours") == "1"
            or request.values.get("secours") == "1"
            or request.method == "POST"
        )
    elif sso_url and etat == "secours":
        auth_mode = "secours"
        local_visible = True
    else:
        auth_mode = "local"
        local_visible = True
    return render_template_string(
        _LOGIN_TEMPLATE,
        style=_BASE_STYLE,
        brand=brand,
        action=url_for("fabsuite_admin.login"),
        back_url=back_url,
        next=next_url,
        error=error,
        notice=notice,
        auth_mode=auth_mode,
        local_visible=local_visible,
        local_secours=(auth_mode == "sso"),
        local_configured=_store().configured(),
        sso_url=sso_url,
        secours_url=url_for("fabsuite_admin.login", next=next_url, secours=1),
        username=_store().username(),
        csrf=_csrf_value(),
        forgot_url=forgot_url,
        logo_url=logo_url,
        csrf_form_script=_CSRF_FORM_SCRIPT,
    )


def _resolve_forgot_url(provider):
    """Retourne un lien interne sur, ou None si le fournisseur echoue."""
    if not provider:
        return None
    try:
        value = provider() if callable(provider) else provider
    except Exception:
        return None
    return _safe_next(value)


def _suite_failed_panel(result):
    """Liste prête pour l'écran : nom lisible et cause, jamais un code."""
    return [
        {
            "app": echec.get("app"),
            "label": suite_password.app_label(echec.get("app")),
            "cause": echec.get("cause") or "cause inconnue",
        }
        for echec in (result or {}).get("failed") or []
    ]


def _render_password(
    brand,
    next_url,
    error=None,
    logo_url=None,
    suite_failed=None,
    suite_ok=False,
):
    forced = bool(session.get("must_change_password")) or _store().must_change_password()
    return render_template_string(
        _PASSWORD_TEMPLATE,
        style=_BASE_STYLE,
        brand=brand,
        title="Première connexion" if forced else "Mot de passe administrateur",
        forced=forced,
        username=_store().username(),
        action=url_for("fabsuite_admin.password"),
        retry_action=url_for("fabsuite_admin.password_retry"),
        logout_url=url_for("fabsuite_admin.logout"),
        next=next_url,
        error=error,
        sso_active=_shared_sso_active(),
        suite_failed=suite_failed or [],
        suite_ok=suite_ok,
        min_length=MIN_PASSWORD_LENGTH,
        csrf=_csrf_value(),
        logo_url=logo_url,
        csrf_form_script=_CSRF_FORM_SCRIPT,
    )


def _render_unlock(brand, back_url, next_url, error=None, logo_url=None):
    return render_template_string(
        _UNLOCK_TEMPLATE,
        style=_BASE_STYLE,
        brand=brand,
        action=url_for("fabsuite_admin.unlock"),
        back_url=back_url,
        next=next_url,
        error=error,
        minutes=_unlock_limit_seconds() // 60 or ADMIN_UNLOCK_DEFAULT_MINUTES,
        csrf=_csrf_value(),
        logo_url=logo_url,
        csrf_form_script=_CSRF_FORM_SCRIPT,
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  BLUEPRINT
# ═══════════════════════════════════════════════════════════════════════════════

def _build_blueprint(
    brand, login_redirect, forgot_password_url=None, logo_url=None, app_name=None
):
    bp = Blueprint("fabsuite_admin", __name__, url_prefix="/admin")

    @bp.route("/login", methods=["GET", "POST"])
    def login():
        try:
            from . import sso_mode
        except Exception:
            sso_mode = None

        if (
            sso_mode is not None
            and request.method == "POST"
            and sso_mode.etat_actuel() == sso_mode.STATE_SSO
            and not sso_mode.connexion_locale_autorisee()
        ):
            # Accès local fermé en mode Keycloak : la page ne propose que
            # Keycloak, et un ancien formulaire ne peut pas contourner.
            cible = _sso_login_url(
                _safe_next(request.values.get("next")) or login_redirect
            )
            if cible:
                return redirect(cible)
        next_url = _safe_next(request.values.get("next")) or login_redirect
        # Message posé par l'expiration d'inactivité (voir _expire_idle_session).
        notice = (
            SESSION_IDLE_MESSAGE
            if request.args.get("session") == "expired"
            else None
        )

        if _is_logged_in():
            if session.get("must_change_password"):
                return redirect(
                    url_for("fabsuite_admin.password", next=next_url)
                )
            return redirect(next_url)

        error = None
        if request.method == "POST":
            ip = _client_ip()
            if _login_limited(ip):
                _audit("login_blocked")
                error = (
                    "Trop de tentatives. Réessayez dans "
                    f"{LOGIN_WINDOW_MINUTES} minutes."
                )
            else:
                username = request.form.get("username", "")
                password = request.form.get("password", "")
                if _store().verify(username, password):
                    _clear_login_failures(ip)
                    session.clear()
                    session["admin_logged_in"] = True
                    session.permanent = True
                    session[_LAST_ACTIVITY_KEY] = time.time()
                    # La connexion vaut identification : la zone des réglages
                    # s'ouvre immédiatement (verrou à nouveau après 30 min).
                    session[_UNLOCK_KEY] = time.time()
                    session["session_version"] = _store().session_version()
                    session["must_change_password"] = (
                        _store().must_change_password()
                    )
                    # Mode administration locale : le même cookie ouvre les
                    # cinq applications de la suite (voir plus bas).
                    mark_shared_session(
                        app_name or current_app.name,
                        _store().session_version(),
                        username=username,
                    )
                    _audit("login_success")
                    if session["must_change_password"]:
                        return redirect(
                            url_for("fabsuite_admin.password", next=next_url)
                        )
                    return redirect(next_url)
                _record_login_failure(ip)
                _audit("login_failure")
                error = "Identifiant ou mot de passe incorrect."
        return _render_login(
            brand,
            login_redirect,
            next_url,
            error,
            _resolve_forgot_url(forgot_password_url),
            logo_url=logo_url,
            notice=notice,
        )

    @bp.route("/logout")
    def logout():
        _audit("logout")
        if _wants_json():
            # Page laissée ouverte après « Quitter le poste » : la session
            # d'administration est bien fermée (aucun marqueur conservé), mais
            # le jeton CSRF reste valable pour que les écritures protégées
            # redemandent la connexion au lieu d'un formulaire expiré.
            token = session.get("_csrf_token")
            sso_logout_url = _sso_logout_url()
            session.clear()
            if token:
                session["_csrf_token"] = token
            target = _safe_next(request.args.get("next")) or login_redirect
            payload = {
                "ok": True,
                "message": "Le poste est verrouillé. La session est fermée.",
                "login_url": url_for("fabsuite_admin.login", next=target),
                "sso_url": _sso_login_url(target),
                "sso_logout_url": sso_logout_url,
            }
            return delete_shared_session_cookie(jsonify(payload))
        session.clear()
        # Retour direct à l'écran de connexion ; le marqueur demande au
        # navigateur de vider les brouillons de saisie : sur un poste partagé,
        # le suivant ne doit rien retrouver. Une seule sortie ferme les cinq
        # applications de la suite.
        return delete_shared_session_cookie(
            redirect(
                url_for(
                    "fabsuite_admin.login",
                    deconnexion="1",
                    next=login_redirect,
                )
            )
        )

    def _local_name():
        return app_name or current_app.name

    def _local_version_in(result):
        """Version de session que l'agent a écrite pour cette application."""
        for entree in (result or {}).get("results") or []:
            if entree.get("app") != _local_name():
                continue
            try:
                return max(0, int(entree.get("session_version")))
            except (TypeError, ValueError):
                return None
        return None

    def _remember_suite_result(result, password, next_url):
        """Garde la session locale ouverte, et prépare la reprise des échecs."""
        local = _local_version_in(result)
        if local is not None:
            session["session_version"] = local
            session.pop("must_change_password", None)
            note_shared_session_version(_local_name(), local)
        echecs = [echec.get("app") for echec in (result or {}).get("failed") or []]
        echecs = [app for app in echecs if app]
        if echecs:
            # La reprise reste possible même si cette application a réussi :
            # les applications en échec sont nommées, la personne peut finir.
            session["fabsuite_retry"] = {
                "apps": echecs,
                "hash": empreinte_reprise(password),
                "at": time.time(),
                "next": next_url,
            }
        else:
            session.pop("fabsuite_retry", None)

    @bp.route("/password", methods=["GET", "POST"])
    def password():
        if not _is_logged_in():
            return redirect(
                url_for("fabsuite_admin.login", next=_requested_next())
            )

        next_url = _safe_next(request.values.get("next")) or login_redirect
        error = None
        suite_failed = []
        suite_ok = False
        sso_active = _shared_sso_active()

        if request.method == "POST":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm = request.form.get("confirm_password", "")
            if new_password != confirm:
                _audit("password_change_failure", reason="mismatch")
                error = "Les deux mots de passe ne correspondent pas."
            elif sso_active:
                # Mode SSO : la porte locale reste un secours, application par
                # application. Aucun compte de la suite n'est touché.
                ok, message = _store().change_password(
                    current_password, new_password
                )
                if ok:
                    _audit("password_change")
                    session["session_version"] = _store().session_version()
                    session.pop("must_change_password", None)
                    suite_ok = True
                else:
                    _audit("password_change_failure")
                    error = message
            else:
                problem = password_policy_error(new_password, current_password)
                if problem:
                    _audit("password_change_failure", reason="policy")
                    error = problem
                elif not _store().verify(
                    _store().username(), current_password
                ):
                    _audit("password_change_failure", reason="current")
                    error = "Le mot de passe actuel est incorrect."
                else:
                    # Une seule écriture : l'agent appelle suite_admin.py pour
                    # les cinq applications, puis relit les cinq comptes.
                    result = suite_password.change_admin_password(
                        password=new_password, username=_store().username()
                    )
                    _remember_suite_result(result, new_password, next_url)
                    if result.get("ok"):
                        _audit("password_change_suite", apps=len(result.get("results") or []))
                        suite_ok = True
                    else:
                        _audit("password_change_suite_failure")
                        suite_failed = _suite_failed_panel(result)
                        error = result.get("error")

        return _render_password(
            brand,
            next_url,
            error=error,
            logo_url=logo_url,
            suite_failed=suite_failed,
            suite_ok=suite_ok,
        )

    @bp.route("/password/retry", methods=["POST"])
    def password_retry():
        """Réessaie seulement les applications restées en échec.

        Le mot de passe n'est pas gardé côté serveur : la session garde son
        empreinte SHA-256 et la liste des applications. La personne retape le
        même mot de passe : une empreinte identique autorise la reprise, une
        autre est refusée.
        """
        if not _is_logged_in():
            return redirect(url_for("fabsuite_admin.login", next=_requested_next()))
        next_url = _safe_next(request.form.get("next")) or login_redirect
        retry = session.get("fabsuite_retry") or {}
        new_password = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        error = None
        suite_failed = []
        suite_ok = False
        age = time.time() - float(retry.get("at") or 0)
        if not retry.get("apps") or age > 900:
            error = (
                "La reprise a expiré. Recommence le changement de mot de passe "
                "depuis le début."
            )
            session.pop("fabsuite_retry", None)
        elif new_password != confirm:
            error = "Les deux mots de passe ne correspondent pas."
        elif not reprise_correspond(retry, new_password):
            if _is_werkzeug_hash(retry.get("hash")):
                error = "Tape exactement le mot de passe que tu viens de choisir."
            else:
                # Reprise ouverte avant la mise a jour (ancien SHA-256) :
                # elle ne peut plus etre verifiee, la personne recommence.
                error = (
                    "La reprise a expire. Recommence le changement de mot de "
                    "passe depuis le debut."
                )
                session.pop("fabsuite_retry", None)
        else:
            result = suite_password.change_admin_password(
                apps=retry.get("apps"),
                password=new_password,
                username=_store().username(),
            )
            _remember_suite_result(result, new_password, next_url)
            if result.get("ok"):
                _audit("password_change_suite_retry")
                suite_ok = True
            else:
                _audit("password_change_suite_retry_failure")
                suite_failed = _suite_failed_panel(result)
                error = result.get("error")

        return _render_password(
            brand,
            next_url,
            error=error,
            logo_url=logo_url,
            suite_failed=suite_failed,
            suite_ok=suite_ok,
        )

    @bp.route("/unlock", methods=["GET", "POST"])
    def unlock():
        """Déverrouille la zone des réglages après ressaisie du mot de passe."""
        next_url = _safe_next(request.values.get("next")) or login_redirect
        if not _is_logged_in():
            return redirect(
                url_for("fabsuite_admin.login", next=next_url)
            )

        error = None
        if request.method == "POST":
            ip = _client_ip()
            if _login_limited(ip):
                _audit("unlock_blocked")
                error = (
                    "Trop de tentatives. Réessayez dans "
                    f"{LOGIN_WINDOW_MINUTES} minutes."
                )
            elif _store().verify(
                _store().username(), request.form.get("password", "")
            ):
                _clear_login_failures(ip)
                session[_UNLOCK_KEY] = time.time()
                session[_LAST_ACTIVITY_KEY] = time.time()
                _audit("admin_zone_unlocked")
                return redirect(next_url)
            else:
                _record_login_failure(ip)
                _audit("admin_zone_unlock_failure")
                error = "Mot de passe incorrect."

        return _render_unlock(
            brand, login_redirect, next_url, error=error, logo_url=logo_url
        )

    @bp.route("/csrf-token")
    def csrf_token():
        """Jeton CSRF frais pour la session en cours (page restée ouverte).

        Le jeton est lié au cookie de session : une session expirée reçoit un
        nouveau cookie et un nouveau jeton. Aucune donnée sensible n'est lue
        ni écrite ; la réponse n'est jamais mise en cache.
        """
        response = jsonify(csrf_token=_csrf_value())
        response.headers["Cache-Control"] = "no-store"
        return response

    return bp


def _enforce_password_change():
    """Tant qu'un changement de mot de passe est armé, seul ce parcours répond."""
    if not session.get("must_change_password"):
        return None
    allowed = {
        "fabsuite_admin.login",
        "fabsuite_admin.password",
        "fabsuite_admin.password_retry",
        "fabsuite_admin.logout",
        "fabsuite_admin.csrf_token",
        "static",
    }
    if request.endpoint in allowed:
        return None
    if _wants_json():
        return jsonify(
            error="Changement de mot de passe administrateur requis",
            password_change_url=url_for("fabsuite_admin.password"),
        ), 403
    return redirect(
        url_for("fabsuite_admin.password", next=_requested_next())
    )


def _idle_limit_seconds():
    """Inactivité autorisée en secondes ; 0 désactive l'expiration.

    ``FABSUITE_SESSION_IDLE_MINUTES`` est lue à chaque requête : la valeur
    peut être changée sans redémarrer et les tests n'ont pas à recréer l'app.
    Une valeur illisible retombe sur le défaut de 24 heures (1440 minutes).
    """
    raw = (os.environ.get(SESSION_IDLE_ENV) or "").strip()
    if not raw:
        minutes = SESSION_IDLE_DEFAULT_MINUTES
    else:
        try:
            minutes = int(float(raw))
        except (TypeError, ValueError):
            minutes = SESSION_IDLE_DEFAULT_MINUTES
    return max(0, minutes) * 60


def _is_static_request():
    """Un fichier statique ne compte pas comme une activité utilisateur."""
    return request.endpoint == "static" or request.path.startswith("/static/")


def _is_background_request():
    """Vrai pour un GET de fond (poll, fetch) qui ne doit pas réécrire la session.

    Sa réponse ne renvoie pas le cookie de session : cela évite qu'une requête
    de fond partie avant une confirmation admin ne réécrive le cookie avec
    l'ancien horodatage et n'efface le déverrouillage.
    """
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        return False
    dest = (request.headers.get("Sec-Fetch-Dest") or "").strip().lower()
    mode = (request.headers.get("Sec-Fetch-Mode") or "").strip().lower()
    if dest == "empty" or (mode and mode != "navigate"):
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    accept = request.headers.get("Accept", "")
    return "/api/" in request.path and "text/html" not in accept


def _installer_cookie_fond(app):
    """Retire le cookie de session des réponses de fond inchangées.

    Flask réémet le cookie de session permanent à chaque requête. Une requête
    de fond (poll, lecture API) partie avant une confirmation admin pourrait
    donc revenir après et réécrire l'ancien horodatage dans le navigateur.
    Ses réponses ne portent plus le cookie de session : seul l'utilisateur
    (navigation, écriture) ou une session fermée le mettent à jour.
    """
    if app.extensions.get("fabsuite_cookie_fond_installe"):
        return
    app.extensions["fabsuite_cookie_fond_installe"] = True
    base = app.session_interface

    class _SessionSansCookieDeFond(type(base)):
        _fabsuite_cookie_fond = True

        def save_session(self, app, session, response):
            try:
                if (
                    session
                    and session.get("admin_logged_in")
                    and _is_background_request()
                ):
                    return None
            except Exception:
                pass
            return super().save_session(app, session, response)

    app.session_interface = _SessionSansCookieDeFond()


def _session_cookie_lifetime():
    """Durée du cookie de session persistant, alignée sur l'inactivité.

    Le cookie porte une date d'expiration pour survivre à la fermeture du
    navigateur. Avec 0 (inactivité désactivée), il reste très longtemps valide.
    """
    seconds = _idle_limit_seconds()
    if not seconds:
        seconds = 365 * 24 * 3600
    return timedelta(seconds=seconds)


def _expire_idle_session(
    login_endpoint="fabsuite_admin.login",
    logout_endpoint="fabsuite_admin.logout",
):
    """Ferme une session authentifiée restée inactive trop longtemps.

    L'heure de dernière activité est avancée à chaque requête authentifiée
    (hors fichiers statiques). La session est persistante : le cookie garde
    sa date d'expiration après la fermeture du navigateur. À l'expiration, la
    session est vidée et l'utilisateur revient à la connexion avec un message
    et un ``next`` interne uniquement : jamais une URL externe.

    ``login_endpoint`` permet aux applications qui gardent leur propre écran
    de connexion (FabInventory) d'utiliser exactement la même règle.
    """
    # La déconnexion doit toujours aboutir : c'est elle qui vide la session et
    # les brouillons du poste, même si l'inactivité a déjà dépassé la limite.
    if request.endpoint == logout_endpoint:
        return None
    if not _is_static_request():
        # Le cookie et la limite d'inactivité restent alignés sur la même
        # variable, même si elle change sans redémarrer l'application.
        current_app.config["SESSION_PERMANENT"] = True
        current_app.config["PERMANENT_SESSION_LIFETIME"] = (
            _session_cookie_lifetime()
        )
    if not _is_logged_in() or _is_static_request():
        return None
    if not session.permanent:
        session.permanent = True
    limit = _idle_limit_seconds()
    if not limit:
        return None

    now = time.time()
    try:
        last = float(session.get(_LAST_ACTIVITY_KEY) or 0)
    except (TypeError, ValueError):
        last = 0.0

    if last <= 0:
        # Cookie antérieur à ce contrôle : la première requête amorce l'horloge.
        session[_LAST_ACTIVITY_KEY] = now
        return None

    if now - last <= limit:
        # Rafraîchit l'heure par paliers, et jamais pour une requête de fond :
        # la session n'est réécrite que par les actions réelles de l'utilisateur.
        if not _is_background_request() and now - last >= 30:
            session[_LAST_ACTIVITY_KEY] = now
        return None

    # Ne renvoyer ni vers la connexion ni vers la déconnexion : cela boucle.
    target = ""
    if request.endpoint != login_endpoint:
        target = _safe_next(_requested_next()) or ""
    login_url = url_for(login_endpoint, session="expired", next=target or None)
    _audit("session_expired_idle")
    session.clear()
    if _wants_json():
        return jsonify(error=SESSION_IDLE_MESSAGE, login_url=login_url), 401
    return redirect(login_url)


def _unlock_limit_seconds():
    """Durée du déverrouillage des réglages ; 0 le désactive."""
    raw = (os.environ.get(ADMIN_UNLOCK_ENV) or "").strip()
    if not raw:
        minutes = ADMIN_UNLOCK_DEFAULT_MINUTES
    else:
        try:
            minutes = int(float(raw))
        except (TypeError, ValueError):
            minutes = ADMIN_UNLOCK_DEFAULT_MINUTES
    return max(0, minutes) * 60


def admin_unlock_limit_seconds():
    """Durée du déverrouillage admin en secondes ; 0 désactive le verrou."""
    return _unlock_limit_seconds()


def deverrouillage_admin_valide():
    """Vrai si le déverrouillage admin de la session est encore valide.

    Règle unique partagée par la garde des pages de réglages et par la
    politique d'accès des actions protégées. Sans horodatage, une session
    antérieure garde son comportement existant.
    """
    limit = _unlock_limit_seconds()
    if not limit:
        return True
    if _UNLOCK_KEY not in session:
        return False
    try:
        unlocked = float(session.get(_UNLOCK_KEY) or 0)
    except (TypeError, ValueError):
        return False
    return bool(unlocked and time.time() - unlocked <= limit)


def admin_unlock_minutes():
    """Durée du déverrouillage en minutes, pour l'afficher (0 : désactivé)."""
    seconds = _unlock_limit_seconds()
    if not seconds:
        return 0
    return max(1, int(round(seconds / 60)))


def _path_in_admin_zone(path, prefixes):
    """Vrai si le chemin est la zone ou un sous-chemin d'une zone déclarée."""
    for prefix in prefixes or ():
        base = str(prefix or "").rstrip("/")
        if not base:
            continue
        if path == base or path.startswith(base + "/"):
            return True
    return False


def _make_admin_unlock_guard(
    unlock_endpoint, exempt_prefix="", zone_applies=None
):
    """Construit la garde qui redemande le mot de passe avant les réglages.

    Seules les pages déclarées dans ``admin_zone_paths`` sont concernées.
    Une session antérieure à cette version (sans marqueur) garde l'accès
    jusqu'à sa prochaine connexion : aucun utilisateur connecté n'est bloqué
    par la mise à jour.

    ``exempt_prefix`` laisse passer les endpoints du blueprint d'administration
    lui-même (connexion, déverrouillage). ``zone_applies`` restreint le verrou
    à un rôle : FabInventory ne le pose pas devant un technicien, qui n'a de
    toute façon pas accès aux réglages.
    """
    def guard():
        if not _is_logged_in():
            return None
        if exempt_prefix and (request.endpoint or "").startswith(exempt_prefix):
            return None
        if zone_applies is not None and not zone_applies():
            return None
        prefixes = current_app.config.get("FABSUITE_ADMIN_ZONE_PATHS") or ()
        ecritures = current_app.config.get("FABSUITE_ADMIN_ZONE_WRITE_PATHS") or ()
        in_zone = _path_in_admin_zone(request.path, prefixes)
        if (
            not in_zone
            and request.method in CSRF_METHODS
            and _path_in_admin_zone(request.path, ecritures)
        ):
            in_zone = True
        if not in_zone:
            return None
        limit = _unlock_limit_seconds()
        if not limit or _UNLOCK_KEY not in session:
            return None
        if deverrouillage_admin_valide():
            return None

        target = _safe_next(_requested_next()) or ""
        unlock_url = url_for(unlock_endpoint, next=target or None)
        _audit("admin_zone_locked")
        if _wants_json():
            return jsonify(
                error=ADMIN_UNLOCK_MESSAGE, unlock_url=unlock_url
            ), 403
        return redirect(unlock_url)

    return guard


def init_session_policy(
    app,
    *,
    login_endpoint,
    unlock_endpoint,
    logout_endpoint=None,
    admin_zone_paths=None,
    admin_zone_write_paths=None,
    zone_applies=None,
):
    """Applique la politique de session commune à une application.

    La règle est exactement celle de :func:`init_admin_auth` : mêmes variables
    (``FABSUITE_SESSION_IDLE_MINUTES``, ``FABSUITE_ADMIN_UNLOCK_MINUTES``),
    mêmes clés de session (``last_activity``, ``admin_unlocked_at``), même
    report de la date d'expiration. Elle sert à une application qui garde son
    propre compte et son propre écran de connexion (FabInventory) : seule
    l'identité change, la règle reste à un seul endroit.
    """
    app.config.setdefault(
        "FABSUITE_ADMIN_ZONE_PATHS", tuple(admin_zone_paths or ())
    )
    app.config.setdefault(
        "FABSUITE_ADMIN_ZONE_WRITE_PATHS", tuple(admin_zone_write_paths or ())
    )
    app.config["SESSION_PERMANENT"] = True
    app.config["PERMANENT_SESSION_LIFETIME"] = _session_cookie_lifetime()
    _installer_cookie_fond(app)
    app.before_request(
        partial(
            _expire_idle_session,
            login_endpoint,
            logout_endpoint or login_endpoint,
        )
    )
    app.before_request(
        _make_admin_unlock_guard(unlock_endpoint, zone_applies=zone_applies)
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  REVERSE PROXY (TLS)
# ═══════════════════════════════════════════════════════════════════════════════

TRUSTED_PROXIES_ENV = "TRUSTED_PROXIES"


def _proxy_networks():
    """Réseaux des reverse proxies de confiance, lus dans TRUSTED_PROXIES.

    Valeur vide : aucun proxy n'est cru, les en-têtes X-Forwarded-* sont
    ignorés et le comportement HTTP simple ne change pas. Les entrées
    illisibles sont ignorées.
    """
    networks = []
    raw = str(os.environ.get(TRUSTED_PROXIES_ENV, "") or "")
    for entry in raw.replace(";", ",").split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def _peer_in_networks(peer, networks):
    try:
        address = ipaddress.ip_address(str(peer or "").strip())
    except ValueError:
        return False
    return any(address in network for network in networks)


def _use_secure_cookies_on_https(app):
    """Marque le cookie de session ``Secure`` dès que la requête est HTTPS.

    L'interface de session standard lit ``SESSION_COOKIE_SECURE`` une fois pour
    toutes au démarrage. Ici la décision est prise par requête : derrière le
    proxy TLS, le cookie devient Secure ; en HTTP simple, rien ne change.
    """
    base = app.session_interface
    if getattr(base, "_fabsuite_proxy_aware", False):
        return
    base_class = type(base)

    class _ProxyAwareSessionInterface(base_class):
        _fabsuite_proxy_aware = True

        def get_cookie_secure(self, app):
            if has_request_context() and request.is_secure:
                return True
            return super().get_cookie_secure(app)

    app.session_interface = _ProxyAwareSessionInterface()


def init_proxy_support(app):
    """Prend en charge un reverse proxy de confiance (Caddy, TLS).

    ``TRUSTED_PROXIES`` liste les réseaux (CIDR) des proxies. Les en-têtes
    ``X-Forwarded-Proto``, ``X-Forwarded-Host`` et ``X-Forwarded-For`` ne sont
    lus que si le pair TCP appartient à ces réseaux : un client direct ne peut
    pas inventer son adresse ni forcer HTTPS. Sans variable, l'application
    garde exactement son comportement HTTP simple.
    """
    _use_secure_cookies_on_https(app)
    networks = _proxy_networks()
    if not networks:
        return False

    inner = app.wsgi_app
    proxy = ProxyFix(inner, x_for=1, x_proto=1, x_host=1)

    def trusted_proxy(environ, start_response):
        if _peer_in_networks(environ.get("REMOTE_ADDR"), networks):
            return proxy(environ, start_response)
        return inner(environ, start_response)

    app.wsgi_app = trusted_proxy
    return True


def _revoke_stale_session():
    """Déconnecte un cookie dont la version ne correspond plus au stockage.

    Un reset CLI ou un changement de mot de passe incrémente la version : les
    autres navigateurs sont renvoyés à la connexion au premier appel. La
    session courante est mise à jour par la route de changement de mot de passe.
    """
    if not _is_logged_in():
        return None
    if _session_version_value() == _store().session_version():
        return None
    session.clear()
    _audit("session_revoked")
    return None


# ═══════════════════════════════════════════════════════════════════════════
#  SESSION PARTAGÉE DE LA SUITE (administration locale, sans SSO)
# ═══════════════════════════════════════════════════════════════════════════
#
# En mode administration locale, les cinq applications partagent un seul
# cookie signé : se connecter sur l'une ouvre les quatre autres, et une
# déconnexion les ferme toutes. Le mode ne s'active que si
# ``FABSUITE_SESSION_SECRET`` est défini : sans cette valeur, chaque
# application garde exactement son cookie actuel.
#
# Ce cookie ne remplace pas les cookies Flask de chaque application : il porte
# seulement l'identité admin partagée. Le cookie local reste la source des
# jetons CSRF, du profil et de la session FabInventory (compte en base).
#
# Le contenu porte, pour chaque application, la version de session qu'elle
# vérifie elle-même (``session_version`` des quatre fichiers admin_auth.json,
# ``auth_epoch`` de FabInventory). Une réinitialisation du compte admin
# incrémente ces versions : chaque application refuse alors le cookie périmé
# et le supprime, ce qui déconnecte les cinq.

SHARED_SESSION_SECRET_ENV = "FABSUITE_SESSION_SECRET"
SHARED_SESSION_DOMAIN_ENV = "FABSUITE_SHARED_SESSION_DOMAIN"
SHARED_SESSION_HOURS_ENV = "FABSUITE_SHARED_SESSION_HOURS"
SHARED_SESSION_DEFAULT_HOURS = 24
SHARED_SESSION_COOKIE_PREFIX = "fabsuite_suite_admin"
_SHARED_SESSION_CONTEXT = "fabsuite-shared-admin-session"
_SHARED_MARK = "fabsuite_shared_admin"
_SHARED_VERSIONS = "fabsuite_shared_versions"
_SHARED_ISSUED = "fabsuite_shared_issued"


def shared_session_enabled():
    """Vrai quand un secret de suite est configuré sur le serveur."""
    return bool((os.environ.get(SHARED_SESSION_SECRET_ENV) or "").strip())


def _shared_sso_active():
    """Vrai quand FabDesk/Keycloak est actif.

    Le mode SSO garde exactement son comportement : le cookie commun n'est ni
    lu ni posé, et une session SSO n'est jamais fermée par cette fonction.
    """
    return (os.environ.get("FABSUITE_OIDC_ENABLED") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def sso_enabled():
    """Vrai quand FabDesk/Keycloak est actif : les comptes locaux sont un secours."""
    return _shared_sso_active()


def _shared_signing_key():
    """Clé de signature commune aux cinq applications (vide : mode inactif)."""
    secret = (os.environ.get(SHARED_SESSION_SECRET_ENV) or "").strip()
    if not secret:
        return ""
    return hmac.new(
        secret.encode("utf-8"),
        _SHARED_SESSION_CONTEXT.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def shared_session_cookie_name():
    """Nom du cookie commun, propre au secret (donc au canal stable ou bêta).

    Deux canaux du même serveur partagent le même hôte : un suffixe tiré du
    secret évite qu'un cookie bêta écrase le cookie stable. Les cinq
    applications d'un même canal calculent le même nom.
    """
    key = _shared_signing_key()
    return f"{SHARED_SESSION_COOKIE_PREFIX}_{key[:10]}" if key else ""


def _shared_max_age_seconds():
    raw = (os.environ.get(SHARED_SESSION_HOURS_ENV) or "").strip()
    if not raw:
        hours = SHARED_SESSION_DEFAULT_HOURS
    else:
        try:
            hours = int(float(raw))
        except (TypeError, ValueError):
            hours = SHARED_SESSION_DEFAULT_HOURS
    return max(0, hours) * 3600


def _b64_encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64_decode(text):
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def encode_shared_session(payload):
    """Signe le contenu du cookie commun : ``base64.json.base64.signature``."""
    key = _shared_signing_key()
    if not key:
        return ""
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    encoded = _b64_encode(body)
    signature = hmac.new(
        key.encode("ascii"), encoded.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{encoded}.{_b64_encode(signature)}"


def decode_shared_session(value):
    """Vérifie la signature et rend le contenu, ou ``None``."""
    key = _shared_signing_key()
    if not key or not value or "." not in value:
        return None
    encoded, signature = value.rsplit(".", 1)
    try:
        expected = hmac.new(
            key.encode("ascii"), encoded.encode("ascii"), hashlib.sha256
        ).digest()
        provided = _b64_decode(signature)
        if not hmac.compare_digest(expected, provided):
            return None
        data = json.loads(_b64_decode(encoded).decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _shared_cookie_domain():
    """Domaine du cookie commun, ou chaîne vide (cookie limité à l'hôte).

    ``FABSUITE_SHARED_SESSION_DOMAIN`` gagne. À défaut, le domaine public
    ``FABSUITE_DOMAINE`` est repris : au niveau 3, chaque application a son
    nom (fabhome.domaine, pretgo.domaine) et le cookie doit les couvrir. La
    déduction ici évite de dépendre d'une réécriture du fichier d'env.
    """
    domain = (os.environ.get(SHARED_SESSION_DOMAIN_ENV) or "").strip()
    if domain:
        return domain
    base = (os.environ.get("FABSUITE_DOMAINE") or "").strip().lstrip(".")
    return f".{base}" if base else ""


def _shared_cookie_options():
    options = {
        "path": "/",
        "httponly": True,
        "samesite": "Lax",
        "secure": os.environ.get("COOKIE_SECURE", "0") == "1"
        or (has_request_context() and request.is_secure),
    }
    domain = _shared_cookie_domain()
    if domain:
        options["domain"] = domain
    return options


def mark_shared_session(app_name, version, username=None):
    """Marque la session locale comme session admin partagée.

    Appelé par les connexions locales (compte admin commun et compte
    FabInventory). Un parcours SSO n'appelle jamais cette fonction : le mode
    FabDesk garde son comportement, application par application.
    """
    if not shared_session_enabled() or _shared_sso_active():
        return False
    try:
        clean_version = max(0, int(version or 0))
    except (TypeError, ValueError):
        clean_version = 0
    session[_SHARED_MARK] = True
    session[_SHARED_VERSIONS] = {app_name: clean_version}
    session[_SHARED_ISSUED] = time.time()
    if username:
        session["admin_username"] = username
    return True


def note_shared_session_version(app_name, version):
    """Met à jour la version de l'application après un changement de mot de passe."""
    if not shared_session_enabled() or not session.get(_SHARED_MARK):
        return
    versions = dict(session.get(_SHARED_VERSIONS) or {})
    try:
        versions[app_name] = max(0, int(version or 0))
    except (TypeError, ValueError):
        versions[app_name] = 0
    session[_SHARED_VERSIONS] = versions


def delete_shared_session_cookie(response):
    """Supprime le cookie commun : une déconnexion ferme les cinq applications."""
    if not shared_session_enabled():
        return response
    nom = shared_session_cookie_name()
    domain = _shared_cookie_domain()
    if domain:
        response.delete_cookie(nom, path="/", domain=domain)
    response.delete_cookie(nom, path="/")
    return response


def init_shared_admin_session(
    app,
    *,
    app_name,
    data_dir=None,
    version_getter=None,
    changed_at_getter=None,
):
    """Active la session admin partagée sur une application locale.

    Sans ``FABSUITE_SESSION_SECRET``, la fonction ne fait rien : le
    comportement d'origine reste intact. ``version_getter`` sert à
    FabInventory, dont la version est ``auth_epoch`` en base et non un
    fichier ``admin_auth.json``. ``changed_at_getter`` donne l'horodatage
    POSIX du dernier changement de mot de passe local (FabInventory) ; sans
    lui, le fichier ``admin_auth.json`` fait foi.
    """
    if not shared_session_enabled():
        return False
    store = app.extensions.get("fabsuite_auth")
    if store is None and data_dir:
        store = AdminAuth(data_dir)

    def _store_courant():
        return app.extensions.get("fabsuite_auth") or store

    def _version():
        if callable(version_getter):
            return max(0, int(version_getter() or 0))
        courant = _store_courant()
        return courant.session_version() if courant else 0

    def _changed_at():
        getter = changed_at_getter
        if not callable(getter):
            getter = getattr(_store_courant(), "credential_changed_at", None)
        if not callable(getter):
            return 0.0
        try:
            return max(0.0, float(getter() or 0))
        except Exception:
            # Date illisible ou base momentanément verrouillée : on refuse le
            # cookie comme avant (fail-closed).
            return 0.0

    def _drop(reason):
        # Le jeton de la page reste valable pour la session vidée : une
        # écriture en cours reçoit la demande de connexion (401 / redirection)
        # au lieu d'un faux « formulaire expiré », et le formulaire restauré
        # repart avec le jeton frais de la page de connexion. Rien n'est
        # authentifié tant que la session n'est pas rouverte.
        token = session.get("_csrf_token")
        session.clear()
        if token:
            session["_csrf_token"] = token
        g.fabsuite_shared_drop = True
        _audit(reason)

    def _sync_shared_admin():
        # Sans secret, la garde enregistrée par init_shared_admin_session ne
        # fait rien : le comportement d'origine reste intact.
        if not shared_session_enabled() or _shared_sso_active() or _is_static_request():
            return None
        marque = bool(session.get(_SHARED_MARK))
        raw = request.cookies.get(shared_session_cookie_name())
        if not raw:
            # Sans cookie commun, une session marquée est fermée : la
            # déconnexion d'une application doit valoir pour les cinq.
            if marque:
                _drop("session_revoked")
            return None
        data = decode_shared_session(raw)
        if data is None:
            _drop("session_rejected")
            return None
        now = time.time()
        try:
            issued = float(data.get("iat") or 0)
        except (TypeError, ValueError):
            issued = 0.0
        limite = _shared_max_age_seconds()
        if limite and (issued <= 0 or now - issued > limite):
            _drop("session_expired_idle")
            return None
        inactivite = _idle_limit_seconds()
        try:
            last = float(data.get("l") or 0)
        except (TypeError, ValueError):
            last = 0.0
        if inactivite and last and now - last > inactivite:
            _drop("session_expired_idle")
            return None
        try:
            version = _version()
        except (OSError, RuntimeError, ValueError):
            _drop("session_rejected")
            return None
        versions = data.get("v")
        versions = dict(versions) if isinstance(versions, dict) else {}
        try:
            entree = int(versions[app_name])
        except (KeyError, TypeError, ValueError):
            entree = None
        if entree is None:
            # Application jamais visitée depuis la connexion. La version 0
            # signifie « jamais réinitialisée » : on la lie maintenant. Pour
            # une application déjà réinitialisée, le cookie est accepté quand
            # son émission est postérieure au dernier changement de mot de
            # passe local : une connexion faite sur une autre application de
            # la suite ouvre alors les cinq, tandis qu'un cookie antérieur à
            # un reset local reste refusé.
            if version != 0:
                changed = _changed_at()
                if not changed or issued < changed:
                    _drop("session_revoked")
                    return None
        elif entree != version:
            _drop("session_revoked")
            return None
        versions[app_name] = version
        # N'écrire une clé que si sa valeur change : Flask marque la session
        # modifiée à chaque affectation et renverrait sinon un cookie à chaque
        # requête, avec le risque d'écraser un déverrouillage concurrent.
        def _maj(cle, valeur):
            if session.get(cle) != valeur:
                session[cle] = valeur

        _maj("admin_logged_in", True)
        if not session.permanent:
            session.permanent = True
        _maj("admin_username", str(data.get("u") or DEFAULT_ADMIN_USERNAME))
        _maj(_SHARED_MARK, True)
        _maj(_SHARED_VERSIONS, versions)
        _maj(_SHARED_ISSUED, issued or now)
        _maj("session_version", version)
        # Le changement obligatoire vient du fichier local de l'application :
        # une application dont le mot de passe est déjà choisi ne le redemande
        # pas parce qu'une autre application est encore sur le mot de passe
        # temporaire. Chaque application reste seule juge de son propre état.
        courant = _store_courant()
        _maj(
            "must_change_password",
            bool(courant.must_change_password()) if courant else False,
        )
        # La session partagée vient d'une identification réussie : la zone
        # des réglages s'ouvre pour la fenêtre de 30 min à partir de cette
        # identification, puis se reverrouille. Une confirmation admin
        # publiée dans le cookie commun (champ ``a``) est reprise : elle
        # reste bornée par la même fenêtre, même si la session locale de
        # l'application a été reconstruite à partir du cookie commun.
        def _horodatage(valeur):
            try:
                return float(valeur or 0)
            except (TypeError, ValueError):
                return 0.0

        partage = _horodatage(data.get("a"))
        courant = _horodatage(session.get(_UNLOCK_KEY))
        if partage > courant:
            session[_UNLOCK_KEY] = partage
        elif not courant:
            session[_UNLOCK_KEY] = issued or now
        if not session.get(_LAST_ACTIVITY_KEY):
            session[_LAST_ACTIVITY_KEY] = now
        return None

    def _write_shared_admin_cookie(response):
        if not shared_session_enabled() or _shared_sso_active() or _is_static_request():
            return response
        nom = shared_session_cookie_name()
        if g.get("fabsuite_shared_drop"):
            return delete_shared_session_cookie(response)
        if not session.get(_SHARED_MARK) or not session.get("admin_logged_in"):
            return response
        versions = dict(session.get(_SHARED_VERSIONS) or {})
        versions.setdefault(app_name, session.get("session_version") or 0)
        payload = {
            "u": session.get("admin_username") or DEFAULT_ADMIN_USERNAME,
            "v": versions,
            "iat": session.get(_SHARED_ISSUED) or time.time(),
            "l": time.time(),
            "n": secrets.token_hex(8),
        }
        # Horodatage du dernier déverrouillage admin (connexion, déverrouillage
        # des réglages ou confirmation de mot de passe). Il ne rallonge rien :
        # chaque application le compare à la même fenêtre de 30 minutes.
        try:
            debloque = float(session.get(_UNLOCK_KEY) or 0)
        except (TypeError, ValueError):
            debloque = 0.0
        if debloque > 0:
            payload["a"] = debloque
        response.set_cookie(
            nom,
            encode_shared_session(payload),
            max_age=_shared_max_age_seconds() or None,
            **_shared_cookie_options(),
        )
        return response

    app.before_request(_sync_shared_admin)
    app.after_request(_write_shared_admin_cookie)
    return True


def init_admin_auth(
    app,
    *,
    data_dir,
    app_name,
    brand=None,
    login_redirect="/",
    logo_url=None,
    legacy_hash=None,
    legacy_must_change=None,
    csrf_exempt_endpoints=None,
    forgot_password_url=None,
    admin_zone_paths=None,
    admin_zone_write_paths=None,
):
    """Installe le compte administrateur commun sur une application Flask.

    ``legacy_hash`` / ``legacy_must_change`` servent uniquement à reprendre un
    mot de passe existant lors d'une migration (PretGo).

    ``csrf_exempt_endpoints`` liste les endpoints qui ne peuvent pas porter de
    jeton (API inter-applications, par exemple). Les endpoints du blueprint
    ``fabsuite`` et ``static`` sont toujours exemptés.

    ``forgot_password_url`` est un chemin interne ou un appelable qui renvoie
    ce chemin (None pour masquer le lien). PretGo l'utilise pour n'afficher
    « Mot de passe oublié » que si le SMTP est configuré.

    ``admin_zone_paths`` liste les pages et API de réglages : y entrer
    redemande le mot de passe et le déverrouillage expire
    (``FABSUITE_ADMIN_UNLOCK_MINUTES``, 30 minutes par défaut). Une liste vide
    laisse toutes les pages au comportement normal.

    ``admin_zone_write_paths`` liste les API de réglages qui restent lisibles
    sans déverrouillage (un écran les lit à chaque chargement) : seules les
    écritures y sont verrouillées.
    """
    csrf_exempt = frozenset(csrf_exempt_endpoints or ())
    store = AdminAuth(data_dir)
    store.ensure_account(
        legacy_hash=legacy_hash, legacy_must_change=legacy_must_change
    )

    if app.secret_key:
        app.secret_key = _derive_app_secret(app.secret_key, app_name)
    app.config["SESSION_COOKIE_NAME"] = f"fabsuite_{app_name}_session"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_PATH"] = "/"
    app.config["SESSION_PERMANENT"] = True
    app.config["PERMANENT_SESSION_LIFETIME"] = _session_cookie_lifetime()
    _installer_cookie_fond(app)
    app.config.setdefault(
        "FABSUITE_ADMIN_ZONE_PATHS", tuple(admin_zone_paths or ())
    )
    app.config.setdefault(
        "FABSUITE_ADMIN_ZONE_WRITE_PATHS", tuple(admin_zone_write_paths or ())
    )
    if os.environ.get("COOKIE_SECURE", "0") == "1":
        app.config["SESSION_COOKIE_SECURE"] = True
    app.config.setdefault("FRAME_ANCESTORS", _frame_ancestors_from_env())

    app.extensions["fabsuite_auth"] = store
    app.extensions["fabsuite_audit"] = AuditLog(data_dir, app_name)
    app.register_blueprint(
        _build_blueprint(
            brand or app_name,
            login_redirect,
            forgot_password_url,
            logo_url,
            app_name,
        )
    )

    @app.context_processor
    def _inject_admin_context():
        return {
            "is_admin": _is_logged_in(),
            "csrf_token": _csrf_value,
            "csrf_script": _CSRF_SCRIPT,
        }

    def _protect_csrf():
        """Refuse une écriture sans jeton, même sans cookie de session.

        Une écriture publique ne doit pas être déclenchable depuis un autre
        site : l'absence de cookie n'est pas une autorisation. Les seules
        exceptions sont les endpoints techniques explicitement listés.
        """
        if app.config.get("TESTING") or not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method not in CSRF_METHODS:
            return None
        endpoint = request.endpoint or ""
        if (
            endpoint in csrf_exempt
            or endpoint.startswith("fabsuite.")
            or endpoint == "static"
        ):
            return None
        expected = session.get("_csrf_token")
        provided = request.form.get("_csrf_token") or request.headers.get(
            "X-CSRF-Token"
        )
        if expected and provided and hmac.compare_digest(
            str(provided), str(expected)
        ):
            return None
        if _wants_json():
            return jsonify(error="Jeton CSRF manquant ou invalide"), 403
        return render_template_string(
            _CSRF_ERROR_TEMPLATE, style=_BASE_STYLE, brand=brand or app_name
        ), 403

    @app.after_request
    def _add_security_headers(response):
        """En-têtes communs à toutes les réponses des applications de la suite."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        ancestors = app.config.get("FRAME_ANCESTORS") or ()
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors 'self'"
            + "".join(f" {origin}" for origin in ancestors),
        )
        # X-Frame-Options ne sait pas exprimer plusieurs origines : dès qu'une
        # liste est configurée, la CSP seule fait foi (navigateurs modernes).
        if not ancestors:
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response

    @app.after_request
    def _audit_admin_write(response):
        """Trace les écritures d'administration sans doubler les événements d'auth."""
        if (
            request.method in CSRF_METHODS
            and request.path.startswith("/admin/")
            and not g.get("fabsuite_audit_done")
        ):
            _audit("admin_write", status=response.status_code)
        return response

    @app.after_request
    def _mark_draft_saved(response):
        """Un formulaire pleine page réussi efface le brouillon d'origine."""
        return mark_draft_saved(response)

    _require_admin_unlock = _make_admin_unlock_guard(
        "fabsuite_admin.unlock", exempt_prefix="fabsuite_admin."
    )

    @app.route("/robots.txt")
    def _fabsuite_robots():
        return Response(
            "User-agent: *\nDisallow: /\n", mimetype="text/plain"
        )

    init_proxy_support(app)

    init_shared_admin_session(app, app_name=app_name, data_dir=data_dir)
    app.before_request(_expire_idle_session)
    app.before_request(_revoke_stale_session)
    app.before_request(_require_admin_unlock)
    app.before_request(_protect_csrf)
    app.before_request(_enforce_password_change)
