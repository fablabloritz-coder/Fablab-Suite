"""FabHome — Annuaire : écrans d'administration et API JSON interne.

Toutes les routes sont réservées à l'administrateur FabHome. Les autres
applications de la Suite liront l'Annuaire plus tard via
``annuaire.get_humains_for_apps()`` ou ``GET /api/annuaire/humains`` (même
garde administrateur, à adapter lors du branchement inter-apps).
"""

from __future__ import annotations

from flask import Blueprint, Response, abort, jsonify, redirect, render_template, request, url_for

import annuaire
import models
from fabsuite_core.auth import admin_required
from routes import get_current_profile_id
from routes.launcher import _theme, _theme_preference

bp = Blueprint('annuaire', __name__)


def _current_year():
    conn = models.get_db()
    try:
        return annuaire.current_school_year(conn)
    finally:
        conn.close()


def _base_context(**extra):
    settings = models.get_settings(get_current_profile_id())
    context = {
        'theme': _theme(settings),
        'theme_preference': _theme_preference(settings),
        'annee_scolaire': _current_year(),
        'acces_values': annuaire.ACCES_VALUES,
        'acces_labels': annuaire.ACCES_LABELS,
        'statut_values': annuaire.STATUT_VALUES,
        'statut_labels': annuaire.STATUT_LABELS,
        'rappel_annee': annuaire.get_year_reminder(),
    }
    context.update(extra)
    return context


def _form_values(source, human=None):
    human = human or {}
    return {
        'nom': source.get('nom', human.get('nom', '')),
        'prenom': source.get('prenom', human.get('prenom', '')),
        'courriel': source.get('courriel', human.get('courriel', '')),
        'type': source.get('type', human.get('type_code', '')),
        'classe': source.get('classe', human.get('classe', '')),
        'acces': source.get('acces', human.get('acces', 'aucun')),
        'statut': source.get('statut', human.get('statut', 'actif')),
        'telephone': source.get('telephone', human.get('telephone', '')),
        'note': source.get('note', human.get('note', '')),
        'profil': source.get('profil', human.get('profil_code', '')),
    }


@bp.route('/annuaire')
@admin_required
def index():
    q = request.args.get('q', '')
    type_code = request.args.get('type', '')
    classe = request.args.get('classe', '')
    statut = request.args.get('statut', '')
    humains = annuaire.list_humains(
        q=q, type_code=type_code, classe=classe, statut=statut)
    types = annuaire.list_types()
    type_labels = {item['code']: item['libelle'] for item in types}
    return render_template(
        'annuaire_liste.html',
        **_base_context(
            humains=humains,
            types=types,
            type_labels=type_labels,
            classes=annuaire.list_classes(),
            counts=annuaire.count_humains_by_status(),
            filters={'q': q, 'type': type_code, 'classe': classe,
                     'statut': statut},
            message=(request.args.get('ok') or '').strip(),
        ))


@bp.route('/annuaire/personne/<human_id>')
@admin_required
def detail(human_id):
    human = annuaire.get_humain(human_id)
    if not human:
        abort(404)
    return render_template(
        'annuaire_fiche.html',
        **_base_context(
            human=human,
            message=(request.args.get('ok') or '').strip(),
        ))


@bp.route('/annuaire/ajouter', methods=['GET', 'POST'])
@admin_required
def add():
    values = _form_values({})
    errors = []
    if request.method == 'POST':
        values = _form_values(request.form)
        human_id, errors = annuaire.create_humain(values)
        if human_id:
            return redirect(url_for('annuaire.detail', human_id=human_id,
                                    ok='Fiche créée dans l\'Annuaire.'))
    return render_template(
        'annuaire_form.html',
        **_base_context(
            values=values,
            errors=errors,
            types=annuaire.list_types(),
            profils=annuaire.list_profils(),
            is_edit=False,
            human=None,
            titre='Ajouter une personne',
        ))


