"""FabHome v1.7.1 — Couche base de données SQLite."""

import sqlite3
import os
import json
import logging
import re
from datetime import date
from fabsuite_core import adresses
from fabsuite_core.pronote import enabled as pronote_enabled
import annuaire_catalogue
from fabsuite_core.schema import (
    assert_min_schema_version,
    get_schema_version,
    stamp_schema_version,
)

logger = logging.getLogger(__name__)

DB_PATH = os.environ.get('FABHOME_DB', 'data/fabhome.db')
FABHOME_SCHEMA_VERSION = 2026122301

# Raccourcis du lanceur installés à la première ouverture. Ce sont des
# destinations de départ : l'admin les renomme, change leur URL ou les
# supprime depuis /raccourcis.
SHORTCUT_ICON_DEFAULT = 'bi-link-45deg'
SHORTCUT_GROUP_DEFAULT_NAME = 'Mes raccourcis'
# Palette unique des raccourcis : clé stockée en base, libellé affiché et
# couleur. Le CSS et les routes en dérivent ; ne pas dupliquer ces hex ailleurs.
SHORTCUT_PALETTE = (
    ('bleu', 'Bleu', '#2f5fe0'),
    ('vert', 'Vert', '#1f9d55'),
    ('violet', 'Violet', '#7c5cd6'),
    ('orange', 'Orange', '#e07a1f'),
    ('cyan', 'Cyan', '#0e9aa7'),
)
SHORTCUT_COLORS = tuple(key for key, _label, _hex in SHORTCUT_PALETTE)
PRONOTE_SHORTCUT = (
    'Pronote vie scolaire', 'https://www.pronote.com', 'bi-calendar-check',
)
DEFAULT_SHORTCUTS = (
    PRONOTE_SHORTCUT,
    ('Mon Bureau Numérique', 'https://www.monbureaunumerique.fr', 'bi-globe'),
    ('GitHub FabLab', 'https://github.com/fablabloritz-coder/Fablab-Suite', 'bi-code-slash'),
    ('FabDesk', 'https://fabdesk.loritz.fr', 'bi-layers'),
    ('pc21.fr', 'https://www.pc21.fr', 'bi-cart'),
    ('Messagerie académique', 'https://messagerie.ac-nancy-metz.fr', 'bi-envelope'),
)


def default_shortcuts():
    """Raccourcis installés au premier lancement, Pronote masqué s'il est coupé."""
    if pronote_enabled():
        return DEFAULT_SHORTCUTS
    return tuple(item for item in DEFAULT_SHORTCUTS if item != PRONOTE_SHORTCUT)


def is_pronote_shortcut(shortcut):
    """Reconnaît le raccourci Pronote par son URL ou son nom historiques."""
    if not shortcut:
        return False
    url = str(shortcut.get('url') or '').casefold()
    name = str(shortcut.get('name') or '').casefold()
    return 'pronote' in url or 'index-education' in url or name == 'pronote vie scolaire'


