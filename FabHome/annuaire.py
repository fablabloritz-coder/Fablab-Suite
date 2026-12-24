"""Annuaire FabHome — répertoire de référence des humains de la FabLab Suite.

Ce module porte les tables ``annuaire_*`` (créées par ``models.init_db``) et
toutes les règles métier de l'Annuaire. Les autres applications liront plus
tard ces données via :func:`get_humains_for_apps` (ou l'API JSON interne
``GET /api/annuaire/humains`` réservée à l'administration de FabHome) :

- chaque humain est identifié par un ``id`` stable ``h-0001``, ``h-0002``...,
  jamais réutilisé ni modifié ;
- le ``type`` est une variable stockée dans ``annuaire_types`` avec un code
  stable et un libellé modifiable : renommer un type ne casse jamais les
  données, et l'historique des classes garde le libellé de l'époque ;
- ``acces`` (``aucun``, ``admin``, ``partage``, ``sso``) et ``statut``
  (``actif``, ``archive``) sont les seules listes fermées ; ``acces`` est
  pour l'instant purement déclaratif et ne donne aucun droit dans les apps ;
- une fiche n'est jamais supprimée : un départ passe en ``archive`` ;
- l'année scolaire est une seule valeur active dans ``annuaire_annees`` ;
- les classes de chaque année sont conservées dans
  ``annuaire_historique_classes``.

Règle de transaction : l'analyse d'import (essai à blanc) ne fait que des
lectures ; seule :func:`apply_import` écrit, et uniquement si aucun blocage
n'a été trouvé.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import unicodedata
from datetime import date, timedelta

import models
import annuaire_catalogue

ACCES_VALUES = ('aucun', 'admin', 'partage', 'sso')
STATUT_VALUES = ('actif', 'archive')
CSV_COLUMNS = (
    'id', 'nom', 'prenom', 'courriel', 'type', 'classe',
    'acces', 'statut', 'telephone', 'note',
)
# Colonnes facultatives acceptées en plus du gabarit à 10 colonnes.
OPTIONAL_CSV_COLUMNS = ('pronote_id', 'date_naissance')
ALL_CSV_COLUMNS = CSV_COLUMNS + OPTIONAL_CSV_COLUMNS
# Libellés lisibles pour le rapport d'import et les écrans.
FIELD_LABELS = {
    'nom': 'Nom',
    'prenom': 'Prénom',
    'courriel': 'Courriel',
    'type': 'Type',
    'classe': 'Classe',
    'acces': 'Accès',
    'statut': 'Statut',
    'telephone': 'Téléphone',
    'note': 'Note',
    'pronote_id': 'Identifiant Pronote',
    'date_naissance': 'Date de naissance',
}
ACCES_LABELS = {
    'aucun': 'Aucun',
    'admin': 'Administrateur',
    'partage': 'Compte partagé',
    'sso': 'SSO',
}
STATUT_LABELS = {'actif': 'Actif', 'archive': 'Archivé'}
DEFAULT_TYPE_CODE = 'eleve'
DEFAULT_TYPES = (
    ('eleve', 'Élève'),
    ('enseignant', 'Enseignant'),
    ('personnel', 'Personnel'),
    ('externe', 'Externe'),
    ('responsable', 'Responsable'),
    ('preparateur', 'Préparateur'),
)
# Anciens noms du CSV d'origine : reconnus seulement si aucun type ne porte
# déjà ce code ou ce libellé. Les fichiers déjà importés gardent leur type.
LEGACY_TYPE_ALIASES = {
    'parent': 'responsable',
    'fabmanager': 'preparateur',
}
DEFAULT_YEAR_START = (9, 1)
YEAR_START_KEYS = ('annee_debut_mois', 'annee_debut_jour')
REMINDER_KEY = 'rappel_vu_annee'
REMINDER_ENABLED_KEY = 'rappel_actif'
IMPORT_IGNORE_CHARS_KEY = 'import_ignore_chars'
IMPORT_IGNORE_ACTIVE_KEY = 'import_ignore_actif'
DEFAULT_IMPORT_IGNORE_CHARS = '_#*'
_MOIS_FR = (
    'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
    'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre',
)
_ID_RE = re.compile(r'^h-(\d{4,})$')
_YEAR_RE = re.compile(r'^(\d{4})-(\d{4})$')
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


# ── Utilitaires ───────────────────────────────────────────────

def _fold(value):
    """Minuscules, sans accents, espaces normalisés (comparaisons)."""
    text = unicodedata.normalize('NFKD', str(value or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return ' '.join(text.casefold().split())


def _clean(value):
    return str(value or '').strip()


def _valid_iso_date(value):
    """Vrai pour une date calendaire ISO ``AAAA-MM-JJ``."""
    text = _clean(value)
    if not _ISO_DATE_RE.match(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _slug(value):
    base = _fold(value)
    base = re.sub(r'[^a-z0-9]+', '_', base).strip('_')
    return base or 'type'


def _today():
    """Date du jour (remplacée dans les tests pour simuler la rentrée)."""
    return date.today()


def _start_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        # 29 février d'une année non bissextile : repli au 28 février.
        if month == 2:
            return date(year, 2, 28)
        return date(year, month, 1)


def _read_year_start(conn):
    rows = {row['key']: row['value'] for row in conn.execute(
        'SELECT key, value FROM annuaire_meta WHERE key IN (?, ?)',
        YEAR_START_KEYS).fetchall()}
    try:
        month = int(rows.get('annee_debut_mois', ''))
        day = int(rows.get('annee_debut_jour', ''))
        date(2000, month, day)
        return month, day
    except (TypeError, ValueError):
        return DEFAULT_YEAR_START


def _write_meta(conn, key, value):
    conn.execute(
        'INSERT INTO annuaire_meta (key, value) VALUES (?, ?) '
        'ON CONFLICT(key) DO UPDATE SET value=excluded.value',
        (key, value))


def _year_label_for(today, month, day):
    start_this_year = _start_date(today.year, month, day)
    start_year = today.year if today >= start_this_year else today.year - 1
    return f'{start_year}-{start_year + 1}'


def _year_bounds(annee, month, day):
    match = _YEAR_RE.match(str(annee or '').strip())
    if not match:
        return None, None
    start_year = int(match.group(1))
    start = _start_date(start_year, month, day)
    next_start = _start_date(start_year + 1, month, day)
    return start, next_start - timedelta(days=1)


def _format_date_fr(value):
    if not value:
        return ''
    day = '1er' if value.day == 1 else str(value.day)
    return f'{day} {_MOIS_FR[value.month - 1]} {value.year}'


def current_school_year(conn, today=None):
    """Année scolaire active, calculée depuis la date de début réglée.

    Le changement est automatique à la date configurée. Au passage, la photo
    de l'année qui se termine est inscrite dans l'historique des classes.
    Aucune fiche n'est archivée ici : l'archivage reste un choix de l'admin.
    """
    today = today or _today()
    month, day = _read_year_start(conn)
    expected = _year_label_for(today, month, day)
    row = conn.execute(
        'SELECT annee FROM annuaire_annees WHERE active=1 '
        'ORDER BY annee DESC LIMIT 1').fetchone()
    old_year = row['annee'] if row else ''
    if old_year == expected:
        return expected
    if old_year and _YEAR_RE.match(old_year):
        for human in conn.execute(
                'SELECT id FROM annuaire_humains').fetchall():
            # Gel : on n'écrase jamais une ligne déjà enregistrée pour une
            # année qui se termine (correction de date réversible).
            _record_history(conn, human['id'], annee=old_year, freeze=True)
    conn.execute('UPDATE annuaire_annees SET active=0 WHERE active=1')
    conn.execute(
        'INSERT INTO annuaire_annees (annee, active) VALUES (?, 1) '
        'ON CONFLICT(annee) DO UPDATE SET active=1', (expected,))
    conn.commit()
    return expected


def next_school_year(annee):
    match = _YEAR_RE.match(str(annee or '').strip())
    if not match:
        return ''
    start, end = int(match.group(1)), int(match.group(2))
    if end != start + 1:
        return ''
    return f'{start + 1}-{end + 1}'


# ── Types ─────────────────────────────────────────────────────

def list_types(conn=None):
    own = conn is None
    if own:
        conn = models.get_db()
    try:
        rows = [dict(r) for r in conn.execute(
            'SELECT t.code, t.libelle, t.ordre, '
            '(SELECT COUNT(*) FROM annuaire_humains h '
            ' WHERE h.type_code=t.code) AS nb_humains '
            'FROM annuaire_types t ORDER BY t.ordre, t.libelle'
        ).fetchall()]
        return rows
    finally:
        if own:
            conn.close()


def get_type(code, conn=None):
    own = conn is None
    if own:
        conn = models.get_db()
    try:
        row = conn.execute(
            'SELECT code, libelle, ordre FROM annuaire_types WHERE code=?',
            (code,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def resolve_type(conn, value):
    """Retrouve un type par son code stable ou son libellé (sans accents)."""
    target = _fold(value)
    if not target:
        return None
    rows = conn.execute(
        'SELECT code, libelle FROM annuaire_types ORDER BY ordre, code'
    ).fetchall()
    for row in rows:
        if _fold(row['code']) == target:
            return {'code': row['code'], 'libelle': row['libelle']}
    for row in rows:
        if _fold(row['libelle']) == target:
            return {'code': row['code'], 'libelle': row['libelle']}
    alias = LEGACY_TYPE_ALIASES.get(target)
    if alias:
        for row in rows:
            if (_fold(row['code']) == alias
                    or _fold(row['libelle']) == alias):
                return {'code': row['code'], 'libelle': row['libelle']}
    return None


def add_type(libelle):
    """Ajoute un type. Le code stable est déduit du libellé."""
    libelle = _clean(libelle)
    if not libelle:
        return None, 'Le libellé du type est obligatoire.'
    conn = models.get_db()
    try:
        for row in conn.execute(
                'SELECT code, libelle FROM annuaire_types').fetchall():
            if _fold(row['libelle']) == _fold(libelle):
                return None, f'Le type « {libelle} » existe déjà.'
        base = _slug(libelle)
        code = base
        n = 2
        while conn.execute(
                'SELECT 1 FROM annuaire_types WHERE code=?', (code,)
        ).fetchone():
            code = f'{base}_{n}'
            n += 1
        ordre = conn.execute(
            'SELECT COALESCE(MAX(ordre), -1) + 1 FROM annuaire_types'
        ).fetchone()[0]
        conn.execute(
            'INSERT INTO annuaire_types (code, libelle, ordre) VALUES (?, ?, ?)',
            (code, libelle, ordre))
        conn.commit()
        return code, ''
    finally:
        conn.close()


def rename_type(code, libelle):
    """Renomme le libellé d'un type sans changer son code stable."""
    libelle = _clean(libelle)
    if not libelle:
        return 'Le libellé du type est obligatoire.'
    conn = models.get_db()
    try:
        if not conn.execute(
                'SELECT 1 FROM annuaire_types WHERE code=?', (code,)
        ).fetchone():
            return 'Type introuvable.'
        for row in conn.execute(
                'SELECT code, libelle FROM annuaire_types WHERE code<>?',
                (code,)).fetchall():
            if _fold(row['libelle']) == _fold(libelle):
                return f'Le type « {libelle} » existe déjà.'
        conn.execute(
            'UPDATE annuaire_types SET libelle=? WHERE code=?',
            (libelle, code))
        conn.commit()
        return ''
    finally:
        conn.close()


