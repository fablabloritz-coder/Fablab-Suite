"""
Fabtrack — Missions : gestion de tâches / missions du FabLab
Blueprint avec CRUD API + page kanban
"""

import math
import re
import csv
import io
import html
import sqlite3
from datetime import datetime

from flask import Blueprint, request, jsonify, render_template, Response
from fabsuite_core import oidc as oidc_core
from fabsuite_core.auth import admin_required
from fabsuite_core.poste import require_poste_ou_admin
from poste_personne import auteur_trace_comptoir as auteur_trace
from models import get_db
import annuaire_personnes
import utilisateur_actif

bp = Blueprint('missions', __name__, url_prefix='/missions')

STATUTS_VALIDES = ('a_faire', 'en_cours', 'termine')
HEX_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
DATE_ECHEANCE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _valider_date_echeance(value):
    """Valide une date d'echeance AAAA-MM-JJ ; renvoie (date, erreur)."""
    if value in (None, ''):
        return None, None
    if not isinstance(value, str):
        return None, "Date d'échéance invalide (format attendu : AAAA-MM-JJ)."
    texte = value.strip()
    if not DATE_ECHEANCE_RE.match(texte):
        return None, "Date d'échéance invalide (format attendu : AAAA-MM-JJ)."
    try:
        datetime.strptime(texte, '%Y-%m-%d')
    except ValueError:
        return None, "Date d'échéance invalide (format attendu : AAAA-MM-JJ)."
    return texte, None


def _parse_int(value, default, min_value=None, max_value=None):
    """Parse un entier avec bornes optionnelles."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    if min_value is not None:
        parsed = max(min_value, parsed)
    if max_value is not None:
        parsed = min(max_value, parsed)
    return parsed


def _normalize_request_token(value):
    """Jeton de soumission client : chaîne courte, ou None si absent."""
    if not isinstance(value, str):
        return None
    token = value.strip()
    if not token or len(token) > 128:
        return None
    return token


def _parse_color(value, default='#6b7280'):
    """Normalise une couleur hexadécimale #RRGGBB."""
    if not isinstance(value, str):
        return default
    color = value.strip()
    if not HEX_COLOR_RE.match(color):
        return default
    return color.lower()


def _normalize_category_id(value):
    """Retourne un category_id int valide ou None."""
    if value in (None, '', 0, '0'):
        return None
    try:
        cid = int(value)
    except (TypeError, ValueError):
        return None
    return cid if cid > 0 else None


def _parse_service_id(value):
    """Retourne (service_id, invalide) ; (None, False) = aucune dépendance.

    Un identifiant fourni mais non numérique est signalé comme invalide (400)
    au lieu d'effacer silencieusement le marqueur de la mission : une faute de
    frappe du client ne doit pas détruire une donnée.
    """
    if value in (None, '', 0, '0', False):
        return None, False
    try:
        sid = int(value)
    except (TypeError, ValueError):
        return None, True
    if sid <= 0:
        return None, True
    return sid, False


def _service_disponible(db, service_id, service_actuel=None):
    """Vrai si le service peut être affecté à une mission.

    Un service inactif reste accepté quand c'est déjà celui de la mission :
    désactiver un service ne doit pas casser l'édition des missions existantes
    ni effacer silencieusement leur marqueur.
    """
    if service_id is None:
        return True
    row = db.execute(
        'SELECT id, actif FROM mission_services WHERE id = ?', (service_id,)
    ).fetchone()
    if not row:
        return False
    return bool(row['actif']) or service_id == service_actuel


def _log_mission_event(db, mission_id, event_type, from_statut=None, to_statut=None):
    """Insère un événement de mission dans l'historique."""
    db.execute(
        '''INSERT INTO mission_events (mission_id, event_type, from_statut, to_statut)
           VALUES (?, ?, ?, ?)''',
        (mission_id, event_type, from_statut, to_statut),
    )


def _timeline_select_sql():
    """Extrait SQL réutilisable des dates de timeline et du service externe.

    `depend_service_externe` est un marqueur DÉRIVÉ de `service_id` : aucune
    colonne booléenne à maintenir, donc aucun état incohérent possible. Le
    kanban, l'historique et la fiche mission l'exposent sans requête
    supplémentaire ; les exports CSV/HTML/PDF gardent volontairement leur
    format actuel.
    """
    return '''
        (SELECT MIN(e.created_at)
         FROM mission_events e
         WHERE e.mission_id = m.id AND e.event_type = 'created') AS timeline_created_at,
        (SELECT MIN(e.created_at)
         FROM mission_events e
         WHERE e.mission_id = m.id AND e.to_statut = 'en_cours') AS timeline_started_at,
        (SELECT MAX(e.created_at)
         FROM mission_events e
         WHERE e.mission_id = m.id AND e.to_statut = 'termine') AS timeline_finished_at,
        CASE WHEN m.statut = 'termine' THEN COALESCE(
            (SELECT MAX(e.created_at)
             FROM mission_events e
             WHERE e.mission_id = m.id AND e.to_statut = 'termine'),
            m.updated_at,
            m.created_at
        ) END AS completed_at,
        CASE WHEN m.service_id IS NOT NULL THEN 1 ELSE 0 END AS depend_service_externe,
        (SELECT ms.nom FROM mission_services ms WHERE ms.id = m.service_id) AS service_nom,
        (SELECT ms.couleur FROM mission_services ms WHERE ms.id = m.service_id) AS service_couleur
    '''


def _last_step_select_sql():
    """Extrait SQL de la dernière étape (texte, date, auteur) et du nombre d'étapes.

    Le nom et l'image viennent du préparateur courant ; l'instantané enregistré
    sur l'étape sert de repli si le référentiel a changé ou si le préparateur
    n'existe plus. Les étapes antérieures à l'auteur restent à chaîne vide.
    """
    return '''
        (SELECT s.texte FROM mission_steps s WHERE s.mission_id = m.id
         ORDER BY datetime(s.created_at) DESC, s.id DESC LIMIT 1) AS derniere_etape_texte,
        (SELECT s.created_at FROM mission_steps s WHERE s.mission_id = m.id
         ORDER BY datetime(s.created_at) DESC, s.id DESC LIMIT 1) AS derniere_etape_at,
        (SELECT COALESCE(NULLIF(p.nom, ''), s.auteur_nom, '')
         FROM mission_steps s LEFT JOIN preparateurs p ON p.id = s.auteur_id
         WHERE s.mission_id = m.id
         ORDER BY datetime(s.created_at) DESC, s.id DESC LIMIT 1) AS derniere_etape_auteur_nom,
        (SELECT COALESCE(NULLIF(p.image_path, ''), s.auteur_image, '')
         FROM mission_steps s LEFT JOIN preparateurs p ON p.id = s.auteur_id
         WHERE s.mission_id = m.id
         ORDER BY datetime(s.created_at) DESC, s.id DESC LIMIT 1) AS derniere_etape_auteur_image,
        (SELECT COUNT(*) FROM mission_steps s WHERE s.mission_id = m.id) AS nb_etapes
    '''


def _step_select_sql():
    """Extrait SQL d'une étape avec son auteur lisible (référentiel puis instantané)."""
    return '''
        SELECT s.id, s.mission_id, s.texte, s.created_at, s.auteur_id,
               COALESCE(s.auteur_fiche_id, '') AS auteur_fiche_id,
               COALESCE(NULLIF(p.nom, ''), s.auteur_nom, '') AS auteur_nom,
               COALESCE(NULLIF(p.image_path, ''), s.auteur_image, '') AS auteur_image
        FROM mission_steps s
        LEFT JOIN preparateurs p ON p.id = s.auteur_id
    '''


