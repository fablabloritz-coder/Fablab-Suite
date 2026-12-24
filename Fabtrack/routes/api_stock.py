"""Routes du module Stock — CRUD articles, mouvements, catégories, fournisseurs, inventaire."""

import logging
import math
import sqlite3
from datetime import datetime

from flask import Blueprint, request, jsonify, render_template, redirect, url_for, flash
from fabsuite_core.auth import admin_required
from fabsuite_core.poste import require_poste_ou_admin
from poste_personne import auteur_trace_comptoir as auteur_trace
from models import get_db
from stock_logic import (
    CANONICAL_UNITS,
    CANONICAL_UNIT_NAMES,
    classify_stock_status,
    entry_quantity_in_unit,
    estimated_boards,
    estimated_spools,
    is_stock_alert,
    normalize_unit,
)

logger = logging.getLogger(__name__)
bp = Blueprint('stock', __name__, url_prefix='/stock')


def _rows_to_list(rows):
    return [dict(r) for r in rows]


def _now_local():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _auteur_identite(fallback=''):
    """Clé stable et nom de l'auteur (session admin ou personne du poste)."""
    try:
        trace = auteur_trace() or {}
        cle = (trace.get('cle') or '').strip()
        nom = (trace.get('nom') or '').strip()
        if cle or nom:
            return cle, nom or (fallback or '').strip()
    except Exception:
        logger.exception("Lecture de l'auteur impossible")
    return '', (fallback or '').strip()


def _auteur_nom(fallback=''):
    """Nom de l'auteur connecté (session admin ou personne du poste)."""
    return _auteur_identite(fallback)[1]


def _json_error(message, status=400):
    return jsonify({'success': False, 'error': message}), status


def _canonical_units_payload():
    return [
        {'id': index, 'nom': nom, 'symbole': symbole,
         'famille': famille, 'ordre': ordre}
        for index, (nom, symbole, famille, ordre) in enumerate(CANONICAL_UNITS, start=1)
    ]


def _parse_id(raw, label='Identifiant'):
    if raw is None or (isinstance(raw, str) and raw.strip() == ''):
        return None, None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None, f'{label} invalide'
    if value <= 0:
        return None, f'{label} invalide'
    return value, None


def _parse_number(raw, label, *, non_negative=False, positive=False):
    if raw is None or (isinstance(raw, str) and raw.strip() == ''):
        return None, None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, f'{label} : valeur numérique invalide'
    if not math.isfinite(value):
        return None, f'{label} : valeur numérique invalide'
    if positive and value <= 0:
        return None, f'{label} doit être supérieure à 0'
    if non_negative and value < 0:
        return None, f'{label} ne peut pas être négative'
    return value, None


def _parse_materiau_ids(data, is_json):
    """Normalise une liste d'IDs matériaux depuis JSON ou formulaire."""
    raw_values = []
    if is_json:
        raw = data.get('materiau_ids', [])
        if isinstance(raw, list):
            raw_values = raw
        elif isinstance(raw, str):
            raw_values = [v.strip() for v in raw.split(',') if v.strip()]
        elif raw is not None:
            raw_values = [raw]
    else:
        if hasattr(data, 'getlist'):
            raw_values = data.getlist('materiau_ids')
        else:
            raw = data.get('materiau_ids')
            raw_values = [raw] if raw is not None else []

    out = []
    seen = set()
    for val in raw_values:
        try:
            mid = int(val)
        except (TypeError, ValueError):
            continue
        if mid <= 0 or mid in seen:
            continue
        seen.add(mid)
        out.append(mid)
    return out


def _sync_fournisseur_materiaux(db, fourn_id, materiau_ids):
    """Synchronise les matériaux fournis par un fournisseur."""
    db.execute('DELETE FROM stock_fournisseur_materiaux WHERE fournisseur_id=?', (fourn_id,))
    if not materiau_ids:
        return

    placeholders = ','.join('?' for _ in materiau_ids)
    rows = db.execute(
        f'SELECT id FROM materiaux WHERE actif=1 AND id IN ({placeholders})',
        tuple(materiau_ids)
    ).fetchall()
    valid_ids = [int(r['id']) for r in rows]

    for mid in valid_ids:
        db.execute(
            'INSERT OR IGNORE INTO stock_fournisseur_materiaux (fournisseur_id, materiau_id) VALUES (?,?)',
            (fourn_id, mid)
        )


def _field_value(data, key, existing, default=None):
    if key in data:
        return data.get(key)
    if existing is not None and key in existing.keys():
        return existing[key]
    return default