# ── Profils et autorisations ──────────────────────────────────

FULL_ACCESS_PROFILE = annuaire_catalogue.FULL_ACCESS_PROFILE_CODE
ACTION_SECTIONS = annuaire_catalogue.ACTION_SECTIONS


def catalogue_actions():
    """Catalogue stable des actions : section, identifiant, libellé, aide."""
    labels = dict(annuaire_catalogue.ACTION_SECTIONS)
    return [
        {'section': section, 'section_label': labels.get(section, section),
         'id': action, 'libelle': libelle, 'hint': hint}
        for section, action, libelle, hint in annuaire_catalogue.ACTION_CATALOG
    ]


def _profil_droits(conn, code):
    """Droits d'un profil, triés selon le catalogue puis les inconnues."""
    if code == FULL_ACCESS_PROFILE:
        return list(annuaire_catalogue.ACTION_IDS)
    stored = {row['action'] for row in conn.execute(
        'SELECT action FROM annuaire_profils_droits WHERE profil_code=?',
        (code,)).fetchall()}
    ordered = [a for a in annuaire_catalogue.ACTION_IDS if a in stored]
    ordered.extend(sorted(a for a in stored if a not in annuaire_catalogue.ACTION_BY_ID))
    return ordered


def list_profils():
    """Liste des profils avec leur nombre de droits et de personnes."""
    conn = models.get_db()
    try:
        rows = [dict(r) for r in conn.execute(
            'SELECT p.code, p.nom, p.description, p.systeme, p.ordre, '
            "p.cree_le, p.modifie_le, "
            '(SELECT COUNT(*) FROM annuaire_profils_droits d '
            ' WHERE d.profil_code=p.code) AS nb_droits, '
            '(SELECT COUNT(*) FROM annuaire_humains h '
            ' WHERE h.profil_code=p.code) AS nb_personnes '
            'FROM annuaire_profils_autorisations p '
            'ORDER BY p.ordre, p.nom COLLATE NOCASE, p.code').fetchall()]
        for row in rows:
            if row['code'] == FULL_ACCESS_PROFILE:
                row['nb_droits'] = len(annuaire_catalogue.ACTION_IDS)
        return rows
    finally:
        conn.close()


def get_profil(code):
    """Profil et ses droits (ids d'actions), ou None s'il n'existe pas."""
    code = _clean(code)
    conn = models.get_db()
    try:
        row = conn.execute(
            'SELECT code, nom, description, systeme, ordre, cree_le, '
            'modifie_le FROM annuaire_profils_autorisations WHERE code=?',
            (code,)).fetchone()
        if not row:
            return None
        profil = dict(row)
        profil['droits'] = _profil_droits(conn, code)
        return profil
    finally:
        conn.close()


def get_profil_sections(code):
    """Sections du catalogue pour l'écran d'un profil (cases cochées).

    Les droits enregistrés qui ne sont plus au catalogue restent visibles
    dans une section « Autres actions » : une action future ou retirée ne
    casse jamais l'écran ni les droits déjà stockés.
    """
    profil = get_profil(code)
    if not profil:
        return []
    checked = set(profil['droits'])
    unknown = sorted(a for a in checked
                     if a not in annuaire_catalogue.ACTION_BY_ID)
    sections = []
    for section_id, section_label in annuaire_catalogue.ACTION_SECTIONS:
        actions = []
        for section, action, libelle, hint in annuaire_catalogue.ACTION_CATALOG:
            if section != section_id:
                continue
            actions.append({
                'id': action, 'libelle': libelle, 'hint': hint,
                'checked': action in checked, 'inconnue': False,
            })
        sections.append({'id': section_id, 'nom': section_label,
                         'actions': actions})
    if unknown:
        sections.append({
            'id': 'autres', 'nom': 'Autres actions (hors catalogue)',
            'actions': [{
                'id': action, 'libelle': action,
                'hint': 'Action inconnue du catalogue : conservée telle quelle.',
                'checked': True, 'inconnue': True,
            } for action in unknown],
        })
    return sections


def _clean_actions(actions):
    """Nettoie une liste d'identifiants d'actions (doublons retirés)."""
    seen, clean = set(), []
    for action in actions or ():
        value = _clean(action)
        if not value or len(value) > 120 or value in seen:
            continue
        seen.add(value)
        clean.append(value)
    return clean


