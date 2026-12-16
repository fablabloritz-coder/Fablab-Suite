"""PretGo — Blueprint : synchronisation de l'annuaire avec Pronote.

La préparation du diff est une action explicite (`?preparer=1`) ; aucune
synchronisation ne tourne en tâche de fond. L'application n'écrit que les
lignes cochées, après validation.
"""

from __future__ import annotations

import json

from flask import Blueprint, flash, redirect, render_template, request, url_for

from annuaire_sync import apply_selected, build_diff
from pronote_annuaire import AnnuaireUnavailable, fetch_students
from pronote_config import PRONOTE_SETTINGS_PATH, describe_sources
from pronote_gate import pronote_html_required
from utils import admin_required, get_app_db

bp = Blueprint('annuaire', __name__)


def _journal(conn, limit: int = 20):
    """Dernières synchros appliquées, détail JSON décodé."""
    rows = conn.execute(
        """SELECT * FROM annuaire_sync_log
           ORDER BY applied_at DESC, id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    entrees = []
    for row in rows:
        try:
            detail = json.loads(row['detail_json'] or '[]')
        except (TypeError, ValueError):
            detail = []
        entrees.append({'ligne': row, 'detail': detail})
    return entrees


def _resume(result) -> str:
    parts = []
    for cle, libelle in (
        ('ajouts', 'ajout(s)'),
        ('classes', 'classe(s) mise(s) à jour'),
        ('liens', 'rattachement(s)'),
        ('reactivations', 'réactivation(s)'),
        ('desactivations', 'désactivation(s)'),
        ('bloques', 'départ(s) bloqué(s)'),
    ):
        valeur = result.counts.get(cle, 0)
        if valeur:
            parts.append(f'{valeur} {libelle}')
    if result.ignores:
        parts.append(f'{result.ignores} ligne(s) ignorée(s)')
    if not parts:
        return 'Aucune ligne appliquée : la sélection ne correspondait plus au diff.'
    return 'Synchro appliquée : ' + ', '.join(parts) + '.'


@bp.route('/annuaire/synchronisation')
@admin_required
@pronote_html_required('personnes.personnes')
def synchronisation():
    conn = get_app_db()
    preparer = request.args.get('preparer') == '1'
    diff = None
    erreur = None
    erreur_titre = None
    echecs = []

    if preparer:
        try:
            eleves = fetch_students()
            echecs = list(getattr(eleves, "echecs", []) or [])
            if echecs:
                # Ne jamais calculer un diff sur une lecture partielle : une
                # classe illisible ne doit produire aucune desactivation.
                erreur = eleves.message_incomplet
                erreur_titre = "Diff non calculé : lecture Pronote incomplète"
            else:
                diff = build_diff(conn, eleves)
        except AnnuaireUnavailable as exc:
            erreur = str(exc)
            erreur_titre = "Synchro impossible"

    return render_template(
        'annuaire_sync.html',
        diff=diff,
        erreur=erreur,
        erreur_titre=erreur_titre,
        echecs=echecs,
        preparer=preparer,
        journal=_journal(conn),
        pronote=describe_sources(),
        config_url=PRONOTE_SETTINGS_PATH,
    )


@bp.route('/annuaire/synchronisation/appliquer', methods=['POST'])
@admin_required
@pronote_html_required('personnes.personnes')
def appliquer():
    conn = get_app_db()
    selection = request.form.getlist('lignes')
    if not selection:
        flash('Cochez au moins une ligne avant d’appliquer la synchro.', 'warning')
        return redirect(url_for('annuaire.synchronisation', preparer=1))

    try:
        eleves = fetch_students()
        echecs = list(getattr(eleves, "echecs", []) or [])
        if echecs:
            flash(eleves.message_incomplet, 'danger')
            return redirect(url_for('annuaire.synchronisation', preparer=1))
        diff = build_diff(conn, eleves)
    except AnnuaireUnavailable as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('annuaire.synchronisation', preparer=1))

    if diff.volume_alerte and request.form.get('confirmer_volume') != '1':
        flash(
            f"{len(diff.desactivations)} départs sont proposés d'un coup, un "
            "volume inhabituel. Vérifiez que le compte Pronote voit bien toutes "
            "les classes, puis cochez la confirmation de volume avant d'appliquer.",
            'warning',
        )
        return redirect(url_for('annuaire.synchronisation', preparer=1))

    try:
        result = apply_selected(conn, diff, selection)
        conn.commit()
    except Exception:  # noqa: BLE001
        conn.rollback()
        flash(
            "La synchro n'a pas pu être appliquée : aucune ligne n'a été "
            "modifiée. Réessayez, puis vérifiez la connexion Pronote si le "
            "problème persiste.",
            'danger',
        )
        return redirect(url_for('annuaire.synchronisation', preparer=1))

    categorie = 'success' if result.total else 'info'
    flash(_resume(result), categorie)
    return redirect(url_for('annuaire.synchronisation'))
