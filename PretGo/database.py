"""
PretGo v1.13.3 — Module de gestion de la base de données SQLite.
Toutes les données sont stockées localement dans le dossier 'data/'.
"""

import sqlite3
import os
from fabsuite_core.schema import (
    assert_min_schema_version,
    get_schema_version,
    stamp_schema_version,
)

# Chemin vers le fichier de base de données
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
DATABASE_PATH = os.path.join(DATA_DIR, 'gestion_prets.db')
PRETGO_SCHEMA_VERSION = 2026122402


def get_db():
    """Obtenir une connexion à la base de données."""
    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    # Attend jusqu'a 5 s qu'une ecriture concurrente libere la base au lieu
    # d'echouer immediatement sur "database is locked".
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


LEGACY_ADMIN_SETTINGS = (
    'admin_password', 'password_changed', 'recovery_code_hash',
)


def purge_legacy_admin_settings():
    """Supprime les réglages de l'ancienne authentification PretGo.

    Appelée après la reprise éventuelle du mot de passe par le module commun.
    Idempotente : sur une installation neuve, il n'y a rien à supprimer.
    """
    conn = get_db()
    try:
        conn.execute(
            'DELETE FROM parametres WHERE cle IN (?, ?, ?)',
            LEGACY_ADMIN_SETTINGS,
        )
        conn.commit()
    finally:
        conn.close()
    try:
        os.remove(os.path.join(DATA_DIR, 'code_recuperation.txt'))
    except OSError:
        pass


TABLE_ARCHIVE_RAPPELS = 'rappels_email_log_archive'
RAISON_ARCHIVE_BLOCKED = 'purge: ligne blocked redondante'
# Colonnes conservées telles quelles pour pouvoir restaurer une ligne.
COLONNES_JOURNAL_RAPPELS = (
    'id', 'pret_id', 'personne_id', 'email', 'sent_at', 'status',
    'reminder_kind', 'error_message', 'depassement_heures',
)
SQL_CREATION_TABLE_ARCHIVE_RAPPELS = f'''
    CREATE TABLE IF NOT EXISTS {TABLE_ARCHIVE_RAPPELS} (
        archive_id INTEGER PRIMARY KEY AUTOINCREMENT,
        id INTEGER,
        pret_id INTEGER,
        personne_id INTEGER,
        email TEXT,
        sent_at DATETIME,
        status TEXT,
        reminder_kind TEXT,
        error_message TEXT DEFAULT '',
        depassement_heures REAL DEFAULT 0,
        archived_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        archive_reason TEXT DEFAULT ''
    )
'''


def purger_lignes_blocked_inutiles(conn):
    """Supprimer les lignes `blocked` redondantes d'un même épisode.

    Depuis la 1.11.0, le scheduler n'écrit qu'une seule ligne `blocked` par
    épisode (tant qu'aucune nouvelle tentative réelle n'a eu lieu). Les bases
    créées avant cette règle peuvent contenir plusieurs lignes de blocage
    pour un même épisode : elles alourdissent l'historique sans rien
    apprendre de plus.

    On conserve la première ligne `blocked` de chaque épisode (celle qui
    date du moment où le plafond a été atteint) et on supprime les suivantes.
    Les lignes `sent` et `failed`, qui portent le numéro des tentatives, ne
    sont jamais touchées.

    La purge est réversible : chaque ligne supprimée est d'abord copiée dans
    `rappels_email_log_archive` (créée par `init_db()`), avec `archived_at`
    et `archive_reason`.

    Retourne le nombre de lignes supprimées. Idempotent.
    """
    rows = conn.execute(
        'SELECT id, pret_id, status FROM rappels_email_log ORDER BY pret_id, id'
    ).fetchall()
    derniere_reelle = {}
    episodes_vus = set()
    a_supprimer = []
    for row in rows:
        pret_id = row['pret_id']
        if row['status'] in ('sent', 'failed'):
            derniere_reelle[pret_id] = row['id']
            continue
        if row['status'] != 'blocked':
            continue
        episode = (pret_id, derniere_reelle.get(pret_id, 0))
        if episode in episodes_vus:
            a_supprimer.append(row['id'])
        else:
            episodes_vus.add(episode)
    if a_supprimer:
        colonnes = ', '.join(COLONNES_JOURNAL_RAPPELS)
        marqueurs = ', '.join('?' for _ in a_supprimer)
        conn.execute(
            f'''INSERT INTO {TABLE_ARCHIVE_RAPPELS} ({colonnes}, archive_reason)
                SELECT {colonnes}, ? FROM rappels_email_log
                WHERE id IN ({marqueurs})''',
            [RAISON_ARCHIVE_BLOCKED, *a_supprimer],
        )
        for log_id in a_supprimer:
            conn.execute('DELETE FROM rappels_email_log WHERE id = ?', (log_id,))
    return len(a_supprimer)