def _prepare_article_stock_values(data, db, existing=None, article_id=None, is_create=False):
    """Valide et normalise un article ; aucune conversion implicite.

    Les quantités et seuils sont toujours dans l'unité canonique de l'article
    (celle du matériau quand il est relié). La saisie en planches/panneaux ou
    en bobines n'est acceptée qu'avec un ``saisie_mode`` explicite.
    Retourne (valeurs, (message, code)) — valeurs vaut None en cas d'erreur.
    """
    def err(message, code=400):
        return None, (message, code)

    if str(data.get('threshold_unit_mode') or '').strip():
        return err(
            "La conversion implicite des seuils (threshold_unit_mode) n'est plus "
            "acceptée : saisissez chaque seuil dans l'unité de l'article."
        )

    nom_raw = _field_value(data, 'nom', existing, '')
    nom = (str(nom_raw) if nom_raw is not None else '').strip()
    if not nom:
        return err('Nom requis')

    def _id(key, label, default=None):
        raw = _field_value(data, key, existing, default)
        return _parse_id(raw, label)

    materiau_id, error = _id('materiau_id', 'Matériau')
    if error:
        return err(error, 400)
    categorie_id, error = _id('categorie_id', 'Catégorie')
    if error:
        return err(error, 400)
    fournisseur_id, error = _id('fournisseur_id', 'Fournisseur')
    if error:
        return err(error, 400)

    material_row = None
    if materiau_id:
        material_row = db.execute(
            'SELECT id, nom, unite FROM materiaux WHERE id=?', (materiau_id,)
        ).fetchone()
        if not material_row:
            return err('Matériau introuvable', 400)
    if categorie_id:
        if not db.execute(
            'SELECT id FROM types_activite WHERE id=?', (categorie_id,)
        ).fetchone():
            return err('Catégorie introuvable', 400)
    if fournisseur_id:
        if not db.execute(
            'SELECT id FROM stock_fournisseurs WHERE id=?', (fournisseur_id,)
        ).fetchone():
            return err('Fournisseur introuvable', 400)

    unite_raw = _field_value(data, 'unite', existing, None)
    if material_row is not None:
        target = normalize_unit(material_row['unite'])
        if target not in CANONICAL_UNIT_NAMES:
            return err(
                f"L'unité du matériau « {material_row['nom']} » ({material_row['unite']}) "
                "n'est pas prise en charge. Utilisez g, m², feuilles ou pièces."
            )
        if unite_raw not in (None, ''):
            provided = normalize_unit(unite_raw)
            if provided not in CANONICAL_UNIT_NAMES:
                return err(
                    "Unité invalide : utilisez g, m², feuilles ou pièces."
                )
            if provided != target:
                return err(
                    f"Un article relié au matériau « {material_row['nom']} » doit "
                    f"être suivi en {target} (unité du matériau)."
                )
        unite = target
    else:
        if unite_raw in (None, ''):
            unite = normalize_unit(existing['unite']) if existing is not None else 'pièces'
        else:
            unite = normalize_unit(unite_raw)
        if unite not in CANONICAL_UNIT_NAMES:
            return err(
                "Unité invalide : utilisez g, m², feuilles ou pièces."
            )

    if existing is not None:
        old_unit = normalize_unit(existing.get('unite'))
        old_material = existing.get('materiau_id')
        has_movements = bool(db.execute(
            'SELECT 1 FROM stock_mouvements WHERE article_id=? LIMIT 1',
            (article_id,),
        ).fetchone())
        has_values = has_movements or any(
            existing.get(key) not in (None, '', 0)
            for key in ('quantite_actuelle', 'quantite_minimum',
                        'quantite_maximum', 'prix_unitaire')
        )
        if unite != old_unit and has_values:
            return err(
                "Changer l'unité d'un article qui a déjà un stock, des seuils, "
                "un prix ou des mouvements réinterpréterait les valeurs. "
                "Créez un nouvel article pour cette unité."
            )
        if materiau_id != old_material and has_values:
            return err(
                "Changer le matériau d'un article qui a déjà un stock, des seuils, "
                "un prix ou des mouvements est interdit. Créez un nouvel article "
                "pour ce matériau."
            )

    if materiau_id:
        duplicate = db.execute(
            '''SELECT id, nom FROM stock_articles
               WHERE actif=1 AND materiau_id=? AND id<>?''',
            (materiau_id, article_id or 0),
        ).fetchone()
        if duplicate:
            return err(
                "Un article de stock existe déjà pour ce matériau "
                f"(« {duplicate['nom']} »). Un seul suivi par matériau est autorisé.",
                409,
            )

    longueur_raw = _field_value(data, 'longueur_cm', existing, None)
    largeur_raw = _field_value(data, 'largeur_cm', existing, None)
    poids_bobine_raw = _field_value(data, 'poids_bobine_g', existing, None)
    minimum_raw = _field_value(data, 'quantite_minimum', existing, None)
    maximum_raw = _field_value(data, 'quantite_maximum', existing, None)
    prix_raw = _field_value(data, 'prix_unitaire', existing, None)

    longueur_cm, error = _parse_number(longueur_raw, 'Longueur (cm)', positive=True)
    if error:
        return err(error)
    largeur_cm, error = _parse_number(largeur_raw, 'Largeur (cm)', positive=True)
    if error:
        return err(error)
    poids_bobine_g, error = _parse_number(
        poids_bobine_raw, "Poids d'une bobine (g)", positive=True
    )
    if error:
        return err(error)
    quantite_minimum, error = _parse_number(
        minimum_raw, 'Seuil minimum', non_negative=True
    )
    if error:
        return err(error)
    quantite_maximum, error = _parse_number(
        maximum_raw, 'Maximum', non_negative=True
    )
    if error:
        return err(error)
    if (quantite_minimum is not None and quantite_maximum is not None
            and quantite_maximum < quantite_minimum):
        return err('Le maximum doit être supérieur ou égal au seuil minimum')
    prix_unitaire, error = _parse_number(
        prix_raw, 'Prix unitaire', non_negative=True
    )
    if error:
        return err(error)

    mode = str(data.get('saisie_mode') or 'quantite').strip().lower()
    if is_create:
        if mode in ('planche', 'planches', 'panneau', 'panneaux',
                    'surface_planches', 'bobine', 'bobines', 'bobine_g'):
            quantite_actuelle, mode_error = entry_quantity_in_unit(
                data, unite,
                longueur_cm=longueur_cm,
                largeur_cm=largeur_cm,
                poids_bobine_g=poids_bobine_g,
            )
            if mode_error:
                return err(mode_error)
            quantite_actuelle = round(quantite_actuelle, 6)
        elif mode in ('', 'quantite', 'quantité', 'unite', 'unité', 'unité_de_calcul'):
            raw_q = _field_value(data, 'quantite_actuelle', existing, 0)
            if raw_q is None or raw_q == '':
                raw_q = 0
            quantite_actuelle, error = _parse_number(
                raw_q, 'Quantité initiale', non_negative=True
            )
            if error:
                return err(error)
            quantite_actuelle = quantite_actuelle or 0.0
        else:
            return err(f'Mode de saisie inconnu : {mode}')
    else:
        if mode not in ('', 'quantite', 'quantité', 'unite', 'unité', 'unité_de_calcul'):
            return err(
                'La saisie en planches ou en bobines se fait sur un mouvement de stock.'
            )
        quantite_actuelle = (float(existing['quantite_actuelle'])
                             if existing is not None else 0.0)

    emplacement = _field_value(data, 'emplacement', existing, '')
    description = _field_value(data, 'description', existing, '')

    return {
        'nom': nom,
        'materiau_id': materiau_id,
        'categorie_id': categorie_id,
        'fournisseur_id': fournisseur_id,
        'unite': unite,
        'longueur_cm': longueur_cm,
        'largeur_cm': largeur_cm,
        'poids_bobine_g': poids_bobine_g,
        'quantite_actuelle': quantite_actuelle,
        'quantite_minimum': quantite_minimum,
        'quantite_maximum': quantite_maximum,
        'prix_unitaire': prix_unitaire,
        'emplacement': (str(emplacement) if emplacement is not None else '').strip(),
        'description': (str(description) if description is not None else '').strip(),
    }, None