def create_profil(nom, description='', droits=None):
    """Crée un profil. Renvoie (code, erreur)."""
    nom = _clean(nom)
    if not nom:
        return None, 'Le nom du profil est obligatoire.'
    conn = models.get_db()
    try:
        for row in conn.execute(
                'SELECT code, nom FROM annuaire_profils_autorisations').fetchall():
            if _fold(row['nom']) == _fold(nom):
                return None, f'Le profil « {nom} » existe déjà.'
        base = _slug(nom)
        code = base
        n = 2
        while conn.execute(
                'SELECT 1 FROM annuaire_profils_autorisations WHERE code=?',
                (code,)).fetchone():
            code = f'{base}_{n}'
            n += 1
        ordre = conn.execute(
            'SELECT COALESCE(MAX(ordre), -1) + 1 '
            'FROM annuaire_profils_autorisations'
        ).fetchone()[0]
        conn.execute(
            'INSERT INTO annuaire_profils_autorisations '
            '(code, nom, description, systeme, ordre) VALUES (?, ?, ?, 0, ?)',
            (code, nom, _clean(description), ordre))
        # Seules les actions connues du catalogue sont retenues à la création.
        for action in _clean_actions(droits):
            if action in annuaire_catalogue.ACTION_BY_ID:
                conn.execute(
                    'INSERT OR IGNORE INTO annuaire_profils_droits '
                    '(profil_code, action) VALUES (?, ?)', (code, action))
        conn.commit()
        return code, ''
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_profil(code, nom, description, droits):
    """Met à jour nom, description et droits. Renvoie un message d'erreur."""
    code = _clean(code)
    nom = _clean(nom)
    if not nom:
        return 'Le nom du profil est obligatoire.'
    conn = models.get_db()
    try:
        row = conn.execute(
            'SELECT code, systeme FROM annuaire_profils_autorisations '
            'WHERE code=?', (code,)).fetchone()
        if not row:
            return 'Profil introuvable.'
        for other in conn.execute(
                'SELECT code, nom FROM annuaire_profils_autorisations '
                'WHERE code<>?', (code,)).fetchall():
            if _fold(other['nom']) == _fold(nom):
                return f'Le profil « {nom} » existe déjà.'
        conn.execute(
            'UPDATE annuaire_profils_autorisations SET nom=?, description=?, '
            'modifie_le=CURRENT_TIMESTAMP WHERE code=?',
            (nom, _clean(description), code))
        if code == FULL_ACCESS_PROFILE:
            # L'Administrateur garde toujours tous les droits du catalogue.
            conn.execute(
                'DELETE FROM annuaire_profils_droits WHERE profil_code=?',
                (code,))
            for action in annuaire_catalogue.ACTION_IDS:
                conn.execute(
                    'INSERT OR IGNORE INTO annuaire_profils_droits '
                    '(profil_code, action) VALUES (?, ?)', (code, action))
        else:
            existing_unknown = {
                r['action'] for r in conn.execute(
                    'SELECT action FROM annuaire_profils_droits '
                    'WHERE profil_code=?', (code,)).fetchall()
                if r['action'] not in annuaire_catalogue.ACTION_BY_ID}
            allowed = set(annuaire_catalogue.ACTION_IDS) | existing_unknown
            chosen = [a for a in _clean_actions(droits) if a in allowed]
            conn.execute(
                'DELETE FROM annuaire_profils_droits WHERE profil_code=?',
                (code,))
            for action in chosen:
                conn.execute(
                    'INSERT OR IGNORE INTO annuaire_profils_droits '
                    '(profil_code, action) VALUES (?, ?)', (code, action))
        conn.commit()
        return ''
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_profil(code):
    """Supprime un profil non système et non attribué. Renvoie l'erreur."""
    code = _clean(code)
    conn = models.get_db()
    try:
        row = conn.execute(
            'SELECT code, nom, systeme FROM annuaire_profils_autorisations '
            'WHERE code=?', (code,)).fetchone()
        if not row:
            return 'Profil introuvable.'
        if row['systeme']:
            return 'Profil système : il ne peut pas être supprimé.'
        used = conn.execute(
            'SELECT COUNT(*) FROM annuaire_humains WHERE profil_code=?',
            (code,)).fetchone()[0]
        if used:
            return (f'Ce profil est utilisé par {used} personne(s). '
                    'Réassignez-les avant de le supprimer.')
        conn.execute(
            'DELETE FROM annuaire_profils_droits WHERE profil_code=?',
            (code,))
        conn.execute(
            'DELETE FROM annuaire_profils_autorisations WHERE code=?',
            (code,))
        conn.commit()
        return ''
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_human_profil(human_id, profil_code):
    """Donne ou retire (code vide) le profil d'une personne.

    Code vide = aucun profil, aucun droit. Renvoie un message d'erreur.
    """
    profil_code = _clean(profil_code)
    conn = models.get_db()
    try:
        if not conn.execute(
                'SELECT 1 FROM annuaire_humains WHERE id=?', (human_id,)
        ).fetchone():
            return 'Fiche introuvable.'
        if profil_code and not conn.execute(
                'SELECT 1 FROM annuaire_profils_autorisations WHERE code=?',
                (profil_code,)).fetchone():
            return f'Profil inconnu : « {profil_code} ».'
        conn.execute(
            'UPDATE annuaire_humains SET profil_code=?, '
            'modifie_le=CURRENT_TIMESTAMP WHERE id=?',
            (profil_code, human_id))
        conn.commit()
        return ''
    finally:
        conn.close()


def set_human_compte_keycloak(human_id, keycloak_sub, keycloak_username=''):
    """Rattache (sub non vide) ou détache (sub vide) un compte Keycloak.

    Ne modifie jamais le profil ni les droits de la fiche. Un compte stable
    (sub) ne peut être rattaché qu'à une seule personne : la contrainte est
    vérifiée ici et doublée par l'index unique partiel de la base.
    """
    sub = _clean(keycloak_sub)
    username = _clean(keycloak_username) if sub else ''
    if len(sub) > 255 or len(username) > 255:
        return 'Identifiant de compte Keycloak trop long.'
    conn = models.get_db()
    try:
        fiche = conn.execute(
            'SELECT statut FROM annuaire_humains WHERE id=?', (human_id,)
        ).fetchone()
        if not fiche:
            return 'Fiche introuvable.'
        if sub and fiche['statut'] != 'actif':
            return (
                'Fiche archivée : elle ne peut plus recevoir de compte '
                'Keycloak. Remettez-la au statut Actif avant de rattacher '
                'un compte.')
        if sub:
            autre = conn.execute(
                'SELECT id, nom, prenom FROM annuaire_humains '
                'WHERE keycloak_sub=? AND id<>?', (sub, human_id)
            ).fetchone()
            if autre:
                nom_complet = f"{autre['nom']} {autre['prenom']}".strip()
                return (
                    'Ce compte Keycloak est déjà rattaché à '
                    f'{nom_complet} ({autre["id"]}).')
        try:
            conn.execute(
                'UPDATE annuaire_humains SET keycloak_sub=?, '
                'keycloak_username=?, modifie_le=CURRENT_TIMESTAMP WHERE id=?',
                (sub, username, human_id))
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            return 'Ce compte Keycloak est déjà rattaché à une autre personne.'
        return ''
    finally:
        conn.close()


def list_humains_du_profil(profil_code):
    """Personnes qui portent ce profil (triées par nom)."""
    conn = models.get_db()
    try:
        return [dict(r) for r in conn.execute(
            _HUMAN_SELECT + 'WHERE h.profil_code=? '
            'ORDER BY h.nom COLLATE NOCASE, h.prenom COLLATE NOCASE, h.id',
            (_clean(profil_code),)).fetchall()]
    finally:
        conn.close()


def get_human_rights(human_id):
    """Contrat de lecture : liste des droits d'une personne.

    Une fiche sans profil, ou dont le profil n'existe plus, n'a aucun droit.
    """
    conn = models.get_db()
    try:
        row = conn.execute(
            'SELECT h.profil_code FROM annuaire_humains h WHERE h.id=?',
            (human_id,)).fetchone()
        if not row or not row['profil_code']:
            return []
        code = row['profil_code']
        if not conn.execute(
                'SELECT 1 FROM annuaire_profils_autorisations WHERE code=?',
                (code,)).fetchone():
            return []
        return _profil_droits(conn, code)
    finally:
        conn.close()


def has_right(human_id, action):
    """Contrat de lecture : cette personne a-t-elle ce droit ?"""
    return _clean(action) in get_human_rights(human_id)


def get_human_rights_details(human_id):
    """Droits d'une personne avec leur libellé et leur section du catalogue."""
    sections = dict(annuaire_catalogue.ACTION_SECTIONS)
    details = []
    for action in get_human_rights(human_id):
        entry = annuaire_catalogue.ACTION_BY_ID.get(action)
        if entry:
            details.append({
                'id': action,
                'libelle': entry[2],
                'section': entry[0],
                'section_nom': sections.get(entry[0], entry[0]),
            })
        else:
            details.append({
                'id': action,
                'libelle': action,
                'section': 'autres',
                'section_nom': 'Autres actions (hors catalogue)',
            })
    return details


def get_profils_for_apps():
    """Contrat de lecture : profils et leurs droits pour les futures apps."""
    return [get_profil(item['code']) for item in list_profils()]


def find_humain_pour_compte_keycloak(keycloak_sub):
    """Fiche active rattachée à ce compte Keycloak (sub), en lecture seule.

    Le rapprochement se fait uniquement par l'identifiant stable du compte
    enregistré dans l'Annuaire. Aucun rapprochement par courriel n'est fait :
    un compte non rattaché n'a ni fiche, ni profil, ni droit. La fonction ne
    crée ni ne modifie aucune fiche ni aucun droit.
    """
    sub = _clean(keycloak_sub)
    if not sub:
        return None
    conn = models.get_db()
    try:
        rows = conn.execute(
            _HUMAN_SELECT + "WHERE h.statut='actif' AND h.keycloak_sub=?",
            (sub,)).fetchall()
        if len(rows) != 1:
            return None
        return dict(rows[0])
    finally:
        conn.close()


# ── Humains ───────────────────────────────────────────────────

