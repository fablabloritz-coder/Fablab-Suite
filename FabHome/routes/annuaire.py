"""FabHome — Annuaire : écrans d'administration et API JSON interne.

Les écrans et routes sont réservés à l'administrateur FabHome.
``GET /api/annuaire/humains`` accepte aussi le jeton partagé de la Suite
(``PRETGO_API_TOKEN``) pour la lecture serveur à serveur depuis PretGo.
"""

from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import sqlite3
from functools import wraps
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from flask import (
    Blueprint, Response, abort, current_app, jsonify, redirect,
    render_template, request, session, url_for,
)

import annuaire
import annuaire_champs
import annuaire_tri
import keycloak_comptes
import models
from fabsuite_core import annuaire_champs as socle_champs
from fabsuite_core.auth import admin_required
from routes import get_current_profile_id
from routes.launcher import _theme, _theme_preference

bp = Blueprint('annuaire', __name__)
logger = logging.getLogger(__name__)

_IMPORT_FIELD_LABELS = {
    'nom': ('nom', 'noms'),
    'prenom': ('prénom', 'prénoms'),
    'courriel': ('courriel', 'courriels'),
    'classe': ('classe', 'classes'),
    'statut': ('statut', 'statuts'),
    'telephone': ('téléphone', 'téléphones'),
    'note': ('note', 'notes'),
    'type': ('type', 'types'),
    'pronote_id': ('identifiant Pronote', 'identifiants Pronote'),
    'date_naissance': ('date de naissance', 'dates de naissance'),
}
_IMPORT_FIELD_ORDER = (
    'classe', 'telephone', 'nom', 'prenom', 'courriel', 'statut', 'note',
    'type', 'pronote_id', 'date_naissance',
)


def _fmt_nombre(valeur):
    return f'{int(valeur):,}'.replace(',', ' ')


def _pluriel(nombre, singulier, pluriel):
    return f'{_fmt_nombre(nombre)} {singulier if nombre <= 1 else pluriel}'


def _import_change_details(report):
    """Résumé des champs modifiés (ex. « 210 classes, 2 545 téléphones »)."""
    counts = {}
    for entry in report.get('changements') or []:
        champs = {change.get('champ') for change in entry.get('changes') or []}
        for champ in champs:
            if champ:
                counts[champ] = counts.get(champ, 0) + 1
    morceaux = []
    for champ in _IMPORT_FIELD_ORDER:
        nombre = counts.pop(champ, 0)
        if nombre:
            singulier, pluriel = _IMPORT_FIELD_LABELS[champ]
            morceaux.append(_pluriel(nombre, singulier, pluriel))
    for champ, nombre in sorted(counts.items()):
        if nombre:
            morceaux.append(_pluriel(nombre, str(champ), f'{champ}s'))
    return ', '.join(morceaux)


def _import_result_message(report, applied=False):
    """Message de résultat lisible : ce qui change passe avant le reste."""
    counts = report['counts']
    ajout = counts.get('ajout', 0)
    modif = counts.get('modification', 0)
    depart = counts.get('depart', 0)
    ignore = counts.get('ignore', 0)
    doublon = counts.get('doublon', 0)
    conflit = counts.get('conflit', 0)
    total = counts.get('total', 0)
    lignes_ignorees = []
    if ignore:
        lignes_ignorees.append(
            f"⏭️ {_pluriel(ignore, 'ligne ignorée', 'lignes ignorées')} "
            '(nom ou prénom avec un caractère exclu)')
    if doublon:
        lignes_ignorees.append(
            f"⏭️ {_pluriel(doublon, 'doublon ignoré', 'doublons ignorés')}")
    if conflit:
        lignes_ignorees.append(
            f"⚠️ {_pluriel(conflit, 'conflit non appliqué', 'conflits non appliqués')} "
            ': à trancher puis relancer un import')
    if modif == 0 and ajout == 0 and depart == 0:
        if total > 1:
            etat = f'les {_fmt_nombre(total)} fiches sont déjà à jour'
        elif total == 1:
            etat = 'la fiche est déjà à jour'
        else:
            etat = 'aucune fiche à mettre à jour'
        entre = (' ' + ' '.join(lignes_ignorees)) if lignes_ignorees else ''
        if applied:
            tete = f'✅ Rien à changer : {etat}.'
            return tete + (entre + '.' if entre else '')
        tete = f'✅ Essai à blanc : rien à changer, {etat}.'
        return tete + entre + " Rien n'a été écrit."
    morceaux = []
    if modif:
        details = _import_change_details(report)
        suffixe = f' ({details})' if details else ''
        morceaux.append(
            f"✏️ {_pluriel(modif, 'fiche mise à jour', 'fiches mises à jour')}"
            f'{suffixe}')
    morceaux.append(f"➕ {_pluriel(ajout, 'ajout', 'ajouts')}")
    morceaux.append(
        f"🗂️ {_pluriel(depart, 'départ en archive', 'départs en archive')}")
    morceaux.extend(lignes_ignorees)
    corps = ', '.join(morceaux)
    if applied:
        return f'✅ Import validé : {corps}.'
    return (f'✅ Essai à blanc : {corps}. Rien n\'a été écrit : '
            'vérifiez le rapport puis validez.')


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


