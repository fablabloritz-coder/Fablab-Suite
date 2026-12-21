"""Convertit les exports Pronote au format d'import de l'Annuaire FabHome.

Un fichier par catégorie donne un type Annuaire :

- ``Eleves`` -> ``Élève`` ;
- ``Professeurs`` -> ``Enseignant`` ;
- ``Personnels`` -> ``Personnel``.

Le script ne modifie aucune base et n'importe rien dans FabHome. Il lit les
exports Pronote, repère les colonnes par leur nom (ordre libre, en-tête sur
une ou deux lignes avec sous-colonnes, encodage UTF-8 avec ou sans BOM ou
Windows-1252, séparateur virgule, point-virgule ou tabulation), puis écrit :

- un CSV fusionné aux colonnes du gabarit Annuaire, plus ``pronote_id`` et
  ``date_naissance`` ;
- un rapport chiffré, sans nom, prénom, date, courriel ni identifiant Pronote.

Cas connus traités :

- un export « Personnels » peut contenir, après les personnels, des lignes
  d'élèves au format de l'export « Eleves » (même disposition des colonnes) :
  elles sont reconnues, rattachées au type Élève et dédoublonnées par
  ``pronote_id`` avec le fichier des élèves ;
- une classe qui contient une date est vidée et comptée ;
- le libellé de fonction des personnels est recopié dans la note ;
- une ligne sans ``pronote_id`` n'est jamais jetée : elle est conservée et
  comptée.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

CSV_COLUMNS = (
    'id', 'nom', 'prenom', 'courriel', 'type', 'classe',
    'acces', 'statut', 'telephone', 'note', 'pronote_id', 'date_naissance',
)

TYPE_ELEVE = 'Élève'
CATEGORY_TYPES = (
    ('eleves', TYPE_ELEVE),
    ('professeurs', 'Enseignant'),
    ('personnels', 'Personnel'),
)
CATEGORY_OPTIONS = (
    ('eleves', '--eleves', 'export Pronote des élèves'),
    ('professeurs', '--professeurs', 'export Pronote des professeurs'),
    ('personnels', '--personnels', 'export Pronote des personnels'),
)

# Clés compactes (sans accent, casse, espace ni ponctuation) des en-têtes.
COLUMN_ALIASES = {
    'nom': {'nom', 'nomdefamille', 'nomusuel', 'nomdusage'},
    'prenom': {'prenom', 'prenoms', 'prenomusuel', 'prenomsusuel'},
    'date_naissance': {
        'neele', 'nele', 'neele', 'nee le', 'datedenaissance',
        'datenaissance', 'naissance', 'ddn',
    },
    'classe': {'classe', 'classes', 'division'},
    'courriel': {
        'adresseemail', 'email', 'mail', 'courriel', 'adressemail',
        'adressemail1',
    },
    'pronote_id': {
        'identifiantpronoteent', 'identifiantpronote', 'idpronote',
        'pronoteid', 'idpronoteent', 'numeropronote', 'npronote',
        'nopronote', 'identifiantpronoent',
    },
    'fonction': {'fonction', 'fonctionlibelle', 'libelle', 'fonction1'},
    'civilite': {'civilite', 'civilities', 'titre'},
}
COLUMN_BY_KEY = {}
for _field, _aliases in COLUMN_ALIASES.items():
    for _alias in _aliases:
        COLUMN_BY_KEY.setdefault(re.sub(r'[^a-z0-9]+', '', _alias), _field)

SUBHEADER_KEYS = {'libelle', 'genre'}
SEXE_VALUES = {'masculin', 'feminin', 'autre', 'non renseigne'}
ELEVE_LAYOUT = {
    'nom': 0,
    'prenom': 1,
    'date_naissance': 2,
    'classe': 4,
    'courriel': 5,
    'pronote_id': 6,
}
DATE_LIKE_RE = re.compile(r'^\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}$')
DATE_FORMATS = ('%d/%m/%Y', '%d/%m/%y', '%d-%m-%Y', '%d.%m.%Y', '%Y-%m-%d')


# ── Utilitaires ───────────────────────────────────────────────

def _fold(value):
    text = unicodedata.normalize('NFKD', str(value or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return ' '.join(text.casefold().split())


def _key(value):
    return re.sub(r'[^a-z0-9]+', '', _fold(value))


def _clean_cell(value):
    """Espaces retirés et guillemets Pronote (``\"\"\"...\"\"\"``) enlevés."""
    text = str(value or '').strip()
    while len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1].strip()
    return ' '.join(text.split())


def _looks_like_date(value):
    return bool(DATE_LIKE_RE.match(str(value or '').strip()))


