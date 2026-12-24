"""Routes pages HTML de Fabtrack."""

from flask import Blueprint, render_template, redirect, url_for
from models import get_db, get_historique_seuils_affiche, get_setup_status
from fabsuite_core.auth import admin_required
import annuaire_personnes

bp = Blueprint('pages', __name__)


def _redirect_if_setup_needed():
    status = get_setup_status()
    if status['needs_setup']:
        return redirect(url_for('pages.setup'))
    return None


@bp.route('/')
def index():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    return render_template('index.html', page='saisie')


@bp.route('/historique')
def historique():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    return render_template('historique.html', page='historique')


@bp.route('/statistiques')
def statistiques():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    return render_template(
        'statistiques.html',
        page='statistiques',
        historique_seuils=get_historique_seuils_affiche(),
    )


@bp.route('/parametres')
@admin_required
def parametres():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    db = get_db()
    try:
        referents_sans_fiche = db.execute(
            "SELECT COUNT(*) FROM referents "
            "WHERE COALESCE(TRIM(annuaire_id), '') = '' AND COALESCE(actif, 1) = 1"
        ).fetchone()[0]
    finally:
        db.close()
    return render_template(
        'parametres.html',
        page='parametres',
        annuaire_ajouter_url=annuaire_personnes.url_ajout_fiche(),
        referents_sans_fiche=referents_sans_fiche,
    )


@bp.route('/export')
def export_page():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    return render_template(
        'export.html',
        page='export',
        annuaire_ajouter_url=annuaire_personnes.url_ajout_fiche(),
    )


@bp.route('/calculateur')
def calculateur():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    return render_template('calculateur.html', page='calculateur')


@bp.route('/etat-machines')
def etat_machines():
    redirect_response = _redirect_if_setup_needed()
    if redirect_response:
        return redirect_response
    return render_template('etat_machines.html', page='etat_machines')


@bp.route('/setup')
@admin_required
def setup():
    status = get_setup_status()
    if not status['needs_setup']:
        return redirect(url_for('pages.index'))
    return render_template('setup.html', page='setup', setup_status=status)