def _etat_comptes_keycloak(force=False):
    """Liste Keycloak + état des rattachements, sans jamais bloquer l'écran."""
    try:
        etat = keycloak_comptes.lire_comptes(force=force)
    except Exception:
        logger.warning(
            "Annuaire : lecture des comptes Keycloak impossible", exc_info=True)
        etat = {
            'etat': 'indisponible',
            'comptes': [],
            'message': keycloak_comptes.MESSAGE_INJOIGNABLE,
            'modifiable': False,
            'source': '',
        }
    etat = dict(etat)
    humains = annuaire.list_humains()
    # Seules les fiches actives comptent : une fiche archivée ne capte plus
    # de compte Keycloak.
    par_sub = {h.get('keycloak_sub'): h for h in humains
               if h.get('keycloak_sub') and h.get('statut') == 'actif'}
    comptes = []
    for brut in etat.get('comptes') or []:
        compte = dict(brut)
        # Le compte admin partagé de la Suite reste hors Annuaire : il n'est
        # ni listé « à rattacher » ni proposé au rattachement.
        if keycloak_comptes.est_admin_partage(compte.get('username')):
            continue
        lien = par_sub.get(compte.get('sub'))
        compte['rattache_id'] = lien['id'] if lien else ''
        compte['rattache_nom'] = (
            f"{lien['nom']} {lien['prenom']}".strip() if lien else '')
        comptes.append(compte)
    etat['comptes'] = comptes
    etat['sans_personne'] = (
        [c for c in comptes if not c['rattache_id']]
        if etat.get('etat') == 'ok' else [])
    return etat


def _compte_depuis_saisie(comptes, saisie):
    cible = str(saisie or '').strip()
    if not cible:
        return None
    cible_fold = cible.casefold()
    for compte in comptes or ():
        if (compte.get('sub') == cible
                or str(compte.get('username') or '').casefold() == cible_fold):
            return compte
    return None


def _next_annuaire():
    """Destination interne après un rattachement (jamais une URL externe)."""
    candidat = (request.form.get('next') or '').strip()
    if (not candidat or '\\' in candidat or '//' in candidat
            or not (candidat == '/annuaire'
                    or candidat.startswith('/annuaire/'))):
        return url_for('annuaire.index')
    parties = urlsplit(candidat)
    if parties.scheme or parties.netloc:
        return url_for('annuaire.index')
    return candidat


def _redirect_annuaire(next_url, cle, message):
    parties = urlsplit(next_url)
    query = [(k, v) for k, v in parse_qsl(
        parties.query, keep_blank_values=True) if k != cle]
    query.append((cle, message))
    cible = urlunsplit((
        '', '', parties.path or url_for('annuaire.index'),
        urlencode(query), ''))
    return redirect(cible)


def _sections_droits(details):
    sections = []
    for droit in details:
        if not sections or sections[-1]['nom'] != droit['section_nom']:
            sections.append({'nom': droit['section_nom'], 'actions': []})
        sections[-1]['actions'].append(droit)
    return sections


def _profil_soumis_interdit(source, human=None):
    """Un compte sans annuaire.profils ne peut pas changer le profil."""
    from fabsuite_core.droits import a_droit
    if a_droit('annuaire.profils') or 'profil' not in source:
        return False
    attendu = ((human or {}).get('profil_code') or '').strip()
    return (source.get('profil') or '').strip() != attendu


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
    contient = request.args.get('contient', '')
    type_code = request.args.get('type', '')
    classe = request.args.get('classe', '')
    statut = request.args.get('statut', '')
    humains = annuaire.list_humains(
        q=q, type_code=type_code, classe=classe, statut=statut,
        contient=contient)
    archive_count = (sum(1 for human in humains
                         if human.get('statut') == 'actif')
                     if contient.strip() else 0)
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
            filters={'q': q, 'contient': contient, 'type': type_code,
                     'classe': classe, 'statut': statut},
            archive_count=archive_count,
            comptes_keycloak=_etat_comptes_keycloak(),
            next_url=request.full_path.rstrip('?'),
            message=(request.args.get('ok') or '').strip(),
            error=(request.args.get('err') or '').strip(),
        ))


