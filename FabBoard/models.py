"""
FabBoard — Modèles de base de données SQLite
Schéma : activités, sources externes, paramètres
"""

import json
import math
import os
import sqlite3
from datetime import datetime
from fabsuite_core.schema import stamp_schema_version, assert_min_schema_version
from fabsuite_core.pronote import enabled as pronote_enabled
from planning import lire_planning

PRONOTE_WIDGET_CODES = frozenset({"pretgo_menus"})
# Le Menu de la semaine dépendait des menus Pronote, clos le 16/12/2026 : il
# reste mis de côté même si l'intégration Pronote est réactivée pour d'autres
# usages. Pour le faire revenir : FABSUITE_PRONOTE_ENABLED=1 et
# FABSUITE_MENU_SEMAINE_ENABLED=1 (données et code conservés).
MENU_SEMAINE_ENV = "FABSUITE_MENU_SEMAINE_ENABLED"
_TRUTHY = frozenset({"1", "true", "yes", "on", "oui"})


def menu_semaine_enabled():
    """Drapeau de réactivation du widget Menu de la semaine (désactivé par défaut)."""
    return os.environ.get(MENU_SEMAINE_ENV, "").strip().lower() in _TRUTHY


def menu_semaine_hidden(pronote_active=None):
    """Décision unique : le Menu de la semaine exige Pronote actif ET son drapeau.

    ``pronote_active`` permet à l'API Flask de passer la valeur résolue avec
    la configuration de l'application ; hors contexte Flask, l'environnement
    seul est lu.
    """
    if pronote_active is None:
        pronote_active = pronote_enabled()
    return not (pronote_active and menu_semaine_enabled())


def pretgo_widget_hidden(code):
    """Un widget PretGo/Pronote est masqué tant que l'intégration est coupée.

    Le Menu de la semaine exige en plus son propre drapeau de réactivation.
    """
    if code == "pretgo_menus":
        return menu_semaine_hidden()
    return code in PRONOTE_WIDGET_CODES and not pronote_enabled()

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'fabboard.db')
FABBOARD_SCHEMA_VERSION = 2026120701

# Gabarits ajoutés après la première version du système de slides. Ils sont
# insérés par migrate_db() sur les bases existantes, sans toucher aux gabarits
# déjà présents ni aux slides qui les utilisent.
LAYOUTS_VARIES = [
    ('large_left_3right', 'Large gauche + 3 droite', '1 grand + 3 petits', 2, 3,
     json.dumps([
         {"x": 0, "y": 0, "w": 1, "h": 3},
         {"x": 1, "y": 0, "w": 1, "h": 1},
         {"x": 1, "y": 1, "w": 1, "h": 1},
         {"x": 1, "y": 2, "w": 1, "h": 1}
     ])),
    ('large_right_2left', 'Large droite + 2 gauche', '1 grand + 2 petits', 2, 2,
     json.dumps([
         {"x": 1, "y": 0, "w": 1, "h": 2},
         {"x": 0, "y": 0, "w": 1, "h": 1},
         {"x": 0, "y": 1, "w": 1, "h": 1}
     ])),
    ('grid_4x1', 'Grille (4×1)', '4 widgets horizontaux', 4, 1,
     json.dumps([
         {"x": 0, "y": 0, "w": 1, "h": 1},
         {"x": 1, "y": 0, "w": 1, "h": 1},
         {"x": 2, "y": 0, "w": 1, "h": 1},
         {"x": 3, "y": 0, "w": 1, "h": 1}
     ])),
    ('grid_4x2', 'Grille (4×2)', '8 widgets égaux', 4, 2,
     json.dumps([
         {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1},
         {"x": 2, "y": 0, "w": 1, "h": 1}, {"x": 3, "y": 0, "w": 1, "h": 1},
         {"x": 0, "y": 1, "w": 1, "h": 1}, {"x": 1, "y": 1, "w": 1, "h": 1},
         {"x": 2, "y": 1, "w": 1, "h": 1}, {"x": 3, "y": 1, "w": 1, "h": 1}
     ])),
    ('grid_3x3', 'Grille (3×3)', '9 widgets égaux', 3, 3,
     json.dumps([
         {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1}, {"x": 2, "y": 0, "w": 1, "h": 1},
         {"x": 0, "y": 1, "w": 1, "h": 1}, {"x": 1, "y": 1, "w": 1, "h": 1}, {"x": 2, "y": 1, "w": 1, "h": 1},
         {"x": 0, "y": 2, "w": 1, "h": 1}, {"x": 1, "y": 2, "w": 1, "h": 1}, {"x": 2, "y": 2, "w": 1, "h": 1}
     ])),
    ('large_top_4bottom', 'Large haut + 4 bas', '1 grand + 4 petits', 4, 2,
     json.dumps([
         {"x": 0, "y": 0, "w": 4, "h": 1},
         {"x": 0, "y": 1, "w": 1, "h": 1}, {"x": 1, "y": 1, "w": 1, "h": 1},
         {"x": 2, "y": 1, "w": 1, "h": 1}, {"x": 3, "y": 1, "w": 1, "h": 1}
     ])),
    ('sidebar_left_4grid', 'Barre gauche + grille 2×2', '1 grand + 4 widgets', 3, 2,
     json.dumps([
         {"x": 0, "y": 0, "w": 1, "h": 2},
         {"x": 1, "y": 0, "w": 1, "h": 1}, {"x": 2, "y": 0, "w": 1, "h": 1},
         {"x": 1, "y": 1, "w": 1, "h": 1}, {"x": 2, "y": 1, "w": 1, "h": 1}
     ])),
    # Tableau de bord mural façon Pundus (30/12/2026) : grand panneau Missions à
    # gauche sur toute la hauteur, colonne droite Heure / Météo / Dépendances.
    ('mural_pundus', 'Mural Pundus', 'Missions + heure, météo, dépendances', 2, 3,
     json.dumps([
         {"x": 0, "y": 0, "w": 1, "h": 3},
         {"x": 1, "y": 0, "w": 1, "h": 1},
         {"x": 1, "y": 1, "w": 1, "h": 1},
         {"x": 1, "y": 2, "w": 1, "h": 1}
     ])),
]