def _enrich_article(row):
    item = dict(row)
    item['statut'] = classify_stock_status(
        item.get('quantite_actuelle'), item.get('quantite_minimum')
    )
    item['alerte'] = item['statut'] != 'ok'
    item['equivalent_planches'] = estimated_boards(
        item.get('quantite_actuelle'), item.get('longueur_cm'), item.get('largeur_cm')
    )
    item['equivalent_bobines'] = estimated_spools(
        item.get('quantite_actuelle'), item.get('poids_bobine_g')
    )
    return item


def _ensure_stock_categories_seed(db):
    """Garantit des catégories minimales pour éviter les pages stock vides."""
    count_row = db.execute('SELECT COUNT(*) AS cnt FROM types_activite').fetchone()
    total = int(count_row['cnt']) if count_row else 0
    if total > 0:
        return total

    defaults = [
        ('Impression 3D', '🖨️', '#f59e0b', 'badge-3d', 'g'),
        ('Découpe Laser', '⚡', '#ef4444', 'badge-laser', 'm²'),
        ('CNC / Fraisage', '⚙️', '#3b82f6', 'badge-cnc', 'm²'),
        ('Impression Papier', '📄', '#22c55e', 'badge-papier', 'feuilles'),
        ('Thermoformage', '🔥', '#a855f7', 'badge-thermo', 'feuilles'),
        ('Bricolage', '🔧', '#6366f1', 'badge-bricolage', ''),
        ('Broderie', '🧵', '#ec4899', 'badge-broderie', ''),
    ]
    for nom, icone, couleur, badge, unite in defaults:
        db.execute(
            'INSERT OR IGNORE INTO types_activite (nom, icone, couleur, badge_class, unite_defaut, actif) VALUES (?,?,?,?,?,1)',
            (nom, icone, couleur, badge, unite),
        )
    db.commit()
    return len(defaults)


# ============================================================
#  PAGES HTML
# ============================================================

@bp.route('/')
def stock_index():
    """Dashboard stock — vue par catégorie, alertes, mouvements récents."""
    db = get_db()
    try:
        _ensure_stock_categories_seed(db)
        categories = db.execute(
            'SELECT * FROM types_activite ORDER BY actif DESC, nom'
        ).fetchall()

        articles = db.execute('''
            SELECT a.*, c.nom AS cat_nom, c.couleur AS cat_couleur, c.icone AS cat_icone,
                   f.nom AS fourn_nom, m.nom AS materiau_nom
            FROM stock_articles a
            LEFT JOIN types_activite c ON a.categorie_id = c.id
            LEFT JOIN stock_fournisseurs f ON a.fournisseur_id = f.id
            LEFT JOIN materiaux m ON a.materiau_id = m.id
            WHERE a.actif = 1
            ORDER BY c.nom, a.nom
        ''').fetchall()

        mouvements = db.execute('''
            SELECT m.*, a.nom AS article_nom, a.unite, a.longueur_cm, a.largeur_cm
            FROM stock_mouvements m
            JOIN stock_articles a ON m.article_id = a.id
            ORDER BY m.date DESC, m.id DESC LIMIT 8
        ''').fetchall()

        nb_articles = len(articles)
        nb_alertes = sum(
            1 for a in articles
            if is_stock_alert(a['quantite_actuelle'], a['quantite_minimum'])
        )

        # Grouper articles par catégorie, y compris sans catégorie ou catégorie désactivée.
        cat_articles = {}
        for a in articles:
            cid = a['categorie_id'] or 0
            cat_articles.setdefault(cid, []).append(a)

        categories_display = [dict(c) for c in categories]
        if cat_articles.get(0):
            categories_display.append({
                'id': 0,
                'nom': 'Sans catégorie',
                'couleur': '#6c757d',
                'icone': '❔',
                'actif': 1,
                'is_uncategorized': True,
            })

        nb_categories = sum(1 for c in categories if c['actif'] == 1)
        return render_template('stock/index.html', page='stock',
                               categories=categories_display,
                               cat_articles=cat_articles,
                               articles=articles,
                               mouvements=mouvements,
                               nb_articles=nb_articles,
                               nb_alertes=nb_alertes,
                               nb_categories=nb_categories)
    finally:
        db.close()