@bp.route('/annuaire/archiver-filtre', methods=['POST'])
@admin_required
def archive_filter():
    """Archive les fiches actives du filtre « contient » (jamais supprimer)."""
    q = (request.form.get('q') or '').strip()
    contient = (request.form.get('contient') or '').strip()
    type_code = (request.form.get('type') or '').strip()
    classe = (request.form.get('classe') or '').strip()
    statut = (request.form.get('statut') or '').strip()
    params = {'q': q, 'contient': contient, 'type': type_code,
              'classe': classe, 'statut': statut}
    params = {key: value for key, value in params.items() if value}
    if not contient:
        return redirect(url_for(
            'annuaire.index',
            err="Le filtre « contient » est vide : aucune fiche n'a été "
                'archivée.',
            **params))
    humains = annuaire.list_humains(
        q=q, type_code=type_code, classe=classe, statut=statut,
        contient=contient)
    ids = [human['id'] for human in humains
           if human.get('statut') == 'actif']
    if not ids:
        return redirect(url_for(
            'annuaire.index',
            err="Aucune fiche active ne correspond au filtre « contient » : "
                "aucune fiche n'a été archivée.",
            **params))
    count = annuaire.archive_humains(ids)
    return redirect(url_for(
        'annuaire.index',
        ok=(f'{count} fiche(s) active(s) archivée(s). Aucune suppression '
            "définitive : elles restent dans l'Annuaire avec le statut "
            'Archivé. Une fiche archivée ne capte plus de compte Keycloak : '
            'le compte est détaché au passage ; le profil et les droits sont '
            "conservés et rien n'est envoyé à Keycloak."),
        **params))


@bp.route('/annuaire/rattacher-compte')
@admin_required
def rattacher_compte():
    """Écran guidé : rattacher un compte Keycloak à une fiche active.

    Réutilise le rattachement explicite existant (POST
    ``annuaire.compte_keycloak``) ; aucun rattachement automatique n'est fait.
    """
    compte_saisi = (request.args.get('compte') or '').strip()
    if not compte_saisi:
        compte_saisi = str(session.get('oidc_username') or '').strip()
    etat = _etat_comptes_keycloak()
    admin_partage = keycloak_comptes.est_admin_partage(compte_saisi)
    compte = None
    if not admin_partage:
        compte = _compte_depuis_saisie(
            etat.get('comptes') or [], compte_saisi)
    q = (request.args.get('q') or '').strip()
    humains, total = [], 0
    if q and compte:
        trouves = annuaire.list_humains(q=q, statut='actif')
        total = len(trouves)
        humains = trouves[:30]
    return render_template(
        'annuaire_rattacher_compte.html',
        **_base_context(
            comptes_keycloak=etat,
            compte=compte,
            compte_saisi=compte_saisi,
            admin_partage=admin_partage,
            q=q,
            humains=humains,
            total_resultats=total,
            message=(request.args.get('ok') or '').strip(),
            error=(request.args.get('err') or '').strip(),
        ))


def _render_fiche_absente(human_id):
    """Page propre pour un lien vers une fiche absente ou supprimée."""
    return render_template(
        'annuaire_fiche_absente.html',
        **_base_context(
            human_id=human_id,
            message=(request.args.get('ok') or '').strip(),
            error=(request.args.get('err') or '').strip(),
        )), 404


@bp.route('/annuaire/personne/<human_id>')
@admin_required
def detail(human_id):
    human = annuaire.get_humain(human_id)
    if not human:
        return _render_fiche_absente(human_id)
    etat_comptes = _etat_comptes_keycloak()
    compte_trouve = None
    if human.get('keycloak_sub') and etat_comptes.get('etat') == 'ok':
        compte_trouve = next(
            (c for c in etat_comptes.get('comptes') or []
             if c.get('sub') == human.get('keycloak_sub')), None)
    compte_absent = (bool(human.get('keycloak_sub'))
                     and etat_comptes.get('etat') == 'ok'
                     and compte_trouve is None)
    details_droits = annuaire.get_human_rights_details(human_id)
    return render_template(
        'annuaire_fiche.html',
        **_base_context(
            human=human,
            droits_humain=details_droits,
            sections_droits=_sections_droits(details_droits),
            comptes_keycloak=etat_comptes,
            compte_keycloak_absent=compte_absent,
            next_url=request.path,
            message=(request.args.get('ok') or '').strip(),
            error=(request.args.get('err') or '').strip(),
        ))