def _allocate_human_id(conn):
    row = conn.execute(
        "SELECT value FROM annuaire_meta WHERE key='prochain_numero'"
    ).fetchone()
    try:
        number = max(1, int(row['value'])) if row else 1
    except (TypeError, ValueError):
        number = 1
    while True:
        human_id = f'h-{number:04d}'
        exists = conn.execute(
            'SELECT 1 FROM annuaire_humains WHERE id=?', (human_id,)
        ).fetchone()
        if not exists:
            break
        number += 1
    conn.execute(
        "INSERT INTO annuaire_meta (key, value) VALUES ('prochain_numero', ?) "
        'ON CONFLICT(key) DO UPDATE SET value=excluded.value',
        (str(number + 1),))
    return human_id


def _note_used_id(conn, human_id):
    """Si un identifiant fourni par CSV avance la séquence, la met à jour."""
    match = _ID_RE.match(human_id or '')
    if not match:
        return
    number = int(match.group(1)) + 1
    row = conn.execute(
        "SELECT value FROM annuaire_meta WHERE key='prochain_numero'"
    ).fetchone()
    try:
        current = int(row['value']) if row else 1
    except (TypeError, ValueError):
        current = 1
    if number > current:
        conn.execute(
            "INSERT INTO annuaire_meta (key, value) "
            "VALUES ('prochain_numero', ?) "
            'ON CONFLICT(key) DO UPDATE SET value=excluded.value',
            (str(number),))


def validate_humain(data, conn):
    """Valide et nettoie une fiche saisie à la main. Renvoie (fiche, erreurs)."""
    clean = {
        'nom': _clean(data.get('nom')),
        'prenom': _clean(data.get('prenom')),
        'courriel': _clean(data.get('courriel')),
        'classe': _clean(data.get('classe')),
        'telephone': _clean(data.get('telephone')),
        'note': _clean(data.get('note')),
    }
    errors = []
    if not clean['nom']:
        errors.append('Le nom est obligatoire.')
    raw_type = _clean(data.get('type') or data.get('type_code'))
    type_row = resolve_type(conn, raw_type)
    if not type_row:
        errors.append(
            f'Type inconnu : « {raw_type} ». Choisissez un type de la liste.'
            if raw_type else 'Le type est obligatoire.')
        clean['type_code'] = ''
        clean['type_libelle'] = ''
    else:
        clean['type_code'] = type_row['code']
        clean['type_libelle'] = type_row['libelle']
    acces = _clean(data.get('acces')) or 'aucun'
    if acces not in ACCES_VALUES:
        errors.append(
            f'Valeur d\'accès invalide : « {acces} » (attendu : '
            'aucun, admin, partage ou sso).')
    clean['acces'] = acces
    statut = _clean(data.get('statut')) or 'actif'
    if statut not in STATUT_VALUES:
        errors.append(
            f'Valeur de statut invalide : « {statut} » (attendu : actif ou archive).')
    clean['statut'] = statut
    raw_profil = ''
    if 'profil' in data or 'profil_code' in data:
        raw_profil = _clean(data.get('profil')
                            if 'profil' in data else data.get('profil_code'))
    if raw_profil and not conn.execute(
            'SELECT 1 FROM annuaire_profils_autorisations WHERE code=?',
            (raw_profil,)).fetchone():
        errors.append(
            f'Profil inconnu : « {raw_profil} ». Choisissez un profil de la liste.')
    clean['profil_code'] = raw_profil
    # La classe n'a de sens que pour un élève (code stable 'eleve').
    if clean['type_code'] and clean['type_code'] != DEFAULT_TYPE_CODE:
        clean['classe'] = ''
    return clean, errors


def _record_history(conn, human_id, annee=None, freeze=False):
    annee = annee or current_school_year(conn)
    row = conn.execute(
        'SELECT h.classe, h.type_code, t.libelle AS type_libelle '
        'FROM annuaire_humains h '
        'LEFT JOIN annuaire_types t ON t.code=h.type_code '
        'WHERE h.id=?', (human_id,)).fetchone()
    if not row:
        return
    if freeze:
        # Année qui se termine : compléter seulement les fiches sans ligne,
        # sans jamais réécrire un historique déjà figé.
        conn.execute(
            'INSERT OR IGNORE INTO annuaire_historique_classes '
            '(humain_id, annee_scolaire, classe, type_code, type_libelle) '
            'VALUES (?, ?, ?, ?, ?)',
            (human_id, annee, row['classe'], row['type_code'],
             row['type_libelle']))
        return
    conn.execute(
        'INSERT INTO annuaire_historique_classes '
        '(humain_id, annee_scolaire, classe, type_code, type_libelle) '
        'VALUES (?, ?, ?, ?, ?) '
        'ON CONFLICT(humain_id, annee_scolaire) DO UPDATE SET '
        'classe=excluded.classe, type_code=excluded.type_code, '
        'type_libelle=excluded.type_libelle, '
        'enregistre_le=CURRENT_TIMESTAMP',
        (human_id, annee, row['classe'], row['type_code'],
         row['type_libelle']))


_HUMAN_SELECT = (
    'SELECT h.*, t.libelle AS type_libelle, p.nom AS profil_nom '
    'FROM annuaire_humains h '
    'LEFT JOIN annuaire_types t ON t.code=h.type_code '
    'LEFT JOIN annuaire_profils_autorisations p ON p.code=h.profil_code '
)


def get_humain(human_id, conn=None):
    own = conn is None
    if own:
        conn = models.get_db()
    try:
        row = conn.execute(
            _HUMAN_SELECT + 'WHERE h.id=?', (human_id,)).fetchone()
        if not row:
            return None
        human = dict(row)
        human['historique'] = [dict(r) for r in conn.execute(
            'SELECT annee_scolaire, classe, type_code, type_libelle, '
            'enregistre_le FROM annuaire_historique_classes '
            'WHERE humain_id=? ORDER BY annee_scolaire DESC',
            (human_id,)).fetchall()]
        return human
    finally:
        if own:
            conn.close()


def list_humains(q='', type_code='', classe='', statut='', contient=''):
    """Liste filtrée des humains, avec le libellé courant de leur type.

    ``contient`` filtre uniquement sur le nom et le prénom, en texte littéral
    (les caractères ``_``, ``#`` et ``*`` ne sont pas des jokers).
    """
    conn = models.get_db()
    try:
        clauses, params = [], []
        q = _clean(q)
        if q:
            like = f'%{q}%'
            clauses.append(
                '(h.id LIKE ? OR h.nom LIKE ? OR h.prenom LIKE ? '
                'OR h.courriel LIKE ? OR h.classe LIKE ? OR h.telephone LIKE ? '
                'OR h.note LIKE ? OR t.libelle LIKE ? '
                'OR h.keycloak_username LIKE ? OR h.keycloak_sub LIKE ?)')
            params.extend([like] * 10)
        if type_code:
            clauses.append('h.type_code=?')
            params.append(type_code)
        if classe:
            clauses.append('h.classe=?')
            params.append(classe)
        if statut:
            clauses.append('h.statut=?')
            params.append(statut)
        sql = _HUMAN_SELECT
        if clauses:
            sql += 'WHERE ' + ' AND '.join(clauses) + ' '
        sql += 'ORDER BY h.nom COLLATE NOCASE, h.prenom COLLATE NOCASE, h.id'
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        needle = _fold(contient)
        if needle:
            rows = [
                row for row in rows
                if needle in _fold(row.get('nom'))
                or needle in _fold(row.get('prenom'))
            ]
        return rows
    finally:
        conn.close()


def list_classes():
    conn = models.get_db()
    try:
        return [r['classe'] for r in conn.execute(
            "SELECT DISTINCT classe FROM annuaire_humains "
            "WHERE classe<>'' ORDER BY classe COLLATE NOCASE").fetchall()]
    finally:
        conn.close()


def count_humains_by_status():
    conn = models.get_db()
    try:
        counts = {'actif': 0, 'archive': 0, 'total': 0}
        for row in conn.execute(
                'SELECT statut, COUNT(*) AS n FROM annuaire_humains '
                'GROUP BY statut').fetchall():
            counts[row['statut']] = row['n']
            counts['total'] += row['n']
        return counts
    finally:
        conn.close()