def get_db():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    # Attend jusqu'a 5 s qu'une ecriture concurrente libere la base au lieu
    # d'echouer immediatement sur "database is locked".
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS profiles (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL UNIQUE,
            icon       TEXT    NOT NULL DEFAULT '👤',
            color      TEXT    NOT NULL DEFAULT '#6c757d',
            created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS settings (
            profile_id INTEGER NOT NULL DEFAULT 1,
            key        TEXT    NOT NULL,
            value      TEXT    NOT NULL DEFAULT '',
            PRIMARY KEY (profile_id, key),
            FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS pages (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL DEFAULT 1,
            name       TEXT    NOT NULL DEFAULT 'Accueil',
            icon       TEXT    NOT NULL DEFAULT 'bi-house',
            sort_order INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS groups_ (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            page_id    INTEGER NOT NULL DEFAULT 1,
            name       TEXT    NOT NULL,
            icon       TEXT    NOT NULL DEFAULT 'bi-folder',
            col_span   INTEGER NOT NULL DEFAULT 1,
            row_span   INTEGER NOT NULL DEFAULT 1,
            grid_col   INTEGER NOT NULL DEFAULT 0,
            grid_row   INTEGER NOT NULL DEFAULT -1,
            sort_order INTEGER NOT NULL DEFAULT 0,
            background_color TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (page_id) REFERENCES pages(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS links (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id     INTEGER NOT NULL,
            name         TEXT    NOT NULL,
            url          TEXT    NOT NULL,
            icon         TEXT    NOT NULL DEFAULT 'bi-link-45deg',
            description  TEXT    NOT NULL DEFAULT '',
            sort_order   INTEGER NOT NULL DEFAULT 0,
            check_status INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (group_id) REFERENCES groups_(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS widgets (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL DEFAULT 1,
            type       TEXT    NOT NULL,
            config     TEXT    NOT NULL DEFAULT '{}',
            enabled    INTEGER NOT NULL DEFAULT 1,
            sort_order INTEGER NOT NULL DEFAULT 0,
            UNIQUE(profile_id, type),
            FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS group_widgets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            page_id     INTEGER NOT NULL DEFAULT 1,
            type        TEXT    NOT NULL,
            config      TEXT    NOT NULL DEFAULT '{}',
            icon_size   TEXT    NOT NULL DEFAULT 'medium',
            text_size   TEXT    NOT NULL DEFAULT 'medium',
            col_span    INTEGER NOT NULL DEFAULT 1,
            row_span    INTEGER NOT NULL DEFAULT 1,
            grid_col    INTEGER NOT NULL DEFAULT 0,
            grid_row    INTEGER NOT NULL DEFAULT -1,
            background_color TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (page_id) REFERENCES pages(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS services (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            type       TEXT    NOT NULL DEFAULT 'generic',
            url        TEXT    NOT NULL DEFAULT '',
            api_key    TEXT    NOT NULL DEFAULT '',
            config     TEXT    NOT NULL DEFAULT '{}',
            enabled    INTEGER NOT NULL DEFAULT 1,
            sort_order INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_links_group ON links(group_id);
        CREATE TABLE IF NOT EXISTS shortcut_groups (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            visible    INTEGER NOT NULL DEFAULT 1,
            is_default INTEGER NOT NULL DEFAULT 0,
            created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS shortcuts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            url        TEXT    NOT NULL,
            icon       TEXT    NOT NULL DEFAULT 'bi-link-45deg',
            color      TEXT,
            group_id   INTEGER REFERENCES shortcut_groups(id) ON DELETE SET NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_shortcuts_order ON shortcuts(sort_order);

        CREATE TABLE IF NOT EXISTS suite_apps (
            id                     INTEGER PRIMARY KEY AUTOINCREMENT,
            url                    TEXT    NOT NULL UNIQUE,
            app_id                 TEXT    NOT NULL DEFAULT '',
            name                   TEXT    NOT NULL DEFAULT '',
            version                TEXT    NOT NULL DEFAULT '',
            suite_version          TEXT    NOT NULL DEFAULT '',
            description            TEXT    NOT NULL DEFAULT '',
            icon                   TEXT    NOT NULL DEFAULT 'bi-app',
            color                  TEXT    NOT NULL DEFAULT '#6c757d',
            status                 TEXT    NOT NULL DEFAULT 'unknown',
            capabilities           TEXT    NOT NULL DEFAULT '[]',
            widgets_json           TEXT    NOT NULL DEFAULT '[]',
            notifications_endpoint TEXT    NOT NULL DEFAULT '',
            last_seen              TEXT    NOT NULL DEFAULT '',
            last_error             TEXT    NOT NULL DEFAULT '',
            background_url         TEXT    NOT NULL DEFAULT '',
            background_opacity     INTEGER NOT NULL DEFAULT 20,
            background_blur        INTEGER,
            background_vignette    INTEGER,
            background_color       TEXT,
            enabled                INTEGER NOT NULL DEFAULT 1
        );
        -- Annuaire : répertoire de référence des humains de la FabLab Suite.
        -- Les types ont un code stable et un libellé modifiable ; les
        -- humains ne sont jamais supprimés (statut archive).
        CREATE TABLE IF NOT EXISTS annuaire_meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS annuaire_types (
            code       TEXT PRIMARY KEY,
            libelle    TEXT NOT NULL,
            ordre      INTEGER NOT NULL DEFAULT 0,
            cree_le    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS annuaire_humains (
            id          TEXT PRIMARY KEY,
            nom         TEXT NOT NULL,
            prenom      TEXT NOT NULL DEFAULT '',
            courriel    TEXT NOT NULL DEFAULT '',
            type_code   TEXT NOT NULL,
            classe      TEXT NOT NULL DEFAULT '',
            acces       TEXT NOT NULL DEFAULT 'aucun'
                        CHECK (acces IN ('aucun', 'admin', 'partage', 'sso')),
            statut      TEXT NOT NULL DEFAULT 'actif'
                        CHECK (statut IN ('actif', 'archive')),
            telephone   TEXT NOT NULL DEFAULT '',
            note        TEXT NOT NULL DEFAULT '',
            pronote_id  TEXT NOT NULL DEFAULT '',
            date_naissance TEXT NOT NULL DEFAULT '',
            profil_code TEXT NOT NULL DEFAULT '',
            keycloak_sub TEXT NOT NULL DEFAULT '',
            keycloak_username TEXT NOT NULL DEFAULT '',
            cree_le     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            modifie_le  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (type_code) REFERENCES annuaire_types(code)
        );
        CREATE INDEX IF NOT EXISTS idx_annuaire_humains_statut
            ON annuaire_humains(statut);
        CREATE INDEX IF NOT EXISTS idx_annuaire_humains_type
            ON annuaire_humains(type_code);
        CREATE INDEX IF NOT EXISTS idx_annuaire_humains_nom
            ON annuaire_humains(nom, prenom);
        CREATE TABLE IF NOT EXISTS annuaire_annees (
            annee       TEXT PRIMARY KEY,
            active      INTEGER NOT NULL DEFAULT 0,
            ouverte_le  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS annuaire_historique_classes (
            humain_id       TEXT NOT NULL,
            annee_scolaire  TEXT NOT NULL,
            classe          TEXT NOT NULL DEFAULT '',
            type_code       TEXT NOT NULL DEFAULT '',
            type_libelle    TEXT NOT NULL DEFAULT '',
            enregistre_le   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (humain_id, annee_scolaire),
            FOREIGN KEY (humain_id) REFERENCES annuaire_humains(id)
        );
        -- Profils d'autorisations : un profil = un ensemble de droits cochés.
        -- Les profils système ne se suppriment jamais ; chaque personne porte
        -- un profil (profil_code vide = aucun droit).
        CREATE TABLE IF NOT EXISTS annuaire_profils_autorisations (
            code        TEXT PRIMARY KEY,
            nom         TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            systeme     INTEGER NOT NULL DEFAULT 0,
            ordre       INTEGER NOT NULL DEFAULT 0,
            cree_le     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            modifie_le  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS annuaire_profils_droits (
            profil_code TEXT NOT NULL,
            action      TEXT NOT NULL,
            PRIMARY KEY (profil_code, action),
            FOREIGN KEY (profil_code)
                REFERENCES annuaire_profils_autorisations(code)
                ON DELETE CASCADE
        );
        -- Règles de tri de l'Annuaire : conditions en ET, une action,
        -- ordre d'application. Livrées désactivées par défaut.
        CREATE TABLE IF NOT EXISTS annuaire_regles_tri (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            nom             TEXT NOT NULL,
            conditions_json TEXT NOT NULL DEFAULT '[]',
            action          TEXT NOT NULL,
            actif           INTEGER NOT NULL DEFAULT 0,
            ordre           INTEGER NOT NULL DEFAULT 0,
            cree_le         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            modifie_le      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        -- Classements issus de l'application des règles actives. Aucune
        -- ligne de cette table ne crée ni ne modifie un lien de correspondance.
        CREATE TABLE IF NOT EXISTS annuaire_tri_classements (
            cible_type  TEXT NOT NULL,
            cible_id    TEXT NOT NULL,
            regle_id    INTEGER NOT NULL,
            regle_nom   TEXT NOT NULL,
            action      TEXT NOT NULL,
            applique_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (cible_type, cible_id)
        );
        CREATE INDEX IF NOT EXISTS idx_annuaire_tri_classements_regle
            ON annuaire_tri_classements(regle_id);
    ''')

    # ── Migrations ────────────────────────────────────────
    
    # Migration profils : ajouter profile_id aux anciennes tables
    pages_cols = [r[1] for r in conn.execute("PRAGMA table_info(pages)").fetchall()]
    if 'profile_id' not in pages_cols:
        conn.execute('ALTER TABLE pages ADD COLUMN profile_id INTEGER NOT NULL DEFAULT 1')
    
    widgets_cols = [r[1] for r in conn.execute("PRAGMA table_info(widgets)").fetchall()]
    if 'profile_id' not in widgets_cols:
        conn.execute('ALTER TABLE widgets ADD COLUMN profile_id INTEGER NOT NULL DEFAULT 1')

    # Migration widgets : l'ancien schéma avait UNIQUE(type), le nouveau a UNIQUE(profile_id, type)
    # Vérifier si l'ancien index unique existe et recréer la table si nécessaire
    indexes = conn.execute("PRAGMA index_list(widgets)").fetchall()
    needs_widget_rebuild = False
    for idx in indexes:
        idx_info = conn.execute(f"PRAGMA index_info({idx['name']})").fetchall()
        col_names = [row['name'] for row in idx_info]
        if col_names == ['type'] and idx['unique']:
            needs_widget_rebuild = True
            break
    if needs_widget_rebuild:
        old_widgets = conn.execute('SELECT profile_id, type, config, enabled, sort_order FROM widgets').fetchall()
        conn.execute('DROP TABLE widgets')
        conn.execute('''
            CREATE TABLE widgets (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL DEFAULT 1,
                type       TEXT    NOT NULL,
                config     TEXT    NOT NULL DEFAULT '{}',
                enabled    INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                UNIQUE(profile_id, type),
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            )
        ''')
        for w in old_widgets:
            conn.execute(
                'INSERT OR IGNORE INTO widgets (profile_id, type, config, enabled, sort_order) VALUES (?,?,?,?,?)',
                (w['profile_id'], w['type'], w['config'], w['enabled'], w['sort_order']))
    
    settings_cols = [r[1] for r in conn.execute("PRAGMA table_info(settings)").fetchall()]
    if settings_cols and settings_cols[0] != 'profile_id':
        # Migration depuis l'ancien format settings (key TEXT PRIMARY KEY)
        old_settings = conn.execute('SELECT key, value FROM settings').fetchall()
        conn.execute('DROP TABLE settings')
        conn.execute('''
            CREATE TABLE settings (
                profile_id INTEGER NOT NULL DEFAULT 1,
                key        TEXT    NOT NULL,
                value      TEXT    NOT NULL DEFAULT '',
                PRIMARY KEY (profile_id, key),
                FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            )
        ''')
        for key, value in old_settings:
            conn.execute('INSERT INTO settings (profile_id, key, value) VALUES (1, ?, ?)', (key, value))
    
    cols = [r[1] for r in conn.execute("PRAGMA table_info(groups_)").fetchall()]
    if 'col_span' not in cols:
        conn.execute('ALTER TABLE groups_ ADD COLUMN col_span INTEGER NOT NULL DEFAULT 1')
    if 'row_span' not in cols:
        conn.execute('ALTER TABLE groups_ ADD COLUMN row_span INTEGER NOT NULL DEFAULT 1')
    if 'grid_col' not in cols:
        conn.execute('ALTER TABLE groups_ ADD COLUMN grid_col INTEGER NOT NULL DEFAULT 0')
    if 'page_id' not in cols:
        conn.execute('ALTER TABLE groups_ ADD COLUMN page_id INTEGER NOT NULL DEFAULT 1')

    # Les index dépendants de profile_id doivent être créés après migration.
    conn.execute('CREATE INDEX IF NOT EXISTS idx_pages_profile ON pages(profile_id)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_widgets_profile ON widgets(profile_id)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_groups_page ON groups_(page_id)')

    needs_placement = 'grid_row' not in cols
    if needs_placement:
        conn.execute('ALTER TABLE groups_ ADD COLUMN grid_row INTEGER NOT NULL DEFAULT -1')
        existing = conn.execute('SELECT id FROM groups_ ORDER BY sort_order, id').fetchall()
        gcols = 4
        for i, row in enumerate(existing):
            r = i // gcols
            c = i % gcols
            conn.execute('UPDATE groups_ SET grid_row=?, grid_col=? WHERE id=?',
                         (r, c, row[0]))

    if 'icon_size' not in cols:
        conn.execute("ALTER TABLE groups_ ADD COLUMN icon_size TEXT NOT NULL DEFAULT 'medium'")
    if 'text_size' not in cols:
        conn.execute("ALTER TABLE groups_ ADD COLUMN text_size TEXT NOT NULL DEFAULT 'medium'")
    if 'background_color' not in cols:
        conn.execute("ALTER TABLE groups_ ADD COLUMN background_color TEXT NOT NULL DEFAULT ''")

    # Migration group_widgets : old schema had group_id, new schema has page_id + grid columns
    gw_cols = [r[1] for r in conn.execute("PRAGMA table_info(group_widgets)").fetchall()]
    if gw_cols and 'group_id' in gw_cols and 'page_id' not in gw_cols:
        conn.execute('DROP TABLE group_widgets')
        conn.execute('''
            CREATE TABLE group_widgets (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                page_id     INTEGER NOT NULL DEFAULT 1,
                type        TEXT    NOT NULL,
                config      TEXT    NOT NULL DEFAULT '{}',
                icon_size   TEXT    NOT NULL DEFAULT 'medium',
                text_size   TEXT    NOT NULL DEFAULT 'medium',
                col_span    INTEGER NOT NULL DEFAULT 1,
                row_span    INTEGER NOT NULL DEFAULT 1,
                grid_col    INTEGER NOT NULL DEFAULT 0,
                grid_row    INTEGER NOT NULL DEFAULT -1,
                background_color TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (page_id) REFERENCES pages(id) ON DELETE CASCADE
            )
        ''')

    gw_cols = [r[1] for r in conn.execute("PRAGMA table_info(group_widgets)").fetchall()]
    if 'background_color' not in gw_cols:
        conn.execute("ALTER TABLE group_widgets ADD COLUMN background_color TEXT NOT NULL DEFAULT ''")

    suite_cols = [r[1] for r in conn.execute("PRAGMA table_info(suite_apps)").fetchall()]
    if 'background_url' not in suite_cols:
        conn.execute("ALTER TABLE suite_apps ADD COLUMN background_url TEXT NOT NULL DEFAULT ''")
    if 'background_opacity' not in suite_cols:
        conn.execute('ALTER TABLE suite_apps ADD COLUMN background_opacity INTEGER NOT NULL DEFAULT 20')
    if 'background_blur' not in suite_cols:
        conn.execute('ALTER TABLE suite_apps ADD COLUMN background_blur INTEGER')
    if 'background_vignette' not in suite_cols:
        conn.execute('ALTER TABLE suite_apps ADD COLUMN background_vignette INTEGER')
    if 'background_color' not in suite_cols:
        conn.execute('ALTER TABLE suite_apps ADD COLUMN background_color TEXT')

    shortcuts_cols = [r[1] for r in conn.execute(
        "PRAGMA table_info(shortcuts)").fetchall()]
    if 'color' not in shortcuts_cols:
        conn.execute('ALTER TABLE shortcuts ADD COLUMN color TEXT')
    if 'group_id' not in shortcuts_cols:
        conn.execute(
            'ALTER TABLE shortcuts ADD COLUMN group_id INTEGER '
            'REFERENCES shortcut_groups(id) ON DELETE SET NULL')
    conn.execute(
        'CREATE INDEX IF NOT EXISTS idx_shortcuts_group '
        'ON shortcuts(group_id)')

    default_group_id = _default_shortcut_group_id(conn)
    # Les raccourcis créés avant les groupes n'ont pas de rattachement :
    # ils rejoignent le groupe par défaut sans être dupliqués ni supprimés.
    conn.execute(
        'UPDATE shortcuts SET group_id=? WHERE group_id IS NULL',
        (default_group_id,))

    schema_version = get_schema_version(conn)
    if schema_version < 2026042802:
        # 1.11.0 utilisait 15 % par défaut : aligner une fois les apps encore
        # sur cette valeur, sans toucher aux opacités choisies manuellement.
        conn.execute(
            'UPDATE suite_apps SET background_opacity=? '
            'WHERE background_opacity=15',
            (SUITE_BACKGROUND_OPACITY_DEFAULT,))

    if schema_version < 2026120501:
        # 1.17.0 utilisait 2 px, 14 % de voile et 45 % de vignettage : aligner
        # une fois les profils encore sur ces valeurs de base, sans toucher aux
        # réglages choisis par l'utilisateur.
        for key, previous, value in (
            ('launchpad_blur', '2', SUITE_BLUR_DEFAULT),
            ('launchpad_tint', '14', SUITE_TINT_DEFAULT),
            ('launchpad_vignette', '45', SUITE_VIGNETTE_DEFAULT),
        ):
            conn.execute(
                'UPDATE settings SET value=? WHERE key=? AND value=?',
                (str(value), key, previous))

    if schema_version < 2026120602:
        legacy = {}
        for key in ('launchpad_blur', 'launchpad_vignette'):
            row = conn.execute(
                'SELECT value FROM settings WHERE key=? '
                'ORDER BY profile_id LIMIT 1', (key,)).fetchone()
            if row and str(row['value']).strip():
                legacy[key] = row['value']
        for row in conn.execute(
                'SELECT id, background_blur, background_vignette, '
                'background_opacity, background_color, color '
                'FROM suite_apps').fetchall():
            sets, params = [], []
            if ('launchpad_blur' in legacy
                    and row['background_blur'] is None):
                sets.append('background_blur=?')
                params.append(clamp_suite_blur(legacy['launchpad_blur']))
            if ('launchpad_vignette' in legacy
                    and row['background_vignette'] is None):
                sets.append('background_vignette=?')
                params.append(clamp_suite_vignette(
                    legacy['launchpad_vignette']))
            if (not (row['background_color'] or '').strip()
                    and (row['color'] or '').strip()):
                sets.append('background_color=?')
                params.append(row['color'])
            if sets:
                params.append(row['id'])
                conn.execute(
                    'UPDATE suite_apps SET ' + ', '.join(sets) + ' WHERE id=?',
                    params)

    if schema_version < 2026120702:
        # 1.36.0 laissait les cartes d'outils sans flou (0 px) par défaut.
        # Aligner une seule fois les réglages jamais modifiés (NULL ou 0) sur
        # le nouveau défaut ; 1..10 restent intacts, y compris un 0 choisi
        # après cette migration puisque le bloc ne sera plus rejoué.
        conn.execute(
            'UPDATE suite_apps SET background_blur=? '
            'WHERE background_blur IS NULL OR background_blur=0',
            (SUITE_BLUR_DEFAULT,))

    # Retrait définitif de CalDAV : les anciennes URL, identifiants et
    # mots de passe ne servent plus, et les widgets calendrier ne peuvent
    # plus être rendus. Le nettoyage est idempotent et ne touche qu'à ces
    # clés et qu'aux widgets de type 'calendar'.
    conn.execute(
        "DELETE FROM settings WHERE key IN "
        "('caldav_url', 'caldav_username', 'caldav_password')")
    conn.execute("DELETE FROM widgets WHERE type='calendar'")
    conn.execute("DELETE FROM group_widgets WHERE type='calendar'")

    # Toujours créer l'index après migration (que ce soit fresh ou migré)
    conn.execute('CREATE INDEX IF NOT EXISTS idx_grid_widgets_page ON group_widgets(page_id)')

    # Profil par défaut
    if not conn.execute('SELECT 1 FROM profiles LIMIT 1').fetchone():
        conn.execute("INSERT INTO profiles (id, name, icon, color) VALUES (1, 'Principal', '👤', '#0d6efd')")
    
    # Page par défaut pour profil 1
    if not conn.execute('SELECT 1 FROM pages WHERE profile_id=1 LIMIT 1').fetchone():
        conn.execute("INSERT INTO pages (id, profile_id, name, icon, sort_order) VALUES (1, 1, 'Accueil', 'bi-house', 0)")

    # ── Réglages par défaut ───────────────────────────────
    for k, v in {
        'title': "Ma Page d'Accueil",
        'theme': 'auto',
        'home_mode': 'grid',
        'background_url': '',
        'search_provider': 'google',
        'grid_cols': '4',
        'grid_rows': '3',
        'camera_urls': '',
        'refresh_interval': '30',
        'launchpad_vignette': str(SUITE_VIGNETTE_DEFAULT),
        'launchpad_blur': str(SUITE_BLUR_DEFAULT),
        'launchpad_tint': str(SUITE_TINT_DEFAULT),
        'welcome_name': 'Steven',
    }.items():
        conn.execute('INSERT OR IGNORE INTO settings (profile_id, key, value) VALUES (1, ?, ?)', (k, v))

    # Une seule fois : 'dark' était le défaut historique et rien ne permet de
    # le distinguer d'un ancien choix explicite. On repasse donc les bases
    # encore sombres en Auto ; ensuite tout choix (bascule ou tableau de bord)
    # est conservé et n'est plus jamais écrasé.
    if not conn.execute(
            "SELECT 1 FROM settings WHERE key='theme_auto_migrated' LIMIT 1").fetchone():
        conn.execute(
            "UPDATE settings SET value='auto' WHERE key='theme' AND value='dark'")
        conn.execute(
            "INSERT OR IGNORE INTO settings (profile_id, key, value) "
            "VALUES (1, 'theme_auto_migrated', '1')")

    for wtype, cfg, en, order in [
        ('search',   '{"provider":"google"}', 1, 0),
        ('clock',    '{}', 1, 1),
        ('weather',  '{"latitude":48.69,"longitude":6.18,"city":"Nancy"}', 0, 2),
        ('health',   '{}', 0, 3),
        ('camera',   '{"streams":[]}', 0, 5),
    ]:
        conn.execute(
            'INSERT OR IGNORE INTO widgets (profile_id, type, config, enabled, sort_order) VALUES (1,?,?,?,?)',
            (wtype, cfg, en, order))

    # Raccourcis du lanceur : installés une seule fois. Un admin qui vide la
    # liste ne la voit pas réapparaître au redémarrage (marqueur en settings).
    if not conn.execute(
            "SELECT 1 FROM settings WHERE key='shortcuts_seeded' LIMIT 1").fetchone():
        if not conn.execute('SELECT 1 FROM shortcuts LIMIT 1').fetchone():
            for order, (name, url, icon) in enumerate(default_shortcuts()):
                conn.execute(
                    'INSERT INTO shortcuts '
                    '(name, url, icon, group_id, sort_order) '
                    'VALUES (?,?,?,?,?)',
                    (name, url, icon, default_group_id, order))
        conn.execute(
            "INSERT OR IGNORE INTO settings (profile_id, key, value) "
            "VALUES (1, 'shortcuts_seeded', '1')")

    # Annuaire : types de départ et année scolaire courante (une seule valeur
    # pour tout l'Annuaire). Les libellés restent modifiables dans FabHome.
    # Migration idempotente : seuls les types manquants sont ajoutés, sans
    # toucher aux types existants ni aux libellés renommés par l'admin. Un
    # libellé déjà présent sous un autre code n'est pas dupliqué.
    def _fold_type(value):
        import unicodedata
        text = unicodedata.normalize('NFKD', str(value or ''))
        text = ''.join(ch for ch in text if not unicodedata.combining(ch))
        return ' '.join(text.casefold().split())

    # Annuaire : profils d'autorisations. Migration idempotente : la colonne
    # profil_code des fiches existantes reste vide (aucun droit) et les profils
    # par défaut ne sont semés que sur une base qui n'en a encore aucun.
    humains_cols = [r[1] for r in conn.execute(
        'PRAGMA table_info(annuaire_humains)').fetchall()]
    if 'profil_code' not in humains_cols:
        conn.execute(
            "ALTER TABLE annuaire_humains ADD COLUMN profil_code "
            "TEXT NOT NULL DEFAULT ''")
    conn.execute('CREATE INDEX IF NOT EXISTS idx_annuaire_humains_profil '
                 'ON annuaire_humains(profil_code)')
    # Rattachement au compte Keycloak : l'identifiant stable (sub) est unique
    # parmi les fiches rattachées ; un compte ne pointe jamais sur deux
    # personnes. Les chaînes vides (personnes sans compte) restent libres.
    if 'keycloak_sub' not in humains_cols:
        conn.execute(
            "ALTER TABLE annuaire_humains ADD COLUMN keycloak_sub "
            "TEXT NOT NULL DEFAULT ''")
    if 'keycloak_username' not in humains_cols:
        conn.execute(
            "ALTER TABLE annuaire_humains ADD COLUMN keycloak_username "
            "TEXT NOT NULL DEFAULT ''")
    conn.execute(
        'CREATE INDEX IF NOT EXISTS idx_annuaire_humains_keycloak_username '
        'ON annuaire_humains(keycloak_username)')
    conn.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS '
        'idx_annuaire_humains_keycloak_sub_unique '
        "ON annuaire_humains(keycloak_sub) WHERE keycloak_sub <> ''")
    # Clé Pronote et date de naissance : migration additive, les fiches
    # existantes gardent une clé vide (plusieurs vides restent autorisées).
    if 'pronote_id' not in humains_cols:
        conn.execute(
            "ALTER TABLE annuaire_humains ADD COLUMN pronote_id "
            "TEXT NOT NULL DEFAULT ''")
    if 'date_naissance' not in humains_cols:
        conn.execute(
            "ALTER TABLE annuaire_humains ADD COLUMN date_naissance "
            "TEXT NOT NULL DEFAULT ''")
    conn.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS '
        'idx_annuaire_humains_pronote_id_unique '
        "ON annuaire_humains(pronote_id) WHERE pronote_id <> ''")
    conn.execute('CREATE INDEX IF NOT EXISTS idx_annuaire_profils_droits_action '
                 'ON annuaire_profils_droits(action)')
    if not conn.execute(
            'SELECT 1 FROM annuaire_profils_autorisations LIMIT 1').fetchone():
        for ordre, profil in enumerate(annuaire_catalogue.DEFAULT_PROFILES):
            conn.execute(
                'INSERT INTO annuaire_profils_autorisations '
                '(code, nom, description, systeme, ordre) '
                'VALUES (?, ?, ?, ?, ?)',
                (profil['code'], profil['nom'], profil['description'],
                 1 if profil['systeme'] else 0, ordre))
            droits = (annuaire_catalogue.ACTION_IDS
                      if profil['droits'] is None else profil['droits'])
            for action in droits:
                conn.execute(
                    'INSERT OR IGNORE INTO annuaire_profils_droits '
                    '(profil_code, action) VALUES (?, ?)',
                    (profil['code'], action))

    existing_codes = set()
    existing_labels = set()
    for row in conn.execute(
            'SELECT code, libelle FROM annuaire_types').fetchall():
        existing_codes.add(row['code'])
        existing_labels.add(_fold_type(row['libelle']))
    for ordre, (code, libelle) in enumerate((
        ('eleve', 'Élève'),
        ('enseignant', 'Enseignant'),
        ('personnel', 'Personnel'),
        ('externe', 'Externe'),
        ('responsable', 'Responsable'),
        ('preparateur', 'Préparateur'),
    )):
        if code in existing_codes or _fold_type(libelle) in existing_labels:
            continue
        conn.execute(
            'INSERT INTO annuaire_types (code, libelle, ordre) '
            'VALUES (?, ?, ?)', (code, libelle, ordre))
        existing_codes.add(code)
        existing_labels.add(_fold_type(libelle))
    today = date.today()
    annee_courante = (
        f'{today.year}-{today.year + 1}' if today.month >= 9
        else f'{today.year - 1}-{today.year}'
    )
    if not conn.execute(
            'SELECT 1 FROM annuaire_annees WHERE active=1 LIMIT 1').fetchone():
        conn.execute(
            'INSERT OR IGNORE INTO annuaire_annees (annee, active) '
            'VALUES (?, 1)', (annee_courante,))
        conn.execute(
            "UPDATE annuaire_annees SET active=1 WHERE annee=?",
            (annee_courante,))

    if schema_version < 2026122201:
        # Une fiche archivée ne capte plus de compte Keycloak : les comptes
        # restés sur d'anciennes fiches archivées sont détachés (le profil et
        # les droits de la fiche restent enregistrés).
        conn.execute(
            "UPDATE annuaire_humains SET keycloak_sub='', "
            "keycloak_username='' "
            "WHERE statut='archive' AND (keycloak_sub<>'' "
            "OR keycloak_username<>'')")

    # Règles de tri : liste initiale proposée à Steven, toutes désactivées.
    # Insérée seulement quand la table est vide (jamais après une décision).
    try:
        import annuaire_tri
        annuaire_tri.initialiser_regles_si_vide(conn)
    except Exception:
        logger.warning("Initialisation des règles de tri ignorée", exc_info=True)

    # Champs des apps liés à l'Annuaire : la table reçoit les valeurs par
    # défaut du fichier partagé uniquement pour les clés encore absentes.
    # Un choix enregistré dans l'écran « Champs liés aux apps » n'est jamais
    # écrasé par une migration.
    try:
        import annuaire_champs
        annuaire_champs.initialiser_champs(conn)
    except Exception:
        logger.warning(
            "Initialisation des champs liés aux apps ignorée", exc_info=True
        )

    stamp_schema_version(
        conn,
        app_name='fabhome',
        version=FABHOME_SCHEMA_VERSION,
        label='init_db idempotent migrations',
    )
    assert_min_schema_version(conn, FABHOME_SCHEMA_VERSION, app_name='fabhome')

    conn.commit()
    conn.close()
    logger.info("Base de données initialisée : %s", DB_PATH)


# ── Profils ───────────────────────────────────────────────

def get_profiles():
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        'SELECT * FROM profiles ORDER BY id').fetchall()]
    conn.close()
    return rows


def get_profile(profile_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM profiles WHERE id=?', (profile_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_profile(name, icon='👤', color='#6c757d'):
    conn = get_db()
    try:
        cur = conn.execute(
            'INSERT INTO profiles (name, icon, color) VALUES (?,?,?)',
            (name, icon, color))
        profile_id = cur.lastrowid

        # Créer les réglages par défaut pour le nouveau profil
        for k, v in {
            'title': "Ma Page d'Accueil",
            'theme': 'auto',
            'home_mode': 'grid',
            'background_url': '',
            'search_provider': 'google',
            'grid_cols': '4',
            'grid_rows': '3',
            'camera_urls': '',
            'refresh_interval': '30',
            'launchpad_vignette': str(SUITE_VIGNETTE_DEFAULT),
            'launchpad_blur': str(SUITE_BLUR_DEFAULT),
            'launchpad_tint': str(SUITE_TINT_DEFAULT),
            'welcome_name': 'Steven',
        }.items():
            conn.execute('INSERT INTO settings (profile_id, key, value) VALUES (?, ?, ?)',
                         (profile_id, k, v))

        # Créer une page par défaut
        conn.execute('INSERT INTO pages (profile_id, name, icon, sort_order) VALUES (?, ?, ?, ?)',
                     (profile_id, 'Accueil', 'bi-house', 0))

        # Créer les widgets par défaut
        for wtype, cfg, en, order in [
            ('search',   '{"provider":"google"}', 1, 0),
            ('clock',    '{}', 1, 1),
            ('weather',  '{"latitude":48.69,"longitude":6.18,"city":"Nancy"}', 0, 2),
            ('health',   '{}', 0, 3),
            ('camera',   '{"streams":[]}', 0, 5),
        ]:
            conn.execute(
                'INSERT OR IGNORE INTO widgets (profile_id, type, config, enabled, sort_order) VALUES (?,?,?,?,?)',
                (profile_id, wtype, cfg, en, order))

        conn.commit()
        return profile_id
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_profile(profile_id, name=None, icon=None, color=None):
    conn = get_db()
    try:
        fields = []
        params = []
        if name is not None:
            fields.append('name=?')
            params.append(name)
        if icon is not None:
            fields.append('icon=?')
            params.append(icon)
        if color is not None:
            fields.append('color=?')
            params.append(color)
        if fields:
            params.append(profile_id)
            conn.execute('UPDATE profiles SET ' + ','.join(fields) + ' WHERE id=?', params)
            conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_profile(profile_id):
    if profile_id == 1:
        return  # Ne pas supprimer le profil par défaut
    conn = get_db()
    try:
        conn.execute('DELETE FROM profiles WHERE id=?', (profile_id,))
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Réglages ──────────────────────────────────────────────

def get_settings(profile_id=1):
    conn = get_db()
    rows = conn.execute('SELECT key, value FROM settings WHERE profile_id=?',
                        (profile_id,)).fetchall()
    conn.close()
    return {r['key']: r['value'] for r in rows}


def update_setting(key, value, profile_id=1):
    conn = get_db()
    conn.execute('INSERT OR REPLACE INTO settings (profile_id, key, value) VALUES (?, ?, ?)',
                 (profile_id, key, value))
    conn.commit()
    conn.close()


# ── Pages ─────────────────────────────────────────────────

def get_pages(profile_id=1):
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        'SELECT * FROM pages WHERE profile_id=? ORDER BY sort_order, id',
        (profile_id,)).fetchall()]
    conn.close()
    return rows


def create_page(name, icon='bi-file-earmark', profile_id=1):
    conn = get_db()
    mx = conn.execute('SELECT COALESCE(MAX(sort_order),0) FROM pages WHERE profile_id=?',
                      (profile_id,)).fetchone()[0]
    cur = conn.execute('INSERT INTO pages (profile_id, name, icon, sort_order) VALUES (?,?,?,?)',
                       (profile_id, name, icon, mx + 1))
    pid = cur.lastrowid
    conn.commit()
    conn.close()
    return pid


def update_page(pid, name, icon):
    conn = get_db()
    conn.execute('UPDATE pages SET name=?, icon=? WHERE id=?', (name, icon, pid))
    conn.commit()
    conn.close()


def delete_page(pid):
    if pid == 1:
        return  # Ne pas supprimer la page par défaut
    conn = get_db()
    conn.execute('DELETE FROM pages WHERE id=?', (pid,))
    conn.commit()
    conn.close()


def reorder_pages(ordered_ids):
    conn = get_db()
    for i, pid in enumerate(ordered_ids):
        conn.execute('UPDATE pages SET sort_order=? WHERE id=?', (i, pid))
    conn.commit()
    conn.close()


# ── Groupes ───────────────────────────────────────────────

def get_group(gid):
    conn = get_db()
    row = conn.execute('SELECT * FROM groups_ WHERE id=?', (gid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_groups(page_id=None):
    conn = get_db()
    if page_id is not None:
        groups = [dict(r) for r in conn.execute(
            'SELECT * FROM groups_ WHERE page_id=? ORDER BY grid_row, grid_col, id',
            (page_id,)).fetchall()]
        # Ne charger que les liens de la page demandee : sur une installation
        # avec beaucoup de pages, lire toute la table links penalisait l'accueil.
        links = [dict(r) for r in conn.execute(
            'SELECT l.* FROM links l JOIN groups_ g ON g.id=l.group_id '
            'WHERE g.page_id=? ORDER BY l.sort_order, l.id',
            (page_id,)).fetchall()]
    else:
        groups = [dict(r) for r in conn.execute(
            'SELECT * FROM groups_ ORDER BY grid_row, grid_col, id').fetchall()]
        links = [dict(r) for r in conn.execute(
            'SELECT * FROM links ORDER BY sort_order, id').fetchall()]
    
    conn.close()
    
    # Organiser les liens par groupe
    by_group = {}
    for lnk in links:
        by_group.setdefault(lnk['group_id'], []).append(lnk)
    
    for g in groups:
        g['links'] = by_group.get(g['id'], [])
    
    return groups


def create_group(name, icon='bi-folder', col_span=1, row_span=1,
                 grid_row=-1, grid_col=0, page_id=1,
                 icon_size='medium', text_size='medium', background_color=''):
    conn = get_db()
    cur = conn.execute(
        'INSERT INTO groups_ (name, icon, col_span, row_span, grid_row, grid_col, sort_order, page_id, icon_size, text_size, background_color) '
        'VALUES (?,?,?,?,?,?,0,?,?,?,?)',
        (name, icon, max(1, min(4, col_span)), max(1, min(4, row_span)),
         grid_row, grid_col, page_id, icon_size, text_size, background_color or ''))
    gid = cur.lastrowid
    conn.commit()
    conn.close()
    return gid


def update_group(gid, name, icon, col_span=None, row_span=None,
                 grid_row=None, grid_col=None, page_id=None,
                 icon_size=None, text_size=None, background_color=None):
    conn = get_db()
    fields = ['name=?', 'icon=?']
    params = [name, icon]
    if col_span is not None:
        fields.append('col_span=?')
        params.append(max(1, min(4, col_span)))
    if row_span is not None:
        fields.append('row_span=?')
        params.append(max(1, min(4, row_span)))
    if grid_row is not None:
        fields.append('grid_row=?')
        params.append(grid_row)
    if grid_col is not None:
        fields.append('grid_col=?')
        params.append(grid_col)
    if page_id is not None:
        fields.append('page_id=?')
        params.append(page_id)
    if icon_size is not None:
        fields.append('icon_size=?')
        params.append(icon_size)
    if text_size is not None:
        fields.append('text_size=?')
        params.append(text_size)
    if background_color is not None:
        fields.append('background_color=?')
        params.append(background_color or '')
    params.append(gid)
    conn.execute('UPDATE groups_ SET ' + ','.join(fields) + ' WHERE id=?', params)
    conn.commit()
    conn.close()


def move_group(gid, grid_row, grid_col):
    conn = get_db()
    conn.execute('UPDATE groups_ SET grid_row=?, grid_col=? WHERE id=?',
                 (grid_row, grid_col, gid))
    conn.commit()
    conn.close()


def delete_group(gid):
    conn = get_db()
    conn.execute('DELETE FROM groups_ WHERE id=?', (gid,))
    conn.commit()
    conn.close()


# ── Liens ─────────────────────────────────────────────────

def create_link(group_id, name, url, icon='bi-link-45deg', description='', check_status=0):
    conn = get_db()
    mx = conn.execute('SELECT COALESCE(MAX(sort_order),0) FROM links WHERE group_id=?',
                      (group_id,)).fetchone()[0]
    cur = conn.execute(
        'INSERT INTO links (group_id,name,url,icon,description,sort_order,check_status) '
        'VALUES (?,?,?,?,?,?,?)',
        (group_id, name, url, icon, description, mx + 1, check_status))
    lid = cur.lastrowid
    conn.commit()
    conn.close()
    return lid


def update_link(lid, name, url, icon, description, check_status, group_id=None):
    conn = get_db()
    if group_id is not None:
        conn.execute(
            'UPDATE links SET name=?,url=?,icon=?,description=?,check_status=?,group_id=? WHERE id=?',
            (name, url, icon, description, check_status, group_id, lid))
    else:
        conn.execute(
            'UPDATE links SET name=?,url=?,icon=?,description=?,check_status=? WHERE id=?',
            (name, url, icon, description, check_status, lid))
    conn.commit()
    conn.close()


def delete_link(lid):
    conn = get_db()
    conn.execute('DELETE FROM links WHERE id=?', (lid,))
    conn.commit()
    conn.close()


def reorder_links(group_id, ordered_ids):
    conn = get_db()
    for i, lid in enumerate(ordered_ids):
        conn.execute('UPDATE links SET sort_order=?, group_id=? WHERE id=?',
                     (i, group_id, lid))
    conn.commit()
    conn.close()


# ── Raccourcis du lanceur ─────────────────────────────────

def _default_shortcut_group_id(conn):
    row = conn.execute(
        'SELECT id FROM shortcut_groups WHERE is_default=1 '
        'ORDER BY sort_order, id LIMIT 1').fetchone()
    if row is None:
        row = conn.execute(
            'SELECT id FROM shortcut_groups ORDER BY sort_order, id '
            'LIMIT 1').fetchone()
    if row is not None:
        conn.execute(
            'UPDATE shortcut_groups SET is_default=1 WHERE id=?',
            (row['id'],))
        return row['id']
    cursor = conn.execute(
        'INSERT INTO shortcut_groups (name, sort_order, visible, '
        'is_default) VALUES (?, 0, 1, 1)',
        (SHORTCUT_GROUP_DEFAULT_NAME,))
    return cursor.lastrowid


def _resolve_shortcut_group(conn, group_id):
    if group_id is not None:
        row = conn.execute(
            'SELECT id FROM shortcut_groups WHERE id=?', (group_id,)).fetchone()
        if row is not None:
            return row['id']
    return _default_shortcut_group_id(conn)


def get_shortcut_groups(visible_only=False):
    conn = get_db()
    query = (
        'SELECT g.*, COUNT(s.id) AS shortcut_count '
        'FROM shortcut_groups g '
        'LEFT JOIN shortcuts s ON s.group_id=g.id ')
    if visible_only:
        query += 'WHERE g.visible=1 '
    query += 'GROUP BY g.id ORDER BY g.sort_order, g.id'
    rows = [dict(r) for r in conn.execute(query).fetchall()]
    conn.close()
    return rows


def get_shortcut_group(group_id):
    conn = get_db()
    row = conn.execute(
        'SELECT * FROM shortcut_groups WHERE id=?', (group_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_shortcut_group(name, visible=True):
    conn = get_db()
    mx = conn.execute(
        'SELECT COALESCE(MAX(sort_order),-1) '
        'FROM shortcut_groups').fetchone()[0]
    cur = conn.execute(
        'INSERT INTO shortcut_groups (name, sort_order, visible, is_default) '
        'VALUES (?,?,?,0)',
        (name, mx + 1, 1 if visible else 0))
    group_id = cur.lastrowid
    conn.commit()
    conn.close()
    return group_id


def update_shortcut_group(group_id, name, visible):
    conn = get_db()
    cur = conn.execute(
        'UPDATE shortcut_groups SET name=?, visible=? WHERE id=?',
        (name, 1 if visible else 0, group_id))
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def delete_shortcut_group(group_id):
    """Supprime un groupe non par défaut et réaffecte ses raccourcis."""
    conn = get_db()
    group = conn.execute(
        'SELECT * FROM shortcut_groups WHERE id=?', (group_id,)).fetchone()
    if group is None or group['is_default']:
        conn.close()
        return False
    try:
        conn.execute('BEGIN')
        default_id = _default_shortcut_group_id(conn)
        base = conn.execute(
            'SELECT COALESCE(MAX(sort_order),-1) FROM shortcuts '
            'WHERE group_id=?', (default_id,)).fetchone()[0]
        moved = conn.execute(
            'SELECT id FROM shortcuts WHERE group_id=? '
            'ORDER BY sort_order, id', (group_id,)).fetchall()
        for offset, row in enumerate(moved, start=1):
            conn.execute(
                'UPDATE shortcuts SET group_id=?, sort_order=? WHERE id=?',
                (default_id, base + offset, row['id']))
        conn.execute('DELETE FROM shortcut_groups WHERE id=?', (group_id,))
        conn.execute('COMMIT')
    except Exception:
        conn.execute('ROLLBACK')
        raise
    finally:
        conn.close()
    return True


def move_shortcut_group(group_id, direction):
    """Échange un groupe avec son voisin et réécrit l'ordre complet."""
    if direction not in ('up', 'down'):
        return False
    conn = get_db()
    ids = [r['id'] for r in conn.execute(
        'SELECT id FROM shortcut_groups ORDER BY sort_order, id').fetchall()]
    if group_id not in ids:
        conn.close()
        return False
    index = ids.index(group_id)
    target = index - 1 if direction == 'up' else index + 1
    if target < 0 or target >= len(ids):
        conn.close()
        return False
    ids[index], ids[target] = ids[target], ids[index]
    for order, item in enumerate(ids):
        conn.execute(
            'UPDATE shortcut_groups SET sort_order=? WHERE id=?',
            (order, item))
    conn.commit()
    conn.close()
    return True


def get_shortcuts(group_id=None):
    conn = get_db()
    if group_id is None:
        rows = [dict(r) for r in conn.execute(
            'SELECT * FROM shortcuts ORDER BY sort_order, id').fetchall()]
    else:
        rows = [dict(r) for r in conn.execute(
            'SELECT * FROM shortcuts WHERE group_id=? '
            'ORDER BY sort_order, id', (group_id,)).fetchall()]
    conn.close()
    return rows


def get_shortcut(shortcut_id):
    conn = get_db()
    row = conn.execute(
        'SELECT * FROM shortcuts WHERE id=?', (shortcut_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_shortcut(name, url, icon=SHORTCUT_ICON_DEFAULT, color='',
                    group_id=None):
    conn = get_db()
    target_group = _resolve_shortcut_group(conn, group_id)
    mx = conn.execute(
        'SELECT COALESCE(MAX(sort_order),-1) FROM shortcuts '
        'WHERE group_id=?', (target_group,)).fetchone()[0]
    cur = conn.execute(
        'INSERT INTO shortcuts '
        '(name, url, icon, color, group_id, sort_order) '
        'VALUES (?,?,?,?,?,?)',
        (name, url, icon or SHORTCUT_ICON_DEFAULT, color or None,
         target_group, mx + 1))
    shortcut_id = cur.lastrowid
    conn.commit()
    conn.close()
    return shortcut_id


def update_shortcut(shortcut_id, name, url, icon=None, color='',
                    group_id=None):
    conn = get_db()
    current = conn.execute(
        'SELECT * FROM shortcuts WHERE id=?', (shortcut_id,)).fetchone()
    if current is None:
        conn.close()
        return False
    target_group = (_resolve_shortcut_group(conn, group_id)
                    if group_id is not None else current['group_id'])
    fields = ['name=?', 'url=?', 'color=?']
    params = [name, url, color or None]
    if icon is not None:
        fields.append('icon=?')
        params.append(icon)
    if target_group != current['group_id']:
        mx = conn.execute(
            'SELECT COALESCE(MAX(sort_order),-1) FROM shortcuts '
            'WHERE group_id=?', (target_group,)).fetchone()[0]
        fields.extend(['group_id=?', 'sort_order=?'])
        params.extend([target_group, mx + 1])
    params.append(shortcut_id)
    conn.execute(
        'UPDATE shortcuts SET ' + ', '.join(fields) + ' WHERE id=?', params)
    conn.commit()
    conn.close()
    return True


def delete_shortcut(shortcut_id):
    conn = get_db()
    conn.execute('DELETE FROM shortcuts WHERE id=?', (shortcut_id,))
    conn.commit()
    conn.close()


def move_shortcut(shortcut_id, direction):
    """Échange un raccourci avec son voisin dans le même groupe."""
    if direction not in ('up', 'down'):
        return False
    conn = get_db()
    current = conn.execute(
        'SELECT group_id FROM shortcuts WHERE id=?', (shortcut_id,)).fetchone()
    if current is None:
        conn.close()
        return False
    ids = [r['id'] for r in conn.execute(
        'SELECT id FROM shortcuts WHERE group_id=? '
        'ORDER BY sort_order, id', (current['group_id'],)).fetchall()]
    if shortcut_id not in ids:
        conn.close()
        return False
    index = ids.index(shortcut_id)
    target = index - 1 if direction == 'up' else index + 1
    if target < 0 or target >= len(ids):
        conn.close()
        return False
    ids[index], ids[target] = ids[target], ids[index]
    for order, item in enumerate(ids):
        conn.execute('UPDATE shortcuts SET sort_order=? WHERE id=?',
                     (order, item))
    conn.commit()
    conn.close()
    return True


# ── Widgets ───────────────────────────────────────────────

def get_widgets(profile_id=1):
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        'SELECT * FROM widgets WHERE profile_id=? ORDER BY sort_order, id',
        (profile_id,)).fetchall()]
    conn.close()
    for r in rows:
        r['config'] = json.loads(r['config'])
    return rows


def update_widget(wtype, enabled, config, profile_id=1):
    conn = get_db()
    conn.execute('UPDATE widgets SET enabled=?, config=? WHERE profile_id=? AND type=?',
                 (enabled, json.dumps(config), profile_id, wtype))
    conn.commit()
    conn.close()


# ── Services (intégrations API) ───────────────────────────

def get_services():
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        'SELECT * FROM services ORDER BY sort_order, id').fetchall()]
    conn.close()
    for r in rows:
        r['config'] = json.loads(r['config'])
    return rows


def create_service(name, stype, url, api_key='', config=None):
    conn = get_db()
    mx = conn.execute('SELECT COALESCE(MAX(sort_order),0) FROM services').fetchone()[0]
    cur = conn.execute(
        'INSERT INTO services (name, type, url, api_key, config, enabled, sort_order) '
        'VALUES (?,?,?,?,?,1,?)',
        (name, stype, url, api_key, json.dumps(config or {}), mx + 1))
    sid = cur.lastrowid
    conn.commit()
    conn.close()
    return sid


def update_service(sid, name, stype, url, api_key='', config=None, enabled=1):
    conn = get_db()
    conn.execute(
        'UPDATE services SET name=?, type=?, url=?, api_key=?, config=?, enabled=? WHERE id=?',
        (name, stype, url, api_key, json.dumps(config or {}), enabled, sid))
    conn.commit()
    conn.close()


def delete_service(sid):
    conn = get_db()
    conn.execute('DELETE FROM services WHERE id=?', (sid,))
    conn.commit()
    conn.close()


# ── Grid Widgets (widgets autonomes sur la grille) ────────

def get_grid_widgets(page_id=1):
    """Récupère tous les widgets de grille d'une page"""
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        'SELECT * FROM group_widgets WHERE page_id=? ORDER BY grid_row, grid_col, id',
        (page_id,)).fetchall()]
    conn.close()
    for r in rows:
        r['config'] = json.loads(r['config'])
    return rows


def get_grid_widget(wid):
    """Récupère un widget de grille par son ID"""
    conn = get_db()
    row = conn.execute('SELECT * FROM group_widgets WHERE id=?', (wid,)).fetchone()
    conn.close()
    if row:
        r = dict(row)
        r['config'] = json.loads(r['config'])
        return r
    return None


def create_grid_widget(page_id, wtype, config=None, icon_size='medium', text_size='medium',
                       col_span=1, row_span=1, grid_col=0, grid_row=-1,
                       background_color=''):
    """Crée un widget autonome sur la grille"""
    conn = get_db()
    cur = conn.execute(
        'INSERT INTO group_widgets (page_id, type, config, icon_size, text_size, col_span, row_span, grid_col, grid_row, background_color) '
        'VALUES (?,?,?,?,?,?,?,?,?,?)',
        (page_id, wtype, json.dumps(config or {}), icon_size, text_size,
         max(1, min(4, col_span)), max(1, min(4, row_span)), grid_col, grid_row,
         background_color or ''))
    wid = cur.lastrowid
    conn.commit()
    conn.close()
    return wid


def update_grid_widget(wid, wtype=None, config=None, icon_size=None, text_size=None,
                       col_span=None, row_span=None, background_color=None):
    """Met à jour un widget de grille"""
    conn = get_db()
    fields = []
    params = []
    if wtype is not None:
        fields.append('type=?')
        params.append(wtype)
    if config is not None:
        fields.append('config=?')
        params.append(json.dumps(config))
    if icon_size is not None:
        fields.append('icon_size=?')
        params.append(icon_size)
    if text_size is not None:
        fields.append('text_size=?')
        params.append(text_size)
    if col_span is not None:
        fields.append('col_span=?')
        params.append(max(1, min(4, col_span)))
    if row_span is not None:
        fields.append('row_span=?')
        params.append(max(1, min(4, row_span)))
    if background_color is not None:
        fields.append('background_color=?')
        params.append(background_color or '')
    if fields:
        params.append(wid)
        conn.execute(f"UPDATE group_widgets SET {','.join(fields)} WHERE id=?", params)
        conn.commit()
    conn.close()


def move_grid_widget(wid, grid_row, grid_col):
    """Déplace un widget sur la grille"""
    conn = get_db()
    conn.execute('UPDATE group_widgets SET grid_row=?, grid_col=? WHERE id=?',
                 (grid_row, grid_col, wid))
    conn.commit()
    conn.close()


def delete_grid_widget(wid):
    """Supprime un widget de grille"""
    conn = get_db()
    conn.execute('DELETE FROM group_widgets WHERE id=?', (wid,))
    conn.commit()
    conn.close()


# ── FabLab Suite Apps ────────────────────────────────────

def _browser_url(url):
    """Convertit host.docker.internal en localhost pour les liens navigateur."""
    if url:
        return url.replace('host.docker.internal', 'localhost')
    return url


LAUNCHPAD_SELF_APP_ID = 'fabhome'
LAUNCHPAD_APP_ORDER = (
    LAUNCHPAD_SELF_APP_ID,
    'fabtrack',
    'pretgo',
    'fabboard',
    'fabinventory',
)

# Illustrations livrées avec FabHome : chaque carte du launchpad illustre le
# rôle de l'application. Un upload remplace l'image sans changer la carte.
SUITE_DEFAULT_BACKGROUNDS = {
    'fabtrack': '/static/img/apps/fabtrack.webp',
    'pretgo': '/static/img/apps/pretgo.webp',
    'fabboard': '/static/img/apps/fabboard.webp',
    'fabinventory': '/static/img/apps/fabinventory.webp',
    'fabhome': '/static/img/apps/fabhome.svg',
}
SUITE_FALLBACK_BACKGROUND = '/static/img/apps/default.svg'
SUITE_BACKGROUND_OPACITY_DEFAULT = 20
SUITE_BACKGROUND_OPACITY_MAX = 50
SUITE_VIGNETTE_DEFAULT = 80
SUITE_VIGNETTE_MAX = 80
SUITE_BLUR_DEFAULT = 3
SUITE_BLUR_MAX = 10
SUITE_TINT_DEFAULT = 30
SUITE_TINT_MAX = 50
_SUITE_BACKGROUND_REMOTE = re.compile(
    r'^https?://[^\s"\'()<>\\]{1,480}$')
_SUITE_BACKGROUND_PATH = re.compile(
    r'^/(?:uploads/(?:suite-bg|icons)|static/img/apps)/'
    r'[A-Za-z0-9][A-Za-z0-9._-]*$')


LAUNCHPAD_STATUS_META = {
    'running': ('En ligne', 'success'),
    'degraded': ('Attention', 'warning'),
    'maintenance': ('Maintenance', 'info'),
    'unreachable': ('Hors ligne', 'offline'),
}
LAUNCHPAD_UNKNOWN_STATUS = ('Inconnu', 'neutral')


def get_suite_apps():
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        'SELECT * FROM suite_apps ORDER BY name, id').fetchall()]
    conn.close()
    for r in rows:
        r['capabilities'] = json.loads(r['capabilities'])
        r['widgets_json'] = json.loads(r['widgets_json'])
        # Lien du lanceur : domaine public quand FABSUITE_DOMAINE est
        # renseigne. L'URL stockee reste l'adresse interne que FabHome
        # interroge (IP:port) : c'est le repli quand le domaine est vide.
        r['browser_url'] = adresses.url_app(r.get('app_id')) or _browser_url(r['url'])
    return rows


def safe_suite_background_url(value):
    """Illustration acceptée : upload local, visuel livré ou URL http(s)."""
    value = (value or '').strip()
    if _SUITE_BACKGROUND_REMOTE.match(value):
        return value
    if '..' in value or not _SUITE_BACKGROUND_PATH.match(value):
        return ''
    return value


def clamp_suite_background_opacity(value):
    """Opacité entière bornée, pour rester lisible sur toutes les cartes."""
    try:
        opacity = int(round(float(value)))
    except (TypeError, ValueError):
        return SUITE_BACKGROUND_OPACITY_DEFAULT
    return max(0, min(SUITE_BACKGROUND_OPACITY_MAX, opacity))


def clamp_suite_vignette(value):
    """Vignettage entier borné, appliqué aux illustrations du launchpad."""
    try:
        vignette = int(round(float(value)))
    except (TypeError, ValueError):
        return SUITE_VIGNETTE_DEFAULT
    return max(0, min(SUITE_VIGNETTE_MAX, vignette))


def clamp_suite_blur(value):
    """Flou entier borné, en pixels, appliqué aux illustrations."""
    try:
        blur = int(round(float(value)))
    except (TypeError, ValueError):
        return SUITE_BLUR_DEFAULT
    return max(0, min(SUITE_BLUR_MAX, blur))


def clamp_suite_tint(value):
    """Voile entier borné, en pourcentage de la couleur de l'application."""
    try:
        tint = int(round(float(value)))
    except (TypeError, ValueError):
        return SUITE_TINT_DEFAULT
    return max(0, min(SUITE_TINT_MAX, tint))


# Accents de la charte par application (docs/STYLE-FABSUITE.md, 5.3).
# L'accent clair est le fond des pastilles, l'accent fort leur texte.
LAUNCHPAD_ACCENTS = {
    'fabhome': '#f9dd70',
    'fabtrack': '#99e38a',
    'fabboard': '#caade5',
    'pretgo': '#75c4ed',
    'fabinventory': '#fea087',
}
LAUNCHPAD_STRONG_COLORS = {
    'fabhome': '#a16207',
    'fabtrack': '#3f6212',
    'fabboard': '#6b21a8',
    'pretgo': '#0369a1',
    'fabinventory': '#9a3412',
}


def _launchpad_app_view(app):
    """Champs d’affichage, avec repli si le manifeste est incomplet."""
    app_id = (app.get('app_id') or '').strip()
    version = (app.get('version') or '').strip()
    status = (app.get('status') or '').strip().lower()
    status_label, status_tone = LAUNCHPAD_STATUS_META.get(
        status, LAUNCHPAD_UNKNOWN_STATUS)
    url = (app.get('url') or '').strip()
    browser_url = app.get('browser_url') or _browser_url(url)
    settings_url = ''
    if app_id == 'fabboard' and browser_url:
        settings_url = browser_url.rstrip('/') + '/parametres'
    custom_background = safe_suite_background_url(app.get('background_url'))
    background_url = custom_background or SUITE_DEFAULT_BACKGROUNDS.get(
        app_id, SUITE_FALLBACK_BACKGROUND)
    background_opacity = clamp_suite_background_opacity(
        app.get('background_opacity'))

    return {
        'id': app.get('id'),
        'app_id': app_id,
        'name': (app.get('name') or '').strip() or app_id,
        'version': f'v{version}' if version else '—',
        'description': (app.get('description') or '').strip(),
        'icon': (app.get('icon') or '').strip() or 'bi-app',
        'color': (app.get('color') or '').strip() or '#6c757d',
        'accent_clair': LAUNCHPAD_ACCENTS.get(app_id, '#eef0f3'),
        'accent_fort': LAUNCHPAD_STRONG_COLORS.get(app_id, '#292d30'),
        'browser_url': browser_url,
        'settings_url': settings_url,
        'status': status,
        'status_label': status_label,
        'status_tone': status_tone,
        'background_url': background_url,
        'background_custom': bool(custom_background),
        'background_opacity': background_opacity,
    }


def get_launchpad_apps():
    """Apps activées à afficher, sans FabHome qui est déjà la page courante."""
    apps = [
        app for app in get_suite_apps()
        if app.get('enabled')
        and (app.get('app_id') or '').strip() != LAUNCHPAD_SELF_APP_ID
    ]
    rank = {app_id: index for index, app_id in enumerate(LAUNCHPAD_APP_ORDER)}
    apps.sort(key=lambda app: (
        rank.get((app.get('app_id') or '').strip(), len(rank)),
        (app.get('name') or '').lower(),
    ))
    return [_launchpad_app_view(app) for app in apps]


def get_suite_app_by_app_id(app_id):
    conn = get_db()
    row = conn.execute(
        'SELECT * FROM suite_apps WHERE app_id=? ORDER BY id LIMIT 1',
        ((app_id or '').strip(),)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_suite_app(app_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM suite_apps WHERE id=?', (app_id,)).fetchone()
    conn.close()
    if row:
        r = dict(row)
        r['capabilities'] = json.loads(r['capabilities'])
        r['widgets_json'] = json.loads(r['widgets_json'])
        r['browser_url'] = _browser_url(r['url'])
        return r
    return None


def create_suite_app(url, manifest):
    """Crée une app suite à partir de son URL et de son manifest.

    Une réinscription (même URL) conserve l'illustration déjà choisie : elle
    n'est pas portée par le manifeste et ne doit pas repartir par défaut.
    """
    url = url.rstrip('/')
    conn = get_db()
    previous = conn.execute(
        'SELECT background_url, background_opacity, background_blur, '
        'background_vignette, background_color FROM suite_apps WHERE url=?',
        (url,)).fetchone()
    background_url = previous['background_url'] if previous else ''
    background_opacity = (previous['background_opacity'] if previous
                          else SUITE_BACKGROUND_OPACITY_DEFAULT)
    background_blur = previous['background_blur'] if previous else None
    background_vignette = (previous['background_vignette'] if previous
                           else None)
    background_color = previous['background_color'] if previous else None
    cur = conn.execute(
        'INSERT OR REPLACE INTO suite_apps '
        '(url, app_id, name, version, suite_version, description, icon, color, '
        ' status, capabilities, widgets_json, notifications_endpoint, last_seen, '
        ' background_url, background_opacity, background_blur, '
        ' background_vignette, background_color) '
        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime("now","localtime"),?,?,?,?,?)',
        (url,
         manifest.get('app', ''),
         manifest.get('name', ''),
         manifest.get('version', ''),
         manifest.get('suite_version', ''),
         manifest.get('description', ''),
         manifest.get('icon', 'bi-app'),
         manifest.get('color', '#6c757d'),
         manifest.get('status', 'running'),
         json.dumps(manifest.get('capabilities', [])),
         json.dumps(manifest.get('widgets', [])),
         manifest.get('notifications', {}).get('endpoint', ''),
         background_url,
         background_opacity,
         background_blur,
         background_vignette,
         background_color))
    aid = cur.lastrowid
    conn.commit()
    conn.close()
    return aid


def update_suite_app_manifest(app_id, manifest):
    """Met à jour une app suite depuis son manifest rafraîchi."""
    conn = get_db()
    conn.execute(
        'UPDATE suite_apps SET '
        'name=?, version=?, suite_version=?, description=?, icon=?, color=?, '
        'status=?, capabilities=?, widgets_json=?, notifications_endpoint=?, '
        'last_seen=datetime("now","localtime"), last_error="" '
        'WHERE id=?',
        (manifest.get('name', ''),
         manifest.get('version', ''),
         manifest.get('suite_version', ''),
         manifest.get('description', ''),
         manifest.get('icon', 'bi-app'),
         manifest.get('color', '#6c757d'),
         manifest.get('status', 'running'),
         json.dumps(manifest.get('capabilities', [])),
         json.dumps(manifest.get('widgets', [])),
         manifest.get('notifications', {}).get('endpoint', ''),
         app_id))
    conn.commit()
    conn.close()


def update_suite_app_status(app_id, status, error=''):
    conn = get_db()
    conn.execute(
        'UPDATE suite_apps SET status=?, last_error=?, last_seen=datetime("now","localtime") WHERE id=?',
        (status, error, app_id))
    conn.commit()
    conn.close()


def update_suite_app_background(app_id, background_url=None, opacity=None,
                                blur=None, vignette=None, color=None):
    """Met à jour l'illustration de fond et son rendu pour une app."""
    sets, params = [], []
    if background_url is not None:
        sets.append('background_url=?')
        params.append(safe_suite_background_url(background_url))
    if opacity is not None:
        sets.append('background_opacity=?')
        params.append(clamp_suite_background_opacity(opacity))
    if blur is not None:
        sets.append('background_blur=?')
        params.append(clamp_suite_blur(blur))
    if vignette is not None:
        sets.append('background_vignette=?')
        params.append(clamp_suite_vignette(vignette))
    if color is not None:
        sets.append('color=?')
        sets.append('background_color=?')
        params.append(color)
        params.append(color)
    if not sets:
        return False
    params.append(app_id)
    conn = get_db()
    cur = conn.execute(
        'UPDATE suite_apps SET ' + ', '.join(sets) + ' WHERE id=?', params)
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def delete_suite_app(app_id):
    conn = get_db()
    conn.execute('DELETE FROM suite_apps WHERE id=?', (app_id,))
    conn.commit()
    conn.close()


# ── Export / Import ───────────────────────────────────────

SECRET_SETTING_MARKERS = ('password', 'passwd', 'api_key', 'apikey', 'token', 'secret')


def is_secret_setting_key(key):
    """Vrai pour un réglage dont le nom désigne un secret à ne pas exporter."""
    lowered = str(key).lower()
    return any(marker in lowered for marker in SECRET_SETTING_MARKERS)


def export_all(include_secrets=False):
    conn = get_db()
    settings_rows = conn.execute('SELECT key, value FROM settings').fetchall()
    data = {
        'profiles': [dict(r) for r in conn.execute('SELECT * FROM profiles ORDER BY id').fetchall()],
        'settings': {
            r['key']: r['value'] for r in settings_rows
            if include_secrets or not is_secret_setting_key(r['key'])
        },
        'pages': [dict(r) for r in conn.execute('SELECT * FROM pages ORDER BY sort_order').fetchall()],
        'groups': [dict(r) for r in conn.execute('SELECT * FROM groups_ ORDER BY id').fetchall()],
        'links': [dict(r) for r in conn.execute('SELECT * FROM links ORDER BY id').fetchall()],
        'shortcut_groups': [dict(r) for r in conn.execute(
            'SELECT * FROM shortcut_groups ORDER BY sort_order, id').fetchall()],
        'shortcuts': [dict(r) for r in conn.execute(
            'SELECT * FROM shortcuts ORDER BY group_id, sort_order, id').fetchall()],
        'widgets': [],
        'services': [],
        'grid_widgets': [],
    }
    for r in conn.execute('SELECT * FROM widgets ORDER BY sort_order').fetchall():
        w = dict(r)
        w['config'] = json.loads(w['config'])
        data['widgets'].append(w)
    for r in conn.execute('SELECT * FROM services ORDER BY sort_order').fetchall():
        s = dict(r)
        s['config'] = json.loads(s['config'])
        if not include_secrets:
            s.pop('api_key', None)
        data['services'].append(s)
    for r in conn.execute('SELECT * FROM group_widgets ORDER BY id').fetchall():
        gw = dict(r)
        gw['config'] = json.loads(gw['config'])
        data['grid_widgets'].append(gw)
    conn.close()
    return data


def import_all(data):
    conn = get_db()
    try:
        conn.execute('BEGIN')
        existing_settings = {
            r['key']: r['value'] for r in
            conn.execute('SELECT key, value FROM settings').fetchall()
        }
        existing_services = [
            dict(r) for r in
            conn.execute('SELECT name, type, url, api_key FROM services').fetchall()
        ]
        conn.execute('DELETE FROM links')
        if 'shortcuts' in data:
            # Un export antérieur au lanceur ne doit pas effacer les raccourcis.
            conn.execute('DELETE FROM shortcuts')
        if 'shortcut_groups' in data:
            conn.execute('DELETE FROM shortcut_groups')
        conn.execute('DELETE FROM groups_')
        conn.execute('DELETE FROM group_widgets')
        conn.execute('DELETE FROM pages')
        conn.execute('DELETE FROM services')
        conn.execute('DELETE FROM settings')
        conn.execute('DELETE FROM widgets')
        conn.execute('DELETE FROM profiles')

        # Profils
        for p in data.get('profiles', []):
            conn.execute(
                'INSERT INTO profiles (id, name, icon, color) VALUES (?,?,?,?)',
                (p['id'], p.get('name', 'Profil'), p.get('icon', '👤'), p.get('color', '#6c757d')))
        # Garantir au moins le profil 1
        if not conn.execute('SELECT 1 FROM profiles WHERE id=1').fetchone():
            conn.execute("INSERT INTO profiles (id, name, icon, color) VALUES (1, 'Principal', '👤', '#0d6efd')")

        incoming_settings = data.get('settings', {}) or {}
        for k, v in incoming_settings.items():
            conn.execute('INSERT INTO settings (profile_id, key, value) VALUES (1, ?, ?)', (k, v))
        # Un export masqué ne contient pas les secrets : ceux déjà en place
        # sont conservés plutôt que perdus au réimport.
        for key, value in existing_settings.items():
            if (key not in incoming_settings
                    and is_secret_setting_key(key)
                    and value):
                conn.execute(
                    'INSERT OR REPLACE INTO settings (profile_id, key, value) '
                    'VALUES (1, ?, ?)', (key, value))

        for p in data.get('pages', []):
            conn.execute('INSERT INTO pages (id, profile_id, name, icon, sort_order) VALUES (?,?,?,?,?)',
                         (p['id'], p.get('profile_id', 1), p['name'], p.get('icon', 'bi-house'), p.get('sort_order', 0)))

        for g in data.get('groups', []):
            conn.execute(
                'INSERT INTO groups_ (id, page_id, name, icon, col_span, row_span, grid_col, grid_row, sort_order, icon_size, text_size, background_color) '
                'VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (g['id'], g.get('page_id', 1), g['name'], g['icon'],
                 g.get('col_span', 1), g.get('row_span', 1),
                 g.get('grid_col', 0), g.get('grid_row', -1), g.get('sort_order', 0),
                 g.get('icon_size', 'medium'), g.get('text_size', 'medium'), g.get('background_color', '')))

        for group in data.get('shortcut_groups') or []:
            conn.execute(
                'INSERT INTO shortcut_groups '
                '(id, name, sort_order, visible, is_default) '
                'VALUES (?,?,?,?,?)',
                (group['id'], group['name'], group.get('sort_order', 0),
                 1 if group.get('visible', 1) else 0,
                 1 if group.get('is_default') else 0))

        group_rows = conn.execute(
            'SELECT id, is_default FROM shortcut_groups '
            'ORDER BY sort_order, id').fetchall()
        if not group_rows:
            default_group_id = _default_shortcut_group_id(conn)
        else:
            default_row = next(
                (row for row in group_rows if row['is_default']), None)
            if default_row is None:
                default_row = group_rows[0]
                conn.execute(
                    'UPDATE shortcut_groups SET is_default=1 WHERE id=?',
                    (default_row['id'],))
            default_group_id = default_row['id']

        for shortcut in data.get('shortcuts') or []:
            group_id = shortcut.get('group_id')
            valid_groups = {row['id'] for row in conn.execute(
                'SELECT id FROM shortcut_groups').fetchall()}
            if group_id not in valid_groups:
                group_id = default_group_id
            conn.execute(
                'INSERT INTO shortcuts '
                '(id, name, url, icon, color, group_id, sort_order) '
                'VALUES (?,?,?,?,?,?,?)',
                (shortcut.get('id'), shortcut['name'], shortcut['url'],
                 shortcut.get('icon', SHORTCUT_ICON_DEFAULT),
                 shortcut.get('color') or None, group_id,
                 shortcut.get('sort_order', 0)))
        conn.execute(
            'UPDATE shortcuts SET group_id=? WHERE group_id IS NULL',
            (default_group_id,))

        for lnk in data.get('links', []):
            conn.execute(
                'INSERT INTO links (id, group_id, name, url, icon, description, sort_order, check_status) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (lnk['id'], lnk['group_id'], lnk['name'], lnk['url'],
                 lnk.get('icon', 'bi-link-45deg'), lnk.get('description', ''),
                 lnk.get('sort_order', 0), lnk.get('check_status', 0)))

        for w in data.get('widgets', []):
            conn.execute(
                'INSERT OR REPLACE INTO widgets (profile_id, type, config, enabled, sort_order) VALUES (?,?,?,?,?)',
                (w.get('profile_id', 1), w['type'], json.dumps(w.get('config', {})),
                 w.get('enabled', 1), w.get('sort_order', 0)))

        existing_service_keys = {
            (s['name'], s['type'], s.get('url', '')): s.get('api_key', '')
            for s in existing_services
        }
        for s in data.get('services', []):
            service_key = (s['name'], s['type'], s.get('url', ''))
            api_key = s.get('api_key')
            if api_key is None:
                api_key = existing_service_keys.get(service_key, '')
            conn.execute(
                'INSERT INTO services (name, type, url, api_key, config, enabled, sort_order) '
                'VALUES (?,?,?,?,?,?,?)',
                (s['name'], s['type'], s.get('url', ''),
                 api_key, json.dumps(s.get('config', {})),
                 s.get('enabled', 1), s.get('sort_order', 0)))

        for gw in data.get('grid_widgets', []):
            conn.execute(
                'INSERT INTO group_widgets (page_id, type, config, grid_col, grid_row, col_span, row_span, icon_size, text_size, background_color) '
                'VALUES (?,?,?,?,?,?,?,?,?,?)',
                (gw.get('page_id', 1), gw['type'], json.dumps(gw.get('config', {})),
                 gw.get('grid_col', 0), gw.get('grid_row', 0),
                 gw.get('col_span', 1), gw.get('row_span', 1),
                 gw.get('icon_size', 'medium'), gw.get('text_size', 'medium'),
                 gw.get('background_color', '')))

        conn.execute('COMMIT')
    except Exception:
        conn.execute('ROLLBACK')
        raise
    finally:
        conn.close()