@bp.route('/annuaire/personne/<human_id>/compte-keycloak', methods=['POST'])
@admin_required
def compte_keycloak(human_id):
    """Rattache ou détache le compte Keycloak d'une fiche (jamais Keycloak)."""
    human = annuaire.get_humain(human_id)
    if not human:
        return _redirect_annuaire(
            url_for('annuaire.index'), 'err',
            "Fiche absente : cette fiche n'existe plus dans l'Annuaire. "
            "Aucune modification n'a été enregistrée.")
    action = (request.form.get('action') or '').strip()
    next_url = _next_annuaire()
    etat = _etat_comptes_keycloak(force=True)
    if etat.get('etat') != 'ok' or not etat.get('modifiable'):
        return _redirect_annuaire(
            next_url, 'err',
            "Keycloak injoignable : le rattachement et le détachement sont "
            "désactivés. Aucune modification n'a été enregistrée.")
    nom = f"{human['nom']} {human['prenom']}".strip()
    if action == 'rattacher':
        saisie = request.form.get('compte', '')
        if keycloak_comptes.est_admin_partage(saisie):
            return _redirect_annuaire(
                next_url, 'err',
                'Le compte administrateur partagé de la Suite reste hors '
                "Annuaire : il ne se rattache à aucune fiche.")
        if human.get('statut') != 'actif':
            return _redirect_annuaire(
                next_url, 'err',
                'Fiche archivée : elle ne peut plus recevoir de compte '
                'Keycloak. Remettez-la au statut Actif avant de rattacher '
                'un compte.')
        compte = _compte_depuis_saisie(
            etat.get('comptes') or [], saisie)
        if not compte:
            return _redirect_annuaire(
                next_url, 'err',
                'Compte Keycloak introuvable : choisissez un compte dans '
                'la liste.')
        erreur = annuaire.set_human_compte_keycloak(
            human_id, compte.get('sub', ''), compte.get('username', ''))
        if erreur:
            return _redirect_annuaire(next_url, 'err', erreur)
        return _redirect_annuaire(
            next_url, 'ok',
            f"Compte Keycloak « {compte.get('username', '')} » rattaché à "
            f"{nom}. Le profil et les droits de la personne n'ont pas été "
            "modifiés.")
    if action == 'detacher':
        if not human.get('keycloak_sub'):
            return _redirect_annuaire(
                next_url, 'err',
                'Aucun compte Keycloak rattaché à cette personne.')
        erreur = annuaire.set_human_compte_keycloak(human_id, '', '')
        if erreur:
            return _redirect_annuaire(next_url, 'err', erreur)
        return _redirect_annuaire(
            next_url, 'ok',
            "Compte Keycloak détaché : cette personne n'a plus de compte "
            "SSO rattaché. Son profil et ses droits ne changent pas.")
    return _redirect_annuaire(next_url, 'err', 'Action inconnue.')


def _jeton_soumission():
    """Jeton aléatoire court, stocké dans le formulaire d'ajout."""
    return secrets.token_urlsafe(24)