def _resolve_step_author(db, value):
    """Résout l'auteur d'une nouvelle étape.

    Retourne ``(id, nom, image)`` ; ``(None, '', '')`` quand aucun utilisateur
    n'est fourni (compatibilité avec les appels historiques). Un identifiant
    fourni mais inconnu ou inactif lève ``ValueError`` : mieux vaut refuser que
    perdre l'information demandée.
    """
    if value in (None, '', 0, '0', False):
        return None, '', ''
    try:
        auteur_id = int(value)
    except (TypeError, ValueError):
        raise ValueError
    if auteur_id <= 0:
        raise ValueError
    row = db.execute(
        'SELECT id, nom, image_path FROM preparateurs WHERE id = ? AND actif = 1',
        (auteur_id,),
    ).fetchone()
    if not row:
        raise ValueError
    return row['id'], row['nom'] or '', row['image_path'] or ''


def _normalize_step_datetime(value):
    """Convertit 'YYYY-MM-DD[T ]HH:MM[:SS]' en 'YYYY-MM-DD HH:MM:SS' ; None si invalide."""
    if not isinstance(value, str):
        return None
    text = value.strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(text, fmt).strftime('%Y-%m-%d %H:%M:%S')
        except ValueError:
            continue
    return None


def _parse_epingle(value, default=0):
    """Normalise l'etat epingle (0/1) ; renvoie None si la valeur est invalide."""
    if value is None:
        return default
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return int(value)
        return None
    if isinstance(value, str):
        texte = value.strip().lower()
        if texte in ('1', 'true', 'on', 'oui'):
            return 1
        if texte in ('0', 'false', 'off', 'non', ''):
            return 0
    return None


def _contexte_impose_mission():
    """Personne imposée par le compte connecté ou la personne du poste."""
    try:
        contexte = utilisateur_actif.contexte_utilisateur_actif()
    except Exception:
        return None
    if not contexte.get('impose'):
        return None
    preparateur = contexte.get('preparateur') if isinstance(contexte.get('preparateur'), dict) else {}
    fiche = contexte.get('fiche') if isinstance(contexte.get('fiche'), dict) else {}
    try:
        preparateur_id = int(preparateur.get('id')) if preparateur.get('id') else None
    except (TypeError, ValueError):
        preparateur_id = None
    fiche_id = str(fiche.get('id') or '').strip()
    nom = str(
        fiche.get('libelle') or preparateur.get('nom')
        or (contexte.get('compte') or {}).get('nom') or ''
    ).strip()
    if not fiche_id and not preparateur_id:
        return None
    return {
        'fiche_id': fiche_id,
        'preparateur_id': preparateur_id,
        'nom': nom,
        'key': f'fiche:{fiche_id}' if fiche_id else f'preparateur:{preparateur_id}',
    }


def _resoudre_principal_mission(db, payload):
    impose = _contexte_impose_mission()
    if impose:
        return dict(impose), None
    data = payload or {}
    principal = data.get('preparateur_principal')
    if isinstance(principal, dict):
        fiche_id = principal.get('fiche_id') or principal.get('id') or ''
        preparateur_id = principal.get('preparateur_id') or ''
    else:
        fiche_id = data.get('preparateur_fiche_id') or ''
        preparateur_id = data.get('preparateur_id')
    if isinstance(preparateur_id, str) and preparateur_id.startswith('fiche:'):
        fiche_id = preparateur_id
        preparateur_id = ''
    fiche_id = str(fiche_id or '').strip()
    if fiche_id.startswith('fiche:'):
        fiche_id = fiche_id[len('fiche:'):]
    choix, erreur = annuaire_personnes.resoudre_choix(
        db, fiche_id=fiche_id, preparateur_id=preparateur_id
    )
    if erreur:
        return None, erreur
    if not choix:
        return {'fiche_id': '', 'preparateur_id': None, 'nom': '', 'key': ''}, None
    return {
        'fiche_id': choix.get('fiche_id') or '',
        'preparateur_id': choix.get('preparateur_id') or None,
        'nom': choix.get('libelle') or choix.get('nom') or '',
        'key': choix.get('key') or '',
    }, None


def _resoudre_extras_mission(db, payload, principal):
    data = payload or {}
    valeurs = data.get('preparateurs_supplementaires')
    if valeurs is None:
        valeurs = data.get('autres_preparateurs')
    fiches, erreur = annuaire_personnes.resoudre_supplementaires(
        valeurs, principal=principal, db=db
    )
    if erreur:
        return None, erreur
    return [
        {
            'fiche_id': f.get('fiche_id') or '',
            'preparateur_id': f.get('preparateur_id') or None,
            'nom': f.get('libelle') or f.get('nom') or '',
        }
        for f in fiches or ()
    ], None


def _replace_mission_preparateurs(db, mission_id, extras):
    db.execute('DELETE FROM mission_preparateurs WHERE mission_id = ?', (mission_id,))
    for ordre, extra in enumerate(extras or ()):
        db.execute(
            '''INSERT INTO mission_preparateurs
               (mission_id, ordre, fiche_id, preparateur_id, nom)
               VALUES (?, ?, ?, ?, ?)''',
            (
                mission_id, ordre, extra.get('fiche_id') or '',
                extra.get('preparateur_id') or None, extra.get('nom') or '',
            ),
        )


def _extras_par_mission(db, ids):
    ids = [int(i) for i in ids if i]
    resultat = {i: [] for i in ids}
    if not ids:
        return resultat
    marques = ','.join('?' * len(ids))
    for ligne in db.execute(
        f'''SELECT mission_id, ordre, fiche_id, preparateur_id, nom
            FROM mission_preparateurs
            WHERE mission_id IN ({marques})
            ORDER BY mission_id, ordre''',
        ids,
    ).fetchall():
        resultat.setdefault(ligne['mission_id'], []).append(dict(ligne))
    return resultat


def _mission_dict(row, db=None):
    """Mission publique : le jeton interne d'idempotence ne sort jamais."""
    data = dict(row)
    data.pop('request_token', None)
    if db is not None and data.get('id'):
        extras = _extras_par_mission(db, [data['id']]).get(data['id'], [])
        data['preparateurs_supplementaires'] = extras
        data['preparateurs_supplementaires_noms'] = [
            e.get('nom') or '' for e in extras if e.get('nom')
        ]
    return data


def _fetch_mission_with_timeline(db, mission_id):
    """Retourne une mission enrichie avec ses dates de timeline."""
    return db.execute(
        f'''
        SELECT m.*, mc.nom AS categorie_nom, mc.couleur AS categorie_couleur, {_timeline_select_sql()}
        FROM missions m
        LEFT JOIN mission_categories mc ON mc.id = m.category_id
        WHERE m.id = ?
        ''',
        (mission_id,),
    ).fetchone()


def _history_filter(query):
    """Clause WHERE + paramètres de l'historique, filtrés par recherche (titre, description, catégorie, étapes)."""
    where = "m.statut = 'termine'"
    params = []
    if query:
        like = '%' + query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where += (
            " AND (m.titre LIKE ? ESCAPE '\\' OR COALESCE(m.description, '') LIKE ? ESCAPE '\\'"
            " OR COALESCE(mc.nom, '') LIKE ? ESCAPE '\\'"
            " OR EXISTS (SELECT 1 FROM mission_steps s WHERE s.mission_id = m.id"
            " AND s.texte LIKE ? ESCAPE '\\'))"
        )
        params = [like, like, like, like]
    return where, params