def init_db():
    """Initialiser la base de données avec les tables nécessaires."""
    conn = get_db()
    cursor = conn.cursor()

    # `PRAGMA user_version` n'est estampillé qu'en fin d'init_db(). Une base
    # neuve ou un premier démarrage interrompu avant l'estampille vaut 0 : le
    # seed des données de référence doit alors compléter les tables encore
    # vides. Une base déjà estampillée a terminé son initialisation : on ne
    # ressème jamais, sinon une catégorie supprimée par l'utilisateur
    # réapparaîtrait à chaque redémarrage.
    version_avant = get_schema_version(conn)

    def table_vide(nom):
        return conn.execute(f'SELECT 1 FROM {nom} LIMIT 1').fetchone() is None

    cursor.executescript('''
        CREATE TABLE IF NOT EXISTS personnes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            prenom TEXT NOT NULL,
            categorie TEXT NOT NULL,
            classe TEXT DEFAULT '',
            email TEXT DEFAULT '',
            actif INTEGER DEFAULT 1,
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS liste_rouge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            personne_id INTEGER UNIQUE DEFAULT NULL,
            annuaire_id TEXT NOT NULL DEFAULT '',
            raison TEXT NOT NULL,
            ajoute_le DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            ajoute_par TEXT NOT NULL DEFAULT 'admin',
            FOREIGN KEY (personne_id) REFERENCES personnes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS liste_rouge_tentatives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            -- `ip` contient une empreinte HMAC, jamais l'adresse brute.
            ip TEXT NOT NULL,
            echec_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_liste_rouge_tentatives_ip
            ON liste_rouge_tentatives(ip, echec_at);
        CREATE INDEX IF NOT EXISTS idx_liste_rouge_tentatives_echec
            ON liste_rouge_tentatives(echec_at);

        CREATE TABLE IF NOT EXISTS prets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            personne_id INTEGER NOT NULL,
            descriptif_objets TEXT NOT NULL,
            date_emprunt DATETIME NOT NULL,
            date_retour DATETIME,
            retour_confirme INTEGER DEFAULT 0,
            signature_retour TEXT,
            notes TEXT DEFAULT '',
            duree_pret_jours INTEGER DEFAULT NULL,
            duree_pret_heures REAL DEFAULT NULL,
            type_duree TEXT DEFAULT 'defaut',
            date_retour_prevue TEXT DEFAULT NULL,
            classe_snapshot TEXT DEFAULT '',
            annee_scolaire TEXT DEFAULT '',
            materiel_id INTEGER DEFAULT NULL,
            date_modification DATETIME DEFAULT NULL,
            liste_rouge_override INTEGER DEFAULT 0,
            liste_rouge_raison TEXT DEFAULT '',
            FOREIGN KEY (personne_id) REFERENCES personnes(id),
            FOREIGN KEY (materiel_id) REFERENCES inventaire(id)
        );

        CREATE TABLE IF NOT EXISTS categories_materiel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS parametres (
            cle TEXT PRIMARY KEY,
            valeur TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS inventaire (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type_materiel TEXT NOT NULL,
            marque TEXT DEFAULT '',
            modele TEXT DEFAULT '',
            numero_serie TEXT DEFAULT '',
            numero_inventaire TEXT NOT NULL UNIQUE,
            systeme_exploitation TEXT DEFAULT '',
            etat TEXT DEFAULT 'disponible',
            notes TEXT DEFAULT '',
            actif INTEGER DEFAULT 1,
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS categories_personnes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cle TEXT NOT NULL UNIQUE,
            libelle TEXT NOT NULL,
            icone TEXT DEFAULT 'bi-person',
            couleur_bg TEXT DEFAULT '#f1f3f4',
            couleur_text TEXT DEFAULT '#5f6368',
            ordre INTEGER DEFAULT 0,
            actif INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS pret_materiels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pret_id INTEGER NOT NULL,
            materiel_id INTEGER DEFAULT NULL,
            description TEXT NOT NULL,
            retour_confirme INTEGER DEFAULT 0,
            date_retour TEXT DEFAULT NULL,
            FOREIGN KEY (pret_id) REFERENCES prets(id) ON DELETE CASCADE,
            FOREIGN KEY (materiel_id) REFERENCES inventaire(id)
        );

        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            personne_id INTEGER NOT NULL,
            materiel_id INTEGER DEFAULT NULL,
            date_reservation TEXT NOT NULL,
            statut TEXT NOT NULL DEFAULT 'confirmee',
            pret_id INTEGER DEFAULT NULL,
            notes TEXT DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            demande_categories_json TEXT DEFAULT NULL,
            FOREIGN KEY (personne_id) REFERENCES personnes(id),
            FOREIGN KEY (materiel_id) REFERENCES inventaire(id),
            FOREIGN KEY (pret_id) REFERENCES prets(id)
        );

        CREATE TABLE IF NOT EXISTS lieux (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE,
            actif INTEGER DEFAULT 1,
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS champs_personnalises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entite TEXT NOT NULL CHECK(entite IN ('personne', 'materiel')),
            nom_champ TEXT NOT NULL,
            label TEXT NOT NULL,
            type_champ TEXT NOT NULL DEFAULT 'texte' CHECK(type_champ IN ('texte', 'nombre', 'date', 'choix', 'case_a_cocher', 'texte_long')),
            options TEXT DEFAULT '',
            obligatoire INTEGER DEFAULT 0,
            ordre INTEGER DEFAULT 0,
            actif INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS valeurs_champs_personnalises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            champ_id INTEGER NOT NULL,
            entite_id INTEGER NOT NULL,
            valeur TEXT DEFAULT '',
            FOREIGN KEY (champ_id) REFERENCES champs_personnalises(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS rappels_email_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pret_id INTEGER NOT NULL,
            personne_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            sent_at DATETIME NOT NULL,
            status TEXT NOT NULL DEFAULT 'sent',
            reminder_kind TEXT NOT NULL DEFAULT 'overdue',
            error_message TEXT DEFAULT '',
            depassement_heures REAL DEFAULT 0,
            FOREIGN KEY (pret_id) REFERENCES prets(id) ON DELETE CASCADE,
            FOREIGN KEY (personne_id) REFERENCES personnes(id) ON DELETE CASCADE
        );

        -- Rappels de réservation (J-1) : journal séparé des rappels de prêt.
        -- L'unicité de reservation_id garantit un seul email par réservation.
        CREATE TABLE IF NOT EXISTS reservations_rappels_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reservation_id INTEGER NOT NULL UNIQUE,
            personne_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            sent_at DATETIME NOT NULL,
            status TEXT NOT NULL DEFAULT 'sent',
            error_message TEXT DEFAULT '',
            FOREIGN KEY (reservation_id) REFERENCES reservations(id) ON DELETE CASCADE,
            FOREIGN KEY (personne_id) REFERENCES personnes(id) ON DELETE CASCADE
        );

        -- Jetons de récupération du mot de passe admin. Seule l'empreinte
        -- SHA-256 est conservée : un lien volé dans la base reste inutilisable.
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT NOT NULL UNIQUE,
            username TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT DEFAULT NULL,
            request_ip_hash TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_expires
            ON password_reset_tokens(expires_at);

    ''')
    # Archive des lignes retirees de rappels_email_log (purge reversible).
    cursor.execute(SQL_CREATION_TABLE_ARCHIVE_RAPPELS)

    # ── Migration : rendre reservations.materiel_id nullable ──
    # La colonne était NOT NULL avant l'ajout de items_json (multi-items sans lien inventaire).
    col_info = cursor.execute("PRAGMA table_info(reservations)").fetchall()
    mat_col = next((c for c in col_info if c[1] == 'materiel_id'), None)
    if mat_col and mat_col[3] == 1:  # notnull=1 → besoin de migration
        cursor.executescript('''
            PRAGMA foreign_keys = OFF;
            CREATE TABLE IF NOT EXISTS reservations_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                personne_id INTEGER NOT NULL,
                materiel_id INTEGER DEFAULT NULL,
                date_reservation TEXT NOT NULL,
                statut TEXT NOT NULL DEFAULT 'confirmee',
                pret_id INTEGER DEFAULT NULL,
                notes TEXT DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                date_fin_reservation TEXT DEFAULT NULL,
                items_json TEXT DEFAULT NULL,
                demande_categories_json TEXT DEFAULT NULL,
                FOREIGN KEY (personne_id) REFERENCES personnes(id),
                FOREIGN KEY (materiel_id) REFERENCES inventaire(id),
                FOREIGN KEY (pret_id) REFERENCES prets(id)
            );
            INSERT OR IGNORE INTO reservations_new
                SELECT id, personne_id, materiel_id, date_reservation, statut,
                       pret_id, notes, created_at, updated_at,
                       date_fin_reservation, items_json, NULL
                FROM reservations;
            DROP TABLE reservations;
            ALTER TABLE reservations_new RENAME TO reservations;
            PRAGMA foreign_keys = ON;
        ''')

    # ── Migrations colonnes prets ──
    for col, default in [
        ('duree_pret_jours', 'INTEGER DEFAULT NULL'),
        ('duree_pret_heures', 'REAL DEFAULT NULL'),
        ('type_duree', "TEXT DEFAULT 'defaut'"),
        ('date_retour_prevue', 'TEXT DEFAULT NULL'),
        ('classe_snapshot', "TEXT DEFAULT ''"),
        ('annee_scolaire', "TEXT DEFAULT ''"),
        ('materiel_id', 'INTEGER DEFAULT NULL'),
        ('lieu_id', 'INTEGER DEFAULT NULL'),
        ('liste_rouge_override', 'INTEGER DEFAULT 0'),
        ('liste_rouge_raison', "TEXT DEFAULT ''"),
        # Trace de la dernière modification : clé stable + nom figé + poste.
        # Les prêts antérieurs gardent des chaînes vides, jamais réécrites.
        ('modifie_par_cle', "TEXT DEFAULT ''"),
        ('modifie_par_nom', "TEXT DEFAULT ''"),
        ('modifie_sur_poste_id', "TEXT DEFAULT ''"),
        ('modifie_sur_poste_nom', "TEXT DEFAULT ''"),
    ]:
        try:
            cursor.execute(f'ALTER TABLE prets ADD COLUMN {col} {default}')
        except sqlite3.OperationalError:
            pass

    # ── Migration colonne image pour inventaire ──
    try:
        cursor.execute("ALTER TABLE inventaire ADD COLUMN image TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass

    # ── Migration colonnes etat constate pour inventaire ──
    for col, default in [
        ('etat_motif', "TEXT DEFAULT ''"),
        ('etat_modifie_at', "TEXT DEFAULT ''"),
    ]:
        try:
            cursor.execute(f'ALTER TABLE inventaire ADD COLUMN {col} {default}')
        except sqlite3.OperationalError:
            pass

    # ── Migration des anciens libelles d'etat vers en_reparation / hors_service ──
    cursor.execute("UPDATE inventaire SET etat = 'en_reparation' WHERE etat = 'en_panne'")
    cursor.execute("UPDATE inventaire SET etat = 'hors_service' WHERE etat = 'reforme'")

    # ── Migration colonne email pour personnes ──
    try:
        cursor.execute("ALTER TABLE personnes ADD COLUMN email TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass

    # ── Rapprochement annuaire Pronote (migration additive, idempotente) ──
    # `pronote_id` sert de clé stable quand elle existe ; les formes
    # normalisées servent au rapprochement nom + prénom, jamais la classe.
    for col, default in [
        ('pronote_id', "TEXT DEFAULT ''"),
        ('nom_normalise', "TEXT DEFAULT ''"),
        ('prenom_normalise', "TEXT DEFAULT ''"),
        ('date_naissance', "TEXT DEFAULT ''"),
        ('annuaire_id', "TEXT DEFAULT ''"),
        ('annuaire_nom', "TEXT DEFAULT ''"),
    ]:
        try:
            cursor.execute(f'ALTER TABLE personnes ADD COLUMN {col} {default}')
        except sqlite3.OperationalError:
            pass

    # ── Lien Annuaire et nom figé pour les emprunteurs (migration additive) ──
    for table in ('prets', 'reservations'):
        for col, default in [
            ('emprunteur_fiche_id', "TEXT DEFAULT ''"),
            ('emprunteur_nom', "TEXT DEFAULT ''"),
        ]:
            try:
                cursor.execute(
                    f'ALTER TABLE {table} ADD COLUMN {col} {default}'
                )
            except sqlite3.OperationalError:
                pass
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_personnes_annuaire_id "
        "ON personnes(annuaire_id)"
    )

    # Un identifiant Pronote n'est porté que par une seule personne.
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_personnes_pronote_id "
        "ON personnes(pronote_id) WHERE pronote_id IS NOT NULL AND pronote_id != ''"
    )

    # Journal lisible dans l'interface : une ligne par synchro appliquée.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS annuaire_sync_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            source TEXT NOT NULL DEFAULT 'pronote',
            ajouts INTEGER DEFAULT 0,
            classes INTEGER DEFAULT 0,
            liens INTEGER DEFAULT 0,
            reactivations INTEGER DEFAULT 0,
            desactivations INTEGER DEFAULT 0,
            bloques INTEGER DEFAULT 0,
            detail_json TEXT DEFAULT '[]'
        )
    ''')

    # Aperçu d'import CSV/ Pronote : les lignes lues restent en base le temps
    # de la validation, puis disparaissent. Une trace lisible est conservée.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS personnes_import_drafts (
            token TEXT PRIMARY KEY,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            source TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}'
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS personnes_import_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            source TEXT NOT NULL DEFAULT '',
            ajouts INTEGER DEFAULT 0,
            modifications INTEGER DEFAULT 0,
            desactivations INTEGER DEFAULT 0,
            bloques INTEGER DEFAULT 0,
            detail_json TEXT DEFAULT '[]'
        )
    ''')

    # Remplissage des formes normalisées pour les bases existantes. Le
    # rapprochement les recalcule de toute façon ; ces colonnes gardent une
    # trace lisible et servent aux exports futurs.
    from annuaire_sync import normalize_identity

    a_normaliser = cursor.execute(
        "SELECT id, nom, prenom FROM personnes "
        "WHERE COALESCE(nom_normalise, '') = '' OR COALESCE(prenom_normalise, '') = ''"
    ).fetchall()
    for personne in a_normaliser:
        cursor.execute(
            "UPDATE personnes SET nom_normalise = ?, prenom_normalise = ? WHERE id = ?",
            (
                normalize_identity(personne[1]),
                normalize_identity(personne[2]),
                personne[0],
            ),
        )

    # ── Migration colonne reminder_kind pour historique rappels ──
    try:
        cursor.execute("ALTER TABLE rappels_email_log ADD COLUMN reminder_kind TEXT DEFAULT 'overdue'")
    except sqlite3.OperationalError:
        pass

    # ── Journal des rappels de réservation (bases existantes) ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reservations_rappels_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reservation_id INTEGER NOT NULL UNIQUE,
            personne_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            sent_at DATETIME NOT NULL,
            status TEXT NOT NULL DEFAULT 'sent',
            error_message TEXT DEFAULT '',
            FOREIGN KEY (reservation_id) REFERENCES reservations(id) ON DELETE CASCADE,
            FOREIGN KEY (personne_id) REFERENCES personnes(id) ON DELETE CASCADE
        )
    ''')

    # ── Habitués du poste de comptoir (barre « Je suis… ») ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS poste_personnes_recentes (
            poste_id TEXT NOT NULL,
            fiche_id TEXT NOT NULL,
            nom TEXT DEFAULT '',
            nb_choix INTEGER NOT NULL DEFAULT 1,
            derniere_fois TEXT DEFAULT '',
            PRIMARY KEY (poste_id, fiche_id)
        )
    ''')
    cursor.execute(
        'CREATE INDEX IF NOT EXISTS idx_poste_recentes_date '
        'ON poste_personnes_recentes(poste_id, derniere_fois DESC)'
    )

    # ── Jetons de soumission idempotente (prets, retours) ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS soumissions_idempotence (
            cle TEXT PRIMARY KEY,
            action TEXT NOT NULL,
            cible_id INTEGER DEFAULT NULL,
            cree_le TEXT NOT NULL
        )
    ''')
    cursor.execute(
        'CREATE INDEX IF NOT EXISTS idx_soumissions_idempotence_date '
        'ON soumissions_idempotence(cree_le)'
    )

    # ── Migration table reservations (colonnes complémentaires) ──
    for col, default in [
        ('pret_id', 'INTEGER DEFAULT NULL'),
        ('notes', "TEXT DEFAULT ''"),
        ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
        ('updated_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
        ('date_fin_reservation', 'TEXT DEFAULT NULL'),
        ('items_json', 'TEXT DEFAULT NULL'),
        ('demande_categories_json', 'TEXT DEFAULT NULL'),
    ]:
        try:
            cursor.execute(f'ALTER TABLE reservations ADD COLUMN {col} {default}')
        except sqlite3.OperationalError:
            pass

    # ── Migration retour partiel objet par objet (pret_materiels) ──
    for col, default in [
        ('retour_confirme', 'INTEGER DEFAULT 0'),
        ('date_retour', 'TEXT DEFAULT NULL'),
    ]:
        try:
            cursor.execute(f'ALTER TABLE pret_materiels ADD COLUMN {col} {default}')
        except sqlite3.OperationalError:
            pass

    # ── Index sur les clés étrangères pour accélérer les requêtes ──
    cursor.executescript('''
        CREATE INDEX IF NOT EXISTS idx_prets_personne_id ON prets(personne_id);
        CREATE INDEX IF NOT EXISTS idx_prets_materiel_id ON prets(materiel_id);
        CREATE INDEX IF NOT EXISTS idx_prets_lieu_id ON prets(lieu_id);
        CREATE INDEX IF NOT EXISTS idx_prets_retour_confirme ON prets(retour_confirme);
        CREATE INDEX IF NOT EXISTS idx_liste_rouge_personne ON liste_rouge(personne_id);
        CREATE INDEX IF NOT EXISTS idx_annuaire_sync_log_date ON annuaire_sync_log(applied_at DESC);
        CREATE INDEX IF NOT EXISTS idx_personnes_import_log_date ON personnes_import_log(applied_at DESC);
        CREATE INDEX IF NOT EXISTS idx_personnes_import_drafts_date ON personnes_import_drafts(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_pret_materiels_pret_id ON pret_materiels(pret_id);
        CREATE INDEX IF NOT EXISTS idx_pret_materiels_materiel_id ON pret_materiels(materiel_id);
        CREATE INDEX IF NOT EXISTS idx_reservations_materiel_date ON reservations(materiel_id, date_reservation);
        CREATE INDEX IF NOT EXISTS idx_reservations_statut ON reservations(statut);
        CREATE INDEX IF NOT EXISTS idx_reservations_pret_id ON reservations(pret_id);
        CREATE INDEX IF NOT EXISTS idx_valeurs_champs_champ_id ON valeurs_champs_personnalises(champ_id);
        CREATE INDEX IF NOT EXISTS idx_valeurs_champs_entite_id ON valeurs_champs_personnalises(entite_id);
        CREATE INDEX IF NOT EXISTS idx_rappels_email_pret_sent_at ON rappels_email_log(pret_id, sent_at DESC);
        CREATE INDEX IF NOT EXISTS idx_rappels_email_status ON rappels_email_log(status);
    ''')

    # ── Trace d'auteur de la liste rouge : identifiant stable (contrat IDENTITY §3).
    # Les signalements antérieurs gardent leur nom et un identifiant vide.
    try:
        cursor.execute(
            "ALTER TABLE liste_rouge ADD COLUMN ajoute_par_identifiant "
            "TEXT NOT NULL DEFAULT ''"
        )
    except sqlite3.OperationalError:
        pass

    # ── Liste rouge rattachée à l'Annuaire (PT-2) ──
    # La fiche Annuaire devient la clé de référence ; personne_id reste
    # renseigné pour les signalements locaux historiques et les miroirs.
    colonnes_lr = {
        row[1]: row
        for row in cursor.execute("PRAGMA table_info(liste_rouge)").fetchall()
    }
    if "annuaire_id" not in colonnes_lr:
        cursor.execute(
            "ALTER TABLE liste_rouge ADD COLUMN annuaire_id "
            "TEXT NOT NULL DEFAULT ''"
        )
    cursor.execute(
        "UPDATE liste_rouge SET annuaire_id = COALESCE("
        "(SELECT annuaire_id FROM personnes "
        " WHERE personnes.id = liste_rouge.personne_id), '')"
        "WHERE IFNULL(annuaire_id, '') = '' AND personne_id IS NOT NULL"
    )
    colonnes_lr = {
        row[1]: row
        for row in cursor.execute("PRAGMA table_info(liste_rouge)").fetchall()
    }
    # Une base créée avant PT-2 impose NOT NULL sur personne_id : on reconstruit
    # la table pour accepter une fiche Annuaire sans miroir local. Les colonnes
    # et l'historique existants sont recopiés à l'identique.
    if colonnes_lr.get("personne_id") and colonnes_lr["personne_id"][3]:
        cursor.executescript('''
            CREATE TABLE liste_rouge_nouvelle (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                personne_id INTEGER UNIQUE DEFAULT NULL,
                annuaire_id TEXT NOT NULL DEFAULT '',
                raison TEXT NOT NULL,
                ajoute_le DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                ajoute_par TEXT NOT NULL DEFAULT 'admin',
                ajoute_par_identifiant TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (personne_id) REFERENCES personnes(id) ON DELETE CASCADE
            );
            INSERT INTO liste_rouge_nouvelle
                (id, personne_id, annuaire_id, raison, ajoute_le,
                 ajoute_par, ajoute_par_identifiant)
            SELECT id, personne_id, IFNULL(annuaire_id, ''), raison,
                   ajoute_le, ajoute_par, IFNULL(ajoute_par_identifiant, '')
            FROM liste_rouge;
            DROP TABLE liste_rouge;
            ALTER TABLE liste_rouge_nouvelle RENAME TO liste_rouge;
        ''')
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_liste_rouge_personne "
        "ON liste_rouge(personne_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_liste_rouge_annuaire "
        "ON liste_rouge(annuaire_id)"
    )

    # ── Migration colonne prefixe_inventaire pour catégories matériel ──
    try:
        cursor.execute("ALTER TABLE categories_materiel ADD COLUMN prefixe_inventaire TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass

    # Catégories de matériel par défaut : semées uniquement à la création de
    # la table. Une catégorie supprimée par l'utilisateur ne doit pas revenir
    # au prochain démarrage ; les bases antérieures reçoivent seulement le
    # préfixe manquant des catégories encore présentes.
    categories_defaut = [
        ('Informatique', 'PC'),
        ('Audio/Vidéo', 'AV'),
        ('Sport', 'SPT'),
        ('Livres', 'LIV'),
        ('Outils', 'OUT'),
        ('Fournitures', 'FRN'),
        ('Réseau', 'NET'),
        ('Autre', 'DIV'),
    ]
    if version_avant == 0 and table_vide('categories_materiel'):
        for nom, prefixe in categories_defaut:
            cursor.execute(
                'INSERT INTO categories_materiel (nom, prefixe_inventaire) VALUES (?, ?)',
                (nom, prefixe)
            )
    else:
        for nom, prefixe in categories_defaut:
            cursor.execute(
                "UPDATE categories_materiel SET prefixe_inventaire = ? WHERE nom = ? AND (prefixe_inventaire IS NULL OR prefixe_inventaire = '')",
                (prefixe, nom)
            )

    # Catégories de personnes par défaut
    categories_personnes_defaut = [
        ('eleve', 'Élève', 'bi-mortarboard', '#e8f0fe', '#1a73e8', 1),
        ('enseignant', 'Enseignant', 'bi-person-workspace', '#e6f4ea', '#0d904f', 2),
        ('agent', 'Agent', 'bi-person-badge', '#fef7e0', '#ea8600', 3),
        ('non_enseignant', 'Non enseignant', 'bi-person', '#f1f3f4', '#5f6368', 4),
    ]
    if version_avant == 0 and table_vide('categories_personnes'):
        for cle, libelle, icone, bg, txt, ordre in categories_personnes_defaut:
            cursor.execute(
                '''INSERT INTO categories_personnes (cle, libelle, icone, couleur_bg, couleur_text, ordre)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                (cle, libelle, icone, bg, txt, ordre)
            )

    # Lieux par défaut
    lieux_defaut = [
        'Salle informatique', 'CDI', 'Salle de réunion',
        'Bureau administratif', 'Atelier', 'Gymnase',
    ]
    if version_avant == 0 and table_vide('lieux'):
        for nom_lieu in lieux_defaut:
            cursor.execute('INSERT INTO lieux (nom) VALUES (?)', (nom_lieu,))

    # Paramètres par défaut
    parametres_defaut = {
        'duree_alerte_defaut': '7',
        'duree_alerte_unite': 'jours',
        # ── Impression d'étiquettes ──
        'impression_zebra_active': '0',
        'impression_zebra_methode': 'serial',
        'impression_port': 'COM3',
        'impression_baud': '38400',
        'impression_tearoff': '018',
        'impression_zebra_url': 'http://localhost:9100',
        'impression_zpl_template': '^XA^CI27^FO20,15^BY2^BCN,{barcode_height},N,N,N^FD{numero_inventaire}^FS^FO20,{y_num}^A0N,{text_height},{text_width}^FD{numero_inventaire}^FS^FO20,{y_sub}^A0N,{sub_height},{sub_width}^FD{type} {marque} {modele}^FS^FO20,{y_free}^A0N,{free_height},{free_width}^FD{texte_libre}^FS^XZ',
        'impression_etiquette_largeur': '51',
        'impression_etiquette_hauteur': '25',
        'impression_colonnes': '4',
        'impression_lignes': '11',
        'impression_police': 'Arial',
        'impression_taille_barcode': '60',
        'impression_taille_texte': '8',
        'impression_taille_sous_texte': '6',
        'impression_texte_libre': '',
        # ── Scanner de codes-barres ──
        'mode_scanner': 'les_deux',
        'scanner_prefixe': '',
        'scanner_suffixe': '',
        'scanner_douchette_auto_validate': '1',
        # ── Heure de fin de journée ──
        'heure_fin_journee': '17:45',
        # ── Thème personnalisable ──
        'theme_couleur_primaire': '#1a73e8',
        'theme_couleur_navbar': '#1a56db',
        'theme_logo': '',
        'theme_nom_application': 'PretGo',
        # ── Rappels email de matériel non rendu ──
        'rappel_email_active': '0',
        'rappel_email_smtp_host': '',
        'rappel_email_smtp_port': '587',
        'rappel_email_smtp_user': '',
        'rappel_email_smtp_password': '',
        'rappel_email_use_tls': '1',
        'rappel_email_use_ssl': '0',
        'rappel_email_from': '',
        'rappel_email_reply_to': '',
        'rappel_email_subject': '[PretGo] Rappel de retour de matériel',
        'rappel_email_cooldown_heures': '24',
        'rappel_email_html_active': '1',
        'rappel_email_signature_image': '',
        'rappel_email_reference_active': '0',
        'rappel_email_reference_email': '',
        'rappel_email_template': (
            "Bonjour {nom} {prenom},\n\n"
            "Ceci est un rappel de restitution de matériel PretGo.\n\n"
            "Objet(s): {objets}\n"
            "Date d'emprunt: {date_emprunt}\n"
            "Dépassement: {depassement}\n"
            "Tentative: {tentative_numero}/{tentative_total}\n\n"
            "Merci de procéder au retour du matériel dès que possible.\n\n"
            "Message automatique PretGo."
        ),
        'rappel_email_template_retour_24h': (
            "Bonjour {nom} {prenom},\n\n"
            "Votre prêt PretGo arrive bientôt à échéance.\n\n"
            "Objet(s): {objets}\n"
            "Date d'emprunt: {date_emprunt}\n"
            "Retour prévu: {depassement}\n"
            "Tentative: {tentative_numero}/{tentative_total}\n\n"
            "Merci d'anticiper le retour dans les délais prévus.\n\n"
            "Message automatique PretGo."
        ),
        # ── Scheduler automatique des rappels ──
        'rappel_email_scheduler_enabled': '0',
        'rappel_email_scheduler_heure': '09',
        'rappel_email_scheduler_minute': '00',
        'rappel_email_scheduler_jours': 'mon,tue,wed,thu,fri',
        'rappel_email_scheduler_mode': 'overdue_and_24h',
        # ── Limite de tentatives ──
        'rappel_email_max_tentatives': '3',
        # ── Mode de rappels: retard seul | retard + <24h | <24h seul ──
        'rappel_email_mode': 'overdue_and_24h',
        # ── Inclure aussi les retours prévus dans les 24h ──
        'rappel_email_inclure_retour_24h': '1',
        # ── Rappel de réservation la veille du retrait ──
        'reservation_rappel_active': '0',
        'reservation_rappel_subject': '[PretGo] Rappel de votre réservation',
        'reservation_rappel_template': (
            "Bonjour {nom} {prenom},\n\n"
            "Nous vous rappelons votre réservation PretGo prévue demain.\n\n"
            "Objet(s) réservé(s): {objets}\n"
            "Retrait prévu: {date_reservation}\n\n"
            "Merci de venir retirer le matériel pendant les horaires d'ouverture.\n\n"
            "Message automatique PretGo."
        ),
        # ── Politique réservations (mode hybride) ──
        'reservation_buffer_hours': '24',
        'reservation_lock_window_hours': '48',
    }
    for cle, valeur in parametres_defaut.items():
        try:
            cursor.execute('INSERT INTO parametres (cle, valeur) VALUES (?, ?)', (cle, valeur))
        except sqlite3.IntegrityError:
            pass

    # ── Reprise douce : alléger l'historique des rappels ──
    # Les anciennes bases peuvent contenir plusieurs lignes `blocked` pour un
    # même épisode de plafond atteint ; on ne garde que la première. Les
    # lignes retirees sont archivees dans rappels_email_log_archive.
    lignes_purgees = purger_lignes_blocked_inutiles(conn)
    if lignes_purgees:
        print(
            f"[PretGo] Historique des rappels : {lignes_purgees} ligne(s) "
            "de blocage redondante(s) archivee(s) puis supprimee(s) "
            f"(table {TABLE_ARCHIVE_RAPPELS})"
        )

    stamp_schema_version(
        conn,
        app_name='pretgo',
        version=PRETGO_SCHEMA_VERSION,
        label='init_db idempotent migrations',
    )
    assert_min_schema_version(conn, PRETGO_SCHEMA_VERSION, app_name='pretgo')

    conn.commit()
    conn.close()