@bp.route('/annuaire/ajouter', methods=['GET', 'POST'])
@admin_required
def add():
    values = _form_values({})
    errors = []
    token = _jeton_soumission()
    if request.method == 'POST':
        if _profil_soumis_interdit(request.form):
            from fabsuite_core.droits import refus_droit
            return refus_droit('annuaire.profils')
        values = _form_values(request.form)
        from fabsuite_core.droits import a_droit
        if not a_droit('annuaire.profils'):
            values['profil'] = ''
        token = (request.form.get('_submission_token') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', token):
            token = ''
        deja_traitee = False
        try:
            if token:
                human_id, errors, deja_traitee = (
                    annuaire.create_humain_idempotent(values, token))
            else:
                human_id, errors = annuaire.create_humain(values)
        except sqlite3.Error:
            logger.exception("Annuaire : création de fiche impossible")
            human_id = None
            errors = [
                "L'enregistrement de la fiche a échoué à cause d'une "
                "erreur de base de données. Réessayez dans un instant."]
        if human_id:
            if deja_traitee:
                return redirect(url_for(
                    'annuaire.detail', human_id=human_id,
                    ok="Cette fiche a déjà été créée : aucune nouvelle "
                       "fiche n'a été ajoutée."))
            return redirect(url_for('annuaire.detail', human_id=human_id,
                                    ok='Fiche créée dans l\'Annuaire.'))
        if not token:
            token = _jeton_soumission()
    return render_template(
        'annuaire_form.html',
        **_base_context(
            values=values,
            errors=errors,
            submission_token=token,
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
        return _render_fiche_absente(human_id)
    errors = []
    if request.method == 'POST':
        if _profil_soumis_interdit(request.form, human):
            from fabsuite_core.droits import refus_droit
            return refus_droit('annuaire.profils')
        values = _form_values(request.form, human)
        from fabsuite_core.droits import a_droit
        if not a_droit('annuaire.profils'):
            values['profil'] = (human.get('profil_code') or '').strip()
        try:
            ok, errors = annuaire.update_humain(human_id, values)
        except sqlite3.Error:
            logger.exception("Annuaire : modification de fiche impossible")
            ok = False
            errors = [
                "L'enregistrement de la fiche a échoué à cause d'une "
                "erreur de base de données. Réessayez dans un instant."]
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


def _conditions_depuis_formulaire(form):
    champs = form.getlist('cond_champ')
    operateurs = form.getlist('cond_operateur')
    valeurs = form.getlist('cond_valeur')
    conditions = []
    for index, champ in enumerate(champs):
        operateur = operateurs[index] if index < len(operateurs) else ''
        valeur = valeurs[index] if index < len(valeurs) else ''
        if not str(champ or '').strip():
            continue
        conditions.append({
            'champ': str(champ).strip(),
            'operateur': str(operateur).strip(),
            'valeur': str(valeur or '').strip(),
        })
    return conditions


def _vue_apercu_tri(apercu):
    """Prépare l'affichage de l'aperçu (aucune écriture)."""
    regles = apercu.get('regles') or []
    simulation = apercu.get('simulation') or {}
    par_regle = simulation.get('par_regle') or {}
    details = []
    for regle in regles:
        bloc = par_regle.get(regle['id']) or {}
        comptes = bloc.get('comptes') or []
        details.append({
            'regle': regle,
            'comptes': comptes,
            'nb': len(comptes),
        })
    return {
        'regles': regles,
        'details': details,
        'actif': apercu.get('actif') or {},
        'simulation': simulation,
        'nb_regles': apercu.get('nb_regles', 0),
        'nb_actives': apercu.get('nb_actives', 0),
        'nb_fiches': apercu.get('nb_fiches', 0),
        'nb_pretgo': apercu.get('nb_pretgo', 0),
        'avertissement': apercu.get('avertissement', ''),
        'seuil_ancien_compte_mois': apercu.get(
            'seuil_ancien_compte_mois',
            annuaire_tri.SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT),
    }


_SESSION_BILAN_TRI = 'annuaire_tri_bilan'


def _vue_bilan_tri(bilan):
    """Prépare le bilan lisible du bouton « Appliquer » (actions + compteurs)."""
    if not isinstance(bilan, dict):
        return None
    actions = []
    for code, definition in annuaire_tri.ACTIONS.items():
        actions.append({
            'code': code,
            'icone': definition.get('icone', ''),
            'libelle': definition.get('court') or code,
            'nb': int((bilan.get('compteurs_actions') or {}).get(code, 0)),
        })
    correspondance = bilan.get('correspondance') or {}
    avant = correspondance.get('avant') or {}
    apres = correspondance.get('apres') or {}
    labels = {
        'pretgo': (
            ('total', 'Personnes comptées'),
            ('actifs', 'Comptes actifs'),
            ('reliees', 'Reliées'),
            ('a_confirmer', 'À confirmer'),
            ('ambigues', 'Ambiguës'),
            ('sans_fiche', 'Sans fiche'),
            ('sans_fiche_a_rattacher', 'À rattacher'),
            ('ignores', 'Ignorés'),
            ('techniques', 'Techniques / tests'),
        ),
        'fabtrack': (
            ('total', 'Lignes comptées'),
            ('rattaches', 'Rattachées'),
            ('a_verifier', 'À vérifier'),
            ('non_rattaches', 'Non rattachées'),
            ('ignores', 'Ignorés'),
            ('techniques', 'Techniques / tests'),
        ),
        'fabtrack_sous': (
            ('total', 'Lignes comptées'),
            ('rattaches', 'Rattachées'),
            ('a_verifier', 'À vérifier'),
            ('non_rattaches', 'Non rattachées'),
        ),
    }
    apps = []
    for code, nom in (('pretgo', 'PretGo'), ('fabtrack', 'FabTrack')):
        av = avant.get(code) or {}
        ap = apres.get(code) or {}
        etat = ap if ap.get('disponible') else av
        lignes = []
        erreur = str((ap if not ap.get('disponible') else av).get('erreur') or '')
        if etat.get('disponible'):
            ca = av.get('compteurs') or {}
            cp = ap.get('compteurs') or {}
            if code == 'fabtrack':
                ca = ca.get('total') or {}
                cp = cp.get('total') or {}
            for cle, label in labels[code]:
                va = int(ca.get(cle) or 0)
                vp = int(cp.get(cle) or 0)
                lignes.append({
                    'label': label, 'avant': va, 'apres': vp,
                    'delta': vp - va,
                })
            if code == 'pretgo':
                # Compteurs du filtre « Comptes actifs seulement » de l'écran.
                csa = av.get('compteurs_actifs') or {}
                csp = ap.get('compteurs_actifs') or {}
                if csa or csp:
                    for cle, label in labels['pretgo']:
                        va = int(csa.get(cle) or 0)
                        vp = int(csp.get(cle) or 0)
                        lignes.append({
                            'label': 'Actifs seulement — ' + label,
                            'avant': va, 'apres': vp, 'delta': vp - va,
                        })
            else:
                # Ventilation affichée par l'écran FabTrack : référents et
                # préparateurs, en plus du total.
                for sous, sous_label in (
                    ('referents', 'Référents'),
                    ('preparateurs', 'Préparateurs'),
                ):
                    csa = (avant.get(code) or {}).get('compteurs', {}).get(sous) or {}
                    csp = (apres.get(code) or {}).get('compteurs', {}).get(sous) or {}
                    for cle, label in labels['fabtrack_sous']:
                        va = int(csa.get(cle) or 0)
                        vp = int(csp.get(cle) or 0)
                        lignes.append({
                            'label': sous_label + ' — ' + label,
                            'avant': va, 'apres': vp, 'delta': vp - va,
                        })
        apps.append({
            'code': code, 'nom': nom, 'disponible': bool(lignes),
            'lignes': lignes, 'erreur': erreur,
        })
    return {
        'actions': actions,
        'apps': apps,
        'total': int(bilan.get('total') or 0),
        'ajoutes': int(bilan.get('ajoutes') or 0),
        'changes': int(bilan.get('changes') or 0),
        'retires': int(bilan.get('retires') or 0),
        'modifies': int(bilan.get('modifies') or 0),
        'regles_actives': int(bilan.get('regles_actives') or 0),
    }


@bp.route('/annuaire/regles-tri', methods=['GET', 'POST'])
@admin_required
def regles_tri():
    """Écran Admin des règles de tri (aperçu et application séparés)."""
    error = ''
    if request.method == 'POST':
        action = request.form.get('action', '')
        if action == 'creer':
            regle_id, err = annuaire_tri.creer_regle(
                request.form.get('nom', ''),
                _conditions_depuis_formulaire(request.form),
                request.form.get('action_regle', ''),
                actif=False)
            if regle_id:
                return redirect(url_for(
                    'annuaire.regles_tri',
                    ok='Règle créée, désactivée par défaut.'))
            error = err
        elif action == 'modifier':
            ok, err = annuaire_tri.modifier_regle(
                request.form.get('regle_id', ''),
                request.form.get('nom', ''),
                _conditions_depuis_formulaire(request.form),
                request.form.get('action_regle', ''))
            if ok:
                return redirect(url_for(
                    'annuaire.regles_tri', ok='Règle modifiée.'))
            error = err
        elif action == 'basculer':
            actif, err = annuaire_tri.basculer_regle(
                request.form.get('regle_id', ''))
            if err:
                error = err
            else:
                return redirect(url_for(
                    'annuaire.regles_tri',
                    ok=('Règle activée. Lancez « Appliquer » pour classer les '
                        'comptes.' if actif else
                        'Règle désactivée : ses classements sont retirés. '
                        'Relancez « Appliquer » pour reclasser avec les '
                        'autres règles actives.')))
        elif action == 'supprimer':
            ok, err = annuaire_tri.supprimer_regle(
                request.form.get('regle_id', ''))
            if ok:
                return redirect(url_for(
                    'annuaire.regles_tri', ok='Règle supprimée.'))
            error = err
        elif action in ('monter', 'descendre'):
            ok, err = annuaire_tri.deplacer_regle(
                request.form.get('regle_id', ''),
                -1 if action == 'monter' else 1)
            if ok:
                return redirect(url_for(
                    'annuaire.regles_tri', ok='Ordre d\'application mis à jour.'))
            error = err
        elif action == 'seuil_ancien_compte':
            ok, err = annuaire_tri.set_seuil_ancien_compte(
                request.form.get('seuil_mois', ''))
            if ok:
                return redirect(url_for(
                    'annuaire.regles_tri',
                    apercu='1',
                    ok=('Seuil « ancien compte » mis à jour : '
                        f'{annuaire_tri.get_seuil_ancien_compte()} mois. '
                        "L'aperçu a été recalculé.")))
            error = err
        elif action == 'appliquer':
            resultat = annuaire_tri.appliquer_regles()
            if not resultat.get('ok'):
                error = resultat.get('erreur') or 'Application impossible.'
            else:
                morceaux = [
                    f"{resultat['total']} compte(s) classé(s) par "
                    f"{resultat['regles_actives']} règle(s) active(s)",
                ]
                if resultat.get('modifies'):
                    morceaux.append(f"{resultat['modifies']} modification(s)")
                else:
                    morceaux.append('aucune modification')
                session[_SESSION_BILAN_TRI] = resultat.get('bilan') or {}
                return redirect(url_for(
                    'annuaire.regles_tri',
                    ok=('✅ Application terminée : ' + ', '.join(morceaux)
                        + '. Bilan ci-dessous. Aucun lien de correspondance '
                        "n'a été créé ni modifié.")))
        else:
            error = 'Action inconnue.'

    apercu_brut = annuaire_tri.simuler_apercu()
    apercu = _vue_apercu_tri(apercu_brut)
    bilan_vue = _vue_bilan_tri(session.pop(_SESSION_BILAN_TRI, None))
    return render_template(
        'annuaire_regles_tri.html',
        **_base_context(
            regles=apercu['regles'],
            apercu=apercu,
            bilan_vue=bilan_vue,
            montrer_apercu=(
                request.args.get('apercu') == '1'
                or request.method == 'POST' and bool(error)),
            actions=annuaire_tri.ACTIONS,
            seuil_ancien_compte_mois=apercu['seuil_ancien_compte_mois'],
            seuil_min=annuaire_tri.SEUIL_ANCIEN_COMPTE_MOIS_MIN,
            seuil_max=annuaire_tri.SEUIL_ANCIEN_COMPTE_MOIS_MAX,
            conditions_vocab=annuaire_tri.CONDITIONS,
            condition_order=annuaire_tri.CONDITION_ORDER,
            operateurs_libelles=annuaire_tri.OPERATEURS_LIBELLES,
            type_libelles=annuaire_tri.TYPE_LIBELLES,
            situation_libelles=annuaire_tri.SITUATION_LIBELLES,
            tri_config={
                'conditions': annuaire_tri.CONDITIONS,
                'operateurs': annuaire_tri.OPERATEURS_LIBELLES,
                'types': annuaire_tri.TYPE_LIBELLES,
                'situations': annuaire_tri.SITUATION_LIBELLES,
            },
            error=error,
            message=(request.args.get('ok') or '').strip(),
        ))


@bp.route('/annuaire/champs-lies', methods=['GET', 'POST'])
@admin_required
def champs_lies():
    """Écran Admin : quelle liste de l'Annuaire alimente chaque champ d'app."""
    error = ''
    if request.method == 'POST':
        action = request.form.get('action', '')
        if action == 'enregistrer':
            cle = request.form.get('cle', '')
            err = annuaire_champs.enregistrer_champ(
                cle,
                request.form.get('source_mode', 'tout'),
                request.form.getlist('source_valeurs'),
                request.form.get('choix_multiple') in ('1', 'true', 'on', 'oui'),
                request.form.get('texte_libre') in ('1', 'true', 'on', 'oui'),
            )
            if not err:
                return redirect(url_for(
                    'annuaire.champs_lies',
                    ok=(f'Règle enregistrée pour « {cle} ». '
                        'Les applications qui lisent ce champ suivent au '
                        'prochain rechargement.'),
                ))
            error = err
        else:
            error = 'Action inconnue.'
    types = annuaire.list_types()
    profils = [
        {'code': item['code'], 'nom': item['nom']}
        for item in annuaire.list_profils()
    ]
    libelles_types = {item['code']: item['libelle'] for item in types}
    libelles_profils = {item['code']: item['nom'] for item in profils}
    champs = []
    for regle in annuaire_champs.lister_champs():
        vu = dict(regle)
        vu['resume'] = socle_champs.resume_regle(
            regle, libelles_types, libelles_profils
        )
        champs.append(vu)
    return render_template(
        'annuaire_champs_lies.html',
        **_base_context(
            champs=champs,
            types=types,
            profils=profils,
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
    error = (request.args.get('err') or '').strip()
    message = (request.args.get('ok') or '').strip()
    if request.method == 'POST':
        action = request.form.get('action', 'preview')
        if action == 'regler_ignore':
            reglage_actif = '1' in request.form.getlist(
                'import_ignore_actif')
            reglage_err = annuaire.set_import_ignore_settings(
                reglage_actif, request.form.get('import_ignore_chars', ''))
            if reglage_err:
                return redirect(url_for('annuaire.import_csv',
                                        err=reglage_err))
            reglage = annuaire.get_import_ignore_settings()
            if reglage['actif']:
                ok_msg = (
                    'Réglage enregistré : les fiches dont le nom ou le prénom '
                    f"contient « {reglage['chars']} » seront ignorées à "
                    "l'essai à blanc et à l'import. Aucune écriture n'a été "
                    'faite.')
            else:
                ok_msg = (
                    'Réglage enregistré : aucune fiche ignorée selon son nom '
                    "ou son prénom. Aucune écriture n'a été faite.")
            return redirect(url_for('annuaire.import_csv', ok=ok_msg))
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
            try:
                if action == 'apply':
                    report = annuaire.apply_import(csv_text)
                    if report['applied']:
                        message = _import_result_message(report, applied=True)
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
                        message = _import_result_message(report, applied=False)
                    else:
                        error = ('Import bloqué : rien ne sera écrit tant que les '
                                 'erreurs signalées restent présentes.')
            except sqlite3.Error:
                logger.exception(
                    'Annuaire : import CSV impossible (base en lecture seule '
                    'ou inaccessible)')
                report = None
                error = (
                    'Import impossible : la base de données est en lecture '
                    'seule ou inaccessible. Aucune fiche n\'a été écrite ni '
                    'modifiée. Vérifiez les droits du dossier de données puis '
                    'relancez l\'essai à blanc.')
    return render_template(
        'annuaire_import.html',
        **_base_context(
            report=report,
            csv_text=csv_text,
            error=error,
            message=message,
            columns=annuaire.CSV_COLUMNS,
            optional_columns=annuaire.OPTIONAL_CSV_COLUMNS,
            field_labels=annuaire.FIELD_LABELS,
            types=annuaire.list_types(),
            import_ignore=annuaire.get_import_ignore_settings(),
        ))


# ── API JSON interne (lecture pour les futures apps) ──────────

def _jeton_inter_apps_valide():
    """Accepte le jeton partagé de la Suite pour la lecture serveur à serveur."""
    attendu = (
        current_app.config.get('PRETGO_API_TOKEN')
        or os.environ.get('PRETGO_API_TOKEN')
        or ''
    )
    attendu = str(attendu).strip()
    if not attendu:
        return False
    fourni = (request.headers.get('X-FabSuite-Token') or '').strip()
    if not fourni:
        autorisation = (request.headers.get('Authorization') or '').strip()
        if autorisation.lower().startswith('bearer '):
            fourni = autorisation[7:].strip()
    if not fourni:
        return False
    return hmac.compare_digest(
        fourni.encode('utf-8'), attendu.encode('utf-8')
    )


def _admin_ou_jeton_inter_apps(view):
    """Garde admin habituelle, ou jeton partagé pour un appel serveur à serveur."""
    garde = admin_required(view)

    @wraps(view)
    def wrapped(*args, **kwargs):
        if _jeton_inter_apps_valide():
            return view(*args, **kwargs)
        return garde(*args, **kwargs)

    wrapped.fabsuite_admin_required = True
    return wrapped


@bp.route('/api/annuaire/humains')
@_admin_ou_jeton_inter_apps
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


@bp.route('/api/annuaire/champs-lies')
@_admin_ou_jeton_inter_apps
def api_champs_lies():
    """Règles des champs d'apps liés à l'Annuaire (admin ou jeton partagé)."""
    return jsonify(
        version=1,
        champs=annuaire_champs.get_champs_pour_apps(),
    )


@bp.route('/api/annuaire/regles-tri/classements')
@_admin_ou_jeton_inter_apps
def api_regles_classements():
    """Classements appliqués (lecture admin ou jeton inter-apps)."""
    return jsonify(annuaire_tri.classements_pour_apps())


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
    details = annuaire.get_human_rights_details(human_id)
    return jsonify(
        humain_id=human_id,
        profil_code=human.get('profil_code') or '',
        profil_nom=human.get('profil_nom') or '',
        droits=annuaire.get_human_rights(human_id),
        droits_details=details,
        keycloak_sub=human.get('keycloak_sub') or '',
        keycloak_username=human.get('keycloak_username') or '',
    )


@bp.route('/api/annuaire/comptes/<path:sub>/droits')
@_admin_ou_jeton_inter_apps
def api_compte_droits(sub):
    """Droits d'un compte Keycloak, pour les autres applications de la Suite.

    Lecture seule. Le compte admin partagé (hors Annuaire) garde tous les
    droits ; un compte sans fiche active, sans profil ou avec un profil sans
    case n'obtient que les droits cochés. Retourne ``admin_partage`` pour que
    chaque application applique la même règle, sans écrire aucune donnée.
    """
    sub = (sub or '').strip()
    username = (request.args.get('username') or '').strip()
    if not sub:
        return jsonify(error='Identifiant de compte manquant'), 400
    try:
        import keycloak_comptes

        admin_partage = keycloak_comptes.est_admin_partage(username)
    except Exception:
        admin_partage = False
    if admin_partage:
        return jsonify(
            compte={'sub': sub, 'username': username},
            admin_partage=True,
            fiche_id='',
            profil_code='',
            profil_nom='',
            droits=[],
        )
    fiche = annuaire.find_humain_pour_compte_keycloak(sub)
    if not fiche:
        return jsonify(
            compte={'sub': sub, 'username': username},
            admin_partage=False,
            fiche_id='',
            profil_code='',
            profil_nom='',
            droits=[],
        )
    fiche_id = str(fiche.get('id') or '')
    return jsonify(
        compte={'sub': sub, 'username': username},
        admin_partage=False,
        fiche_id=fiche_id,
        profil_code=fiche.get('profil_code') or '',
        profil_nom=fiche.get('profil_nom') or '',
        droits=annuaire.get_human_rights(fiche_id),
    )