def _fetch_completed_missions(db, query=''):
    """Retourne les missions terminées (tri récentes d'abord), filtrées par recherche optionnelle."""
    where, params = _history_filter(query)
    rows = [_mission_dict(r, db) for r in db.execute(
        f'''
        SELECT m.*, mc.nom AS categorie_nom, mc.couleur AS categorie_couleur, {_timeline_select_sql()}
        FROM missions m
        LEFT JOIN mission_categories mc ON mc.id = m.category_id
        WHERE {where}
        ORDER BY datetime(completed_at) DESC, m.id DESC
        ''',
        params,
    ).fetchall()]
    steps_by_mission = {}
    if rows:
        ids = [r['id'] for r in rows]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            marks = ','.join('?' * len(chunk))
            for s in db.execute(
                f'''{_step_select_sql()}
                    WHERE s.mission_id IN ({marks})
                    ORDER BY datetime(s.created_at) ASC, s.id ASC''',
                chunk,
            ).fetchall():
                steps_by_mission.setdefault(s['mission_id'], []).append(
                    (_fmt_dt(s['created_at']), s['texte'] or '', s['auteur_nom'] or ''))
    for r in rows:
        r['etapes'] = steps_by_mission.get(r['id'], [])
    return rows


def _fmt_dt(value):
    """Formate une date SQLite en rendu FR lisible."""
    if not value:
        return '—'
    normalized = value.replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(normalized, fmt).strftime('%d/%m/%Y %H:%M')
        except ValueError:
            continue
    return value


def _build_history_csv(rows, categories=None):
    """Construit le CSV export des missions terminées."""
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')

    # En-tête du fichier avec légende des catégories
    if categories:
        writer.writerow(['# LEGENDES CATEGORIES'])
        for cat in categories:
            desc = cat.get('description') or ''
            writer.writerow([f"# {cat['nom']}", desc])
        writer.writerow([])

    writer.writerow([
        'ID', 'Titre', 'Description', 'Categorie', 'Definition categorie',
        'Priorite', 'Creee le', 'Debut', 'Terminee le', 'Date creation', 'Etapes',
    ])

    cat_map = {c['nom']: c.get('description', '') for c in (categories or [])}
    prio_labels = {0: 'Normale', 1: 'Haute', 2: 'Urgente'}
    for r in rows:
        cat_nom = r['categorie_nom'] or ''
        writer.writerow([
            r['id'],
            r['titre'] or '',
            r['description'] or '',
            cat_nom,
            cat_map.get(cat_nom, ''),
            prio_labels.get(r['priorite'], str(r['priorite'])),
            _fmt_dt(r['timeline_created_at'] or r['created_at']),
            _fmt_dt(r['timeline_started_at']),
            _fmt_dt(r['timeline_finished_at'] or r['completed_at'] or r['updated_at']),
            _fmt_dt(r['date_creation']) if r.get('date_creation') else '—',
            ' | '.join(
                f'{d} — {auteur} : {t}' if auteur else f'{d} : {t}'
                for d, t, auteur in r.get('etapes', [])
            ),
        ])
    return output.getvalue()


def _build_history_html(rows, categories=None):
    """Construit un HTML autonome exportable/imprimable avec légende des catégories."""
    prio_labels = {0: 'Normale', 1: 'Haute', 2: 'Urgente'}
    prio_colors = {0: '#374151', 1: '#d97706', 2: '#dc2626'}
    cat_map = {}
    if categories:
        cat_map = {c['nom']: c for c in categories}

    tr_rows = []
    for r in rows:
        cat_nom = r['categorie_nom'] or ''
        cat_info = cat_map.get(cat_nom, {})
        cat_color = cat_info.get('couleur', '#6b7280')
        cat_cell = (
            f'<span style="display:inline-flex;align-items:center;gap:4px;">'
            f'<span style="width:9px;height:9px;border-radius:50%;background:{html.escape(cat_color)};flex-shrink:0;"></span>'
            f'{html.escape(cat_nom or "—")}'
            f'</span>'
        )
        prio = r['priorite']
        prio_label = prio_labels.get(prio, str(prio))
        prio_color = prio_colors.get(prio, '#374151')
        desc_cell = html.escape(r['description'] or '').replace('\n', '<br>')
        steps_cell = ''.join(
            f"<li><span style='color:#6b7280'>{html.escape(d)}</span> — "
            + (f"<strong>{html.escape(auteur)}</strong> : " if auteur else '')
            + f"{html.escape(t)}</li>"
            for d, t, auteur in r.get('etapes', [])
        )
        if steps_cell:
            steps_cell = f"<ul style='margin:4px 0 0;padding-left:16px;font-size:.85em'>{steps_cell}</ul>"
        tr_rows.append(
            '<tr>'
            f"<td style='color:#6b7280'>{int(r['id'])}</td>"
            f"<td><strong>{html.escape(r['titre'] or '')}</strong>" + (f"<br><small style='color:#6b7280'>{desc_cell}</small>" if desc_cell else '') + steps_cell + '</td>'
            f"<td>{cat_cell}</td>"
            f"<td style='color:{prio_color};font-weight:600'>{html.escape(prio_label)}</td>"
            f"<td>{html.escape(_fmt_dt(r['timeline_created_at'] or r['created_at']))}</td>"
            f"<td>{html.escape(_fmt_dt(r['timeline_started_at']))}</td>"
            f"<td>{html.escape(_fmt_dt(r['timeline_finished_at'] or r['completed_at'] or r['updated_at']))}</td>"
            f"<td>{html.escape(_fmt_dt(r['date_creation']) if r.get('date_creation') else '—')}</td>"
            '</tr>'
        )

    body_rows = ''.join(tr_rows) if tr_rows else '<tr><td colspan="8" style="text-align:center;color:#6b7280">Aucune mission terminée.</td></tr>'
    generated = datetime.now().strftime('%d/%m/%Y %H:%M')

    # Bloc légende des catégories
    legend_html = ''
    if categories:
        cat_items = ''.join(
            f'<li><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{html.escape(c["couleur"])};margin-right:6px;vertical-align:middle;"></span>'
            f'<strong>{html.escape(c["nom"])}</strong>'
            + (f' — <span style="color:#555">{html.escape(c["description"])}</span>' if c.get('description') else '')
            + '</li>'
            for c in categories
        )
        legend_html = f'<section class="legend"><h2>Légende des catégories</h2><ul>{cat_items}</ul></section>'

    return f'''<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <title>Export missions terminées</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #111; font-size: 14px; }}
    h1 {{ margin: 0 0 4px 0; font-size: 22px; }}
    h2 {{ font-size: 15px; margin: 0 0 8px 0; }}
    .meta {{ color: #555; margin-bottom: 20px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-bottom: 32px; }}
    th, td {{ border: 1px solid #ddd; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f4f6; font-weight: 700; }}
    tr:nth-child(even) td {{ background: #fafafa; }}
    .legend {{ background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 6px; padding: 12px 16px; margin-bottom: 24px; }}
    .legend ul {{ margin: 0; padding-left: 0; list-style: none; display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 6px; }}
    .legend li {{ font-size: 13px; }}
    @media print {{ .legend {{ break-inside: avoid; }} }}
  </style>
</head>
<body>
  <h1>Missions terminées</h1>
  <div class="meta">Généré le {generated} &nbsp;•&nbsp; Total&nbsp;: {len(rows)}</div>
  {legend_html}
  <table>
    <thead>
      <tr>
        <th>#</th><th>Titre / Description</th><th>Catégorie</th><th>Priorité</th><th>Créée</th><th>Début</th><th>Terminée</th><th>Date création</th>
      </tr>
    </thead>
    <tbody>{body_rows}</tbody>
  </table>
</body>
</html>'''


