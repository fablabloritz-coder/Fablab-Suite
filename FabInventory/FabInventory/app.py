"""
FabInventory v2.1.0 - Gestionnaire d'inventaire de masters FOG
Flask + SQLite - Compatible Fablab-Suite
"""

import os
import gzip
import hashlib
import mimetypes
import hmac
import ipaddress
from collections import defaultdict
import html
import json
import sqlite3
import re
import time
import unicodedata
import secrets
import base64
import io
import csv
import zipfile
import shutil
import tempfile
import threading
from datetime import datetime, timedelta
from flask import Flask, Response, render_template, request, redirect, url_for, flash, jsonify, g, send_from_directory, session, abort
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from urllib.parse import urlencode, urlsplit

from pdf_export import (
    build_history_pdf,
    build_master_checklist_pdf,
    build_parc_checklist_pdf,
)
from annuaire_noms import noms_courants_par_email
from software_names import (
    normalize_software_name as _normalize_software_name,
    software_comparison_key as _software_comparison_key,
)

# Source unique de la version : manifeste FabSuite et templates.
APP_VERSION = "2.27.6"

# Version du script PowerShell servi par /download/master-script. Elle doit
# rester alignee sur $script:ScriptVersion (verifie par les tests).
CURRENT_SCRIPT_VERSION = "3.3.0"

# Categories logicielles reconnues, partagees par l'import, les filtres et
# l'API. `plugin` et `addon` distinguent les extensions des composants
# systeme (runtime, framework, redistributable).
SOFTWARE_CATEGORIES = ("main", "update", "plugin", "addon", "composant", "doublon")

# Categories qu'un logiciel du catalogue peut imposer a l'import. `doublon`
# reste un resultat de fusion interne, jamais une categorie choisie a la main.
CATALOG_INVENTORY_CATEGORIES = tuple(
    category for category in SOFTWARE_CATEGORIES if category != "doublon"
)

app = Flask(__name__)
mimetypes.add_type('application/manifest+json', '.webmanifest')

# Fichiers du compagnon PowerShell : source unique pour le telechargement, le
# pack ZIP et l'empreinte SHA256 affichee.
_DOWNLOADS_DIR = os.path.join(app.root_path, "static", "downloads")
_SCRIPT_ASSET_NAME = "inventaire_master.ps1"
_LAUNCHER_ASSET_NAME = "lancer_inventaire_master.bat"

app.jinja_env.globals["app_version"] = APP_VERSION

# Valeurs historiques connues : les accepter reviendrait a laisser forger un
# cookie de session admin. Elles sont remplacees par une cle aleatoire.
_INSECURE_SECRET_KEYS = {
    "change-me-in-production",
    "fabinventory-secret-change-me",
    "secret",
    "password",
    "changeme",
    "change-me",
    "test",
    "tests",
    "admin",
    "dev",
}
_INSECURE_SECRET_KEY_MARKERS = ("change-me", "changeme", "fabinventory-secret")
SECRET_KEY_MIN_LENGTH = 32
SECRET_KEY_MIN_UNIQUE_CHARS = 10


def _is_strong_secret_key(value):
    """Refuse une cle trop courte, connue ou trop peu variee."""
    if len(value) < SECRET_KEY_MIN_LENGTH:
        return False
    lowered = value.lower()
    if lowered in _INSECURE_SECRET_KEYS:
        return False
    if any(marker in lowered for marker in _INSECURE_SECRET_KEY_MARKERS):
        return False
    return len(set(value)) >= SECRET_KEY_MIN_UNIQUE_CHARS


app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024  # 32 MB max upload
# Cookie propre a FabInventory : sans nom distinct, un login PretGo ouvrait
# aussi la session FabInventory (meme cookie Flask sur le meme hote).
app.config["SESSION_COOKIE_NAME"] = "fabsuite_fabinventory_session"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
if os.environ.get("COOKIE_SECURE", "0") == "1":
    app.config["SESSION_COOKIE_SECURE"] = True
# Cache navigateur des fichiers statiques : evite une revalidation a chaque page.
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600

# TRUSTED_PROXIES est une liste d'IP/CIDR de reverse proxies de confiance.
# La limitation des tentatives vient de `fabsuite_core.auth` (plus bas) :
# aucun chiffre n'est recopie ici.
app.config["TRUSTED_PROXIES"] = ()


def _parse_trusted_proxies(value):
    """Convertit TRUSTED_PROXIES en reseaux IP ; ignore les entrees invalides."""
    networks = []
    for entry in str(value or "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            app.logger.warning("TRUSTED_PROXIES invalide ignore : %s", entry)
    return tuple(networks)


app.config["TRUSTED_PROXIES"] = _parse_trusted_proxies(
    os.environ.get("TRUSTED_PROXIES", "")
)
app.config["FRAME_ANCESTORS"] = tuple(
    origin
    for origin in os.environ.get("FRAME_ANCESTORS", "").replace(",", " ").split()
    if origin
)

# Reverse proxy TLS (Caddy) : TRUSTED_PROXIES liste les reseaux de confiance.
# Sans la variable, rien ne change : les en-tetes X-Forwarded-* sont ignores.
from fabsuite_core.auth import (  # noqa: E402
    CSRF_SCRIPT,
    LOGIN_MAX_FAILURES,
    LOGIN_WINDOW_SECONDS,
    SESSION_IDLE_MESSAGE,
    delete_shared_session_cookie,
    init_proxy_support,
    init_session_policy,
    init_shared_admin_session,
    mark_draft_saved,
    mark_shared_session,
    note_shared_session_version,
    password_policy_error,
    sso_enabled,
)
from fabsuite_core import suite_password  # noqa: E402
from fabsuite_core.observabilite import init_glitchtip  # noqa: E402

init_proxy_support(app)
init_glitchtip(app, "fabinventory")

# Limitation des tentatives de connexion : regle unique de `fabsuite_core.auth`
# (5 echecs par IP sur 15 minutes). Le verrou dure la meme fenetre.
app.config["LOGIN_MAX_ATTEMPTS"] = LOGIN_MAX_FAILURES
app.config["LOGIN_WINDOW_SECONDS"] = LOGIN_WINDOW_SECONDS
app.config["LOGIN_LOCKOUT_SECONDS"] = LOGIN_WINDOW_SECONDS

# Politique de session commune aux cinq applications : expiration après
# inactivité (`FABSUITE_SESSION_IDLE_MINUTES`, 24 h par défaut).
# FabInventory garde son propre compte en base : seule l'identité change, la
# règle vient de `fabsuite_core.auth`. Une seule connexion administrateur
# ouvre toutes les pages /admin de la session : aucun verrou court ne
# redemande le mot de passe page par page.
# Session partagée de la suite (mode administration locale, sans SSO) : le
# cookie signé commun est accepté ici comme partout. FabInventory n'a pas de
# fichier admin_auth.json : sa version est `auth_epoch`, en base.
# Sans FABSUITE_SESSION_SECRET, cette fonction ne fait rien.
init_shared_admin_session(
    app,
    app_name="fabinventory",
    version_getter=lambda: _auth_epoch(get_db()),
    changed_at_getter=lambda: _auth_epoch_changed_at(get_db()),
)

init_session_policy(
    app,
    login_endpoint="admin_login",
    unlock_endpoint="admin_unlock",
    logout_endpoint="admin_logout",
)


@app.before_request
def _complete_shared_admin_session():
    """Complète la session locale quand elle vient du cookie partagé.

    Le cookie commun ne porte que l'identité admin de la suite. FabInventory
    garde son cookie local et ses clés : ici on ajoute le rôle et l'epoch
    courant, sans quoi la garde locale viderait la session juste après.
    """
    if not session.get("fabsuite_shared_admin"):
        return None
    if session.get("admin_logged_in"):
        # Comparer avant d'écrire : une affectation identique marque la
        # session modifiée et renverrait un cookie à chaque requête, ce qui
        # pourrait écraser un déverrouillage admin posé en parallèle.
        if session.get("admin_role") != ROLE_ADMIN:
            session["admin_role"] = ROLE_ADMIN
        session.setdefault("admin_user_id", None)
        epoch = _auth_epoch(get_db())
        if session.get("auth_epoch") != epoch:
            session["auth_epoch"] = epoch
        # Le compte admin FabInventory encore sur 1234 impose le changement,
        # même quand la session vient d'une autre application ou que le SSO
        # est activé : changer d'application ne contourne pas la règle.
        if (
            _admin_password_is_default(get_db())
            and not session.get("force_password_change")
        ):
            session["force_password_change"] = True
    return None

# ─── JETON CSRF ──────────────────────────────────────────────────────────────
# Les formulaires et les appels fetch/jQuery de meme origine recoivent le jeton
# injecte ci-dessous. Le serveur refuse toute ecriture portant un cookie de
# session sans jeton valide. Une requete sans cookie (script d'inventaire, API
# inter-applications) garde son acces propre.
CSRF_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_CSRF_EXEMPT_ENDPOINTS = {
    "static",
}

def _csrf_value():
    """Retourne le jeton de la session, en le creant au premier rendu."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def _protect_csrf():
    """Refuse une ecriture sans jeton, meme sans cookie de session."""
    if app.config.get("TESTING") or not app.config.get("CSRF_ENABLED", True):
        return None
    if request.method not in CSRF_METHODS:
        return None
    endpoint = request.endpoint or ""
    if (
        endpoint in _CSRF_EXEMPT_ENDPOINTS
        or endpoint.startswith("fabsuite")
        or endpoint == "static"
    ):
        return None
    expected = session.get("_csrf_token")
    provided = request.form.get("_csrf_token") or request.headers.get(
        "X-CSRF-Token"
    )
    if expected and provided and hmac.compare_digest(str(provided), str(expected)):
        return None
    if request.path.startswith("/api/"):
        return jsonify({"error": "Jeton CSRF manquant ou invalide"}), 403
    return render_template("csrf_error.html"), 403


def _jeton_soumission():
    """Jeton unique genere pour chaque formulaire d'ecriture."""
    return secrets.token_urlsafe(24)


def _consommer_jeton_soumission(db):
    """Consomme un jeton de formulaire une seule fois (anti double soumission).

    Le jeton est stocke dans ``app_meta`` : un second envoi identique (double
    clic, bouton Precedent puis renvoi, rechargement) est refuse sans ecrire.
    Sans jeton (anciens clients ou tests), le controle reste compatible.
    """
    jeton = (request.form.get("_submission_token") or "").strip()
    if not jeton:
        return True
    maintenant = int(time.time())
    db.execute(
        "DELETE FROM app_meta WHERE key LIKE 'form_token:%' "
        "AND CAST(value AS INTEGER) < ?",
        (maintenant - 86400,),
    )
    curseur = db.execute(
        "INSERT OR IGNORE INTO app_meta (key, value) VALUES (?, ?)",
        (f"form_token:{jeton}", str(maintenant)),
    )
    db.commit()
    return (curseur.rowcount or 0) == 1


_COMPRESSIBLE_TYPES = ("text/", "application/json", "application/javascript", "image/svg+xml")


@app.context_processor
def _inject_script_version():
    return {"current_script_version": CURRENT_SCRIPT_VERSION}


@app.after_request
def _compress_text_response(response):
    """Compresse les reponses texte construites en memoire (HTML, JSON, SVG).

    Les fichiers statiques sont servis en flux direct avec ETag : ils ne
    passent pas par ici, leur cache est gere par SEND_FILE_MAX_AGE_DEFAULT.
    """
    if (
        response.status_code == 200
        and not response.direct_passthrough
        and not response.headers.get("Content-Encoding")
        and "gzip" in request.headers.get("Accept-Encoding", "")
        and (response.content_length or 0) > 500
        and response.mimetype
        and any(response.mimetype.startswith(t) or response.mimetype == t
                for t in _COMPRESSIBLE_TYPES)
    ):
        response.set_data(gzip.compress(response.get_data(), 6))
        response.headers["Content-Encoding"] = "gzip"
        response.headers.add("Vary", "Accept-Encoding")
    return response


@app.after_request
def _add_security_headers(response):
    """Pose les en-tetes de confidentialite et anti-cadrage sur chaque reponse."""
    response.headers.setdefault("Referrer-Policy", "same-origin")
    ancestors = app.config.get("FRAME_ANCESTORS") or ()
    if ancestors:
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors " + " ".join(["'self'", *ancestors]),
        )
    else:
        response.headers.setdefault(
            "Content-Security-Policy", "frame-ancestors 'none'"
        )
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    return response


@app.after_request
def _marquer_brouillon_soumis(response):
    """Apres une ecriture pleine page reussie, le brouillon de la page s'efface."""
    return mark_draft_saved(response)


@app.route("/robots.txt")
def robots_txt():
    return Response("User-agent: *\nDisallow: /\n", mimetype="text/plain")


DB_PATH = os.environ.get("DB_PATH", "/data/fabinventory.db")
UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", "/data/uploads")
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

COUNTS_CACHE_TTL_SECONDS = 45
_COUNTS_CACHE = {"expires_at": 0.0, "value": None}


def _perf_logging_enabled():
    return app.debug or os.environ.get("PERF_LOG", "0") == "1"


def _parse_scan_date_iso(value):
    """Convertit une date de scan connue en ISO `YYYY-MM-DD HH:MM:SS`.

    Les anciens rapports utilisent `jj/mm/aaaa hh:mm` ; les tests et certains
    generateurs utilisent deja l'ISO. Retourne une chaine vide si le format
    n'est pas reconnu, afin que l'appelant puisse choisir un repli.
    """
    raw = str(value or "").strip()
    if not raw:
        return ""
    for fmt in (
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return ""


def _stale_cutoff_iso(days=30):
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def _master_key(name):
    """Cle d'identite stable d'un master (casse et espaces ignores)."""
    return str(name or "").strip().lower()


def _safe_filename(value, fallback="master"):
    """Composant de nom de fichier sans separateur ni caractere d'en-tete."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip("-._")
    return cleaned[:80] or fallback


def _strip_software_icons(software_list):
    """Retire les icones d'un scan avant empreinte et stockage."""
    cleaned = []
    for item in software_list or []:
        if isinstance(item, dict):
            cleaned.append({key: value for key, value in item.items() if key != "icon"})
        else:
            cleaned.append(item)
    return cleaned


def _snapshot_content_hash(pc_name, scan_date, software, sys_info, disks=None, network=None, services=None):
    """Empreinte canonique d'un import, pour ignorer un fichier strictement identique."""
    payload = {
        "pc": _master_key(pc_name),
        "date": str(scan_date or "").strip(),
        "software": _strip_software_icons(software),
        "sys": sys_info or {},
        "disks": disks or [],
        "network": network or [],
    }
    # Ne pas changer l'empreinte des anciens rapports (sans services) : sinon
    # leur premier reimport creerait un snapshot identique une seconde fois.
    if services:
        payload["services"] = services
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ===== DATABASE =====
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        # Attend jusqu'a 5 s qu'une ecriture concurrente libere la base au lieu
        # d'echouer immediatement sur "database is locked".
        g.db.execute("PRAGMA busy_timeout=5000")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(exception):
    db = g.pop("db", None)
    if db: db.close()


# Identifiant historique du compte de secours. Aucun compte n'est cree au
# premier demarrage : le compte de secours est configure depuis le lanceur
# (suite_admin.py) ou repris d'une base existante. 1234 n'est plus qu'un mot de
# passe de depart Keycloak, jamais un mot de passe local par defaut.
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "1234"  # empreinte historique detectee puis changee


# Version du schema, portee par la table `schema_version`. Chaque etape de
# `_SCHEMA_MIGRATIONS` est idempotente et s'execute dans l'ordre : une base
# ancienne (v2.1.4) les rejoue toutes une fois, une base a jour n'en rejoue
# aucune. Les tests `test_schema_migrations.py` verifient les deux cas.
SCHEMA_VERSION = 19


def _migrate_1_core_schema(db):
    """Tables de base, index et colonnes historiques (etat v2.0)."""
    db.executescript("""
    CREATE TABLE IF NOT EXISTS masters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pc_name TEXT NOT NULL,
        pc_name_key TEXT DEFAULT '',
        label TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_id INTEGER NOT NULL,
        scan_date TEXT NOT NULL,
        scan_date_iso TEXT DEFAULT '',
        content_hash TEXT DEFAULT '',
        os_info TEXT DEFAULT '',
        cpu_info TEXT DEFAULT '',
        ram_go REAL DEFAULT 0,
        fabricant TEXT DEFAULT '',
        num_serie TEXT DEFAULT '',
        domaine TEXT DEFAULT '',
        software_json TEXT DEFAULT '[]',
        disks_json TEXT DEFAULT '[]',
        network_json TEXT DEFAULT '[]',
        services_json TEXT DEFAULT '[]',
        warnings_json TEXT DEFAULT '[]',
        script_version TEXT DEFAULT '',
        scan_schema INTEGER DEFAULT 0,
        generated_at TEXT DEFAULT '',
        total_software INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS software_flags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_id INTEGER NOT NULL,
        software_name TEXT NOT NULL,
        is_important INTEGER DEFAULT 0,
        note TEXT DEFAULT '',
        is_licensed INTEGER DEFAULT 0,
        license_type TEXT DEFAULT '',
        UNIQUE(master_id, software_name),
        FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS software_index (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        snapshot_id INTEGER NOT NULL,
        master_id INTEGER NOT NULL,
        software_name TEXT NOT NULL,
        software_version TEXT DEFAULT '',
        software_editor TEXT DEFAULT '',
        software_source TEXT DEFAULT '',
        software_category TEXT DEFAULT 'main',
        search_blob TEXT DEFAULT '',
        UNIQUE(snapshot_id, software_name, software_version, software_editor, software_source)
    );
    CREATE INDEX IF NOT EXISTS idx_software_index_snapshot ON software_index(snapshot_id);
    CREATE INDEX IF NOT EXISTS idx_software_index_master ON software_index(master_id);
    CREATE INDEX IF NOT EXISTS idx_software_index_name ON software_index(software_name);
    CREATE INDEX IF NOT EXISTS idx_software_index_version ON software_index(software_version);
    CREATE INDEX IF NOT EXISTS idx_software_index_editor ON software_index(software_editor);
    CREATE INDEX IF NOT EXISTS idx_software_index_blob ON software_index(search_blob);
    CREATE INDEX IF NOT EXISTS idx_snapshots_master_created ON snapshots(master_id, created_at DESC, id DESC);
    CREATE INDEX IF NOT EXISTS idx_snapshots_created ON snapshots(created_at DESC, id DESC);

    CREATE TABLE IF NOT EXISTS roadmap_minimal_pack (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        software_name TEXT NOT NULL UNIQUE,
        install_url TEXT DEFAULT '',
        note_text TEXT DEFAULT '',
        note TEXT DEFAULT '',
        is_licensed INTEGER DEFAULT 0,
        license_type TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS roadmap_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_id INTEGER NOT NULL,
        software_name TEXT NOT NULL,
        install_url TEXT DEFAULT '',
        note_text TEXT DEFAULT '',
        note TEXT DEFAULT '',
        is_licensed INTEGER DEFAULT 0,
        license_type TEXT DEFAULT '',
        is_done INTEGER DEFAULT 0,
        source TEXT DEFAULT 'custom',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(master_id, software_name),
        FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_roadmap_items_master ON roadmap_items(master_id);

    -- Suivi des logiciels absents d'un scan recent. Le snapshot reste la
    -- verite observee ; cette table porte les decisions et les taches.
    CREATE TABLE IF NOT EXISTS software_followups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_id INTEGER NOT NULL,
        software_key TEXT NOT NULL,
        software_name TEXT NOT NULL,
        old_version TEXT DEFAULT '',
        old_editor TEXT DEFAULT '',
        old_source TEXT DEFAULT '',
        source_snapshot_id INTEGER,
        last_seen_snapshot_id INTEGER,
        last_seen_date TEXT DEFAULT '',
        last_missing_snapshot_id INTEGER,
        last_missing_date TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        note TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        decided_at TIMESTAMP,
        resolved_snapshot_id INTEGER,
        resolved_at TIMESTAMP,
        FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_software_followups_master_status
        ON software_followups(master_id, status);
    CREATE UNIQUE INDEX IF NOT EXISTS ux_software_followups_active
        ON software_followups(master_id, software_key)
        WHERE status <> 'resolved';

    CREATE TABLE IF NOT EXISTS deleted_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        label TEXT NOT NULL DEFAULT '',
        payload_json TEXT NOT NULL,
        deleted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        restored_at TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_deleted_items_pending
        ON deleted_items(restored_at, deleted_at DESC);
    """)


def _migrate_2_snapshot_dates(db):
    """Dates de scan comparables, index et vues latest_snapshots/snapshot_keys."""
    # ── Dates de scan comparables ────────────────────────────────────────────
    # `scan_date` reste la valeur affichee (jj/mm/aaaa) ; `scan_date_iso` sert
    # uniquement au tri et aux comparaisons. Les vues ci-dessous retombent sur
    # une conversion SQL pour les lignes anciennes ou inserees directement.
    snap_cols = [row[1] for row in db.execute("PRAGMA table_info(snapshots)").fetchall()]
    if "scan_date_iso" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN scan_date_iso TEXT DEFAULT ''")

    for row in db.execute(
        "SELECT id, scan_date, created_at, scan_date_iso FROM snapshots WHERE scan_date_iso IS NULL OR scan_date_iso = ''"
    ).fetchall():
        iso = _parse_scan_date_iso(row["scan_date"]) or _parse_scan_date_iso(row["created_at"])
        if iso:
            db.execute("UPDATE snapshots SET scan_date_iso = ? WHERE id = ?", (iso, row["id"]))

    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_snapshots_master_scandate "
        "ON snapshots(master_id, scan_date_iso DESC, id DESC)"
    )

    # Une seule definition du « dernier scan » pour toute l'application.
    # `snapshot_keys.scan_key` est une date ISO comparable, meme pour les
    # anciennes bases qui n'ont pas encore ete backfillees.
    db.executescript("""
    DROP VIEW IF EXISTS snapshot_keys;
    CREATE VIEW snapshot_keys AS
    SELECT
        id,
        master_id,
        COALESCE(
            NULLIF(scan_date_iso, ''),
            CASE
                WHEN scan_date GLOB '[0-3][0-9]/[0-1][0-9]/[0-9][0-9][0-9][0-9] [0-2][0-9]:[0-5][0-9]'
                    THEN substr(scan_date, 7, 4) || '-' || substr(scan_date, 4, 2) || '-' || substr(scan_date, 1, 2)
                         || ' ' || substr(scan_date, 12, 5) || ':00'
                WHEN scan_date GLOB '[0-3][0-9]/[0-1][0-9]/[0-9][0-9][0-9][0-9]'
                    THEN substr(scan_date, 7, 4) || '-' || substr(scan_date, 4, 2) || '-' || substr(scan_date, 1, 2)
                         || ' 00:00:00'
                WHEN scan_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9] [0-2][0-9]:[0-5][0-9]:[0-5][0-9]'
                    THEN scan_date
                WHEN scan_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9] [0-2][0-9]:[0-5][0-9]'
                    THEN scan_date || ':00'
                WHEN scan_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'
                    THEN scan_date || ' 00:00:00'
                ELSE created_at
            END
        ) AS scan_key
    FROM snapshots;

    DROP VIEW IF EXISTS latest_snapshots;
    CREATE VIEW latest_snapshots AS
    SELECT s.*, k.scan_key AS scan_key
    FROM snapshots s
    JOIN snapshot_keys k ON k.id = s.id
    WHERE NOT EXISTS (
        SELECT 1
        FROM snapshot_keys k2
        WHERE k2.master_id = s.master_id
          AND (
              k2.scan_key > k.scan_key
              OR (k2.scan_key = k.scan_key AND k2.id > s.id)
          )
    );
    """)


def _migrate_3_master_identity(db):
    """Workflow inventory/preparation, cle de nom et colonnes ajoutees depuis v2.0."""
    # Migration idempotente: separation explicite des masters inventories et des listes de preparation.
    cols = [row[1] for row in db.execute("PRAGMA table_info(masters)").fetchall()]
    if "workflow_type" not in cols:
        db.execute("ALTER TABLE masters ADD COLUMN workflow_type TEXT DEFAULT 'inventory'")

    db.execute("CREATE INDEX IF NOT EXISTS idx_masters_workflow_pcname ON masters(workflow_type, pc_name)")

    db.execute("UPDATE masters SET workflow_type = 'inventory' WHERE workflow_type IS NULL OR workflow_type = ''")
    db.execute(
        """
        UPDATE masters
        SET workflow_type = 'preparation'
        WHERE id IN (SELECT DISTINCT master_id FROM roadmap_items)
          AND id NOT IN (SELECT DISTINCT master_id FROM snapshots)
        """
    )

    # ── Identite normalisee des masters ─────────────────────────────────────
    # Un meme PC ne doit pas creer trois fiches selon les espaces ou la casse.
    # La cle est calculee en Python (Unicode) puis stockee pour les requetes.
    master_cols = [row[1] for row in db.execute("PRAGMA table_info(masters)").fetchall()]
    snap_cols = [row[1] for row in db.execute("PRAGMA table_info(snapshots)").fetchall()]
    if "pc_name_key" not in master_cols:
        db.execute("ALTER TABLE masters ADD COLUMN pc_name_key TEXT DEFAULT ''")
    if "content_hash" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN content_hash TEXT DEFAULT ''")
    if "services_json" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN services_json TEXT DEFAULT '[]'")
    if "warnings_json" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN warnings_json TEXT DEFAULT '[]'")
    if "script_version" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN script_version TEXT DEFAULT ''")
    if "scan_schema" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN scan_schema INTEGER DEFAULT 0")
    if "generated_at" not in snap_cols:
        db.execute("ALTER TABLE snapshots ADD COLUMN generated_at TEXT DEFAULT ''")

    # L'index unique doit etre recree apres la fusion : sinon le backfill de
    # la deuxieme fiche homonyme echoue avant que les doublons soient fusionnes.
    db.execute("DROP INDEX IF EXISTS idx_masters_workflow_key")

    for row in db.execute("SELECT id, pc_name, pc_name_key FROM masters").fetchall():
        pc_name = str(row["pc_name"] or "").strip()
        key = _master_key(pc_name)
        if pc_name != row["pc_name"] or key != (row["pc_name_key"] or ""):
            db.execute(
                "UPDATE masters SET pc_name = ?, pc_name_key = ? WHERE id = ?",
                (pc_name, key, row["id"]),
            )

    # Migration: ensure software_category column exists (idempotent)
    try:
        db.execute("SELECT software_category FROM software_index LIMIT 1")
    except sqlite3.OperationalError:
        db.execute("ALTER TABLE software_index ADD COLUMN software_category TEXT DEFAULT 'main'")

    # Migration idempotente: metadonnees licence sur software_flags.
    sflag_cols = [row[1] for row in db.execute("PRAGMA table_info(software_flags)").fetchall()]
    if "is_licensed" not in sflag_cols:
        db.execute("ALTER TABLE software_flags ADD COLUMN is_licensed INTEGER DEFAULT 0")
    if "license_type" not in sflag_cols:
        db.execute("ALTER TABLE software_flags ADD COLUMN license_type TEXT DEFAULT ''")

    # Migration idempotente: pack minimal URL + note separee + licence.
    mp_cols = [row[1] for row in db.execute("PRAGMA table_info(roadmap_minimal_pack)").fetchall()]
    if "install_url" not in mp_cols:
        db.execute("ALTER TABLE roadmap_minimal_pack ADD COLUMN install_url TEXT DEFAULT ''")
    if "note_text" not in mp_cols:
        db.execute("ALTER TABLE roadmap_minimal_pack ADD COLUMN note_text TEXT DEFAULT ''")
    if "is_licensed" not in mp_cols:
        db.execute("ALTER TABLE roadmap_minimal_pack ADD COLUMN is_licensed INTEGER DEFAULT 0")
    if "license_type" not in mp_cols:
        db.execute("ALTER TABLE roadmap_minimal_pack ADD COLUMN license_type TEXT DEFAULT ''")

    # Migration idempotente: checklist master URL + note separee + licence.
    ri_cols = [row[1] for row in db.execute("PRAGMA table_info(roadmap_items)").fetchall()]
    if "install_url" not in ri_cols:
        db.execute("ALTER TABLE roadmap_items ADD COLUMN install_url TEXT DEFAULT ''")
    if "note_text" not in ri_cols:
        db.execute("ALTER TABLE roadmap_items ADD COLUMN note_text TEXT DEFAULT ''")
    if "is_licensed" not in ri_cols:
        db.execute("ALTER TABLE roadmap_items ADD COLUMN is_licensed INTEGER DEFAULT 0")
    if "license_type" not in ri_cols:
        db.execute("ALTER TABLE roadmap_items ADD COLUMN license_type TEXT DEFAULT ''")

    # Backfill: si l'ancien champ note etait utilise, on le copie dans note_text.
    db.execute("UPDATE roadmap_minimal_pack SET note_text = note WHERE (note_text IS NULL OR note_text = '') AND note IS NOT NULL AND note <> ''")
    db.execute("UPDATE roadmap_items SET note_text = note WHERE (note_text IS NULL OR note_text = '') AND note IS NOT NULL AND note <> ''")


def _migrate_4_master_merge(db):
    """Fusion des doublons de masters homonymes et index unique."""
    # Fusion des doublons deja presents : on garde la fiche la plus ancienne,
    # puis on deplace snapshots, flags et checklist avant de supprimer l'autre.
    # Ce bloc est execute apres toutes les migrations de colonnes pour rester
    # compatible avec les anciennes bases.
    duplicate_groups = db.execute(
        """
        SELECT workflow_type, pc_name_key, MIN(id) AS keep_id
        FROM masters
        WHERE pc_name_key <> ''
        GROUP BY workflow_type, pc_name_key
        HAVING COUNT(*) > 1
        """
    ).fetchall()
    for group in duplicate_groups:
        keep_id = group["keep_id"]
        duplicate_ids = [
            row["id"]
            for row in db.execute(
                "SELECT id FROM masters WHERE workflow_type = ? AND pc_name_key = ? AND id <> ?",
                (group["workflow_type"], group["pc_name_key"], keep_id),
            ).fetchall()
        ]
        for duplicate_id in duplicate_ids:
            db.execute("UPDATE snapshots SET master_id = ? WHERE master_id = ?", (keep_id, duplicate_id))
            db.execute(
                """
                INSERT OR IGNORE INTO software_flags
                    (master_id, software_name, is_important, note, is_licensed, license_type)
                SELECT ?, software_name, is_important, note, is_licensed, license_type
                FROM software_flags WHERE master_id = ?
                """,
                (keep_id, duplicate_id),
            )
            db.execute("DELETE FROM software_flags WHERE master_id = ?", (duplicate_id,))
            db.execute(
                """
                INSERT OR IGNORE INTO roadmap_items
                    (master_id, software_name, install_url, note_text, note,
                     is_licensed, license_type, is_done, source, created_at)
                SELECT ?, software_name, install_url, note_text, note,
                       is_licensed, license_type, is_done, source, created_at
                FROM roadmap_items WHERE master_id = ?
                """,
                (keep_id, duplicate_id),
            )
            db.execute("DELETE FROM roadmap_items WHERE master_id = ?", (duplicate_id,))
            db.execute("DELETE FROM masters WHERE id = ?", (duplicate_id,))

    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_masters_workflow_key "
        "ON masters(workflow_type, pc_name_key) WHERE pc_name_key <> ''"
    )


def _migrate_5_catalogue_coverage(db):
    """Tables du portail, alias et cle normalisee de couverture logicielle."""
    # ─── NOUVELLES TABLES : portail demandes logiciels ───────────────────────

    db.executescript("""
    CREATE TABLE IF NOT EXISTS admin_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS app_meta (
        key TEXT PRIMARY KEY,
        value TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS logiciels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom TEXT NOT NULL UNIQUE,
        categorie TEXT DEFAULT '',
        description TEXT DEFAULT '',
        dans_pack_base INTEGER DEFAULT 0,
        actif INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS logiciel_versions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        logiciel_id INTEGER NOT NULL,
        numero_version TEXT NOT NULL,
        type_licence TEXT DEFAULT '',
        gratuit_education INTEGER DEFAULT 1,
        url_download TEXT DEFAULT '',
        commentaires TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (logiciel_id) REFERENCES logiciels(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS logiciel_plugins (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        logiciel_id INTEGER NOT NULL,
        nom TEXT NOT NULL,
        optionnel INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (logiciel_id) REFERENCES logiciels(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS logiciel_guides (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        logiciel_id INTEGER NOT NULL UNIQUE,
        guide_markdown TEXT DEFAULT '',
        comptes_info TEXT DEFAULT '',
        troubleshooting_json TEXT DEFAULT '[]',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (logiciel_id) REFERENCES logiciels(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS logiciel_aliases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        logiciel_id INTEGER NOT NULL,
        alias_nom TEXT NOT NULL,
        alias_norm TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(logiciel_id, alias_norm),
        FOREIGN KEY (logiciel_id) REFERENCES logiciels(id) ON DELETE CASCADE
    );

    CREATE INDEX IF NOT EXISTS idx_logiciel_aliases_norm ON logiciel_aliases(alias_norm);

    CREATE TABLE IF NOT EXISTS prof_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE,
        nom TEXT NOT NULL,
        token TEXT NOT NULL UNIQUE,
        actif INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS demandes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prof_token_id INTEGER NOT NULL,
        logiciel_id INTEGER NOT NULL,
        version_id INTEGER,
        precisions TEXT DEFAULT '',
        statut TEXT DEFAULT 'Demandé',
        notes_internes TEXT DEFAULT '',
        date_demande TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        date_installation TIMESTAMP,
        FOREIGN KEY (prof_token_id) REFERENCES prof_tokens(id) ON DELETE CASCADE,
        FOREIGN KEY (logiciel_id) REFERENCES logiciels(id) ON DELETE CASCADE,
        FOREIGN KEY (version_id) REFERENCES logiciel_versions(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS demande_plugins (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        demande_id INTEGER NOT NULL,
        plugin_id INTEGER NOT NULL,
        UNIQUE(demande_id, plugin_id),
        FOREIGN KEY (demande_id) REFERENCES demandes(id) ON DELETE CASCADE,
        FOREIGN KEY (plugin_id) REFERENCES logiciel_plugins(id) ON DELETE CASCADE
    );
    """)

    # Migration: cle normalisee des noms pour la couverture logicielle.
    si_cols = [row[1] for row in db.execute("PRAGMA table_info(software_index)").fetchall()]
    if "software_name_norm" not in si_cols:
        db.execute(
            "ALTER TABLE software_index ADD COLUMN software_name_norm TEXT DEFAULT ''"
        )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_software_index_name_norm "
        "ON software_index(software_name_norm)"
    )
    rows = db.execute(
        "SELECT id, software_name FROM software_index "
        "WHERE COALESCE(software_name_norm, '') = ''"
    ).fetchall()
    if rows:
        db.executemany(
            "UPDATE software_index SET software_name_norm = ? WHERE id = ?",
            [
                (_normalize_software_name(row["software_name"]), row["id"])
                for row in rows
            ],
        )


def _migrate_6_audit_log(db):
    """Journal des ecritures : qui a change quoi, quand et depuis quelle IP."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            username TEXT NOT NULL DEFAULT '',
            user_id INTEGER,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT '',
            target_id INTEGER,
            target_label TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            ip TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_audit_log_created
            ON audit_log(created_at DESC, id DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_log_action
            ON audit_log(action, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_log_user
            ON audit_log(username, created_at DESC);
        """
    )


def _migrate_7_admin_roles(db):
    """Colonne de role des comptes ; le role unique est `admin`."""
    cols = [row[1] for row in db.execute("PRAGMA table_info(admin_users)").fetchall()]
    if "role" not in cols:
        db.execute(
            "ALTER TABLE admin_users ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'"
        )


def _migrate_8_accounts_active(db):
    """Un compte peut etre desactive sans perdre son historique d'audit."""
    cols = [row[1] for row in db.execute("PRAGMA table_info(admin_users)").fetchall()]
    if "is_active" not in cols:
        db.execute(
            "ALTER TABLE admin_users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1"
        )


def _migrate_9_software_manual(db):
    """Logiciels declares a la main sur un master, hors scan."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS software_manual (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            master_id INTEGER NOT NULL,
            software_name TEXT NOT NULL COLLATE NOCASE,
            software_version TEXT DEFAULT '',
            software_editor TEXT DEFAULT '',
            software_category TEXT DEFAULT 'main',
            note TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(master_id, software_name),
            FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_software_manual_master
            ON software_manual(master_id, software_name);
        """
    )


def _migrate_10_preparation_lists(db):
    """Listes de logiciels nommees, reutilisables pour preparer un master."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS preparation_lists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS preparation_list_items (
            list_id INTEGER NOT NULL,
            software_name TEXT NOT NULL COLLATE NOCASE,
            note TEXT DEFAULT '',
            PRIMARY KEY (list_id, software_name),
            FOREIGN KEY (list_id) REFERENCES preparation_lists(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_preparation_list_items_list
            ON preparation_list_items(list_id, software_name);
        """
    )


def _migrate_11_catalog_inventory_category(db):
    """Categorie d'inventaire explicite sur les logiciels du catalogue."""
    columns = {
        row["name"]
        for row in db.execute("PRAGMA table_info(logiciels)").fetchall()
    }
    if "categorie_inventaire" not in columns:
        db.execute(
            "ALTER TABLE logiciels ADD COLUMN categorie_inventaire TEXT DEFAULT ''"
        )


def _migrate_12_software_icons(db):
    """Icones des applications, une ligne par nom normalise."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS software_icons (
            software_name_norm TEXT PRIMARY KEY,
            software_name TEXT NOT NULL DEFAULT '',
            icon TEXT NOT NULL DEFAULT '',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )


def _migrate_14_checklist_state(db):
    """Dernier usage de checklist et historique des checklists enregistrees."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS checklist_preferences (
            master_id INTEGER PRIMARY KEY,
            usage TEXT NOT NULL DEFAULT 'importants',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS checklist_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            master_id INTEGER NOT NULL,
            usage TEXT NOT NULL DEFAULT 'importants',
            filters_summary TEXT DEFAULT '',
            item_count INTEGER DEFAULT 0,
            checked_count INTEGER DEFAULT 0,
            checked_json TEXT DEFAULT '[]',
            created_by TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_checklist_runs_master
            ON checklist_runs(master_id, created_at DESC, id DESC);
        """
    )


def _migrate_15_checklist_user_preferences(db):
    """Reconstruit les preferences de checklist par compte staff.

    La version 14 ne stockait qu'un choix par master, partage par tous les
    navigateurs. Une preference partagee ne peut pas etre attribuee a un compte
    precis : la table est recreee avec une cle ``(master_id, user_key)`` et les
    anciens choix sont abandonnes, chaque compte repartant de « importants ».
    """
    columns = {
        row["name"]
        for row in db.execute("PRAGMA table_info(checklist_preferences)").fetchall()
    }
    if "user_key" in columns:
        return
    db.executescript(
        """
        DROP TABLE IF EXISTS checklist_preferences_user;
        CREATE TABLE checklist_preferences_user (
            master_id INTEGER NOT NULL,
            user_key TEXT NOT NULL DEFAULT '',
            usage TEXT NOT NULL DEFAULT 'importants',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (master_id, user_key),
            FOREIGN KEY (master_id) REFERENCES masters(id) ON DELETE CASCADE
        );
        """
    )
    db.execute("DROP TABLE IF EXISTS checklist_preferences")
    db.execute(
        "ALTER TABLE checklist_preferences_user RENAME TO checklist_preferences"
    )


def _migrate_16_demande_indexes(db):
    """Index des colonnes filtrees de `demandes` (portail et pages admin).

    Les cles etrangeres ne sont pas indexees par SQLite : sans ces index, une
    recherche par professeur ou par logiciel, et le comptage par statut du
    tableau de bord, balaient toute la table `demandes`.
    """
    db.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_demandes_logiciel ON demandes(logiciel_id);
        CREATE INDEX IF NOT EXISTS idx_demandes_prof ON demandes(prof_token_id);
        CREATE INDEX IF NOT EXISTS idx_demandes_statut ON demandes(statut);
        """
    )


def _migrate_17_traces_auteur(db):
    """Trace d'auteur : identifiant stable a cote du nom affiche.

    L'identifiant est celui de ``current_identity()`` (``sub`` en SSO, ``admin``
    pour le compte local) ; le nom reste un instantane. Les entrees anterieures
    gardent ``identifiant = ''`` : rien n'est reecrit ni supprime.
    """
    colonnes = [
        row[1] for row in db.execute("PRAGMA table_info(audit_log)").fetchall()
    ]
    if "identifiant" not in colonnes:
        db.execute(
            "ALTER TABLE audit_log ADD COLUMN identifiant TEXT NOT NULL DEFAULT ''"
        )
    colonnes = [
        row[1]
        for row in db.execute("PRAGMA table_info(checklist_runs)").fetchall()
    ]
    if "created_by_identifiant" not in colonnes:
        db.execute(
            "ALTER TABLE checklist_runs ADD COLUMN created_by_identifiant "
            "TEXT NOT NULL DEFAULT ''"
        )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_log_identifiant "
        "ON audit_log(identifiant, created_at DESC)"
    )


def _migrate_18_roles_admin_only(db):
    """Un seul rôle : tout compte existant devient administrateur.

    Le rôle `technicien` est supprimé (deux profils seulement : visiteur et
    admin). Les comptes créés avant cette version gardent leur mot de passe et
    leur état actif ; seul leur rôle change, une fois, par cette migration.
    """
    db.execute(
        "UPDATE admin_users SET role = 'admin' WHERE role = 'technicien'"
    )


def _migrate_19_auth_epoch_changed_at(db):
    """Horodatage du dernier changement de mot de passe admin.

    Les bases antérieures n'ont pas la date du dernier reset : elle est posée
    à la migration. Un cookie partagé émis avant est refusé, un cookie émis
    après est accepté sur les cinq applications.
    """
    changed = db.execute(
        "SELECT value FROM app_meta WHERE key = 'auth_epoch_changed_at'"
    ).fetchone()
    if changed is not None:
        return
    row = db.execute(
        "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
    ).fetchone()
    try:
        epoch = max(0, int(row["value"])) if row else 0
    except (TypeError, ValueError):
        epoch = 0
    db.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) "
        "VALUES ('auth_epoch_changed_at', ?)",
        (str(time.time()) if epoch > 0 else "0",),
    )


def _migrate_13_software_catalog(db):
    """Catalogue technique des logiciels decouverts, une ligne par nom."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS software_catalog (
            software_name_norm TEXT PRIMARY KEY,
            software_name TEXT NOT NULL DEFAULT '',
            software_version TEXT DEFAULT '',
            software_editor TEXT DEFAULT '',
            software_category TEXT DEFAULT 'main',
            first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_software_catalog_name
            ON software_catalog(software_name COLLATE NOCASE);
        """
    )
    # Reprise de l'historique : l'index contient deja tous les scans. Le
    # ROW_NUMBER retient la ligne la plus recente pour le nom, les agregats
    # gardent la premiere et la derniere date de detection.
    db.execute(
        """
        INSERT OR IGNORE INTO software_catalog (
            software_name_norm, software_name, software_version,
            software_editor, software_category, first_seen_at, last_seen_at
        )
        SELECT software_name_norm, software_name, software_version,
               software_editor, software_category, first_seen_at, last_seen_at
        FROM (
            SELECT si.software_name_norm AS software_name_norm,
                   si.software_name AS software_name,
                   COALESCE(si.software_version, '') AS software_version,
                   COALESCE(si.software_editor, '') AS software_editor,
                   COALESCE(NULLIF(si.software_category, ''), 'main') AS software_category,
                   MIN(COALESCE(s.created_at, CURRENT_TIMESTAMP)) OVER (
                       PARTITION BY si.software_name_norm
                   ) AS first_seen_at,
                   MAX(COALESCE(s.created_at, CURRENT_TIMESTAMP)) OVER (
                       PARTITION BY si.software_name_norm
                   ) AS last_seen_at,
                   ROW_NUMBER() OVER (
                       PARTITION BY si.software_name_norm
                       ORDER BY s.created_at DESC, si.id DESC
                   ) AS rang
            FROM software_index si
            JOIN snapshots s ON s.id = si.snapshot_id
            WHERE COALESCE(si.software_name_norm, '') <> ''
        )
        WHERE rang = 1
        """
    )


_SCHEMA_MIGRATIONS = [
    (1, "tables de base", _migrate_1_core_schema),
    (2, "dates de scan", _migrate_2_snapshot_dates),
    (3, "identite des masters", _migrate_3_master_identity),
    (4, "fusion des doublons", _migrate_4_master_merge),
    (5, "catalogue et couverture", _migrate_5_catalogue_coverage),
    (6, "journal d'audit", _migrate_6_audit_log),
    (7, "rôles des comptes", _migrate_7_admin_roles),
    (8, "comptes actifs", _migrate_8_accounts_active),
    (9, "logiciels ajoutes a la main", _migrate_9_software_manual),
    (10, "listes de preparation", _migrate_10_preparation_lists),
    (11, "categorie d'inventaire du catalogue", _migrate_11_catalog_inventory_category),
    (12, "icones des logiciels", _migrate_12_software_icons),
    (13, "catalogue des logiciels decouverts", _migrate_13_software_catalog),
    (14, "preferences et historique de checklist", _migrate_14_checklist_state),
    (15, "preferences de checklist par compte", _migrate_15_checklist_user_preferences),
    (16, "index des demandes", _migrate_16_demande_indexes),
    (17, "traces d'auteur", _migrate_17_traces_auteur),
    (18, "role administrateur unique", _migrate_18_roles_admin_only),
    (19, "horodatage du mot de passe admin", _migrate_19_auth_epoch_changed_at),
]

assert SCHEMA_VERSION == _SCHEMA_MIGRATIONS[-1][0]


def _apply_schema_migrations(db):
    """Applique dans l'ordre les migrations non encore enregistrees.

    Une etape est enregistree dans `schema_version` juste apres son execution :
    si une migration ulterieure echoue, les precedentes restent acquises et la
    suivante reprend au bon endroit. Chaque etape etant idempotente, rejouer
    une base ancienne sans table `schema_version` reste sans effet de bord.
    """
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    applied = {
        row["version"] for row in db.execute("SELECT version FROM schema_version")
    }
    for version, name, migration in _SCHEMA_MIGRATIONS:
        if version in applied:
            continue
        migration(db)
        db.execute(
            "INSERT OR IGNORE INTO schema_version (version, name) VALUES (?, ?)",
            (version, name),
        )
        db.commit()


def _seed_initial_data(db):
    # Seed initial unique. Le marqueur evite qu'un admin ou un logiciel du pack
    # supprime volontairement reapparaisse au prochain demarrage.
    seed_done = db.execute(
        "SELECT value FROM app_meta WHERE key = 'initial_seed'"
    ).fetchone()
    if not seed_done:
        # Aucun compte admin n'est cree ici : sur une installation neuve, le
        # compte de secours est regle par le lanceur / suite_admin.py.
        pack_base = [
            ("VLC media player", "Multimédia", "Lecteur multimédia universel", 1),
            ("7-Zip", "Utilitaires", "Archiveur de fichiers gratuit", 1),
            ("SumatraPDF", "Bureautique", "Lecteur PDF léger et rapide", 1),
        ]
        for nom, cat, desc, pack in pack_base:
            db.execute(
                "INSERT OR IGNORE INTO logiciels (nom, categorie, description, dans_pack_base) VALUES (?, ?, ?, ?)",
                (nom, cat, desc, pack)
            )
        db.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('initial_seed', '1')"
        )



def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=5000")
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.OperationalError:
        # Certains montages reseau ne supportent pas WAL : on reste en mode par defaut.
        pass
    _apply_schema_migrations(db)
    _seed_initial_data(db)
    db.commit()
    db.close()

init_db()



def _load_secret_key():
    """Cle de session : environnement sain, sinon cle aleatoire persistee.

    Une cle par defaut connue permettrait de forger un cookie admin ; on la
    remplace par une valeur aleatoire stockee en base pour survivre aux
    redemarrages sans dependre d'une variable d'environnement.
    """
    env_key = (os.environ.get("SECRET_KEY") or "").strip()
    if _is_strong_secret_key(env_key):
        return env_key
    if env_key:
        app.logger.warning(
            "SECRET_KEY fournie mais trop courte ou faible : elle est ignoree."
        )

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    try:
        row = conn.execute(
            "SELECT value FROM app_meta WHERE key = 'secret_key'"
        ).fetchone()
        if row and row["value"]:
            return row["value"]
        generated = secrets.token_hex(32)
        # Plusieurs workers peuvent demarrer ensemble : le premier insere sa
        # cle, les suivants relisent celle qui est persistee. Sinon chaque
        # worker signerait les sessions avec une cle differente.
        conn.execute(
            "INSERT OR IGNORE INTO app_meta (key, value) VALUES ('secret_key', ?)",
            (generated,),
        )
        conn.commit()
        stored = conn.execute(
            "SELECT value FROM app_meta WHERE key = 'secret_key'"
        ).fetchone()
        app.logger.warning(
            "SECRET_KEY exploitable absente : cle aleatoire persistee dans la base."
        )
        return stored["value"] if stored else generated
    finally:
        conn.close()


# Clé de signature de session propre à FabInventory. Même dérivation que
# `fabsuite_core.auth` : les applications peuvent partager
# FLASK_SECRET_KEY, un cookie PretGo rejoué sous le nom FabInventory est
# rejeté pour signature invalide. La clé dérivée reste stable d'un démarrage
# à l'autre puisque la clé de base l'est aussi.
SESSION_SECRET_CONTEXT = "fabsuite-session"


def _derive_session_secret(base_secret, app_name="fabinventory"):
    """Sous-clé de session propre à l'application."""
    material = f"{SESSION_SECRET_CONTEXT}:{app_name}".encode("utf-8")
    return hmac.new(
        str(base_secret).encode("utf-8"), material, hashlib.sha256
    ).hexdigest()


_BASE_SECRET_KEY = _load_secret_key()
app.secret_key = _derive_session_secret(_BASE_SECRET_KEY, "fabinventory")


# ─── RÔLES ET DÉCORATEUR AUTH ADMIN ──────────────────────────────────────────
# Un seul rôle : `admin` (tout). Un visiteur n'a pas de session. Une session
# sans rôle ou avec un rôle inconnu est refusée (fail-closed) : le rôle
# `technicien` a disparu et la migration 18 convertit les anciens comptes.

ROLE_ADMIN = "admin"
ROLE_LECTEUR = "lecteur"


def _current_role():
    """Rôle de la session, fail-closed.

    - compte admin partagé ou session locale de secours : ``admin`` ;
    - compte Keycloak ordinaire possédant au moins un droit dans son profil :
      ``lecteur`` (les droits fins sont vérifiés par endpoint) ;
    - compte sans profil, sans fiche ou au profil vide : aucun rôle.
    """
    if not session.get("admin_logged_in"):
        return None
    from fabsuite_core.droits import a_droit, droits_utilisateur, est_admin_suite
    if est_admin_suite() or a_droit("suite.all_data"):
        return ROLE_ADMIN
    droits = droits_utilisateur()
    if droits:
        return ROLE_LECTEUR
    return None


def _actions_endpoint_fabinventory(endpoint):
    """Actions du profil qui autorisent cet endpoint (lecture ou écriture)."""
    if not endpoint:
        return []
    for table_name in (
        "FABINVENTORY_DROITS_ROUTES",
        "FABINVENTORY_ACCESS_ROUTES",
        "FABINVENTORY_ACCESS_EXPORT_ROUTES",
    ):
        table = globals().get(table_name) or {}
        mapped = table.get(endpoint)
        if mapped is None:
            continue
        if callable(mapped):
            try:
                mapped = mapped(request.args if request.method == "GET" else request.form)
            except TypeError:
                try:
                    mapped = mapped()
                except Exception:
                    mapped = None
        if not mapped:
            continue
        if isinstance(mapped, str):
            return [mapped]
        return [str(item) for item in mapped if item]
    return []


def _droit_endpoint_actuel():
    """Vrai si le profil de la session ouvre l'endpoint courant."""
    from fabsuite_core.droits import a_droit, est_admin_suite
    if est_admin_suite():
        return True
    actions = _actions_endpoint_fabinventory(request.endpoint)
    return any(a_droit(action) for action in actions)


def _voir_sensible():
    """Données sensibles FabInventory : admin ou case dédiée du profil."""
    if not session.get("admin_logged_in"):
        return False
    from fabsuite_core.droits import a_droit, est_admin_suite
    return bool(est_admin_suite() or a_droit("fabinventory.sensitive.view"))


def roles_required(*roles):
    """Session obligatoire, puis rôle ou droit du profil pour l'endpoint."""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not session.get('admin_logged_in'):
                return redirect(url_for('admin_login'))
            role = _current_role()
            if role in roles:
                return f(*args, **kwargs)
            if ROLE_ADMIN in roles and _droit_endpoint_actuel():
                return f(*args, **kwargs)
            from fabsuite_core.droits import refus_droit
            actions = _actions_endpoint_fabinventory(request.endpoint)
            return refus_droit(actions[0] if actions else None, app_label="FabInventory")
        if ROLE_ADMIN in roles:
            decorated.fabsuite_admin_required = True
        return decorated
    return decorator


# L'espace /admin et les gestes d'inventaire : administrateur ou droit du profil.
admin_required = roles_required(ROLE_ADMIN)

# Longueur minimale commune aux mots de passe (paramètres et comptes).
MIN_PASSWORD_LENGTH = 6


def _get_admin_user():
    """Retourne le nom d'utilisateur admin connecté (pour affichage)."""
    return session.get('admin_username', 'admin')


def _suite_admin_username(db):
    """Identifiant du compte de secours commun, réglé par le lanceur."""
    try:
        row = db.execute(
            "SELECT value FROM app_meta WHERE key = 'suite_admin_username'"
        ).fetchone()
    except sqlite3.Error:
        row = None
    nom = str(row["value"] or "").strip() if row else ""
    return nom or DEFAULT_ADMIN_USERNAME


def _effacer_marqueur_suite(db):
    """Un changement local fait diverger le compte des autres applications."""
    try:
        db.execute("DELETE FROM app_meta WHERE key = 'suite_credential_id'")
    except sqlite3.Error:
        pass


def _admin_password_is_default(db):
    """Vrai si le compte historique porte encore le mot de passe 1234.

    Le drapeau `admin_password_is_default` n'est plus lu ni ecrit : une base
    existante qui gardait admin / 1234 est detectee par son empreinte et le
    changement reste impose a la connexion locale.
    """
    row = db.execute(
        "SELECT password_hash FROM admin_users WHERE username = ?",
        (_suite_admin_username(db),),
    ).fetchone()
    if not row:
        return False
    try:
        return bool(check_password_hash(row["password_hash"], DEFAULT_ADMIN_PASSWORD))
    except (TypeError, ValueError):
        return False


def _auth_epoch(db):
    """Version globale d'authentification, incrémentée par un reset admin."""
    row = db.execute("SELECT value FROM app_meta WHERE key = 'auth_epoch'").fetchone()
    try:
        return max(0, int(row["value"])) if row else 0
    except (TypeError, ValueError):
        return 0


def _auth_epoch_changed_at(db):
    """Horodatage POSIX du dernier changement de mot de passe admin (0 si inconnu)."""
    row = db.execute(
        "SELECT value FROM app_meta WHERE key = 'auth_epoch_changed_at'"
    ).fetchone()
    if not row:
        return 0.0
    try:
        return max(0.0, float(row["value"]))
    except (TypeError, ValueError):
        return 0.0


def _bump_auth_epoch(db):
    """Invalide toutes les sessions existantes et retourne la nouvelle version."""
    db.execute(
        "INSERT INTO app_meta (key, value) VALUES ('auth_epoch', '1') "
        "ON CONFLICT(key) DO UPDATE SET value = "
        "CAST(CAST(COALESCE(NULLIF(value, ''), '0') AS INTEGER) + 1 AS TEXT)"
    )
    db.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) "
        "VALUES ('auth_epoch_changed_at', ?)",
        (str(time.time()),),
    )
    return _auth_epoch(db)


@app.context_processor
def _inject_role():
    """Expose le rôle aux templates : la décision d'accès reste côté serveur."""
    logged_in = bool(session.get('admin_logged_in'))
    role = _current_role()
    # En-tête commun : nom affiché et initiales de la session. Hors session,
    # rien n'est exposé : le gabarit montre le bouton « Connexion » seul.
    nom = (session.get('admin_username') or '').strip() if logged_in else ''
    mots = [mot for mot in nom.split() if mot]
    initiales = ''.join(mot[0] for mot in mots[:2]).upper()
    return {
        "connecte": logged_in,
        "is_admin": logged_in and role == ROLE_ADMIN,
        "admin_name": nom,
        "admin_initials": initiales,
        "csrf_token": _csrf_value,
        "csrf_script": CSRF_SCRIPT,
        "jeton_soumission": _jeton_soumission,
    }


@app.errorhandler(403)
def forbidden(error):
    """Une session sans rôle administrateur reste hors de l'administration."""
    if request.path.startswith("/api/"):
        return jsonify({"error": "Action réservée aux administrateurs"}), 403
    return render_template("403.html"), 403


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Ressource introuvable"}), 404
    return render_template("404.html"), 404


@app.errorhandler(413)
def payload_too_large(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Fichier trop volumineux (maximum 32 Mo)."}), 413
    return render_template("413.html"), 413


@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("Erreur interne non geree")
    if request.path.startswith("/api/"):
        return jsonify({"error": "Erreur interne du serveur"}), 500
    return render_template("500.html"), 500


# ─── JOURNAL D'AUDIT ─────────────────────────────────────────────────────────
# Chaque ecriture journalisee garde l'auteur, l'action, la cible et un resume.
# Les notes de licence et les mots de passe ne sont jamais recopies : les
# resumes ne contiennent que des faits (booleens, types, compteurs).

AUDIT_RETENTION_DEFAULT_DAYS = 365
AUDIT_RETENTION_MAX_DAYS = 3650
AUDIT_PAGE_SIZE = 100
AUDIT_ACTION_LABELS = {
    "import": "Import d'inventaire",
    "master_create": "Création de master",
    "master_update": "Nouveau scan",
    "master_edit": "Modification de master",
    "master_delete": "Suppression de master",
    "snapshot_delete": "Suppression de scan",
    "trash_restore": "Restauration",
    "trash_purge": "Purge de la corbeille",
    "flag": "Flag logiciel",
    "roadmap_add": "Ajout checklist",
    "roadmap_update": "Modification checklist",
    "roadmap_toggle": "Cochage checklist",
    "roadmap_delete": "Suppression checklist",
    "roadmap_pack": "Application du pack minimal",
    "roadmap_from_importants": "Preparation depuis les importants",
    "software_manual_add": "Ajout logiciel manuel",
    "software_manual_delete": "Retrait logiciel manuel",
    "preparation_list_save": "Liste de preparation enregistree",
    "preparation_list_apply": "Liste de preparation appliquee",
    "preparation_list_delete": "Liste de preparation supprimee",
    "pack_add": "Ajout au pack minimal",
    "pack_update": "Modification du pack minimal",
    "pack_delete": "Retrait du pack minimal",
    "followup": "Décision d'absence",
    "checklist_save": "Enregistrement de checklist",
    "settings": "Paramètres",
    "account_create": "Création de compte",
    "account_password": "Mot de passe de compte",
    "account_toggle": "Activation de compte",
}


def _audit_retention_days(db):
    """Jours de conservation du journal ; 0 signifie « sans limite »."""
    row = db.execute(
        "SELECT value FROM app_meta WHERE key = 'audit_retention_days'"
    ).fetchone()
    try:
        days = int(row["value"]) if row else AUDIT_RETENTION_DEFAULT_DAYS
    except (TypeError, ValueError):
        days = AUDIT_RETENTION_DEFAULT_DAYS
    if days < 0:
        return AUDIT_RETENTION_DEFAULT_DAYS
    return days


def _purge_audit_log(db):
    """Supprime les entrees plus anciennes que la retention configuree."""
    days = _audit_retention_days(db)
    if days == 0:
        return 0
    cur = db.execute(
        "DELETE FROM audit_log WHERE created_at < datetime('now', ?)",
        (f"-{days} days",),
    )
    return cur.rowcount or 0


def _auteur_trace():
    """(identifiant stable, nom affiche) d'une trace d'ecriture.

    Contrat de docs/IDENTITY.md §3 : l'identifiant de ``current_identity()``
    est la cle, le nom affiche un instantane. Sans session, l'identifiant est
    vide : on n'invente jamais d'auteur.
    """
    identifiant, nom = auteur_courant()
    return identifiant, nom or session.get("admin_username") or ""


def _audit(db, action, target_type="", target_id=None, target_label="", summary=""):
    """Ajoute une entree au journal ; l'appelant valide avec son commit."""
    _purge_audit_log(db)
    identifiant, username = _auteur_trace()
    db.execute(
        """
        INSERT INTO audit_log
        (username, identifiant, user_id, action, target_type, target_id,
         target_label, summary, ip)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            username,
            identifiant,
            session.get("admin_user_id"),
            action,
            target_type or "",
            target_id,
            (target_label or "")[:200],
            (summary or "")[:500],
            (request.remote_addr or "")[:45],
        ),
    )


def _audit_filter_args(args):
    """Traduit les filtres de la page en clauses SQL parametrees."""
    user = (args.get("user") or "").strip()
    action = (args.get("action") or "").strip()
    date_from = (args.get("from") or "").strip()
    date_to = (args.get("to") or "").strip()
    where, params = [], []
    if user:
        where.append("username = ?")
        params.append(user)
    if action in AUDIT_ACTION_LABELS:
        where.append("action = ?")
        params.append(action)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_from):
        where.append("date(created_at) >= date(?)")
        params.append(date_from)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_to):
        where.append("date(created_at) <= date(?)")
        params.append(date_to)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    return clause, params, {
        "user": user,
        "action": action if action in AUDIT_ACTION_LABELS else "",
        "from": date_from if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_from) else "",
        "to": date_to if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_to) else "",
    }


# ─── ACCÈS ADMINISTRATEUR UNIQUE ─────────────────────────────────────────────
# FabInventory est un outil interne : toutes les pages et API exigent une
# session administrateur (compte local, compte de la suite ou profil admin
# Keycloak). Seuls la page de connexion, le parcours OIDC de connexion, le
# manifeste FabSuite (version et nom, sans donnee d'inventaire) et les
# fichiers statiques restent accessibles sans session.
_ADMIN_ONLY_EXEMPT_ENDPOINTS = {
    "static",
    "admin_login",
    "admin_logout",
    "oidc_sso.login",
    "oidc_sso.callback",
    "fabsuite_manifest",
    "favicon_ico",
}


def _admin_only_exempt(endpoint):
    """Vrai pour la connexion et les fichiers statiques uniquement."""
    if not endpoint:
        return True
    if endpoint in _ADMIN_ONLY_EXEMPT_ENDPOINTS:
        return True
    return endpoint == "static" or endpoint.endswith(".static")


@app.before_request
def _revoke_stale_admin_session():
    """Un reset CLI ou un changement de mot de passe révoque les autres sessions."""
    if not session.get("admin_logged_in"):
        return None
    try:
        session_epoch = int(session.get("auth_epoch"))
    except (TypeError, ValueError):
        session_epoch = 0
    if session_epoch != _auth_epoch(get_db()):
        session.clear()
    return None


def _redirection_sso_automatique():
    """Envoie une page anonyme directement vers Keycloak quand le SSO est actif.

    La session Keycloak partagee (.mawheart.fr) evite une etape : FabHome
    « Ouvrir » arrive directement dans l'application. En mode secours/local,
    la page de connexion locale reste la seule destination ; un echec SSO
    revient sur /admin/login, qui est exempt, donc jamais de boucle.
    """
    if request.method not in ("GET", "HEAD"):
        return None
    if request.path == "/admin/logout" or request.args.get("secours") == "1":
        return None
    try:
        if sso_mode.etat_actuel() != sso_mode.STATE_SSO:
            return None
        next_url = _safe_internal_next(request.full_path.rstrip("?")) or "/"
        return redirect(url_for("oidc_sso.login", next=next_url))
    except Exception:
        return None


@app.before_request
def _require_admin_for_all():
    """Ferme chaque page et chaque API sans session administrateur."""
    if _admin_only_exempt(request.endpoint):
        return None
    if not session.get("admin_logged_in"):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Authentification admin requise"}), 401
        if request.path == "/admin/password":
            return redirect(url_for("admin_login", next=url_for("admin_password")))
        if request.path == "/admin/unlock":
            return redirect(url_for("admin_login", next=url_for("admin_settings")))
        redirection_sso = _redirection_sso_automatique()
        if redirection_sso is not None:
            return redirection_sso
        return redirect(url_for("admin_login"))
    if _current_role() is None:
        from fabsuite_core.droits import refus_droit
        return refus_droit("fabinventory.consulter")
    return None


# ─── PROTECTION DES ÉCRITURES ────────────────────────────────────────────────
# Les écritures gardent leur garde propre (401 JSON ou redirection) pour
# rester défendues même si une route future oubliait la garde globale.
_PUBLIC_WRITE_ENDPOINTS = {"admin_login"}


@app.before_request
def _require_admin_for_writes():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if request.endpoint is None or request.endpoint in _PUBLIC_WRITE_ENDPOINTS:
        return None
    if session.get("admin_logged_in"):
        return None
    if request.path.startswith("/api/"):
        return jsonify({"error": "Authentification admin requise"}), 401
    flash("Connectez-vous pour effectuer cette action.", "error")
    return redirect(url_for("admin_login"))


# Le controle CSRF passe apres l'authentification : un anonyme recoit 401/302
# avant tout controle de jeton, et un admin sans jeton recoit 403.
app.before_request(_protect_csrf)


_PASSWORD_CHANGE_ALLOWED_ENDPOINTS = {
    "admin_settings",
    "admin_logout",
    "admin_unlock",
    "static",
}


@app.before_request
def _require_password_change():
    """Tant que le mot de passe par defaut est en place, seul Parametres repond."""
    if not session.get("force_password_change"):
        return None
    if request.endpoint in _PASSWORD_CHANGE_ALLOWED_ENDPOINTS:
        return None
    return redirect(url_for("admin_settings"))


# ─── LIMITATION DES TENTATIVES DE CONNEXION ─────────────────────────────────
# Cle : adresse IP du client. Par defaut, l'adresse du pair TCP est utilisee et
# X-Forwarded-For est ignore. Derriere un reverse proxy, renseigner
# TRUSTED_PROXIES avec ses IP/CIDR : l'en-tete n'est alors lu que si le pair est
# un proxy de confiance, et la premiere adresse non fiable en partant de la
# droite devient la cle. Un client direct ne peut donc pas usurper son IP via
# un en-tete forge.
_LOGIN_FAILURES = {}
_LOGIN_BLOCKED_UNTIL = {}
_LOGIN_RATE_LOCK = threading.Lock()


def _parse_ip(value):
    try:
        return ipaddress.ip_address(str(value or "").strip())
    except ValueError:
        return None


def _trusted_proxy_networks():
    networks = app.config.get("TRUSTED_PROXIES", ())
    if isinstance(networks, str):
        networks = _parse_trusted_proxies(networks)
    return tuple(networks)


def _in_trusted_proxies(address, networks):
    return any(address in network for network in networks)


def _client_ip():
    peer = _parse_ip(request.remote_addr)
    peer_key = str(peer) if peer else (request.remote_addr or "unknown")
    networks = _trusted_proxy_networks()
    if not peer or not networks or not _in_trusted_proxies(peer, networks):
        return peer_key
    forwarded = [
        address
        for address in (
            _parse_ip(part)
            for part in request.headers.get("X-Forwarded-For", "").split(",")
        )
        if address is not None
    ]
    for address in reversed(forwarded):
        if not _in_trusted_proxies(address, networks):
            return str(address)
    return str(forwarded[0]) if forwarded else peer_key


def _safe_internal_next(value):
    """N'accepte qu'un chemin interne, jamais une redirection externe."""
    candidate = (value or "").strip()
    if not candidate or "\\" in candidate:
        return None
    if not candidate.startswith("/") or candidate.startswith("//"):
        return None
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc:
        return None
    return candidate


def _login_retry_after(client_ip):
    now = time.time()
    with _LOGIN_RATE_LOCK:
        until = _LOGIN_BLOCKED_UNTIL.get(client_ip, 0.0)
        if until > now:
            return max(1, int(round(until - now)))
        _LOGIN_BLOCKED_UNTIL.pop(client_ip, None)
    return 0


def _record_login_failure(client_ip):
    now = time.time()
    window = int(app.config["LOGIN_WINDOW_SECONDS"])
    max_attempts = int(app.config["LOGIN_MAX_ATTEMPTS"])
    lockout = int(app.config["LOGIN_LOCKOUT_SECONDS"])
    with _LOGIN_RATE_LOCK:
        failures = [
            stamp
            for stamp in _LOGIN_FAILURES.get(client_ip, [])
            if now - stamp < window
        ]
        failures.append(now)
        if len(failures) >= max_attempts:
            _LOGIN_FAILURES.pop(client_ip, None)
            _LOGIN_BLOCKED_UNTIL[client_ip] = now + lockout
            return lockout
        _LOGIN_FAILURES[client_ip] = failures
    return 0


def _clear_login_failures(client_ip):
    with _LOGIN_RATE_LOCK:
        _LOGIN_FAILURES.pop(client_ip, None)
        _LOGIN_BLOCKED_UNTIL.pop(client_ip, None)


def _login_rate_limit_response(retry_after):
    minutes = max(1, (retry_after + 59) // 60)
    suffix = "s" if minutes > 1 else ""
    message = (
        "Trop de tentatives de connexion. "
        f"Réessayez dans {minutes} minute{suffix}."
    )
    return (
        render_template("admin/login.html", error=message),
        429,
        {"Retry-After": str(retry_after)},
    )


# ─── HELPERS DEMANDES ─────────────────────────────────────────────────────────

STATUTS_DEMANDE = ['Demandé', 'Validé', 'En cours', 'Installé', 'Refusé']
STATUT_BADGE = {
    'Demandé': 'warning',
    'Validé': 'info',
    'En cours': 'primary',
    'Installé': 'success',
    'Refusé': 'danger',
}


def _demande_detail(db, demande_id):
    row = db.execute("""
        SELECT d.*, pt.email AS prof_email, pt.nom AS prof_nom,
               l.nom AS logiciel_nom, l.categorie AS logiciel_categorie,
               lv.numero_version
        FROM demandes d
        JOIN prof_tokens pt ON pt.id = d.prof_token_id
        JOIN logiciels l ON l.id = d.logiciel_id
        LEFT JOIN logiciel_versions lv ON lv.id = d.version_id
        WHERE d.id = ?
    """, (demande_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    plugins = db.execute("""
        SELECT lp.nom, lp.optionnel
        FROM demande_plugins dp
        JOIN logiciel_plugins lp ON lp.id = dp.plugin_id
        WHERE dp.demande_id = ?
    """, (demande_id,)).fetchall()
    d['plugins'] = [dict(p) for p in plugins]
    coverage = _coverage_for_logiciels(
        db, [{"id": d["logiciel_id"], "nom": d["logiciel_nom"]}]
    )
    d['masters_coverage'] = coverage.get(d['logiciel_id'], 0)
    return d


def _is_token_identifier(norm):
    """Identifiant court (KB...) qui doit matcher comme jeton exact."""
    return bool(re.fullmatch(r"kb\d+", norm))


def _matching_terms_sql(terms):
    """Clause SQL pour une cle normalisee exacte ou un identifiant jeton."""
    exact = sorted(term for term in terms if term and not _is_token_identifier(term))
    tokens = sorted(term for term in terms if _is_token_identifier(term))
    clauses = []
    params = []
    if exact:
        clauses.append(
            "si.software_name_norm IN ({})".format(
                ",".join("?" for _ in exact)
            )
        )
        params.extend(exact)
    for term in tokens:
        clauses.append("instr(' ' || si.software_name_norm || ' ', ?) > 0")
        params.append(" {} ".format(term))
    return "(" + " OR ".join(clauses) + ")", params


def _coverage_terms(db, logiciels_list):
    """{logiciel_id: cles normalisees du nom et des alias}."""
    if not logiciels_list:
        return {}
    aliases = defaultdict(set)
    for row in db.execute(
        "SELECT logiciel_id, alias_norm FROM logiciel_aliases"
    ).fetchall():
        if row["alias_norm"]:
            aliases[row["logiciel_id"]].add(row["alias_norm"])

    terms_by_id = {}
    for logiciel in logiciels_list:
        norm = _normalize_software_name(logiciel["nom"])
        terms_by_id[logiciel["id"]] = (
            ({norm} if norm else set())
            | aliases.get(logiciel["id"], set())
        )
    return terms_by_id


def _terms_match(terms, present, present_tokens):
    """Vrai si un des termes couvre un nom du dernier scan."""
    return any(
        term in present
        or (_is_token_identifier(term) and term in present_tokens)
        for term in terms
    )


def _software_masters_count(db, logiciel_nom):
    """Nombre de masters inventory ayant ce logiciel dans leur dernier scan.

    Comparaison sur la cle normalisee ou un alias explicite, jamais sur une
    sous-chaine : « Java » ne compte plus « JavaScript ».
    """
    norm = _normalize_software_name(logiciel_nom)
    if not norm:
        return 0
    logiciels = [
        row
        for row in db.execute("SELECT id, nom FROM logiciels").fetchall()
        if _normalize_software_name(row["nom"]) == norm
    ]
    terms = {norm}
    for logiciel_terms in _coverage_terms(db, logiciels).values():
        terms |= logiciel_terms
    where, params = _matching_terms_sql(terms)
    result = db.execute(
        f"""
        SELECT COUNT(DISTINCT si.master_id) AS c
        FROM software_index si
        JOIN latest_snapshots ls ON ls.id = si.snapshot_id
        JOIN masters m ON m.id = si.master_id
        WHERE m.workflow_type = 'inventory' AND {where}
        """,
        tuple(params),
    ).fetchone()
    return result['c'] if result else 0


def _coverage_for_logiciels(db, logiciels_list):
    """Retourne {logiciel_id: masters_count} avec une seule requete de paires."""
    coverage = {l["id"]: 0 for l in logiciels_list}
    terms_by_id = _coverage_terms(db, logiciels_list)
    all_terms = set().union(*terms_by_id.values()) if terms_by_id else set()
    if not all_terms:
        return coverage

    where, params = _matching_terms_sql(all_terms)
    rows = db.execute(
        f"""
        SELECT DISTINCT si.software_name_norm AS norm, si.master_id
        FROM software_index si
        JOIN latest_snapshots ls ON ls.id = si.snapshot_id
        JOIN masters m ON m.id = si.master_id
        WHERE m.workflow_type = 'inventory' AND {where}
        """,
        tuple(params),
    ).fetchall()

    kb_terms = {term for term in all_terms if _is_token_identifier(term)}
    masters_by_term = defaultdict(set)
    for row in rows:
        norm = row["norm"]
        masters_by_term[norm].add(row["master_id"])
        for token in norm.split():
            if token in kb_terms:
                masters_by_term[token].add(row["master_id"])

    for logiciel_id, terms in terms_by_id.items():
        covered = set()
        for term in terms:
            covered |= masters_by_term.get(term, set())
        coverage[logiciel_id] = len(covered)
    return coverage


def _coverage_for_masters(db, masters, logiciels_list):
    """{master_id: nombre de logiciels du catalogue detectes}.

    Seuls les masters inventories comptent : une liste de preparation n'a pas
    de scan et ne doit pas gonfler les compteurs du catalogue.
    """
    counts = {m["id"]: 0 for m in masters}
    terms_by_id = _coverage_terms(db, logiciels_list)
    if not terms_by_id or not counts:
        return counts

    norms_by_master = defaultdict(set)
    for row in db.execute("""
        SELECT si.master_id, si.software_name_norm AS norm
        FROM software_index si
        JOIN latest_snapshots ls ON ls.id = si.snapshot_id
        JOIN masters m ON m.id = si.master_id
        WHERE m.workflow_type = 'inventory'
    """).fetchall():
        norms_by_master[row["master_id"]].add(row["norm"] or "")

    terms_list = list(terms_by_id.values())
    for master in masters:
        if master["workflow_type"] != "inventory":
            continue
        present = norms_by_master.get(master["id"], set())
        present_tokens = set()
        for norm in present:
            present_tokens.update(norm.split())
        counts[master["id"]] = sum(
            1
            for terms in terms_list
            if _terms_match(terms, present, present_tokens)
        )
    return counts


def _invalidate_counts_cache():
    _COUNTS_CACHE["expires_at"] = 0.0
    _COUNTS_CACHE["value"] = None


def _suite_counts(db):
    now = time.time()
    cached = _COUNTS_CACHE.get("value")
    if cached is not None and now < float(_COUNTS_CACHE.get("expires_at") or 0):
        return cached

    masters = db.execute(
        "SELECT COUNT(*) AS c FROM masters WHERE workflow_type = 'inventory'"
    ).fetchone()["c"]
    snapshots = db.execute("SELECT COUNT(*) AS c FROM snapshots").fetchone()["c"]
    value = (int(masters), int(snapshots))
    _COUNTS_CACHE["value"] = value
    _COUNTS_CACHE["expires_at"] = now + COUNTS_CACHE_TTL_SECONDS
    return value


@app.after_request
def add_fabsuite_cors_headers(response):
    """CORS restreint aux endpoints FabSuite uniquement."""
    if request.path.startswith("/api/fabsuite/"):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


@app.before_request
def track_request_start():
    if _perf_logging_enabled():
        g._request_start = time.perf_counter()


@app.after_request
def log_request_duration(response):
    if _perf_logging_enabled() and hasattr(g, "_request_start"):
        elapsed_ms = (time.perf_counter() - g._request_start) * 1000.0
        app.logger.info(
            "perf endpoint=%s method=%s status=%s duration_ms=%.2f",
            request.path,
            request.method,
            response.status_code,
            elapsed_ms,
        )
    return response


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION : PORTAIL DEMANDES LOGICIELS — ADMIN
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    next_url = _safe_internal_next(request.values.get("next"))
    if session.get('admin_logged_in'):
        if next_url and _current_role() == ROLE_ADMIN:
            return redirect(next_url)
        return redirect(
            url_for(
                'admin_dashboard' if _current_role() == ROLE_ADMIN else 'index'
            )
        )
    error = None
    notice = (
        SESSION_IDLE_MESSAGE
        if request.args.get("session") == "expired"
        else None
    )
    sso_url = None
    parametres_sso = {"next": next_url or "/"}
    # « Changer de profil » force la saisie d'un compte après « Changer de
    # profil » dans le sélecteur partagé (prompt=login).
    if request.values.get("changer") == "1":
        parametres_sso["prompt"] = "login"
    try:
        sso_url = url_for("oidc_sso.login", **parametres_sso)
    except Exception:
        sso_url = None
    etat_sso = sso_mode.etat_actuel()
    if sso_url and etat_sso == sso_mode.STATE_SSO:
        auth_mode = "sso"
        local_visible = (
            request.args.get("secours") == "1"
            or request.values.get("secours") == "1"
            or request.method == "POST"
        )
    elif sso_url and etat_sso == sso_mode.STATE_SECOURS:
        auth_mode = "secours"
        local_visible = True
    else:
        auth_mode = "local"
        local_visible = True
    if request.method == "POST":
        if (
            etat_sso == sso_mode.STATE_SSO
            and not sso_mode.connexion_locale_autorisee()
            and sso_url
        ):
            return redirect(sso_url)
        client_ip = _client_ip()
        retry_after = _login_retry_after(client_ip)
        if retry_after:
            return _login_rate_limit_response(retry_after)
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        db = get_db()
        user = db.execute("SELECT * FROM admin_users WHERE username = ?", (username,)).fetchone()
        suite_username = _suite_admin_username(db)
        # Un compte desactive est refuse comme un mauvais mot de passe :
        # l'ecran de connexion ne revele pas l'existence du compte.
        if (
            user
            and user["is_active"]
            and check_password_hash(user["password_hash"], password)
            and user["role"] == ROLE_ADMIN
        ):
            _clear_login_failures(client_ip)
            # Ancien format de hachage : réenregistré au format courant, sans
            # changer le mot de passe du compte.
            _reenregistrer_hash_ancien(db, user, password)
            # Seul le rôle exact `admin` ouvre une session : un rôle vide ou
            # inconnu est refusé comme un mauvais mot de passe.
            role = ROLE_ADMIN
            session['admin_logged_in'] = True
            session.permanent = True
            session['admin_username'] = username
            session['admin_user_id'] = user['id']
            session['admin_role'] = role
            session['auth_epoch'] = _auth_epoch(db)
            # Meme politique que les quatre autres applications : la connexion
            # vaut identification, la zone des reglages s'ouvre pour 30 min.
            session['last_activity'] = time.time()
            session['admin_unlocked_at'] = time.time()
            # Le compte administrateur historique ouvre aussi les quatre
            # autres applications : c'est le compte admin commun de la suite.
            # Un autre administrateur FabInventory reste local.
            if username == suite_username:
                mark_shared_session(
                    "fabinventory", session['auth_epoch'], username=username
                )
            # Premiere connexion avec le mot de passe par defaut : on impose le
            # passage par Parametres avant tout autre ecran (modele PretGo).
            if (
                role == ROLE_ADMIN
                and username == suite_username
                and _admin_password_is_default(db)
            ):
                session['force_password_change'] = True
                return redirect(url_for('admin_settings'))
            if next_url and role == ROLE_ADMIN:
                return redirect(next_url)
            return redirect(
                url_for('admin_dashboard' if role == ROLE_ADMIN else 'index')
            )
        retry_after = _record_login_failure(client_ip)
        if retry_after:
            return _login_rate_limit_response(retry_after)
        error = "Identifiants incorrects."
    db = get_db()
    # Tout compte administrateur actif peut ouvrir le secours local (compte
    # partagé ou compte historique renommé) : ne jamais afficher « aucun
    # compte » alors qu'un compte admin permet de se connecter.
    local_configured = bool(
        db.execute(
            "SELECT id FROM admin_users "
            "WHERE is_active = 1 AND role = 'admin' LIMIT 1"
        ).fetchone()
    )
    return render_template(
        "admin/login.html",
        error=error,
        notice=notice,
        next_url=next_url or "",
        auth_mode=auth_mode,
        local_visible=local_visible,
        local_configured=local_configured,
        sso_url=sso_url,
        secours_url=url_for("admin_login", next=next_url or "", secours=1),
    )


@app.route("/admin/logout")
def admin_logout():
    accept = request.headers.get("Accept") or ""
    wants_json = (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or ("application/json" in accept and "text/html" not in accept)
    )
    if wants_json:
        # Page laissee ouverte apres « Quitter le poste » : la session admin
        # est fermee, mais le jeton CSRF reste valable pour que les ecritures
        # protegees redemandent la connexion au lieu d'un formulaire expire.
        token = session.get("_csrf_token")
        from fabsuite_core.auth import _sso_logout_url

        sso_logout_url = _sso_logout_url()
        session.clear()
        if token:
            session["_csrf_token"] = token
        target = _safe_internal_next(request.args.get("next")) or "/"
        payload = {
            "ok": True,
            "message": "Le poste est verrouillé. La session est fermée.",
            "login_url": url_for('admin_login', next=target),
            "sso_url": None,
            "sso_logout_url": sso_logout_url,
        }
        return delete_shared_session_cookie(jsonify(payload))
    session.clear()
    # Le marqueur demande au navigateur de vider les brouillons de saisie :
    # sur un poste partage, le suivant ne doit rien retrouver.
    # Une seule déconnexion ferme les cinq applications de la suite.
    return delete_shared_session_cookie(
        redirect(url_for('admin_login', deconnexion=1))
    )


@app.route("/admin/")
@admin_required
def admin_dashboard():
    db = get_db()
    # ── Demandes ──
    statuts = db.execute(
        "SELECT statut, COUNT(*) AS total FROM demandes GROUP BY statut"
    ).fetchall()
    statuts_dict = {r['statut']: r['total'] for r in statuts}
    total_demandes = sum(statuts_dict.values())

    top_logiciels = db.execute("""
        SELECT l.nom, COUNT(d.id) AS nb
        FROM demandes d
        JOIN logiciels l ON l.id = d.logiciel_id
        GROUP BY d.logiciel_id
        ORDER BY nb DESC
        LIMIT 8
    """).fetchall()

    recentes = [dict(r) for r in db.execute("""
        SELECT d.id, d.statut, d.date_demande, pt.nom AS prof_nom,
               pt.email AS prof_email, l.nom AS logiciel_nom
        FROM demandes d
        JOIN prof_tokens pt ON pt.id = d.prof_token_id
        JOIN logiciels l ON l.id = d.logiciel_id
        ORDER BY d.date_demande DESC
        LIMIT 8
    """).fetchall()]
    _ajouter_noms_annuaire_demandes(recentes)

    nb_logiciels = db.execute("SELECT COUNT(*) AS c FROM logiciels WHERE actif = 1").fetchone()['c']

    # ── Inventaire ──
    nb_masters = db.execute(
        "SELECT COUNT(*) AS c FROM masters WHERE workflow_type = 'inventory'"
    ).fetchone()['c']
    nb_snapshots = db.execute("SELECT COUNT(*) AS c FROM snapshots").fetchone()['c']

    # Logiciels du catalogue déjà détectés sur au moins un master
    logiciels_actifs = db.execute("SELECT id, nom FROM logiciels WHERE actif=1").fetchall()
    coverage = _coverage_for_logiciels(db, logiciels_actifs)
    nb_couverts = sum(
        1 for l in logiciels_actifs if coverage.get(l['id'], 0) > 0
    )

    # Masters sans scan récent (>30 jours). On compare des dates ISO, jamais
    # le texte `jj/mm/aaaa` : le tri lexicographique donnait des faux positifs.
    cutoff_iso = _stale_cutoff_iso()
    masters_obsoletes = db.execute("""
        SELECT COUNT(*) AS c
        FROM masters m
        LEFT JOIN latest_snapshots ls ON ls.master_id = m.id
        WHERE m.workflow_type = 'inventory'
          AND (ls.id IS NULL OR ls.scan_key < ?)
    """, (cutoff_iso,)).fetchone()['c']

    return render_template("admin/dashboard.html",
        statuts_dict=statuts_dict,
        total_demandes=total_demandes,
        top_logiciels=top_logiciels,
        recentes=recentes,
        nb_logiciels=nb_logiciels,
        nb_masters=nb_masters,
        nb_snapshots=nb_snapshots,
        nb_couverts=nb_couverts,
        nb_catalogue=len(logiciels_actifs),
        masters_obsoletes=masters_obsoletes,
        admin_user=_get_admin_user(),
        STATUT_BADGE=STATUT_BADGE,
    )


@app.route("/admin/masters")
@admin_required
def admin_masters():
    db = get_db()
    nb_catalogue = db.execute("SELECT COUNT(*) AS c FROM logiciels WHERE actif=1").fetchone()['c']

    masters = db.execute("""
        SELECT m.id, m.pc_name, m.label, m.notes, m.workflow_type,
               ls.scan_date, ls.total_software, ls.os_info, ls.id AS snapshot_id,
               ls.scan_key
        FROM masters m
        LEFT JOIN latest_snapshots ls ON ls.master_id = m.id
        ORDER BY m.workflow_type, m.pc_name
    """).fetchall()

    logiciels_actifs = db.execute("SELECT id, nom FROM logiciels WHERE actif=1").fetchall()
    counts = _coverage_for_masters(db, masters, logiciels_actifs)

    cutoff_iso = _stale_cutoff_iso()
    result = []
    for m in masters:
        master = dict(m)
        master['nb_couverts'] = counts[m['id']]
        master['nb_catalogue'] = nb_catalogue
        master['is_stale'] = (not m['scan_key']) or m['scan_key'] < cutoff_iso
        result.append(master)

    return render_template("admin/masters.html",
        masters=result,
        nb_catalogue=nb_catalogue,
        admin_user=_get_admin_user(),
    )


def _ajouter_noms_annuaire_demandes(demandes):
    """Ajoute le nom courant de l'Annuaire sans toucher au nom figé."""
    if not demandes:
        return demandes
    emails = {
        str(d.get("prof_email") or "").strip()
        for d in demandes
        if isinstance(d, dict) and str(d.get("prof_email") or "").strip()
    }
    if not emails:
        for d in demandes:
            if isinstance(d, dict):
                d["prof_nom_annuaire"] = ""
        return demandes
    try:
        noms = noms_courants_par_email(emails)
    except Exception:
        noms = {}
    for d in demandes:
        if not isinstance(d, dict):
            continue
        email = str(d.get("prof_email") or "").strip().casefold()
        d["prof_nom_annuaire"] = noms.get(email, "")
    return demandes


@app.route("/admin/demandes")
@admin_required
def admin_demandes():
    db = get_db()
    filtre_statut = request.args.get("statut") or ""
    filtre_logiciel = (request.args.get("logiciel") or "").strip()

    query = """
        SELECT d.id, d.statut, d.date_demande, d.date_installation, d.precisions,
               pt.nom AS prof_nom, pt.email AS prof_email,
               l.nom AS logiciel_nom, l.id AS logiciel_id,
               lv.numero_version
        FROM demandes d
        JOIN prof_tokens pt ON pt.id = d.prof_token_id
        JOIN logiciels l ON l.id = d.logiciel_id
        LEFT JOIN logiciel_versions lv ON lv.id = d.version_id
    """
    conditions, params = [], []
    if filtre_statut in STATUTS_DEMANDE:
        conditions.append("d.statut = ?")
        params.append(filtre_statut)
    if filtre_logiciel:
        conditions.append("l.nom LIKE ?")
        params.append(f"%{filtre_logiciel}%")
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY d.date_demande DESC"

    demandes = [dict(r) for r in db.execute(query, params).fetchall()]
    _ajouter_noms_annuaire_demandes(demandes)
    logiciels = db.execute("SELECT id, nom FROM logiciels WHERE actif=1 ORDER BY nom").fetchall()

    return render_template("admin/demandes.html",
        demandes=demandes,
        logiciels=logiciels,
        STATUTS_DEMANDE=STATUTS_DEMANDE,
        STATUT_BADGE=STATUT_BADGE,
        filtre_statut=filtre_statut,
        filtre_logiciel=filtre_logiciel,
        admin_user=_get_admin_user(),
    )


@app.route("/api/admin/demandes/<int:demande_id>", methods=["PATCH"])
@admin_required
def api_admin_update_demande(demande_id):
    data = request.get_json(silent=True) or {}
    nouveau_statut = data.get("statut") or ""
    # Ne pas ecraser les notes quand le client ne les envoie pas.
    notes = data.get("notes_internes")

    if nouveau_statut and nouveau_statut not in STATUTS_DEMANDE:
        return jsonify({"error": "Statut invalide"}), 400
    if notes is not None and not isinstance(notes, str):
        return jsonify({"error": "Notes invalides"}), 400

    db = get_db()
    demande = db.execute("SELECT id FROM demandes WHERE id = ?", (demande_id,)).fetchone()
    if not demande:
        return jsonify({"error": "Demande introuvable"}), 404

    updates, params = [], []
    if nouveau_statut:
        updates.append("statut = ?")
        params.append(nouveau_statut)
        if nouveau_statut == "Installé":
            updates.append("date_installation = CURRENT_TIMESTAMP")
    if notes is not None:
        updates.append("notes_internes = ?")
        params.append(notes)

    if updates:
        params.append(demande_id)
        db.execute(f"UPDATE demandes SET {', '.join(updates)} WHERE id = ?", params)
        db.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/demandes/<int:demande_id>/details")
@admin_required
def api_admin_demande_details(demande_id):
    db = get_db()
    d = _demande_detail(db, demande_id)
    if not d:
        return jsonify({"error": "Introuvable"}), 404
    return jsonify(d)


@app.route("/admin/logiciels")
@admin_required
def admin_logiciels():
    db = get_db()
    logiciels = db.execute("SELECT * FROM logiciels ORDER BY nom").fetchall()
    nb_masters_total = db.execute(
        "SELECT COUNT(*) AS c FROM masters WHERE workflow_type='inventory'"
    ).fetchone()['c']
    aliases_by_logiciel = defaultdict(list)
    for row in db.execute(
        "SELECT * FROM logiciel_aliases ORDER BY alias_nom"
    ).fetchall():
        aliases_by_logiciel[row["logiciel_id"]].append(dict(row))

    # Versions, plugins et demandes lus en trois requêtes groupées : le coût
    # ne dépend plus du nombre de logiciels du catalogue.
    versions_by_logiciel = defaultdict(list)
    for row in db.execute(
        "SELECT * FROM logiciel_versions ORDER BY logiciel_id, id DESC"
    ).fetchall():
        versions_by_logiciel[row["logiciel_id"]].append(dict(row))
    plugins_by_logiciel = defaultdict(list)
    for row in db.execute(
        "SELECT * FROM logiciel_plugins ORDER BY logiciel_id, nom"
    ).fetchall():
        plugins_by_logiciel[row["logiciel_id"]].append(dict(row))
    demandes_by_logiciel = {
        row["logiciel_id"]: row["c"]
        for row in db.execute(
            "SELECT logiciel_id, COUNT(*) AS c FROM demandes GROUP BY logiciel_id"
        ).fetchall()
    }

    result = []
    for log in logiciels:
        l = dict(log)
        l['versions'] = versions_by_logiciel.get(l['id'], [])
        l['plugins'] = plugins_by_logiciel.get(l['id'], [])
        l['nb_demandes'] = demandes_by_logiciel.get(l['id'], 0)
        l['nb_masters_total'] = nb_masters_total
        l['aliases'] = aliases_by_logiciel.get(l['id'], [])
        result.append(l)

    coverage = _coverage_for_logiciels(db, result)
    for l in result:
        l['nb_masters'] = coverage.get(l['id'], 0)

    categories = sorted(set(r['categorie'] for r in result if r['categorie']))
    return render_template("admin/logiciels.html",
        logiciels=result,
        categories=categories,
        inventory_categories=CATALOG_INVENTORY_CATEGORIES,
        nb_masters_total=nb_masters_total,
        admin_user=_get_admin_user(),
    )


def _alias_en_conflit(db, logiciel_id, alias_key):
    """Nom du logiciel qui utilise deja cette cle (nom ou alias), sinon ''."""
    for row in db.execute("SELECT id, nom FROM logiciels").fetchall():
        if logiciel_id is not None and int(row["id"]) == int(logiciel_id):
            continue
        if _software_comparison_key(row["nom"]) == alias_key:
            return str(row["nom"])
    for row in db.execute(
        "SELECT a.logiciel_id AS logiciel_id, a.alias_nom AS alias_nom, "
        "a.alias_norm AS alias_norm, l.nom AS logiciel_nom "
        "FROM logiciel_aliases a JOIN logiciels l ON l.id = a.logiciel_id"
    ).fetchall():
        if logiciel_id is not None and int(row["logiciel_id"]) == int(logiciel_id):
            continue
        cle = _software_comparison_key(row["alias_norm"] or row["alias_nom"])
        if cle == alias_key:
            return str(row["logiciel_nom"])
    return ""


def _logiciel_nom_deja_utilise(db, nom, exclure_id=None):
    """Vrai si un logiciel (nom ou alias) utilise deja cette cle."""
    cle = _software_comparison_key(nom)
    cle_brute = str(nom or "").strip().casefold()
    for row in db.execute("SELECT id, nom FROM logiciels").fetchall():
        if exclure_id is not None and int(row["id"]) == int(exclure_id):
            continue
        autre = str(row["nom"] or "")
        if autre.strip().casefold() == cle_brute or _software_comparison_key(autre) == cle:
            return True
    return bool(_alias_en_conflit(db, exclure_id, cle))


@app.route("/admin/logiciels/add", methods=["POST"])
@admin_required
def admin_logiciels_add():
    nom = (request.form.get("nom") or "").strip()
    categorie = (request.form.get("categorie") or "").strip()
    categorie_inventaire = (
        request.form.get("categorie_inventaire") or ""
    ).strip().lower()
    if categorie_inventaire not in CATALOG_INVENTORY_CATEGORIES:
        categorie_inventaire = ""
    description = (request.form.get("description") or "").strip()
    dans_pack_base = 1 if request.form.get("dans_pack_base") else 0
    if not nom:
        flash("Le nom est obligatoire.", "error")
        return redirect(url_for('admin_logiciels'))
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    if _logiciel_nom_deja_utilise(db, nom):
        flash("Ce nom de logiciel existe déjà.", "error")
        return redirect(url_for('admin_logiciels'))
    try:
        db.execute(
            "INSERT INTO logiciels "
            "(nom, categorie, categorie_inventaire, description, dans_pack_base) "
            "VALUES (?,?,?,?,?)",
            (nom, categorie, categorie_inventaire, description, dans_pack_base)
        )
        db.commit()
        flash(f"Logiciel « {nom} » ajouté.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Ce nom de logiciel existe déjà.", "error")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/edit", methods=["POST"])
@admin_required
def admin_logiciels_edit(logiciel_id):
    nom = (request.form.get("nom") or "").strip()
    categorie = (request.form.get("categorie") or "").strip()
    categorie_inventaire = (
        request.form.get("categorie_inventaire") or ""
    ).strip().lower()
    if categorie_inventaire not in CATALOG_INVENTORY_CATEGORIES:
        categorie_inventaire = ""
    description = (request.form.get("description") or "").strip()
    dans_pack_base = 1 if request.form.get("dans_pack_base") else 0
    actif = 1 if request.form.get("actif") else 0
    if not nom:
        return jsonify({"error": "Nom obligatoire"}), 400
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    log = db.execute(
        "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
    ).fetchone()
    if not log:
        flash("Logiciel introuvable.", "error")
        return redirect(url_for('admin_logiciels'))
    if _logiciel_nom_deja_utilise(db, nom, exclure_id=logiciel_id):
        flash("Ce nom de logiciel existe déjà.", "error")
        return redirect(url_for('admin_logiciels'))
    try:
        db.execute(
            "UPDATE logiciels SET nom=?, categorie=?, categorie_inventaire=?, "
            "description=?, dans_pack_base=?, actif=? WHERE id=?",
            (nom, categorie, categorie_inventaire, description, dans_pack_base,
             actif, logiciel_id)
        )
        db.commit()
        flash(f"Logiciel « {nom} » mis à jour.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Ce nom de logiciel existe déjà.", "error")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/delete", methods=["POST"])
@admin_required
def admin_logiciels_delete(logiciel_id):
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    log = db.execute("SELECT nom FROM logiciels WHERE id=?", (logiciel_id,)).fetchone()
    if not log:
        flash("Logiciel introuvable.", "error")
        return redirect(url_for('admin_logiciels'))
    db.execute("DELETE FROM logiciels WHERE id=?", (logiciel_id,))
    db.commit()
    flash(f"Logiciel « {log['nom']} » supprimé.", "success")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/versions/add", methods=["POST"])
@admin_required
def admin_logiciels_version_add(logiciel_id):
    numero = (request.form.get("numero_version") or "").strip()
    type_licence = (request.form.get("type_licence") or "").strip()
    gratuit_education = 1 if request.form.get("gratuit_education") else 0
    url_download = (request.form.get("url_download") or "").strip()
    commentaires = (request.form.get("commentaires") or "").strip()
    if not numero:
        flash("Le numéro de version est obligatoire.", "error")
        return redirect(url_for('admin_logiciels'))
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    logiciel = db.execute(
        "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
    ).fetchone()
    if not logiciel:
        flash("Logiciel introuvable.", "error")
        return redirect(url_for('admin_logiciels'))
    existe = db.execute(
        "SELECT id FROM logiciel_versions WHERE logiciel_id=? "
        "AND lower(numero_version)=lower(?)",
        (logiciel_id, numero),
    ).fetchone()
    if existe:
        flash("Cette version existe déjà pour ce logiciel.", "error")
        return redirect(url_for('admin_logiciels'))
    try:
        db.execute(
            "INSERT INTO logiciel_versions (logiciel_id, numero_version, type_licence, gratuit_education, url_download, commentaires) VALUES (?,?,?,?,?,?)",
            (logiciel_id, numero, type_licence, gratuit_education, url_download, commentaires)
        )
        db.commit()
        flash(f"Version {numero} ajoutée.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Impossible d'ajouter cette version.", "error")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/versions/<int:version_id>/delete", methods=["POST"])
@admin_required
def admin_logiciels_version_delete(logiciel_id, version_id):
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    version = db.execute(
        "SELECT id FROM logiciel_versions WHERE id=? AND logiciel_id=?",
        (version_id, logiciel_id),
    ).fetchone()
    if not version:
        logiciel = db.execute(
            "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
        ).fetchone()
        flash(
            "Version introuvable." if logiciel else "Logiciel introuvable.",
            "error",
        )
        return redirect(url_for('admin_logiciels'))
    db.execute("DELETE FROM logiciel_versions WHERE id=? AND logiciel_id=?", (version_id, logiciel_id))
    db.commit()
    flash("Version supprimée.", "success")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/plugins/add", methods=["POST"])
@admin_required
def admin_logiciels_plugin_add(logiciel_id):
    nom = (request.form.get("nom") or "").strip()
    optionnel = 1 if request.form.get("optionnel") else 0
    if not nom:
        flash("Le nom du plugin est obligatoire.", "error")
        return redirect(url_for('admin_logiciels'))
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    logiciel = db.execute(
        "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
    ).fetchone()
    if not logiciel:
        flash("Logiciel introuvable.", "error")
        return redirect(url_for('admin_logiciels'))
    existe = db.execute(
        "SELECT id FROM logiciel_plugins WHERE logiciel_id=? "
        "AND lower(nom)=lower(?)",
        (logiciel_id, nom),
    ).fetchone()
    if existe:
        flash("Ce plugin existe déjà pour ce logiciel.", "error")
        return redirect(url_for('admin_logiciels'))
    try:
        db.execute(
            "INSERT INTO logiciel_plugins (logiciel_id, nom, optionnel) VALUES (?,?,?)",
            (logiciel_id, nom, optionnel)
        )
        db.commit()
        flash(f"Plugin « {nom} » ajouté.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Impossible d'ajouter ce plugin.", "error")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/plugins/<int:plugin_id>/delete", methods=["POST"])
@admin_required
def admin_logiciels_plugin_delete(logiciel_id, plugin_id):
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    plugin = db.execute(
        "SELECT id FROM logiciel_plugins WHERE id=? AND logiciel_id=?",
        (plugin_id, logiciel_id),
    ).fetchone()
    if not plugin:
        logiciel = db.execute(
            "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
        ).fetchone()
        flash(
            "Plugin introuvable." if logiciel else "Logiciel introuvable.",
            "error",
        )
        return redirect(url_for('admin_logiciels'))
    db.execute("DELETE FROM logiciel_plugins WHERE id=? AND logiciel_id=?", (plugin_id, logiciel_id))
    db.commit()
    flash("Plugin supprimé.", "success")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/logiciels/<int:logiciel_id>/aliases/add", methods=["POST"])
@admin_required
def admin_logiciels_alias_add(logiciel_id):
    alias_nom = (request.form.get("alias_nom") or "").strip()
    db = get_db()
    logiciel = db.execute(
        "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
    ).fetchone()
    if not logiciel:
        flash("Logiciel introuvable.", "error")
        return redirect(url_for('admin_logiciels'))
    alias_norm = _normalize_software_name(alias_nom)
    if not alias_norm:
        flash("L'alias est vide ou invalide.", "error")
        return redirect(url_for('admin_logiciels'))
    conflit = _alias_en_conflit(
        db, logiciel_id, _software_comparison_key(alias_nom)
    )
    if conflit:
        flash(
            f"Cet alias est déjà utilisé par le logiciel « {conflit} ».",
            "error",
        )
        return redirect(url_for('admin_logiciels'))
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    try:
        db.execute(
            "INSERT INTO logiciel_aliases (logiciel_id, alias_nom, alias_norm) "
            "VALUES (?,?,?)",
            (logiciel_id, alias_nom, alias_norm),
        )
        db.commit()
        flash(f"Alias « {alias_nom} » ajouté.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Cet alias existe déjà pour ce logiciel.", "error")
    return redirect(url_for('admin_logiciels'))


@app.route(
    "/admin/logiciels/<int:logiciel_id>/aliases/<int:alias_id>/delete",
    methods=["POST"],
)
@admin_required
def admin_logiciels_alias_delete(logiciel_id, alias_id):
    db = get_db()
    if not _consommer_jeton_soumission(db):
        flash("Ce formulaire a déjà été envoyé.", "error")
        return redirect(url_for('admin_logiciels'))
    alias = db.execute(
        "SELECT id FROM logiciel_aliases WHERE id=? AND logiciel_id=?",
        (alias_id, logiciel_id),
    ).fetchone()
    if not alias:
        logiciel = db.execute(
            "SELECT id FROM logiciels WHERE id=?", (logiciel_id,)
        ).fetchone()
        flash(
            "Alias introuvable." if logiciel else "Logiciel introuvable.",
            "error",
        )
        return redirect(url_for('admin_logiciels'))
    db.execute(
        "DELETE FROM logiciel_aliases WHERE id=? AND logiciel_id=?",
        (alias_id, logiciel_id),
    )
    db.commit()
    flash("Alias supprimé.", "success")
    return redirect(url_for('admin_logiciels'))


@app.route("/admin/wiki")
@admin_required
def admin_wiki():
    db = get_db()
    logiciels = db.execute("SELECT id, nom FROM logiciels WHERE actif=1 ORDER BY nom").fetchall()
    logiciel_id = request.args.get("logiciel_id", type=int)
    guide = None
    logiciel_sel = None
    if logiciel_id:
        logiciel_sel = db.execute("SELECT * FROM logiciels WHERE id=?", (logiciel_id,)).fetchone()
        guide = db.execute("SELECT * FROM logiciel_guides WHERE logiciel_id=?", (logiciel_id,)).fetchone()
    return render_template("admin/wiki.html",
        logiciels=logiciels,
        logiciel_id=logiciel_id,
        logiciel_sel=logiciel_sel,
        guide=guide,
        admin_user=_get_admin_user(),
    )


@app.route("/admin/wiki/<int:logiciel_id>/save", methods=["POST"])
@admin_required
def admin_wiki_save(logiciel_id):
    guide_markdown = request.form.get("guide_markdown") or ""
    comptes_info = request.form.get("comptes_info") or ""
    troubleshooting_json = request.form.get("troubleshooting_json") or "[]"
    db = get_db()
    existing = db.execute("SELECT id FROM logiciel_guides WHERE logiciel_id=?", (logiciel_id,)).fetchone()
    if existing:
        db.execute(
            "UPDATE logiciel_guides SET guide_markdown=?, comptes_info=?, troubleshooting_json=?, updated_at=CURRENT_TIMESTAMP WHERE logiciel_id=?",
            (guide_markdown, comptes_info, troubleshooting_json, logiciel_id)
        )
    else:
        db.execute(
            "INSERT INTO logiciel_guides (logiciel_id, guide_markdown, comptes_info, troubleshooting_json) VALUES (?,?,?,?)",
            (logiciel_id, guide_markdown, comptes_info, troubleshooting_json)
        )
    db.commit()
    flash("Guide sauvegardé.", "success")
    return redirect(url_for('admin_wiki', logiciel_id=logiciel_id))


@app.route("/admin/export-pdf")
@admin_required
def admin_export_pdf():
    """Export imprimable des demandes d'installation (pas un export général)."""
    db = get_db()
    filtre_statut = request.args.get("statut") or "Validé"
    query = """
        SELECT d.id, d.statut, d.date_demande, d.precisions, d.notes_internes,
               pt.nom AS prof_nom, pt.email AS prof_email,
               l.nom AS logiciel_nom, l.categorie AS logiciel_categorie,
               lv.numero_version
        FROM demandes d
        JOIN prof_tokens pt ON pt.id = d.prof_token_id
        JOIN logiciels l ON l.id = d.logiciel_id
        LEFT JOIN logiciel_versions lv ON lv.id = d.version_id
    """
    params = []
    if filtre_statut in STATUTS_DEMANDE:
        query += " WHERE d.statut = ?"
        params.append(filtre_statut)
    query += " ORDER BY l.nom, pt.nom"
    demandes = [dict(r) for r in db.execute(query, params).fetchall()]
    _ajouter_noms_annuaire_demandes(demandes)
    return render_template("admin/export_pdf.html",
        demandes=demandes,
        filtre_statut=filtre_statut,
        STATUTS_DEMANDE=STATUTS_DEMANDE,
        admin_user=_get_admin_user(),
        now=lambda: datetime.now().strftime("%d/%m/%Y à %H:%M"),
    )


@app.route("/admin/unlock", methods=["GET", "POST"])
def admin_unlock():
    """Ancien lien de deverrouillage : ouvre directement les reglages.

    Une seule connexion administrateur suffit. Les favoris et les anciens
    liens qui passent encore par /admin/unlock ne redemandent plus rien.
    """
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login", next=url_for("admin_settings")))
    if _current_role() != ROLE_ADMIN:
        abort(403)
    return redirect(url_for("admin_settings"))


def _is_hash_werkzeug(valeur):
    """Vrai pour un hash que ``check_password_hash`` sait vérifier."""
    return isinstance(valeur, str) and valeur.startswith(
        ("scrypt:", "pbkdf2:", "argon2:")
    )


def _empreinte_reprise(password):
    """Empreinte vérifiable du mot de passe retapé, jamais le mot de passe.

    La session de reprise ne garde que ce hachage (werkzeug) : il sert
    seulement à vérifier que la personne retape le même mot de passe pendant
    les quinze minutes de la reprise.
    """
    return generate_password_hash(password or "")


def _reprise_correspond(retry, password):
    """Vrai si le mot de passe retapé correspond à l'empreinte de reprise."""
    empreinte = str((retry or {}).get("hash") or "")
    if not _is_hash_werkzeug(empreinte):
        return False
    try:
        return bool(check_password_hash(empreinte, password or ""))
    except (ValueError, TypeError):
        return False


def _reenregistrer_hash_ancien(db, user, password):
    """Réenregistre un hash d'ancienne méthode au format courant.

    Les valeurs déjà enregistrées continuent de fonctionner : la vérification
    vient de réussir et le compte garde le même mot de passe. Une écriture
    impossible ne bloque jamais la connexion.
    """
    empreinte = str(user["password_hash"] or "")
    if empreinte.startswith("scrypt:"):
        return
    try:
        db.execute(
            "UPDATE admin_users SET password_hash=? WHERE id=?",
            (generate_password_hash(password), user["id"]),
        )
        db.commit()
    except sqlite3.Error:
        db.rollback()


def _suite_echanges(result, password):
    """Liste lisible des applications en échec et garde la reprise possible."""
    echecs = [
        {
            "label": suite_password.app_label(echec.get("app")),
            "cause": echec.get("cause") or "cause inconnue",
        }
        for echec in (result or {}).get("failed") or []
    ]
    session["fabsuite_retry"] = {
        "apps": [echec.get("app") for echec in (result or {}).get("failed") or []],
        "hash": _empreinte_reprise(password),
        "at": time.time(),
    }
    return echecs


@app.route("/admin/settings", methods=["GET", "POST"])
@admin_required
def admin_settings():
    db = get_db()
    error = None
    suite_failed = []
    if request.method == "POST":
        old_password = request.form.get("old_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm = request.form.get("confirm_password") or ""
        suite_retry = request.form.get("suite_retry") == "1"
        suite_username = _suite_admin_username(db)
        user_id = session.get('admin_user_id')
        if user_id is None and session.get("fabsuite_shared_admin"):
            # Session venue du cookie commun : aucun identifiant local. Le
            # changement obligatoire porte sur le compte de secours commun.
            seeded = db.execute(
                "SELECT id FROM admin_users WHERE username=?",
                (suite_username,),
            ).fetchone()
            user_id = seeded["id"] if seeded else None
        user = db.execute("SELECT * FROM admin_users WHERE id=?", (user_id,)).fetchone()
        retry = session.get("fabsuite_retry") or {}
        if not user or not check_password_hash(user['password_hash'], old_password):
            error = "Mot de passe actuel incorrect."
        elif new_password != confirm:
            error = "Les mots de passe ne correspondent pas."
        elif user["username"] == suite_username and not sso_enabled():
            # Compte admin de la suite, hors SSO : une seule écriture pour les cinq.
            if suite_retry:
                age = time.time() - float(retry.get("at") or 0)
                if not retry.get("apps") or age > 900:
                    error = (
                        "La reprise a expiré. Recommence le changement de mot "
                        "de passe depuis le début."
                    )
                    session.pop("fabsuite_retry", None)
                elif not _reprise_correspond(retry, new_password):
                    if _is_hash_werkzeug(retry.get("hash")):
                        error = "Tape exactement le mot de passe que tu viens de choisir."
                    else:
                        # Reprise ouverte avant la mise à jour (ancien SHA-256) :
                        # elle ne peut plus être vérifiée, la personne recommence.
                        error = (
                            "La reprise a expiré. Recommence le changement de "
                            "mot de passe depuis le début."
                        )
                        session.pop("fabsuite_retry", None)
                else:
                    result = suite_password.change_admin_password(
                        apps=retry.get("apps"),
                        password=new_password,
                        username=suite_username,
                    )
                    if result.get("ok"):
                        session["auth_epoch"] = _auth_epoch(db)
                        session.pop("force_password_change", None)
                        session.pop("must_change_password", None)
                        session["admin_unlocked_at"] = time.time()
                        session.pop("fabsuite_retry", None)
                        note_shared_session_version(
                            "fabinventory", session["auth_epoch"]
                        )
                        flash(
                            "✅ Mot de passe enregistré. Les sessions ouvertes "
                            "sur les cinq applications sont fermées.",
                            "success",
                        )
                        return redirect(url_for('admin_dashboard'))
                    error = result.get("error")
                    suite_failed = _suite_echanges(result, new_password)
            else:
                problem = password_policy_error(new_password, old_password)
                if problem:
                    error = problem
                else:
                    result = suite_password.change_admin_password(
                        password=new_password, username=suite_username
                    )
                    if result.get("ok"):
                        session["auth_epoch"] = _auth_epoch(db)
                        session.pop("force_password_change", None)
                        session.pop("must_change_password", None)
                        session["admin_unlocked_at"] = time.time()
                        session.pop("fabsuite_retry", None)
                        note_shared_session_version(
                            "fabinventory", session["auth_epoch"]
                        )
                        _audit(
                            db,
                            "settings",
                            "utilisateur",
                            user_id,
                            session.get("admin_username") or "",
                            "Mot de passe partagé écrit sur les cinq applications",
                        )
                        db.commit()
                        flash(
                            "✅ Mot de passe enregistré. Les sessions ouvertes "
                            "sur les cinq applications sont fermées.",
                            "success",
                        )
                        return redirect(url_for('admin_dashboard'))
                    error = result.get("error")
                    suite_failed = _suite_echanges(result, new_password)
        else:
            problem = password_policy_error(new_password, old_password)
            if problem:
                error = problem
            else:
                db.execute(
                    "UPDATE admin_users SET password_hash=? WHERE id=?",
                    (generate_password_hash(new_password), user_id)
                )
                if user["username"] == suite_username:
                    # Mode SSO : le compte admin reste un secours local.
                    _effacer_marqueur_suite(db)
                new_epoch = _bump_auth_epoch(db)
                _audit(
                    db,
                    "settings",
                    "utilisateur",
                    user_id,
                    session.get("admin_username") or "",
                    "Mot de passe modifié",
                )
                db.commit()
                session['auth_epoch'] = new_epoch
                session['admin_user_id'] = user_id
                # La ressaisie du mot de passe ouvre aussi la zone des reglages.
                session["admin_unlocked_at"] = time.time()
                session.pop("force_password_change", None)
                session.pop("must_change_password", None)
                note_shared_session_version("fabinventory", new_epoch)
                flash("Mot de passe modifié.", "success")
                return redirect(url_for('admin_dashboard'))
    return render_template(
        "admin/settings.html",
        error=error,
        admin_user=_get_admin_user(),
        must_change_password=bool(session.get("force_password_change")),
        suite_failed=suite_failed,
        suite_note=not sso_enabled(),
        sso_active=sso_enabled(),
    )


# ─── MOT DE PASSE DE LA SUITE (ÉCRAN DÉDIÉ) ───────────────────────────────
# Même écran que les quatre autres applications : un changement, cinq
# applications, avec la reprise des seules applications en échec.


def _admin_du_changement(db):
    """Compte admin de la session, ou compte de secours du cookie commun."""
    suite_username = _suite_admin_username(db)
    user_id = session.get("admin_user_id")
    if user_id is None and (
        session.get("fabsuite_shared_admin")
        or session.get("oidc_sub")
        or session.get("admin_username") == suite_username
    ):
        seeded = db.execute(
            "SELECT id FROM admin_users WHERE username=?",
            (suite_username,),
        ).fetchone()
        user_id = seeded["id"] if seeded else None
    if user_id is None:
        return None, None
    return (
        db.execute("SELECT * FROM admin_users WHERE id=?", (user_id,)).fetchone(),
        user_id,
    )


def _session_apres_mot_de_passe(db, user_id=None):
    """Même mise à jour de session que `/admin/settings` après succès."""
    db.commit()
    session["auth_epoch"] = _auth_epoch(db)
    if user_id is not None:
        session["admin_user_id"] = user_id
    session.pop("force_password_change", None)
    session.pop("must_change_password", None)
    session["admin_unlocked_at"] = time.time()
    session.pop("fabsuite_retry", None)
    note_shared_session_version("fabinventory", session["auth_epoch"])


def _ecrire_mot_de_passe_local(db, user_id, username, new_password, resume):
    """Écriture locale (mode SSO ou compte non partagé), avec audit."""
    db.execute(
        "UPDATE admin_users SET password_hash=? WHERE id=?",
        (generate_password_hash(new_password), user_id),
    )
    if username == _suite_admin_username(db):
        _effacer_marqueur_suite(db)
    _audit(
        db,
        "settings",
        "utilisateur",
        user_id,
        session.get("admin_username") or "",
        resume,
    )
    db.commit()


def _rendre_mot_de_passe(
    *, error=None, suite_failed=None, suite_ok=False, forced=False, next_url=None
):
    return render_template(
        "admin/password.html",
        error=error,
        suite_failed=suite_failed or [],
        suite_ok=suite_ok,
        forced=forced,
        next_url=next_url or url_for("admin_dashboard"),
        sso_active=sso_enabled(),
        suite_note=not sso_enabled(),
        admin_user=_get_admin_user(),
        min_length=MIN_PASSWORD_LENGTH,
    )


@app.route("/admin/password", methods=["GET", "POST"])
def admin_password():
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login", next=url_for("admin_password")))
    if _current_role() != ROLE_ADMIN:
        abort(403)
    db = get_db()
    next_url = request.values.get("next") or url_for("admin_dashboard")
    if not str(next_url).startswith("/") or str(next_url).startswith("//"):
        next_url = url_for("admin_dashboard")
    error = None
    suite_failed = []
    suite_ok = False
    forced = bool(session.get("force_password_change"))

    if request.method == "POST":
        current = request.form.get("current_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm = request.form.get("confirm_password") or ""
        user, user_id = _admin_du_changement(db)
        if not user or not check_password_hash(user["password_hash"], current):
            error = "Le mot de passe actuel est incorrect."
        elif new_password != confirm:
            error = "Les deux mots de passe ne correspondent pas."
        else:
            problem = password_policy_error(new_password, current)
            if problem:
                error = problem
            elif sso_enabled():
                # Mode SSO : le compte local reste un secours, application par
                # application. Aucun compte de la suite n'est touché.
                _ecrire_mot_de_passe_local(
                    db,
                    user_id,
                    user["username"],
                    new_password,
                    "Mot de passe modifié (compte de secours local)",
                )
                _session_apres_mot_de_passe(db, user_id)
                suite_ok = True
            else:
                result = suite_password.change_admin_password(
                    password=new_password,
                    username=_suite_admin_username(db),
                )
                if result.get("ok"):
                    _audit(
                        db,
                        "settings",
                        "utilisateur",
                        user_id,
                        session.get("admin_username") or "",
                        "Mot de passe partagé écrit sur les cinq applications",
                    )
                    _session_apres_mot_de_passe(db, user_id)
                    suite_ok = True
                else:
                    error = result.get("error")
                    suite_failed = _suite_echanges(result, new_password)

    return _rendre_mot_de_passe(
        error=error,
        suite_failed=suite_failed,
        suite_ok=suite_ok,
        forced=forced,
        next_url=next_url,
    )


@app.route("/admin/password/retry", methods=["POST"])
def admin_password_retry():
    """Réessaie seulement les applications restées en échec.

    Le mot de passe n'est pas gardé côté serveur : la session garde son
    empreinte SHA-256 et la liste des applications, comme sur les quatre
    autres applications. La personne retape le même mot de passe.
    """
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login", next=url_for("admin_password")))
    if _current_role() != ROLE_ADMIN:
        abort(403)
    db = get_db()
    next_url = request.form.get("next") or url_for("admin_dashboard")
    if not str(next_url).startswith("/") or str(next_url).startswith("//"):
        next_url = url_for("admin_dashboard")
    retry = session.get("fabsuite_retry") or {}
    new_password = request.form.get("new_password") or ""
    confirm = request.form.get("confirm_password") or ""
    error = None
    suite_failed = []
    suite_ok = False
    age = time.time() - float(retry.get("at") or 0)
    _user, user_id = _admin_du_changement(db)
    if not retry.get("apps") or age > 900:
        error = (
            "La reprise a expiré. Recommence le changement de mot de passe "
            "depuis le début."
        )
        session.pop("fabsuite_retry", None)
    elif new_password != confirm:
        error = "Les deux mots de passe ne correspondent pas."
    elif not _reprise_correspond(retry, new_password):
        if _is_hash_werkzeug(retry.get("hash")):
            error = "Tape exactement le mot de passe que tu viens de choisir."
        else:
            # Reprise ouverte avant la mise à jour (ancien SHA-256) : elle ne
            # peut plus être vérifiée, la personne recommence.
            error = (
                "La reprise a expiré. Recommence le changement de mot de "
                "passe depuis le début."
            )
            session.pop("fabsuite_retry", None)
    else:
        result = suite_password.change_admin_password(
            apps=retry.get("apps"),
            password=new_password,
            username=_suite_admin_username(db),
        )
        if result.get("ok"):
            if user_id is not None:
                _audit(
                    db,
                    "settings",
                    "utilisateur",
                    user_id,
                    session.get("admin_username") or "",
                    "Mot de passe partagé écrit sur les applications en échec",
                )
            _session_apres_mot_de_passe(db, user_id)
            suite_ok = True
        else:
            error = result.get("error")
            suite_failed = _suite_echanges(result, new_password)

    return _rendre_mot_de_passe(
        error=error,
        suite_failed=suite_failed,
        suite_ok=suite_ok,
        forced=bool(session.get("force_password_change")),
        next_url=next_url,
    )


# ─── COMPTES : CRÉATION, MOT DE PASSE, DÉSACTIVATION (ADMIN) ─────────────
# Une seule page de comptes, réservée aux administrateurs. Elle crée et gère
# des comptes administrateurs, mais jamais le compte connecté : un
# administrateur ne peut pas se retirer lui-même l'accès.

def _managed_account(db, user_id):
    """Compte cible : jamais le compte partagé ni le compte connecté.

    Le compte local de FabInventory est le compte admin partagé de la suite
    (`suite_admin_username`) : il ne se réinitialise ni ne se désactive depuis
    cette page, y compris depuis une session Keycloak. La session SSO ne porte
    pas toujours l'identifiant numérique du compte : le nom de connexion sert
    alors de repli.
    """
    account = db.execute(
        "SELECT id, username, is_active FROM admin_users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not account:
        return None
    if account["username"] == _suite_admin_username(db):
        return None
    connected = session.get("admin_user_id")
    if connected is not None and str(connected) == str(account["id"]):
        return None
    connected_name = (session.get("admin_username") or "").strip()
    if connected_name and connected_name == account["username"]:
        return None
    return account


@app.route("/admin/comptes")
@admin_required
def admin_accounts():
    db = get_db()
    accounts = db.execute(
        "SELECT id, username, role, is_active FROM admin_users "
        "ORDER BY username COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "admin/accounts.html",
        accounts=accounts,
        current_user_id=session.get("admin_user_id"),
        suite_username=_suite_admin_username(db),
        min_password=MIN_PASSWORD_LENGTH,
    )


@app.route("/admin/comptes/add", methods=["POST"])
@admin_required
def admin_accounts_add():
    """Refuse la création d'un compte local : un seul compte partagé existe."""
    flash(
        "Un seul compte local est autorisé : le compte admin partagé de la "
        "suite. Keycloak sert de connexion pour les autres personnes.",
        "error",
    )
    return redirect(url_for("admin_accounts"))


@app.route("/admin/comptes/<int:user_id>/password", methods=["POST"])
@admin_required
def admin_accounts_password(user_id):
    db = get_db()
    account = _managed_account(db, user_id)
    if not account:
        flash("Compte introuvable ou protégé.", "error")
        return redirect(url_for("admin_accounts"))
    password = request.form.get("password") or ""
    confirm = request.form.get("confirm_password") or ""
    if len(password) < MIN_PASSWORD_LENGTH:
        flash(
            f"Le mot de passe doit faire au moins {MIN_PASSWORD_LENGTH} caractères.",
            "error",
        )
    elif password != confirm:
        flash("Les mots de passe ne correspondent pas.", "error")
    else:
        db.execute(
            "UPDATE admin_users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(password), user_id),
        )
        if account["username"] == _suite_admin_username(db):
            _effacer_marqueur_suite(db)
        _audit(
            db,
            "account_password",
            "utilisateur",
            user_id,
            account["username"],
            "Mot de passe réinitialisé",
        )
        db.commit()
        flash(f"Mot de passe de « {account['username']} » réinitialisé.", "success")
    return redirect(url_for("admin_accounts"))


@app.route("/admin/comptes/<int:user_id>/toggle", methods=["POST"])
@admin_required
def admin_accounts_toggle(user_id):
    db = get_db()
    account = _managed_account(db, user_id)
    if not account:
        flash("Compte introuvable ou protégé.", "error")
        return redirect(url_for("admin_accounts"))
    active = 0 if account["is_active"] else 1
    db.execute("UPDATE admin_users SET is_active = ? WHERE id = ?", (active, user_id))
    if not active and account["username"] == _suite_admin_username(db):
        _effacer_marqueur_suite(db)
    _audit(
        db,
        "account_toggle",
        "utilisateur",
        user_id,
        account["username"],
        "Compte activé" if active else "Compte désactivé",
    )
    db.commit()
    flash(
        f"Compte « {account['username']} » {'activé' if active else 'désactivé'}.",
        "success",
    )
    return redirect(url_for("admin_accounts"))


# ─── JOURNAL D'AUDIT : CONSULTATION, EXPORT, RETENTION ───────────────────────

@app.route("/admin/journal", methods=["GET", "POST"])
@admin_required
def admin_audit_log():
    db = get_db()
    if request.method == "POST":
        raw = (request.form.get("retention_days") or "").strip()
        if not raw.isdigit() or int(raw) > AUDIT_RETENTION_MAX_DAYS:
            flash(
                f"Rétention invalide : 0 (illimité) à {AUDIT_RETENTION_MAX_DAYS} jours.",
                "error",
            )
        else:
            days = int(raw)
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('audit_retention_days', ?)",
                (str(days),),
            )
            summary = "Rétention illimitée" if days == 0 else f"Rétention : {days} jour(s)"
            _audit(db, "settings", "journal", None, "Journal d'audit", summary)
            db.commit()
            flash("Rétention du journal mise à jour.", "success")
        return redirect(url_for("admin_audit_log"))

    clause, params, filters = _audit_filter_args(request.args)
    total = db.execute(
        "SELECT COUNT(*) AS c FROM audit_log" + clause, params
    ).fetchone()["c"]
    pages = max(1, (total + AUDIT_PAGE_SIZE - 1) // AUDIT_PAGE_SIZE)
    page = min(max(request.args.get("page", type=int) or 1, 1), pages)
    rows = db.execute(
        "SELECT * FROM audit_log"
        + clause
        + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (*params, AUDIT_PAGE_SIZE, (page - 1) * AUDIT_PAGE_SIZE),
    ).fetchall()
    entries = []
    for row in rows:
        entry = dict(row)
        entry["action_label"] = AUDIT_ACTION_LABELS.get(row["action"], row["action"])
        entries.append(entry)
    users = [
        row["username"]
        for row in db.execute(
            "SELECT DISTINCT username FROM audit_log ORDER BY username"
        ).fetchall()
    ]
    export_query = urlencode({key: value for key, value in filters.items() if value})
    return render_template(
        "admin/audit.html",
        entries=entries,
        total=total,
        page=page,
        pages=pages,
        users=users,
        actions=AUDIT_ACTION_LABELS,
        filters=filters,
        retention=_audit_retention_days(db),
        retention_max=AUDIT_RETENTION_MAX_DAYS,
        export_query=export_query,
        admin_user=_get_admin_user(),
    )


@app.route("/admin/journal/export.csv")
@admin_required
def admin_audit_export():
    db = get_db()
    clause, params, _ = _audit_filter_args(request.args)
    rows = db.execute(
        "SELECT * FROM audit_log" + clause + " ORDER BY created_at ASC, id ASC",
        params,
    ).fetchall()
    data = [
        [
            row["created_at"],
            row["username"],
            AUDIT_ACTION_LABELS.get(row["action"], row["action"]),
            row["target_type"],
            row["target_label"],
            row["summary"],
            row["ip"],
        ]
        for row in rows
    ]
    return _csv_response(
        data,
        [
            "horodatage",
            "utilisateur",
            "action",
            "type_cible",
            "cible",
            "resume",
            "adresse_ip",
        ],
        "FabInventory-Journal-Audit.csv",
    )


@app.route("/favicon.ico")
@app.route("/apple-touch-icon.png")
@app.route("/apple-touch-icon-precomposed.png")
def favicon_ico():
    """Icone d'identite FabInventory, publique pour les navigateurs et FabHome."""
    return send_from_directory(
        app.static_folder,
        "img/icon-inventory.png",
        mimetype="image/png",
        max_age=300,
    )


@app.route("/api/fabsuite/manifest")
def fabsuite_manifest():
    # Manifeste public pour la decouverte FabHome (nom, version, icone) :
    # sa lecture anonyme ne doit exposer aucun compteur d'inventaire.
    payload = {
        "app": "fabinventory",
        "name": "FabInventory",
        "version": APP_VERSION,
        "suite_version": "1.0.0",
        "status": "running",
        "description": "Gestionnaire d'inventaire de masters informatique",
        "icon": "bi-pc-display",
        "color": "#0ea5e9",
        "capabilities": ["inventory", "stats"],
        "notifications_endpoint": "/api/fabsuite/notifications",
        "widgets": [
            {
                "id": "masters-count",
                "label": "Masters",
                "type": "counter",
                "endpoint": "/api/fabsuite/widget/masters-count",
                "refresh_interval": 120,
            },
            {
                "id": "snapshots-count",
                "label": "Snapshots",
                "type": "counter",
                "endpoint": "/api/fabsuite/widget/snapshots-count",
                "refresh_interval": 120,
            },
            {
                "id": "inventory-overview",
                "label": "Résumé inventaire",
                "type": "text",
                "endpoint": "/api/fabsuite/widget/inventory-overview",
                "refresh_interval": 180,
            },
        ],
    }
    if session.get("admin_logged_in") and _current_role() == ROLE_ADMIN:
        masters, snapshots = _suite_counts(get_db())
        payload["meta"] = {"masters": masters, "snapshots": snapshots}
    return jsonify(payload)


@app.route("/api/fabsuite/health")
def fabsuite_health():
    db = get_db()
    masters, snapshots = _suite_counts(db)
    return jsonify({
        "status": "ok",
        "app": "fabinventory",
        "timestamp": datetime.now().isoformat(),
        "stats": {
            "masters": masters,
            "snapshots": snapshots,
        },
    })


@app.route("/api/fabsuite/widget/masters-count")
def fabsuite_widget_masters_count():
    db = get_db()
    masters, _ = _suite_counts(db)
    return jsonify({
        "type": "counter",
        "value": masters,
        "label": "Masters inventoriés",
        "unit": "masters",
    })


@app.route("/api/fabsuite/widget/snapshots-count")
def fabsuite_widget_snapshots_count():
    db = get_db()
    _, snapshots = _suite_counts(db)
    return jsonify({
        "type": "counter",
        "value": snapshots,
        "label": "Snapshots enregistrés",
        "unit": "snapshots",
    })


@app.route("/api/fabsuite/widget/inventory-overview")
def fabsuite_widget_inventory_overview():
    db = get_db()
    masters, snapshots = _suite_counts(db)
    return jsonify({
        "type": "text",
        "title": "FabInventory",
        "content": f"{masters} master(s) et {snapshots} snapshot(s) gérés.",
    })


@app.route("/api/fabsuite/notifications")
def fabsuite_notifications():
    return jsonify({"notifications": []})


@app.route("/api/fabsuite/<path:subpath>", methods=["OPTIONS"])
def fabsuite_options(subpath):
    return ("", 204)


@app.route("/healthz")
def healthz():
    db = get_db()
    db.execute("SELECT 1").fetchone()
    return jsonify({"status": "ok"})


@app.route("/api/category-stats")
def api_category_stats():
    """Return category distribution statistics for dashboard"""
    db = get_db()
    # Ne compter que le dernier scan de chaque master : sinon chaque nouvel
    # import double artificiellement les categories du dashboard.
    stats = db.execute("""
        SELECT 
            si.software_category,
            COUNT(*) as count
        FROM software_index si
        JOIN latest_snapshots ls ON ls.id = si.snapshot_id
        GROUP BY si.software_category
        ORDER BY count DESC
    """).fetchall()
    
    result = {}
    total = 0
    for row in stats:
        cat = row["software_category"] or "main"
        count = row["count"]
        result[cat] = count
        total += count
    
    return jsonify({
        "categories": result,
        "total": total,
        "percentage": {cat: round(100 * count / total, 1) for cat, count in result.items()} if total > 0 else {}
    })

@app.route("/api/software")
def api_software_list():
    """List software with optional category and master filters"""
    category = request.args.get("category", "").strip().lower()
    master_id = request.args.get("master_id")
    try:
        limit = int(request.args.get("limit", "") or 100)
        offset = int(request.args.get("offset", "") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "limit et offset doivent etre des entiers"}), 400

    # Validate category if provided
    if category and category not in SOFTWARE_CATEGORIES:
        return jsonify({"error": "Invalid category"}), 400
    if limit is None or not (1 <= limit <= 500):
        return jsonify({"error": "limit doit etre entre 1 et 500"}), 400
    if offset is None or offset < 0:
        return jsonify({"error": "offset doit etre positif ou nul"}), 400

    db = get_db()

    # Build query
    sql = "SELECT software_name, software_version, software_editor, software_source, software_category, master_id FROM software_index WHERE 1=1"
    params = []

    if category:
        sql += " AND software_category = ?"
        params.append(category)

    if master_id:
        sql += " AND master_id = ?"
        params.append(master_id)

    sql += " ORDER BY software_name ASC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    rows = db.execute(sql, params).fetchall()

    # Count total (without limit/offset)
    count_sql = "SELECT COUNT(*) as cnt FROM software_index WHERE 1=1"
    count_params = []
    if category:
        count_sql += " AND software_category = ?"
        count_params.append(category)
    if master_id:
        count_sql += " AND master_id = ?"
        count_params.append(master_id)

    total = db.execute(count_sql, count_params).fetchone()["cnt"]

    return jsonify({
        "software": [{
            "name": row["software_name"],
            "version": row["software_version"],
            "editor": row["software_editor"],
            "source": row["software_source"],
            "category": row["software_category"],
            "master_id": row["master_id"]
        } for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "returned": len(rows)
    })


@app.route("/admin/reindex-software", methods=["POST"])
@admin_required
def admin_reindex_software():
    """Rebuild software index to recompute categories for existing snapshots."""
    db = get_db()
    _rebuild_software_index(db)
    db.commit()
    flash("Index logiciels reconstruit: categories recalculees", "success")
    return redirect(url_for("index"))


# ─── SAUVEGARDE : PAGE, TELECHARGEMENT, RESTAURATION (ADMIN) ─────────────────

@app.route("/admin/backup")
@admin_required
def admin_backup():
    db = get_db()
    return render_template(
        "admin/backup.html",
        backup=_backup_status(db),
        counts=_backup_counts(db),
        db_size=os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0,
        upload_count=len(_upload_files()),
        stale_hours=BACKUP_STALE_HOURS,
        max_upload_mo=BACKUP_MAX_UPLOAD_BYTES // (1024 * 1024),
        max_import_mo=app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024),
    )


@app.route("/admin/backup/download")
@admin_required
def admin_backup_download():
    db = get_db()
    try:
        content, manifest = _build_backup_archive(db)
    except (OSError, sqlite3.Error) as exc:
        flash(f"Sauvegarde impossible : {exc}", "error")
        return redirect(url_for("admin_backup"))

    filename = f"FabInventory-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    _app_meta_set(db, BACKUP_META_LAST_AT, manifest["created_at"])
    _app_meta_set(db, BACKUP_META_LAST_NAME, filename)
    _app_meta_set(db, BACKUP_META_LAST_SIZE, str(len(content)))
    _audit(
        db,
        "backup_download",
        "sauvegarde",
        None,
        filename,
        f"{len(content)} octets, {manifest['counts']['masters']} master(s)",
    )
    db.commit()
    return app.response_class(
        content,
        mimetype="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/admin/backup/restore", methods=["POST"])
@admin_required
def admin_backup_restore():
    # Flask 3.1 permet de relever la limite pour cette seule requete. Le corps
    # n'est pas encore lu ici : les imports de scans restent limites a 32 Mo.
    request.max_content_length = BACKUP_MAX_UPLOAD_BYTES
    if request.form.get("confirm_restore") != "1":
        flash("Cochez la case de confirmation avant de restaurer.", "error")
        return redirect(url_for("admin_backup"))

    upload = request.files.get("archive")
    if not upload or not upload.filename:
        flash("Selectionnez une archive de sauvegarde.", "error")
        return redirect(url_for("admin_backup"))

    try:
        manifest, restored_db_path, staging = _read_backup_archive(upload)
    except (OSError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin_backup"))

    db = get_db()
    db.commit()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safety_db = os.path.join(
        os.path.dirname(DB_PATH), f"fabinventory-before-restore-{stamp}.db"
    )

    try:
        _sqlite_copy_to_path(DB_PATH, safety_db)
        source = sqlite3.connect(restored_db_path)
        try:
            source.backup(db)
        finally:
            source.close()
        db.commit()
    except (OSError, sqlite3.Error) as exc:
        db.rollback()
        shutil.rmtree(staging, ignore_errors=True)
        try:
            os.remove(restored_db_path)
        except OSError:
            pass
        flash(
            f"Restauration interrompue : {exc}. "
            f"Verifiez la copie de securite {safety_db}.",
            "error",
        )
        return redirect(url_for("admin_backup"))

    try:
        os.remove(restored_db_path)
    except OSError:
        pass

    safety_upload = ""
    upload_warning = ""
    safety_upload_path = f"{UPLOAD_FOLDER}.before-restore-{stamp}"
    try:
        safety_upload = _swap_uploads(staging, safety_upload_path)
    except OSError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        upload_warning = (
            "Base restauree, mais les uploads n'ont pas pu etre remplaces : "
            f"{exc}. Copie prealable : {safety_db}."
        )
        if os.path.isdir(safety_upload_path):
            safety_upload = safety_upload_path
            upload_warning += f" Anciens uploads : {safety_upload_path}."

    try:
        init_db()
        _invalidate_counts_cache()
        _audit(
            db,
            "backup_restore",
            "sauvegarde",
            None,
            upload.filename,
            "Schema "
            f"{manifest.get('schema_version')} restaure ; copie prealable "
            f"{os.path.basename(safety_db)}",
        )
        db.commit()
    except sqlite3.Error as exc:
        message = (
            f"Base restauree, mais finalisation incomplete : {exc}. "
            f"Copie prealable : {safety_db}."
        )
        if safety_upload:
            message += f" Anciens uploads : {safety_upload}."
        flash(message, "error")
        return redirect(url_for("admin_backup"))

    if upload_warning:
        flash(upload_warning, "warning")
        return redirect(url_for("admin_backup"))

    message = "Sauvegarde restauree : base et uploads remplaces."
    message += f" Copie de la base avant restauration : {safety_db}."
    if safety_upload:
        message += f" Anciens uploads : {safety_upload}."
    flash(message, "success")
    return redirect(url_for("admin_backup"))


# ===== PARSER =====
def parse_inventory_html(html_content):
    """Extract inventory data from HTML file with embedded JSON."""
    match = re.search(
        r'<script\s+id=["\']inventoryData["\']\s+type=["\']application/json["\']>\s*(\{.*?\})\s*</script>',
        html_content, re.DOTALL
    )
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
        return data
    except json.JSONDecodeError:
        return None


def _strip_html_cell(value):
    return html.unescape(re.sub(r"<[^>]+>", "", value)).strip()


def _extract_table_rows(section_html):
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", section_html, re.S | re.I):
        cells = [
            _strip_html_cell(cell)
            for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
        ]
        if cells:
            rows.append(cells)
    return rows


def _clean_value(value):
    return str(value or "").strip()


def _json_number(value, default=0.0):
    try:
        return float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return default


def _normalize_json_disks(items):
    """Normalise les disques du JSON schema 3 (ou renvoie None si absent)."""
    if not isinstance(items, list):
        return None
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        label = _clean_value(item.get("label") or item.get("name"))
        size = _json_number(item.get("size_go", item.get("size")))
        free = _json_number(item.get("free_go", item.get("free")))
        if not label and not size and not free:
            continue
        result.append({"label": label or "?", "size_go": round(size, 1), "free_go": round(free, 1)})
    return result


def _normalize_json_network(items):
    """Normalise le reseau du JSON schema 3 (ou renvoie None si absent)."""
    if not isinstance(items, list):
        return None
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _clean_value(item.get("name") or item.get("interface"))
        ip = _clean_value(item.get("ip"))
        mac = _clean_value(item.get("mac"))
        if not name and not ip and not mac:
            continue
        entry = {"name": name or "?", "ip": ip, "mac": mac}
        for extra in ("dhcp", "gateway", "dns"):
            value = _clean_value(item.get(extra))
            if value:
                entry[extra] = value
        result.append(entry)
    return result


def _load_json_list(raw_value):
    """Charge une liste JSON stockee, sans laisser une ancienne valeur casser la page."""
    try:
        value = json.loads(raw_value or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    return value if isinstance(value, list) else []


def _scan_metadata(data):
    """Metadonnees de provenance d'un rapport, tolerantes aux anciens formats."""
    if not isinstance(data, dict):
        return {"warnings": [], "script_version": "", "schema": 0, "generated_at": ""}
    warnings = data.get("warnings")
    if not isinstance(warnings, list):
        warnings = []
    warnings = [str(item).strip() for item in warnings if str(item or "").strip()]
    try:
        schema = int(data.get("schema") or 0)
    except (TypeError, ValueError):
        schema = 0
    return {
        "warnings": warnings,
        "script_version": str(data.get("script_version") or "").strip(),
        "schema": schema,
        "generated_at": str(data.get("generated_at") or "").strip(),
    }


def _script_version_key(value):
    """Transforme "3.1" ou "v3.1.0" en tuple comparable, ou () si inconnue."""
    parts = re.findall(r"\d+", str(value or ""))
    if not parts:
        return ()
    numbers = [int(part) for part in parts[:3]]
    return tuple(numbers + [0] * (3 - len(numbers)))


def _is_old_script_version(value):
    """Vrai si la version est absente ou anterieure a CURRENT_SCRIPT_VERSION."""
    found = _script_version_key(value)
    return not found or found < _script_version_key(CURRENT_SCRIPT_VERSION)


def _normalize_json_services(items):
    """Normalise les services du JSON schema 3."""
    if not isinstance(items, list):
        return []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _clean_value(item.get("n") or item.get("name") or item.get("DisplayName"))
        short_name = _clean_value(item.get("sc") or item.get("short_name") or item.get("Name"))
        if not name and not short_name:
            continue
        result.append({
            "n": name or short_name,
            "sc": short_name,
            "status": _clean_value(item.get("status") or item.get("State")),
            "start": _clean_value(item.get("start") or item.get("StartMode")),
        })
    return result


def extract_services(data):
    """Services automatiques du JSON enrichi (liste vide pour les anciens fichiers)."""
    if not isinstance(data, dict):
        return []
    return _normalize_json_services(data.get("services"))


def extract_disks_network(html_content, data=None):
    """Lit les disques/reseau du JSON enrichi, sinon des tableaux HTML historiques."""
    json_disks = _normalize_json_disks(data.get("disks")) if isinstance(data, dict) else None
    json_network = _normalize_json_network(data.get("network")) if isinstance(data, dict) else None

    def section(title_pattern):
        match = re.search(
            rf"<h2[^>]*>\s*{title_pattern}\s*</h2>(.*?)(?=<h2[^>]*>|</body>|$)",
            html_content,
            re.S | re.I,
        )
        return match.group(1) if match else ""

    disks = json_disks
    if disks is None:
        disks = []
        for cells in _extract_table_rows(section(r"Disques?")):
            if len(cells) < 3 or cells[0].lower() in ("lettre", "lecteur"):
                continue
            try:
                size = float(cells[1].replace("Go", "").replace(",", ".").strip())
                free = float(cells[2].replace("Go", "").replace(",", ".").strip())
            except ValueError:
                continue
            disks.append({"label": cells[0], "size_go": size, "free_go": free})

    network = json_network
    if network is None:
        network = []
        for cells in _extract_table_rows(section(r"R[eé]seau")):
            if len(cells) < 3 or cells[0].lower() == "carte":
                continue
            network.append({"name": cells[0], "ip": cells[1], "mac": cells[2]})

    return disks, network


def extract_system_info(html_content, data=None):
    """Lit le systeme du JSON enrichi, puis complete avec le HTML historique."""
    info = {
        "os": "",
        "windows_version": "",
        "cpu": "",
        "ram": 0,
        "fabricant": "",
        "num_serie": "",
        "domaine": "",
    }

    patterns = {
        "os": [r'<span class="label">OS</span>\s*<span>(.*?)</span>', r'"OS":\s*"(.*?)"'],
        "windows_version": [r'<span class="label">Version Windows</span>\s*<span>(.*?)</span>'],
        "cpu": [r'<span class="label">CPU</span>\s*<span>(.*?)</span>', r'"CPU":\s*"(.*?)"'],
        "ram": [r'<span class="label">RAM</span>\s*<span>([\d.,]+)', r'"RAM":\s*"([\d.,]+)'],
        "fabricant": [r'<span class="label">Fabricant</span>\s*<span>(.*?)</span>'],
        "num_serie": [r'<span class="label">N.*?serie</span>\s*<span>(.*?)</span>'],
        "domaine": [r'<span class="label">Domaine</span>\s*<span>(.*?)</span>'],
    }
    for key, pats in patterns.items():
        for pat in pats:
            m = re.search(pat, html_content, re.IGNORECASE)
            if m:
                val = m.group(1).strip()
                if key == "ram":
                    try: info[key] = float(val.replace(",", "."))
                    except: pass
                else:
                    info[key] = val
                break

    system = data.get("system") if isinstance(data, dict) else None
    if isinstance(system, dict):
        aliases = {
            "os": ("os",),
            "windows_version": ("windows_version", "windowsVersion", "release"),
            "cpu": ("cpu", "cpu_name"),
            "fabricant": ("fabricant", "manufacturer"),
            "num_serie": ("num_serie", "serial"),
            "domaine": ("domaine", "domain"),
        }
        for target, sources in aliases.items():
            for source in sources:
                value = _clean_value(system.get(source))
                if value:
                    info[target] = value
                    break
        if "ram" in system:
            try:
                info["ram"] = round(float(str(system.get("ram")).replace(",", ".")), 1)
            except (TypeError, ValueError):
                pass
    return info


def _compose_os_info(sys_info):
    base = str((sys_info or {}).get("os", "") or "").strip()
    win_version = str((sys_info or {}).get("windows_version", "") or "").strip()
    if win_version and win_version.lower() not in base.lower():
        if base:
            return f"{base} ({win_version})"
        return win_version
    return base


def _parse_preview_limit(raw_value, default_value=10):
    try:
        value = int(str(raw_value or "").strip())
    except (TypeError, ValueError):
        value = default_value
    return max(5, min(value, 200))


def _normalize_software_map(software_list):
    result = {}
    for item in software_list or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("n", "")).strip()
        if not name:
            continue
        key = name.lower()
        result[key] = {
            "n": name,
            "v": str(item.get("v", "") or "").strip(),
        }
    return result


def _software_meta_map(software_list):
    """Conserve les champs utiles pour preparer une eventuelle reinstallaion."""
    result = {}
    for item in software_list or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("n", "") or "").strip()
        if not name:
            continue
        result[name.lower()] = {
            "n": name,
            "v": str(item.get("v", "") or "").strip(),
            "e": str(item.get("e", "") or "").strip(),
            "src": str(item.get("src", "") or "").strip(),
        }
    return result


def _build_software_diff(old_software, new_software, preview_limit=10):
    old_map = _normalize_software_map(old_software)
    new_map = _normalize_software_map(new_software)

    old_keys = set(old_map.keys())
    new_keys = set(new_map.keys())

    added_keys = sorted(new_keys - old_keys)
    removed_keys = sorted(old_keys - new_keys)
    old_meta = _software_meta_map(old_software)

    removed_items = []
    for key in removed_keys:
        item = old_meta.get(key, {})
        removed_items.append({
            "key": key,
            "name": item.get("n", key),
            "version": item.get("v", ""),
            "editor": item.get("e", ""),
            "source": item.get("src", ""),
        })

    version_changed = []
    for key in sorted(old_keys & new_keys):
        old_v = old_map[key].get("v", "")
        new_v = new_map[key].get("v", "")
        if old_v != new_v:
            version_changed.append({
                "name": new_map[key].get("n", key),
                "old_version": old_v,
                "new_version": new_v,
            })

    return {
        "old_total": len(old_map),
        "new_total": len(new_map),
        "added_count": len(added_keys),
        "removed_count": len(removed_keys),
        "changed_count": len(version_changed),
        "preview_limit": preview_limit,
        "removed_items": removed_items,
        "added_examples": [new_map[k].get("n", k) for k in added_keys[:preview_limit]],
        "removed_examples": [item["name"] for item in removed_items[:preview_limit]],
        "changed_examples": version_changed[:preview_limit],
    }


def _build_system_diff(latest_snapshot, new_sys_info):
    fields = [
        ("os_info", "OS"),
        ("cpu_info", "CPU"),
        ("ram_go", "RAM"),
        ("fabricant", "Fabricant"),
        ("num_serie", "Numero serie"),
        ("domaine", "Domaine"),
    ]

    mapping = {
        "os_info": "os",
        "cpu_info": "cpu",
        "ram_go": "ram",
        "fabricant": "fabricant",
        "num_serie": "num_serie",
        "domaine": "domaine",
    }

    changes = []
    if not latest_snapshot:
        return changes

    for db_key, label in fields:
        old_val = latest_snapshot[db_key]
        new_val = new_sys_info.get(mapping[db_key], "")
        if db_key == "ram_go":
            old_num = float(old_val or 0)
            new_num = float(new_val or 0)
            if abs(old_num - new_num) > 0.001:
                changes.append({"label": label, "old": old_num, "new": new_num})
        else:
            old_txt = str(old_val or "").strip()
            new_txt = str(new_val or "").strip()
            if old_txt != new_txt:
                changes.append({"label": label, "old": old_txt or "-", "new": new_txt or "-"})

    return changes


DISK_ALERT_FREE_GO = 10.0
DISK_ALERT_FREE_PCT = 15.0


def _row_value(row, key, default=""):
    if row is None or key not in row.keys():
        return default
    value = row[key]
    return default if value is None else value


def _disk_metrics(disk):
    disk = disk if isinstance(disk, dict) else {}
    size = _json_number(disk.get("size_go", disk.get("size")))
    free = _json_number(disk.get("free_go", disk.get("free")))
    percent = round((free / size) * 100, 1) if size > 0 else None
    return {"size": round(size, 1), "free": round(free, 1), "percent": percent}


def _disk_is_low(metrics):
    if not metrics or metrics.get("free") is None:
        return False
    return metrics["free"] < DISK_ALERT_FREE_GO or (
        metrics.get("percent") is not None and metrics["percent"] < DISK_ALERT_FREE_PCT
    )


def _index_items(items, *fields):
    """Indexe des objets heterogenes sans perdre les doublons de nom."""
    result = {}
    for index, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        key = ""
        for field in fields:
            key = str(item.get(field) or "").strip().lower()
            if key:
                break
        key = key or f"#{index}"
        if key in result:
            key = f"{key}#{index}"
        result[key] = item
    return result


def _change_status(old, new):
    if old is None:
        return "Ajouté"
    if new is None:
        return "Retiré"
    return "Modifié"


def _software_changes(old_software, new_software):
    old_map = _normalize_software_map(old_software)
    new_map = _normalize_software_map(new_software)
    added = [new_map[key] for key in sorted(set(new_map) - set(old_map))]
    removed = [old_map[key] for key in sorted(set(old_map) - set(new_map))]
    changed = []
    for key in sorted(set(old_map) & set(new_map)):
        old_v = old_map[key].get("v", "")
        new_v = new_map[key].get("v", "")
        if old_v != new_v:
            changed.append({"n": new_map[key].get("n", key), "old": old_v, "new": new_v})
    return {"added": added, "removed": removed, "changed": changed}


def _system_changes(old_snapshot, new_snapshot):
    fields = [
        ("OS", "os_info"),
        ("CPU", "cpu_info"),
        ("RAM", "ram_go"),
        ("Fabricant", "fabricant"),
        ("Numero serie", "num_serie"),
        ("Domaine", "domaine"),
    ]
    changes = []
    for label, key in fields:
        old = _row_value(old_snapshot, key)
        new = _row_value(new_snapshot, key)
        if key == "ram_go":
            old = round(float(old or 0), 1)
            new = round(float(new or 0), 1)
        changed = old != new
        changes.append({"label": label, "old": old, "new": new, "changed": changed})
    return changes


def _disk_changes(old_disks, new_disks):
    old_map = _index_items(old_disks, "label", "name")
    new_map = _index_items(new_disks, "label", "name")
    rows = []
    for key in sorted(set(old_map) | set(new_map)):
        old_disk = old_map.get(key)
        new_disk = new_map.get(key)
        old_metrics = _disk_metrics(old_disk) if old_disk is not None else None
        new_metrics = _disk_metrics(new_disk) if new_disk is not None else None
        status = _change_status(old_disk, new_disk)
        if status == "Modifié" and old_metrics == new_metrics:
            status = "Inchangé"
        delta = None
        if old_metrics is not None and new_metrics is not None:
            delta = round(new_metrics["free"] - old_metrics["free"], 1)
        label = (new_disk or old_disk or {}).get("label") or (new_disk or old_disk or {}).get("name") or key
        rows.append({
            "label": label,
            "old": old_metrics,
            "new": new_metrics,
            "delta": delta,
            "status": status,
            "changed": status != "Inchangé",
            "low": _disk_is_low(new_metrics),
        })
    return rows


def _network_changes(old_network, new_network):
    old_map = _index_items(old_network, "name", "interface")
    new_map = _index_items(new_network, "name", "interface")
    fields = ("ip", "mac", "dhcp", "gateway", "dns")
    rows = []
    for key in sorted(set(old_map) | set(new_map)):
        old_item = old_map.get(key, {})
        new_item = new_map.get(key, {})
        changed_fields = [field for field in fields if old_item.get(field, "") != new_item.get(field, "")]
        status = _change_status(old_map.get(key), new_map.get(key))
        if status == "Modifié" and not changed_fields:
            status = "Inchangé"
        rows.append({
            "name": new_item.get("name") or old_item.get("name") or key,
            "old": old_item,
            "new": new_item,
            "changed_fields": changed_fields,
            "status": status,
            "changed": status != "Inchangé",
        })
    return rows


def _service_changes(old_services, new_services):
    old_map = _index_items(old_services, "sc", "n")
    new_map = _index_items(new_services, "sc", "n")
    rows = []
    for key in sorted(set(old_map) | set(new_map)):
        old_item = old_map.get(key, {})
        new_item = new_map.get(key, {})
        changed = old_item.get("status") != new_item.get("status") or old_item.get("start") != new_item.get("start")
        status = _change_status(old_map.get(key), new_map.get(key))
        if status == "Modifié" and not changed:
            status = "Inchangé"
        rows.append({
            "name": new_item.get("n") or old_item.get("n") or key,
            "short": new_item.get("sc") or old_item.get("sc") or key,
            "old": old_item,
            "new": new_item,
            "status": status,
            "changed": status != "Inchangé",
        })
    return rows


def _build_inventory_changes(old_snapshot, new_snapshot):
    old_software = _load_json_list(_row_value(old_snapshot, "software_json", "[]"))
    new_software = _load_json_list(_row_value(new_snapshot, "software_json", "[]"))
    old_disks = _load_json_list(_row_value(old_snapshot, "disks_json", "[]"))
    new_disks = _load_json_list(_row_value(new_snapshot, "disks_json", "[]"))
    old_network = _load_json_list(_row_value(old_snapshot, "network_json", "[]"))
    new_network = _load_json_list(_row_value(new_snapshot, "network_json", "[]"))
    old_services = _load_json_list(_row_value(old_snapshot, "services_json", "[]"))
    new_services = _load_json_list(_row_value(new_snapshot, "services_json", "[]"))
    old_warnings = _load_json_list(_row_value(old_snapshot, "warnings_json", "[]"))
    new_warnings = _load_json_list(_row_value(new_snapshot, "warnings_json", "[]"))
    return {
        "software": _software_changes(old_software, new_software),
        "system": _system_changes(old_snapshot, new_snapshot),
        "disks": _disk_changes(old_disks, new_disks),
        "network": _network_changes(old_network, new_network),
        "services": _service_changes(old_services, new_services),
        "warnings_added": sorted(set(new_warnings) - set(old_warnings)),
        "warnings_removed": sorted(set(old_warnings) - set(new_warnings)),
    }


def _snapshot_meta(snapshot):
    return {
        "script_version": str(_row_value(snapshot, "script_version", "")),
        "schema": int(_row_value(snapshot, "scan_schema", 0) or 0),
        "generated_at": str(_row_value(snapshot, "generated_at", "")),
        "warnings": _load_json_list(_row_value(snapshot, "warnings_json", "[]")),
    }


def _pending_update_file(token):
    safe_token = re.sub(r"[^a-zA-Z0-9_-]", "", token)
    return os.path.join(UPLOAD_FOLDER, f"pending_update_{safe_token}.json")


def _cleanup_pending_updates(max_age_seconds=86400):
    now = time.time()
    try:
        entries = os.listdir(UPLOAD_FOLDER)
    except OSError:
        return

    for name in entries:
        is_pending = name.startswith("pending_update_") or name.startswith("pending_upload_")
        if not is_pending or not name.endswith(".json"):
            continue
        path = os.path.join(UPLOAD_FOLDER, name)
        try:
            age = now - os.path.getmtime(path)
            if age > max_age_seconds:
                os.remove(path)
        except OSError:
            continue


def _catalog_category_overrides(db):
    """{cle normalisee: categorie d'inventaire} depuis le catalogue et ses alias.

    Un meme logiciel peut etre collecte sous plusieurs noms ; l'alias du
    catalogue permet alors d'imposer la categorie voulue sans dependre des
    mots-cles du nom. La categorie du catalogue prime sur celle du script.
    """
    overrides = {}
    rows = db.execute(
        """
        SELECT l.nom AS nom,
               l.categorie_inventaire AS categorie_inventaire,
               a.alias_norm AS alias_norm
        FROM logiciels l
        LEFT JOIN logiciel_aliases a ON a.logiciel_id = l.id
        """
    ).fetchall()
    for row in rows:
        category = str(row["categorie_inventaire"] or "").strip().lower()
        if category not in CATALOG_INVENTORY_CATEGORIES:
            continue
        for raw_name in (row["nom"], row["alias_norm"]):
            norm = _normalize_software_name(raw_name)
            if norm:
                overrides.setdefault(norm, category)
    return overrides


def _normalize_software_fields(sw, category_overrides=None):
    name = str(sw.get("n", "") or "").strip()
    version = str(sw.get("v", "") or "").strip()
    editor = str(sw.get("e", "") or "").strip()
    source = str(sw.get("src", "") or "").strip()
    raw_category = str(
        sw.get("cat")
        or sw.get("category")
        or sw.get("categorie")
        or ""
    ).strip().lower()

    # Le catalogue est la source la plus fiable : un administrateur y declare
    # explicitement la categorie d'un logiciel, y compris via un alias.
    name_norm = _normalize_software_name(name)
    category = (category_overrides or {}).get(name_norm, "")

    if category:
        pass
    elif raw_category in SOFTWARE_CATEGORIES:
        category = raw_category
    else:
        name_l = name.lower()
        editor_l = editor.lower()

        # Common update packages (Windows KB, cumulative/security updates, patches, service packs).
        if re.search(r"\b(kb\d{4,}|update|hotfix|patch|cumulative|service\s*pack|security\s*update|mise\s*[àa]\s*jour|correctif)\b", name_l):
            category = "update"
        # Extensions logicielles : plugins et add-ons d'une application hote.
        elif re.search(r"\b(plugin|plug-?in|greffon|extension)s?\b", name_l):
            category = "plugin"
        elif re.search(r"\b(add-?on|add-?in|compl[ée]ment)s?\b", name_l):
            category = "addon"
        # Runtime/framework/component packages often bundled as dependencies.
        elif re.search(r"\b(runtime|redistributable|framework|sdk|driver|component|library|module|webview2)\b", name_l) or \
             re.search(r"\b(microsoft|intel|nvidia|amd)\b", editor_l) and re.search(r"\b(driver|runtime|framework|redistributable)\b", name_l):
            category = "composant"
        else:
            category = "main"

    return name, version, editor, source, category


MANUAL_SOFTWARE_CATEGORIES = SOFTWARE_CATEGORIES


def _manual_software_rows(db, master_id):
    """Logiciels declares a la main pour un master, hors scan."""
    return db.execute(
        """
        SELECT id, software_name, software_version, software_editor,
               software_category, note
        FROM software_manual
        WHERE master_id = ?
        ORDER BY software_name COLLATE NOCASE
        """,
        (master_id,),
    ).fetchall()


def _upsert_software_catalog(db, rows, seen_at=None):
    """Met a jour le catalogue technique des logiciels decouverts.

    Une ligne par nom normalise : la derniere version et le dernier editeur
    non vides sont conserves, et les dates encadrent la premiere et la
    derniere detection.
    """
    entries = [
        (norm, name, version, editor, category or "main")
        for norm, name, version, editor, category in rows
        if norm and name
    ]
    if not entries:
        return
    moment = seen_at or datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    db.executemany(
        """
        INSERT INTO software_catalog (
            software_name_norm, software_name, software_version,
            software_editor, software_category, first_seen_at, last_seen_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(software_name_norm) DO UPDATE SET
            software_name = excluded.software_name,
            software_version = CASE
                WHEN excluded.software_version <> ''
                THEN excluded.software_version
                ELSE software_catalog.software_version
            END,
            software_editor = CASE
                WHEN excluded.software_editor <> ''
                THEN excluded.software_editor
                ELSE software_catalog.software_editor
            END,
            software_category = CASE
                WHEN excluded.software_category <> ''
                THEN excluded.software_category
                ELSE software_catalog.software_category
            END,
            first_seen_at = MIN(software_catalog.first_seen_at, excluded.first_seen_at),
            last_seen_at = MAX(software_catalog.last_seen_at, excluded.last_seen_at)
        """,
        [
            (norm, name, version, editor, category, moment, moment)
            for norm, name, version, editor, category in entries
        ],
    )


def _upsert_snapshot_software_index(db, snapshot_id, master_id, software_list):
    db.execute("DELETE FROM software_index WHERE snapshot_id = ?", (snapshot_id,))

    overrides = _catalog_category_overrides(db)
    rows = []
    for sw in software_list or []:
        if not isinstance(sw, dict):
            continue
        name, version, editor, source, category = _normalize_software_fields(
            sw, overrides
        )
        if not name:
            continue
        name_norm = _normalize_software_name(name)
        search_blob = " ".join([name, version, editor, source]).lower()
        rows.append((snapshot_id, master_id, name, name_norm, version, editor, source, category, search_blob))

    if rows:
        db.executemany(
            """
            INSERT OR IGNORE INTO software_index (
                snapshot_id, master_id, software_name, software_name_norm, software_version, software_editor, software_source, software_category, search_blob
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        _upsert_software_catalog(
            db,
            [
                (row[3], row[2], row[4], row[5], row[7])
                for row in rows
                if row[3]
            ],
        )


def _store_software_icons(db, software_list):
    """Conserve la derniere icone connue par nom normalise."""
    rows = []
    for item in software_list or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("n", "") or "").strip()
        icon = str(item.get("icon", "") or "").strip()
        if not name or not icon.startswith("data:image/png;base64,"):
            continue
        norm = _normalize_software_name(name)
        if not norm:
            continue
        rows.append((norm, name, icon))
    if not rows:
        return
    db.executemany(
        """
        INSERT INTO software_icons (software_name_norm, software_name, icon, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(software_name_norm) DO UPDATE SET
            software_name = excluded.software_name,
            icon = excluded.icon,
            updated_at = CURRENT_TIMESTAMP
        """,
        rows,
    )


def _software_icon_map(db):
    return {
        row["software_name_norm"]: row["icon"]
        for row in db.execute(
            "SELECT software_name_norm, icon FROM software_icons"
        ).fetchall()
    }


def _attach_software_icons(db, software_list):
    """Ajoute l'icone connue a chaque logiciel, sans modifier le snapshot."""
    icons = _software_icon_map(db)
    if not icons:
        return
    for item in software_list or []:
        if not isinstance(item, dict):
            continue
        norm = _normalize_software_name(str(item.get("n", "") or ""))
        icon = icons.get(norm)
        if icon:
            item["icon"] = icon


FOLLOWUP_STATUSES = ("pending", "intentional", "to_install")
FOLLOWUP_STATUS_LABELS = {
    "pending": "À vérifier",
    "intentional": "Retiré volontairement",
    "to_install": "À installer",
    "resolved": "Résolu",
}
LICENSE_TYPE_LABELS = {
    "": "—",
    "reseau": "Réseau",
    "fichier_local": "Fichier local",
    "numero_serie_contrat": "Numéro série / contrat",
    "mot_de_passe": "Mot de passe",
}

# Usages de la checklist d'un master : logiciels marques importants, ou
# absences a installer / a verifier. Le choix reste dans l'URL (`usage`).
CHECKLIST_USAGE_LABELS = {
    "importants": "Logiciels importants",
    "to_install": "Absences à installer",
    "pending": "Absences à vérifier",
}
CHECKLIST_USAGE_FILENAMES = {
    "importants": "Importants",
    "to_install": "A-Installer",
    "pending": "A-Verifier",
}

# Filtres complementaires de la checklist. Les absences sont enrichies avec
# les metadonnees de leur dernier scan et de leur flag logiciel ; le meme
# filtre s'applique donc aux importants comme aux absences.
CHECKLIST_LICENSE_LABELS = {
    "all": "Toutes licences",
    "licensed": "Sous licence",
    "unlicensed": "Sans licence",
}
CHECKLIST_CATEGORY_LABELS = {
    "all": "Toutes catégories",
    "main": "Principal",
    "update": "Mise à jour",
    "plugin": "Plugin",
    "addon": "Add-on",
    "composant": "Composant",
    "doublon": "Doublon",
}
CHECKLIST_NOTE_LABELS = {
    "all": "Toutes notes",
    "with": "Avec note",
    "without": "Sans note",
}

# Pagination de l'historique staff. Les deux sections ont leur propre page pour
# qu'une longue liste de decisions ne vide pas celle des checklists.
CHECKLIST_HISTORY_RUNS_PER_PAGE = 8
CHECKLIST_HISTORY_DECISIONS_PER_PAGE = 12


def _active_followups(db, master_id):
    """Absences actives, enrichies pour les filtres et la checklist.

    La categorie vient du dernier snapshot ou le logiciel a ete vu ; la
    licence et la note viennent du flag du master. Ces champs ne sont rendus
    que sur les pages staff.
    """
    rows = db.execute(
        """
        SELECT f.*,
               COALESCE(sf.is_licensed, 0) AS is_licensed,
               COALESCE(sf.license_type, '') AS flag_license_type,
               COALESCE(sf.note, '') AS flag_note,
               COALESCE((
                   SELECT si.software_category
                   FROM software_index si
                   WHERE si.snapshot_id = f.last_seen_snapshot_id
                     AND si.software_name = f.software_name
                   ORDER BY si.id DESC
                   LIMIT 1
               ), '') AS software_category
        FROM software_followups f
        LEFT JOIN software_flags sf
            ON sf.master_id = f.master_id
           AND sf.software_name = f.software_name
        WHERE f.master_id = ? AND f.status <> 'resolved'
        ORDER BY CASE f.status
                     WHEN 'to_install' THEN 0
                     WHEN 'pending' THEN 1
                     WHEN 'intentional' THEN 2
                     ELSE 3
                 END,
                 f.software_name COLLATE NOCASE
        """,
        (master_id,),
    ).fetchall()
    enriched = []
    for row in rows:
        entry = dict(row)
        entry["note"] = row["flag_note"] or ""
        entry["license_type"] = row["flag_license_type"] or ""
        entry["software_category"] = row["software_category"] or ""
        enriched.append(entry)
    return enriched


def _followup_counts(followups):
    counts = {"pending": 0, "intentional": 0, "to_install": 0}
    for followup in followups:
        status = followup["status"]
        if status in counts:
            counts[status] += 1
    counts["total"] = len(followups)
    return counts


def _set_followup_status(db, followup_id, status):
    if status not in FOLLOWUP_STATUSES:
        return False
    if status == "pending":
        db.execute(
            "UPDATE software_followups SET status = ?, decided_at = NULL, "
            "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, followup_id),
        )
    else:
        db.execute(
            "UPDATE software_followups SET status = ?, decided_at = CURRENT_TIMESTAMP, "
            "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, followup_id),
        )
    return True


def _apply_followup_decisions(db, master_id, decisions):
    """Applique les choix de l'ecran de confirmation aux suivis actifs."""
    for software_key, status in (decisions or {}).items():
        if status not in FOLLOWUP_STATUSES:
            continue
        followup = db.execute(
            "SELECT id FROM software_followups "
            "WHERE master_id = ? AND software_key = ? AND status <> 'resolved' "
            "ORDER BY id DESC LIMIT 1",
            (master_id, software_key),
        ).fetchone()
        if followup:
            _set_followup_status(db, followup["id"], status)


def _parse_followup_decisions(form, removed_items, defaults=None):
    decisions = dict(defaults or {})
    for index, item in enumerate(removed_items or []):
        key = str(item.get("key", "") or "").strip().lower()
        if not key:
            continue
        raw = form.get(f"decision_{index}")
        if raw is None:
            raw = decisions.get(key, "pending")
        raw = str(raw or "").strip()
        if raw not in FOLLOWUP_STATUSES:
            raw = "pending"
        decisions[key] = raw
    return decisions


def _sync_software_followups(db, master_id, snapshot_id, scan_date, software, previous_snapshot):
    """Met a jour les suivis d'absence et resout ceux qui reapparaissent."""
    active = db.execute(
        "SELECT * FROM software_followups WHERE master_id = ? AND status <> 'resolved'",
        (master_id,),
    ).fetchall()
    active_by_key = {row["software_key"]: row for row in active}
    new_map = _normalize_software_map(software)

    for key, followup in active_by_key.items():
        if key in new_map:
            db.execute(
                "UPDATE software_followups SET status = 'resolved', "
                "last_seen_snapshot_id = ?, last_seen_date = ?, "
                "resolved_snapshot_id = ?, resolved_at = CURRENT_TIMESTAMP, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (snapshot_id, scan_date, snapshot_id, followup["id"]),
            )
        else:
            db.execute(
                "UPDATE software_followups SET last_missing_snapshot_id = ?, "
                "last_missing_date = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (snapshot_id, scan_date, followup["id"]),
            )

    if previous_snapshot is None:
        return

    old_software = _load_json_list(_row_value(previous_snapshot, "software_json", "[]"))
    old_map = _normalize_software_map(old_software)
    old_meta = _software_meta_map(old_software)
    previous_id = _row_value(previous_snapshot, "id", None)
    previous_date = str(_row_value(previous_snapshot, "scan_date", "") or "")

    for key in sorted(set(old_map) - set(new_map)):
        if key in active_by_key:
            continue
        item = old_meta.get(key, {})
        db.execute(
            """
            INSERT OR IGNORE INTO software_followups (
                master_id, software_key, software_name, old_version, old_editor, old_source,
                source_snapshot_id, last_seen_snapshot_id, last_seen_date,
                last_missing_snapshot_id, last_missing_date, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                master_id,
                key,
                item.get("n", key),
                item.get("v", ""),
                item.get("e", ""),
                item.get("src", ""),
                snapshot_id,
                previous_id,
                previous_date,
                snapshot_id,
                scan_date,
            ),
        )


def _insert_snapshot(db, master_id, scan_date, scan_date_iso, content_hash,
                     software, sys_info, disks, network, services, metadata=None):
    """Insere un snapshot, ses metadonnees de scan et son index, sans commit."""
    metadata = metadata or {}
    previous_snapshot = db.execute(
        "SELECT * FROM latest_snapshots WHERE master_id = ?", (master_id,)
    ).fetchone()
    _store_software_icons(db, software)
    software = _strip_software_icons(software)
    cur = db.execute("""
        INSERT INTO snapshots (master_id, scan_date, scan_date_iso, content_hash, os_info, cpu_info, ram_go,
            fabricant, num_serie, domaine, software_json, disks_json, network_json, services_json,
            warnings_json, script_version, scan_schema, generated_at, total_software)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        master_id,
        scan_date,
        scan_date_iso,
        content_hash,
        _compose_os_info(sys_info),
        sys_info.get("cpu", ""),
        float(sys_info.get("ram", 0) or 0),
        sys_info.get("fabricant", ""),
        sys_info.get("num_serie", ""),
        sys_info.get("domaine", ""),
        json.dumps(software, ensure_ascii=False),
        json.dumps(disks, ensure_ascii=False),
        json.dumps(network, ensure_ascii=False),
        json.dumps(services, ensure_ascii=False),
        json.dumps(metadata.get("warnings") or [], ensure_ascii=False),
        str(metadata.get("script_version") or ""),
        int(metadata.get("schema") or 0),
        str(metadata.get("generated_at") or ""),
        len(software),
    ))
    _upsert_snapshot_software_index(db, cur.lastrowid, master_id, software)
    _sync_software_followups(db, master_id, cur.lastrowid, scan_date, software, previous_snapshot)
    return cur.lastrowid


def _rebuild_software_index(db):
    db.execute("DELETE FROM software_index")
    snapshots = db.execute("SELECT id, master_id, software_json FROM snapshots").fetchall()
    for snap in snapshots:
        try:
            software_list = json.loads(snap["software_json"] or "[]")
        except json.JSONDecodeError:
            software_list = []
        _upsert_snapshot_software_index(db, snap["id"], snap["master_id"], software_list)


def _ensure_software_index_ready(db):
    """Repare les snapshots non indexes, y compris quand l'index est partiel."""
    missing = int(db.execute(
        """
        SELECT COUNT(*) AS c
        FROM snapshots s
        WHERE s.total_software > 0
          AND s.software_json IS NOT NULL
          AND s.software_json NOT IN ('', '[]', 'null')
          AND NOT EXISTS (SELECT 1 FROM software_index si WHERE si.snapshot_id = s.id)
        """
    ).fetchone()["c"])
    if missing > 0:
        _rebuild_software_index(db)
        db.commit()


def _apply_minimal_pack_to_master(db, master_id):
    pack_items = db.execute(
        """
        SELECT software_name, install_url, note_text, note, is_licensed, license_type
        FROM roadmap_minimal_pack
        ORDER BY software_name
        """
    ).fetchall()
    for item in pack_items:
        note_text = item["note_text"] or item["note"] or ""
        db.execute(
            """
            INSERT OR IGNORE INTO roadmap_items
            (master_id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'minimal')
            """,
            (
                master_id,
                item["software_name"],
                item["install_url"] or "",
                note_text,
                note_text,
                int(item["is_licensed"] or 0),
                item["license_type"] or "",
            ),
        )


def _inventory_software_choices(db):
    """Catalogue persistant des logiciels decouverts, plus les ajouts manuels.

    `software_catalog` conserve une ligne par nom normalise, meme quand le
    logiciel n'apparait plus dans le dernier scan. Les variantes de nom sont
    regroupees et le nombre de masters vient du dernier scan.
    """
    grouped = {}

    def add(norm, name, editor, master_id=None, version="", category=""):
        label = str(name or "").strip()
        if not label:
            return
        key = norm or _normalize_software_name(label)
        if not key:
            return
        item = grouped.setdefault(
            key,
            {
                "names": [],
                "editors": [],
                "masters": set(),
                "version": "",
                "category": "",
                "icon": "",
                "last_seen_at": "",
            },
        )
        item["names"].append(label)
        editor_label = str(editor or "").strip()
        if editor_label and editor_label not in item["editors"]:
            item["editors"].append(editor_label)
        if master_id is not None:
            item["masters"].add(master_id)
        if version and not item["version"]:
            item["version"] = str(version)
        if category and not item["category"]:
            item["category"] = str(category)

    for row in db.execute(
        """
        SELECT si.master_id AS master_id,
               si.software_name AS software_name,
               si.software_name_norm AS software_name_norm,
               si.software_version AS software_version,
               si.software_editor AS software_editor,
               si.software_category AS software_category
        FROM software_index si
        JOIN masters m ON m.id = si.master_id
        WHERE m.workflow_type = 'inventory'
          AND si.snapshot_id IN (SELECT id FROM latest_snapshots)
        """
    ).fetchall():
        add(
            row["software_name_norm"],
            row["software_name"],
            row["software_editor"],
            row["master_id"],
            row["software_version"],
            row["software_category"],
        )

    for row in db.execute(
        """
        SELECT sm.master_id AS master_id,
               sm.software_name AS software_name,
               sm.software_version AS software_version,
               sm.software_editor AS software_editor,
               sm.software_category AS software_category
        FROM software_manual sm
        JOIN masters m ON m.id = sm.master_id
        WHERE m.workflow_type = 'inventory'
        """
    ).fetchall():
        add(
            "",
            row["software_name"],
            row["software_editor"],
            row["master_id"],
            row["software_version"],
            row["software_category"],
        )

    for row in db.execute(
        """
        SELECT sc.software_name_norm AS software_name_norm,
               sc.software_name AS software_name,
               sc.software_version AS software_version,
               sc.software_editor AS software_editor,
               sc.software_category AS software_category,
               sc.last_seen_at AS last_seen_at,
               COALESCE(si.icon, '') AS icon
        FROM software_catalog sc
        LEFT JOIN software_icons si
               ON si.software_name_norm = sc.software_name_norm
        WHERE COALESCE(sc.software_name_norm, '') <> ''
        """
    ).fetchall():
        norm = row["software_name_norm"]
        item = grouped.get(norm)
        if item is None:
            add(
                norm,
                row["software_name"],
                row["software_editor"],
                None,
                row["software_version"],
                row["software_category"],
            )
            item = grouped[norm]
        if not item["version"]:
            item["version"] = row["software_version"] or ""
        if not item["category"]:
            item["category"] = row["software_category"] or ""
        if not item["icon"]:
            item["icon"] = row["icon"] or ""
        if not item["last_seen_at"]:
            item["last_seen_at"] = row["last_seen_at"] or ""
        # Le catalogue porte le nom le plus recent ; les variantes du dernier
        # scan restent disponibles pour l'affichage.
        if row["software_name"] and row["software_name"] not in item["names"]:
            item["names"].append(row["software_name"])

    choices = []
    for item in grouped.values():
        choices.append(
            {
                "name": _parc_display_name(item["names"]),
                "editor": item["editors"][0] if item["editors"] else "",
                "master_count": len(item["masters"]),
                "version": item["version"],
                "category": item["category"] or "main",
                "icon": item["icon"],
                "last_seen_at": item["last_seen_at"],
            }
        )
    choices.sort(key=lambda item: item["name"].casefold())
    return choices


def _preparation_list_rows(db):
    """Listes nommees avec leur nombre de logiciels."""
    return db.execute(
        """
        SELECT pl.id,
               pl.name,
               COUNT(pli.software_name) AS item_count
        FROM preparation_lists pl
        LEFT JOIN preparation_list_items pli ON pli.list_id = pl.id
        GROUP BY pl.id, pl.name
        ORDER BY pl.name COLLATE NOCASE
        """
    ).fetchall()


def _apply_preparation_list(db, list_id, master_id):
    """Copie les logiciels d'une liste nommee dans la checklist d'un master."""
    items = db.execute(
        """
        SELECT software_name, note
        FROM preparation_list_items
        WHERE list_id = ?
        ORDER BY software_name COLLATE NOCASE
        """,
        (list_id,),
    ).fetchall()
    for item in items:
        note = item["note"] or ""
        db.execute(
            """
            INSERT OR IGNORE INTO roadmap_items
            (master_id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source)
            VALUES (?, ?, '', ?, ?, 0, '', 0, 'list')
            """,
            (master_id, item["software_name"], note, note),
        )
    return len(items)


def _get_preparation_master(db, master_id):
    return db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'preparation'",
        (master_id,),
    ).fetchone()


# ─── RAPPORTS PARC ───────────────────────────────────────────────────────────
# Trois lectures agregees du dernier scan : versions par logiciel, licences
# declarees et logiciels importants. Les scans anciens et les masters de
# preparation sont exclus ; aucune de ces fonctions n'ecrit en base.


def _parc_version_key(value):
    """Cle de tri naturelle des versions (24.10 apres 24.9), texte sinon."""
    parts = re.findall(r"\d+", str(value or ""))
    if not parts:
        return (0, str(value or "").lower())
    return (1, ".".join(f"{int(part):09d}" for part in parts[:4]))


def _parc_software_key(row):
    """Cle normalisee d'une ligne : celle stockee, sinon recalculee."""
    return row["software_name_norm"] or _normalize_software_name(row["software_name"])


def _parc_display_name(names):
    """Nom lisible d'un groupe : la variante la plus courte (« Firefox »)."""
    return min(names, key=lambda name: (len(name), name.lower()))


def _latest_software_rows(db):
    """Index logiciel du dernier scan de chaque master inventorie.

    La cle `software_name_norm` regroupe les variantes d'un meme logiciel
    (« Mozilla Firefox » et « Firefox »). Les lignes restent individuelles :
    deux versions installees cote a cote sur un poste sont donc conservees.
    """
    return db.execute(
        """
        SELECT si.master_id AS master_id,
               si.software_name AS software_name,
               COALESCE(si.software_name_norm, '') AS software_name_norm,
               TRIM(COALESCE(si.software_version, '')) AS software_version,
               TRIM(COALESCE(si.software_category, '')) AS software_category
        FROM software_index si
        JOIN masters m ON m.id = si.master_id
        WHERE m.workflow_type = 'inventory'
          AND si.snapshot_id IN (SELECT id FROM latest_snapshots)
        """
    ).fetchall()


def _parc_version_rows(db):
    """Logiciel (cle normalisee) x version x nombre de masters."""
    grouped = {}
    for row in _latest_software_rows(db):
        item = grouped.setdefault(
            (_parc_software_key(row), row["software_version"]),
            {
                "version": row["software_version"],
                "masters": set(),
                "names": [],
            },
        )
        item["masters"].add(row["master_id"])
        item["names"].append(row["software_name"])

    # Une version absente ne peut etre ni « ancienne » ni « derniere observee ».
    latest_by_norm = {}
    for (norm, version), item in grouped.items():
        if not version:
            continue
        key = _parc_version_key(version)
        if norm not in latest_by_norm or key > latest_by_norm[norm]:
            latest_by_norm[norm] = key

    result = []
    for (norm, version), item in grouped.items():
        if not version:
            status = "sans_version"
        elif _parc_version_key(version) == latest_by_norm[norm]:
            status = "last"
        else:
            status = "old"
        result.append(
            {
                "software_name": _parc_display_name(item["names"]),
                "norm": norm,
                "version": version,
                "masters": len(item["masters"]),
                "status": status,
            }
        )
    # Versions recentes d'abord, puis groupes par logiciel.
    result.sort(key=lambda item: _parc_version_key(item["version"]), reverse=True)
    result.sort(key=lambda item: (item["norm"], item["software_name"].lower()))
    return result


def _parc_licence_flag_rows(db):
    """Drapeaux « sous licence » du parc : une ligne par master et logiciel."""
    return db.execute(
        """
        SELECT sf.master_id AS master_id,
               sf.software_name AS software_name,
               TRIM(COALESCE(sf.license_type, '')) AS license_type,
               TRIM(COALESCE(sf.note, '')) AS note,
               m.pc_name AS pc_name
        FROM software_flags sf
        JOIN masters m ON m.id = sf.master_id
        WHERE sf.is_licensed = 1 AND m.workflow_type = 'inventory'
        ORDER BY sf.software_name COLLATE NOCASE, m.pc_name COLLATE NOCASE
        """
    ).fetchall()


def _parc_licence_rows(db):
    """Logiciels sous licence (unite : logiciel), masters sans information."""
    rows = _parc_licence_flag_rows(db)

    grouped = {}
    for row in rows:
        norm = _normalize_software_name(row["software_name"])
        item = grouped.setdefault(
            norm,
            {
                "names": [],
                "license_types": [],
                "masters": [],
                "missing": 0,
            },
        )
        item["names"].append(row["software_name"])
        if row["license_type"]:
            if row["license_type"] not in item["license_types"]:
                item["license_types"].append(row["license_type"])
        else:
            item["missing"] += 1
        if row["pc_name"] not in item["masters"]:
            item["masters"].append(row["pc_name"])

    result = []
    for item in grouped.values():
        item["software_name"] = _parc_display_name(item.pop("names"))
        item["license_label"] = ", ".join(item["license_types"]) or "—"
        item["without_info"] = item["missing"] > 0
        result.append(item)
    result.sort(key=lambda item: item["software_name"].lower())
    return result


def _parc_important_rows(db):
    """Logiciels marques importants, avec toutes leurs versions au dernier scan."""
    rows = db.execute(
        """
        SELECT sf.master_id AS master_id,
               sf.software_name AS software_name,
               TRIM(COALESCE(sf.note, '')) AS note,
               sf.is_licensed AS is_licensed,
               TRIM(COALESCE(sf.license_type, '')) AS license_type,
               m.pc_name AS pc_name
        FROM software_flags sf
        JOIN masters m ON m.id = sf.master_id
        WHERE sf.is_important = 1 AND m.workflow_type = 'inventory'
        ORDER BY m.pc_name COLLATE NOCASE
        """
    ).fetchall()

    # Toutes les versions installees d'un logiciel sur un master, pas seulement
    # la plus grande chaine : deux versions cote a cote restent visibles.
    versions_by_master = {}
    for row in _latest_software_rows(db):
        versions_by_master.setdefault(
            (row["master_id"], _parc_software_key(row)), []
        ).append((row["software_version"], row["software_category"]))

    grouped = {}
    for row in rows:
        norm = _normalize_software_name(row["software_name"])
        item = grouped.setdefault(
            norm,
            {
                "norm": norm,
                "names": [],
                "masters": {},
                "notes": [],
                "license_types": [],
                "licensed": False,
            },
        )
        item["names"].append(row["software_name"])
        master = item["masters"].get(row["master_id"])
        if master is None:
            master = item["masters"][row["master_id"]] = {
                "id": row["master_id"],
                "pc_name": row["pc_name"],
                "versions": [],
                "category": "",
            }
            for version, category in versions_by_master.get((row["master_id"], norm), []):
                if version:
                    master["versions"].append(version)
                if category and not master["category"]:
                    master["category"] = category
        if row["note"] and row["note"] not in item["notes"]:
            item["notes"].append(row["note"])
        if row["is_licensed"]:
            item["licensed"] = True
            if row["license_type"] and row["license_type"] not in item["license_types"]:
                item["license_types"].append(row["license_type"])

    result = []
    for item in grouped.values():
        item["software_name"] = _parc_display_name(item.pop("names"))
        item["license_label"] = ", ".join(item["license_types"]) or "—"
        for master in item["masters"].values():
            master["versions"] = sorted(
                set(master["versions"]), key=_parc_version_key, reverse=True
            )
        # L'ordre des masters suit le nom du poste, comme les autres rapports.
        item["masters"] = sorted(
            item["masters"].values(), key=lambda master: master["pc_name"].lower()
        )
        item["versions"] = sorted(
            {version for master in item["masters"] for version in master["versions"]},
            key=_parc_version_key,
            reverse=True,
        )
        result.append(item)
    result.sort(key=lambda item: (item["norm"], item["software_name"].lower()))
    return result


def _parc_report_summary(versions, licences, importants):
    return {
        "software_count": len({row["norm"] for row in versions}),
        "version_rows": len(versions),
        "licensed_count": len(licences),
        "licensed_without_info": sum(row["without_info"] for row in licences),
        "important_count": len(importants),
    }


# Prefixes interpretes comme une formule par un tableur : une cellule qui en
# commence une est neutralisee par une apostrophe, sinon un nom de logiciel ou
# une note saisie dans l'interface pourrait executer une formule a l'ouverture.
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _csv_safe(value):
    if isinstance(value, str) and value.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


def _csv_response(rows, header, filename):
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(header)
    writer.writerows([[_csv_safe(cell) for cell in row] for row in rows])
    content = output.getvalue().encode("utf-8-sig")
    output.close()
    return app.response_class(
        content,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _pdf_response(content, filename):
    return app.response_class(
        content,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ===== ROUTES =====

def _fleet_latest_rows(db):
    return db.execute("""
        SELECT m.id, m.pc_name, m.label,
               ls.id AS snapshot_id, ls.scan_date, ls.scan_key,
               ls.disks_json, ls.network_json, ls.warnings_json,
               ls.script_version, ls.scan_schema, ls.total_software
        FROM masters m
        LEFT JOIN latest_snapshots ls ON ls.master_id = m.id
        WHERE m.workflow_type = 'inventory'
        ORDER BY m.pc_name
    """).fetchall()


# ─── SAUVEGARDE ET RESTAURATION ──────────────────────────────────────────────
# Une sauvegarde est une archive autonome : copie coherente de la base SQLite,
# dossier d'uploads, manifeste et SHA256. La restauration verifie l'archive,
# conserve une copie de la base courante, puis remplace la base et les uploads.

BACKUP_FORMAT = "fabinventory-backup"
BACKUP_FORMAT_VERSION = 1
# La limite globale de 32 Mo protege les imports de scans. Une archive de
# sauvegarde peut la depasser : la route de restauration releve sa propre
# limite, sans elargir celle des uploads HTML.
BACKUP_MAX_UPLOAD_BYTES = 128 * 1024 * 1024
BACKUP_MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
BACKUP_MAX_FILES = 5000
BACKUP_STALE_HOURS = 48
BACKUP_META_LAST_AT = "last_backup_at"
BACKUP_META_LAST_NAME = "last_backup_filename"
BACKUP_META_LAST_SIZE = "last_backup_size"


def _app_meta_set(db, key, value):
    db.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
        (key, str(value)),
    )


def _sqlite_copy_to_path(source_path, target_path):
    """Copie coherente d'une base SQLite, meme pendant une ecriture."""
    source = sqlite3.connect(source_path)
    target = sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def _sqlite_consistent_copy():
    """Copie la base dans un fichier temporaire et retourne son chemin."""
    fd, path = tempfile.mkstemp(prefix="fabinventory-backup-", suffix=".db")
    os.close(fd)
    try:
        _sqlite_copy_to_path(DB_PATH, path)
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return path


def _backup_counts(db):
    return {
        "masters": db.execute("SELECT COUNT(*) AS c FROM masters").fetchone()["c"],
        "snapshots": db.execute("SELECT COUNT(*) AS c FROM snapshots").fetchone()["c"],
        "software_flags": db.execute(
            "SELECT COUNT(*) AS c FROM software_flags"
        ).fetchone()["c"],
    }


def _upload_files():
    files = []
    if not os.path.isdir(UPLOAD_FOLDER):
        return files
    for root, _dirs, names in os.walk(UPLOAD_FOLDER):
        for name in names:
            path = os.path.join(root, name)
            relative = os.path.relpath(path, UPLOAD_FOLDER).replace(os.sep, "/")
            files.append((relative, path))
    return files


def _build_backup_archive(db):
    """Construit l'archive en memoire et son manifeste."""
    db_path = _sqlite_consistent_copy()
    try:
        uploads = _upload_files()
        digest = hashlib.sha256()
        with open(db_path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest = {
            "format": BACKUP_FORMAT,
            "format_version": BACKUP_FORMAT_VERSION,
            "app_version": APP_VERSION,
            "schema_version": SCHEMA_VERSION,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "db_sha256": digest.hexdigest(),
            "counts": _backup_counts(db),
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(db_path, "fabinventory.db")
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
            for relative, path in uploads:
                archive.write(path, f"uploads/{relative}")
        return buffer.getvalue(), manifest
    finally:
        try:
            os.remove(db_path)
        except OSError:
            pass


def _backup_status(db):
    rows = db.execute(
        "SELECT key, value FROM app_meta WHERE key IN (?, ?, ?)",
        (BACKUP_META_LAST_AT, BACKUP_META_LAST_NAME, BACKUP_META_LAST_SIZE),
    ).fetchall()
    meta = {row["key"]: row["value"] for row in rows}
    last_at = str(meta.get(BACKUP_META_LAST_AT) or "")
    last_dt = None
    if last_at:
        try:
            last_dt = datetime.strptime(last_at, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            last_dt = None
    age_hours = None
    if last_dt is not None:
        age_hours = max(0, int((datetime.now() - last_dt).total_seconds() // 3600))
    return {
        "last_at": last_at,
        "last_filename": str(meta.get(BACKUP_META_LAST_NAME) or ""),
        "last_size": str(meta.get(BACKUP_META_LAST_SIZE) or ""),
        "age_hours": age_hours,
        "stale": age_hours is None or age_hours >= BACKUP_STALE_HOURS,
        "stale_hours": BACKUP_STALE_HOURS,
    }


def _safe_archive_member(name):
    normalized = str(name or "").replace("\\", "/")
    parts = normalized.split("/")
    if (
        "\x00" in normalized
        or ":" in normalized
        or normalized.startswith("/")
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise ValueError("Archive invalide : chemin non autorise.")
    return normalized


def _read_backup_archive(upload):
    """Valide l'archive et retourne (manifeste, base temporaire, staging uploads)."""
    fd, zip_path = tempfile.mkstemp(prefix="fabinventory-archive-", suffix=".zip")
    os.close(fd)
    fd, db_path = tempfile.mkstemp(prefix="fabinventory-restore-", suffix=".db")
    os.close(fd)
    staging = None
    try:
        upload.save(zip_path)
        try:
            archive = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile as exc:
            raise ValueError("Le fichier n'est pas une archive ZIP valide.") from exc

        with archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if len(infos) > BACKUP_MAX_FILES:
                raise ValueError("Archive invalide : trop de fichiers.")
            total_size = sum(info.file_size for info in infos)
            if total_size > BACKUP_MAX_UNCOMPRESSED_BYTES:
                raise ValueError(
                    "Archive invalide : contenu decompresse trop volumineux."
                )
            names = {_safe_archive_member(info.filename) for info in infos}
            if "manifest.json" not in names or "fabinventory.db" not in names:
                raise ValueError("Archive incomplete : manifeste ou base manquante.")

            try:
                manifest = json.loads(
                    archive.read("manifest.json").decode("utf-8")
                )
            except (UnicodeDecodeError, json.JSONDecodeError, RuntimeError) as exc:
                raise ValueError("Manifeste illisible.") from exc
            if not isinstance(manifest, dict) or manifest.get("format") != BACKUP_FORMAT:
                raise ValueError("Format de sauvegarde non reconnu.")
            try:
                format_version = int(manifest.get("format_version") or 0)
            except (TypeError, ValueError):
                format_version = 0
            if format_version < 1 or format_version > BACKUP_FORMAT_VERSION:
                raise ValueError(
                    "Version de format de sauvegarde non prise en charge."
                )
            try:
                schema_version = int(manifest.get("schema_version") or 0)
            except (TypeError, ValueError):
                schema_version = 0
            if schema_version < 1:
                raise ValueError("Version de schema absente du manifeste.")
            if schema_version > SCHEMA_VERSION:
                raise ValueError(
                    "Cette sauvegarde vient d'une version plus recente "
                    f"(schema {schema_version}, application {SCHEMA_VERSION}) : "
                    "mettez d'abord FabInventory a jour."
                )

            expected_hash = str(manifest.get("db_sha256") or "")
            if not expected_hash:
                raise ValueError("Empreinte SHA256 absente du manifeste.")
            digest = hashlib.sha256()
            try:
                with archive.open("fabinventory.db") as source, open(
                    db_path, "wb"
                ) as target:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(chunk)
                        target.write(chunk)
            except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                raise ValueError("Base de l'archive illisible.") from exc
            if digest.hexdigest() != expected_hash:
                raise ValueError(
                    "Empreinte SHA256 de la base incorrecte : archive corrompue."
                )

        try:
            connection = sqlite3.connect(db_path)
            try:
                check = connection.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                connection.close()
        except sqlite3.Error as exc:
            raise ValueError("La base de l'archive est illisible.") from exc
        if check != "ok":
            raise ValueError("La base de l'archive est corrompue (integrity_check).")

        # Le staging doit etre sur le meme volume que uploads/ : os.rename
        # echoue si /tmp et /data sont deux systemes de fichiers distincts.
        staging_parent = os.path.dirname(os.path.abspath(UPLOAD_FOLDER))
        os.makedirs(staging_parent, exist_ok=True)
        staging = tempfile.mkdtemp(
            prefix=".fabinventory-restore-", dir=staging_parent
        )
        with zipfile.ZipFile(zip_path) as archive:
            for name in names:
                if not name.startswith("uploads/"):
                    continue
                relative = name[len("uploads/") :]
                target_path = os.path.join(staging, *relative.split("/"))
                os.makedirs(os.path.dirname(target_path) or staging, exist_ok=True)
                try:
                    with archive.open(name) as source, open(
                        target_path, "wb"
                    ) as target:
                        shutil.copyfileobj(source, target, length=1024 * 1024)
                except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                    raise ValueError(
                        "Fichier d'upload illisible dans l'archive."
                    ) from exc
        return manifest, db_path, staging
    except Exception:
        if staging:
            shutil.rmtree(staging, ignore_errors=True)
        try:
            os.remove(db_path)
        except OSError:
            pass
        raise
    finally:
        try:
            os.remove(zip_path)
        except OSError:
            pass


def _swap_uploads(staging, safety):
    """Remplace le dossier d'uploads, en conservant l'ancien."""
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    os.rename(UPLOAD_FOLDER, safety)
    try:
        os.rename(staging, UPLOAD_FOLDER)
    except OSError:
        if not os.path.isdir(UPLOAD_FOLDER) and os.path.isdir(safety):
            os.rename(safety, UPLOAD_FOLDER)
        raise
    return safety


def _build_fleet_health(db, stale_days=30):
    """Agrege le dernier etat de chaque master sans charger tout l'historique."""
    rows = _fleet_latest_rows(db)
    cutoff = _stale_cutoff_iso(stale_days)
    entries = []
    disk_alerts = []
    warnings = []
    network_entries = []
    ip_map = defaultdict(list)
    mac_map = defaultdict(list)

    for row in rows:
        snapshot_id = row["snapshot_id"]
        disks = _load_json_list(row["disks_json"])
        network = _load_json_list(row["network_json"])
        scan_warnings = _load_json_list(row["warnings_json"])
        script_old = bool(snapshot_id) and _is_old_script_version(
            row["script_version"]
        )
        low_disks = []
        for disk in disks:
            metrics = _disk_metrics(disk)
            if _disk_is_low(metrics):
                label = disk.get("label") or disk.get("name") or "?"
                alert = {
                    "pc_name": row["pc_name"],
                    "master_id": row["id"],
                    "snapshot_id": snapshot_id,
                    "scan_date": row["scan_date"] or "",
                    "label": label,
                    "free": metrics["free"],
                    "size": metrics["size"],
                    "percent": metrics["percent"],
                }
                low_disks.append(alert)
                disk_alerts.append(alert)

        for message in scan_warnings:
            warnings.append({
                "pc_name": row["pc_name"],
                "master_id": row["id"],
                "snapshot_id": snapshot_id,
                "scan_date": row["scan_date"] or "",
                "message": message,
            })

        for item in network:
            if not isinstance(item, dict):
                continue
            entry = {
                "pc_name": row["pc_name"],
                "master_id": row["id"],
                "snapshot_id": snapshot_id,
                "scan_date": row["scan_date"] or "",
                "name": str(item.get("name") or "?"),
                "ip": str(item.get("ip") or "").strip(),
                "mac": str(item.get("mac") or "").strip(),
                "dhcp": str(item.get("dhcp") or "").strip(),
                "gateway": str(item.get("gateway") or "").strip(),
                "dns": str(item.get("dns") or "").strip(),
                "duplicate_ip": False,
                "duplicate_mac": False,
            }
            network_entries.append(entry)
            if entry["ip"] and not entry["ip"].startswith("127."):
                ip_map[entry["ip"]].append(entry)
            if entry["mac"] and not entry["mac"].startswith("00:00:00"):
                mac_map[entry["mac"]].append(entry)

        entries.append({
            "id": row["id"],
            "pc_name": row["pc_name"],
            "label": row["label"] or "",
            "snapshot_id": snapshot_id,
            "scan_date": row["scan_date"] or "",
            "scan_key": row["scan_key"] or "",
            "script_version": row["script_version"] or "",
            "scan_schema": row["scan_schema"] or 0,
            "script_old": script_old,
            "total_software": row["total_software"] or 0,
            "missing_scan": snapshot_id is None,
            "stale": (not snapshot_id) or (row["scan_key"] or "") < cutoff,
            "low_disks": low_disks,
            "warnings": scan_warnings,
            "network": network,
        })

    duplicate_ips = {key: value for key, value in ip_map.items() if len(value) > 1}
    duplicate_macs = {key: value for key, value in mac_map.items() if len(value) > 1}
    for entry in network_entries:
        entry["duplicate_ip"] = entry["ip"] in duplicate_ips
        entry["duplicate_mac"] = entry["mac"] in duplicate_macs

    for entry in entries:
        entry["has_low_disk"] = bool(entry["low_disks"])
        entry["has_warning"] = bool(entry["warnings"])
        entry["has_network_duplicate"] = any(
            item.get("ip") in duplicate_ips or item.get("mac") in duplicate_macs
            for item in entry["network"] if isinstance(item, dict)
        )

    return {
        "entries": entries,
        "network_entries": network_entries,
        "disk_alerts": disk_alerts,
        "warnings": warnings,
        "duplicate_ips": duplicate_ips,
        "duplicate_macs": duplicate_macs,
        "stale_days": stale_days,
        "cutoff": cutoff,
        "total": len(entries),
        "scanned": sum(1 for entry in entries if entry["snapshot_id"]),
        "missing_scan": sum(1 for entry in entries if entry["missing_scan"]),
        "stale": sum(1 for entry in entries if entry["stale"]),
        "old_script": sum(1 for entry in entries if entry["script_old"]),
        "disk_masters": len({entry["id"] for entry in entries if entry["low_disks"]}),
        "warning_masters": len({entry["id"] for entry in entries if entry["warnings"]}),
        "duplicate_ip_count": len(duplicate_ips),
        "duplicate_mac_count": len(duplicate_macs),
        "disk_free_go": DISK_ALERT_FREE_GO,
        "disk_free_pct": DISK_ALERT_FREE_PCT,
        "backup": _backup_status(db),
    }


def _script_sha256():
    """Empreinte du script servi, pour verification apres telechargement."""
    path = os.path.join(_DOWNLOADS_DIR, _SCRIPT_ASSET_NAME)
    try:
        with open(path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return ""


@app.route("/")
def index():
    db = get_db()
    _ensure_software_index_ready(db)
    masters = db.execute("""
        SELECT m.*,
            (SELECT COUNT(*) FROM snapshots WHERE master_id = m.id) as snap_count,
            ls.scan_date as last_scan,
            ls.total_software as last_total
        FROM masters m
        LEFT JOIN latest_snapshots ls ON ls.master_id = m.id
        WHERE m.workflow_type = 'inventory'
        ORDER BY m.pc_name
    """).fetchall()
    prep_summary = db.execute(
        """
        SELECT
            COUNT(*) AS prep_masters,
            (SELECT COUNT(*) FROM roadmap_items) AS prep_items,
            (SELECT COUNT(*) FROM roadmap_items WHERE is_done = 0) AS prep_pending
        FROM masters
        WHERE workflow_type = 'preparation'
        """
    ).fetchone()
    return render_template(
        "index.html",
        masters=masters,
        prep_summary=prep_summary,
        script_sha256=_script_sha256(),
        import_report=session.pop("last_import_report", None),
    )


@app.route("/sante")
@admin_required
def fleet_health():
    db = get_db()
    return render_template("health.html", health=_build_fleet_health(db))


@app.route("/reseau")
@admin_required
def network_registry():
    db = get_db()
    return render_template("network_registry.html", health=_build_fleet_health(db))


@app.route("/rapports")
@admin_required
def parc_reports():
    db = get_db()
    versions = _parc_version_rows(db)
    licences = _parc_licence_rows(db)
    importants = _parc_important_rows(db)
    return render_template(
        "parc_reports.html",
        versions=versions,
        licences=licences,
        importants=importants,
        summary=_parc_report_summary(versions, licences, importants),
    )


@app.route("/rapports/export/licences.csv")
@admin_required
def parc_reports_licences_csv():
    db = get_db()
    data = [
        [
            row["master_id"],
            row["pc_name"],
            row["software_name"],
            row["license_type"],
            "non" if row["license_type"] else "oui",
            row["note"],
        ]
        for row in _parc_licence_flag_rows(db)
    ]
    return _csv_response(
        data,
        [
            "master_id",
            "master",
            "logiciel",
            "type_licence",
            "information_manquante",
            "note",
        ],
        "FabInventory-Licences.csv",
    )


@app.route("/rapports/export/importants.csv")
@admin_required
def parc_reports_importants_csv():
    db = get_db()
    data = []
    for software in _parc_important_rows(db):
        for master in software["masters"]:
            # Une ligne par version installee sur le poste, vide si aucune.
            for version in master["versions"] or [""]:
                data.append(
                    [
                        master["id"],
                        master["pc_name"],
                        software["software_name"],
                        version,
                        master["category"],
                        "; ".join(software["notes"]),
                        "oui" if software["licensed"] else "non",
                        "" if software["license_label"] == "—" else software["license_label"],
                    ]
                )
    return _csv_response(
        data,
        [
            "master_id",
            "master",
            "logiciel",
            "version",
            "categorie",
            "note",
            "sous_licence",
            "type_licence",
        ],
        "FabInventory-Logiciels-Importants.csv",
    )


@app.route("/rapports/export/importants/checklist")
@admin_required
def parc_reports_importants_checklist():
    """Checklist imprimable des logiciels importants de tout le parc."""
    db = get_db()
    return render_template(
        "parc_importants_checklist.html",
        importants=_parc_important_rows(db),
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
    )


@app.route("/rapports/export/importants/pdf")
@admin_required
def parc_reports_importants_pdf():
    """Memes lignes que la checklist du parc, en PDF genere cote serveur."""
    db = get_db()
    content = build_parc_checklist_pdf(
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
        importants=_parc_important_rows(db),
    )
    return _pdf_response(content, "FabInventory-Logiciels-Importants.pdf")


@app.route("/download/master-script")
def download_master_script():
    script_path = os.path.join(_DOWNLOADS_DIR, _SCRIPT_ASSET_NAME)

    if not os.path.isfile(script_path):
        flash("Script d'inventaire introuvable sur le serveur", "error")
        return redirect(url_for("index"))

    return send_from_directory(
        _DOWNLOADS_DIR,
        _SCRIPT_ASSET_NAME,
        as_attachment=True,
        download_name="FabInventory-Inventaire-Master.ps1",
    )


@app.route("/download/master-launcher")
def download_master_launcher():
    launcher_path = os.path.join(_DOWNLOADS_DIR, _LAUNCHER_ASSET_NAME)

    if not os.path.isfile(launcher_path):
        flash("Lanceur d'inventaire introuvable sur le serveur", "error")
        return redirect(url_for("index"))

    return send_from_directory(
        _DOWNLOADS_DIR,
        _LAUNCHER_ASSET_NAME,
        as_attachment=True,
        download_name="FabInventory-Lancer-Inventaire-Master.bat",
    )


@app.route("/download/master-bundle")
def download_master_bundle():
    files_to_pack = [_SCRIPT_ASSET_NAME, _LAUNCHER_ASSET_NAME]

    missing = [
        name
        for name in files_to_pack
        if not os.path.isfile(os.path.join(_DOWNLOADS_DIR, name))
    ]
    if missing:
        flash("Pack d'inventaire incomplet sur le serveur", "error")
        return redirect(url_for("index"))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in files_to_pack:
            zf.write(os.path.join(_DOWNLOADS_DIR, name), arcname=name)

    buffer.seek(0)
    return app.response_class(
        buffer.getvalue(),
        mimetype="application/zip",
        headers={
            "Content-Disposition": "attachment; filename=FabInventory-Snapshot-Pack.zip"
        },
    )


# ─── IMPORT : IDENTITE, APERCU ET RAPPORT DE FUSION ──────────────────────────
# Le nom du fichier (`pcName`) ne suffit pas a identifier un poste : un fichier
# d'un autre poste, ou d'un poste reimage, ecraserait le dernier scan du mauvais
# master. La serie du dernier scan est donc comparee avant toute ecriture. Le
# fabricant et le domaine sont signales mais ne bloquent pas (poste renomme,
# changement de domaine) ; une serie connue et differente designe une autre
# machine et exige une confirmation explicite « poste reimagine ».

IMPORT_STATUS_LABELS = {
    "new": ("Créé", "success"),
    "update": ("Mis à jour", "primary"),
    "duplicate": ("Ignoré (identique)", "secondary"),
    "conflict": ("Refusé (identité)", "danger"),
    "invalid": ("Refusé (format)", "warning"),
}


def _pending_upload_file(token):
    safe_token = re.sub(r"[^a-zA-Z0-9_-]", "", token)
    return os.path.join(UPLOAD_FOLDER, f"pending_upload_{safe_token}.json")


def _identity_text(value):
    """Comparaison d'identite tolerante : casse, espaces et separateurs ignores."""
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _last_scan_identity(db, master_id):
    """Identite materielle du dernier scan d'un master, ou None."""
    row = db.execute(
        """
        SELECT scan_date, num_serie, fabricant, domaine
        FROM latest_snapshots
        WHERE master_id = ?
        """,
        (master_id,),
    ).fetchone()
    if not row:
        return None
    return {
        "scan_date": row["scan_date"] or "",
        "num_serie": str(row["num_serie"] or "").strip(),
        "fabricant": str(row["fabricant"] or "").strip(),
        "domaine": str(row["domaine"] or "").strip(),
    }


def _identity_conflicts(last_identity, sys_info):
    """Ecarts entre le dernier scan et le fichier, avec blocage sur la serie.

    Une valeur absente d'un cote (ancien scan sans numero de serie) ne prouve
    rien : elle n'est jamais traitee comme un ecart.
    """
    result = {"blocking": False, "differences": [], "summary": ""}
    if not last_identity:
        return result

    incoming = {
        "num_serie": str(sys_info.get("num_serie") or "").strip(),
        "fabricant": str(sys_info.get("fabricant") or "").strip(),
        "domaine": str(sys_info.get("domaine") or "").strip(),
    }
    labels = {
        "num_serie": "Numero de serie",
        "fabricant": "Fabricant",
        "domaine": "Domaine",
    }
    for key, label in labels.items():
        old_value = last_identity[key]
        new_value = incoming[key]
        if not old_value or not new_value:
            continue
        if _identity_text(old_value) != _identity_text(new_value):
            result["differences"].append(
                {"field": key, "label": label, "old": old_value, "new": new_value}
            )

    serial = next(
        (item for item in result["differences"] if item["field"] == "num_serie"),
        None,
    )
    result["blocking"] = serial is not None
    if serial:
        result["summary"] = f"serie {serial['old']} -> {serial['new']}"
    elif result["differences"]:
        result["summary"] = ", ".join(
            f"{item['label'].lower()} {item['old']} -> {item['new']}"
            for item in result["differences"]
        )
    return result


def _prepare_upload_entry(filename, html_content):
    """Donnees d'un fichier parsees et normalisees, sans aucune ecriture."""
    data = parse_inventory_html(html_content)
    if not data:
        return {
            "filename": filename,
            "status": "invalid",
            "message": "pas de donnees d'inventaire v3 detectees",
            "pc_name": "",
            "software_count": 0,
            "warnings": [],
        }

    pc_name = str(data.get("pcName") or "Inconnu").strip() or "Inconnu"
    raw_software = data.get("software")
    software = raw_software if isinstance(raw_software, list) else []
    scan_date = data.get("date") or datetime.now().strftime("%d/%m/%Y %H:%M")
    sys_info = extract_system_info(html_content, data)
    disks, network = extract_disks_network(html_content, data)
    services = extract_services(data)
    metadata = _scan_metadata(data)
    return {
        "filename": filename,
        "status": "pending",
        "pc_name": pc_name,
        "pc_key": _master_key(pc_name),
        "scan_date": scan_date,
        "scan_date_iso": _parse_scan_date_iso(scan_date)
        or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "software": software,
        "software_count": len(software),
        "sys_info": sys_info,
        "disks": disks,
        "network": network,
        "services": services,
        "metadata": metadata,
        "warnings": metadata.get("warnings") or [],
        "content_hash": _snapshot_content_hash(
            pc_name, scan_date, software, sys_info, disks, network, services
        ),
    }


def _resolve_upload_item(db, entry, index, reimaged=False, batch=None):
    """Statut d'un fichier sur l'etat courant de la base, sans ecriture.

    Source unique de verite, rejouee a l'apercu puis juste avant l'ecriture :
    une base modifiee entre les deux ne peut donc ni contourner la comparaison
    d'identite ni creer un doublon.

    `batch` associe la cle d'un poste a l'empreinte du premier scan du lot :
    le second scan du meme poste vise le master cree par le premier au lieu
    d'annoncer une creation concurrente.
    """
    item = {
        "index": index,
        "filename": entry["filename"],
        "status": entry["status"],
        "message": entry.get("message", ""),
        "pc_name": entry.get("pc_name", ""),
        "scan_date": entry.get("scan_date", ""),
        "software_count": entry.get("software_count", 0),
        "warnings": entry.get("warnings", []),
        "master_id": None,
        "master_name": "",
        "identity": None,
        "reimaged": False,
    }
    if entry["status"] == "invalid":
        return item

    master = db.execute(
        "SELECT id, pc_name FROM masters "
        "WHERE pc_name_key = ? AND workflow_type = 'inventory'",
        (entry["pc_key"],),
    ).fetchone()
    if not master:
        if batch is not None and entry["pc_key"] in batch:
            item["status"] = (
                "duplicate"
                if batch[entry["pc_key"]] == entry["content_hash"]
                else "update"
            )
            item["master_name"] = f"{entry['pc_name']} (créé dans ce lot)"
            return item
        item["status"] = "new"
        item["master_name"] = entry["pc_name"]
        return item

    item["master_id"] = master["id"]
    item["master_name"] = master["pc_name"]
    last_identity = _last_scan_identity(db, master["id"])
    conflicts = _identity_conflicts(last_identity, entry["sys_info"])
    item["identity"] = {"last": last_identity, **conflicts}

    latest = db.execute(
        "SELECT content_hash FROM latest_snapshots WHERE master_id = ?",
        (master["id"],),
    ).fetchone()
    if latest and latest["content_hash"] and latest["content_hash"] == entry["content_hash"]:
        item["status"] = "duplicate"
    elif conflicts["blocking"] and not reimaged:
        item["status"] = "conflict"
        item["message"] = (
            f"identite differente du dernier scan ({conflicts['summary']})"
        )
    else:
        item["status"] = "update"
        item["reimaged"] = conflicts["blocking"]
    return item


def _plan_upload(db, entries, reimaged=()):
    """Plan d'import, sans ecriture, etabli par la resolution unique.

    `reimaged` contient les index de fichiers que l'utilisateur a explicitement
    confirmes comme postes reimagines : leur ecart de serie est alors accepte et
    le fichier est traite comme une mise a jour du master existant.
    """
    reimaged = set(reimaged or ())
    batch = {}
    plan = []
    for index, entry in enumerate(entries):
        item = _resolve_upload_item(
            db, entry, index, reimaged=index in reimaged, batch=batch
        )
        if item["status"] == "new":
            batch[entry["pc_key"]] = entry["content_hash"]
        plan.append(item)
    return plan


def _plan_totals(plan):
    counts = {status: 0 for status in IMPORT_STATUS_LABELS}
    for item in plan:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return counts


def _import_upload_plan(db, entries, plan):
    """Execute un plan d'import et retourne les compteurs du rapport de fusion.

    Chaque fichier est re-resolu juste avant l'ecriture : les statuts et les
    compteurs du rapport decrivent ce qui a reellement ete fait, pas l'apercu.
    """
    counts = {
        "created": 0,
        "updated": 0,
        "duplicates": 0,
        "conflicts": 0,
        "invalid": 0,
        "snapshots": 0,
    }
    count_keys = {
        "new": "created",
        "update": "updated",
        "duplicate": "duplicates",
        "conflict": "conflicts",
        "invalid": "invalid",
    }
    for item in plan:
        entry = entries[item["index"]]
        item.update(
            _resolve_upload_item(
                db, entry, item["index"], reimaged=item.get("reimaged", False)
            )
        )
        status = item["status"]
        if status not in ("new", "update"):
            counts[count_keys[status]] += 1
            continue

        if status == "new":
            item["master_id"] = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES (?, ?, 'inventory')",
                (entry["pc_name"], entry["pc_key"]),
            ).lastrowid
            counts["created"] += 1
        else:
            counts["updated"] += 1

        _insert_snapshot(
            db,
            item["master_id"],
            entry["scan_date"],
            entry["scan_date_iso"],
            entry["content_hash"],
            entry["software"],
            entry["sys_info"],
            entry["disks"],
            entry["network"],
            entry["services"],
            entry["metadata"],
        )
        db.commit()
        counts["snapshots"] += 1

    _audit(
        db,
        "import",
        "parc",
        None,
        f"{counts['snapshots']} snapshot(s)",
        (
            f"{counts['created']} master(s) créé(s), {counts['updated']} mis à jour, "
            f"{counts['duplicates']} doublon(s) ignoré(s), "
            f"{counts['conflicts']} refusé(s), {counts['invalid']} illisible(s)"
        ),
    )
    db.commit()
    _invalidate_counts_cache()
    return counts


def _import_report(counts, plan, max_items=10):
    """Rapport de fusion compact, conserve en session pour la page suivante."""
    details = [
        {
            "filename": item["filename"],
            "pc_name": item["pc_name"],
            "status": item["status"],
            "label": IMPORT_STATUS_LABELS.get(item["status"], (item["status"], ""))[0],
            "tone": IMPORT_STATUS_LABELS.get(item["status"], ("", "secondary"))[1],
            "message": item["message"],
        }
        for item in plan[:max_items]
    ]
    return {
        "counts": counts,
        "items": details,
        "total_items": len(plan),
        "truncated": len(plan) > len(details),
    }


def _flash_import_result(plan, counts):
    """Resume lisible d'un import, avec le detail des fichiers refuses."""
    if counts["snapshots"]:
        resume = (
            f"Import terminé : {counts['created']} master(s) créé(s), "
            f"{counts['updated']} mis à jour, "
            f"{counts['duplicates']} identique(s) ignoré(s)"
        )
        if counts["conflicts"]:
            resume += f", {counts['conflicts']} refusé(s) pour identité"
        if counts["invalid"]:
            resume += f", {counts['invalid']} illisible(s)"
        flash(resume, "success")
    elif counts["conflicts"] or counts["invalid"]:
        flash("Aucun inventaire importé : voir le détail des fichiers refusés.", "error")
    elif counts["duplicates"]:
        flash(
            f"{counts['duplicates']} fichier(s) identique(s) déjà importé(s), "
            "aucun doublon créé",
            "info",
        )

    for item in plan:
        if item["status"] == "conflict":
            flash(
                f"Fichier {item['filename']} : {item['message']}. "
                f"Utilisez « Mettre à jour » sur la fiche de {item['master_name']} "
                "s'il s'agit d'un poste réimaginé.",
                "error",
            )
        elif item["status"] == "invalid":
            flash(f"Fichier {item['filename']} : {item['message']}", "warning")


@app.route("/upload", methods=["GET", "POST"])
def upload():
    if request.method == "POST":
        confirm_token = (request.form.get("confirm_token") or "").strip()
        if confirm_token:
            return _confirm_upload(confirm_token)

        entries = []
        for f in request.files.getlist("file"):
            if not f.filename or not f.filename.lower().endswith(".html"):
                continue
            entries.append(
                _prepare_upload_entry(
                    f.filename, f.read().decode("utf-8", errors="ignore")
                )
            )

        if not entries:
            flash("Aucun fichier HTML d'inventaire selectionne", "error")
            return redirect(request.url)

        db = get_db()
        if request.form.get("preview") == "1":
            plan = _plan_upload(db, entries)
            token = secrets.token_hex(16)
            try:
                with open(_pending_upload_file(token), "w", encoding="utf-8") as handle:
                    json.dump({"entries": entries}, handle, ensure_ascii=False)
            except OSError:
                flash("Impossible de conserver l'aperçu. Relancez l'import.", "error")
                return redirect(url_for("upload"))
            _cleanup_pending_updates()
            return render_template(
                "upload_preview.html",
                plan=plan,
                totals=_plan_totals(plan),
                conflicts=[item for item in plan if item["status"] == "conflict"],
                confirm_token=token,
                status_labels=IMPORT_STATUS_LABELS,
            )

        plan = _plan_upload(db, entries)
        counts = _import_upload_plan(db, entries, plan)
        session["last_import_report"] = _import_report(counts, plan)
        _flash_import_result(plan, counts)
        return redirect(url_for("index"))

    return render_template("upload.html")


def _confirm_upload(confirm_token):
    """Valide un aperçu : recalcule le plan sur l'etat courant puis importe."""
    pending_path = _pending_upload_file(confirm_token)
    if not os.path.isfile(pending_path):
        flash("Aperçu expiré. Relancez l'analyse des fichiers.", "error")
        return redirect(url_for("upload"))

    try:
        with open(pending_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        flash("Aperçu invalide. Relancez l'analyse des fichiers.", "error")
        return redirect(url_for("upload"))

    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list) or not entries:
        flash("Aperçu vide ou invalide. Relancez l'analyse des fichiers.", "error")
        return redirect(url_for("upload"))

    reimaged = {
        int(value)
        for value in request.form.getlist("reimaged")
        if str(value).isdigit() and int(value) < len(entries)
    }
    db = get_db()
    plan = _plan_upload(db, entries, reimaged)
    counts = _import_upload_plan(db, entries, plan)

    try:
        os.remove(pending_path)
    except OSError:
        pass

    session["last_import_report"] = _import_report(counts, plan)
    _flash_import_result(plan, counts)
    return redirect(url_for("index"))


@app.route("/master/new", methods=["GET", "POST"])
@admin_required
def master_new():
    db = get_db()
    minimal_pack = db.execute(
        """
        SELECT id, software_name, install_url, note_text, note, is_licensed, license_type
        FROM roadmap_minimal_pack
        ORDER BY software_name
        """
    ).fetchall()
    software_choices = _inventory_software_choices(db)
    preparation_lists = _preparation_list_rows(db)

    if request.method == "GET":
        return render_template(
            "master_new.html",
            minimal_pack=minimal_pack,
            software_choices=software_choices,
            preparation_lists=preparation_lists,
        )

    pc_name = request.form.get("pc_name", "").strip()
    label = request.form.get("label", "").strip()
    notes = request.form.get("notes", "").strip()
    use_minimal_pack = request.form.get("use_minimal_pack") == "1"

    if not pc_name:
        flash("Le nom du master est obligatoire", "error")
        return render_template(
            "master_new.html",
            minimal_pack=minimal_pack,
            software_choices=software_choices,
            preparation_lists=preparation_lists,
        )

    pc_key = _master_key(pc_name)
    existing = db.execute(
        "SELECT id FROM masters WHERE pc_name_key = ? AND workflow_type = 'preparation'",
        (pc_key,),
    ).fetchone()
    if existing:
        flash("Un master avec ce nom existe deja", "error")
        return render_template(
            "master_new.html",
            minimal_pack=minimal_pack,
            software_choices=software_choices,
            preparation_lists=preparation_lists,
        )

    cur = db.execute(
        "INSERT INTO masters (pc_name, pc_name_key, label, notes, workflow_type) "
        "VALUES (?, ?, ?, ?, 'preparation')",
        (pc_name, pc_key, label, notes),
    )
    master_id = cur.lastrowid

    # Selection depuis l'inventaire analyse : seuls les noms connus au dernier
    # scan (ou ajoutes a la main) sont repris, sans creer de doublon.
    known_software = {choice["name"] for choice in software_choices}
    for raw_name in request.form.getlist("inventory_software[]"):
        software_name = str(raw_name or "").strip()
        if software_name not in known_software:
            continue
        db.execute(
            """
            INSERT OR IGNORE INTO roadmap_items
            (master_id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source)
            VALUES (?, ?, '', '', '', 0, '', 0, 'inventory')
            """,
            (master_id, software_name),
        )

    custom_items_raw = request.form.getlist("roadmap_software[]")
    custom_urls_raw = request.form.getlist("roadmap_install_url[]")
    custom_notes_raw = request.form.getlist("roadmap_note[]")
    custom_licensed_raw = request.form.getlist("roadmap_is_licensed[]")
    custom_license_type_raw = request.form.getlist("roadmap_license_type[]")
    max_len = max(
        len(custom_items_raw),
        len(custom_urls_raw),
        len(custom_notes_raw),
        len(custom_licensed_raw),
        len(custom_license_type_raw),
    ) if (custom_items_raw or custom_urls_raw or custom_notes_raw or custom_licensed_raw or custom_license_type_raw) else 0
    for idx in range(max_len):
        sw_name = (custom_items_raw[idx] if idx < len(custom_items_raw) else "").strip()
        sw_url = (custom_urls_raw[idx] if idx < len(custom_urls_raw) else "").strip()
        sw_note = (custom_notes_raw[idx] if idx < len(custom_notes_raw) else "").strip()
        sw_licensed = (custom_licensed_raw[idx] if idx < len(custom_licensed_raw) else "0").strip() == "1"
        sw_license_type = (custom_license_type_raw[idx] if idx < len(custom_license_type_raw) else "").strip()
        if not sw_name:
            continue
        db.execute(
            """
            INSERT OR IGNORE INTO roadmap_items
            (master_id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'custom')
            """,
            (master_id, sw_name, sw_url, sw_note, sw_note, 1 if sw_licensed else 0, sw_license_type),
        )

    for raw_list_id in request.form.getlist("preparation_list_ids[]"):
        if not str(raw_list_id).isdigit():
            continue
        _apply_preparation_list(db, int(raw_list_id), master_id)

    if use_minimal_pack:
        _apply_minimal_pack_to_master(db, master_id)

    _audit(
        db,
        "master_create",
        "master",
        master_id,
        pc_name,
        "Liste de préparation créée",
    )
    db.commit()
    _invalidate_counts_cache()
    flash("Liste de preparation creee pour ce master cible", "success")
    return redirect(url_for("master_roadmap", master_id=master_id))


@app.route("/roadmaps")
def roadmaps_index():
    db = get_db()
    masters = db.execute(
        """
        SELECT
            m.id,
            m.pc_name,
            m.label,
            (SELECT COUNT(*) FROM roadmap_items ri WHERE ri.master_id = m.id) AS roadmap_total,
            (SELECT COUNT(*) FROM roadmap_items ri WHERE ri.master_id = m.id AND ri.is_done = 1) AS roadmap_done
        FROM masters m
        WHERE m.workflow_type = 'preparation'
        ORDER BY m.pc_name
        """
    ).fetchall()
    return render_template("roadmaps.html", masters=masters)


@app.route("/master/<int:master_id>")
def master_detail(master_id):
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master inventorie introuvable", "error")
        return redirect(url_for("index"))

    # La note libre peut contenir un mot de passe ou un code d'acces :
    # elle reste reservee aux profils qui ont la case « données sensibles ».
    sensible = _voir_sensible()
    if not sensible:
        master = dict(master)
        master["notes"] = ""

    snapshots = db.execute(
        """
        SELECT s.*, k.scan_key
        FROM snapshots s
        JOIN snapshot_keys k ON k.id = s.id
        WHERE s.master_id = ?
        ORDER BY k.scan_key DESC, s.id DESC
        """,
        (master_id,),
    ).fetchall()

    # Get latest snapshot software. On renormalise la categorie pour que le
    # tableau et l'index utilisent la meme regle, y compris sur les anciens
    # snapshots qui n'ont pas de champ `cat`.
    latest = snapshots[0] if snapshots else None
    latest_script_old = bool(latest) and _is_old_script_version(latest["script_version"])
    latest_warnings = _load_json_list(latest["warnings_json"]) if latest else []
    software = json.loads(latest["software_json"]) if latest else []
    category_overrides = _catalog_category_overrides(db)
    for item in software:
        if isinstance(item, dict):
            item["cat"] = _normalize_software_fields(
                item, category_overrides
            )[4]

    # Logiciels declares a la main : ils completent la fiche sans modifier le
    # scan. Un nom deja collecte n'est pas duplique dans le tableau.
    manual_software = _manual_software_rows(db, master_id)
    present_keys = {
        _software_comparison_key(item.get("n", ""))
        for item in software
        if isinstance(item, dict)
    }
    # Une seule ligne par logiciel dans le tableau comme dans la carte des
    # ajouts manuels : une variante d'un logiciel deja collecte ou deja
    # ajoutee a la main reste en base mais n'est plus affichee en double.
    manual_software_affiches = []
    for row in manual_software:
        key = _software_comparison_key(row["software_name"])
        if not key or key in present_keys:
            continue
        present_keys.add(key)
        manual_software_affiches.append(row)
        software.append(
            {
                "n": row["software_name"],
                "v": row["software_version"],
                "e": row["software_editor"],
                "d": "",
                "s": 0,
                "src": "Manuel",
                "cat": row["software_category"]
                if row["software_category"] in MANUAL_SOFTWARE_CATEGORIES
                else "main",
                "manual_id": row["id"],
            }
        )

    _attach_software_icons(db, software)

    # Get flags
    flags = {}
    for row in db.execute("SELECT * FROM software_flags WHERE master_id = ?", (master_id,)).fetchall():
        flags[row["software_name"]] = {
            "important": row["is_important"],
            # La note peut contenir une cle ou un numero de contrat : elle
            # n'est exposee qu'aux profils qui ont la case « données sensibles ».
            "note": row["note"] if sensible else "",
            "is_licensed": row["is_licensed"],
            # Le type peut reveler la nature du secret (mot de passe,
            # numero de contrat) : il reste reserve aux profils autorises.
            "license_type": row["license_type"] if sensible else "",
        }

    if not sensible:
        manual_software_affiches = [
            {**dict(item), "note": ""} for item in manual_software_affiches
        ]

    followups = _active_followups(db, master_id)
    return render_template("master.html", master=master, snapshots=snapshots,
                           software=software, flags=flags, latest=latest,
                           latest_warnings=latest_warnings, followups=followups,
                           followup_counts=_followup_counts(followups),
                           latest_script_old=latest_script_old,
                           manual_software=manual_software_affiches,
                           sensible=sensible)


@app.route("/master/<int:master_id>/software/manual/add", methods=["POST"])
def master_software_manual_add(master_id):
    """Ajoute ou met a jour un logiciel declare a la main sur un master."""
    db = get_db()
    master = db.execute(
        "SELECT id, pc_name FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master inventorie introuvable", "error")
        return redirect(url_for("index"))

    name = request.form.get("software_name", "").strip()
    version = request.form.get("software_version", "").strip()
    editor = request.form.get("software_editor", "").strip()
    category = request.form.get("software_category", "main").strip().lower()
    note = request.form.get("note", "").strip()
    if category not in MANUAL_SOFTWARE_CATEGORIES:
        category = "main"

    if not name:
        flash("Le nom du logiciel est obligatoire", "error")
        return redirect(url_for("master_detail", master_id=master_id))

    name_key = _software_comparison_key(name)
    existing = None
    for row in db.execute(
        "SELECT id, software_name FROM software_manual WHERE master_id = ?",
        (master_id,),
    ).fetchall():
        if _software_comparison_key(row["software_name"]) == name_key:
            existing = row
            break
    if existing:
        db.execute(
            """
            UPDATE software_manual
            SET software_version = ?, software_editor = ?, software_category = ?,
                note = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (version, editor, category, note, existing["id"]),
        )
        summary = "Logiciel ajoute a la main mis a jour"
    else:
        scanned_rows = db.execute(
            """
            SELECT software_name FROM software_index
            WHERE master_id = ?
              AND snapshot_id = (SELECT id FROM latest_snapshots WHERE master_id = ?)
            """,
            (master_id, master_id),
        ).fetchall()
        scanned = any(
            _software_comparison_key(row["software_name"]) == name_key
            for row in scanned_rows
        )
        if scanned:
            flash(f"{name} figure deja dans le dernier scan de ce master", "info")
            return redirect(url_for("master_detail", master_id=master_id))
        db.execute(
            """
            INSERT INTO software_manual
            (master_id, software_name, software_version, software_editor, software_category, note)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (master_id, name, version, editor, category, note),
        )
        summary = "Logiciel ajoute a la main"

    _audit(db, "software_manual_add", "master", master_id, name, summary)
    db.commit()
    flash(f"{name} ajoute a la liste du master", "success")
    return redirect(url_for("master_detail", master_id=master_id))


@app.route("/master/<int:master_id>/software/manual/<int:item_id>/delete", methods=["POST"])
def master_software_manual_delete(master_id, item_id):
    db = get_db()
    item = db.execute(
        "SELECT software_name FROM software_manual WHERE id = ? AND master_id = ?",
        (item_id, master_id),
    ).fetchone()
    if not item:
        flash("Logiciel ajoute a la main introuvable", "error")
        return redirect(url_for("master_detail", master_id=master_id))
    db.execute("DELETE FROM software_manual WHERE id = ?", (item_id,))
    _audit(
        db,
        "software_manual_delete",
        "master",
        master_id,
        item["software_name"],
        "Logiciel ajoute a la main retire",
    )
    db.commit()
    flash(f"{item['software_name']} retire de la liste du master", "success")
    return redirect(url_for("master_detail", master_id=master_id))


@app.route("/master/<int:master_id>/absences", methods=["GET", "POST"])
def master_followups(master_id):
    """File ponctuelle des absences suivies pour un master."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master inventorie introuvable", "error")
        return redirect(url_for("index"))

    show_metadata = _voir_sensible()
    filters = _checklist_filters(request.args if show_metadata else {})
    back_args = {
        key: filters[key]
        for key in ("license", "category", "note")
        if show_metadata and filters[key] != "all"
    }

    if request.method == "POST":
        selected_ids = []
        for raw in request.form.getlist("followup_ids"):
            try:
                selected_ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        selected_ids = list(dict.fromkeys(selected_ids))

        if selected_ids:
            # Enregistrement global : chaque ligne cochee porte son propre
            # statut, les lignes non cochees ne sont pas touchees.
            active = {
                row["id"]: row
                for row in db.execute(
                    "SELECT id, software_name FROM software_followups "
                    "WHERE master_id = ? AND status <> 'resolved'",
                    (master_id,),
                ).fetchall()
            }
            saved = 0
            ignored = 0
            for followup_id in selected_ids:
                followup = active.get(followup_id)
                status = request.form.get(
                    f"status_{followup_id}", ""
                ).strip()
                if not followup or status not in FOLLOWUP_STATUSES:
                    ignored += 1
                    continue
                _set_followup_status(db, followup_id, status)
                _audit(
                    db,
                    "followup",
                    "master",
                    master_id,
                    followup["software_name"],
                    f"Décision : {FOLLOWUP_STATUS_LABELS.get(status, status)}",
                )
                saved += 1
            db.commit()
            if saved:
                message = f"{saved} décision(s) enregistrée(s)"
                if ignored:
                    message += f" ; {ignored} ligne(s) ignorée(s)"
                flash(message, "success")
            else:
                flash("Aucune décision d'absence valide à enregistrer", "error")
            return redirect(
                url_for("master_followups", master_id=master_id, **back_args)
            )

        # Compatibilite : ancien formulaire a une seule decision.
        followup_id = request.form.get("followup_id", type=int)
        status = request.form.get("status", "").strip()
        followup = db.execute(
            "SELECT id, software_name FROM software_followups "
            "WHERE id = ? AND master_id = ? AND status <> 'resolved'",
            (followup_id, master_id),
        ).fetchone()
        if not followup or status not in FOLLOWUP_STATUSES:
            flash("Décision d'absence invalide", "error")
        else:
            _set_followup_status(db, followup["id"], status)
            _audit(
                db,
                "followup",
                "master",
                master_id,
                followup["software_name"],
                f"Décision : {FOLLOWUP_STATUS_LABELS.get(status, status)}",
            )
            db.commit()
            flash("Décision enregistrée", "success")
        return redirect(
            url_for("master_followups", master_id=master_id, **back_args)
        )

    followups = _active_followups(db, master_id)
    filters_summary = ""
    if show_metadata:
        followups = _filter_checklist_rows(followups, filters)
        filters_summary = _checklist_filter_summary(filters)
    return render_template(
        "master_followups.html",
        master=master,
        followups=followups,
        counts=_followup_counts(followups),
        status_labels=FOLLOWUP_STATUS_LABELS,
        show_metadata=show_metadata,
        filters=filters,
        filters_summary=filters_summary,
        license_labels=CHECKLIST_LICENSE_LABELS,
        license_type_labels=LICENSE_TYPE_LABELS,
        category_labels=CHECKLIST_CATEGORY_LABELS,
        note_labels=CHECKLIST_NOTE_LABELS,
        back_url=url_for(
            "master_followups", master_id=master_id, **back_args
        ),
        history_url=url_for("master_history", master_id=master_id),
    )


@app.route("/master/<int:master_id>/evolution")
def master_evolution(master_id):
    """Compare deux scans d'un meme poste, sans Nouvelle collecte Windows."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master inventorie introuvable", "error")
        return redirect(url_for("index"))

    snapshots = db.execute(
        """
        SELECT s.*, k.scan_key
        FROM snapshots s
        JOIN snapshot_keys k ON k.id = s.id
        WHERE s.master_id = ?
        ORDER BY k.scan_key DESC, s.id DESC
        """,
        (master_id,),
    ).fetchall()

    by_id = {snapshot["id"]: snapshot for snapshot in snapshots}
    to_id = request.args.get("to", type=int) or (snapshots[0]["id"] if snapshots else None)
    from_id = request.args.get("from", type=int) or (snapshots[1]["id"] if len(snapshots) > 1 else None)
    from_snapshot = by_id.get(from_id)
    to_snapshot = by_id.get(to_id)
    if from_snapshot is None or to_snapshot is None or from_snapshot["id"] == to_snapshot["id"]:
        from_snapshot = snapshots[1] if len(snapshots) > 1 else None
        to_snapshot = snapshots[0] if snapshots else None

    changes = None
    show_network = _voir_sensible()
    if from_snapshot is not None and to_snapshot is not None:
        changes = _build_inventory_changes(from_snapshot, to_snapshot)
        if not show_network:
            # La comparaison logicielle reste publique, mais un visiteur
            # anonyme ne doit voir ni le numero de serie ni les coordonnees
            # reseau (IP, MAC, passerelle, DNS).
            changes["system"] = [
                row
                for row in changes["system"]
                if row.get("label") != "Numero serie"
            ]
            changes["network"] = []

    return render_template(
        "master_evolution.html",
        master=master,
        snapshots=snapshots,
        from_snapshot=from_snapshot,
        to_snapshot=to_snapshot,
        old_meta=_snapshot_meta(from_snapshot),
        new_meta=_snapshot_meta(to_snapshot),
        changes=changes,
        show_network=show_network,
    )


def _master_export_rows(db, master_id):
    """Lignes de l'export d'un master, scan et ajouts manuels sans doublon."""
    rows = db.execute("""
        SELECT 
            si.software_name,
            si.software_version,
            si.software_editor,
            si.software_source,
            si.software_category,
            sf.is_important,
            sf.note,
            sf.is_licensed,
            sf.license_type,
            s.scan_date as scan_date
        FROM software_index si
        LEFT JOIN software_flags sf ON sf.master_id = ? AND sf.software_name = si.software_name
        LEFT JOIN snapshots s ON s.id = si.snapshot_id
        WHERE si.master_id = ?
          AND si.snapshot_id = (
              SELECT id FROM latest_snapshots WHERE master_id = ?
          )
        ORDER BY si.software_name ASC
    """, (master_id, master_id, master_id)).fetchall()
    manual_rows = db.execute(
        """
        SELECT
            sm.software_name,
            sm.software_version,
            sm.software_editor,
            sm.software_category,
            sm.note AS manual_note,
            sf.is_important,
            sf.note AS flag_note,
            sf.is_licensed,
            sf.license_type
        FROM software_manual sm
        LEFT JOIN software_flags sf
            ON sf.master_id = sm.master_id AND sf.software_name = sm.software_name
        WHERE sm.master_id = ?
        ORDER BY sm.software_name COLLATE NOCASE
        """,
        (master_id,),
    ).fetchall()

    # Les logiciels declares a la main completent l'export, sans doublon avec
    # un nom deja present dans le dernier scan.
    present_keys = {
        _software_comparison_key(row["software_name"]) for row in rows
    }
    latest_scan_date = rows[0]["scan_date"] if rows else ""
    export_rows = [
        {
            "software_name": row["software_name"],
            "software_version": row["software_version"],
            "software_editor": row["software_editor"],
            "software_source": row["software_source"],
            "software_category": row["software_category"],
            "is_important": bool(row["is_important"]),
            "is_licensed": bool(row["is_licensed"]),
            "license_type": row["license_type"] or "",
            "note": row["note"] or "",
            "scan_date": row["scan_date"] or "",
        }
        for row in rows
    ]
    for row in manual_rows:
        key = _software_comparison_key(row["software_name"])
        if key in present_keys:
            continue
        present_keys.add(key)
        export_rows.append(
            {
                "software_name": row["software_name"],
                "software_version": row["software_version"],
                "software_editor": row["software_editor"],
                "software_source": "Manuel",
                "software_category": row["software_category"]
                if row["software_category"] in MANUAL_SOFTWARE_CATEGORIES
                else "main",
                "is_important": bool(row["is_important"]),
                "is_licensed": bool(row["is_licensed"]),
                "license_type": row["license_type"] or "",
                "note": row["flag_note"] or row["manual_note"] or "",
                "scan_date": latest_scan_date or "",
            }
        )
    export_rows.sort(key=lambda item: item["software_name"].casefold())
    return export_rows


@app.route("/master/<int:master_id>/export")
@admin_required
def master_export(master_id):
    """Export master software list as CSV with categories.

    `/master/<id>/export/importants.csv` reutilise ce chemin avec
    `important_only`. Les lignes viennent de `_master_export_rows`, partage
    avec la checklist imprimable pour garder les deux exports alignes.
    """
    important_only = request.path.rstrip("/").endswith("/importants.csv")
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    export_rows = _master_export_rows(db, master_id)
    if important_only:
        export_rows = [row for row in export_rows if row["is_important"]]

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow([
        "software_name",
        "software_version",
        "software_editor",
        "software_source",
        "software_category",
        "is_important",
        "note",
        "scan_date",
    ])
    
    for row in export_rows:
        writer.writerow([
            row["software_name"],
            row["software_version"],
            row["software_editor"],
            row["software_source"],
            row["software_category"],
            "yes" if row["is_important"] else "no",
            row["note"],
            row["scan_date"],
        ])

    csv_bytes = output.getvalue().encode("utf-8-sig")
    output.close()
    suffix = "-Importants" if important_only else ""
    return app.response_class(
        csv_bytes,
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=FabInventory-{_safe_filename(master['pc_name'])}{suffix}.csv"
        },
    )


@app.route("/master/<int:master_id>/export/importants.csv")
@admin_required
def master_export_importants(master_id):
    """Export CSV limite aux logiciels marques importants sur ce master."""
    return master_export(master_id)


def _master_checklist_rows(db, master_id, usage):
    """Lignes imprimables selon l'usage choisi pour la checklist."""
    if usage == "importants":
        return [
            row for row in _master_export_rows(db, master_id)
            if row["is_important"]
        ]
    return [
        {
            "software_name": row["software_name"],
            "software_version": row["old_version"],
            "software_editor": row["old_editor"],
            "software_source": row["old_source"],
            "software_category": row.get("software_category", ""),
            "is_licensed": bool(row.get("is_licensed", 0)),
            "license_type": row.get("license_type", ""),
            "note": row.get("note", ""),
            "scan_date": row["last_missing_date"] or "",
        }
        for row in _active_followups(db, master_id)
        if row["status"] == usage
    ]


def _checklist_filter_choice(args, name, labels):
    """Valeur de filtre valide, repliee sur « toutes » sinon."""
    value = (args.get(name) or "all").strip().lower()
    return value if value in labels else "all"


def _checklist_filters(args):
    return {
        "license": _checklist_filter_choice(
            args, "license", CHECKLIST_LICENSE_LABELS
        ),
        "category": _checklist_filter_choice(
            args, "category", CHECKLIST_CATEGORY_LABELS
        ),
        "note": _checklist_filter_choice(args, "note", CHECKLIST_NOTE_LABELS),
    }


def _filter_checklist_rows(rows, filters):
    """Applique les filtres licence, categorie et note aux lignes de checklist."""
    filtered = rows
    if filters["license"] != "all":
        wants_licensed = filters["license"] == "licensed"
        filtered = [
            row for row in filtered
            if bool(_row_value(row, "is_licensed", 0)) == wants_licensed
        ]
    if filters["category"] != "all":
        filtered = [
            row for row in filtered
            if str(_row_value(row, "software_category", "") or "")
            == filters["category"]
        ]
    if filters["note"] != "all":
        wants_note = filters["note"] == "with"
        filtered = [
            row for row in filtered
            if bool(str(_row_value(row, "note", "") or "").strip())
            == wants_note
        ]
    return filtered


def _checklist_filter_summary(filters):
    parts = []
    if filters["license"] != "all":
        parts.append(CHECKLIST_LICENSE_LABELS[filters["license"]])
    if filters["category"] != "all":
        parts.append(CHECKLIST_CATEGORY_LABELS[filters["category"]])
    if filters["note"] != "all":
        parts.append(CHECKLIST_NOTE_LABELS[filters["note"]])
    return " · ".join(parts)


def _saved_checklist_usage(db, master_id):
    """Dernier usage enregistre pour le compte connecte."""
    row = db.execute(
        "SELECT usage FROM checklist_preferences "
        "WHERE master_id = ? AND user_key = ?",
        (master_id, _get_admin_user()),
    ).fetchone()
    usage = row["usage"] if row else ""
    return usage if usage in CHECKLIST_USAGE_LABELS else "importants"


def _save_checklist_usage(db, master_id, usage):
    """Memorise le dernier usage du compte staff connecte."""
    if usage not in CHECKLIST_USAGE_LABELS:
        return False
    db.execute(
        """
        INSERT INTO checklist_preferences (master_id, user_key, usage, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(master_id, user_key) DO UPDATE SET
            usage = excluded.usage,
            updated_at = CURRENT_TIMESTAMP
        """,
        (master_id, _get_admin_user(), usage),
    )
    return True


def _checklist_selection(db, master_id, args):
    """Usage, lignes et filtres de la checklist, avec repli sur les defauts."""
    usage = (args.get("usage") or "importants").strip().lower()
    if usage not in CHECKLIST_USAGE_LABELS:
        usage = "importants"
    filters = _checklist_filters(args)
    software_rows = _master_checklist_rows(db, master_id, usage)
    software_rows = _filter_checklist_rows(software_rows, filters)
    return usage, software_rows, filters, _checklist_filter_summary(filters)


@app.route("/master/<int:master_id>/export/importants/checklist")
@admin_required
def master_export_importants_checklist(master_id):
    """Checklist imprimable d'un master, pour l'usage choisi."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    # Le dernier usage est memorise cote serveur pour le compte connecte. Un
    # usage explicite met a jour ce choix ; sans parametre, on redirige vers le
    # choix memorise pour garder une URL partageable et un lien PDF coherent.
    raw_usage = (request.args.get("usage") or "").strip().lower()
    if raw_usage in CHECKLIST_USAGE_LABELS:
        _save_checklist_usage(db, master_id, raw_usage)
        db.commit()
    elif not raw_usage:
        saved_usage = _saved_checklist_usage(db, master_id)
        if saved_usage != "importants":
            redirect_args = request.args.to_dict(flat=True)
            redirect_args["usage"] = saved_usage
            return redirect(
                url_for(
                    "master_export_importants_checklist",
                    master_id=master_id,
                    **redirect_args,
                )
            )

    usage, software_rows, filters, filters_summary = _checklist_selection(
        db, master_id, request.args
    )
    scan_date = next(
        (row["scan_date"] for row in software_rows if row["scan_date"]), ""
    )
    export_args = {"usage": usage}
    for key in ("license", "category", "note"):
        if filters[key] != "all":
            export_args[key] = filters[key]
    return render_template(
        "master_importants_checklist.html",
        master=master,
        software_rows=software_rows,
        scan_date=scan_date,
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
        usage=usage,
        usage_label=CHECKLIST_USAGE_LABELS[usage],
        usage_labels=CHECKLIST_USAGE_LABELS,
        filters=filters,
        filters_summary=filters_summary,
        license_labels=CHECKLIST_LICENSE_LABELS,
        license_type_labels=LICENSE_TYPE_LABELS,
        category_labels=CHECKLIST_CATEGORY_LABELS,
        note_labels=CHECKLIST_NOTE_LABELS,
        pdf_url=url_for(
            "master_export_importants_pdf", master_id=master_id, **export_args
        ),
        csv_url=url_for(
            "master_export_importants_checklist_csv",
            master_id=master_id,
            **export_args,
        ),
        save_url=url_for(
            "master_export_importants_checklist_save",
            master_id=master_id,
            **export_args,
        ),
        history_url=url_for("master_history", master_id=master_id),
    )


@app.route("/master/<int:master_id>/export/importants/checklist.csv")
@admin_required
def master_export_importants_checklist_csv(master_id):
    """Checklist filtree en CSV, avec les memes lignes que la page."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    usage, software_rows, _filters, _summary = _checklist_selection(
        db, master_id, request.args
    )
    data = [
        [
            "",
            row["software_name"],
            row["software_version"] or "",
            row["software_editor"] or "",
            row["software_source"] or "",
            CHECKLIST_CATEGORY_LABELS.get(
                _row_value(row, "software_category", ""),
                _row_value(row, "software_category", ""),
            ),
            "oui" if bool(_row_value(row, "is_licensed", 0)) else "non",
            LICENSE_TYPE_LABELS.get(
                _row_value(row, "license_type", ""),
                _row_value(row, "license_type", ""),
            ),
            _row_value(row, "note", ""),
            _row_value(row, "scan_date", ""),
        ]
        for row in software_rows
    ]
    filename = (
        f"FabInventory-{_safe_filename(master['pc_name'])}"
        f"-{CHECKLIST_USAGE_FILENAMES[usage]}.csv"
    )
    return _csv_response(
        data,
        [
            "fait",
            "logiciel",
            "version",
            "editeur",
            "source",
            "categorie",
            "sous_licence",
            "type_licence",
            "note",
            "derniere_detection",
        ],
        filename,
    )


@app.route(
    "/master/<int:master_id>/export/importants/checklist/save",
    methods=["POST"],
)
@admin_required
def master_export_importants_checklist_save(master_id):
    """Enregistre une checklist avec les cases cochees dans l'historique."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    usage, software_rows, filters, filters_summary = _checklist_selection(
        db, master_id, request.form
    )
    _save_checklist_usage(db, master_id, usage)
    allowed = {row["software_name"] for row in software_rows}
    try:
        checked = json.loads(request.form.get("checked_json") or "[]")
    except (TypeError, ValueError):
        checked = []
    if not isinstance(checked, list):
        checked = []
    checked_names = []
    seen = set()
    for raw_name in checked[:500]:
        name = str(raw_name or "").strip()
        key = name.casefold()
        if name and name in allowed and key not in seen:
            checked_names.append(name)
            seen.add(key)

    usage_label = CHECKLIST_USAGE_LABELS[usage]
    identifiant_auteur, nom_auteur = _auteur_trace()
    db.execute(
        """
        INSERT INTO checklist_runs
        (master_id, usage, filters_summary, item_count, checked_count,
         checked_json, created_by, created_by_identifiant)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            master_id,
            usage,
            filters_summary,
            len(software_rows),
            len(checked_names),
            json.dumps(checked_names, ensure_ascii=False),
            nom_auteur,
            identifiant_auteur,
        ),
    )
    summary = f"{len(checked_names)}/{len(software_rows)} coche(s)"
    if filters_summary:
        summary += f" · {filters_summary}"
    _audit(
        db,
        "checklist_save",
        "master",
        master_id,
        usage_label,
        summary,
    )
    db.commit()
    flash(
        f"Checklist « {usage_label} » enregistrée dans l'historique.",
        "success",
    )
    redirect_args = {"usage": usage}
    for key in ("license", "category", "note"):
        if filters[key] != "all":
            redirect_args[key] = filters[key]
    return redirect(
        url_for(
            "master_export_importants_checklist",
            master_id=master_id,
            **redirect_args,
        )
    )


def _history_search_query(args):
    """Recherche libre de l'historique, bornee pour rester une URL courte."""
    return " ".join((args.get("q") or "").split())[:80]


def _history_search_key(value):
    """Cle de recherche insensible a la casse et aux accents."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.casefold().split())


def _history_matches(values, terms):
    if not terms:
        return True
    haystack = _history_search_key(" ".join(str(value or "") for value in values))
    return all(term in haystack for term in terms)


def _checklist_history_entries(db, master_id, query):
    """Checklists et decisions filtrees par la recherche, sans pagination."""
    terms = _history_search_key(query).split()
    runs = []
    for row in db.execute(
        "SELECT * FROM checklist_runs WHERE master_id = ? "
        "ORDER BY created_at DESC, id DESC",
        (master_id,),
    ).fetchall():
        entry = dict(row)
        try:
            names = json.loads(row["checked_json"] or "[]")
        except (TypeError, ValueError):
            names = []
        if not isinstance(names, list):
            names = []
        entry["checked_names"] = [
            str(name) for name in names if str(name).strip()
        ][:500]
        entry["usage_label"] = CHECKLIST_USAGE_LABELS.get(
            row["usage"], row["usage"]
        )
        if _history_matches(
            (
                entry["usage_label"],
                entry["filters_summary"],
                entry["created_by"],
                entry["created_at"],
                " ".join(entry["checked_names"]),
            ),
            terms,
        ):
            runs.append(entry)

    decisions = []
    for row in db.execute(
        "SELECT * FROM audit_log "
        "WHERE target_type = 'master' AND CAST(target_id AS INTEGER) = ? "
        "AND action IN ('followup', 'checklist_save') "
        "ORDER BY created_at DESC, id DESC",
        (master_id,),
    ).fetchall():
        entry = dict(row)
        entry["action_label"] = AUDIT_ACTION_LABELS.get(
            row["action"], row["action"]
        )
        if _history_matches(
            (
                entry["action_label"],
                entry["action"],
                entry["summary"],
                entry["target_label"],
                entry["username"],
                entry["created_at"],
            ),
            terms,
        ):
            decisions.append(entry)
    return runs, decisions


def _history_page(items, args, key, per_page):
    """Tranche une liste et renvoie aussi la page courante et le total."""
    pages = max(1, (len(items) + per_page - 1) // per_page)
    page = min(max(args.get(key, type=int) or 1, 1), pages)
    start = (page - 1) * per_page
    return items[start:start + per_page], page, pages


def _history_export_rows(runs, decisions):
    """Lignes communes au CSV et au PDF de l'historique."""
    rows = []
    for run in runs:
        rows.append([
            run["created_at"],
            "Checklist",
            f"{run['usage_label']} ({run['checked_count']}/{run['item_count']})",
            ", ".join(run["checked_names"]),
            run["filters_summary"] or "",
            run["created_by"] or "",
        ])
    for entry in decisions:
        rows.append([
            entry["created_at"],
            "Décision",
            entry["action_label"],
            entry["target_label"] or "",
            entry["summary"] or "",
            entry["username"] or "",
        ])
    rows.sort(key=lambda row: str(row[0] or ""), reverse=True)
    return rows


@app.route("/master/<int:master_id>/historique")
@admin_required
def master_history(master_id):
    """Historique staff : checklists enregistrees et decisions d'absence."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    query = _history_search_query(request.args)
    all_runs, all_decisions = _checklist_history_entries(db, master_id, query)
    runs, runs_page, runs_pages = _history_page(
        all_runs, request.args, "runs_page", CHECKLIST_HISTORY_RUNS_PER_PAGE
    )
    decisions, decisions_page, decisions_pages = _history_page(
        all_decisions,
        request.args,
        "decisions_page",
        CHECKLIST_HISTORY_DECISIONS_PER_PAGE,
    )
    export_args = {"q": query} if query else {}
    return render_template(
        "master_history.html",
        master=master,
        runs=runs,
        runs_total=len(all_runs),
        runs_page=runs_page,
        runs_pages=runs_pages,
        decisions=decisions,
        decisions_total=len(all_decisions),
        decisions_page=decisions_page,
        decisions_pages=decisions_pages,
        search_query=query,
        csv_url=url_for("master_history_csv", master_id=master_id, **export_args),
        pdf_url=url_for("master_history_pdf", master_id=master_id, **export_args),
        absences_url=url_for("master_followups", master_id=master_id),
        checklist_url=url_for(
            "master_export_importants_checklist", master_id=master_id
        ),
    )


@app.route("/master/<int:master_id>/historique.csv")
@admin_required
def master_history_csv(master_id):
    """Export CSV de l'historique filtre, sans pagination."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    query = _history_search_query(request.args)
    runs, decisions = _checklist_history_entries(db, master_id, query)
    filename = (
        f"FabInventory-{_safe_filename(master['pc_name'])}-Historique.csv"
    )
    return _csv_response(
        _history_export_rows(runs, decisions),
        ["horodatage", "type", "resume", "logiciel", "detail", "utilisateur"],
        filename,
    )


@app.route("/master/<int:master_id>/historique.pdf")
@admin_required
def master_history_pdf(master_id):
    """Export PDF de l'historique filtre, sans pagination."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    query = _history_search_query(request.args)
    runs, decisions = _checklist_history_entries(db, master_id, query)
    content = build_history_pdf(
        master_name=master["pc_name"],
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
        query=query,
        rows=_history_export_rows(runs, decisions),
    )
    filename = (
        f"FabInventory-{_safe_filename(master['pc_name'])}-Historique.pdf"
    )
    return _pdf_response(content, filename)


@app.route("/master/<int:master_id>/export/importants/pdf")
@admin_required
def master_export_importants_pdf(master_id):
    """Memes lignes que la checklist du master, en PDF genere cote serveur."""
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master introuvable", "error")
        return redirect(url_for("index"))

    usage, software_rows, filters, filters_summary = _checklist_selection(
        db, master_id, request.args
    )
    scan_date = next(
        (row["scan_date"] for row in software_rows if row["scan_date"]), ""
    )
    usage_label = CHECKLIST_USAGE_LABELS[usage]
    summary = (
        f"{len(software_rows)} logiciel"
        f"{'s' if len(software_rows) != 1 else ''} - {usage_label}"
    )
    if filters_summary:
        summary += f" · {filters_summary}"
    content = build_master_checklist_pdf(
        master_name=master["pc_name"],
        label=master["label"],
        scan_date=scan_date,
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
        software_rows=software_rows,
        title=f"Checklist - {usage_label}",
        summary=summary,
    )
    filename = (
        f"FabInventory-{_safe_filename(master['pc_name'])}"
        f"-{CHECKLIST_USAGE_FILENAMES[usage]}.pdf"
    )
    return _pdf_response(content, filename)


@app.route("/master/<int:master_id>/roadmap/from-importants", methods=["POST"])
@admin_required
def master_roadmap_from_importants(master_id):
    """Genere ou complete la preparation avec les importants d'un master.

    Le master de preparation porte le meme `pc_name_key` que le master
    inventorie : la generation est donc rejouable sans creer de doublon. Les
    lignes deja presentes sont conservees telles quelles ; seuls les noms
    absents sont ajoutes, avec leur note et leur licence.
    """
    db = get_db()
    source = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not source:
        flash("Master inventorie introuvable", "error")
        return redirect(url_for("index"))

    important_rows = [
        row for row in _master_export_rows(db, master_id) if row["is_important"]
    ]
    if not important_rows:
        flash(
            "Aucun logiciel marque important : la preparation n'a pas ete generee.",
            "warning",
        )
        return redirect(
            url_for("master_export_importants_checklist", master_id=master_id)
        )

    preparation = db.execute(
        "SELECT id FROM masters WHERE pc_name_key = ? AND workflow_type = 'preparation'",
        (source["pc_name_key"],),
    ).fetchone()
    created = preparation is None
    if created:
        preparation_id = db.execute(
            "INSERT INTO masters (pc_name, pc_name_key, label, notes, workflow_type) "
            "VALUES (?, ?, ?, '', 'preparation')",
            (source["pc_name"], source["pc_name_key"], source["label"]),
        ).lastrowid
    else:
        preparation_id = preparation["id"]

    added = 0
    for row in important_rows:
        cursor = db.execute(
            """
            INSERT OR IGNORE INTO roadmap_items
            (master_id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source)
            VALUES (?, ?, '', ?, ?, ?, ?, 0, 'inventory')
            """,
            (
                preparation_id,
                row["software_name"],
                row["note"],
                row["note"],
                1 if row["is_licensed"] else 0,
                row["license_type"],
            ),
        )
        added += cursor.rowcount or 0

    ignored = len(important_rows) - added
    _audit(
        db,
        "roadmap_from_importants",
        "master",
        preparation_id,
        source["pc_name"],
        f"{added} logiciel(s) ajoute(s), {ignored} deja present(s)",
    )
    db.commit()
    _invalidate_counts_cache()

    if created:
        flash(
            f"Liste de preparation creee pour {source['pc_name']} : "
            f"{added} logiciel(s) important(s).",
            "success",
        )
    elif added:
        flash(
            f"{added} logiciel(s) important(s) ajoute(s) a la liste existante.",
            "success",
        )
    else:
        flash(
            "La liste de preparation contenait deja tous les logiciels importants.",
            "info",
        )
    return redirect(url_for("master_roadmap", master_id=preparation_id))


@app.route("/master/<int:master_id>/roadmap")
@admin_required
def master_roadmap(master_id):
    db = get_db()
    master = _get_preparation_master(db, master_id)
    if not master:
        flash("Liste de preparation introuvable", "error")
        return redirect(url_for("roadmaps_index"))

    roadmap_items = db.execute(
        """
        SELECT id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source
        FROM roadmap_items
        WHERE master_id = ?
        ORDER BY is_done ASC, software_name ASC
        """,
        (master_id,),
    ).fetchall()
    sensible = _voir_sensible()
    roadmap_items = _masquer_roadmap(roadmap_items, sensible)

    return render_template(
        "roadmap_master.html",
        master=master,
        roadmap_items=roadmap_items,
        preparation_lists=_preparation_list_rows(db),
        software_choices=_inventory_software_choices(db),
        sensible=sensible,
    )


@app.route("/master/<int:master_id>/roadmap/print")
@admin_required
def master_roadmap_print(master_id):
    db = get_db()
    master = _get_preparation_master(db, master_id)
    if not master:
        flash("Liste de preparation introuvable", "error")
        return redirect(url_for("roadmaps_index"))

    roadmap_items = db.execute(
        """
        SELECT software_name, install_url, note_text, note, is_licensed, license_type, is_done, source
        FROM roadmap_items
        WHERE master_id = ?
        ORDER BY is_done ASC, software_name ASC
        """,
        (master_id,),
    ).fetchall()
    sensible = _voir_sensible()
    roadmap_items = _masquer_roadmap(roadmap_items, sensible)

    density = (request.args.get("density") or "compact").strip().lower()
    if density not in ("compact", "ultra"):
        density = "compact"

    return render_template(
        "roadmap_print.html",
        master=master,
        roadmap_items=roadmap_items,
        density=density,
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
        sensible=sensible,
    )


@app.route("/master/<int:master_id>/update", methods=["GET", "POST"])
def master_update(master_id):
    db = get_db()
    master = db.execute(
        "SELECT * FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Master inventorie introuvable", "error")
        return redirect(url_for("index"))

    latest = db.execute(
        "SELECT * FROM latest_snapshots WHERE master_id = ?",
        (master_id,),
    ).fetchone()

    _cleanup_pending_updates()

    if request.method == "GET":
        return render_template("master_update.html", master=master, latest=latest, step="upload", preview_limit=10)

    preview_limit = _parse_preview_limit(request.form.get("preview_limit"), default_value=10)

    confirm_token = request.form.get("confirm_token", "").strip()
    if confirm_token:
        pending_path = _pending_update_file(confirm_token)
        if not os.path.isfile(pending_path):
            flash("Confirmation expiree. Recommencez la mise a jour.", "error")
            return redirect(url_for("master_update", master_id=master_id))

        try:
            with open(pending_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError):
            flash("Confirmation invalide. Recommencez la mise a jour.", "error")
            return redirect(url_for("master_update", master_id=master_id))

        if int(payload.get("master_id", -1)) != master_id:
            flash("Jeton de confirmation invalide", "error")
            return redirect(url_for("master_update", master_id=master_id))

        software = payload.get("software") or []
        sys_info = payload.get("sys_info") or {}
        disks = payload.get("disks") or []
        network = payload.get("network") or []
        services = payload.get("services") or []
        metadata = _scan_metadata(payload.get("metadata"))
        scan_date = payload.get("scan_date") or datetime.now().strftime("%d/%m/%Y %H:%M")
        scan_date_iso = _parse_scan_date_iso(scan_date) or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        content_hash = _snapshot_content_hash(master["pc_name"], scan_date, software, sys_info, disks, network, services)

        if latest and latest["content_hash"] and latest["content_hash"] == content_hash:
            try:
                os.remove(pending_path)
            except OSError:
                pass
            flash("Ce fichier est identique au dernier scan : aucun nouveau snapshot cree", "info")
            return redirect(url_for("master_detail", master_id=master_id))

        latest_sw = json.loads(latest["software_json"]) if latest and latest["software_json"] else []
        diff = _build_software_diff(latest_sw, software, preview_limit=preview_limit)
        removed_items = diff["removed_items"]
        saved_decisions = payload.get("decisions") if isinstance(payload.get("decisions"), dict) else {}
        decisions = _parse_followup_decisions(request.form, removed_items, saved_decisions)
        system_changes = _build_system_diff(latest, sys_info)
        # La mise a jour ciblee reste volontairement possible, mais l'ecart
        # d'identite doit etre visible avant confirmation : /upload renvoie
        # justement ici pour un poste reimagine.
        identity = _identity_conflicts(_last_scan_identity(db, master_id), sys_info)

        if request.form.get("preview_only") == "1":
            payload["removed_items"] = removed_items
            payload["decisions"] = decisions
            try:
                with open(pending_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False)
            except OSError:
                flash("Impossible de conserver les choix pour l'aperçu.", "error")
                return redirect(url_for("master_update", master_id=master_id))
            return render_template(
                "master_update.html",
                master=master,
                latest=latest,
                step="confirm",
                confirm_token=confirm_token,
                incoming_scan_date=scan_date,
                incoming_pc_name=str(payload.get("pc_name_from_file", "") or ""),
                incoming_warnings=metadata.get("warnings") or [],
                diff=diff,
                decisions=decisions,
                system_changes=system_changes,
                identity=identity,
                preview_limit=preview_limit,
            )

        snapshot_id = _insert_snapshot(
            db, master_id, scan_date, scan_date_iso, content_hash,
            software, sys_info, disks, network, services, metadata,
        )
        _apply_followup_decisions(db, master_id, decisions)
        _audit(
            db,
            "master_update",
            "master",
            master_id,
            master["pc_name"],
            f"Scan du {scan_date} : {len(software)} logiciel(s)",
        )
        db.commit()
        _invalidate_counts_cache()

        try:
            os.remove(pending_path)
        except OSError:
            pass

        message = "Master mis a jour: nouveau snapshot enregistre"
        if identity["differences"]:
            message += (
                f". Identite differente du dernier scan ({identity['summary']})"
            )
        flash(message, "warning" if identity["differences"] else "success")
        return redirect(url_for("master_detail", master_id=master_id))

    upload_file = request.files.get("file")
    if not upload_file or not upload_file.filename:
        flash("Selectionnez un fichier HTML d'inventaire", "error")
        return redirect(url_for("master_update", master_id=master_id))

    if not upload_file.filename.lower().endswith(".html"):
        flash("Le fichier doit etre au format .html", "error")
        return redirect(url_for("master_update", master_id=master_id))

    html_content = upload_file.read().decode("utf-8", errors="ignore")
    parsed = parse_inventory_html(html_content)
    if not parsed:
        flash("Format invalide: bloc inventoryData introuvable", "error")
        return redirect(url_for("master_update", master_id=master_id))

    software = parsed.get("software")
    if not isinstance(software, list):
        software = []

    scan_date = parsed.get("date") or datetime.now().strftime("%d/%m/%Y %H:%M")
    pc_name_from_file = str(parsed.get("pcName", "")).strip()
    sys_info = extract_system_info(html_content, parsed)
    disks, network = extract_disks_network(html_content, parsed)
    services = extract_services(parsed)
    metadata = _scan_metadata(parsed)

    latest_sw = json.loads(latest["software_json"]) if latest and latest["software_json"] else []
    diff = _build_software_diff(latest_sw, software, preview_limit=preview_limit)
    removed_items = diff["removed_items"]
    decisions = {item["key"]: "pending" for item in removed_items}
    system_changes = _build_system_diff(latest, sys_info)
    identity = _identity_conflicts(_last_scan_identity(db, master_id), sys_info)

    token = secrets.token_hex(16)
    pending_path = _pending_update_file(token)
    payload = {
        "master_id": master_id,
        "scan_date": scan_date,
        "pc_name_from_file": pc_name_from_file,
        "sys_info": sys_info,
        "software": software,
        "disks": disks,
        "network": network,
        "services": services,
        "metadata": metadata,
        "removed_items": removed_items,
        "decisions": decisions,
    }
    with open(pending_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    return render_template(
        "master_update.html",
        master=master,
        latest=latest,
        step="confirm",
        confirm_token=token,
        incoming_scan_date=scan_date,
        incoming_pc_name=pc_name_from_file,
        incoming_warnings=metadata.get("warnings") or [],
        diff=diff,
        decisions=decisions,
        system_changes=system_changes,
        identity=identity,
        preview_limit=preview_limit,
    )


@app.route("/master/<int:master_id>/edit", methods=["POST"])
def master_edit(master_id):
    db = get_db()
    previous = db.execute(
        "SELECT pc_name FROM masters WHERE id = ?", (master_id,)
    ).fetchone()
    pc_name = request.form.get("pc_name", "").strip()
    label = request.form.get("label", "")
    notes = request.form.get("notes", "")

    if not pc_name:
        flash("Le nom du master est obligatoire", "error")
        return redirect(url_for("master_detail", master_id=master_id))

    pc_key = _master_key(pc_name)
    existing = db.execute(
        "SELECT id FROM masters WHERE pc_name_key = ? AND id != ? AND workflow_type = 'inventory'",
        (pc_key, master_id),
    ).fetchone()
    if existing:
        flash("Un autre master utilise deja ce nom", "error")
        return redirect(url_for("master_detail", master_id=master_id))

    db.execute(
        "UPDATE masters SET pc_name = ?, pc_name_key = ?, label = ?, notes = ? WHERE id = ?",
        (pc_name, pc_key, label, notes, master_id),
    )
    old_name = previous["pc_name"] if previous else ""
    summary = f"{old_name} → {pc_name}" if old_name != pc_name else "Libellé / notes mis à jour"
    _audit(db, "master_edit", "master", master_id, pc_name, summary)
    db.commit()
    flash("Master mis a jour", "success")
    return redirect(url_for("master_detail", master_id=master_id))


# ─── CORBEILLE ────────────────────────────────────────────────────────────────
# Toute suppression de master ou de snapshot archive d'abord les lignes et
# leurs dependances dans `deleted_items` ; la restauration les reinsere avec
# leurs identifiants d'origine (SQLite AUTOINCREMENT ne les reattribue jamais).

DELETED_ITEM_TABLES = (
    "masters",
    "snapshots",
    "software_flags",
    "roadmap_items",
    "software_followups",
    "software_manual",
)

# Duree de conservation des archives encore restaurables ; les archives deja
# restaurees peuvent etre purgees immediatement.
TRASH_RETENTION_DAYS = 90
_TRASH_PURGE_WHERE = "restored_at IS NOT NULL OR deleted_at < datetime('now', ?)"


def _row_dict(row):
    return {key: row[key] for key in row.keys()} if row is not None else {}


def _insert_archived_row(db, table, row):
    """Reinsere une ligne archivee en conservant ses colonnes et son id."""
    if table not in DELETED_ITEM_TABLES or not row:
        return
    columns = list(row.keys())
    placeholders = ", ".join("?" for _ in columns)
    db.execute(
        f"INSERT OR REPLACE INTO {table} ({', '.join(columns)}) "
        f"VALUES ({placeholders})",
        [row[column] for column in columns],
    )


def _archive_deleted_item(db, kind, label, payload):
    cur = db.execute(
        "INSERT INTO deleted_items (kind, label, payload_json) VALUES (?, ?, ?)",
        (kind, label, json.dumps(payload, ensure_ascii=False)),
    )
    return cur.lastrowid


def _archive_master(db, master_id):
    master = db.execute(
        "SELECT * FROM masters WHERE id = ?", (master_id,)
    ).fetchone()
    if not master:
        return None
    payload = {
        "master": _row_dict(master),
        "snapshots": [
            _row_dict(row)
            for row in db.execute(
                "SELECT * FROM snapshots WHERE master_id = ? ORDER BY id",
                (master_id,),
            ).fetchall()
        ],
        "software_flags": [
            _row_dict(row)
            for row in db.execute(
                "SELECT * FROM software_flags WHERE master_id = ?", (master_id,)
            ).fetchall()
        ],
        "roadmap_items": [
            _row_dict(row)
            for row in db.execute(
                "SELECT * FROM roadmap_items WHERE master_id = ?", (master_id,)
            ).fetchall()
        ],
        "software_followups": [
            _row_dict(row)
            for row in db.execute(
                "SELECT * FROM software_followups WHERE master_id = ?", (master_id,)
            ).fetchall()
        ],
        "software_manual": [
            _row_dict(row)
            for row in db.execute(
                "SELECT * FROM software_manual WHERE master_id = ?", (master_id,)
            ).fetchall()
        ],
    }
    return _archive_deleted_item(db, "master", master["pc_name"], payload)


def _archive_snapshot(db, snapshot_id):
    snapshot = db.execute(
        "SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)
    ).fetchone()
    if not snapshot:
        return None
    master = db.execute(
        "SELECT pc_name FROM masters WHERE id = ?", (snapshot["master_id"],)
    ).fetchone()
    label = (
        f"{master['pc_name']} — {snapshot['scan_date']}"
        if master
        else f"Scan {snapshot_id}"
    )
    return _archive_deleted_item(db, "snapshot", label, {"snapshot": _row_dict(snapshot)})


def _restore_archived_master(db, payload):
    master = payload.get("master") or {}
    if not master:
        return False, "Archive de master invalide"
    conflict = db.execute(
        "SELECT id FROM masters WHERE pc_name_key = ? AND workflow_type = ?",
        (master.get("pc_name_key", ""), master.get("workflow_type") or "inventory"),
    ).fetchone()
    if conflict:
        return False, "Un master portant ce nom existe deja ; restauration annulee"

    _insert_archived_row(db, "masters", master)
    for snapshot in payload.get("snapshots", []):
        _insert_archived_row(db, "snapshots", snapshot)
        _upsert_snapshot_software_index(
            db,
            snapshot["id"],
            snapshot["master_id"],
            _load_json_list(snapshot.get("software_json")),
        )
    for table in ("software_flags", "roadmap_items", "software_followups", "software_manual"):
        for row in payload.get(table, []):
            _insert_archived_row(db, table, row)
    return True, f"Master {master.get('pc_name', '')} restaure avec son historique"


def _restore_archived_snapshot(db, payload):
    snapshot = payload.get("snapshot") or {}
    if not snapshot:
        return False, "Archive de scan invalide"
    master = db.execute(
        "SELECT pc_name FROM masters WHERE id = ?", (snapshot["master_id"],)
    ).fetchone()
    if not master:
        return False, "Le master de ce scan n'existe plus ; restaurez-le d'abord"

    _insert_archived_row(db, "snapshots", snapshot)
    _upsert_snapshot_software_index(
        db,
        snapshot["id"],
        snapshot["master_id"],
        _load_json_list(snapshot.get("software_json")),
    )
    return True, f"Scan du {snapshot.get('scan_date', '')} restaure sur {master['pc_name']}"


@app.route("/admin/trash")
@admin_required
def admin_trash():
    db = get_db()
    items = db.execute(
        "SELECT id, kind, label, deleted_at FROM deleted_items "
        "WHERE restored_at IS NULL ORDER BY deleted_at DESC, id DESC"
    ).fetchall()
    purgeable = db.execute(
        f"SELECT COUNT(*) AS c FROM deleted_items WHERE {_TRASH_PURGE_WHERE}",
        (f"-{TRASH_RETENTION_DAYS} days",),
    ).fetchone()["c"]
    return render_template(
        "admin/trash.html",
        items=items,
        purgeable=purgeable,
        retention_days=TRASH_RETENTION_DAYS,
        admin_user=_get_admin_user(),
    )


@app.route("/admin/trash/purge", methods=["POST"])
@admin_required
def admin_trash_purge():
    """Supprime definitivement les archives restaurees ou trop anciennes."""
    db = get_db()
    cur = db.execute(
        f"DELETE FROM deleted_items WHERE {_TRASH_PURGE_WHERE}",
        (f"-{TRASH_RETENTION_DAYS} days",),
    )
    purged = cur.rowcount or 0
    _audit(
        db,
        "trash_purge",
        "corbeille",
        None,
        "Corbeille",
        f"{purged} archive(s) supprimée(s) définitivement",
    )
    db.commit()
    flash(
        f"{purged} archive(s) supprimee(s) definitivement",
        "success" if purged else "info",
    )
    return redirect(url_for("admin_trash"))


@app.route("/admin/trash/<int:item_id>/restore", methods=["POST"])
@admin_required
def admin_trash_restore(item_id):
    db = get_db()
    item = db.execute(
        "SELECT * FROM deleted_items WHERE id = ? AND restored_at IS NULL",
        (item_id,),
    ).fetchone()
    if not item:
        flash("Element introuvable dans la corbeille", "error")
        return redirect(url_for("admin_trash"))

    try:
        payload = json.loads(item["payload_json"])
    except (TypeError, json.JSONDecodeError):
        flash("Archive illisible", "error")
        return redirect(url_for("admin_trash"))

    try:
        if item["kind"] == "master":
            restored, message = _restore_archived_master(db, payload)
        elif item["kind"] == "snapshot":
            restored, message = _restore_archived_snapshot(db, payload)
        else:
            restored, message = False, "Type d'archive inconnu"

        if not restored:
            db.rollback()
            flash(message, "error")
            return redirect(url_for("admin_trash"))

        db.execute(
            "UPDATE deleted_items SET restored_at = CURRENT_TIMESTAMP WHERE id = ?",
            (item_id,),
        )
        _audit(
            db,
            "trash_restore",
            item["kind"],
            item_id,
            item["label"],
            "Restauré depuis la corbeille",
        )
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Restauration impossible : conflit de donnees", "error")
        return redirect(url_for("admin_trash"))

    _invalidate_counts_cache()
    flash(message, "success")
    return redirect(url_for("admin_trash"))


@app.route("/master/<int:master_id>/delete", methods=["POST"])
def master_delete(master_id):
    db = get_db()
    master = db.execute(
        "SELECT pc_name FROM masters WHERE id = ?", (master_id,)
    ).fetchone()
    if not _archive_master(db, master_id):
        flash("Master introuvable", "error")
        return redirect(url_for("index"))
    db.execute("DELETE FROM roadmap_items WHERE master_id = ?", (master_id,))
    db.execute("DELETE FROM software_flags WHERE master_id = ?", (master_id,))
    db.execute("DELETE FROM software_manual WHERE master_id = ?", (master_id,))
    db.execute("DELETE FROM software_index WHERE master_id = ?", (master_id,))
    db.execute("DELETE FROM snapshots WHERE master_id = ?", (master_id,))
    db.execute("DELETE FROM masters WHERE id = ?", (master_id,))
    _audit(
        db,
        "master_delete",
        "master",
        master_id,
        master["pc_name"] if master else "",
        "Déplacé dans la corbeille",
    )
    db.commit()
    _invalidate_counts_cache()
    flash("Master deplace dans la corbeille (restauration possible).", "success")
    return redirect(url_for("index"))


@app.route("/master/<int:master_id>/roadmap/add", methods=["POST"])
def roadmap_add_item(master_id):
    db = get_db()
    master = db.execute(
        "SELECT id FROM masters WHERE id = ? AND workflow_type = 'preparation'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Liste de preparation introuvable", "error")
        return redirect(url_for("roadmaps_index"))

    software_name = request.form.get("software_name", "").strip()
    install_url = request.form.get("install_url", "").strip()
    note_text = request.form.get("note", "").strip()
    is_licensed = 1 if request.form.get("is_licensed", "0").strip() == "1" else 0
    license_type = request.form.get("license_type", "").strip()
    if not software_name:
        flash("Le nom du logiciel est obligatoire", "error")
        return redirect(url_for("master_roadmap", master_id=master_id))

    db.execute(
        """
        INSERT OR IGNORE INTO roadmap_items
        (master_id, software_name, install_url, note_text, note, is_licensed, license_type, is_done, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'custom')
        """,
        (master_id, software_name, install_url, note_text, note_text, is_licensed, license_type),
    )
    _audit(db, "roadmap_add", "master", master_id, software_name, "Ajouté à la checklist")
    db.commit()
    flash("Element ajoute a la checklist", "success")
    return redirect(url_for("master_roadmap", master_id=master_id))


@app.route("/master/<int:master_id>/roadmap/<int:item_id>/update", methods=["POST"])
def roadmap_update_item(master_id, item_id):
    db = get_db()
    item = db.execute(
        "SELECT id, master_id, software_name FROM roadmap_items WHERE id = ? AND master_id = ?",
        (item_id, master_id),
    ).fetchone()
    if not item:
        flash("Element de checklist introuvable", "error")
        return redirect(url_for("master_roadmap", master_id=master_id))

    software_name = request.form.get("software_name", "").strip()
    install_url = request.form.get("install_url", "").strip()
    note_text = request.form.get("note", "").strip()
    is_licensed = 1 if request.form.get("is_licensed", "0").strip() == "1" else 0
    license_type = request.form.get("license_type", "").strip()
    if not software_name:
        flash("Le nom du logiciel est obligatoire", "error")
        return redirect(url_for("master_roadmap", master_id=master_id))

    db.execute(
        """
        UPDATE roadmap_items
        SET software_name = ?, install_url = ?, note_text = ?, note = ?, is_licensed = ?, license_type = ?
        WHERE id = ? AND master_id = ?
        """,
        (software_name, install_url, note_text, note_text, is_licensed, license_type, item_id, master_id),
    )
    _audit(
        db,
        "roadmap_update",
        "master",
        master_id,
        software_name,
        f"Checklist mise à jour ({item['software_name']} → {software_name})",
    )
    db.commit()
    flash("Element de checklist mis a jour", "success")
    return redirect(url_for("master_roadmap", master_id=master_id))


@app.route("/master/<int:master_id>/roadmap/<int:item_id>/toggle", methods=["POST"])
def roadmap_toggle_item(master_id, item_id):
    db = get_db()
    item = db.execute(
        "SELECT id, is_done, software_name FROM roadmap_items WHERE id = ? AND master_id = ?",
        (item_id, master_id),
    ).fetchone()
    if not item:
        flash("Element de checklist introuvable", "error")
        return redirect(url_for("master_roadmap", master_id=master_id))

    new_state = 0 if int(item["is_done"] or 0) == 1 else 1
    db.execute(
        "UPDATE roadmap_items SET is_done = ? WHERE id = ? AND master_id = ?",
        (new_state, item_id, master_id),
    )
    _audit(
        db,
        "roadmap_toggle",
        "master",
        master_id,
        item["software_name"],
        "Coché" if new_state else "Décoché",
    )
    db.commit()
    flash("Checklist mise a jour", "success")
    return redirect(url_for("master_roadmap", master_id=master_id))


@app.route("/master/<int:master_id>/roadmap/<int:item_id>/delete", methods=["POST"])
def roadmap_delete_item(master_id, item_id):
    db = get_db()
    item = db.execute(
        "SELECT software_name FROM roadmap_items WHERE id = ? AND master_id = ?",
        (item_id, master_id),
    ).fetchone()
    db.execute("DELETE FROM roadmap_items WHERE id = ? AND master_id = ?", (item_id, master_id))
    _audit(
        db,
        "roadmap_delete",
        "master",
        master_id,
        item["software_name"] if item else "",
        "Retiré de la checklist",
    )
    db.commit()
    flash("Element supprime de la checklist", "success")
    return redirect(url_for("master_roadmap", master_id=master_id))


@app.route("/master/<int:master_id>/roadmap/apply-minimal-pack", methods=["POST"])
def roadmap_apply_minimal_pack(master_id):
    db = get_db()
    master = db.execute(
        "SELECT id FROM masters WHERE id = ? AND workflow_type = 'preparation'",
        (master_id,),
    ).fetchone()
    if not master:
        flash("Liste de preparation introuvable", "error")
        return redirect(url_for("roadmaps_index"))

    _apply_minimal_pack_to_master(db, master_id)
    _audit(
        db,
        "roadmap_pack",
        "master",
        master_id,
        "Pack minimal",
        "Pack minimal appliqué",
    )
    db.commit()
    flash("Pack minimal applique au master cible", "success")
    return redirect(url_for("master_roadmap", master_id=master_id))


@app.route("/preparation/lists/save", methods=["POST"])
@admin_required
def preparation_list_save():
    """Enregistre une liste nommee depuis une checklist ou une selection."""
    db = get_db()
    name = request.form.get("name", "").strip()[:120]
    master_id = request.form.get("master_id", "").strip()
    redirect_target = url_for("master_new")

    raw_items = []
    if master_id.isdigit():
        master = _get_preparation_master(db, int(master_id))
        if not master:
            flash("Liste de preparation introuvable", "error")
            return redirect(url_for("roadmaps_index"))
        redirect_target = url_for("master_roadmap", master_id=master["id"])
        raw_items.extend(
            row["software_name"]
            for row in db.execute(
                "SELECT software_name FROM roadmap_items WHERE master_id = ? ORDER BY software_name",
                (master["id"],),
            ).fetchall()
        )
    raw_items.extend(request.form.getlist("software[]"))

    # Dedoublonnage insensible a la casse, ordre de selection conserve.
    items = []
    seen = set()
    for raw_item in raw_items:
        label = str(raw_item or "").strip()[:200]
        key = label.casefold()
        if not label or key in seen:
            continue
        seen.add(key)
        items.append(label)
        if len(items) >= 500:
            break

    if not name:
        flash("Le nom de la liste est obligatoire", "error")
        return redirect(redirect_target)
    if not items:
        flash("Selectionnez au moins un logiciel", "error")
        return redirect(redirect_target)

    existing = db.execute(
        "SELECT id FROM preparation_lists WHERE name = ?", (name,)
    ).fetchone()
    if existing:
        list_id = existing["id"]
        db.execute(
            "UPDATE preparation_lists SET name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (name, list_id),
        )
        db.execute(
            "DELETE FROM preparation_list_items WHERE list_id = ?", (list_id,)
        )
    else:
        list_id = db.execute(
            "INSERT INTO preparation_lists (name) VALUES (?)", (name,)
        ).lastrowid

    for label in items:
        db.execute(
            "INSERT OR IGNORE INTO preparation_list_items (list_id, software_name) VALUES (?, ?)",
            (list_id, label),
        )

    _audit(
        db,
        "preparation_list_save",
        "preparation_list",
        list_id,
        name,
        f"Liste enregistree ({len(items)} logiciel(s))",
    )
    db.commit()
    flash(f"Liste « {name} » enregistree", "success")
    return redirect(redirect_target)


@app.route("/preparation/lists/<int:list_id>/apply", methods=["POST"])
@admin_required
def preparation_list_apply(list_id):
    """Ajoute les logiciels d'une liste nommee a la checklist d'un master."""
    db = get_db()
    master_id = request.form.get("master_id", "").strip()
    master = _get_preparation_master(db, int(master_id)) if master_id.isdigit() else None
    if not master:
        flash("Liste de preparation introuvable", "error")
        return redirect(url_for("roadmaps_index"))

    saved_list = db.execute(
        "SELECT name FROM preparation_lists WHERE id = ?", (list_id,)
    ).fetchone()
    if not saved_list:
        flash("Liste enregistree introuvable", "error")
        return redirect(url_for("master_roadmap", master_id=master["id"]))

    count = _apply_preparation_list(db, list_id, master["id"])
    _audit(
        db,
        "preparation_list_apply",
        "master",
        master["id"],
        saved_list["name"],
        f"Liste appliquee ({count} logiciel(s))",
    )
    db.commit()
    flash(f"Liste « {saved_list['name']} » appliquee a la checklist", "success")
    return redirect(url_for("master_roadmap", master_id=master["id"]))


@app.route("/preparation/lists/<int:list_id>/delete", methods=["POST"])
@admin_required
def preparation_list_delete(list_id):
    """Supprime une liste nommee ; les checklists deja remplies restent intactes."""
    db = get_db()
    saved_list = db.execute(
        "SELECT name FROM preparation_lists WHERE id = ?", (list_id,)
    ).fetchone()
    master_id = request.form.get("master_id", "").strip()

    if saved_list:
        db.execute("DELETE FROM preparation_list_items WHERE list_id = ?", (list_id,))
        db.execute("DELETE FROM preparation_lists WHERE id = ?", (list_id,))
        _audit(
            db,
            "preparation_list_delete",
            "preparation_list",
            list_id,
            saved_list["name"],
            "Liste enregistree supprimee",
        )
        db.commit()
        flash(f"Liste « {saved_list['name']} » supprimee", "success")
    else:
        flash("Liste enregistree introuvable", "error")

    if master_id.isdigit() and _get_preparation_master(db, int(master_id)):
        return redirect(url_for("master_roadmap", master_id=int(master_id)))
    return redirect(url_for("master_new"))


@app.route("/roadmap/minimal-pack")
@admin_required
def minimal_pack_page():
    db = get_db()
    minimal_pack = db.execute(
        """
        SELECT id, software_name, install_url, note_text, note, is_licensed, license_type
        FROM roadmap_minimal_pack
        ORDER BY software_name
        """
    ).fetchall()
    sensible = _voir_sensible()
    minimal_pack = [
        {**dict(item), **({} if sensible else {
            "install_url": "", "note_text": "", "note": "",
            "license_type": "",
        })} for item in minimal_pack
    ]
    return render_template(
        "minimal_pack.html", minimal_pack=minimal_pack, sensible=sensible
    )


@app.route("/roadmap/minimal-pack/add", methods=["POST"])
def minimal_pack_add_item():
    db = get_db()
    software_name = request.form.get("software_name", "").strip()
    install_url = request.form.get("install_url", "").strip()
    note_text = request.form.get("note_text", "").strip()
    is_licensed = 1 if request.form.get("is_licensed", "0").strip() == "1" else 0
    license_type = request.form.get("license_type", "").strip()
    master_id = request.form.get("master_id", "").strip()

    if not software_name:
        flash("Le nom du logiciel du pack minimal est obligatoire", "error")
    else:
        db.execute(
            """
            INSERT OR IGNORE INTO roadmap_minimal_pack
            (software_name, install_url, note_text, note, is_licensed, license_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (software_name, install_url, note_text, note_text, is_licensed, license_type),
        )
        _audit(
            db,
            "pack_add",
            "pack_minimal",
            None,
            software_name,
            "Ajouté au pack minimal",
        )
        db.commit()
        flash("Logiciel ajoute au pack minimal", "success")

    if master_id.isdigit():
        return redirect(url_for("master_roadmap", master_id=int(master_id)))
    return redirect(url_for("minimal_pack_page"))


@app.route("/roadmap/minimal-pack/<int:item_id>/update", methods=["POST"])
def minimal_pack_update_item(item_id):
    db = get_db()
    software_name = request.form.get("software_name", "").strip()
    install_url = request.form.get("install_url", "").strip()
    note_text = request.form.get("note_text", "").strip()
    is_licensed = 1 if request.form.get("is_licensed", "0").strip() == "1" else 0
    license_type = request.form.get("license_type", "").strip()
    master_id = request.form.get("master_id", "").strip()

    if not software_name:
        flash("Le nom du logiciel du pack minimal est obligatoire", "error")
    else:
        db.execute(
            """
            UPDATE roadmap_minimal_pack
            SET software_name = ?, install_url = ?, note_text = ?, note = ?, is_licensed = ?, license_type = ?
            WHERE id = ?
            """,
            (software_name, install_url, note_text, note_text, is_licensed, license_type, item_id),
        )
        _audit(
            db,
            "pack_update",
            "pack_minimal",
            item_id,
            software_name,
            "Entrée du pack minimal mise à jour",
        )
        db.commit()
        flash("Pack minimal mis a jour", "success")

    if master_id.isdigit():
        return redirect(url_for("master_roadmap", master_id=int(master_id)))
    return redirect(url_for("minimal_pack_page"))


@app.route("/roadmap/minimal-pack/<int:item_id>/delete", methods=["POST"])
def minimal_pack_delete_item(item_id):
    db = get_db()
    master_id = request.form.get("master_id", "").strip()
    item = db.execute(
        "SELECT software_name FROM roadmap_minimal_pack WHERE id = ?", (item_id,)
    ).fetchone()
    db.execute("DELETE FROM roadmap_minimal_pack WHERE id = ?", (item_id,))
    _audit(
        db,
        "pack_delete",
        "pack_minimal",
        item_id,
        item["software_name"] if item else "",
        "Retiré du pack minimal",
    )
    db.commit()
    flash("Logiciel supprime du pack minimal", "success")

    if master_id.isdigit():
        return redirect(url_for("master_roadmap", master_id=int(master_id)))
    return redirect(url_for("minimal_pack_page"))


@app.route("/snapshot/<int:snap_id>")
@admin_required
def snapshot_detail(snap_id):
    db = get_db()
    snap = db.execute("SELECT s.*, m.pc_name, m.label FROM snapshots s JOIN masters m ON s.master_id = m.id WHERE s.id = ?", (snap_id,)).fetchone()
    if not snap:
        flash("Snapshot introuvable", "error")
        return redirect(url_for("index"))
    software = _load_json_list(snap["software_json"])
    _attach_software_icons(db, software)
    disks = _load_json_list(snap["disks_json"])
    network = _load_json_list(snap["network_json"])
    services = _load_json_list(snap["services_json"]) if "services_json" in snap.keys() else []
    warnings = _load_json_list(snap["warnings_json"]) if "warnings_json" in snap.keys() else []
    sensible = _voir_sensible()
    if not sensible:
        snap = dict(snap)
        snap["fabricant"] = ""
        snap["num_serie"] = ""
        snap["domaine"] = ""
        network = []
    return render_template("snapshot.html", snap=snap, software=software, disks=disks,
                           network=network, services=services, warnings=warnings,
                           sensible=sensible)


@app.route("/snapshot/<int:snap_id>/delete", methods=["POST"])
def snapshot_delete(snap_id):
    db = get_db()
    snap = db.execute(
        "SELECT s.master_id, s.scan_date, m.pc_name "
        "FROM snapshots s JOIN masters m ON m.id = s.master_id WHERE s.id = ?",
        (snap_id,),
    ).fetchone()
    if snap:
        _archive_snapshot(db, snap_id)
        db.execute("DELETE FROM software_index WHERE snapshot_id = ?", (snap_id,))
        db.execute("DELETE FROM snapshots WHERE id = ?", (snap_id,))
        _audit(
            db,
            "snapshot_delete",
            "snapshot",
            snap_id,
            f"{snap['pc_name']} — {snap['scan_date']}",
            "Déplacé dans la corbeille",
        )
        db.commit()
        _invalidate_counts_cache()
        flash("Scan deplace dans la corbeille (restauration possible).", "success")
        return redirect(url_for("master_detail", master_id=snap["master_id"]))
    return redirect(url_for("index"))


@app.route("/compare")
def compare():
    db = get_db()
    # Ne proposer que les masters inventories ayant au moins un scan : une liste
    # de preparation ne doit pas faire croire qu'une comparaison est possible.
    masters = db.execute("""
        SELECT m.id, m.pc_name, m.label, ls.id AS latest_snap_id
        FROM masters m
        JOIN latest_snapshots ls ON ls.master_id = m.id
        WHERE m.workflow_type = 'inventory'
        ORDER BY m.pc_name
    """).fetchall()
    return render_template("compare.html", masters=masters)


@app.route("/search")
def search_multi_master():
    db = get_db()
    query = (request.args.get("q") or "").strip()
    scope = (request.args.get("scope") or "latest").strip().lower()
    sort_by = (request.args.get("sort_by") or "master").strip().lower()
    sort_dir = (request.args.get("sort_dir") or "asc").strip().lower()
    try:
        page = int(request.args.get("page", 1))
    except (TypeError, ValueError):
        page = 1
    page = max(1, page)

    try:
        per_page = int(request.args.get("per_page", 25))
    except (TypeError, ValueError):
        per_page = 25
    per_page = max(10, min(per_page, 200))

    if scope not in ("latest", "all"):
        scope = "latest"

    allowed_sort_by = {"master", "date", "software", "version", "editor"}
    if sort_by not in allowed_sort_by:
        sort_by = "master"

    if sort_dir not in ("asc", "desc"):
        sort_dir = "asc"

    paging_mode = (request.args.get("paging") or "offset").strip().lower()
    if paging_mode not in ("offset", "keyset"):
        paging_mode = "offset"

    cursor_token = (request.args.get("cursor") or "").strip()

    # Strict SQL clause mapping prevents injection from query params.
    # `si.id` est le tie-breaker du curseur keyset : il doit suivre
    # immediatement la colonne triee pour que la pagination ne saute aucune ligne.
    latest_order_by_map = {
        "master": "m.pc_name {dir}, si.id {dir}",
        "date": "sk.scan_key {dir}, si.id {dir}",
        "software": "si.software_name {dir}, si.id {dir}",
        "version": "si.software_version {dir}, si.id {dir}",
        "editor": "si.software_editor {dir}, si.id {dir}",
    }
    all_order_by_map = {
        "master": "m.pc_name {dir}, si.id {dir}",
        "date": "sk.scan_key {dir}, si.id {dir}",
        "software": "si.software_name {dir}, si.id {dir}",
        "version": "si.software_version {dir}, si.id {dir}",
        "editor": "si.software_editor {dir}, si.id {dir}",
    }

    if scope == "latest":
        order_by_clause = latest_order_by_map[sort_by].format(dir=sort_dir.upper())
    else:
        order_by_clause = all_order_by_map[sort_by].format(dir=sort_dir.upper())

    _ensure_software_index_ready(db)

    total_scanned = 0

    if scope == "latest":
        total_scanned = int(db.execute("SELECT COUNT(*) AS c FROM latest_snapshots").fetchone()["c"])
    else:
        total_scanned = int(db.execute("SELECT COUNT(*) AS c FROM snapshots").fetchone()["c"])

    like_term = f"%{query.lower()}%" if query else None

    latest_join = """
        JOIN latest_snapshots latest
          ON latest.id = si.snapshot_id AND latest.master_id = si.master_id
    """

    def _fetch_search_rows(limit=None, offset=None, cursor=None):
        if not query:
            return []

        sql = [
            """
            SELECT
                si.master_id,
                m.pc_name,
                m.label,
                si.snapshot_id,
                s.scan_date,
                s.created_at AS scan_created_at,
                sk.scan_key AS scan_key,
                si.software_name,
                si.software_version,
                si.software_editor,
                si.software_source,
                si.software_category,
                si.id AS row_id
            FROM software_index si
            JOIN snapshots s ON s.id = si.snapshot_id
            JOIN snapshot_keys sk ON sk.id = s.id
            JOIN masters m ON m.id = si.master_id
            """
        ]
        params = [like_term]

        if scope == "latest":
            sql.append(latest_join)

        sql.append("WHERE si.search_blob LIKE ?")

        if cursor:
            c_value = cursor.get("value")
            c_row_id = int(cursor.get("row_id") or 0)
            op = ">" if sort_dir == "asc" else "<"

            key_column_map = {
                "master": "m.pc_name",
                "date": "sk.scan_key",
                "software": "si.software_name",
                "version": "si.software_version",
                "editor": "si.software_editor",
            }
            key_column = key_column_map[sort_by]
            sql.append(
                f"""
                AND (
                    {key_column} {op} ?
                    OR ({key_column} = ? AND si.id {op} ?)
                )
                """
            )
            params.extend([c_value, c_value, c_row_id])

        sql.append(f"ORDER BY {order_by_clause}")

        if limit is not None:
            sql.append("LIMIT ?")
            params.append(int(limit))
            if offset is not None and cursor is None:
                sql.append("OFFSET ?")
                params.append(int(offset))

        return db.execute("\n".join(sql), tuple(params)).fetchall()

    export_format = (request.args.get("export") or "").strip().lower()
    if export_format == "csv" and query:
        rows = _fetch_search_rows(limit=None, offset=None)
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow([
            "master_id",
            "master_name",
            "master_label",
            "snapshot_id",
            "scan_date",
            "software_name",
            "software_version",
            "software_editor",
            "software_source",
            "software_category",
        ])
        for row in rows:
            writer.writerow([
                row["master_id"],
                row["pc_name"],
                row["label"],
                row["snapshot_id"],
                row["scan_date"],
                row["software_name"],
                row["software_version"],
                row["software_editor"],
                row["software_source"],
                row["software_category"],
            ])

        csv_bytes = output.getvalue().encode("utf-8-sig")
        output.close()
        return app.response_class(
            csv_bytes,
            mimetype="text/csv",
            headers={
                "Content-Disposition": "attachment; filename=FabInventory-Recherche-Globale.csv"
            },
        )

    total_results = 0
    if query:
        if scope == "latest":
            total_results = int(
                db.execute(
                    f"""
                    SELECT COUNT(*) AS c
                    FROM software_index si
                    {latest_join}
                    WHERE si.search_blob LIKE ?
                    """,
                    (like_term,),
                ).fetchone()["c"]
            )
        else:
            total_results = int(
                db.execute(
                    "SELECT COUNT(*) AS c FROM software_index si WHERE si.search_blob LIKE ?",
                    (like_term,),
                ).fetchone()["c"]
            )

    total_pages = max(1, (total_results + per_page - 1) // per_page)
    if page > total_pages:
        page = total_pages

    decoded_cursor = None
    if paging_mode == "keyset" and cursor_token:
        try:
            candidate = json.loads(base64.urlsafe_b64decode(cursor_token.encode("ascii")).decode("utf-8"))
            valeur = candidate.get("value") if isinstance(candidate, dict) else None
            if (
                isinstance(candidate, dict)
                and valeur is not None
                and not isinstance(valeur, bool)
                and isinstance(valeur, (str, int, float))
            ):
                decoded_cursor = {
                    "value": valeur,
                    "row_id": int(candidate.get("row_id") or 0),
                }
        except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError, OverflowError):
            # Un curseur abime ne doit jamais produire une erreur 500.
            decoded_cursor = None

    start_idx = (page - 1) * per_page
    if paging_mode == "keyset":
        rows = _fetch_search_rows(limit=per_page + 1, cursor=decoded_cursor)
    else:
        rows = _fetch_search_rows(limit=per_page, offset=start_idx)

    has_more = False
    if paging_mode == "keyset" and len(rows) > per_page:
        has_more = True
        rows = rows[:per_page]

    next_cursor = ""
    if paging_mode == "keyset" and has_more and rows:
        key_map = {
            "master": rows[-1]["pc_name"],
            "date": rows[-1]["scan_key"],
            "software": rows[-1]["software_name"],
            "version": rows[-1]["software_version"],
            "editor": rows[-1]["software_editor"],
        }
        payload = {
            "value": key_map[sort_by],
            "row_id": rows[-1]["row_id"],
        }
        next_cursor = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    paged_results = [
        {
            "master_id": row["master_id"],
            "master_name": row["pc_name"],
            "master_label": row["label"],
            "snapshot_id": row["snapshot_id"],
            "scan_date": row["scan_date"],
            "name": row["software_name"],
            "version": row["software_version"],
            "editor": row["software_editor"],
            "source": row["software_source"],
            "category": row["software_category"],
        }
        for row in rows
    ]

    return render_template(
        "search.html",
        query=query,
        scope=scope,
        sort_by=sort_by,
        sort_dir=sort_dir,
        results=paged_results,
        total_scanned=total_scanned,
        total_results=total_results,
        page=page,
        per_page=per_page,
        total_pages=total_pages,
        paging_mode=paging_mode,
        next_cursor=next_cursor,
    )


@app.route("/api/compare", methods=["POST"])
def api_compare():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON invalide"}), 400
    try:
        snap_a_id = int(data.get("a"))
        snap_b_id = int(data.get("b"))
    except (TypeError, ValueError):
        return jsonify({"error": "Identifiants de snapshot invalides"}), 400
    db = get_db()

    snap_a = db.execute("SELECT s.*, m.pc_name FROM snapshots s JOIN masters m ON s.master_id=m.id WHERE s.id=?", (snap_a_id,)).fetchone()
    snap_b = db.execute("SELECT s.*, m.pc_name FROM snapshots s JOIN masters m ON s.master_id=m.id WHERE s.id=?", (snap_b_id,)).fetchone()

    if not snap_a or not snap_b:
        return jsonify({"error": "Snapshot introuvable"}), 404

    def _logiciels_par_nom(raw):
        elements = json.loads(raw or "[]")
        if not isinstance(elements, list):
            raise ValueError("liste attendue")
        resultat = {}
        for element in elements:
            if not isinstance(element, dict) or not isinstance(element.get("n"), str):
                raise ValueError("logiciel invalide")
            resultat[element["n"].lower()] = element
        return resultat

    try:
        sw_a = _logiciels_par_nom(snap_a["software_json"])
        sw_b = _logiciels_par_nom(snap_b["software_json"])
    except (TypeError, ValueError, KeyError):
        return jsonify({"error": "Snapshot illisible"}), 500

    all_keys = set(list(sw_a.keys()) + list(sw_b.keys()))
    results = []
    for k in sorted(all_keys):
        a = sw_a.get(k)
        b = sw_b.get(k)
        if a and b:
            results.append({"name": a["n"], "vA": a.get("v",""), "vB": b.get("v",""), "status": "common"})
        elif a:
            results.append({"name": a["n"], "vA": a.get("v",""), "vB": "-", "status": "only_a"})
        else:
            results.append({"name": b["n"], "vA": "-", "vB": b.get("v",""), "status": "only_b"})

    stats = {
        "common": sum(1 for r in results if r["status"] == "common"),
        "only_a": sum(1 for r in results if r["status"] == "only_a"),
        "only_b": sum(1 for r in results if r["status"] == "only_b"),
        "name_a": snap_a["pc_name"],
        "name_b": snap_b["pc_name"],
    }
    return jsonify({"results": results, "stats": stats})


@app.route("/api/flag", methods=["POST"])
def api_flag():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON invalide"}), 400
    try:
        master_id = int(data.get("master_id"))
        important = int(data.get("important", 0) or 0)
        is_licensed = int(data.get("is_licensed", 0) or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "master_id, important et is_licensed doivent etre numeriques"}), 400
    sw_name = str(data.get("name") or "").strip()
    note = str(data.get("note") or "")
    license_type = str(data.get("license_type") or "").strip()
    if not sw_name:
        return jsonify({"error": "Le nom du logiciel est obligatoire"}), 400
    if important not in (0, 1) or is_licensed not in (0, 1):
        return jsonify({"error": "important et is_licensed doivent valoir 0 ou 1"}), 400
    if license_type not in ("", "reseau", "fichier_local", "numero_serie_contrat", "mot_de_passe"):
        return jsonify({"error": "Type de licence invalide"}), 400

    db = get_db()
    master = db.execute(
        "SELECT id FROM masters WHERE id = ? AND workflow_type = 'inventory'",
        (master_id,),
    ).fetchone()
    if not master:
        return jsonify({"error": "Master introuvable"}), 404
    # Un profil sans droit sur les données sensibles peut cocher « important »
    # sans jamais écraser la note, le type de licence ou le drapeau de licence.
    if not _voir_sensible():
        existant = db.execute(
            "SELECT note, is_licensed, license_type FROM software_flags "
            "WHERE master_id = ? AND software_name = ?",
            (master_id, sw_name),
        ).fetchone()
        if existant:
            note = str(existant["note"] or "")
            is_licensed = int(existant["is_licensed"] or 0)
            license_type = str(existant["license_type"] or "").strip()
        else:
            note = ""
            is_licensed = 0
            license_type = ""
    db.execute("""
        INSERT INTO software_flags (master_id, software_name, is_important, note, is_licensed, license_type)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(master_id, software_name)
        DO UPDATE SET is_important=?, note=?, is_licensed=?, license_type=?
    """, (master_id, sw_name, important, note, is_licensed, license_type, important, note, is_licensed, license_type))
    _audit(
        db,
        "flag",
        "master",
        master_id,
        sw_name,
        (
            f"important={'oui' if important else 'non'}, "
            f"licence={'oui' if is_licensed else 'non'}"
            + (f", type {license_type}" if license_type else "")
        ),
    )
    db.commit()
    return jsonify({"ok": True})


# ===== FABSUITE API (inter-apps) =====
@app.route("/api/fabsuite/status")
def fabsuite_status():
    db = get_db()
    count, snaps = _suite_counts(db)
    charge = {
        "app": "FabInventory",
        "status": "ok",
        "masters": count,
        "snapshots": snaps,
    }
    # État SSO / local / secours : lecture en cache, aucun appel réseau ici.
    charge.update(sso_mode.etat_pour_sante())
    return jsonify(charge)


# ── SÉLECTEUR DE PROFIL FABLAB SUITE (pièce 3 du plan SSO) ───────────────────
# Enregistré en fin de module volontairement : les empreintes CodeQL des alertes
# connues de ce fichier sont liées aux numéros de ligne, et insérer le bloc en
# tête les décalait toutes (20 fausses « nouvelles » alertes sur la PR).
# Le composant vit dans `fabsuite_core/profile.py` — copie identique aux quatre
# autres applications : gabarit, CSS, JS et changement de profil. Son
# `app_context_processor` fournit `fs_profil` à toutes les pages ; il n'ajoute
# aucune exigence de connexion et ne touche à aucune route existante.
from flask import Blueprint  # noqa: E402
from fabsuite_core.profile import create_profile_blueprint  # noqa: E402
from fabsuite_core.access_policy import (  # noqa: E402
    create_access_blueprint,
    init_access_policy,
)

app.register_blueprint(create_profile_blueprint())

# Politique d'accès commune : page de réglages /acces-admin, API et
# confirmation ponctuelle du mot de passe admin (vérifié sur le compte local).
app.register_blueprint(create_access_blueprint())

# Le composant cherche `fabsuite_admin.login` / `fabsuite_admin.logout`.
# FabInventory garde ses routes historiques `/admin/login` et `/admin/logout` :
# ce plan d'alias expose la sortie sous le nom attendu, sans dupliquer la page
# ni le traitement. `login` reste absent volontairement : `profile` retombe
# alors sur `/admin/login`, ce qui est le formulaire local existant.
fabsuite_admin_alias = Blueprint("fabsuite_admin", __name__)


@fabsuite_admin_alias.route("/fabsuite/deconnexion", endpoint="logout")
def _alias_deconnexion():
    return redirect(url_for("admin_logout"))


app.register_blueprint(fabsuite_admin_alias)

# ── SSO FABDESK : PARCOURS OIDC ET MODE LOCAL / SECOURS (P57, P58) ───────────
# FabInventory a désormais le même parcours OIDC que les quatre autres apps
# (`/oidc/login`, `/oidc/callback`). Le module partagé peut donc masquer aussi sa
# page de connexion locale en mode `sso`, comme ailleurs, et son bandeau de
# secours s'affiche sur les pages autonomes.
from fabsuite_core.identity import auteur_courant  # noqa: E402
from fabsuite_core import sso_mode  # noqa: E402
from fabsuite_core.sso_mode import init_sso_mode  # noqa: E402
from oidc_routes import init_oidc_sso  # noqa: E402


init_oidc_sso(app)

# Droits réels : profils de l'Annuaire rattachés aux comptes Keycloak.
from fabsuite_core.droits import installer_droits  # noqa: E402

installer_droits(app, app_label="FabInventory", local_role_requis=True)

init_sso_mode(
    app,
    login_paths=("/admin/login",),
)


# ── POLITIQUE D'ACCÈS COMMUNE (identifiants d'action du document Steven) ────
def _confirmer_mot_de_passe_admin_acces(password):
    """Vérifie le mot de passe admin local sans toucher à la session."""
    ip = _client_ip()
    retry_after = _login_retry_after(ip)
    if retry_after:
        minutes = max(1, (retry_after + 59) // 60)
        return False, (
            "Trop de tentatives. Réessayez dans "
            f"{minutes} minute{'s' if minutes > 1 else ''}."
        )
    db = get_db()
    # Le compte de la session (admin secondaire ou compte historique `admin`),
    # comme pour le changement de mot de passe et la connexion.
    user, _ = _admin_du_changement(db)
    if (
        not user
        or not user["is_active"]
        or user["role"] != ROLE_ADMIN
        or not check_password_hash(user["password_hash"], password or "")
    ):
        _record_login_failure(ip)
        return False, "Mot de passe administrateur incorrect."
    _clear_login_failures(ip)
    return True, ""


def _action_admin_settings():
    """Le formulaire de changement de mot de passe reste un geste d'auth."""
    if request.form.get("old_password") or request.form.get("new_password"):
        return None
    return "fabinventory.admin.space"


def _action_export_search(args=None):
    """Seule la recherche au format CSV est un export ; la page reste libre."""
    source = args if args is not None else request.args
    if (source.get("export") or "").strip().lower() == "csv":
        return "suite.screen_export"
    return None


FABINVENTORY_ACCESS_ROUTES = {
    # Gestes quotidiens : masters, logiciels, préparation, feuille de route,
    # snapshots, validation des demandes d'installation.
    "master_new": "fabinventory.master.create_edit",
    "master_update": "fabinventory.master.create_edit",
    "master_edit": "fabinventory.master.create_edit",
    "master_followups": "fabinventory.master.create_edit",
    "upload": "fabinventory.master.create_edit",
    "master_software_manual_add": "fabinventory.master.software",
    "api_flag": "fabinventory.preparation",
    "preparation_list_save": "fabinventory.preparation",
    "preparation_list_apply": "fabinventory.preparation",
    "roadmap_apply_minimal_pack": "fabinventory.preparation",
    "master_export_importants_checklist_save": "fabinventory.preparation",
    "master_roadmap_from_importants": "fabinventory.preparation",
    "roadmap_add_item": "fabinventory.roadmap.edit",
    "roadmap_update_item": "fabinventory.roadmap.edit",
    "roadmap_toggle_item": "fabinventory.roadmap.edit",
    "minimal_pack_add_item": "fabinventory.roadmap.edit",
    "minimal_pack_update_item": "fabinventory.roadmap.edit",
    "snapshot_delete": "fabinventory.snapshot",
    # Proposés : suppressions et validation des demandes
    "master_delete": "fabinventory.master.delete",
    "master_software_manual_delete": "fabinventory.master.software.remove",
    "roadmap_delete_item": "fabinventory.preparation.delete",
    "minimal_pack_delete_item": "fabinventory.preparation.delete",
    "preparation_list_delete": "fabinventory.preparation.delete",
    "api_admin_update_demande": "fabinventory.request.review",
    # Toujours protégés : espace admin
    "admin_logiciels_add": "fabinventory.admin.catalog",
    "admin_logiciels_edit": "fabinventory.admin.catalog",
    "admin_logiciels_delete": "fabinventory.admin.catalog",
    "admin_logiciels_version_add": "fabinventory.admin.catalog",
    "admin_logiciels_version_delete": "fabinventory.admin.catalog",
    "admin_logiciels_plugin_add": "fabinventory.admin.catalog",
    "admin_logiciels_plugin_delete": "fabinventory.admin.catalog",
    "admin_logiciels_alias_add": "fabinventory.admin.catalog",
    "admin_logiciels_alias_delete": "fabinventory.admin.catalog",
    "admin_wiki_save": "fabinventory.admin.space",
    "admin_accounts_add": "fabinventory.admin.space",
    "admin_accounts_password": "fabinventory.admin.space",
    "admin_accounts_toggle": "fabinventory.admin.space",
    "admin_audit_log": "fabinventory.admin.space",
    "admin_settings": _action_admin_settings,
    "admin_trash_purge": "fabinventory.admin.trash",
    "admin_trash_restore": "fabinventory.admin.trash",
    "admin_reindex_software": "fabinventory.admin.backup",
    "admin_backup_restore": "fabinventory.admin.backup",
}

# Droits du profil Annuaire : pages et lectures, y compris les champs
# sensibles masqués côté serveur quand le profil n'a pas la case dédiée.
FABINVENTORY_DROITS_ROUTES = {
    "index": "fabinventory.consulter",
    "master_detail": "fabinventory.consulter",
    "master_evolution": "fabinventory.consulter",
    "snapshot_detail": "fabinventory.consulter",
    "compare": "fabinventory.consulter",
    "search_multi_master": "fabinventory.consulter",
    "roadmaps_index": "fabinventory.consulter",
    "master_roadmap": "fabinventory.consulter",
    "master_roadmap_print": "fabinventory.consulter",
    "minimal_pack_page": "fabinventory.consulter",
    "fleet_health": "fabinventory.consulter",
    "api_software_list": "fabinventory.consulter",
    "api_category_stats": "fabinventory.consulter",
    "api_compare": "fabinventory.consulter",
    # Données sensibles : notes, licences, URL, réseau, série, domaine.
    "network_registry": "fabinventory.sensitive.view",
    "parc_reports": "fabinventory.sensitive.view",
    "parc_reports_importants_checklist": "fabinventory.sensitive.view",
    "parc_reports_licences_csv": "fabinventory.sensitive.view",
    "parc_reports_importants_csv": "fabinventory.sensitive.view",
    "parc_reports_importants_pdf": "fabinventory.sensitive.view",
    "master_history": "fabinventory.sensitive.view",
    "master_history_csv": "fabinventory.sensitive.view",
    "master_history_pdf": "fabinventory.sensitive.view",
    "master_export": "fabinventory.sensitive.view",
    "master_export_importants": "fabinventory.sensitive.view",
    "master_export_importants_checklist": "fabinventory.sensitive.view",
    "master_export_importants_checklist_csv": "fabinventory.sensitive.view",
    "master_export_importants_pdf": "fabinventory.sensitive.view",
    "master_followups": "fabinventory.sensitive.view",
    "master_new": "fabinventory.master.create_edit",
    "upload": "fabinventory.master.create_edit",
    "master_update": "fabinventory.master.create_edit",
    "master_edit": "fabinventory.master.create_edit",
    "master_export_importants_checklist": "suite.screen_export",
    "download_master_script": "fabinventory.master.create_edit",
    "download_master_launcher": "fabinventory.master.create_edit",
    "download_master_bundle": "fabinventory.master.create_edit",
    # Espace /admin : réservé aux profils qui portent une case d'administration.
    "admin_dashboard": (
        "fabinventory.admin.catalog", "fabinventory.admin.space",
        "fabinventory.admin.trash", "fabinventory.admin.backup",
    ),
    "admin_settings": "fabinventory.admin.space",
    "admin_masters": "fabinventory.admin.space",
    "admin_demandes": "fabinventory.request.review",
    "api_admin_demande_details": "fabinventory.request.review",
    "admin_logiciels": "fabinventory.admin.catalog",
    "admin_wiki": "fabinventory.admin.space",
    "admin_export_pdf": "fabinventory.sensitive.view",
    "admin_accounts": "fabinventory.admin.space",
    "admin_audit_export": "fabinventory.admin.space",
    "admin_backup": "fabinventory.admin.backup",
    "admin_backup_download": "fabinventory.admin.backup",
    "admin_trash": "fabinventory.admin.trash",
}


def _masquer_roadmap(items, sensible):
    """Vide URL, notes et type de licence si le profil n'y a pas droit."""
    if sensible:
        return [dict(item) for item in items]
    masques = []
    for item in items:
        ligne = dict(item)
        for cle in ("install_url", "note_text", "note", "license_type"):
            if cle in ligne:
                ligne[cle] = ""
        masques.append(ligne)
    return masques


# Routes GET d'export CSV/PDF branchées sur la confirmation admin.
FABINVENTORY_ACCESS_EXPORT_ROUTES = {
    "admin_audit_export": "suite.screen_export",
    "parc_reports_licences_csv": "suite.screen_export",
    "parc_reports_importants_csv": "suite.screen_export",
    "parc_reports_importants_pdf": "suite.screen_export",
    "master_export": "suite.screen_export",
    "master_export_importants": "suite.screen_export",
    "master_export_importants_checklist_csv": "suite.screen_export",
    "master_export_importants_pdf": "suite.screen_export",
    "master_history_csv": "suite.screen_export",
    "master_history_pdf": "suite.screen_export",
    "search_multi_master": _action_export_search,
}


init_access_policy(
    app,
    app_name="fabinventory",
    action_routes=FABINVENTORY_ACCESS_ROUTES,
    export_routes=FABINVENTORY_ACCESS_EXPORT_ROUTES,
    droit_routes=FABINVENTORY_DROITS_ROUTES,
    fallback_file=os.path.join(os.path.dirname(DB_PATH), "access_policy.json"),
    accent="#fea087",
    confirm_password=_confirmer_mot_de_passe_admin_acces,
)


@app.context_processor
def _injecter_sante_sso():
    """État SSO affiché sur la page de santé, sans alourdir les autres pages."""
    if request.endpoint != "fleet_health":
        return {}
    return {"fs_sso_sante": sso_mode.etat_pour_sante()}


if __name__ == "__main__":
    from fabsuite_core.config import debug_enabled

    port = int(os.environ.get("PORT", 5590))
    app.run(host="0.0.0.0", port=port, debug=debug_enabled())