@bp.route('/annuaire/personne/<human_id>/modifier', methods=['GET', 'POST'])
@admin_required
def edit(human_id):
    human = annuaire.get_humain(human_id)
    if not human:
        abort(404)
    errors = []
    if request.method == 'POST':
        values = _form_values(request.form, human)
        ok, errors = annuaire.update_humain(human_id, values)
        if ok:
            return redirect(url_for('annuaire.detail', human_id=human_id,
                                    ok='Fiche modifiée.'))
    else:
        values = _form_values({}, human)
    return render_template(
        'annuaire_form.html',
        **_base_context(
            values=values,
            errors=errors,
            types=annuaire.list_types(),
            profils=annuaire.list_profils(),
            is_edit=True,
            human=human,
            titre=f'Modifier {human["nom"]} {human["prenom"]}'.strip(),
        ))


@bp.route('/annuaire/types', methods=['GET', 'POST'])
@admin_required
def types():
    error = ''
    if request.method == 'POST':
        action = request.form.get('action', '')
        if action == 'ajouter':
            _, error = annuaire.add_type(request.form.get('libelle', ''))
            if not error:
                return redirect(url_for('annuaire.types', ok='Type ajouté.'))
        elif action == 'renommer':
            error = annuaire.rename_type(
                request.form.get('code', ''),
                request.form.get('libelle', ''))
            if not error:
                return redirect(url_for('annuaire.types', ok='Type renommé.'))
        else:
            error = 'Action inconnue.'
    return render_template(
        'annuaire_types.html',
        **_base_context(
            types=annuaire.list_types(),
            error=error,
            message=(request.args.get('ok') or '').strip(),
        ))


@bp.route('/annuaire/annee', methods=['GET', 'POST'])
@admin_required
def annee():
    error = ''
    if request.method == 'POST':
        action = request.form.get('action', 'dates')
        if action == 'dates':
            ok, error = annuaire.set_school_year_dates(
                request.form.get('date_debut', ''))
            if ok:
                annee_active = annuaire.get_school_year_info()['annee']
                return redirect(url_for(
                    'annuaire.annee',
                    ok=f'Dates enregistrées. Année active : {annee_active}. '
                       'L\'historique des classes est conservé.'))
        elif action == 'archiver':
            archive_ids = request.form.getlist('archiver')
            if not archive_ids:
                error = 'Cochez au moins une fiche active à archiver.'
            else:
                count = annuaire.archive_humains(archive_ids)
                if count:
                    return redirect(url_for(
                        'annuaire.annee',
                        ok=f'{count} fiche(s) archivée(s).'))
                error = 'Aucune fiche active sélectionnée.'
        elif action == 'masquer_rappel':
            annuaire.dismiss_year_reminder()
            next_path = request.form.get('next', '')
            if not next_path.startswith('/annuaire'):
                next_path = url_for('annuaire.index')
            return redirect(next_path)
        elif action == 'afficher_rappel':
            annuaire.show_year_reminder()
            return redirect(url_for(
                'annuaire.annee',
                ok='Rappel de rentrée réaffiché.'))
        elif action == 'rappel_reglage':
            enabled = '1' in request.form.getlist('rappel_actif')
            annuaire.set_reminder_enabled(enabled)
            return redirect(url_for(
                'annuaire.annee',
                ok='Rappel de rentrée activé.' if enabled
                else 'Rappel de rentrée désactivé.'))
        else:
            error = 'Action inconnue.'
    return render_template(
        'annuaire_annee.html',
        **_base_context(
            info=annuaire.get_school_year_info(),
            error=error,
            message=(request.args.get('ok') or '').strip(),
        ))


