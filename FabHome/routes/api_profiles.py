"""FabHome — Blueprint : API ambiances d'affichage + réglages.

Les clés historiques ``profiles``, ``/api/profiles`` et ``profile_id`` sont
conservées pour la compatibilité des bases et des sessions existantes.
"""

import logging
import sqlite3

from flask import Blueprint, jsonify, request, session

import models
from routes import get_current_profile_id

bp = Blueprint('api_profiles', __name__)
logger = logging.getLogger(__name__)


def set_current_profile_id(profile_id):
    session['profile_id'] = profile_id


def _json_object():
    """Corps JSON objet, ou None pour une requête malformée."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None
    return data


def _json_invalide():
    return jsonify(error='Requête JSON invalide'), 400


def _nom_profil_existe(name, sauf_id=None):
    cible = str(name or '').strip().casefold()
    if not cible:
        return None
    for profil in models.get_profiles():
        if sauf_id is not None and profil.get('id') == sauf_id:
            continue
        if str(profil.get('name') or '').strip().casefold() == cible:
            return profil
    return None


@bp.route('/api/profiles', methods=['GET'])
def api_get_profiles():
    return jsonify(profiles=models.get_profiles(),
                   current=get_current_profile_id())


@bp.route('/api/profiles', methods=['POST'])
def api_create_profile():
    data = _json_object()
    if data is None:
        return _json_invalide()
    try:
        name = str(data.get('name') or '').strip()
        if not name:
            return jsonify(error="Nom de l'ambiance requis"), 400
        name = name[:50]
        existant = _nom_profil_existe(name)
        if existant:
            return jsonify(
                error=f"L'ambiance « {existant['name']} » existe déjà."), 409
        try:
            profile_id = models.create_profile(
                name,
                str(data.get('icon') or '👤')[:10],
                str(data.get('color') or '#6c757d')[:20])
        except sqlite3.IntegrityError:
            return jsonify(
                error=f"L'ambiance « {name} » existe déjà."), 409
        return jsonify(id=profile_id), 201
    except Exception as e:
        logger.error(f"Erreur création ambiance: {e}")
        return jsonify(error='Erreur interne'), 500


@bp.route('/api/profiles/<int:profile_id>', methods=['PUT'])
def api_update_profile(profile_id):
    data = _json_object()
    if data is None:
        return _json_invalide()
    existant = models.get_profile(profile_id)
    if not existant:
        return jsonify(error='Ambiance introuvable'), 404
    name = data.get('name')
    if name is not None:
        name = str(name).strip()[:50]
        if not name:
            return jsonify(error="Nom de l'ambiance requis"), 400
        doublon = _nom_profil_existe(name, sauf_id=profile_id)
        if doublon:
            return jsonify(
                error=f"L'ambiance « {doublon['name']} » existe déjà."), 409
    try:
        models.update_profile(
            profile_id,
            name=name,
            icon=(str(data.get('icon'))[:10] if data.get('icon') is not None else None),
            color=(str(data.get('color'))[:20] if data.get('color') is not None else None))
    except sqlite3.IntegrityError:
        return jsonify(
            error=f"L'ambiance « {name} » existe déjà."), 409
    except Exception as e:
        logger.error(f"Erreur mise à jour ambiance: {e}")
        return jsonify(error='Erreur interne'), 500
    return jsonify(ok=True)


@bp.route('/api/profiles/<int:profile_id>', methods=['DELETE'])
def api_delete_profile(profile_id):
    if profile_id == 1:
        return jsonify(error="Impossible de supprimer l'ambiance principale."), 400
    if not models.get_profile(profile_id):
        return jsonify(error='Ambiance introuvable'), 404
    try:
        models.delete_profile(profile_id)
    except sqlite3.Error as e:
        logger.error(f"Erreur suppression ambiance: {e}")
        return jsonify(error="Suppression de l'ambiance impossible."), 500
    if get_current_profile_id() == profile_id:
        set_current_profile_id(1)
    return jsonify(ok=True)


@bp.route('/api/profiles/switch', methods=['POST'])
def api_switch_profile():
    data = _json_object()
    if data is None:
        return _json_invalide()
    profile_id = data.get('profile_id')
    if not profile_id:
        return jsonify(error='profile_id requis'), 400
    try:
        profile_id = int(profile_id)
    except (TypeError, ValueError):
        return jsonify(error='Ambiance introuvable'), 404
    profile = models.get_profile(profile_id)
    if not profile:
        return jsonify(error='Ambiance introuvable'), 404
    set_current_profile_id(profile_id)
    return jsonify(ok=True, profile_id=profile_id)


# ── API : Réglages ────────────────────────────────────────

@bp.route('/api/theme', methods=['PUT'])
def api_update_theme():
    """Préférence d'affichage personnelle, ouverte à tout visiteur.

    Même clé ``theme`` que le tableau de bord : une seule source de vérité.
    Le reste des réglages demeure réservé à l'administrateur via /api/settings.
    """
    data = _json_object()
    if data is None:
        return _json_invalide()
    theme = str(data.get('theme') or '').strip().lower()
    if theme not in ('auto', 'light', 'dark'):
        return jsonify(error='Thème invalide'), 400
    models.update_setting('theme', theme, get_current_profile_id())
    return jsonify(ok=True, theme=theme)


@bp.route('/api/settings', methods=['PUT'])
def api_update_settings():
    try:
        data = request.get_json(silent=True)
        if data is None:
            return _json_invalide()
        if not isinstance(data, dict):
            return _json_invalide()
        if not data:
            return jsonify(error='Données manquantes'), 400
        if 'home_mode' in data and str(data.get('home_mode')) not in ('grid', 'launchpad'):
            return jsonify(error='home_mode invalide'), 400
        if 'launchpad_vignette' in data:
            data['launchpad_vignette'] = models.clamp_suite_vignette(
                data['launchpad_vignette'])
        if 'launchpad_blur' in data:
            data['launchpad_blur'] = models.clamp_suite_blur(
                data['launchpad_blur'])
        if 'launchpad_tint' in data:
            data['launchpad_tint'] = models.clamp_suite_tint(
                data['launchpad_tint'])
        profile_id = get_current_profile_id()
        allowed = {'title', 'theme', 'background_url',
                   'search_provider', 'grid_cols', 'grid_rows',
                   'camera_urls',
                   'refresh_interval',
                   'custom_accent', 'custom_bg', 'custom_card_bg', 'custom_text',
                   'home_mode', 'launchpad_vignette',
                   'launchpad_blur', 'launchpad_tint'}
        for k, v in data.items():
            if k in allowed:
                models.update_setting(k, str(v)[:500], profile_id)
        return jsonify(ok=True)
    except Exception as e:
        logger.error(f"Erreur mise à jour réglages: {e}")
        return jsonify(error='Erreur interne'), 500