# Proportions par défaut du gabarit mural (colonnes 73 % / 27 %, lignes
# 22 % / 20 % / 58 %) : utilisées quand la slide n'a pas de personnalisation.
MURAL_PUNDUS_TRACKS = {
    'cols': [0.73, 0.27],
    'rows': [0.22, 0.20, 0.58],
}

# Widgets et configuration de la slide « Mural Pundus » proposée à la création
# (nouvelle installation ou bouton « Mural Pundus » de l'éditeur de slides).
MURAL_PUNDUS_WIDGETS = [
    ('fabtrack_missions', {
        'filtre_dependances': 'sans_externe',
        'rotation': True,
        'defilement': True,
        'theme': 'clair',
    }),
    ('horloge', {'theme': 'clair'}),
    ('meteo', {'theme': 'clair'}),
    ('fabtrack_dependances', {'theme': 'clair'}),
]


def normaliser_layout_config(config, colonnes, lignes):
    """Valide une personnalisation de colonnes/lignes pour une slide.

    Le format stocké est ``{"cols": [0.5, 0.5], "rows": [0.6, 0.4]}`` :
    des fractions normalisées dont la somme vaut 1. Une configuration vide
    conserve le rendu égalitaire historique des gabarits.
    """
    if config is None or config == '':
        return {}
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except (TypeError, ValueError):
            raise ValueError('layout_config doit être un objet JSON')
    if not isinstance(config, dict):
        raise ValueError('layout_config doit être un objet')

    resultat = {}
    for axe, nombre in (('cols', colonnes), ('rows', lignes)):
        valeurs = config.get(axe)
        if valeurs is None:
            continue
        if not isinstance(nombre, int) or not 1 <= nombre <= 8:
            raise ValueError('dimensions de layout invalides')
        if not isinstance(valeurs, list) or len(valeurs) != nombre:
            raise ValueError(f'{axe} doit contenir {nombre} valeurs')

        propres = []
        for valeur in valeurs:
            if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
                raise ValueError(f'{axe} doit contenir des nombres')
            valeur = float(valeur)
            if not math.isfinite(valeur) or valeur <= 0:
                raise ValueError(f'{axe} doit contenir des nombres positifs')
            propres.append(valeur)

        total = sum(propres)
        normalisees = [valeur / total for valeur in propres]
        if min(normalisees) < 0.05:
            raise ValueError(f'chaque valeur de {axe} doit représenter au moins 5 %')
        normalisees = [round(valeur, 4) for valeur in normalisees]
        normalisees[-1] = round(1.0 - sum(normalisees[:-1]), 4)
        if normalisees[-1] <= 0:
            raise ValueError(f'{axe} invalide')
        resultat[axe] = normalisees

    return resultat


def layout_config_mural_pundus():
    """Configuration de proportions du gabarit mural (copie sûre à modifier)."""
    return {'cols': list(MURAL_PUNDUS_TRACKS['cols']), 'rows': list(MURAL_PUNDUS_TRACKS['rows'])}


def lire_layout_config(raw, colonnes, lignes):
    """Décode la configuration stockée ; une valeur invalide retombe sur {}."""
    if not raw:
        return {}
    try:
        return normaliser_layout_config(raw, colonnes, lignes)
    except (TypeError, ValueError):
        return {}


def _is_running_in_docker():
    return os.path.exists('/.dockerenv')


def _default_fabtrack_url():
    from_env = (os.environ.get('FABTRACK_URL') or '').strip().rstrip('/')
    if from_env:
        return from_env
    if _is_running_in_docker():
        return 'http://host.docker.internal:5555'
    return 'http://localhost:5555'