def create_humain(data):
    """Crée une fiche à la main. Renvoie (id, erreurs)."""
    conn = models.get_db()
    try:
        clean, errors = validate_humain(data, conn)
        if errors:
            return None, errors
        human_id = _allocate_human_id(conn)
        conn.execute(
            'INSERT INTO annuaire_humains '
            '(id, nom, prenom, courriel, type_code, classe, acces, statut, '
            'telephone, note, profil_code) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (human_id, clean['nom'], clean['prenom'], clean['courriel'],
             clean['type_code'], clean['classe'], clean['acces'],
             clean['statut'], clean['telephone'], clean['note'],
             clean.get('profil_code', '')))
        _record_history(conn, human_id)
        conn.commit()
        return human_id, []
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_humain_idempotent(data, token):
    """Crée une fiche une seule fois pour un jeton de soumission donné.

    Renvoie ``(id, erreurs, deja_traitee)``. Le jeton et l'insertion vivent
    dans la même transaction ``BEGIN IMMEDIATE`` : deux requêtes simultanées
    avec le même jeton (double clic) ne créent qu'une seule fiche.
    """
    token = _clean(token)
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', token):
        token = ''
    cle = f'soumission:{token}' if token else ''
    conn = models.get_db()
    try:
        if cle:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute(
                'SELECT value FROM annuaire_meta WHERE key=?', (cle,)
            ).fetchone()
            if row:
                human_id = row['value']
                existe = conn.execute(
                    'SELECT 1 FROM annuaire_humains WHERE id=?', (human_id,)
                ).fetchone()
                if existe:
                    conn.commit()
                    return human_id, [], True
                conn.execute('DELETE FROM annuaire_meta WHERE key=?', (cle,))
        clean, errors = validate_humain(data, conn)
        if errors:
            if cle:
                conn.rollback()
            return None, errors, False
        human_id = _allocate_human_id(conn)
        conn.execute(
            'INSERT INTO annuaire_humains '
            '(id, nom, prenom, courriel, type_code, classe, acces, statut, '
            'telephone, note, profil_code) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (human_id, clean['nom'], clean['prenom'], clean['courriel'],
             clean['type_code'], clean['classe'], clean['acces'],
             clean['statut'], clean['telephone'], clean['note'],
             clean.get('profil_code', '')))
        _record_history(conn, human_id)
        if cle:
            conn.execute(
                'INSERT INTO annuaire_meta (key, value) VALUES (?, ?)',
                (cle, human_id))
        conn.commit()
        return human_id, [], False
    except sqlite3.IntegrityError:
        conn.rollback()
        if cle:
            row = conn.execute(
                'SELECT value FROM annuaire_meta WHERE key=?', (cle,)
            ).fetchone()
            if row and conn.execute(
                    'SELECT 1 FROM annuaire_humains WHERE id=?',
                    (row['value'],)).fetchone():
                return row['value'], [], True
        raise
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_humain(human_id, data):
    """Modifie une fiche existante. L'identifiant n'est jamais modifié."""
    conn = models.get_db()
    try:
        existing = conn.execute(
            'SELECT profil_code FROM annuaire_humains WHERE id=?',
            (human_id,)).fetchone()
        if not existing:
            return False, ['Fiche introuvable.']
        payload = dict(data)
        if 'profil' not in payload and 'profil_code' not in payload:
            # Un appelant qui ne parle pas du profil ne l'efface pas.
            payload['profil_code'] = existing['profil_code']
        clean, errors = validate_humain(payload, conn)
        if errors:
            return False, errors
        conn.execute(
            'UPDATE annuaire_humains SET nom=?, prenom=?, courriel=?, '
            'type_code=?, classe=?, acces=?, statut=?, telephone=?, note=?, '
            'profil_code=?, modifie_le=CURRENT_TIMESTAMP WHERE id=?',
            (clean['nom'], clean['prenom'], clean['courriel'],
             clean['type_code'], clean['classe'], clean['acces'],
             clean['statut'], clean['telephone'], clean['note'],
             clean['profil_code'], human_id))
        _record_history(conn, human_id)
        conn.commit()
        return True, []
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Année scolaire et historique ──────────────────────────────

def _reminder_enabled(conn):
    """Rappel activé par défaut ; seul un réglage explicite à 0 le coupe."""
    row = conn.execute(
        'SELECT value FROM annuaire_meta WHERE key=?',
        (REMINDER_ENABLED_KEY,)).fetchone()
    return not row or row['value'] != '0'


def _reminder_state(conn, today, annee):
    month, day = _read_year_start(conn)
    start, end = _year_bounds(annee, month, day)
    enabled = _reminder_enabled(conn)
    if not start:
        return {'visible': False, 'dismissed': False, 'enabled': enabled,
                'date_debut': '', 'date_fin': '', 'date_debut_label': '',
                'date_fin_label': ''}
    row = conn.execute(
        'SELECT value FROM annuaire_meta WHERE key=?',
        (REMINDER_KEY,)).fetchone()
    dismissed = bool(row and row['value'] == annee)
    return {
        'visible': enabled and today >= start and not dismissed,
        'dismissed': dismissed,
        'enabled': enabled,
        'date_debut': start.isoformat(),
        'date_fin': end.isoformat(),
        'date_debut_label': _format_date_fr(start),
        'date_fin_label': _format_date_fr(end),
    }


def get_year_reminder():
    """État du rappel de rentrée, pour le bandeau discret des écrans."""
    conn = models.get_db()
    try:
        today = _today()
        annee = current_school_year(conn, today)
        state = _reminder_state(conn, today, annee)
        state['annee'] = annee
        return state
    finally:
        conn.close()


def dismiss_year_reminder():
    """Masque le rappel pour l'année active (réversible sur la page année)."""
    conn = models.get_db()
    try:
        annee = current_school_year(conn)
        _write_meta(conn, REMINDER_KEY, annee)
        conn.commit()
        return annee
    finally:
        conn.close()


def show_year_reminder():
    """Réaffiche le rappel de l'année active."""
    conn = models.get_db()
    try:
        conn.execute('DELETE FROM annuaire_meta WHERE key=?', (REMINDER_KEY,))
        conn.commit()
        return current_school_year(conn)
    finally:
        conn.close()


def get_reminder_enabled():
    """Vrai si le rappel de rentrée est activé (réglage global, défaut oui)."""
    conn = models.get_db()
    try:
        return _reminder_enabled(conn)
    finally:
        conn.close()


def set_reminder_enabled(enabled):
    """Active ou désactive le rappel de rentrée, sans toucher à l'acquittement."""
    conn = models.get_db()
    try:
        _write_meta(conn, REMINDER_ENABLED_KEY, '1' if enabled else '0')
        conn.commit()
        return bool(enabled)
    finally:
        conn.close()


def _import_ignore_settings(conn):
    """Réglage d'import : actif par défaut, caractères ``_#*`` par défaut."""
    active_row = conn.execute(
        'SELECT value FROM annuaire_meta WHERE key=?',
        (IMPORT_IGNORE_ACTIVE_KEY,)).fetchone()
    chars_row = conn.execute(
        'SELECT value FROM annuaire_meta WHERE key=?',
        (IMPORT_IGNORE_CHARS_KEY,)).fetchone()
    active = not active_row or active_row['value'] != '0'
    chars = (DEFAULT_IMPORT_IGNORE_CHARS if chars_row is None
             else str(chars_row['value'] or ''))
    return active, chars


def get_import_ignore_settings():
    """Option d'import : ignorer les noms/prénoms contenant ces caractères."""
    conn = models.get_db()
    try:
        active, chars = _import_ignore_settings(conn)
        return {'actif': active, 'chars': chars}
    finally:
        conn.close()


def set_import_ignore_settings(active, chars):
    """Enregistre le réglage d'import. Renvoie un message d'erreur éventuel."""
    # Les espaces saisis pour séparer « _ # * » ne sont pas des caractères
    # à ignorer : sans ce nettoyage, presque tous les noms seraient exclus.
    raw = ''.join(char for char in str(chars or '') if not char.isspace())
    if len(raw) > 40:
        return 'Trop de caractères à ignorer (40 au maximum).'
    raw = ''.join(dict.fromkeys(raw))
    if active and not raw:
        return ("Indiquez au moins un caractère à ignorer, ou décochez "
                "l'option.")
    conn = models.get_db()
    try:
        _write_meta(conn, IMPORT_IGNORE_ACTIVE_KEY, '1' if active else '0')
        _write_meta(conn, IMPORT_IGNORE_CHARS_KEY, raw)
        conn.commit()
        return ''
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ignore_par_caractere(nom, prenom, chars):
    """Renvoie le premier caractère ignoré trouvé dans le nom ou le prénom."""
    if not chars:
        return ''
    for valeur in (nom, prenom):
        texte = str(valeur or '').casefold()
        for char in chars:
            if char and char.casefold() in texte:
                return char
    return ''