@bp.route('/articles')
def stock_articles():
    """Liste des articles avec filtres."""
    db = get_db()
    try:
        _ensure_stock_categories_seed(db)
        categories = db.execute(
            'SELECT * FROM types_activite ORDER BY actif DESC, nom'
        ).fetchall()
        if not categories:
            categories = db.execute(
                'SELECT * FROM types_activite ORDER BY actif DESC, nom'
            ).fetchall()
        fournisseurs = db.execute(
            'SELECT * FROM stock_fournisseurs WHERE actif=1 ORDER BY nom'
        ).fetchall()
        materiaux = db.execute(
            'SELECT id, nom, unite FROM materiaux WHERE actif=1 ORDER BY nom'
        ).fetchall()
        unites = _canonical_units_payload()

        cat_id = request.args.get('categorie', type=int)
        statut = request.args.get('statut', '').strip().lower()
        fourn_id = request.args.get('fournisseur', type=int)
        recherche = request.args.get('q', '').strip()

        query = '''
            SELECT a.*, c.nom AS cat_nom, c.couleur AS cat_couleur,
                   c.actif AS cat_actif,
                   f.nom AS fourn_nom, m.nom AS materiau_nom
            FROM stock_articles a
            LEFT JOIN types_activite c ON a.categorie_id = c.id
            LEFT JOIN stock_fournisseurs f ON a.fournisseur_id = f.id
            LEFT JOIN materiaux m ON a.materiau_id = m.id
            WHERE a.actif = 1
        '''
        params = []

        if cat_id:
            query += ' AND a.categorie_id = ?'
            params.append(cat_id)
        if fourn_id:
            query += ' AND a.fournisseur_id = ?'
            params.append(fourn_id)
        if recherche:
            query += ' AND (a.nom LIKE ? OR m.nom LIKE ? OR a.emplacement LIKE ?)'
            like = f'%{recherche}%'
            params.extend([like, like, like])
        if statut == 'deficit':
            query += ' AND a.quantite_actuelle < 0'
        elif statut == 'vide':
            query += ' AND a.quantite_actuelle = 0'
        elif statut == 'faible':
            query += (' AND a.quantite_actuelle > 0 AND a.quantite_minimum IS NOT NULL'
                      ' AND a.quantite_actuelle <= a.quantite_minimum')
        elif statut == 'ok':
            query += (' AND a.quantite_actuelle > 0 AND (a.quantite_minimum IS NULL'
                      ' OR a.quantite_actuelle > a.quantite_minimum)')

        query += ' ORDER BY c.nom, a.nom'
        articles = db.execute(query, params).fetchall()

        return render_template('stock/articles.html', page='stock',
                               articles=articles, categories=categories,
                               fournisseurs=fournisseurs, materiaux=materiaux, unites=unites,
                               filtre_cat=cat_id, filtre_statut=statut,
                               filtre_fourn=fourn_id, filtre_q=recherche)
    finally:
        db.close()


@bp.route('/mouvements')
def stock_mouvements():
    """Historique des mouvements avec filtres et pagination."""
    db = get_db()
    try:
        page_num = request.args.get('page', 1, type=int)
        if page_num < 1:
            page_num = 1
        per_page = 50
        offset = (page_num - 1) * per_page

        article_id = request.args.get('article', type=int)
        type_mvt = request.args.get('type', '')
        source = request.args.get('source', '')

        query = '''
            SELECT m.*, a.nom AS article_nom, a.unite, a.longueur_cm, a.largeur_cm
            FROM stock_mouvements m
            JOIN stock_articles a ON m.article_id = a.id
            WHERE 1=1
        '''
        count_query = '''
            SELECT COUNT(*) AS cnt FROM stock_mouvements m WHERE 1=1
        '''
        params = []
        count_params = []

        if article_id:
            query += ' AND m.article_id = ?'
            count_query += ' AND m.article_id = ?'
            params.append(article_id)
            count_params.append(article_id)
        if type_mvt:
            query += ' AND m.type = ?'
            count_query += ' AND m.type = ?'
            params.append(type_mvt)
            count_params.append(type_mvt)
        if source:
            query += ' AND m.source = ?'
            count_query += ' AND m.source = ?'
            params.append(source)
            count_params.append(source)

        total = db.execute(count_query, count_params).fetchone()['cnt']
        query += ' ORDER BY m.date DESC, m.id DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        mouvements = db.execute(query, params).fetchall()

        articles = db.execute(
            'SELECT id, nom FROM stock_articles WHERE actif=1 ORDER BY nom'
        ).fetchall()

        total_pages = (total + per_page - 1) // per_page

        return render_template('stock/mouvements.html', page='stock',
                               mouvements=mouvements, articles=articles,
                               page_num=page_num, total_pages=total_pages,
                               total=total,
                               filtre_article=article_id, filtre_type=type_mvt,
                               filtre_source=source)
    finally:
        db.close()