def reset_db():
    """Réinitialiser complètement la base de données (supprime tout).
    Note : le dossier data/documents/ est préservé (fiches de prêt)."""
    # Préserver le dossier documents
    if os.path.exists(DATABASE_PATH):
        os.remove(DATABASE_PATH)
    init_db()


# Dossier pour les fiches de prêt générées (préservé lors du reset)
DOCUMENTS_DIR = os.path.join(DATA_DIR, 'documents')
os.makedirs(DOCUMENTS_DIR, exist_ok=True)

# Dossier pour les sauvegardes
BACKUP_DIR = os.path.join(DATA_DIR, 'sauvegardes')
os.makedirs(BACKUP_DIR, exist_ok=True)


def get_setting(cle, default=None, conn=None):
    """Récupérer un paramètre de la base.
    Si une connexion est passée, elle est réutilisée (pas de close)."""
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    row = conn.execute('SELECT valeur FROM parametres WHERE cle = ?', (cle,)).fetchone()
    if own_conn:
        conn.close()
    return row['valeur'] if row else default


def get_settings_map(conn=None):
    """Tous les parametres en une requete (lecture seule, valeurs fraiches).

    Les templates ont besoin d'une dizaine de parametres par page : une seule
    lecture de la table evite autant de requetes unitaires.
    """
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    rows = conn.execute('SELECT cle, valeur FROM parametres').fetchall()
    if own_conn:
        conn.close()
    return {row['cle']: row['valeur'] for row in rows}


def set_setting(cle, valeur, conn=None):
    """Modifier ou créer un paramètre.
    Si une connexion est passée, elle est réutilisée (pas de commit/close)."""
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    conn.execute('INSERT OR REPLACE INTO parametres (cle, valeur) VALUES (?, ?)', (cle, str(valeur)))
    if own_conn:
        conn.commit()
        conn.close()