def get_school_year_info():
    conn = models.get_db()
    try:
        today = _today()
        annee = current_school_year(conn, today)
        month, day = _read_year_start(conn)
        reminder = _reminder_state(conn, today, annee)
        annees = [dict(r) for r in conn.execute(
            'SELECT annee, active, ouverte_le FROM annuaire_annees '
            'ORDER BY annee DESC').fetchall()]
        history = [dict(r) for r in conn.execute(
            'SELECT annee_scolaire, COUNT(*) AS nb_fiches, '
            "SUM(CASE WHEN classe<>'' THEN 1 ELSE 0 END) AS nb_classes "
            'FROM annuaire_historique_classes '
            'GROUP BY annee_scolaire ORDER BY annee_scolaire DESC').fetchall()]
        actifs = [dict(r) for r in conn.execute(
            _HUMAN_SELECT + "WHERE h.statut='actif' "
            'ORDER BY h.nom COLLATE NOCASE, h.prenom COLLATE NOCASE, h.id'
        ).fetchall()]
        return {
            'annee': annee,
            'suivante': next_school_year(annee),
            'debut_mois': month,
            'debut_jour': day,
            'date_debut': reminder['date_debut'],
            'date_fin': reminder['date_fin'],
            'date_debut_label': reminder['date_debut_label'],
            'date_fin_label': reminder['date_fin_label'],
            'reminder_visible': reminder['visible'],
            'reminder_dismissed': reminder['dismissed'],
            'reminder_enabled': reminder['enabled'],
            'annees': annees,
            'historique': history,
            'actifs': actifs,
        }
    finally:
        conn.close()


def set_school_year_dates(date_debut):
    """Règle la date de début récurrente ; la date de fin en découle.

    Modifier la date corrige immédiatement l'année active, dans les deux sens :
    rien n'est supprimé et l'historique des classes est conservé.
    """
    raw = _clean(date_debut)
    try:
        value = date.fromisoformat(raw)
    except ValueError:
        return False, 'Date invalide : utilisez le format AAAA-MM-JJ.'
    conn = models.get_db()
    try:
        _write_meta(conn, 'annee_debut_mois', str(value.month))
        _write_meta(conn, 'annee_debut_jour', str(value.day))
        conn.commit()
        current_school_year(conn)
        return True, ''
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def archive_humains(human_ids):
    """Archive les fiches cochées par l'admin ; aucune suppression.

    Une fiche archivée ne capte plus de compte Keycloak : le compte et son
    nom d'utilisateur sont détachés au passage. Le profil et les droits de
    la fiche restent enregistrés.
    """
    ids = [str(item).strip() for item in (human_ids or ()) if str(item).strip()]
    if not ids:
        return 0
    conn = models.get_db()
    try:
        archived = 0
        for human_id in ids:
            cur = conn.execute(
                "UPDATE annuaire_humains SET statut='archive', "
                "keycloak_sub='', keycloak_username='', "
                'modifie_le=CURRENT_TIMESTAMP '
                "WHERE id=? AND statut='actif'", (human_id,))
            if cur.rowcount:
                _record_history(conn, human_id)
                archived += 1
        conn.commit()
        return archived
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Import CSV ────────────────────────────────────────────────

def generate_csv_template():
    """Gabarit CSV dynamique : en-tête complet et un exemple par type."""
    conn = models.get_db()
    try:
        types = [dict(r) for r in conn.execute(
            'SELECT code, libelle FROM annuaire_types '
            'ORDER BY ordre, libelle').fetchall()]
    finally:
        conn.close()
    out = io.StringIO()
    writer = csv.writer(out, delimiter=';', lineterminator='\r\n')
    writer.writerow(CSV_COLUMNS)
    for item in types:
        row = {
            'id': '',
            'nom': f'Exemple {item["libelle"]}',
            'prenom': 'À remplacer',
            'courriel': '',
            'type': item['libelle'],
            'classe': '2GT3' if item['code'] == DEFAULT_TYPE_CODE else '',
            'acces': 'aucun',
            'statut': 'actif',
            'telephone': '',
            'note': "Ligne d'exemple : à supprimer ou à remplacer.",
        }
        writer.writerow([row[column] for column in CSV_COLUMNS])
    return out.getvalue()


def _detect_delimiter(first_line):
    if first_line.count(';') >= first_line.count(',') and ';' in first_line:
        return ';'
    return ','


def _new_report():
    return {
        'ok': True,
        'applied': False,
        'delimiter': ';',
        'header': [],
        'errors': [],
        'lines': [],
        'arrivees': [],
        'changements': [],
        'departs': [],
        'conflits': [],
        'ignorees': [],
        'ignorees_caractere': [],
        'erreurs': [],
        'avertissements': [],
        'types_inconnus': [],
        'counts': {'ajout': 0, 'modification': 0, 'inchange': 0,
                   'conflit': 0, 'erreur': 0, 'depart': 0, 'doublon': 0,
                   'ignore': 0, 'total': 0},
    }


def _add_warning(report, message):
    if message not in report['avertissements']:
        report['avertissements'].append(message)


def _diff_fields(existing, clean):
    """Liste des changements entre une fiche en base et une ligne CSV.

    ``acces``, ``profil_code`` et les colonnes Keycloak appartiennent à
    FabHome/Keycloak : l'import ne les compare ni ne les écrase jamais.
    """
    changes = []
    for field in ('nom', 'prenom', 'courriel', 'classe', 'statut',
                  'telephone', 'note', 'pronote_id', 'date_naissance'):
        before = str(existing.get(field) or '')
        after = str(clean.get(field) or '')
        if before != after:
            changes.append({
                'champ': field,
                'libelle': FIELD_LABELS[field],
                'avant': before,
                'apres': after,
            })
    if str(existing.get('type_code') or '') != str(clean.get('type_code') or ''):
        changes.append({
            'champ': 'type',
            'libelle': FIELD_LABELS['type'],
            'avant': existing.get('type_libelle') or existing.get('type_code'),
            'apres': clean.get('type_libelle') or clean.get('type_code'),
            'avant_code': existing.get('type_code'),
            'apres_code': clean.get('type_code'),
        })
    return changes