def _to_iso_date(value):
    """Renvoie (date ISO AAAA-MM-JJ, valide). Vide reste vide et valide."""
    text = str(value or '').strip()
    if not text:
        return '', True
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat(), True
        except ValueError:
            continue
    return '', False


# ── Lecture ───────────────────────────────────────────────────

def _decode_bytes(raw):
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        try:
            return raw.decode('utf-16'), 'utf-16'
        except UnicodeDecodeError:
            pass
    if raw.startswith(b'\xef\xbb\xbf'):
        try:
            return raw.decode('utf-8-sig'), 'utf-8-sig'
        except UnicodeDecodeError:
            pass
    for encoding in ('utf-8', 'cp1252', 'latin-1'):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1', errors='replace'), 'latin-1'


def _detect_delimiter(text):
    lines = [line for line in text.splitlines() if line.strip()][:8]
    sample = '\n'.join(lines)
    best = None
    for delimiter in (';', '\t', ','):
        rows = [
            row for row in csv.reader(io.StringIO(sample), delimiter=delimiter)
            if any(cell.strip() for cell in row)
        ]
        if not rows:
            continue
        width = len(rows[0])
        stable = sum(1 for row in rows if len(row) == width)
        score = (1 if width > 1 else 0, stable, width)
        if best is None or score > best[0]:
            best = (score, delimiter)
    return best[1] if best else ','


def _read_rows(path):
    raw = Path(path).read_bytes()
    text, encoding = _decode_bytes(raw)
    delimiter = _detect_delimiter(text)
    parsed = [
        [_clean_cell(cell) for cell in row]
        for row in csv.reader(io.StringIO(text), delimiter=delimiter)
    ]
    rows = [row for row in parsed if any(cell for cell in row)]
    if not rows:
        raise ValueError(f'Fichier vide : {path}')
    return rows, encoding, delimiter


def _is_subheader(row, top):
    cells = [cell for cell in row if cell]
    if not cells or len(cells) > 4:
        return False
    keys = {_key(cell) for cell in cells}
    return keys <= SUBHEADER_KEYS and any(not cell for cell in top)


def _map_columns(top, sub=None):
    mapping = {}
    labels = {}
    previous_top = ''
    for index, cell in enumerate(top):
        if cell:
            previous_top = cell
        sub_name = sub[index] if sub and index < len(sub) else ''
        top_name = cell or (previous_top if sub_name else '')
        label = f'{top_name} {sub_name}'.strip() if sub_name else top_name
        field = COLUMN_BY_KEY.get(_key(label))
        if field is None and sub_name:
            field = COLUMN_BY_KEY.get(_key(sub_name))
        if field is None and top_name and top_name != label:
            field = COLUMN_BY_KEY.get(_key(top_name))
        if field and field not in mapping:
            mapping[field] = index
            labels[field] = label
    return mapping, labels


def _is_student_layout(category, mapping, cells):
    """Ligne d'élève ajoutée dans un export Personnels (disposition Eleves)."""
    if category != 'personnels':
        return False

    def value(field):
        index = mapping.get(field)
        if index is None or index >= len(cells):
            return ''
        return cells[index]

    sexe = _fold(value('nom'))
    civilite = value('civilite')
    return sexe in SEXE_VALUES and (_looks_like_date(civilite) or not civilite)


def _build_row(values, type_label, stats, category, student_layout=False):
    nom = _clean_cell(values.get('nom'))
    if not nom:
        stats['lignes_sans_nom'] += 1
        return None
    prenom = _clean_cell(values.get('prenom'))
    if not prenom:
        stats['prenoms_vides'] += 1
    if nom.startswith('_'):
        stats['noms_commencant_par_underscore'] += 1
    courriel = _clean_cell(values.get('courriel'))
    date_raw = _clean_cell(values.get('date_naissance'))
    date_iso, valid = _to_iso_date(date_raw)
    if date_raw and not valid:
        stats['dates_invalides'] += 1
    classe = _clean_cell(values.get('classe')) if type_label == TYPE_ELEVE else ''
    classe_date = False
    if type_label == TYPE_ELEVE and classe and _looks_like_date(classe):
        stats['classes_ressemblant_a_une_date'] += 1
        classe = ''
        classe_date = True
    note = ''
    if category == 'personnels' and not student_layout:
        note = _clean_cell(values.get('fonction'))
    return {
        'id': '',
        'nom': nom,
        'prenom': prenom,
        'courriel': courriel,
        'type': type_label,
        'classe': classe,
        'acces': 'aucun',
        'statut': 'actif',
        'telephone': '',
        'note': note,
        'pronote_id': _clean_cell(values.get('pronote_id')),
        'date_naissance': date_iso,
        '_source': category,
        '_student_layout': student_layout,
        '_classe_date': classe_date,
        '_date_invalide': bool(date_raw and not valid),
    }


