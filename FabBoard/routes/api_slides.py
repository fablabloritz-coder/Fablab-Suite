"""
FabBoard — API Slides (blueprint)
CRUD slides, layouts, widgets render
"""

from flask import Blueprint, request, jsonify, render_template
from jinja2 import TemplateNotFound
from werkzeug.exceptions import BadRequest, UnsupportedMediaType

from admin_guard import admin_required
from models import (
    get_db, get_all_slides, get_slide_by_id, get_all_layouts,
    get_all_widgets_disponibles, normaliser_layout_config,
    pretgo_widget_hidden, get_theme,
)
from datetime import datetime
import json
import logging
import math
import re
import sqlite3

from planning import (
    lire_planning, normaliser_planning, planning_configure, resoudre_cycle,
)

bp = Blueprint('api_slides', __name__)

ECRANS_VALIDES = (1, 2)
ECHELLE_MIN = 0.5
ECHELLE_MAX = 4.0
_ECHELLE_TEXTE = re.compile(r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)')
_TOKEN_SOUMISSION = re.compile(r'[A-Za-z0-9_.:-]{8,128}')


def _json_payload():
    """Corps JSON objet ; None si JSON malforme ou type incorrect (400)."""
    try:
        data = request.get_json()
    except (BadRequest, UnsupportedMediaType):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _token_soumission(data):
    """Jeton d'idempotence optionnel ; None s'il est fourni mais invalide."""
    brut = data.get('request_token')
    if brut in (None, ''):
        return ''
    if not isinstance(brut, str):
        return None
    token = brut.strip()
    if not _TOKEN_SOUMISSION.fullmatch(token):
        return None
    return token


def normaliser_echelle(valeur):
    """Normalise l'échelle d'affichage d'un widget en chaîne canonique.

    Accepte les anciennes valeurs (1, 1.25, 1.5, 2, 2.5, 3, 4), les nombres et
    les chaînes avec virgule ou suffixe « x ». Une valeur invalide retombe sur
    « 1 » ; une valeur hors bornes est ramenée dans [0.5, 4].
    """
    if valeur is None or isinstance(valeur, bool):
        return '1'
    if isinstance(valeur, (int, float)):
        nombre = float(valeur)
    else:
        texte = str(valeur).strip().lower().replace(',', '.')
        # Retrait linéaire d'un éventuel suffixe « x » ou « × » : pas de regex
        # sur une chaîne utilisateur (risque de ralentissement sur les espaces).
        if texte.endswith(('x', '×')):
            texte = texte[:-1].rstrip()
        if not _ECHELLE_TEXTE.fullmatch(texte):
            return '1'
        nombre = float(texte)
    if not math.isfinite(nombre):
        return '1'
    borne = min(ECHELLE_MAX, max(ECHELLE_MIN, nombre))
    # Même arrondi que le client (Math.round) : au centième, demi vers le haut.
    nombre = math.floor(borne * 100 + 0.5) / 100
    if nombre == int(nombre):
        return str(int(nombre))
    return f'{nombre:.2f}'.rstrip('0').rstrip('.')


def nettoyer_config_widget(config):
    """Copie la config d'un widget en normalisant l'échelle si elle est fournie."""
    if not isinstance(config, dict):
        return {}
    propre = dict(config)
    if 'echelle' in propre:
        propre['echelle'] = normaliser_echelle(propre['echelle'])
    return propre


def _cle_repli(ecran):
    return f'slide_repli_{ecran}'


def _lire_repli(db, ecran):
    row = db.execute(
        'SELECT valeur FROM parametres WHERE cle = ?', (_cle_repli(ecran),)
    ).fetchone()
    try:
        return int(row['valeur']) if row else 0
    except (TypeError, ValueError):
        return 0


def _planning_ecran_actif(db, ecran):
    """Vrai si au moins une slide active de l'écran a un planning."""
    rows = db.execute(
        'SELECT planning_json FROM slides WHERE actif = 1 AND ecran = ?', (ecran,)
    ).fetchall()
    return any(planning_configure(lire_planning(r['planning_json'])) for r in rows)


