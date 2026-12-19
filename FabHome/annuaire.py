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

import models

ACCES_VALUES = ('aucun', 'admin', 'partage', 'sso')
STATUT_VALUES = ('actif', 'archive')
CSV_COLUMNS = (
    'id', 'nom', 'prenom', 'courriel', 'type', 'classe',
    'acces', 'statut', 'telephone', 'note',
)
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
)
_ID_RE = re.compile(r'^h-(\d{4,})$')
_YEAR_RE = re.compile(r'^(\d{4})-(\d{4})$')


# ── Utilitaires ───────────────────────────────────────────────

def _fold(value):
    """Minuscules, sans accents, espaces normalisés (comparaisons)."""
    text = unicodedata.normalize('NFKD', str(value or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return ' '.join(text.casefold().split())


def _clean(value):
    return str(value or '').strip()


def _slug(value):
    base = _fold(value)
    base = re.sub(r'[^a-z0-9]+', '_', base).strip('_')
    return base or 'type'


def current_school_year(conn):
    """Année scolaire active, par ex. ``2026-2027``."""
    row = conn.execute(
        'SELECT annee FROM annuaire_annees WHERE active=1 '
        'ORDER BY annee DESC LIMIT 1').fetchone()
    if row:
        return row['annee']
    from datetime import date
    today = date.today()
    annee = (f'{today.year}-{today.year + 1}' if today.month >= 9
             else f'{today.year - 1}-{today.year}')
    conn.execute(
        'INSERT OR IGNORE INTO annuaire_annees (annee, active) VALUES (?, 1)',
        (annee,))
    conn.execute("UPDATE annuaire_annees SET active=1 WHERE annee=?", (annee,))
    return annee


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
    # La classe n'a de sens que pour un élève (code stable 'eleve').
    if clean['type_code'] and clean['type_code'] != DEFAULT_TYPE_CODE:
        clean['classe'] = ''
    return clean, errors


def _record_history(conn, human_id, annee=None):
    annee = annee or current_school_year(conn)
    row = conn.execute(
        'SELECT h.classe, h.type_code, t.libelle AS type_libelle '
        'FROM annuaire_humains h '
        'LEFT JOIN annuaire_types t ON t.code=h.type_code '
        'WHERE h.id=?', (human_id,)).fetchone()
    if not row:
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
    'SELECT h.*, t.libelle AS type_libelle '
    'FROM annuaire_humains h '
    'LEFT JOIN annuaire_types t ON t.code=h.type_code '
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


def list_humains(q='', type_code='', classe='', statut=''):
    """Liste filtrée des humains, avec le libellé courant de leur type."""
    conn = models.get_db()
    try:
        clauses, params = [], []
        q = _clean(q)
        if q:
            like = f'%{q}%'
            clauses.append(
                '(h.id LIKE ? OR h.nom LIKE ? OR h.prenom LIKE ? '
                'OR h.courriel LIKE ? OR h.classe LIKE ? OR h.telephone LIKE ? '
                'OR h.note LIKE ? OR t.libelle LIKE ?)')
            params.extend([like] * 8)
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
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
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
            'telephone, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (human_id, clean['nom'], clean['prenom'], clean['courriel'],
             clean['type_code'], clean['classe'], clean['acces'],
             clean['statut'], clean['telephone'], clean['note']))
        _record_history(conn, human_id)
        conn.commit()
        return human_id, []
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_humain(human_id, data):
    """Modifie une fiche existante. L'identifiant n'est jamais modifié."""
    conn = models.get_db()
    try:
        if not conn.execute(
                'SELECT 1 FROM annuaire_humains WHERE id=?', (human_id,)
        ).fetchone():
            return False, ['Fiche introuvable.']
        clean, errors = validate_humain(data, conn)
        if errors:
            return False, errors
        conn.execute(
            'UPDATE annuaire_humains SET nom=?, prenom=?, courriel=?, '
            'type_code=?, classe=?, acces=?, statut=?, telephone=?, note=?, '
            'modifie_le=CURRENT_TIMESTAMP WHERE id=?',
            (clean['nom'], clean['prenom'], clean['courriel'],
             clean['type_code'], clean['classe'], clean['acces'],
             clean['statut'], clean['telephone'], clean['note'], human_id))
        _record_history(conn, human_id)
        conn.commit()
        return True, []
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Année scolaire et historique ──────────────────────────────

def get_school_year_info():
    conn = models.get_db()
    try:
        annee = current_school_year(conn)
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
            'annees': annees,
            'historique': history,
            'actifs': actifs,
        }
    finally:
        conn.close()