def _convert_file(category, path):
    type_label = dict(CATEGORY_TYPES)[category]
    rows, encoding, delimiter = _read_rows(path)
    top = rows[0]
    sub = rows[1] if len(rows) > 1 and _is_subheader(rows[1], top) else None
    data_rows = rows[2:] if sub else rows[1:]
    mapping, labels = _map_columns(top, sub)
    if 'nom' not in mapping:
        raise ValueError(
            "Colonne « Nom » introuvable dans l'en-tête de "
            f'{Path(path).name} : ' + ', '.join(repr(cell) for cell in top if cell)
        )
    stats = {
        'categorie': category,
        'type': type_label,
        'fichier': Path(path).name,
        'encodage': encoding,
        'separateur': 'tabulation' if delimiter == '\t' else delimiter,
        'lignes_entete': 2 if sub else 1,
        'colonnes_entete': [cell for cell in top if cell],
        'colonnes_detectees': labels,
        'lignes_lues': len(data_rows),
        'lignes_sans_nom': 0,
        'prenoms_vides': 0,
        'noms_commencant_par_underscore': 0,
        'dates_invalides': 0,
        'classes_ressemblant_a_une_date': 0,
        'lignes_eleves_dans_personnels': 0,
    }

    converted = []
    for cells in data_rows:
        if _is_student_layout(category, mapping, cells):
            stats['lignes_eleves_dans_personnels'] += 1
            values = {
                field: (cells[index] if index < len(cells) else '')
                for field, index in ELEVE_LAYOUT.items()
            }
            row = _build_row(
                values, TYPE_ELEVE, stats, 'eleves', student_layout=True)
        else:
            values = {
                field: (cells[index] if index < len(cells) else '')
                for field, index in mapping.items()
            }
            row = _build_row(values, type_label, stats, category)
        if row is None:
            continue
        row['_source'] = category
        converted.append(row)
    return converted, stats


# ── Fusion et rapport ─────────────────────────────────────────

def _duplicate_counts(rows, key_function):
    counter = Counter(key_function(row) for row in rows)
    groups = sum(1 for count in counter.values() if count > 1)
    extra = sum(count - 1 for count in counter.values() if count > 1)
    return {'lignes_en_trop': extra, 'groupes': groups}


def _type_counts(rows):
    emails = Counter(
        _fold(row['courriel']) for row in rows if row['courriel'])
    shared_emails = {mail for mail, count in emails.items() if count > 1}
    return {
        'lignes': len(rows),
        'avec_pronote_id': sum(1 for row in rows if row['pronote_id']),
        'sans_pronote_id': sum(1 for row in rows if not row['pronote_id']),
        'avec_date_naissance': sum(
            1 for row in rows if row['date_naissance']),
        'avec_classe': sum(1 for row in rows if row['classe']),
        'classes_distinctes': len(
            {row['classe'] for row in rows if row['classe']}),
        'avec_courriel': sum(1 for row in rows if row['courriel']),
        'sans_courriel': sum(1 for row in rows if not row['courriel']),
        'avec_note': sum(1 for row in rows if row['note']),
        'lignes_courriel_partage': sum(
            1 for row in rows if _fold(row['courriel']) in shared_emails),
    }