@bp.route('/fournisseurs')
def stock_fournisseurs():
    """Liste des fournisseurs."""
    db = get_db()
    try:
        fournisseurs_rows = db.execute('''
            SELECT f.*, COUNT(a.id) AS nb_articles
            FROM stock_fournisseurs f
            LEFT JOIN stock_articles a ON a.fournisseur_id = f.id AND a.actif = 1
            WHERE f.actif = 1
            GROUP BY f.id
            ORDER BY f.nom
        ''').fetchall()

        materiaux_rows = db.execute('''
            SELECT fm.fournisseur_id, m.id AS materiau_id, m.nom AS materiau_nom
            FROM stock_fournisseur_materiaux fm
            JOIN materiaux m ON m.id = fm.materiau_id
            WHERE m.actif = 1
            ORDER BY m.nom
        ''').fetchall()

        by_fournisseur = {}
        for r in materiaux_rows:
            fid = int(r['fournisseur_id'])
            slot = by_fournisseur.setdefault(fid, {'ids': [], 'noms': []})
            slot['ids'].append(int(r['materiau_id']))
            slot['noms'].append(r['materiau_nom'])

        fournisseurs = []
        for fr in fournisseurs_rows:
            item = dict(fr)
            links = by_fournisseur.get(item['id'], {'ids': [], 'noms': []})
            item['materiau_ids'] = links['ids']
            item['materiaux_noms'] = links['noms']
            fournisseurs.append(item)

        materiaux = db.execute(
            'SELECT id, nom FROM materiaux WHERE actif=1 ORDER BY nom'
        ).fetchall()

        return render_template('stock/fournisseurs.html', page='stock',
                               fournisseurs=fournisseurs,
                               materiaux=_rows_to_list(materiaux))
    finally:
        db.close()


@bp.route('/inventaire')
def stock_inventaire():
    """Page d'inventaire physique."""
    db = get_db()
    try:
        _ensure_stock_categories_seed(db)
        categories = db.execute(
            'SELECT * FROM types_activite ORDER BY actif DESC, nom'
        ).fetchall()
        articles = db.execute('''
            SELECT a.*, c.nom AS cat_nom, c.couleur AS cat_couleur
            FROM stock_articles a
            LEFT JOIN types_activite c ON a.categorie_id = c.id
            WHERE a.actif = 1
            ORDER BY c.nom, a.nom
        ''').fetchall()
        return render_template('stock/inventaire.html', page='stock',
                               categories=categories, articles=articles)
    finally:
        db.close()


@bp.route('/categories')
def stock_categories():
    """Liste des catégories de stock (= types d'activité)."""
    db = get_db()
    try:
        _ensure_stock_categories_seed(db)
        categories = db.execute('''
            SELECT t.*, COUNT(a.id) AS nb_articles
            FROM types_activite t
            LEFT JOIN stock_articles a ON a.categorie_id = t.id AND a.actif = 1
            GROUP BY t.id
            ORDER BY t.actif DESC, t.nom
        ''').fetchall()

        active_count = sum(1 for c in categories if c['actif'] == 1)

        return render_template('stock/categories.html', page='stock',
                               categories=categories,
                               active_count=active_count,
                               total_count=len(categories))
    finally:
        db.close()


# ============================================================
#  API JSON — Articles
# ============================================================

@bp.route('/api/articles', methods=['GET'])
def api_stock_articles():
    """Liste des articles en JSON."""
    db = get_db()
    try:
        articles = db.execute('''
            SELECT a.*, c.nom AS cat_nom, f.nom AS fourn_nom, m.nom AS materiau_nom
            FROM stock_articles a
            LEFT JOIN types_activite c ON a.categorie_id = c.id
            LEFT JOIN stock_fournisseurs f ON a.fournisseur_id = f.id
            LEFT JOIN materiaux m ON a.materiau_id = m.id
            WHERE a.actif = 1
            ORDER BY a.nom
        ''').fetchall()
        return jsonify([_enrich_article(a) for a in articles])
    finally:
        db.close()


@bp.route('/api/articles/<int:article_id>', methods=['GET'])
def api_stock_article(article_id):
    """Détail d'un article en JSON."""
    db = get_db()
    try:
        a = db.execute('''
            SELECT a.*, c.nom AS cat_nom, f.nom AS fourn_nom, m.nom AS materiau_nom
            FROM stock_articles a
            LEFT JOIN types_activite c ON a.categorie_id = c.id
            LEFT JOIN stock_fournisseurs f ON a.fournisseur_id = f.id
            LEFT JOIN materiaux m ON a.materiau_id = m.id
            WHERE a.id = ?
        ''', (article_id,)).fetchone()
        if not a:
            return jsonify({'error': 'Article introuvable'}), 404
        return jsonify(_enrich_article(a))
    finally:
        db.close()