def set_school_year(new_year, archive_ids=()):
    """Passe à l'année suivante en gardant l'historique des classes.

    Les fiches de ``archive_ids`` (celles qui ne reviennent pas) passent en
    ``archive`` ; aucune fiche n'est supprimée.
    """
    new_year = _clean(new_year)
    conn = models.get_db()
    try:
        old_year = current_school_year(conn)
        match = _YEAR_RE.match(new_year)
        if not match or int(match.group(2)) != int(match.group(1)) + 1:
            return False, 'Année invalide : utilisez le format 20XX-20XX.'
        if new_year == old_year:
            return False, f'L\'année {new_year} est déjà l\'année active.'
        if int(match.group(1)) <= int(old_year[:4]):
            return False, (f'L\'année doit être postérieure à {old_year}. '
                           f'Prochaine année attendue : '
                           f'{next_school_year(old_year)}.')
        # Figer l'historique de l'année qui se termine pour toutes les fiches.
        for row in conn.execute(
                "SELECT id FROM annuaire_humains").fetchall():
            _record_history(conn, row['id'], annee=old_year)
        archive_ids = {str(item) for item in (archive_ids or ())}
        for human_id in archive_ids:
            conn.execute(
                "UPDATE annuaire_humains SET statut='archive', "
                'modifie_le=CURRENT_TIMESTAMP '
                "WHERE id=? AND statut='actif'", (human_id,))
        conn.execute(
            'UPDATE annuaire_annees SET active=0 WHERE active=1')
        conn.execute(
            'INSERT INTO annuaire_annees (annee, active) VALUES (?, 1) '
            'ON CONFLICT(annee) DO UPDATE SET active=1',
            (new_year,))
        conn.commit()
        return True, ''
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Import CSV ────────────────────────────────────────────────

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
        'erreurs': [],
        'avertissements': [],
        'types_inconnus': [],
        'counts': {'ajout': 0, 'modification': 0, 'inchange': 0,
                   'conflit': 0, 'erreur': 0, 'depart': 0, 'doublon': 0},
    }


def _add_warning(report, message):
    if message not in report['avertissements']:
        report['avertissements'].append(message)


def _diff_fields(existing, clean):
    """Liste des changements entre une fiche en base et une ligne CSV."""
    changes = []
    for field in ('nom', 'prenom', 'courriel', 'classe', 'acces', 'statut',
                  'telephone', 'note'):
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


def analyze_import(text):
    """Essai à blanc : compare le CSV à la base sans aucune écriture."""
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
    unknown = [col for col in header if col not in CSV_COLUMNS]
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
        valid_entries = []
        csv_ids = set()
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
            entry['id'] = raw['id']
            entry['nom'] = raw['nom']
            entry['prenom'] = raw['prenom']
            if raw['id']:
                csv_ids.add(raw['id'])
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
            clean.update({
                'nom': raw['nom'],
                'prenom': raw['prenom'],
                'courriel': raw['courriel'],
                'classe': raw['classe'],
                'acces': raw['acces'],
                'statut': raw['statut'],
                'telephone': raw['telephone'],
                'note': raw['note'],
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

        # Doublons d'identifiant dans le fichier : même ligne = doublon ignoré,
        # contenus différents = conflit, rien n'est écrasé.
        by_id = {}
        for entry in valid_entries:
            if entry['id']:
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
            if not csv_id:
                entry['action'] = 'ajout'
                entry['messages'].append(
                    'Nouvelle fiche : identifiant attribué automatiquement '
                    'à la validation.')
                report['arrivees'].append(entry)
                continue
            existing_row = existing.get(csv_id)
            if existing_row is None:
                entry['action'] = 'ajout'
                entry['id_attribue'] = csv_id
                entry['messages'].append(
                    f'Nouvelle fiche avec l\'identifiant fourni {csv_id}.')
                report['arrivees'].append(entry)
                continue
            same_name = (
                _fold(existing_row.get('nom')) == _fold(entry['data']['nom'])
                and _fold(existing_row.get('prenom')) == _fold(entry['data']['prenom'])
            )
            if not same_name:
                entry['action'] = 'conflit'
                entry['messages'].append(
                    f'L\'identifiant {csv_id} appartient déjà à '
                    f'{existing_row.get("nom", "")} '
                    f'{existing_row.get("prenom", "")}'.strip()
                    + ' : nom ou prénom différent, rien n\'est écrasé, tranchez.')
                report['conflits'].append(entry)
                continue
            changes = _diff_fields(existing_row, entry['data'])
            entry['changes'] = changes
            if changes:
                entry['action'] = 'modification'
                report['changements'].append(entry)
            else:
                entry['action'] = 'inchange'
                entry['messages'].append('Aucun changement.')
                report['ignorees'].append(entry)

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
        for row in existing_rows:
            if row['statut'] != 'actif':
                continue
            if row['id'] in csv_ids:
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
        }
        report['types_inconnus'] = sorted(
            {value for value in report['types_inconnus'] if value},
            key=_fold)
        report['ok'] = not report['errors'] and not report['erreurs']
        return report
    finally:
        conn.close()


def apply_import(text):
    """Analyse puis applique le CSV après validation. Rien si bloquant."""
    report = analyze_import(text)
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
                'statut, telephone, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (human_id, data['nom'], data['prenom'], data['courriel'],
                 data['type_code'], data['classe'], data['acces'],
                 data['statut'], data['telephone'], data['note']))
            _record_history(conn, human_id)
        for entry in report['changements']:
            data = entry['data']
            conn.execute(
                'UPDATE annuaire_humains SET nom=?, prenom=?, courriel=?, '
                'type_code=?, classe=?, acces=?, statut=?, telephone=?, '
                'note=?, modifie_le=CURRENT_TIMESTAMP WHERE id=?',
                (data['nom'], data['prenom'], data['courriel'],
                 data['type_code'], data['classe'], data['acces'],
                 data['statut'], data['telephone'], data['note'],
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
        return [dict(r) for r in conn.execute(
            _HUMAN_SELECT + 'ORDER BY h.id').fetchall()]
    finally:
        conn.close()