@bp.route('/annuaire/profils', methods=['GET', 'POST'])
@admin_required
def profils():
    error = ''
    selected = (request.args.get('profil') or '').strip()
    nouveau_nom = ''
    nouveau_desc = ''
    if request.method == 'POST':
        action = request.form.get('action', '')
        if action == 'creer_profil':
            nouveau_nom = request.form.get('nom', '')
            nouveau_desc = request.form.get('description', '')
            code, err = annuaire.create_profil(nouveau_nom, nouveau_desc)
            if code:
                return redirect(url_for(
                    'annuaire.profils', profil=code, ok='Profil créé.'))
            error = err
        elif action == 'enregistrer_profil':
            code = request.form.get('code', '')
            err = annuaire.update_profil(
                code, request.form.get('nom', ''),
                request.form.get('description', ''),
                request.form.getlist('droits'))
            if not err:
                return redirect(url_for(
                    'annuaire.profils', profil=code,
                    ok='Profil enregistré.'))
            error = err
            selected = code
        elif action == 'supprimer_profil':
            code = request.form.get('code', '')
            err = annuaire.delete_profil(code)
            if not err:
                return redirect(url_for(
                    'annuaire.profils', ok='Profil supprimé.'))
            error = err
            selected = code
        elif action == 'assigner_personne':
            code = request.form.get('code', '')
            err = annuaire.set_human_profil(
                request.form.get('human_id', ''), code)
            if not err:
                return redirect(url_for(
                    'annuaire.profils', profil=code,
                    ok='Personne assignée au profil.'))
            error = err
            selected = code
        elif action == 'retirer_personne':
            code = request.form.get('code', '')
            err = annuaire.set_human_profil(
                request.form.get('human_id', ''), '')
            if not err:
                return redirect(url_for(
                    'annuaire.profils', profil=code,
                    ok='Profil retiré : la personne n\'a plus aucun droit.'))
            error = err
            selected = code
        else:
            error = 'Action inconnue.'
    liste = annuaire.list_profils()
    if not selected and liste:
        selected = liste[0]['code']
    profil = annuaire.get_profil(selected)
    if not profil and liste:
        selected = liste[0]['code']
        profil = annuaire.get_profil(selected)
    personnes = (annuaire.list_humains_du_profil(selected)
                 if profil else [])
    autres = [h for h in annuaire.list_humains()
              if not profil or h.get('profil_code') != selected]
    nouveau = (request.args.get('nouveau') == '1'
               or (request.method == 'POST'
                   and request.form.get('action') == 'creer_profil'
                   and bool(error)))
    return render_template(
        'annuaire_profils.html',
        **_base_context(
            profils=liste,
            profil=profil,
            sections=(annuaire.get_profil_sections(selected)
                      if profil else []),
            personnes=personnes,
            autres_humains=autres,
            nouveau=nouveau,
            nouveau_nom=nouveau_nom,
            nouveau_desc=nouveau_desc,
            total_actions=len(annuaire.catalogue_actions()),
            annuaire_full_profile=annuaire.FULL_ACCESS_PROFILE,
            error=error,
            message=(request.args.get('ok') or '').strip(),
        ))


@bp.route('/annuaire/import/gabarit')
@admin_required
def import_template():
    """Téléchargement du gabarit CSV adapté aux types configurés."""
    text = annuaire.generate_csv_template()
    return Response(
        ('\ufeff' + text).encode('utf-8'),
        mimetype='text/csv; charset=utf-8',
        headers={
            'Content-Disposition':
                'attachment; filename="gabarit-annuaire.csv"',
            'Cache-Control': 'no-store',
        })