def analyze_import(text, ignore_chars=None, ignore_enabled=None):
    """Essai à blanc : compare le CSV à la base sans aucune écriture.

    Le réglage enregistré d'ignorance par caractères (nom ou prénom) est
    appliqué par défaut ; ``ignore_chars``/``ignore_enabled`` permettent de
    le remplacer ponctuellement.
    """
    report = _new_report()
    text = str(text or '').lstrip('\ufeff')
    if not text.strip():
        report['ok'] = False
        report['errors'].append('Le fichier CSV est vide.')
        return report

    first_line = text.splitlines()[0] if text.splitlines() else ''
    delimiter = _detect_delimiter(first_line)
    report['delimiter'] = delimiter
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration:
        report['ok'] = False
        report['errors'].append('Le fichier CSV est vide.')
        return report
    header = [_clean(cell) for cell in header]
    report['header'] = header

    header_errors = []
    missing = [col for col in CSV_COLUMNS if col not in header]
    unknown = [col for col in header if col not in ALL_CSV_COLUMNS]
    duplicates = sorted({col for col in header if header.count(col) > 1})
    if missing:
        header_errors.append(
            'Colonne(s) manquante(s) ou renommée(s) dans l\'en-tête : '
            + ', '.join(missing) + '.')
    if unknown:
        header_errors.append(
            'Colonne(s) inconnue(s) dans l\'en-tête : '
            + ', '.join(repr(col) for col in unknown) + '.')
    if duplicates:
        header_errors.append(
            'Colonne(s) en double dans l\'en-tête : ' + ', '.join(duplicates) + '.')
    if header_errors:
        report['ok'] = False
        report['errors'].extend(header_errors)
        return report

    conn = models.get_db()
    try:
        existing_rows = [dict(r) for r in conn.execute(
            _HUMAN_SELECT).fetchall()]
        existing = {row['id']: row for row in existing_rows}
        existing_by_pronote = {}
        for row in existing_rows:
            pid = str(row.get('pronote_id') or '').strip()
            if pid:
                existing_by_pronote[pid] = row
        if ignore_enabled is None or ignore_chars is None:
            conf_active, conf_chars = _import_ignore_settings(conn)
            if ignore_enabled is None:
                ignore_enabled = conf_active
            if ignore_chars is None:
                ignore_chars = conf_chars
        valid_entries = []
        matched_ids = set()
        for row_number, fields in enumerate(reader, start=2):
            if not fields or all(not _clean(cell) for cell in fields):
                continue
            entry = {
                'ligne': row_number,
                'action': '',
                'id': '',
                'nom': '',
                'prenom': '',
                'type_libelle': '',
                'data': {},
                'changes': [],
                'messages': [],
                'warnings': [],
                'id_attribue': None,
            }
            report['lines'].append(entry)
            if len(fields) != len(header):
                entry['action'] = 'erreur'
                entry['messages'].append(
                    f'Nombre de colonnes incorrect ({len(fields)} au lieu de '
                    f'{len(header)}).')
                report['erreurs'].append(entry)
                continue
            raw = {col: _clean(fields[index])
                   for index, col in enumerate(header)}
            for col in OPTIONAL_CSV_COLUMNS:
                raw.setdefault(col, '')
            entry['id'] = raw['id']
            entry['nom'] = raw['nom']
            entry['prenom'] = raw['prenom']
            if ignore_enabled:
                matched_char = _ignore_par_caractere(
                    raw['nom'], raw['prenom'], ignore_chars or '')
                if matched_char:
                    entry['action'] = 'ignore'
                    entry['messages'].append(
                        f'Nom ou prénom contient « {matched_char} » : ligne '
                        "ignorée (réglage import), rien n'est écrit.")
                    entry['data'] = {
                        'nom': raw['nom'], 'prenom': raw['prenom'],
                        'classe': raw.get('classe', ''),
                    }
                    report['ignorees_caractere'].append(entry)
                    # Une fiche déjà en base dont la ligne est ignorée ne doit
                    # jamais être proposée en départ à cause de ce filtre.
                    if raw['id'] and raw['id'] in existing:
                        matched_ids.add(raw['id'])
                    pid = raw.get('pronote_id', '')
                    if pid and pid in existing_by_pronote:
                        matched_ids.add(existing_by_pronote[pid]['id'])
                    continue
            clean = {}
            errors = []
            if not raw['nom']:
                errors.append('Le nom est obligatoire.')
            type_row = resolve_type(conn, raw['type'])
            if not type_row:
                if raw['type']:
                    report['types_inconnus'].append(raw['type'])
                errors.append(
                    f'Type inconnu : « {raw["type"]} ». '
                    'Ajoutez-le dans l\'éditeur des types avant l\'import.'
                    if raw['type'] else 'Le type est obligatoire.')
                clean['type_code'] = ''
                clean['type_libelle'] = ''
            else:
                clean['type_code'] = type_row['code']
                clean['type_libelle'] = type_row['libelle']
                entry['type_libelle'] = type_row['libelle']
            if raw['acces'] not in ACCES_VALUES:
                errors.append(
                    f'Valeur d\'accès invalide : « {raw["acces"]} » '
                    '(attendu : aucun, admin, partage ou sso).')
            if raw['statut'] not in STATUT_VALUES:
                errors.append(
                    f'Valeur de statut invalide : « {raw["statut"]} » '
                    '(attendu : actif ou archive).')
            if raw['date_naissance'] and not _valid_iso_date(
                    raw['date_naissance']):
                errors.append(
                    'Date de naissance invalide (attendu : AAAA-MM-JJ).')
            clean.update({
                'nom': raw['nom'],
                'prenom': raw['prenom'],
                'courriel': raw['courriel'],
                'classe': raw['classe'],
                'acces': raw['acces'],
                'statut': raw['statut'],
                'telephone': raw['telephone'],
                'note': raw['note'],
                'pronote_id': raw['pronote_id'],
                'date_naissance': raw['date_naissance'],
            })
            if clean['type_code'] and clean['type_code'] != DEFAULT_TYPE_CODE:
                if clean['classe']:
                    message = (
                        'Classe ignorée : réservée au type élève.')
                    entry['warnings'].append(message)
                    _add_warning(
                        report,
                        f'Ligne {row_number} ({raw["id"] or "nouveau"}) : {message}')
                    clean['classe'] = ''
            if errors:
                entry['action'] = 'erreur'
                entry['messages'].extend(errors)
                entry['data'] = clean
                report['erreurs'].append(entry)
                continue
            entry['data'] = clean
            entry['nom'] = clean['nom']
            entry['prenom'] = clean['prenom']
            valid_entries.append(entry)

        # Identifiant Pronote en double dans le fichier : blocage, rien n'est
        # écrit. Le message ne recopie jamais la valeur de l'identifiant.
        by_pronote = {}
        for entry in valid_entries:
            pid = entry['data'].get('pronote_id', '')
            if pid:
                by_pronote.setdefault(pid, []).append(entry)
        for group in by_pronote.values():
            if len(group) <= 1:
                continue
            lignes = ', '.join(str(item['ligne']) for item in group)
            for entry in group:
                entry['action'] = 'erreur'
                entry['messages'].append(
                    'Identifiant Pronote en double dans le fichier '
                    f'(lignes {lignes}) : rien n\'est écrit, rendez chaque '
                    'identifiant Pronote unique.')
                report['erreurs'].append(entry)

        # Doublons d'identifiant dans le fichier : même ligne = doublon ignoré,
        # contenus différents = conflit, rien n'est écrasé.
        by_id = {}
        for entry in valid_entries:
            if entry['id'] and entry['action'] != 'erreur':
                by_id.setdefault(entry['id'], []).append(entry)
        for csv_id, group in by_id.items():
            if len(group) <= 1:
                continue
            signatures = {
                tuple(sorted((k, str(v)) for k, v in e['data'].items()))
                for e in group
            }
            if len(signatures) == 1:
                first = group[0]
                for extra in group[1:]:
                    extra['action'] = 'doublon'
                    extra['messages'].append(
                        f'Ligne en double pour {csv_id} : ignorée.')
                    report['ignorees'].append(extra)
                    _add_warning(
                        report,
                        f'Ligne {extra["ligne"]} : doublon de {csv_id} ignoré.')
                # La première ligne reste traitée normalement ci-dessous.
                del first
            else:
                for entry in group:
                    entry['action'] = 'conflit'
                    entry['messages'].append(
                        f'Plusieurs lignes du CSV se contredisent pour '
                        f'l\'identifiant {csv_id} : rien n\'est écrasé, '
                        'tranchez avant d\'appliquer.')
                    report['conflits'].append(entry)

        for entry in valid_entries:
            if entry['action'] in ('conflit', 'doublon', 'erreur'):
                continue
            csv_id = entry['id']
            data = entry['data']
            pronote_id = data.get('pronote_id', '')
            existing_row = None
            matched_by = ''
            if csv_id:
                existing_row = existing.get(csv_id)
                matched_by = 'id'
            elif pronote_id:
                existing_row = existing_by_pronote.get(pronote_id)
                matched_by = 'pronote_id'

            if existing_row is None:
                if pronote_id:
                    occupant = existing_by_pronote.get(pronote_id)
                    if occupant is not None:
                        entry['action'] = 'conflit'
                        entry['messages'].append(
                            'Cet identifiant Pronote appartient déjà à une '
                            'autre fiche : rien n\'est écrasé, tranchez.')
                        report['conflits'].append(entry)
                        continue
                if not csv_id:
                    entry['action'] = 'ajout'
                    entry['messages'].append(
                        'Nouvelle fiche : identifiant attribué automatiquement '
                        'à la validation.')
                else:
                    entry['action'] = 'ajout'
                    entry['id_attribue'] = csv_id
                    entry['messages'].append(
                        f'Nouvelle fiche avec l\'identifiant fourni {csv_id}.')
                report['arrivees'].append(entry)
                continue

            matched_ids.add(existing_row['id'])
            if matched_by == 'pronote_id':
                entry['id'] = existing_row['id']
                entry['messages'].append(
                    f'Fiche {existing_row["id"]} trouvée par l\'identifiant '
                    'Pronote.')
            same_name = (
                _fold(existing_row.get('nom')) == _fold(data['nom'])
                and _fold(existing_row.get('prenom')) == _fold(data['prenom'])
            )
            if not same_name:
                if matched_by == 'pronote_id':
                    message = (
                        'La fiche liée à cet identifiant Pronote porte un '
                        'autre nom ou prénom : rien n\'est écrasé, tranchez.')
                else:
                    message = (
                        f'L\'identifiant {csv_id} appartient déjà à '
                        f'{existing_row.get("nom", "")} '
                        f'{existing_row.get("prenom", "")}'.strip()
                        + ' : nom ou prénom différent, rien n\'est écrasé, '
                        'tranchez.')
                entry['action'] = 'conflit'
                entry['messages'].append(message)
                report['conflits'].append(entry)
                continue
            existing_pid = str(
                existing_row.get('pronote_id') or '').strip()
            if pronote_id and existing_pid and existing_pid != pronote_id:
                entry['action'] = 'conflit'
                entry['messages'].append(
                    'Un autre identifiant Pronote est déjà enregistré pour '
                    'cette fiche : rien n\'est écrasé, tranchez.')
                report['conflits'].append(entry)
                continue
            if pronote_id and not existing_pid:
                occupant = existing_by_pronote.get(pronote_id)
                if occupant is not None and occupant['id'] != existing_row['id']:
                    entry['action'] = 'conflit'
                    entry['messages'].append(
                        'Cet identifiant Pronote appartient déjà à une autre '
                        'fiche : rien n\'est écrasé, tranchez.')
                    report['conflits'].append(entry)
                    continue
            # Ne jamais perdre la clé Pronote ni la date déjà connues quand
            # le CSV ne les fournit pas.
            if not pronote_id and existing_pid:
                data['pronote_id'] = existing_pid
            if (not data.get('date_naissance')
                    and existing_row.get('date_naissance')):
                data['date_naissance'] = str(
                    existing_row.get('date_naissance') or '')
            changes = _diff_fields(existing_row, data)
            entry['changes'] = changes
            if changes:
                entry['action'] = 'modification'
                report['changements'].append(entry)
            else:
                entry['action'] = 'inchange'
                entry['messages'].append('Aucun changement.')
                report['ignorees'].append(entry)

        # Toute ligne valide qui vise une fiche existante (par id ou par
        # pronote_id), même en conflit, l'empêche d'être proposée en départ.
        for entry in valid_entries:
            if entry['id'] and entry['id'] in existing:
                matched_ids.add(entry['id'])
            pid = entry['data'].get('pronote_id', '')
            if pid and pid in existing_by_pronote:
                matched_ids.add(existing_by_pronote[pid]['id'])

        # Avertissements non bloquants : nom complet en double, courriel
        # partagé ou vide. Les courriels vides/partagés ne bloquent jamais.
        # Chaque personne n'est comptée qu'une fois : une ligne CSV qui met
        # à jour une fiche existante remplace sa version en base.
        personnes = {}
        for row in existing_rows:
            personnes[('db', row['id'])] = (
                row.get('nom', ''), row.get('prenom', ''),
                row.get('courriel', ''))
        for index, entry in enumerate(valid_entries):
            if entry['action'] == 'erreur':
                continue
            key = (('db', entry['id']) if entry['id']
                   else ('csv', index))
            personnes[key] = (
                entry['data'].get('nom', ''),
                entry['data'].get('prenom', ''),
                entry['data'].get('courriel', ''))
        full_names = {}
        emails = {}
        for nom, prenom, courriel in personnes.values():
            name_key = _fold(f'{nom} {prenom}')
            full_names[name_key] = full_names.get(name_key, 0) + 1
            mail = _fold(courriel)
            if mail:
                emails[mail] = emails.get(mail, 0) + 1
        for entry in valid_entries:
            if entry['action'] in ('erreur',):
                continue
            key = _fold(f'{entry["data"].get("nom", "")} '
                        f'{entry["data"].get("prenom", "")}')
            if full_names.get(key, 0) > 1:
                message = 'Nom en double signalé (non bloquant).'
                entry['warnings'].append(message)
                _add_warning(
                    report,
                    f'Ligne {entry["ligne"]} '
                    f'({entry["data"].get("nom", "")} '
                    f'{entry["data"].get("prenom", "")}) : {message}')
            mail = _fold(entry['data'].get('courriel'))
            if mail and emails.get(mail, 0) > 1:
                message = 'Courriel partagé par plusieurs fiches (non bloquant).'
                entry['warnings'].append(message)
                _add_warning(
                    report,
                    f'Ligne {entry["ligne"]} '
                    f'({entry["data"].get("nom", "")} '
                    f'{entry["data"].get("prenom", "")}) : {message}')

        # Départs : fiche active absente du CSV -> proposée en archive.
        # Une fiche sans pronote_id (saisie manuelle, externe) n'est jamais
        # proposée en archive par un import.
        for row in existing_rows:
            if row['statut'] != 'actif':
                continue
            if row['id'] in matched_ids:
                continue
            if not str(row.get('pronote_id') or '').strip():
                continue
            entry = {
                'ligne': None,
                'action': 'depart',
                'id': row['id'],
                'nom': row['nom'],
                'prenom': row['prenom'],
                'type_libelle': row.get('type_libelle') or '',
                'data': dict(row),
                'changes': [{
                    'champ': 'statut',
                    'libelle': FIELD_LABELS['statut'],
                    'avant': row['statut'],
                    'apres': 'archive',
                }],
                'messages': [
                    'Présent avant, absent du CSV : proposé en archive '
                    '(jamais supprimé, reste cité dans les vieux prêts et '
                    'journaux).'
                ],
                'warnings': [],
                'id_attribue': None,
            }
            report['lines'].append(entry)
            report['departs'].append(entry)

        report['counts'] = {
            'ajout': len(report['arrivees']),
            'modification': len(report['changements']),
            'inchange': sum(1 for e in report['ignorees']
                            if e['action'] == 'inchange'),
            'conflit': len(report['conflits']),
            'erreur': len(report['erreurs']),
            'depart': len(report['departs']),
            'doublon': sum(1 for e in report['ignorees']
                           if e['action'] == 'doublon'),
            'ignore': len(report['ignorees_caractere']),
            'total': len(existing_rows),
        }
        report['types_inconnus'] = sorted(
            {value for value in report['types_inconnus'] if value},
            key=_fold)
        report['ok'] = not report['errors'] and not report['erreurs']
        return report
    finally:
        conn.close()