def _valider_repli(db, planning, ecran, slide_id=None):
    """Le repli est obligatoire dès qu'une slide de l'écran est planifiée."""
    if not planning_configure(planning):
        return None

    repli_id = _lire_repli(db, ecran)
    repli = db.execute(
        'SELECT id, actif, ecran FROM slides WHERE id = ?', (repli_id,)
    ).fetchone() if repli_id else None
    if not repli or repli['actif'] != 1 or int(repli['ecran']) != ecran:
        return (
            f"Définissez d'abord une slide de repli valide pour l'écran {ecran} "
            "(Paramètres → Écrans) avant d'activer un planning."
        )
    if slide_id is not None and repli_id == slide_id:
        return 'Une slide ne peut pas être sa propre slide de repli.'
    return None


def _parse_ecran(value, default=1):
    """Retourne (ecran, invalide) ; seuls les écrans 1 et 2 existent.

    Un flottant non entier est refusé plutôt que tronqué : une valeur
    malformée ne doit pas déplacer une slide vers l'écran 1 en silence.
    """
    if value in (None, ''):
        return default, False
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        return default, True
    try:
        ecran = int(value)
    except (TypeError, ValueError):
        return default, True
    if ecran not in ECRANS_VALIDES:
        return default, True
    return ecran, False


@bp.route('/api/slides', methods=['GET'])
@admin_required
def get_slides():
    """Liste toutes les slides."""
    try:
        include_inactive = request.args.get('include_inactive', 'false').lower() == 'true'
        slides = get_all_slides(include_inactive)
        return jsonify({'success': True, 'data': slides})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/slides/<int:id>', methods=['GET'])
@admin_required
def get_slide(id):
    """Récupère une slide par ID."""
    try:
        slide = get_slide_by_id(id)
        if not slide:
            return jsonify({'error': 'Slide non trouvée'}), 404
        return jsonify({'success': True, 'data': slide})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/slides', methods=['POST'])