@bp.route('/annuaire/import', methods=['GET', 'POST'])
@admin_required
def import_csv():
    report = None
    csv_text = ''
    error = ''
    message = ''
    if request.method == 'POST':
        action = request.form.get('action', 'preview')
        csv_text = request.form.get('csv_text', '')
        upload = request.files.get('csv_file')
        if upload and upload.filename:
            raw = upload.read()
            try:
                csv_text = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                error = 'Le fichier doit être encodé en UTF-8.'
                csv_text = ''
        if not error and not csv_text.strip():
            error = 'Choisissez un fichier CSV ou collez son contenu.'
        if not error:
            if action == 'apply':
                report = annuaire.apply_import(csv_text)
                if report['applied']:
                    message = (
                        'Import validé et appliqué : '
                        f"{report['counts']['ajout']} ajout(s), "
                        f"{report['counts']['modification']} modification(s), "
                        f"{report['counts']['depart']} départ(s) en archive.")
                    if report['counts']['conflit']:
                        message += (
                            f" {report['counts']['conflit']} conflit(s) non "
                            'appliqué(s) : à trancher puis relancer un import.')
                else:
                    error = ('Rien n\'a été écrit : corrigez les blocages '
                             'signalés puis relancez l\'essai à blanc.')
            elif action == 'ajouter_types':
                preview = annuaire.analyze_import(csv_text)
                added = []
                for label in preview.get('types_inconnus', []):
                    code, type_error = annuaire.add_type(label)
                    if code:
                        added.append(label)
                    elif type_error:
                        error = type_error
                report = annuaire.analyze_import(csv_text)
                if not error:
                    if added:
                        message = (
                            'Type(s) ajouté(s) à la liste : '
                            + ', '.join(added)
                            + '. Essai à blanc relancé : rien n\'a été écrit.')
                    else:
                        message = ('Aucun type ajouté. Relancez l\'essai à blanc.')
                else:
                    error = ('Types non ajoutés : ' + error)
                if not report['ok'] and not error:
                    error = ('Import bloqué : rien ne sera écrit tant que les '
                             'erreurs signalées restent présentes.')
            else:
                report = annuaire.analyze_import(csv_text)
                if report['ok']:
                    message = ('Essai à blanc terminé : rien n\'a été écrit. '
                               'Vérifiez le rapport puis validez.')
                else:
                    error = ('Import bloqué : rien ne sera écrit tant que les '
                             'erreurs signalées restent présentes.')
    return render_template(
        'annuaire_import.html',
        **_base_context(
            report=report,
            csv_text=csv_text,
            error=error,
            message=message,
            columns=annuaire.CSV_COLUMNS,
            field_labels=annuaire.FIELD_LABELS,
            types=annuaire.list_types(),
        ))


# ── API JSON interne (lecture pour les futures apps) ──────────

@bp.route('/api/annuaire/humains')
@admin_required
def api_humains():
    """Lecture JSON de l'Annuaire : humains, types et année scolaire.

    Contrat pour les autres applications : chaque humain porte son ``id``
    stable et le libellé courant de son type. Recopier ``type_code`` et
    ``type_libelle`` dans les journaux/prêts au moment de l'écriture pour
    conserver le type de l'époque.
    """
    return jsonify(
        humains=annuaire.get_humains_for_apps(),
        types=annuaire.list_types(),
        annee_scolaire=_current_year(),
        acces=annuaire.ACCES_VALUES,
        statut=annuaire.STATUT_VALUES,
    )


@bp.route('/api/annuaire/profils')
@admin_required
def api_profils():
    """Contrat JSON : profils avec leurs droits et catalogue des actions."""
    return jsonify(
        profils=annuaire.get_profils_for_apps(),
        actions=annuaire.catalogue_actions(),
        sections=[{'id': key, 'nom': label}
                  for key, label in annuaire.ACTION_SECTIONS],
    )


@bp.route('/api/annuaire/humains/<human_id>')
@admin_required
def api_humain(human_id):
    human = annuaire.get_humain(human_id)
    if not human:
        return jsonify(error='Fiche introuvable'), 404
    return jsonify(humain=human)


@bp.route('/api/annuaire/humains/<human_id>/droits')
@admin_required
def api_humain_droits(human_id):
    human = annuaire.get_humain(human_id)
    if not human:
        return jsonify(error='Fiche introuvable'), 404
    return jsonify(
        humain_id=human_id,
        profil_code=human.get('profil_code') or '',
        profil_nom=human.get('profil_nom') or '',
        droits=annuaire.get_human_rights(human_id),
    )