def _pdf_escape(text):
    return text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def _build_simple_pdf(lines):
    """Génère un PDF texte minimal (Helvetica) sans dépendance externe."""
    max_lines_per_page = 48
    pages = [lines[i:i + max_lines_per_page] for i in range(0, len(lines), max_lines_per_page)] or [[]]

    n_pages = len(pages)
    font_obj_id = 3 + (2 * n_pages)

    objects = []
    objects.append('<< /Type /Catalog /Pages 2 0 R >>')

    page_obj_ids = [3 + (i * 2) for i in range(n_pages)]
    kids = ' '.join(f'{pid} 0 R' for pid in page_obj_ids)
    objects.append(f'<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>')

    for i, page_lines in enumerate(pages):
        page_id = 3 + (i * 2)
        content_id = page_id + 1

        stream_lines = [
            'BT',
            '/F1 10 Tf',
            '50 790 Td',
        ]

        if not page_lines:
            stream_lines.append('(Aucune mission terminee.) Tj')
        else:
            first = True
            for ln in page_lines:
                safe = _pdf_escape(ln)
                if first:
                    stream_lines.append(f'({safe}) Tj')
                    first = False
                else:
                    stream_lines.append('0 -14 Td')
                    stream_lines.append(f'({safe}) Tj')
        stream_lines.append('ET')
        stream = '\n'.join(stream_lines)
        stream_bytes = stream.encode('latin-1', 'replace')

        page_obj = (
            '<< /Type /Page /Parent 2 0 R '
            '/MediaBox [0 0 595 842] '
            f'/Contents {content_id} 0 R '
            f'/Resources << /Font << /F1 {font_obj_id} 0 R >> >> >>'
        )
        content_obj = f'<< /Length {len(stream_bytes)} >>\nstream\n{stream}\nendstream'

        objects.append(page_obj)
        objects.append(content_obj)

    objects.append('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')

    pdf_parts = ['%PDF-1.4\n']
    offsets = [0]
    running = len(pdf_parts[0].encode('latin-1'))

    for idx, obj in enumerate(objects, start=1):
        obj_txt = f'{idx} 0 obj\n{obj}\nendobj\n'
        offsets.append(running)
        pdf_parts.append(obj_txt)
        running += len(obj_txt.encode('latin-1', 'replace'))

    xref_offset = running
    xref = [f'xref\n0 {len(objects) + 1}\n']
    xref.append('0000000000 65535 f \n')
    for off in offsets[1:]:
        xref.append(f'{off:010d} 00000 n \n')

    trailer = (
        'trailer\n'
        f'<< /Size {len(objects) + 1} /Root 1 0 R >>\n'
        'startxref\n'
        f'{xref_offset}\n'
        '%%EOF\n'
    )

    return ''.join(pdf_parts + xref + [trailer]).encode('latin-1', 'replace')


def _build_history_pdf(rows, categories=None):
    """Construit un PDF texte pour les missions terminées avec légende des catégories."""
    prio_labels = {0: 'Normale', 1: 'Haute', 2: 'Urgente'}
    cat_map = {c['nom']: c.get('description', '') for c in (categories or [])}
    lines = [
        'Export missions terminees',
        f"Genere le {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        f'Total: {len(rows)}',
        '',
    ]

    # Légende catégories
    if categories:
        lines.append('--- Categories ---')
        for cat in categories:
            desc = cat.get('description', '')
            lines.append(f"{cat['nom']}" + (f': {desc}' if desc else ''))
        lines.append('')

    lines.append('--- Missions ---')
    lines.append('')
    for r in rows:
        cat_nom = r['categorie_nom'] or '—'
        cat_def = cat_map.get(cat_nom, '')
        lines.append(f"[{r['id']}] {r['titre'] or ''}")
        if r['description']:
            lines.append(f"  Description: {r['description']}")
        lines.append(f"  Categorie: {cat_nom}" + (f' ({cat_def})' if cat_def else ''))
        lines.append(f"  Priorite: {prio_labels.get(r['priorite'], str(r['priorite']))}")
        lines.append(f"  Creee: {_fmt_dt(r['timeline_created_at'] or r['created_at'])}")
        lines.append(f"  Debut: {_fmt_dt(r['timeline_started_at'])}")
        lines.append(f"  Terminee: {_fmt_dt(r['timeline_finished_at'] or r['completed_at'] or r['updated_at'])}")
        lines.append(f"  Date creation: {_fmt_dt(r['date_creation']) if r.get('date_creation') else '—'}")
        etapes = r.get('etapes', [])
        if etapes:
            lines.append('  Etapes:')
            for d, t, auteur in etapes:
                if auteur:
                    # Le PDF minimal est encode en latin-1 : pas de tiret cadratin.
                    lines.append(f"    - {d} - {auteur} : {t}")
                else:
                    lines.append(f"    - {d} : {t}")
        lines.append('')

    return _build_simple_pdf(lines)


# ── Pages HTML ──

@bp.route('/')
def missions_index():
    """Page kanban des missions."""
    return render_template('missions/index.html', page='missions')


# ── API JSON ──

@bp.route('/api/list')
def api_list():
    """Liste toutes les missions."""
    db = get_db()
    try:
        rows = db.execute(
            f'''
            SELECT m.*, mc.nom AS categorie_nom, mc.couleur AS categorie_couleur, {_timeline_select_sql()},
                   {_last_step_select_sql()}
            FROM missions m
            LEFT JOIN mission_categories mc ON mc.id = m.category_id
            ORDER BY
                CASE m.statut
                    WHEN 'a_faire' THEN 0
                    WHEN 'en_cours' THEN 1
                    ELSE 2
                END,
                CASE
                    WHEN m.statut = 'termine' THEN datetime(completed_at)
                    ELSE NULL
                END DESC,
                m.priorite DESC,
                m.ordre,
                m.id
            '''
        ).fetchall()
        return jsonify({'success': True, 'data': [_mission_dict(r, db) for r in rows]})
    finally:
        db.close()


@bp.route('/api/categories')
def api_categories():
    """Liste les catégories de missions actives."""
    db = get_db()
    try:
        rows = db.execute(
            '''
            SELECT id, nom, couleur, ordre,
                   COALESCE(description, '') AS description
            FROM mission_categories
            WHERE actif = 1
            ORDER BY ordre, nom, id
            '''
        ).fetchall()
        return jsonify({'success': True, 'data': [dict(r) for r in rows]})
    finally:
        db.close()


@bp.route('/api/categories', methods=['POST'])
@admin_required
def api_create_category():
    """Crée une catégorie mission."""
    data = request.get_json() or {}
    nom = str(data.get('nom', '')).strip()
    couleur = _parse_color(data.get('couleur'), '#6b7280')
    description = str(data.get('description', '')).strip()

    if not nom:
        return jsonify({'success': False, 'error': 'Le nom est requis'}), 400

    db = get_db()
    try:
        max_ordre = db.execute(
            'SELECT COALESCE(MAX(ordre), 0) AS max_ordre FROM mission_categories'
        ).fetchone()
        ordre = int((max_ordre['max_ordre'] if max_ordre else 0) or 0) + 10
        cur = db.execute(
            '''INSERT INTO mission_categories (nom, couleur, description, ordre)
               VALUES (?, ?, ?, ?)''',
            (nom, couleur, description, ordre),
        )
        db.commit()
        created = db.execute(
            'SELECT id, nom, couleur, ordre, COALESCE(description,\'\') AS description FROM mission_categories WHERE id = ?',
            (cur.lastrowid,),
        ).fetchone()
        return jsonify({'success': True, 'data': dict(created)}), 201
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    finally:
        db.close()