@admin_required
def create_slide():
    """Crée une nouvelle slide."""
    db = get_db()
    try:
        data = _json_payload()
        if data is None:
            return jsonify({'error': 'Requête JSON invalide'}), 400

        nom = str(data.get('nom') or '').strip()
        if not nom:
            return jsonify({'error': 'Le nom est requis'}), 400
        if not data.get('layout_id'):
            return jsonify({'error': 'layout_id requis'}), 400
        token = _token_soumission(data)
        if token is None:
            return jsonify({'error': 'Jeton de soumission invalide'}), 400

        layout = db.execute(
            'SELECT colonnes, lignes FROM layouts WHERE id = ?',
            (data['layout_id'],)
        ).fetchone()
        if not layout:
            return jsonify({'error': 'layout_id invalide'}), 400

        try:
            layout_config_json = json.dumps(normaliser_layout_config(
                data.get('layout_config'), layout['colonnes'], layout['lignes']
            )) if 'layout_config' in data else '{}'
        except ValueError as e:
            return jsonify({'error': str(e)}), 400

        ecran, ecran_invalide = _parse_ecran(data.get('ecran'), 1)
        if ecran_invalide:
            return jsonify({'error': 'Écran invalide (1 ou 2)'}), 400

        try:
            planning = normaliser_planning(data.get('planning'))
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        erreur_repli = _valider_repli(db, planning, ecran)
        if erreur_repli:
            return jsonify({'error': erreur_repli}), 400

        # Serialise les creations concurrentes : le second envoi du meme jeton
        # attend le commit du premier puis renvoie la slide deja creee.
        db.execute('BEGIN IMMEDIATE')
        if token:
            deja = db.execute(
                'SELECT ressource_id FROM idempotence_soumissions WHERE cle = ?',
                (token,),
            ).fetchone()
            if deja and deja['ressource_id']:
                slide_id = deja['ressource_id']
                db.rollback()
                slide = get_slide_by_id(slide_id)
                if slide:
                    return jsonify({
                        'success': True, 'data': slide, 'deja_creee': True,
                    }), 200
                db.execute('BEGIN IMMEDIATE')
                db.execute('DELETE FROM idempotence_soumissions WHERE cle = ?', (token,))
            elif deja:
                db.execute('DELETE FROM idempotence_soumissions WHERE cle = ?', (token,))
            db.execute(
                "DELETE FROM idempotence_soumissions "
                "WHERE cree_le < datetime('now','localtime','-1 day')"
            )
            db.execute(
                'INSERT INTO idempotence_soumissions (cle, cible) VALUES (?, ?)',
                (token, 'slide'),
            )

        max_ordre = db.execute('SELECT MAX(ordre) as max FROM slides').fetchone()['max']
        ordre = (max_ordre or 0) + 1

        cursor = db.execute('''
            INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif, fond_type, fond_valeur, layout_ratio, layout_config_json, planning_json, ecran)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            nom,
            data['layout_id'],
            ordre,
            data.get('temps_affichage', 30),
            data.get('actif', 1),
            data.get('fond_type', 'defaut'),
            data.get('fond_valeur', ''),
            data.get('layout_ratio', 60),
            layout_config_json,
            json.dumps(planning),
            ecran
        ))

        slide_id = cursor.lastrowid

        if 'widgets' in data and isinstance(data['widgets'], list):
            for widget_data in data['widgets']:
                widget_row = db.execute(
                    'SELECT code FROM widgets_disponibles WHERE id = ?',
                    (widget_data['widget_id'],),
                ).fetchone()
                if widget_row and pretgo_widget_hidden(widget_row['code']):
                    continue
                db.execute('''
                    INSERT INTO slide_widgets (slide_id, widget_id, position, config_json)
                    VALUES (?, ?, ?, ?)
                ''', (
                    slide_id,
                    widget_data['widget_id'],
                    widget_data['position'],
                    json.dumps(nettoyer_config_widget(widget_data.get('config')))
                ))

        if token:
            db.execute(
                'UPDATE idempotence_soumissions SET ressource_id = ? WHERE cle = ?',
                (slide_id, token),
            )
        db.commit()
        slide = get_slide_by_id(slide_id)
        return jsonify({'success': True, 'data': slide}), 201
    except sqlite3.IntegrityError:
        db.rollback()
        return jsonify({'error': 'Données invalides : contrainte de base non respectée'}), 400
    except Exception:
        db.rollback()
        logging.exception('Erreur creation slide')
        return jsonify({'error': 'Erreur interne du serveur'}), 500
    finally:
        db.close()


@bp.route('/api/slides/<int:id>', methods=['PUT'])
@admin_required
def update_slide(id):
    """Met à jour une slide."""
    db = get_db()
    try:
        data = _json_payload()
        if data is None:
            return jsonify({'error': 'Requête JSON invalide'}), 400

        existing = db.execute('SELECT * FROM slides WHERE id = ?', (id,)).fetchone()
        if not existing:
            return jsonify({'error': 'Slide non trouvée'}), 404

        nom = existing['nom']
        if 'nom' in data:
            nom = str(data.get('nom') or '').strip()
            if not nom:
                return jsonify({'error': 'Le nom est requis'}), 400

        ecran_courant = _parse_ecran(existing['ecran'], 1)[0]
        ecran, ecran_invalide = _parse_ecran(data.get('ecran', ecran_courant), ecran_courant)
        if ecran_invalide:
            return jsonify({'error': 'Écran invalide (1 ou 2)'}), 400

        if 'planning' in data:
            try:
                planning = normaliser_planning(data.get('planning'))
            except ValueError as e:
                return jsonify({'error': str(e)}), 400
        else:
            planning = lire_planning(existing['planning_json'])
        erreur_repli = _valider_repli(db, planning, ecran, slide_id=id)
        if erreur_repli:
            return jsonify({'error': erreur_repli}), 400

        layout_id = data.get('layout_id', existing['layout_id'])
        layout = db.execute(
            'SELECT colonnes, lignes, grille_json FROM layouts WHERE id = ?',
            (layout_id,)
        ).fetchone()
        if not layout:
            return jsonify({'error': 'layout_id invalide'}), 400

        if 'layout_config' in data:
            try:
                layout_config_json = json.dumps(normaliser_layout_config(
                    data['layout_config'], layout['colonnes'], layout['lignes']
                ))
            except ValueError as e:
                return jsonify({'error': str(e)}), 400
        elif layout_id != existing['layout_id']:
            # Un nouveau gabarit a ses propres dimensions : ne pas reporter
            # les proportions de l'ancien layout sur la slide.
            layout_config_json = '{}'
        else:
            layout_config_json = existing['layout_config_json'] or '{}'

        # Une slide de repli ne peut pas être déplacée ou désactivée tant que
        # des slides de son écran ont un planning : le repli deviendrait mort.
        if _lire_repli(db, ecran_courant) == id:
            devient_inactive = data.get('actif', existing['actif']) != 1
            if (ecran != ecran_courant or devient_inactive) and _planning_ecran_actif(db, ecran_courant):
                return jsonify({
                    'error': 'Choisissez une autre slide de repli avant de déplacer '
                             'ou désactiver celle-ci.'
                }), 400

        # La slide change d'écran : son ancien écran ne doit pas la garder
        # comme repli, sinon le repli devient invalide en silence.
        if ecran != ecran_courant:
            db.execute(
                "UPDATE parametres SET valeur = '0' WHERE cle = ? AND valeur = ?",
                (_cle_repli(ecran_courant), str(id)),
            )

        db.execute('''
            UPDATE slides SET
                nom = ?, layout_id = ?, temps_affichage = ?, actif = ?,
                fond_type = ?, fond_valeur = ?, layout_ratio = ?,
                layout_config_json = ?, planning_json = ?, ecran = ?,
                updated_at = datetime('now','localtime')
            WHERE id = ?
        ''', (
            nom,
            layout_id,
            data.get('temps_affichage', existing['temps_affichage']),
            data.get('actif', existing['actif']),
            data.get('fond_type', existing['fond_type'] or 'defaut'),
            data.get('fond_valeur', existing['fond_valeur'] or ''),
            data.get('layout_ratio', existing['layout_ratio'] if existing['layout_ratio'] is not None else 60),
            layout_config_json,
            json.dumps(planning),
            ecran,
            id
        ))

        if 'widgets' in data and isinstance(data['widgets'], list):
            max_positions = len(json.loads(layout['grille_json']))

            seen_positions = {}
            for widget_data in data['widgets']:
                pos = widget_data['position']
                if pos < max_positions:
                    seen_positions[pos] = widget_data

            # Conserver les widgets masqués (intégration coupée) pour ne pas
            # perdre leur configuration : ils restent en base, invisibles.
            rows = db.execute('''
                SELECT sw.widget_id, sw.position, sw.config_json, w.code
                FROM slide_widgets sw
                JOIN widgets_disponibles w ON sw.widget_id = w.id
                WHERE sw.slide_id = ?
            ''', (id,)).fetchall()
            hidden_widgets = [
                dict(row) for row in rows
                if pretgo_widget_hidden(row['code'])
            ]

            db.execute('DELETE FROM slide_widgets WHERE slide_id = ?', (id,))

            occupied = set()
            for widget_data in seen_positions.values():
                widget_row = db.execute(
                    'SELECT code FROM widgets_disponibles WHERE id = ?',
                    (widget_data['widget_id'],),
                ).fetchone()
                if widget_row and pretgo_widget_hidden(widget_row['code']):
                    continue
                position = widget_data['position']
                db.execute('''
                    INSERT INTO slide_widgets (slide_id, widget_id, position, config_json)
                    VALUES (?, ?, ?, ?)
                ''', (
                    id,
                    widget_data['widget_id'],
                    position,
                    json.dumps(nettoyer_config_widget(widget_data.get('config')))
                ))
                occupied.add(position)
            for hidden in hidden_widgets:
                # Conserver le widget masqué sans violer UNIQUE(slide_id, position)
                # si l'admin a placé un widget visible sur sa position.
                position = hidden['position']
                if position in occupied:
                    position = 0
                    while position in occupied:
                        position += 1
                db.execute('''
                    INSERT INTO slide_widgets (slide_id, widget_id, position, config_json)
                    VALUES (?, ?, ?, ?)
                ''', (
                    id,
                    hidden['widget_id'],
                    position,
                    hidden['config_json'],
                ))
                occupied.add(position)

        db.commit()
        slide = get_slide_by_id(id)
        return jsonify({'success': True, 'data': slide})
    except sqlite3.IntegrityError:
        db.rollback()
        return jsonify({'error': 'Données invalides : contrainte de base non respectée'}), 400
    except Exception:
        db.rollback()
        logging.exception('Erreur mise a jour slide')
        return jsonify({'error': 'Erreur interne du serveur'}), 500
    finally:
        db.close()


def _compacter_ordre(db):
    """Renumérote les slides de 1 à N dans l'ordre courant.

    `ordre` sert au tri : sans ce compactage, supprimer la slide du milieu
    laissait la suite 1, 3, 4 dans l'API et dans l'écran.
    """
    lignes = db.execute('SELECT id FROM slides ORDER BY ordre, id').fetchall()
    for index, ligne in enumerate(lignes, start=1):
        db.execute(
            'UPDATE slides SET ordre = ? WHERE id = ?', (index, ligne['id']))


@bp.route('/api/slides/<int:id>', methods=['DELETE'])
@admin_required
def delete_slide(id):
    """Supprime une slide."""
    db = get_db()
    try:
        existing = db.execute('SELECT * FROM slides WHERE id = ?', (id,)).fetchone()
        if not existing:
            return jsonify({'error': 'Slide non trouvée'}), 404

        ecran = _parse_ecran(existing['ecran'], 1)[0]
        if _lire_repli(db, ecran) == id and _planning_ecran_actif(db, ecran):
            return jsonify({
                'error': 'Choisissez une autre slide de repli avant de supprimer celle-ci.'
            }), 400

        db.execute('DELETE FROM slides WHERE id = ?', (id,))
        _compacter_ordre(db)
        # Supprimer une slide de repli ne doit pas laisser un identifiant mort.
        db.execute(
            "UPDATE parametres SET valeur = '0' "
            "WHERE cle IN ('slide_repli_1', 'slide_repli_2') AND valeur = ?",
            (str(id),),
        )
        db.commit()
        return jsonify({'success': True})
    except Exception:
        db.rollback()
        logging.exception('Erreur suppression slide')
        return jsonify({'error': 'Erreur interne du serveur'}), 500
    finally:
        db.close()


@bp.route('/api/slides/reorder', methods=['PATCH'])
@admin_required
def reorder_slides():
    """Réordonne les slides."""
    db = get_db()
    try:
        data = _json_payload()
        if data is None:
            return jsonify({'error': 'Requête JSON invalide'}), 400
        if not data.get('order') or not isinstance(data['order'], list):
            return jsonify({'error': 'Format invalide, attendu : {"order": [id1, id2, ...]}'}), 400

        for index, slide_id in enumerate(data['order']):
            db.execute('UPDATE slides SET ordre = ? WHERE id = ?', (index + 1, slide_id))

        db.commit()
        return jsonify({'success': True})
    except Exception:
        db.rollback()
        logging.exception('Erreur reordonnancement slides')
        return jsonify({'error': 'Erreur interne du serveur'}), 500
    finally:
        db.close()


@bp.route('/api/display/slides')
def display_slides():
    """Slides à afficher maintenant pour un écran (planning + repli)."""
    ecran, ecran_invalide = _parse_ecran(request.args.get('ecran'), 1)
    if ecran_invalide:
        return jsonify({'error': 'Écran invalide (1 ou 2)'}), 400

    db = get_db()
    try:
        repli_id = _lire_repli(db, ecran)
    finally:
        db.close()

    slides = [
        s for s in get_all_slides()
        if _parse_ecran(s.get('ecran'), 1)[0] == ecran
    ]
    cycle, repli_utilise, planning_actif = resoudre_cycle(
        slides, repli_id, datetime.now()
    )
    return jsonify({
        'success': True,
        'data': cycle,
        'planning_actif': planning_actif,
        'repli_utilise': repli_utilise,
    })


@bp.route('/api/slides/all', methods=['DELETE'])
@admin_required
def delete_all_slides():
    """Supprime toutes les slides et leurs widgets associés."""
    db = get_db()
    try:
        db.execute('DELETE FROM slide_widgets')
        db.execute('DELETE FROM slides')
        db.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        db.close()


@bp.route('/api/slides/demo/generate', methods=['POST'])
@admin_required
def generate_demo_slides():
    """Génère des slides de démonstration complètes."""
    try:
        from models import generate_demo_slides
        generate_demo_slides()
        
        # Compter les slides créées
        db = get_db()
        nb_slides = db.execute('SELECT COUNT(*) as count FROM slides WHERE actif = 1').fetchone()['count']
        nb_widgets = len(get_all_widgets_disponibles())
        db.close()
        
        return jsonify({
            'success': True,
            'message': 'Slides de démonstration générées avec succès',
            'details': {
                'slides_actives': f'{nb_slides} slides de test créées',
                'widgets_disponibles': f'{nb_widgets} widgets configurés',
                'intervalle': '5 secondes entre chaque slide',
                'layout': 'Format 1×1 (plein écran)',
                'source_fabtrack': 'Ajoutée automatiquement (URL FabTrack configurée)'
            }
        })
        
    except Exception as e:
        import logging
        logging.error(f"Erreur génération slides démo: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/layouts', methods=['GET'])
@admin_required
def get_layouts():
    """Liste tous les layouts disponibles."""
    try:
        layouts = get_all_layouts()
        return jsonify({'success': True, 'data': layouts})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/widgets', methods=['GET'])
@admin_required
def get_widgets():
    """Liste tous les widgets disponibles."""
    try:
        widgets = get_all_widgets_disponibles()

        # Compatibilité legacy: normaliser les anciens codes pour éviter les doublons UI.
        alias_map = {
            'missions': 'fabtrack_missions',
            'machines': 'fabtrack_machines',
            'fabtrack': 'fabtrack_stats',
            'graph_conso': 'fabtrack_conso',
        }

        normalized = []
        seen_codes = set()
        for widget in widgets:
            item = dict(widget)
            item['code'] = alias_map.get(item.get('code'), item.get('code'))
            if item['code'] in seen_codes:
                continue
            seen_codes.add(item['code'])
            normalized.append(item)

        return jsonify({'success': True, 'data': normalized})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/widgets/<code>/render', methods=['POST'])
def render_widget(code):
    """Rend le template HTML d'un widget avec sa configuration."""
    try:
        alias_map = {
            'missions': 'fabtrack_missions',
            'machines': 'fabtrack_machines',
            'fabtrack': 'fabtrack_stats',
            'graph_conso': 'fabtrack_conso',
        }
        canonical_code = alias_map.get(code, code)

        data = _json_payload()
        if data is None:
            return jsonify({'error': 'Requête JSON invalide'}), 400
        config = data.get('config', {})
        source_id = data.get('source_id')
        widget_id = str(data.get('widget_id') or f"{canonical_code}-{int(datetime.now().timestamp() * 1000)}")

        db = get_db()
        try:
            widget = db.execute(
                'SELECT * FROM widgets_disponibles WHERE code = ?',
                (canonical_code,)
            ).fetchone()

            if not widget:
                return jsonify({'error': f'Widget {canonical_code} non trouvé'}), 404
            if pretgo_widget_hidden(canonical_code):
                return jsonify({'error': 'Cette fonctionnalité est désactivée.'}), 404

            theme = get_theme() or {}
            fb_skin = 'classique' if theme.get('style') == 'classique' else 'pundus'
            html = render_template(
                f'widgets/{canonical_code}.html',
                config=config,
                source_id=source_id,
                widget_id=widget_id,
                widget=dict(widget),
                fb_skin=fb_skin
            )

            return jsonify({'success': True, 'html': html})
        finally:
            db.close()

    except TemplateNotFound:
        return jsonify({'error': f"Template manquant pour le widget '{code}'"}), 404

    except Exception as e:
        return jsonify({'error': str(e)}), 500