def apply_import(text, ignore_chars=None, ignore_enabled=None):
    """Analyse puis applique le CSV après validation. Rien si bloquant."""
    report = analyze_import(
        text, ignore_chars=ignore_chars, ignore_enabled=ignore_enabled)
    if not report['ok']:
        report['applied'] = False
        return report
    conn = models.get_db()
    try:
        for entry in report['arrivees']:
            data = entry['data']
            human_id = entry.get('id_attribue') or entry.get('id')
            if human_id:
                if conn.execute(
                        'SELECT 1 FROM annuaire_humains WHERE id=?',
                        (human_id,)).fetchone():
                    entry['action'] = 'conflit'
                    entry['messages'].append(
                        'Identifiant déjà occupé au moment de valider : ignoré.')
                    continue
                _note_used_id(conn, human_id)
            else:
                human_id = _allocate_human_id(conn)
            entry['id_attribue'] = human_id
            conn.execute(
                'INSERT INTO annuaire_humains '
                '(id, nom, prenom, courriel, type_code, classe, acces, '
                'statut, telephone, note, pronote_id, date_naissance) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (human_id, data['nom'], data['prenom'], data['courriel'],
                 data['type_code'], data['classe'], data['acces'],
                 data['statut'], data['telephone'], data['note'],
                 data.get('pronote_id', ''), data.get('date_naissance', '')))
            _record_history(conn, human_id)
        for entry in report['changements']:
            data = entry['data']
            # acces, profil_code et compte Keycloak ne sont jamais écrasés.
            conn.execute(
                'UPDATE annuaire_humains SET nom=?, prenom=?, courriel=?, '
                'type_code=?, classe=?, statut=?, telephone=?, note=?, '
                'pronote_id=?, date_naissance=?, '
                'modifie_le=CURRENT_TIMESTAMP WHERE id=?',
                (data['nom'], data['prenom'], data['courriel'],
                 data['type_code'], data['classe'], data['statut'],
                 data['telephone'], data['note'],
                 data.get('pronote_id', ''), data.get('date_naissance', ''),
                 entry['id']))
            _record_history(conn, entry['id'])
        for entry in report['departs']:
            conn.execute(
                "UPDATE annuaire_humains SET statut='archive', "
                'modifie_le=CURRENT_TIMESTAMP WHERE id=?', (entry['id'],))
            _record_history(conn, entry['id'])
        conn.commit()
        report['applied'] = True
        return report
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Lecture prévue pour les autres applications ───────────────

def get_humains_for_apps():
    """Contrat de lecture stable pour les futures apps de la Suite.

    Renvoie la liste de toutes les fiches (actives et archivées) avec leur
    identifiant stable et le libellé courant du type. Une app qui journalise
    un prêt doit recopier ``type_code`` et ``type_libelle`` à ce moment-là :
    un renommage ultérieur du type ne change pas l'historique déjà écrit.
    """
    conn = models.get_db()
    try:
        lignes = [dict(r) for r in conn.execute(
            _HUMAN_SELECT + 'ORDER BY h.id').fetchall()]
        try:
            import annuaire_tri
            classements = annuaire_tri.classements_pour_fiches(conn=conn)
        except Exception:
            classements = {}
        for ligne in lignes:
            classement = classements.get(ligne.get('id')) or {}
            ligne['tri_action'] = classement.get('action', '')
            ligne['tri_action_libelle'] = classement.get('action_court', '')
            ligne['tri_regle_id'] = classement.get('regle_id')
            ligne['tri_regle_nom'] = classement.get('regle_nom', '')
        return lignes
    finally:
        conn.close()