def convert_files(sources):
    """Convertit les fichiers présents et renvoie (lignes, rapport chiffré).

    ``sources`` associe une catégorie (``eleves``, ``professeurs``,
    ``personnels``) à un chemin de fichier.
    """
    converted_by_category = {}
    files_report = {}
    for category, type_label in CATEGORY_TYPES:
        path = sources.get(category)
        if not path:
            continue
        rows, file_report = _convert_file(category, path)
        converted_by_category[category] = rows
        files_report[category] = file_report

    if not converted_by_category:
        raise ValueError('Aucun export fourni.')

    final_rows = []
    by_pronote_id = {}
    duplicates_pronote_id = 0
    conflict_pronote_id = 0
    personnels_eleves_doublons = 0

    for category, _type_label in CATEGORY_TYPES:
        for row in converted_by_category.get(category, []):
            pronote_id = row['pronote_id']
            if pronote_id:
                existing = by_pronote_id.get(pronote_id)
                if existing is not None:
                    same_person = (
                        existing['type'] == row['type']
                        and _fold(existing['nom']) == _fold(row['nom'])
                        and _fold(existing['prenom']) == _fold(row['prenom'])
                    )
                    if same_person:
                        duplicates_pronote_id += 1
                        if (row['_source'] == 'personnels'
                                and row['type'] == TYPE_ELEVE
                                and row['_student_layout']):
                            personnels_eleves_doublons += 1
                    else:
                        conflict_pronote_id += 1
                    continue
                by_pronote_id[pronote_id] = row
            final_rows.append(row)

    par_type = {}
    for _category, type_label in CATEGORY_TYPES:
        rows = [row for row in final_rows if row['type'] == type_label]
        par_type[type_label] = _type_counts(rows)

    all_emails = Counter(
        _fold(row['courriel']) for row in final_rows if row['courriel'])
    shared_email_lines = sum(
        count for count in all_emails.values() if count > 1)
    shared_email_groups = sum(
        1 for count in all_emails.values() if count > 1)
    name_groups = {}
    for row in final_rows:
        key = (_fold(row['nom']), _fold(row['prenom']))
        name_groups.setdefault(key, []).append(row)
    name_group_types = Counter()
    for group in name_groups.values():
        if len(group) > 1:
            label = ' / '.join(sorted({item['type'] for item in group}))
            name_group_types[label] += 1

    student_layout_rows = sum(
        item['lignes_eleves_dans_personnels']
        for item in files_report.values())
    anomalies = {
        'personnels_lignes_eleves': student_layout_rows,
        'personnels_lignes_eleves_doublons': personnels_eleves_doublons,
        'personnels_lignes_eleves_conservees': (
            student_layout_rows - personnels_eleves_doublons),
        # Compteurs sur les lignes du CSV final (après dédoublonnage).
        'classes_ressemblant_a_une_date': sum(
            1 for row in final_rows if row['_classe_date']),
        'dates_invalides': sum(
            1 for row in final_rows if row['_date_invalide']),
        'noms_commencant_par_underscore': sum(
            1 for row in final_rows if row['nom'].startswith('_')),
        'prenoms_vides': sum(
            1 for row in final_rows if not row['prenom']),
        'lignes_sans_nom': sum(
            item['lignes_sans_nom'] for item in files_report.values()),
    }
    report = {
        'total_lignes': len(final_rows),
        'par_type': par_type,
        'sans_pronote_id': sum(
            counts['sans_pronote_id'] for counts in par_type.values()),
        'doublons': {
            'pronote_id_lignes_ignorees': duplicates_pronote_id,
            'pronote_id_conflits': conflict_pronote_id,
            'nom_prenom': _duplicate_counts(
                final_rows,
                lambda row: (_fold(row['nom']), _fold(row['prenom']))),
            # Seulement quand la date de naissance est renseignée des deux côtés.
            'nom_prenom_date': _duplicate_counts(
                [row for row in final_rows if row['date_naissance']],
                lambda row: (
                    _fold(row['nom']), _fold(row['prenom']),
                    row['date_naissance'])),
            'nom_prenom_par_type': dict(sorted(name_group_types.items())),
            'courriel_partage': {
                'lignes': shared_email_lines,
                'groupes': shared_email_groups,
            },
        },
        'anomalies': anomalies,
        'fichiers': files_report,
        'colonnes_sortie': list(CSV_COLUMNS),
    }
    return final_rows, report


def write_csv(rows, path):
    target = Path(path)
    if target.parent and str(target.parent) not in ('', '.'):
        target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.writer(handle, delimiter=';', lineterminator='\r\n')
        writer.writerow(CSV_COLUMNS)
        for row in rows:
            writer.writerow([row.get(column, '') for column in CSV_COLUMNS])


def write_report(report, path):
    target = Path(path)
    if target.parent and str(target.parent) not in ('', '.'):
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8')


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Convertit les exports Pronote au format d'import de "
                    "l'Annuaire FabHome, sans rien importer.")
    for category, option, help_text in CATEGORY_OPTIONS:
        parser.add_argument(option, dest=category, help=help_text)
    parser.add_argument(
        '--out', required=True,
        help='CSV fusionné à écrire (colonnes Annuaire + pronote_id + '
             'date_naissance)')
    parser.add_argument(
        '--report', help='Rapport chiffré JSON à écrire (sans donnée nominative)')
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    sources = {
        category: getattr(args, category)
        for category, _type_label in CATEGORY_TYPES
        if getattr(args, category)
    }
    if not sources:
        parser.error(
            'Indiquer au moins un export (--eleves, --professeurs ou '
            '--personnels).')
    rows, report = convert_files(sources)
    write_csv(rows, args.out)
    if args.report:
        write_report(report, args.report)
    print(f"{report['total_lignes']} ligne(s) écrite(s) dans {args.out}")
    for type_label, counts in report['par_type'].items():
        print(
            f"- {type_label} : {counts['lignes']} "
            f"(pronote_id {counts['avec_pronote_id']}, "
            f"date {counts['avec_date_naissance']}, "
            f"classe {counts['avec_classe']}, "
            f"courriel {counts['avec_courriel']})")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