@bp.route('/api/categories/<int:category_id>', methods=['PUT'])
@admin_required
def api_update_category(category_id):
    """Met à jour une catégorie mission."""
    data = request.get_json() or {}
    nom = str(data.get('nom', '')).strip()
    couleur = _parse_color(data.get('couleur'), '#6b7280')
    description = str(data.get('description', '')).strip()

    if not nom:
        return jsonify({'success': False, 'error': 'Le nom est requis'}), 400

    db = get_db()
    try:
        existing = db.execute(
            'SELECT id FROM mission_categories WHERE id = ? AND actif = 1',
            (category_id,),
        ).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Catégorie non trouvée'}), 404

        db.execute(
            '''UPDATE mission_categories
               SET nom = ?, couleur = ?, description = ?, updated_at = datetime('now','localtime')
               WHERE id = ?''',
            (nom, couleur, description, category_id),
        )
        db.commit()
        updated = db.execute(
            'SELECT id, nom, couleur, ordre, COALESCE(description,\'\') AS description FROM mission_categories WHERE id = ?',
            (category_id,),
        ).fetchone()
        return jsonify({'success': True, 'data': dict(updated)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    finally:
        db.close()


@bp.route('/api/categories/<int:category_id>', methods=['DELETE'])
@admin_required
def api_delete_category(category_id):
    """Désactive une catégorie mission et détache les missions associées."""
    db = get_db()
    try:
        existing = db.execute(
            'SELECT id FROM mission_categories WHERE id = ? AND actif = 1',
            (category_id,),
        ).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Catégorie non trouvée'}), 404

        db.execute('UPDATE missions SET category_id = NULL WHERE category_id = ?', (category_id,))
        db.execute(
            '''UPDATE mission_categories
               SET actif = 0, updated_at = datetime('now','localtime')
               WHERE id = ?''',
            (category_id,),
        )
        db.commit()
        return jsonify({'success': True})
    finally:
        db.close()


# ── Services externes (catalogue) ──

@bp.route('/api/services')
def api_services():
    """Liste les services externes (actifs par défaut)."""
    include_inactive = (request.args.get('include_inactive') or '').lower() in ('1', 'true', 'yes')
    db = get_db()
    try:
        where = '' if include_inactive else 'WHERE actif = 1'
        rows = db.execute(
            f'''
            SELECT id, nom, couleur, ordre, actif
            FROM mission_services
            {where}
            ORDER BY ordre, nom, id
            '''
        ).fetchall()
        return jsonify({'success': True, 'data': [dict(r) for r in rows]})
    finally:
        db.close()


@bp.route('/api/services', methods=['POST'])
@admin_required
def api_create_service():
    """Crée un service externe."""
    data = request.get_json() or {}
    nom = str(data.get('nom', '')).strip()
    couleur = _parse_color(data.get('couleur'), '#6b7280')

    if not nom:
        return jsonify({'success': False, 'error': 'Le nom est requis'}), 400

    db = get_db()
    try:
        max_ordre = db.execute(
            'SELECT COALESCE(MAX(ordre), 0) AS max_ordre FROM mission_services'
        ).fetchone()
        ordre = int((max_ordre['max_ordre'] if max_ordre else 0) or 0) + 10
        cur = db.execute(
            '''INSERT INTO mission_services (nom, couleur, ordre)
               VALUES (?, ?, ?)''',
            (nom, couleur, ordre),
        )
        db.commit()
        created = db.execute(
            'SELECT id, nom, couleur, ordre, actif FROM mission_services WHERE id = ?',
            (cur.lastrowid,),
        ).fetchone()
        return jsonify({'success': True, 'data': dict(created)}), 201
    except sqlite3.IntegrityError:
        db.rollback()
        return jsonify({'success': False, 'error': 'Ce service existe déjà'}), 400
    except Exception as e:
        db.rollback()
        return jsonify({'success': False, 'error': str(e)}), 400
    finally:
        db.close()


@bp.route('/api/services/<int:service_id>', methods=['PUT'])
@admin_required
def api_update_service(service_id):
    """Met à jour un service, y compris sa réactivation."""
    data = request.get_json() or {}

    db = get_db()
    try:
        existing = db.execute(
            'SELECT id, nom, couleur, actif FROM mission_services WHERE id = ?',
            (service_id,),
        ).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Service non trouvé'}), 404

        nom = str(data.get('nom', existing['nom'])).strip()
        if not nom:
            return jsonify({'success': False, 'error': 'Le nom est requis'}), 400
        couleur = _parse_color(data.get('couleur'), existing['couleur'] or '#6b7280')
        actif = 1 if data.get('actif', existing['actif']) in (1, True, '1', 'true', 'on') else 0

        db.execute(
            '''UPDATE mission_services
               SET nom = ?, couleur = ?, actif = ?, updated_at = datetime('now','localtime')
               WHERE id = ?''',
            (nom, couleur, actif, service_id),
        )
        db.commit()
        updated = db.execute(
            'SELECT id, nom, couleur, ordre, actif FROM mission_services WHERE id = ?',
            (service_id,),
        ).fetchone()
        return jsonify({'success': True, 'data': dict(updated)})
    except sqlite3.IntegrityError:
        db.rollback()
        return jsonify({'success': False, 'error': 'Ce service existe déjà'}), 400
    except Exception as e:
        db.rollback()
        return jsonify({'success': False, 'error': str(e)}), 400
    finally:
        db.close()


@bp.route('/api/services/<int:service_id>', methods=['DELETE'])
@admin_required
def api_delete_service(service_id):
    """Désactive un service externe.

    Contrairement aux catégories, les missions ne sont PAS détachées : le
    marqueur et le nom du service restent lisibles dans le kanban, l'historique
    et les widgets FabBoard. Le service disparaît seulement de la liste
    proposée à la saisie.
    """
    db = get_db()
    try:
        existing = db.execute(
            'SELECT id FROM mission_services WHERE id = ? AND actif = 1',
            (service_id,),
        ).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Service non trouvé'}), 404

        db.execute(
            '''UPDATE mission_services
               SET actif = 0, updated_at = datetime('now','localtime')
               WHERE id = ?''',
            (service_id,),
        )
        db.commit()
        return jsonify({'success': True})
    finally:
        db.close()


@bp.route('/api/history')
def api_history():
    """Historique paginé des missions terminées avec timeline."""
    page = _parse_int(request.args.get('page'), default=1, min_value=1)
    page_size = _parse_int(request.args.get('page_size'), default=10, min_value=1, max_value=50)
    query = (request.args.get('q') or '').strip()[:100]

    where, params = _history_filter(query)

    db = get_db()
    try:
        total_row = db.execute(
            f'''
            SELECT COUNT(*) AS cnt
            FROM missions m
            LEFT JOIN mission_categories mc ON mc.id = m.category_id
            WHERE {where}
            ''',
            params,
        ).fetchone()
        total = int(total_row['cnt']) if total_row else 0
        total_pages = max(1, math.ceil(total / page_size)) if total else 1
        if page > total_pages:
            page = total_pages

        offset = (page - 1) * page_size
        rows = db.execute(
            f'''
            SELECT m.*, mc.nom AS categorie_nom, mc.couleur AS categorie_couleur, {_timeline_select_sql()}
            FROM missions m
            LEFT JOIN mission_categories mc ON mc.id = m.category_id
            WHERE {where}
            ORDER BY datetime(completed_at) DESC, m.id DESC
            LIMIT ? OFFSET ?
            ''',
            params + [page_size, offset],
        ).fetchall()

        return jsonify({
            'success': True,
            'data': [_mission_dict(r, db) for r in rows],
            'pagination': {
                'page': page,
                'page_size': page_size,
                'total': total,
                'total_pages': total_pages,
            },
        })
    finally:
        db.close()


@bp.route('/api/history/export')
def api_history_export():
    """Exporte les missions terminées (csv|html|pdf), filtrées si ?q= est fourni."""
    export_format = (request.args.get('format') or 'csv').strip().lower()
    if export_format not in ('csv', 'html', 'pdf'):
        return jsonify({'success': False, 'error': 'Format invalide (csv|html|pdf)'}), 400
    query = (request.args.get('q') or '').strip()[:100]

    db = get_db()
    try:
        rows = _fetch_completed_missions(db, query)
        categories = [
            dict(r) for r in db.execute(
                "SELECT nom, couleur, COALESCE(description,'') AS description FROM mission_categories WHERE actif=1 ORDER BY ordre, nom"
            ).fetchall()
        ]
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')

        if export_format == 'csv':
            payload = _build_history_csv(rows, categories)
            filename = f'missions-terminees-{stamp}.csv'
            return Response(
                payload,
                mimetype='text/csv; charset=utf-8-sig',
                headers={'Content-Disposition': f'attachment; filename="{filename}"'},
            )

        if export_format == 'html':
            payload = _build_history_html(rows, categories)
            filename = f'missions-terminees-{stamp}.html'
            return Response(
                payload,
                mimetype='text/html; charset=utf-8',
                headers={'Content-Disposition': f'attachment; filename="{filename}"'},
            )

        payload = _build_history_pdf(rows, categories)
        filename = f'missions-terminees-{stamp}.pdf'
        return Response(
            payload,
            mimetype='application/pdf',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'},
        )
    finally:
        db.close()


@bp.route('/api/stats')
def api_stats():
    """Statistiques globales des missions."""
    db = get_db()
    try:
        # Totaux par statut
        statut_rows = db.execute(
            "SELECT statut, COUNT(*) AS cnt FROM missions GROUP BY statut"
        ).fetchall()
        by_statut = {r['statut']: r['cnt'] for r in statut_rows}

        # Totaux par priorité
        prio_rows = db.execute(
            "SELECT priorite, COUNT(*) AS cnt FROM missions GROUP BY priorite"
        ).fetchall()
        prio_labels = {0: 'normale', 1: 'haute', 2: 'urgente'}
        by_prio = {prio_labels.get(r['priorite'], str(r['priorite'])): r['cnt'] for r in prio_rows}

        # Totaux par catégorie (toutes missions)
        cat_rows = db.execute(
            '''
            SELECT mc.nom, mc.couleur, COALESCE(mc.description,'') AS description,
                   COUNT(m.id) AS total,
                   SUM(CASE WHEN m.statut='a_faire' THEN 1 ELSE 0 END) AS a_faire,
                   SUM(CASE WHEN m.statut='en_cours' THEN 1 ELSE 0 END) AS en_cours,
                   SUM(CASE WHEN m.statut='termine' THEN 1 ELSE 0 END) AS termine
            FROM mission_categories mc
            LEFT JOIN missions m ON m.category_id = mc.id
            WHERE mc.actif = 1
            GROUP BY mc.id
            ORDER BY mc.ordre, mc.nom
            '''
        ).fetchall()

        # Missions en retard (date_echeance dépassée, non terminées)
        overdue_count = db.execute(
            "SELECT COUNT(*) AS cnt FROM missions WHERE statut != 'termine' AND date_echeance IS NOT NULL AND date_echeance < date('now')"
        ).fetchone()['cnt']

        # Durée moyenne en jours (créée → terminée) sur les 30 dernières terminées
        avg_duration_row = db.execute(
            f'''
            SELECT AVG(
                julianday(COALESCE(
                    (SELECT MIN(e.created_at) FROM mission_events e
                     WHERE e.mission_id = m.id AND e.to_statut = 'termine'),
                    m.updated_at
                )) -
                julianday(COALESCE(
                    (SELECT MIN(e.created_at) FROM mission_events e
                     WHERE e.mission_id = m.id AND e.event_type = 'created'),
                    m.created_at
                ))
            ) AS avg_days
            FROM missions m
            WHERE m.statut = 'termine'
            ORDER BY m.id DESC
            LIMIT 30
            '''
        ).fetchone()
        avg_days = round(float(avg_duration_row['avg_days']), 1) if avg_duration_row and avg_duration_row['avg_days'] is not None else None

        total = sum(by_statut.values())

        return jsonify({
            'success': True,
            'data': {
                'total': total,
                'by_statut': by_statut,
                'by_prio': by_prio,
                'by_category': [dict(r) for r in cat_rows],
                'overdue': overdue_count,
                'avg_completion_days': avg_days,
            },
        })
    finally:
        db.close()


@bp.route('/api/create', methods=['POST'])
@require_poste_ou_admin
def api_create():
    """Crée une nouvelle mission."""
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'Payload JSON requis'}), 400
    titre_brut = data.get('titre')
    if not isinstance(titre_brut, str) or not titre_brut.strip():
        return jsonify({'success': False, 'error': "Le titre est requis"}), 400

    titre = titre_brut.strip()
    description = data.get('description', '')
    description = description.strip() if isinstance(description, str) else ''
    statut = data.get('statut', 'a_faire')
    priorite = _parse_int(data.get('priorite', 0), 0)
    ordre = _parse_int(data.get('ordre', 0), 0)
    epingle = _parse_epingle(data.get('epingle'), 0)
    category_id = _normalize_category_id(data.get('category_id'))
    service_id, service_invalide = _parse_service_id(data.get('service_id'))
    date_echeance, erreur_date = _valider_date_echeance(data.get('date_echeance'))
    request_token = _normalize_request_token(data.get('request_token'))

    if erreur_date:
        return jsonify({'success': False, 'error': erreur_date}), 400
    if statut not in STATUTS_VALIDES:
        return jsonify({'success': False, 'error': "Statut invalide"}), 400
    if priorite not in (0, 1, 2):
        return jsonify({'success': False, 'error': "Priorité invalide"}), 400
    if epingle is None:
        return jsonify({'success': False, 'error': "Valeur épingle invalide"}), 400
    if service_invalide:
        return jsonify({'success': False, 'error': 'Service invalide'}), 400

    db = get_db()
    try:
        if category_id is not None:
            cat = db.execute(
                'SELECT id FROM mission_categories WHERE id = ? AND actif = 1',
                (category_id,),
            ).fetchone()
            if not cat:
                return jsonify({'success': False, 'error': 'Catégorie invalide'}), 400

        if not _service_disponible(db, service_id):
            return jsonify({'success': False, 'error': 'Service invalide'}), 400

        principal, erreur_principal = _resoudre_principal_mission(db, data)
        if erreur_principal:
            return jsonify({'success': False, 'error': erreur_principal}), 400
        extras, erreur_extras = _resoudre_extras_mission(db, data, principal)
        if erreur_extras:
            return jsonify({'success': False, 'error': erreur_extras}), 400

        # Rejeu de la même soumission : renvoyer la mission déjà créée.
        if request_token:
            existing = db.execute(
                'SELECT id FROM missions WHERE request_token = ?',
                (request_token,),
            ).fetchone()
            if existing:
                mission = _fetch_mission_with_timeline(db, existing['id'])
                return jsonify({'success': True, 'data': _mission_dict(mission, db)}), 200

        try:
            c = db.execute(
                '''INSERT INTO missions (titre, description, category_id, service_id, statut, priorite, epingle, ordre, date_echeance, date_creation, request_token,
                                        preparateur_id, preparateur_fiche_id, preparateur_nom)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (
                    titre, description, category_id, service_id, statut, priorite, epingle, ordre, date_echeance,
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S'), request_token,
                    principal.get('preparateur_id'), principal.get('fiche_id') or '',
                    principal.get('nom') or '',
                )
            )
        except sqlite3.IntegrityError:
            # Deux envois concurrents du même jeton : le second récupère la
            # mission du premier au lieu de créer un doublon.
            db.rollback()
            existing = db.execute(
                'SELECT id FROM missions WHERE request_token = ?',
                (request_token,),
            ).fetchone()
            if not existing:
                raise
            mission = _fetch_mission_with_timeline(db, existing['id'])
            return jsonify({'success': True, 'data': _mission_dict(mission, db)}), 200
        mission_id = c.lastrowid
        _replace_mission_preparateurs(db, mission_id, extras)
        _log_mission_event(db, mission_id, 'created', None, 'a_faire')

        # Si la mission est créée directement avancée, journaliser la transition.
        if statut == 'en_cours':
            _log_mission_event(db, mission_id, 'status_changed', 'a_faire', 'en_cours')
        elif statut == 'termine':
            _log_mission_event(db, mission_id, 'status_changed', 'a_faire', 'en_cours')
            _log_mission_event(db, mission_id, 'status_changed', 'en_cours', 'termine')

        db.commit()
        mission = _fetch_mission_with_timeline(db, mission_id)
        return jsonify({'success': True, 'data': _mission_dict(mission, db)}), 201
    finally:
        db.close()


@bp.route('/api/<int:mission_id>', methods=['PUT'])
@require_poste_ou_admin
def api_update(mission_id):
    """Met à jour une mission."""
    data = request.get_json()
    if not isinstance(data, dict) or not data:
        return jsonify({'success': False, 'error': 'Payload JSON requis'}), 400

    db = get_db()
    try:
        existing = db.execute('SELECT * FROM missions WHERE id = ?', (mission_id,)).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Mission non trouvée'}), 404

        titre = data.get('titre', existing['titre'])
        titre = titre.strip() if isinstance(titre, str) else str(titre).strip()
        if not titre:
            return jsonify({'success': False, 'error': "Le titre est requis"}), 400

        description = data.get('description', existing['description'])
        description = description.strip() if isinstance(description, str) else ''
        statut = data.get('statut', existing['statut'])
        priorite = _parse_int(data.get('priorite', existing['priorite']), existing['priorite'])
        epingle = _parse_epingle(data.get('epingle', existing['epingle']), 0)
        ordre = _parse_int(data.get('ordre', existing['ordre']), existing['ordre'])
        category_id = _normalize_category_id(data.get('category_id', existing['category_id']))
        service_id, service_invalide = _parse_service_id(
            data.get('service_id', existing['service_id'])
        )
        if 'date_echeance' in data:
            date_echeance, erreur_date = _valider_date_echeance(data.get('date_echeance'))
        else:
            date_echeance, erreur_date = existing['date_echeance'], None

        if erreur_date:
            return jsonify({'success': False, 'error': erreur_date}), 400
        if statut not in STATUTS_VALIDES:
            return jsonify({'success': False, 'error': "Statut invalide"}), 400
        if priorite not in (0, 1, 2):
            return jsonify({'success': False, 'error': "Priorité invalide"}), 400
        if epingle is None:
            return jsonify({'success': False, 'error': "Valeur épingle invalide"}), 400
        if service_invalide:
            return jsonify({'success': False, 'error': 'Service invalide'}), 400

        if category_id is not None:
            cat = db.execute(
                'SELECT id FROM mission_categories WHERE id = ? AND actif = 1',
                (category_id,),
            ).fetchone()
            if not cat:
                return jsonify({'success': False, 'error': 'Catégorie invalide'}), 400

        if not _service_disponible(db, service_id, existing['service_id']):
            return jsonify({'success': False, 'error': 'Service invalide'}), 400

        champs_principal = (
            'preparateur_principal', 'preparateur_fiche_id', 'preparateur_id'
        )
        impose = _contexte_impose_mission()
        modifier_principal = impose is not None or any(k in data for k in champs_principal)
        if modifier_principal:
            principal, erreur_principal = _resoudre_principal_mission(db, data)
            if erreur_principal:
                return jsonify({'success': False, 'error': erreur_principal}), 400
            prep_id = principal.get('preparateur_id')
            prep_fiche_id = principal.get('fiche_id') or ''
            prep_nom = principal.get('nom') or ''
        else:
            principal = {
                'preparateur_id': existing['preparateur_id'],
                'fiche_id': existing['preparateur_fiche_id'] if 'preparateur_fiche_id' in existing.keys() else '',
                'nom': existing['preparateur_nom'] if 'preparateur_nom' in existing.keys() else '',
            }
            prep_id = principal.get('preparateur_id')
            prep_fiche_id = principal.get('fiche_id') or ''
            prep_nom = principal.get('nom') or ''
        modifier_extras = (
            'preparateurs_supplementaires' in data or 'autres_preparateurs' in data
        )
        extras = []
        if modifier_extras:
            extras, erreur_extras = _resoudre_extras_mission(db, data, principal)
            if erreur_extras:
                return jsonify({'success': False, 'error': erreur_extras}), 400

        old_statut = existing['statut']

        db.execute(
            '''UPDATE missions
               SET titre = ?, description = ?, category_id = ?, service_id = ?, statut = ?, priorite = ?, epingle = ?, ordre = ?,
                   date_echeance = ?, preparateur_id = ?, preparateur_fiche_id = ?, preparateur_nom = ?,
                   updated_at = datetime('now','localtime')
               WHERE id = ?''',
            (titre, description, category_id, service_id, statut, priorite, epingle, ordre, date_echeance,
             prep_id, prep_fiche_id, prep_nom, mission_id)
        )
        if modifier_extras:
            _replace_mission_preparateurs(db, mission_id, extras)

        if old_statut != statut:
            _log_mission_event(db, mission_id, 'status_changed', old_statut, statut)

        db.commit()
        mission = _fetch_mission_with_timeline(db, mission_id)
        return jsonify({'success': True, 'data': _mission_dict(mission, db)})
    finally:
        db.close()


@bp.route('/api/<int:mission_id>/epingle', methods=['POST'])
@require_poste_ou_admin
def api_epingle(mission_id):
    """Epingle ou desepingle une mission (ecriture reversible).

    Sans champ `epingle` dans le corps, l'etat courant est inverse ; avec
    `epingle` (0/1, booleen), l'etat est fixe a la valeur demandee.
    """
    data = request.get_json(silent=True) or {}
    db = get_db()
    try:
        existing = db.execute(
            'SELECT id, epingle FROM missions WHERE id = ?', (mission_id,)
        ).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Mission non trouvée'}), 404

        if 'epingle' in data:
            epingle = _parse_epingle(data.get('epingle'), 0)
            if epingle is None:
                return jsonify({'success': False, 'error': "Valeur épingle invalide"}), 400
        else:
            epingle = 0 if int(existing['epingle'] or 0) else 1

        db.execute(
            "UPDATE missions SET epingle = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (epingle, mission_id),
        )
        db.commit()
        mission = _fetch_mission_with_timeline(db, mission_id)
        return jsonify({'success': True, 'data': _mission_dict(mission, db)})
    finally:
        db.close()


@bp.route('/api/<int:mission_id>/steps')
def api_steps_list(mission_id):
    """Liste les étapes d'une mission (ordre chronologique)."""
    db = get_db()
    try:
        if not db.execute('SELECT id FROM missions WHERE id = ?', (mission_id,)).fetchone():
            return jsonify({'success': False, 'error': 'Mission non trouvée'}), 404
        rows = db.execute(
            f'''{_step_select_sql()}
               WHERE s.mission_id = ? ORDER BY datetime(s.created_at), s.id''',
            (mission_id,),
        ).fetchall()
        return jsonify({'success': True, 'data': [dict(r) for r in rows]})
    finally:
        db.close()


@bp.route('/api/<int:mission_id>/steps', methods=['POST'])
@require_poste_ou_admin
def api_steps_create(mission_id):
    """Ajoute une étape ; la date/heure est automatique sauf si fournie."""
    data = request.get_json(silent=True) or {}
    texte = str(data.get('texte', '')).strip()
    if not texte:
        return jsonify({'success': False, 'error': "Le texte de l'étape est requis"}), 400
    if len(texte) > 500:
        return jsonify({'success': False, 'error': "Texte trop long (500 caractères max)"}), 400

    created_at = None
    if data.get('created_at'):
        created_at = _normalize_step_datetime(data.get('created_at'))
        if not created_at:
            return jsonify({'success': False, 'error': 'Date invalide'}), 400

    db = get_db()
    try:
        if not db.execute('SELECT id FROM missions WHERE id = ?', (mission_id,)).fetchone():
            return jsonify({'success': False, 'error': 'Mission non trouvée'}), 404
        trace = auteur_trace()
        actif = utilisateur_actif.contexte_utilisateur_actif()
        auteur_fiche_id = ''
        if actif.get('impose'):
            # Compte connecté ou personne du poste : la personne imposée signe
            # l'étape. La fiche Annuaire reste enregistrée même sans préparateur local.
            fiche = actif.get('fiche') if isinstance(actif.get('fiche'), dict) else {}
            auteur_fiche_id = str(fiche.get('id') or '').strip()
            preparateur = actif.get('preparateur') if isinstance(actif.get('preparateur'), dict) else {}
            if preparateur.get('id'):
                try:
                    auteur_id, auteur_nom, auteur_image = _resolve_step_author(
                        db, preparateur.get('id')
                    )
                except ValueError:
                    auteur_id, auteur_nom, auteur_image = (
                        None, (fiche.get('libelle') or trace.get('nom') or '').strip(), ''
                    )
            else:
                auteur_id = None
                auteur_nom = (fiche.get('libelle') or trace.get('nom') or '').strip()
                auteur_image = ''
        elif oidc_core.configuration_depuis_env() is not None:
            # SSO configuré : la session dit qui agit (compte Keycloak ou
            # personne déclarée sur un poste). Sans fiche reliée, le choix
            # manuel reste un secours provisoire accepté s'il est fourni.
            auteur_id = None
            auteur_nom = (trace.get('nom') or '').strip()
            auteur_image = ''
            if (
                actif.get('etat') == 'non_rattache'
                and data.get('auteur_id') not in (None, '', 0, '0', False)
            ):
                try:
                    auteur_id, auteur_nom, auteur_image = _resolve_step_author(
                        db, data.get('auteur_id')
                    )
                except ValueError:
                    auteur_id, auteur_nom, auteur_image = (
                        None, (trace.get('nom') or '').strip(), ''
                    )
        else:
            try:
                auteur_id, auteur_nom, auteur_image = _resolve_step_author(db, data.get('auteur_id'))
            except ValueError:
                return jsonify({'success': False, 'error': 'Utilisateur inconnu'}), 400

        if not auteur_fiche_id and data.get('auteur_fiche_id'):
            fiche_id = str(data.get('auteur_fiche_id') or '').strip()
            if fiche_id.startswith('fiche:'):
                fiche_id = fiche_id[len('fiche:'):]
            choix, erreur = annuaire_personnes.resoudre_choix(db, fiche_id=fiche_id)
            if erreur or not choix:
                return jsonify({'success': False, 'error': 'Utilisateur inconnu'}), 400
            auteur_fiche_id = choix.get('fiche_id') or ''
            if not auteur_id:
                auteur_id = choix.get('preparateur_id') or None
                auteur_nom = choix.get('libelle') or choix.get('nom') or auteur_nom

        if created_at:
            cur = db.execute(
                '''INSERT INTO mission_steps
                   (mission_id, texte, created_at, auteur_id, auteur_fiche_id, auteur_nom, auteur_image,
                    identite_cle, identite_nom, poste_id, poste_nom)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (mission_id, texte, created_at, auteur_id, auteur_fiche_id, auteur_nom, auteur_image,
                 trace['cle'], trace['nom'], trace['poste_id'], trace['poste_nom']),
            )
        else:
            cur = db.execute(
                '''INSERT INTO mission_steps
                   (mission_id, texte, auteur_id, auteur_fiche_id, auteur_nom, auteur_image,
                    identite_cle, identite_nom, poste_id, poste_nom)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (mission_id, texte, auteur_id, auteur_fiche_id, auteur_nom, auteur_image,
                 trace['cle'], trace['nom'], trace['poste_id'], trace['poste_nom']),
            )
        db.commit()
        row = db.execute(
            f'{_step_select_sql()} WHERE s.id = ?',
            (cur.lastrowid,),
        ).fetchone()
        return jsonify({'success': True, 'data': dict(row)}), 201
    finally:
        db.close()


@bp.route('/api/steps/<int:step_id>', methods=['PUT'])
@require_poste_ou_admin
def api_steps_update(step_id):
    """Modifie le texte et/ou la date d'une étape."""
    data = request.get_json(silent=True) or {}
    db = get_db()
    try:
        existing = db.execute('SELECT * FROM mission_steps WHERE id = ?', (step_id,)).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Étape non trouvée'}), 404

        texte = existing['texte']
        if 'texte' in data:
            texte = str(data.get('texte', '')).strip()
            if not texte:
                return jsonify({'success': False, 'error': "Le texte de l'étape est requis"}), 400
            if len(texte) > 500:
                return jsonify({'success': False, 'error': "Texte trop long (500 caractères max)"}), 400

        created_at = existing['created_at']
        if 'created_at' in data:
            created_at = _normalize_step_datetime(data.get('created_at'))
            if not created_at:
                return jsonify({'success': False, 'error': 'Date invalide'}), 400

        trace = auteur_trace()
        db.execute(
            'UPDATE mission_steps SET texte = ?, created_at = ?, '
            'identite_cle = ?, identite_nom = ?, poste_id = ?, poste_nom = ? '
            'WHERE id = ?',
            (texte, created_at, trace['cle'], trace['nom'],
             trace['poste_id'], trace['poste_nom'], step_id),
        )
        db.commit()
        row = db.execute(
            f'{_step_select_sql()} WHERE s.id = ?',
            (step_id,),
        ).fetchone()
        return jsonify({'success': True, 'data': dict(row)})
    finally:
        db.close()


@bp.route('/api/steps/<int:step_id>', methods=['DELETE'])
@admin_required
def api_steps_delete(step_id):
    """Supprime une étape."""
    db = get_db()
    try:
        if not db.execute('SELECT id FROM mission_steps WHERE id = ?', (step_id,)).fetchone():
            return jsonify({'success': False, 'error': 'Étape non trouvée'}), 404
        db.execute('DELETE FROM mission_steps WHERE id = ?', (step_id,))
        db.commit()
        return jsonify({'success': True})
    finally:
        db.close()


@bp.route('/api/<int:mission_id>', methods=['DELETE'])
@admin_required
def api_delete(mission_id):
    """Supprime une mission."""
    db = get_db()
    try:
        existing = db.execute('SELECT id FROM missions WHERE id = ?', (mission_id,)).fetchone()
        if not existing:
            return jsonify({'success': False, 'error': 'Mission non trouvée'}), 404
        db.execute('DELETE FROM missions WHERE id = ?', (mission_id,))
        db.commit()
        return jsonify({'success': True})
    finally:
        db.close()