@bp.route('/api/articles', methods=['POST'])
@admin_required
def api_stock_add_article():
    """Crée un article (JSON ou formulaire)."""
    db = get_db()
    try:
        data = request.get_json(silent=True) if request.is_json else request.form
        if data is None:
            return _json_error('Données invalides')
        values, error = _prepare_article_stock_values(
            data, db, existing=None, article_id=None, is_create=True
        )
        if error:
            return _json_error(error[0], error[1])

        cur = db.execute('''
            INSERT INTO stock_articles
            (nom, materiau_id, categorie_id, fournisseur_id, unite,
             longueur_cm, largeur_cm, poids_bobine_g, quantite_actuelle,
             quantite_minimum, quantite_maximum, prix_unitaire,
             emplacement, description, date_creation)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (
            values['nom'], values['materiau_id'], values['categorie_id'],
            values['fournisseur_id'], values['unite'],
            values['longueur_cm'], values['largeur_cm'], values['poids_bobine_g'],
            values['quantite_actuelle'], values['quantite_minimum'],
            values['quantite_maximum'], values['prix_unitaire'],
            values['emplacement'], values['description'], _now_local(),
        ))
        article_id = cur.lastrowid

        qte_init = values['quantite_actuelle']
        if qte_init > 0:
            auteur_cle, auteur_nom = _auteur_identite()
            db.execute('''
                INSERT INTO stock_mouvements
                (article_id, type, quantite, quantite_avant, quantite_apres,
                 source, utilisateur, auteur_cle, notes, date)
                VALUES (?, 'entree', ?, 0, ?, 'manuel', ?, ?, 'Stock initial', ?)
            ''', (article_id, qte_init, qte_init, auteur_nom, auteur_cle, _now_local()))

        db.commit()
        if request.is_json:
            return jsonify({'success': True, 'id': article_id,
                            'unite': values['unite'],
                            'quantite_actuelle': values['quantite_actuelle']})
        flash('Article ajouté avec succès', 'success')
        return redirect(url_for('stock.stock_articles'))
    except sqlite3.IntegrityError:
        db.rollback()
        logger.exception("Ajout d'article stock en conflit")
        return _json_error("Un article actif existe déjà pour ce matériau", 409)
    except Exception:
        db.rollback()
        logger.exception("Ajout d'article stock impossible")
        raise
    finally:
        db.close()


@bp.route('/api/articles/<int:article_id>', methods=['PUT', 'POST'])
@admin_required
def api_stock_update_article(article_id):
    """Met à jour un article (partiel en JSON)."""
    db = get_db()
    try:
        existing_row = db.execute(
            'SELECT * FROM stock_articles WHERE id=?', (article_id,)
        ).fetchone()
        if not existing_row:
            return _json_error('Article introuvable', 404)
        existing = dict(existing_row)

        data = request.get_json(silent=True) if request.is_json else request.form
        if data is None:
            return _json_error('Données invalides')
        values, error = _prepare_article_stock_values(
            data, db, existing=existing, article_id=article_id, is_create=False
        )
        if error:
            return _json_error(error[0], error[1])

        db.execute('''
            UPDATE stock_articles SET
                nom=?, materiau_id=?, categorie_id=?, fournisseur_id=?,
                unite=?, longueur_cm=?, largeur_cm=?, poids_bobine_g=?,
                quantite_minimum=?, quantite_maximum=?, prix_unitaire=?,
                emplacement=?, description=?, date_modification=?
            WHERE id=?
        ''', (
            values['nom'], values['materiau_id'], values['categorie_id'],
            values['fournisseur_id'], values['unite'],
            values['longueur_cm'], values['largeur_cm'], values['poids_bobine_g'],
            values['quantite_minimum'], values['quantite_maximum'],
            values['prix_unitaire'], values['emplacement'], values['description'],
            _now_local(), article_id,
        ))
        db.commit()
        if request.is_json:
            return jsonify({'success': True})
        flash('Article mis à jour', 'success')
        return redirect(url_for('stock.stock_articles'))
    except sqlite3.IntegrityError:
        db.rollback()
        logger.exception("Mise à jour d'article stock en conflit")
        return _json_error("Un article actif existe déjà pour ce matériau", 409)
    except Exception:
        db.rollback()
        logger.exception("Mise à jour d'article stock impossible")
        raise
    finally:
        db.close()


@bp.route('/api/articles/<int:article_id>/archiver', methods=['POST'])
@admin_required
def api_stock_archive_article(article_id):
    """Archive (soft delete) un article."""
    db = get_db()
    try:
        existing = db.execute(
            'SELECT id FROM stock_articles WHERE id=?', (article_id,)
        ).fetchone()
        if not existing:
            return _json_error('Article introuvable', 404)
        db.execute(
            'UPDATE stock_articles SET actif=0, date_modification=? WHERE id=?',
            (_now_local(), article_id),
        )
        db.commit()
        if request.is_json:
            return jsonify({'success': True})
        flash('Article archivé', 'success')
        return redirect(url_for('stock.stock_articles'))
    finally:
        db.close()


# ============================================================
#  API JSON — Mouvements
# ============================================================

@bp.route('/api/mouvements', methods=['POST'])
@require_poste_ou_admin
def api_stock_add_mouvement():
    """Crée un mouvement de stock (entrée ou sortie)."""
    db = get_db()
    try:
        data = request.get_json(silent=True) if request.is_json else request.form
        if data is None:
            return _json_error('Données invalides')

        article_id, error = _parse_id(data.get('article_id'), 'Article')
        if error:
            return _json_error(error)
        if article_id is None:
            return _json_error('Article requis')
        type_mvt = str(data.get('type') or '').strip()
        if type_mvt not in ('entree', 'sortie'):
            return _json_error('Type invalide')
        source = str(data.get('source') or 'manuel').strip() or 'manuel'
        if source not in ('manuel', 'inventaire', 'consommation'):
            return _json_error('Source invalide')

        article = db.execute(
            'SELECT * FROM stock_articles WHERE id=? AND actif=1',
            (article_id,)
        ).fetchone()
        if not article:
            return _json_error('Article introuvable', 404)

        quantite, qty_error = entry_quantity_in_unit(
            data, article['unite'],
            longueur_cm=article['longueur_cm'],
            largeur_cm=article['largeur_cm'],
            poids_bobine_g=article['poids_bobine_g'],
        )
        if qty_error:
            return _json_error(qty_error)
        quantite = round(float(quantite), 6)

        avant = float(article['quantite_actuelle'] or 0)
        if type_mvt == 'sortie':
            apres = avant - quantite
        else:
            apres = avant + quantite
        apres = round(apres, 6)

        auteur_cle, auteur = _auteur_identite(data.get('utilisateur'))
        notes = str(data.get('notes') or '').strip()
        now = _now_local()
        db.execute('''
            INSERT INTO stock_mouvements
            (article_id, type, quantite, quantite_avant, quantite_apres,
             source, utilisateur, auteur_cle, notes, date)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        ''', (
            article_id, type_mvt, quantite, avant, apres,
            source, auteur, auteur_cle, notes, now,
        ))
        db.execute(
            'UPDATE stock_articles SET quantite_actuelle=?, date_modification=? WHERE id=?',
            (apres, now, article_id)
        )
        db.commit()

        statut = classify_stock_status(apres, article['quantite_minimum'])
        if request.is_json:
            return jsonify({
                'success': True,
                'quantite': quantite,
                'quantite_avant': avant,
                'quantite_apres': apres,
                'statut': statut,
                'avertissement': (
                    'Stock négatif : déficit enregistré (non bloquant).'
                    if apres < 0 else None
                ),
            })
        flash(f"{'Entrée' if type_mvt == 'entree' else 'Sortie'} enregistrée", 'success')
        return redirect(url_for('stock.stock_mouvements'))
    except sqlite3.IntegrityError:
        db.rollback()
        logger.exception("Mouvement de stock en conflit")
        return _json_error("Mouvement de stock en conflit", 409)
    except Exception:
        db.rollback()
        logger.exception("Mouvement de stock impossible")
        raise
    finally:
        db.close()


@bp.route('/api/mouvements/rapide', methods=['POST'])
@require_poste_ou_admin
def api_stock_mouvement_rapide():
    """Mouvement rapide en JSON (depuis modal stock)."""
    data = request.get_json(silent=True)
    if not data:
        return _json_error('Données manquantes')
    return api_stock_add_mouvement()


# ============================================================
#  API JSON — Inventaire physique
# ============================================================

@bp.route('/api/inventaire/valider', methods=['POST'])
@admin_required
def api_stock_validate_inventaire():
    """Valide un inventaire physique — crée des ajustements pour les écarts."""
    db = get_db()
    try:
        data = request.get_json(silent=True) if request.is_json else request.form
        if data is None:
            data = {}
        articles = db.execute(
            'SELECT id, nom, quantite_actuelle FROM stock_articles WHERE actif=1'
        ).fetchall()

        pending = []
        for a in articles:
            key = f"compte_{a['id']}"
            if key not in data:
                continue
            raw = data.get(key)
            if raw is None or (isinstance(raw, str) and raw.strip() == ''):
                continue
            compte, error = _parse_number(
                raw, f"Comptage de « {a['nom']} »", non_negative=True
            )
            if error:
                return _json_error(error)
            ecart = compte - float(a['quantite_actuelle'] or 0)
            if abs(ecart) < 0.001:
                continue
            pending.append((a, compte, ecart))

        now = _now_local()
        auteur_cle, auteur = _auteur_identite()
        for a, compte, ecart in pending:
            db.execute('''
                INSERT INTO stock_mouvements
                (article_id, type, quantite, quantite_avant, quantite_apres,
                 source, utilisateur, auteur_cle, notes, date)
                VALUES (?, 'ajustement', ?, ?, ?, 'inventaire', ?, ?, ?, ?)
            ''', (
                a['id'], abs(ecart), a['quantite_actuelle'], compte,
                auteur, auteur_cle,
                f"Inventaire physique — écart : {'+' if ecart > 0 else ''}{ecart:.2f}",
                now,
            ))
            db.execute(
                'UPDATE stock_articles SET quantite_actuelle=?, date_modification=? WHERE id=?',
                (compte, now, a['id'])
            )

        db.commit()
        ajustements = len(pending)
        if request.is_json:
            return jsonify({'success': True, 'ajustements': ajustements})
        flash(f'Inventaire validé — {ajustements} ajustement(s)', 'success')
        return redirect(url_for('stock.stock_index'))
    except Exception:
        db.rollback()
        logger.exception("Validation d'inventaire impossible")
        return _json_error("Validation d'inventaire impossible", 400)
    finally:
        db.close()


# ============================================================
#  API JSON — Catégories
# ============================================================

@bp.route('/api/categories', methods=['GET'])
def api_stock_categories():
    """Liste des catégories stock (= types d'activité)."""
    db = get_db()
    try:
        _ensure_stock_categories_seed(db)
        rows = db.execute(
            'SELECT * FROM types_activite ORDER BY actif DESC, nom'
        ).fetchall()
        return jsonify(_rows_to_list(rows))
    finally:
        db.close()


# ============================================================
#  API JSON — Fournisseurs
# ============================================================

FOURNISSEUR_OPTIONAL_FIELDS = (
    'contact', 'email', 'telephone', 'telephone2',
    'adresse_postale', 'image_path', 'notes',
)


def _clean_optional(value):
    return (str(value) if value is not None else '').strip()


@bp.route('/api/fournisseurs', methods=['GET'])
def api_stock_fournisseurs():
    db = get_db()
    try:
        rows = db.execute('SELECT * FROM stock_fournisseurs WHERE actif=1 ORDER BY nom').fetchall()
        data = _rows_to_list(rows)

        links = db.execute('''
            SELECT fournisseur_id, materiau_id
            FROM stock_fournisseur_materiaux
        ''').fetchall()
        by_f = {}
        for l in links:
            by_f.setdefault(int(l['fournisseur_id']), []).append(int(l['materiau_id']))

        for item in data:
            item['materiau_ids'] = by_f.get(int(item['id']), [])

        return jsonify(data)
    finally:
        db.close()


@bp.route('/api/fournisseurs/<int:fourn_id>', methods=['GET'])
def api_stock_fournisseur(fourn_id):
    db = get_db()
    try:
        f = db.execute('SELECT * FROM stock_fournisseurs WHERE id=?', (fourn_id,)).fetchone()
        if not f:
            return jsonify({'error': 'Fournisseur introuvable'}), 404
        out = dict(f)
        mids = db.execute(
            'SELECT materiau_id FROM stock_fournisseur_materiaux WHERE fournisseur_id=? ORDER BY materiau_id',
            (fourn_id,)
        ).fetchall()
        out['materiau_ids'] = [int(r['materiau_id']) for r in mids]
        return jsonify(out)
    finally:
        db.close()


@bp.route('/api/fournisseurs', methods=['POST'])
@admin_required
def api_stock_add_fournisseur():
    db = get_db()
    try:
        is_json = request.is_json
        data = request.get_json(silent=True) if is_json else request.form
        if data is None:
            return _json_error('Données invalides')
        nom = _clean_optional(data.get('nom'))
        if not nom:
            return _json_error('Nom requis')

        materiau_ids = _parse_materiau_ids(data, is_json)
        values = [_clean_optional(data.get(field)) for field in FOURNISSEUR_OPTIONAL_FIELDS]

        cur = db.execute('''
            INSERT INTO stock_fournisseurs
            (nom, contact, email, telephone, telephone2, adresse_postale, image_path, notes)
            VALUES (?,?,?,?,?,?,?,?)
        ''', [nom, *values])

        fournisseur_id = int(cur.lastrowid)
        _sync_fournisseur_materiaux(db, fournisseur_id, materiau_ids)
        db.commit()
        if is_json:
            return jsonify({'success': True, 'id': fournisseur_id})
        flash('Fournisseur ajouté', 'success')
        return redirect(url_for('stock.stock_fournisseurs'))
    except Exception:
        db.rollback()
        logger.exception("Ajout de fournisseur impossible")
        return _json_error("Ajout du fournisseur impossible", 400)
    finally:
        db.close()


@bp.route('/api/fournisseurs/<int:fourn_id>', methods=['PUT', 'POST'])
@admin_required
def api_stock_update_fournisseur(fourn_id):
    db = get_db()
    try:
        is_json = request.is_json
        data = request.get_json(silent=True) if is_json else request.form
        if data is None:
            return _json_error('Données invalides')

        existing_row = db.execute(
            'SELECT * FROM stock_fournisseurs WHERE id=?', (fourn_id,)
        ).fetchone()
        if not existing_row:
            return _json_error('Fournisseur introuvable', 404)
        existing = dict(existing_row)

        if is_json and 'nom' in data:
            nom = _clean_optional(data.get('nom'))
            if not nom:
                return _json_error('Nom requis')
        elif is_json:
            nom = _clean_optional(existing.get('nom'))
            if not nom:
                return _json_error('Nom requis')
        else:
            nom = _clean_optional(data.get('nom'))
            if not nom:
                return _json_error('Nom requis')

        values = {}
        for field in FOURNISSEUR_OPTIONAL_FIELDS:
            if is_json:
                values[field] = (_clean_optional(data.get(field))
                                 if field in data
                                 else (existing.get(field) or ''))
            else:
                values[field] = _clean_optional(data.get(field))

        db.execute('''
            UPDATE stock_fournisseurs SET
                nom=?, contact=?, email=?, telephone=?, telephone2=?,
                adresse_postale=?, image_path=?, notes=?
            WHERE id=?
        ''', (
            nom, values['contact'], values['email'], values['telephone'],
            values['telephone2'], values['adresse_postale'],
            values['image_path'], values['notes'], fourn_id,
        ))

        if not is_json or 'materiau_ids' in data:
            materiau_ids = _parse_materiau_ids(data, is_json)
            _sync_fournisseur_materiaux(db, fourn_id, materiau_ids)
        db.commit()
        if is_json:
            return jsonify({'success': True})
        flash('Fournisseur mis à jour', 'success')
        return redirect(url_for('stock.stock_fournisseurs'))
    except Exception:
        db.rollback()
        logger.exception("Mise à jour de fournisseur impossible")
        return _json_error("Mise à jour du fournisseur impossible", 400)
    finally:
        db.close()


@bp.route('/api/fournisseurs/<int:fourn_id>/archiver', methods=['POST'])
@admin_required
def api_stock_archive_fournisseur(fourn_id):
    db = get_db()
    try:
        existing = db.execute(
            'SELECT id FROM stock_fournisseurs WHERE id=?', (fourn_id,)
        ).fetchone()
        if not existing:
            return _json_error('Fournisseur introuvable', 404)
        linked = db.execute(
            'SELECT COUNT(*) AS cnt FROM stock_articles WHERE fournisseur_id=? AND actif=1',
            (fourn_id,)
        ).fetchone()['cnt']
        if linked > 0:
            if request.is_json:
                return _json_error(f'{linked} article(s) liés', 400)
            flash(f'Impossible : {linked} article(s) liés à ce fournisseur', 'danger')
            return redirect(url_for('stock.stock_fournisseurs'))
        db.execute('UPDATE stock_fournisseurs SET actif=0 WHERE id=?', (fourn_id,))
        db.commit()
        if request.is_json:
            return jsonify({'success': True})
        flash('Fournisseur archivé', 'success')
        return redirect(url_for('stock.stock_fournisseurs'))
    finally:
        db.close()


# ============================================================
#  API JSON — Unités
# ============================================================

@bp.route('/api/unites', methods=['GET'])
def api_stock_unites():
    return jsonify(_canonical_units_payload())