def get_db():
    """Retourne une connexion à la base de données avec row_factory."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    # Meme valeur que les autres applications de la suite.
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db():
    """Initialise la base de données avec le schéma."""
    conn = get_db()
    c = conn.cursor()

    # Le mode WAL est persistant au niveau du fichier DB.
    # L'appliquer ici évite de répéter un PRAGMA potentiellement bloquant
    # à chaque nouvelle connexion (impact observé sur /api/worker/status).
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")

    c.executescript('''
    -- PHASE 1.5 : FabBoard est un système d'AFFICHAGE UNIQUEMENT
    -- Les activités sont gérées par FabTrack, pas par FabBoard
    -- Cette table a été supprimée pour éviter la redondance

    -- Table des sources de données externes
    CREATE TABLE IF NOT EXISTS sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom TEXT NOT NULL,
        type TEXT NOT NULL,                 -- 'fabtrack', 'repetier', 'prusalink', 'openweathermap', 'rss', 'http'
        url TEXT NOT NULL,
        credentials_json TEXT DEFAULT '{}', -- {"user": "...", "pass": "...", "apikey": "..."}
        sync_interval_sec INTEGER DEFAULT 60,
        actif INTEGER DEFAULT 1,
        derniere_sync TEXT DEFAULT '',
        derniere_erreur TEXT DEFAULT ''
    );

    -- Table cache des données sources (Phase 3)
    CREATE TABLE IF NOT EXISTS sources_cache (
        source_id INTEGER PRIMARY KEY,
        data_json TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        fetched_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
    );

    -- Table des paramètres (clé-valeur)
    CREATE TABLE IF NOT EXISTS parametres (
        cle TEXT PRIMARY KEY,
        valeur TEXT NOT NULL
    );

    -- Index pour améliorer les performances
    CREATE INDEX IF NOT EXISTS idx_sources_cache_expires ON sources_cache(expires_at);

    -- ========== PHASE 1.5 : SYSTÈME DE SLIDES ==========

    -- Table des gabarits de disposition (layouts)
    CREATE TABLE IF NOT EXISTS layouts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,          -- 'small', 'medium', 'large', 'grid_2x2', etc.
        nom TEXT NOT NULL,
        description TEXT DEFAULT '',
        colonnes INTEGER NOT NULL,
        lignes INTEGER NOT NULL,
        grille_json TEXT NOT NULL           -- JSON définissant les positions: [{"x":0,"y":0,"w":1,"h":1}, ...]
    );

    -- Table des slides configurables
    CREATE TABLE IF NOT EXISTS slides (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom TEXT NOT NULL,
        layout_id INTEGER NOT NULL,
        ordre INTEGER NOT NULL,             -- Ordre d'affichage
        temps_affichage INTEGER DEFAULT 30, -- Durée en secondes
        actif INTEGER DEFAULT 1,
        ecran INTEGER NOT NULL DEFAULT 1,   -- 1 = écran principal, 2 = second écran
        fond_type TEXT DEFAULT 'defaut',
        fond_valeur TEXT DEFAULT '',
        layout_ratio INTEGER DEFAULT 60,    -- Ratio hauteur grand bloc pour layouts large_top_* (en %)
        layout_config_json TEXT DEFAULT '{}', -- Fractions colonnes/lignes personnalisées par slide
        planning_json TEXT DEFAULT '{}',    -- Jours, plage horaire et priorité d'affichage
        created_at TEXT DEFAULT (datetime('now','localtime')),
        updated_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY(layout_id) REFERENCES layouts(id) ON DELETE RESTRICT
    );

    -- Table des widgets disponibles
    CREATE TABLE IF NOT EXISTS widgets_disponibles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,          -- 'compteurs', 'activites', 'fabtrack', 'meteo', etc.
        nom TEXT NOT NULL,
        description TEXT DEFAULT '',
        icone TEXT DEFAULT '📊',
        categorie TEXT DEFAULT 'general'    -- 'general', 'fabtrack', 'imprimantes', 'pretgo'
    );

    -- Table de placement des widgets dans les slides
    CREATE TABLE IF NOT EXISTS slide_widgets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slide_id INTEGER NOT NULL,
        widget_id INTEGER NOT NULL,
        position INTEGER NOT NULL,          -- Index de position dans le layout (0, 1, 2...)
        config_json TEXT DEFAULT '{}',      -- Configuration spécifique du widget
        FOREIGN KEY(slide_id) REFERENCES slides(id) ON DELETE CASCADE,
        FOREIGN KEY(widget_id) REFERENCES widgets_disponibles(id) ON DELETE RESTRICT,
        UNIQUE(slide_id, position)
    );

    -- Table du thème
    CREATE TABLE IF NOT EXISTS theme (
        id INTEGER PRIMARY KEY CHECK (id = 1), -- Une seule ligne
        mode TEXT DEFAULT 'light',             -- 'dark' ou 'light'
        style TEXT DEFAULT 'pundus',           -- 'pundus' (nouveau) ou 'classique' (stable)
        couleur_primaire TEXT DEFAULT '#ff6b35',
        couleur_secondaire TEXT DEFAULT '#004e89',
        couleur_succes TEXT DEFAULT '#28a745',
        couleur_danger TEXT DEFAULT '#dc3545',
        couleur_warning TEXT DEFAULT '#ffc107',
        couleur_info TEXT DEFAULT '#17a2b8',
        transition_speed INTEGER DEFAULT 1000  -- Durée transitions en ms
    );

    -- Index
    CREATE INDEX IF NOT EXISTS idx_slides_ordre ON slides(ordre);
    CREATE INDEX IF NOT EXISTS idx_slides_actif ON slides(actif);
    CREATE INDEX IF NOT EXISTS idx_slide_widgets_slide ON slide_widgets(slide_id);
    CREATE INDEX IF NOT EXISTS idx_sources_cache_source ON sources_cache(source_id);

    -- Jetons de soumission : deux envois du meme formulaire ne creent qu'une
    -- ressource (double clic, reessai apres coupure reseau).
    CREATE TABLE IF NOT EXISTS idempotence_soumissions (
        cle TEXT PRIMARY KEY,
        cible TEXT NOT NULL DEFAULT 'slide',
        ressource_id INTEGER,
        cree_le TEXT DEFAULT (datetime('now','localtime'))
    );
    ''')

    # Insérer les paramètres par défaut si la table est vide
    if c.execute('SELECT COUNT(*) FROM parametres').fetchone()[0] == 0:
        c.executemany('INSERT OR IGNORE INTO parametres (cle, valeur) VALUES (?, ?)', [
            ('refresh_interval', '30'),
            ('theme', 'light'),
            ('fablab_name', "Loritz'Lab"),
            ('show_fabtrack', '1'),
            ('show_printers', '1'),
        ])

    # ========== Initialiser les layouts (inspirés Windows 11) ==========
    if c.execute('SELECT COUNT(*) FROM layouts').fetchone()[0] == 0:
        layouts_defaults = [
            # Petit (1×1) - 1 widget
            ('small', 'Petit (1×1)', '1 widget plein écran', 1, 1, 
             json.dumps([{"x": 0, "y": 0, "w": 1, "h": 1}])),
            
            # Moyen horizontal (2×1) - 2 widgets côte à côte
            ('medium_h', 'Moyen (2×1)', '2 widgets horizontaux', 2, 1,
             json.dumps([{"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1}])),
            
            # Moyen vertical (1×2) - 2 widgets empilés
            ('medium_v', 'Moyen (1×2)', '2 widgets verticaux', 1, 2,
             json.dumps([{"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 0, "y": 1, "w": 1, "h": 1}])),
            
            # Grille 3×1 - 3 widgets horizontaux
            ('grid_3x1', 'Grille (3×1)', '3 widgets horizontaux', 3, 1,
             json.dumps([
                 {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1}, {"x": 2, "y": 0, "w": 1, "h": 1}
             ])),
            
            # Grille 2×2 - 4 widgets égaux
            ('grid_2x2', 'Grille (2×2)', '4 widgets égaux', 2, 2,
             json.dumps([
                 {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1},
                 {"x": 0, "y": 1, "w": 1, "h": 1}, {"x": 1, "y": 1, "w": 1, "h": 1}
             ])),
            
            # Grille 3×2 - 6 widgets égaux
            ('grid_3x2', 'Grille (3×2)', '6 widgets égaux', 3, 2,
             json.dumps([
                 {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1}, {"x": 2, "y": 0, "w": 1, "h": 1},
                 {"x": 0, "y": 1, "w": 1, "h": 1}, {"x": 1, "y": 1, "w": 1, "h": 1}, {"x": 2, "y": 1, "w": 1, "h": 1}
             ])),
            
            # Grille 2×3 - 6 widgets égaux (vertical)
            ('grid_2x3', 'Grille (2×3)', '6 widgets égaux verticaux', 2, 3,
             json.dumps([
                 {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1},
                 {"x": 0, "y": 1, "w": 1, "h": 1}, {"x": 1, "y": 1, "w": 1, "h": 1},
                 {"x": 0, "y": 2, "w": 1, "h": 1}, {"x": 1, "y": 2, "w": 1, "h": 1}
             ])),
            
            # Grand gauche + 2 petits droite
            ('large_left_2right', 'Large gauche + 2 droite', '1 grand + 2 petits', 2, 2,
             json.dumps([
                 {"x": 0, "y": 0, "w": 1, "h": 2},  # Grand à gauche
                 {"x": 1, "y": 0, "w": 1, "h": 1},  # Petit en haut à droite
                 {"x": 1, "y": 1, "w": 1, "h": 1}   # Petit en bas à droite
             ])),
            
            # Grand haut + 2 petits bas
            ('large_top_2bottom', 'Large haut + 2 bas', '1 grand + 2 petits', 2, 2,
             json.dumps([
                 {"x": 0, "y": 0, "w": 2, "h": 1},  # Grand en haut
                 {"x": 0, "y": 1, "w": 1, "h": 1},  # Petit en bas à gauche
                 {"x": 1, "y": 1, "w": 1, "h": 1}   # Petit en bas à droite
             ])),
            
            # Grand haut + 3 petits bas
            ('large_top_3bottom', 'Large haut + 3 bas', '1 grand + 3 petits', 3, 2,
             json.dumps([
                 {"x": 0, "y": 0, "w": 3, "h": 1},  # Grand en haut
                 {"x": 0, "y": 1, "w": 1, "h": 1},  # Petit 1
                 {"x": 1, "y": 1, "w": 1, "h": 1},  # Petit 2
                 {"x": 2, "y": 1, "w": 1, "h": 1}   # Petit 3
             ])),
        ]
        layouts_defaults.extend(LAYOUTS_VARIES)
        
        c.executemany(
            'INSERT INTO layouts (code, nom, description, colonnes, lignes, grille_json) VALUES (?, ?, ?, ?, ?, ?)',
            layouts_defaults
        )

    # ========== Initialiser les widgets disponibles ==========
    if c.execute('SELECT COUNT(*) FROM widgets_disponibles').fetchone()[0] == 0:
        widgets_defaults = [
            ('compteurs', 'Compteurs FabTrack', 'Compteurs d\'activités depuis FabTrack (lecture seule)', '📊', 'fabtrack'),
            ('activites', 'Activités FabTrack', 'Liste des activités depuis FabTrack (lecture seule)', '📋', 'fabtrack'),
            ('horloge', 'Horloge', 'Affiche l\'heure actuelle', '🕐', 'general'),
            ('fabtrack_stats', 'Stats FabTrack', 'Statistiques globales FabTrack', '📈', 'fabtrack'),
            ('fabtrack_conso', 'Consommations FabTrack', 'Dernières consommations FabTrack', '📉', 'fabtrack'),
            ('fabtrack_machines', 'État machines', 'État des machines FabTrack', '🔧', 'fabtrack'),
            ('fabtrack_missions', 'Missions FabTrack', 'Tableau missions depuis FabTrack (lecture seule)', '✅', 'fabtrack'),
            ('fabtrack_dependances', 'Dépendances externes', 'Missions rattachées à un service externe (lecture seule)', '🔗', 'fabtrack'),
            ('fabtrack_depassements', 'Dépassements de seuil', 'Saisies au-dessus du seuil de leur catégorie (lecture seule)', '⚠️', 'fabtrack'),
            ('pretgo_menus', 'Menu de la semaine', 'Menus de la semaine en cours exposés par PretGo (lecture seule)', '🍽️', 'pretgo'),
            ('imprimantes', 'Imprimantes 3D', 'État des imprimantes 3D', '🖨️', 'imprimantes'),
            ('meteo', 'Météo', 'Météo locale', '🌤️', 'general'),
            ('texte_libre', 'Texte libre', 'Zone de texte personnalisée', '📝', 'general'),
            ('image', 'Image', 'Affiche une image (JPG, PNG)', '🖼️', 'general'),
            ('video', 'Vidéo', 'Affiche une vidéo locale ou YouTube/Dailymotion', '🎬', 'general'),
            ('timer', 'Timer', 'Compte à rebours vers une date/heure cible', '⏱️', 'general'),
            ('gif', 'GIF', 'Affiche un GIF animé (Tenor ou local)', '🎞️', 'general'),
            ('webpage', 'Page web', 'Affiche une page web en plein écran', '🌐', 'general'),
        ]
        
        c.executemany(
            'INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)',
            widgets_defaults
        )

    # ========== Initialiser le thème par défaut ==========
    if c.execute('SELECT COUNT(*) FROM theme').fetchone()[0] == 0:
        c.execute('''
            INSERT INTO theme (id, mode, style, couleur_primaire, couleur_secondaire, 
                              couleur_succes, couleur_danger, couleur_warning, couleur_info, transition_speed)
            VALUES (1, 'light', 'pundus', '#ff6b35', '#004e89', '#28a745', '#dc3545', '#ffc107', '#17a2b8', 1000)
        ''')

    # ========== Créer une slide par défaut ==========
    # Nouvelles installations uniquement : le gabarit « Mural Pundus » (grand
    # panneau Missions à gauche, Heure / Météo / Dépendances à droite). Les
    # bases existantes gardent leurs slides : migrate_db() ajoute seulement le
    # gabarit, et l'éditeur propose le bouton « Mural Pundus ».
    if c.execute('SELECT COUNT(*) FROM slides').fetchone()[0] == 0:
        ligne_layout = c.execute('SELECT id FROM layouts WHERE code = ?', ('mural_pundus',)).fetchone()
        layout_id = ligne_layout[0] if ligne_layout else c.execute(
            'SELECT id FROM layouts WHERE code = ?', ('grid_3x2',)
        ).fetchone()[0]
        est_mural = ligne_layout is not None

        c.execute('''
            INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif, layout_config_json)
            VALUES (?, ?, 1, 30, 1, ?)
        ''', ('Tableau de bord mural' if est_mural else 'Dashboard principal', layout_id,
              json.dumps(MURAL_PUNDUS_TRACKS) if est_mural else '{}'))

        slide_id = c.lastrowid

        if est_mural:
            widgets_initiaux = MURAL_PUNDUS_WIDGETS
        else:
            # Repli si le gabarit mural manque : anciens widgets par défaut.
            widgets_initiaux = [(code, {}) for code in
                                ('compteurs', 'activites', 'fabtrack_stats', 'imprimantes', 'fabtrack_missions')]
        for idx, (widget_code, config_widget) in enumerate(widgets_initiaux):
            ligne_widget = c.execute(
                'SELECT id FROM widgets_disponibles WHERE code = ?', (widget_code,)
            ).fetchone()
            if not ligne_widget:
                continue
            c.execute('''
                INSERT INTO slide_widgets (slide_id, widget_id, position, config_json)
                VALUES (?, ?, ?, ?)
            ''', (slide_id, ligne_widget[0], idx, json.dumps(config_widget)))

    stamp_schema_version(
        conn,
        app_name='fabboard',
        version=FABBOARD_SCHEMA_VERSION,
        label='init_db idempotent migrations',
    )
    assert_min_schema_version(conn, FABBOARD_SCHEMA_VERSION, app_name='fabboard')

    conn.commit()
    conn.close()
    print(f'[FabBoard] Base de données initialisée : {DB_PATH}')


def migrate_db():
    """Migrations incrémentales pour les bases de données existantes."""
    conn = get_db()
    c = conn.cursor()

    # Table d'idempotence : la creation idempotente des slides fonctionne aussi
    # sur les bases existantes, sans toucher aux slides deja presentes.
    c.execute('''
        CREATE TABLE IF NOT EXISTS idempotence_soumissions (
            cle TEXT PRIMARY KEY,
            cible TEXT NOT NULL DEFAULT 'slide',
            ressource_id INTEGER,
            cree_le TEXT DEFAULT (datetime('now','localtime'))
        )
    ''')

    # Migration : style visuel global du tableau de bord.
    # Les bases existantes passent au style Pundus par défaut ; le style
    # Classique reste disponible dans les réglages.
    colonnes_theme = [row[1] for row in c.execute("PRAGMA table_info(theme)").fetchall()]
    if 'style' not in colonnes_theme:
        c.execute("ALTER TABLE theme ADD COLUMN style TEXT DEFAULT 'pundus'")
        c.execute("UPDATE theme SET style = 'pundus' WHERE style IS NULL OR style = ''")
        print('[FabBoard] Migration : colonne style ajoutée à theme (pundus par défaut)')
    else:
        # Les bases de la refonte 3.49–3.50 portaient style='refonte' (un seul
        # skin). Elles basculent sur le skin Pundus ; un choix explicite
        # 'classique' enregistré via les réglages est conservé.
        c.execute("UPDATE theme SET style = 'pundus' WHERE style IS NULL OR style = '' OR style = 'refonte'")

    # Migration : ajouter le widget 'image' s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'image'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('image', 'Image', 'Affiche une image (JPG, PNG)', '🖼️', 'general')
        )
        print('[FabBoard] Migration : widget image ajouté')

    # Migration : ajouter les colonnes fond_type/fond_valeur à la table slides
    columns = [row[1] for row in c.execute("PRAGMA table_info(slides)").fetchall()]
    if 'fond_type' not in columns:
        c.execute("ALTER TABLE slides ADD COLUMN fond_type TEXT DEFAULT 'defaut'")
        c.execute("ALTER TABLE slides ADD COLUMN fond_valeur TEXT DEFAULT ''")
        print('[FabBoard] Migration : colonnes fond_type/fond_valeur ajoutées à slides')

    # Migration : ajouter le ratio de hauteur configurable pour les layouts large_top_*
    if 'layout_ratio' not in columns:
        c.execute("ALTER TABLE slides ADD COLUMN layout_ratio INTEGER DEFAULT 60")
        print('[FabBoard] Migration : colonne layout_ratio ajoutée à slides')

    # Migration : affectation de la slide à un écran (1 principal, 2 secondaire).
    # Les slides existantes restent sur l'écran 1 : aucun changement visible.
    if 'ecran' not in columns:
        c.execute("ALTER TABLE slides ADD COLUMN ecran INTEGER NOT NULL DEFAULT 1")
        print('[FabBoard] Migration : colonne ecran ajoutée à slides')

    # Migration : personnalisation des largeurs de colonnes et hauteurs de lignes.
    # La valeur par défaut {} conserve le rendu historique des gabarits.
    if 'layout_config_json' not in columns:
        c.execute("ALTER TABLE slides ADD COLUMN layout_config_json TEXT DEFAULT '{}'")
        print('[FabBoard] Migration : colonne layout_config_json ajoutée à slides')

    # Migration : planning d'affichage par slide (jours, plage horaire, priorité).
    # La valeur par défaut {} conserve le cycle historique : toutes les slides
    # restent affichées tant qu'aucun planning n'est configuré.
    if 'planning_json' not in columns:
        c.execute("ALTER TABLE slides ADD COLUMN planning_json TEXT DEFAULT '{}'")
        print('[FabBoard] Migration : colonne planning_json ajoutée à slides')

    # Migration : ajouter le widget 'video' s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'video'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('video', 'Vidéo', 'Affiche une vidéo locale ou YouTube/Dailymotion', '🎬', 'general')
        )
        print('[FabBoard] Migration : widget video ajouté')

    # Migration : ajouter le widget 'timer' s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'timer'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('timer', 'Timer', 'Compte à rebours vers une date/heure cible', '⏱️', 'general')
        )
        print('[FabBoard] Migration : widget timer ajouté')

    # Migration : ajouter le layout 'grid_3x1' s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM layouts WHERE code = 'grid_3x1'").fetchone()[0] == 0:
        c.execute(
            'INSERT INTO layouts (code, nom, description, colonnes, lignes, grille_json) VALUES (?, ?, ?, ?, ?, ?)',
            ('grid_3x1', 'Grille (3×1)', '3 widgets horizontaux', 3, 1,
             json.dumps([
                 {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 0, "w": 1, "h": 1}, {"x": 2, "y": 0, "w": 1, "h": 1}
             ]))
        )
        print('[FabBoard] Migration : layout grid_3x1 ajouté')

    # Migration : ajouter les gabarits variés (idempotent, sans écraser un
    # gabarit existant ni déplacer les slides qui l'utilisent).
    for layout in LAYOUTS_VARIES:
        if c.execute('SELECT COUNT(*) FROM layouts WHERE code = ?', (layout[0],)).fetchone()[0] == 0:
            c.execute(
                'INSERT INTO layouts (code, nom, description, colonnes, lignes, grille_json) VALUES (?, ?, ?, ?, ?, ?)',
                layout
            )
            print(f'[FabBoard] Migration : layout {layout[0]} ajouté')

    # Migration : ajouter le widget 'gif' s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'gif'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('gif', 'GIF', 'Affiche un GIF animé (Tenor ou local)', '🎞️', 'general')
        )
        print('[FabBoard] Migration : widget gif ajouté')

    # Migration : ajouter le widget 'webpage' s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'webpage'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('webpage', 'Page web', 'Affiche une page web en plein écran', '🌐', 'general')
        )
        print('[FabBoard] Migration : widget webpage ajouté')

    # Migration : widget des missions FabTrack qui dépendent d'un service externe.
    # Le marqueur vient de `missions.service_id` (chantier FabTrack 2.14.0).
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'fabtrack_dependances'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('fabtrack_dependances', 'Dépendances externes',
             "Missions FabTrack en attente d'un autre service (CMIL, rectorat…)", '🔗', 'fabtrack')
        )
        print('[FabBoard] Migration : widget fabtrack_dependances ajouté')

    # Migration : widget PretGo « Menu de la semaine ».
    pretgo_widgets = (
        ('pretgo_menus', 'Menu de la semaine',
         'Menus de la semaine en cours exposés par PretGo (lecture seule)', '🍽️', 'pretgo'),
    )
    for code, nom, description, icone, categorie in pretgo_widgets:
        if c.execute(
            'SELECT COUNT(*) FROM widgets_disponibles WHERE code = ?', (code,)
        ).fetchone()[0] == 0:
            c.execute(
                'INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)',
                (code, nom, description, icone, categorie)
            )
            print(f'[FabBoard] Migration : widget {code} ajouté')

    # Migration : ajouter le widget fabtrack_conso s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'fabtrack_conso'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('fabtrack_conso', 'Consommations FabTrack', 'Dernières consommations FabTrack', '📉', 'fabtrack')
        )
        print('[FabBoard] Migration : widget fabtrack_conso ajouté')

    # Migration : ajouter le widget des depassements de seuil s'il n'existe pas
    if c.execute("SELECT COUNT(*) FROM widgets_disponibles WHERE code = 'fabtrack_depassements'").fetchone()[0] == 0:
        c.execute(
            "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)",
            ('fabtrack_depassements', 'Dépassements de seuil', 'Saisies au-dessus du seuil de leur catégorie (lecture seule)', '⚠️', 'fabtrack')
        )
        print('[FabBoard] Migration : widget fabtrack_depassements ajouté')

    # Migration : retrait définitif du widget Tournée du jour (refonte 3.49.0).
    tournee_widget = c.execute(
        "SELECT id FROM widgets_disponibles WHERE code = 'pretgo_tournee'"
    ).fetchone()
    if tournee_widget:
        c.execute('DELETE FROM slide_widgets WHERE widget_id = ?', (tournee_widget['id'],))
        c.execute('DELETE FROM widgets_disponibles WHERE id = ?', (tournee_widget['id'],))
        print('[FabBoard] Migration : widget pretgo_tournee retiré')

    # Migration : remapper les anciens codes de widgets vers les codes canoniques.
    legacy_map = {
        'missions': ('fabtrack_missions', 'Missions FabTrack', 'Tableau missions depuis FabTrack (lecture seule)', '✅', 'fabtrack'),
        'machines': ('fabtrack_machines', 'État machines', 'État des machines FabTrack', '🔧', 'fabtrack'),
        'fabtrack': ('fabtrack_stats', 'Stats FabTrack', 'Statistiques globales FabTrack', '📈', 'fabtrack'),
        'graph_conso': ('fabtrack_conso', 'Consommations FabTrack', 'Dernières consommations FabTrack', '📉', 'fabtrack'),
    }
    for old_code, (new_code, new_nom, new_desc, new_icon, new_cat) in legacy_map.items():
        old_row = c.execute('SELECT id FROM widgets_disponibles WHERE code = ?', (old_code,)).fetchone()
        if not old_row:
            continue

        new_row = c.execute('SELECT id FROM widgets_disponibles WHERE code = ?', (new_code,)).fetchone()
        if not new_row:
            c.execute(
                'INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?, ?, ?, ?, ?)',
                (new_code, new_nom, new_desc, new_icon, new_cat)
            )
            new_id = c.lastrowid
        else:
            new_id = new_row['id']

        old_id = old_row['id']
        c.execute('UPDATE slide_widgets SET widget_id = ? WHERE widget_id = ?', (new_id, old_id))
        c.execute('DELETE FROM widgets_disponibles WHERE id = ?', (old_id,))
        print(f'[FabBoard] Migration : widget legacy "{old_code}" remappé vers "{new_code}"')

    # Migration : retrait définitif de CalDAV et du widget calendrier.
    # La source et ses données dérivées partent ensemble ; les placements des
    # autres widgets ne sont pas déplacés et les autres sources sont intactes.
    caldav_sources = c.execute(
        "SELECT id FROM sources WHERE type = 'nextcloud_caldav'"
    ).fetchall()
    if caldav_sources:
        source_ids = [row['id'] for row in caldav_sources]
        placeholders = ','.join('?' * len(source_ids))
        try:
            c.execute(
                f'DELETE FROM evenements_calendrier WHERE source_id IN ({placeholders})',
                source_ids,
            )
        except sqlite3.OperationalError:
            # Table déjà retirée par une migration antérieure.
            pass
        c.execute(
            f'DELETE FROM sources_cache WHERE source_id IN ({placeholders})',
            source_ids,
        )
        c.execute(
            f'DELETE FROM sources WHERE id IN ({placeholders})',
            source_ids,
        )
        print(f'[FabBoard] Migration : {len(source_ids)} source(s) CalDAV retirée(s)')

    calendar_widget = c.execute(
        "SELECT id FROM widgets_disponibles WHERE code = 'calendrier'"
    ).fetchone()
    if calendar_widget:
        c.execute('DELETE FROM slide_widgets WHERE widget_id = ?', (calendar_widget['id'],))
        c.execute('DELETE FROM widgets_disponibles WHERE id = ?', (calendar_widget['id'],))
        print('[FabBoard] Migration : widget calendrier retiré')

    c.execute(
        "DELETE FROM parametres WHERE cle IN ('show_calendar', 'max_evenements_dashboard')"
    )
    c.execute('DROP TABLE IF EXISTS evenements_calendrier')

    # Migration : nom visible « FabTrack » dans les widgets et sources existants.
    c.execute(
        "UPDATE widgets_disponibles SET "
        "nom = REPLACE(nom, 'Fabtrack', 'FabTrack'), "
        "description = REPLACE(description, 'Fabtrack', 'FabTrack') "
        "WHERE nom LIKE '%Fabtrack%' OR description LIKE '%Fabtrack%'"
    )
    c.execute(
        "UPDATE sources SET nom = REPLACE(nom, 'Fabtrack', 'FabTrack') "
        "WHERE nom LIKE '%Fabtrack%'"
    )

    stamp_schema_version(
        conn,
        app_name='fabboard',
        version=FABBOARD_SCHEMA_VERSION,
        label='migrate_db idempotent migrations',
    )
    assert_min_schema_version(conn, FABBOARD_SCHEMA_VERSION, app_name='fabboard')

    conn.commit()
    conn.close()


# ========== PHASE 1.5 : FONCTIONS SLIDES ==========

def get_all_slides(include_inactive=False):
    """
    Retourne toutes les slides avec leurs widgets.
    Optimisé : 2 requêtes au lieu de N+1.
    """
    conn = get_db()
    
    query = '''
        SELECT s.*, l.code as layout_code, l.nom as layout_nom, 
               l.colonnes, l.lignes, l.grille_json
        FROM slides s
        JOIN layouts l ON s.layout_id = l.id
        WHERE s.actif = 1
        ORDER BY s.ordre
    ''' if not include_inactive else '''
        SELECT s.*, l.code as layout_code, l.nom as layout_nom,
               l.colonnes, l.lignes, l.grille_json
        FROM slides s
        JOIN layouts l ON s.layout_id = l.id
        ORDER BY s.ordre
    '''
    
    slides_rows = conn.execute(query).fetchall()
    if not slides_rows:
        conn.close()
        return []

    slides = [dict(row) for row in slides_rows]
    for slide in slides:
        slide['layout_config'] = lire_layout_config(
            slide.get('layout_config_json'), slide.get('colonnes'), slide.get('lignes')
        )
        slide['planning'] = lire_planning(slide.get('planning_json'))
    slide_ids = [s['id'] for s in slides]

    # Charger TOUS les widgets en une seule requête
    placeholders = ','.join('?' * len(slide_ids))
    widgets_query = f'''
        SELECT sw.*, w.code as widget_code, w.nom as widget_nom, 
               w.icone, w.categorie, w.description
        FROM slide_widgets sw
        JOIN widgets_disponibles w ON sw.widget_id = w.id
        WHERE sw.slide_id IN ({placeholders})
        ORDER BY sw.position
    '''
    all_widgets = conn.execute(widgets_query, slide_ids).fetchall()
    conn.close()

    # Grouper par slide_id ; une slide qui ne contenait que des widgets masqués
    # est retirée de la rotation (mais reste en base pour la réactivation).
    widgets_by_slide = {}
    hidden_slide_ids = set()
    for w in all_widgets:
        wd = dict(w)
        if pretgo_widget_hidden(wd.get('widget_code')):
            hidden_slide_ids.add(wd['slide_id'])
            continue
        widgets_by_slide.setdefault(wd['slide_id'], []).append(wd)

    slides = [
        slide for slide in slides
        if not (
            slide['id'] in hidden_slide_ids
            and not widgets_by_slide.get(slide['id'])
        )
    ]
    for slide in slides:
        slide['widgets'] = widgets_by_slide.get(slide['id'], [])
    
    return slides


def get_slide_by_id(slide_id):
    """Retourne une slide avec tous ses détails."""
    conn = get_db()
    
    slide = conn.execute('''
        SELECT s.*, l.code as layout_code, l.nom as layout_nom,
               l.colonnes, l.lignes, l.grille_json
        FROM slides s
        JOIN layouts l ON s.layout_id = l.id
        WHERE s.id = ?
    ''', (slide_id,)).fetchone()
    
    if not slide:
        conn.close()
        return None
    
    slide = dict(slide)
    slide['layout_config'] = lire_layout_config(
        slide.get('layout_config_json'), slide.get('colonnes'), slide.get('lignes')
    )
    slide['planning'] = lire_planning(slide.get('planning_json'))
    
    # Charger les widgets
    widgets_query = '''
        SELECT sw.*, w.code as widget_code, w.nom as widget_nom,
               w.icone, w.categorie, w.description
        FROM slide_widgets sw
        JOIN widgets_disponibles w ON sw.widget_id = w.id
        WHERE sw.slide_id = ?
        ORDER BY sw.position
    '''
    
    slide['widgets'] = [
        item for item in (
            dict(w) for w in conn.execute(widgets_query, (slide_id,)).fetchall()
        )
        if not pretgo_widget_hidden(item.get('widget_code'))
    ]
    
    conn.close()
    return slide


def get_all_layouts():
    """Retourne tous les layouts disponibles."""
    conn = get_db()
    layouts = [dict(row) for row in conn.execute('SELECT * FROM layouts ORDER BY id').fetchall()]
    conn.close()
    return layouts


def get_all_widgets_disponibles():
    """Retourne tous les widgets disponibles."""
    conn = get_db()
    widgets = [dict(row) for row in conn.execute('SELECT * FROM widgets_disponibles ORDER BY categorie, nom').fetchall()]
    conn.close()
    return [w for w in widgets if not pretgo_widget_hidden(w.get('code'))]


def get_theme():
    """Retourne la configuration du thème."""
    conn = get_db()
    theme = conn.execute('SELECT * FROM theme WHERE id = 1').fetchone()
    conn.close()
    return dict(theme) if theme else None


def update_theme(mode=None, style=None, couleur_primaire=None, couleur_secondaire=None, transition_speed=None):
    """Met à jour le thème."""
    conn = get_db()
    
    updates = []
    params = []
    
    if mode:
        updates.append('mode = ?')
        params.append(mode)
    if style:
        updates.append('style = ?')
        params.append(style)
    if couleur_primaire:
        updates.append('couleur_primaire = ?')
        params.append(couleur_primaire)
    if couleur_secondaire:
        updates.append('couleur_secondaire = ?')
        params.append(couleur_secondaire)
    if transition_speed is not None:
        updates.append('transition_speed = ?')
        params.append(transition_speed)
    
    if updates:
        query = f'UPDATE theme SET {", ".join(updates)} WHERE id = 1'
        conn.execute(query, params)
        conn.commit()
    
    conn.close()


# ============================================================
# DONNÉES DE DÉMONSTRATION
# ============================================================

def generate_demo_slides():
    """Génère des slides de test 1×1 pour chaque widget avec intervalle de 5 secondes."""
    conn = get_db(); c = conn.cursor()
    
    # D'abord, insérer quelques widgets disponibles de démonstration si pas déjà présents
    demo_widgets = [
        ('horloge', 'Horloge', 'Affiche l\'heure actuelle', '🕐', 'general'),
        ('compteurs', 'Compteurs', 'Compteurs statistiques', '📊', 'general'),
        ('activites', 'Activités récentes', 'Liste des dernières activités', '📝', 'fabtrack'),
        ('fabtrack_stats', 'Stats FabTrack', 'Données et graphiques FabTrack', '⚡', 'fabtrack'),
        ('fabtrack_machines', 'État machines', 'Statut des machines FabTrack', '🔧', 'fabtrack'),
        ('fabtrack_missions', 'Missions FabTrack', 'Tableau des missions FabTrack', '✅', 'fabtrack'),
        ('fabtrack_depassements', 'Dépassements de seuil', 'Saisies au-dessus du seuil de leur catégorie', '⚠️', 'fabtrack'),
        ('meteo', 'Météo', 'Prévisions météorologiques', '⛅', 'general'),
        ('fabtrack_conso', 'Graphique consommations', 'Évolution des consommations', '📈', 'fabtrack'),
        ('imprimantes', 'État imprimantes', 'Statut imprimantes 3D connectées', '🖨️', 'imprimantes'),
    ]
    
    for code, nom, description, icone, categorie in demo_widgets:
        c.execute('INSERT OR IGNORE INTO widgets_disponibles (code, nom, description, icone, categorie) VALUES (?,?,?,?,?)',
                  (code, nom, description, icone, categorie))
    
    # Récupérer l'ID du layout 1×1 (small)
    layout_result = c.execute('SELECT id FROM layouts WHERE code = ?', ('small',)).fetchone()
    if not layout_result:
        print('[FabBoard] Erreur: Layout 1×1 (small) non trouvé!')
        conn.close()
        return
    
    layout_id = layout_result[0]
    
    # Récupérer tous les widgets disponibles, sans ceux masqués (Pronote)
    widgets = [
        w for w in c.execute(
            'SELECT id, code, nom FROM widgets_disponibles ORDER BY categorie, nom'
        ).fetchall()
        if not pretgo_widget_hidden(w[1])
    ]
    
    # Créer une slide par widget avec intervalle de 5 secondes
    ordre = 1
    for widget_id, widget_code, widget_nom in widgets:
        slide_nom = f"Demo {widget_nom}"
        
        # Insérer le slide
        c.execute('''INSERT OR IGNORE INTO slides 
                   (nom, layout_id, ordre, temps_affichage, actif) 
                   VALUES (?,?,?,?,?)''',
                  (slide_nom, layout_id, ordre, 5, 1))  # 5 secondes d'intervalle
        
        # Récupérer l'ID du slide créé
        slide_id = c.lastrowid or c.execute('SELECT id FROM slides WHERE nom = ?', (slide_nom,)).fetchone()[0]
        
        # Ajouter le widget au slide (position 0 car layout 1×1)
        config_json = '{}'  # Configuration par défaut
        if widget_code == 'fabtrack_stats':
            config_json = '{"show_machines": true, "show_stats": true}'
        elif widget_code == 'fabtrack_conso':
            config_json = '{"max_items": 6}'
        elif widget_code == 'fabtrack_missions':
            config_json = '{"max_items": 6, "show_priorities": true}'
        elif widget_code == 'fabtrack_depassements':
            config_json = '{"max_items": 6}'
        
        c.execute('''INSERT OR IGNORE INTO slide_widgets 
                   (slide_id, widget_id, position, config_json) 
                   VALUES (?,?,?,?)''',
                  (slide_id, widget_id, 0, config_json))
        
        ordre += 1
    
    # Ajouter une source FabTrack de démonstration si pas présente
    c.execute('SELECT COUNT(*) FROM sources WHERE type = ?', ('fabtrack',))
    if c.fetchone()[0] == 0:
        fabtrack_url = _default_fabtrack_url()
        c.execute('''INSERT OR IGNORE INTO sources 
                   (nom, type, url, credentials_json, sync_interval_sec, actif) 
                   VALUES (?,?,?,?,?,?)''',
                  ('FabTrack Local', 'fabtrack', fabtrack_url, '{}', 30, 1))
        print(f'[FabBoard] Source FabTrack ajoutée: {fabtrack_url}')
    
    conn.commit()
    conn.close()
    
    print(f'[FabBoard] {len(widgets)} slides de démonstration créées (5s d\'intervalle)')


if __name__ == '__main__':
    # Test : initialiser la base
    init_db()
