"""PretGo — Blueprint : liste rouge des emprunteurs.

La liste rouge est un signalement administratif, facultatif, rattaché à la
fiche de la personne dans l'Annuaire FabHome (règle de champ lié
``pretgo.liste_rouge.personne``). Elle ne bloque pas un prêt : elle impose la
ressaisie du mot de passe administrateur au moment de la création du prêt.

Les signalements historiques enregistrés sur une personne locale restent
lisibles et retirables ; les prêts déjà enregistrés ne sont jamais modifiés.
Le signalement n'est lié ni à la classe ni à l'année scolaire : la
synchronisation de rentrée ne le touche pas.
"""
from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from fabsuite_core.identity import auteur_courant
from utils import admin_required, get_app_db
import annuaire_personnes as annuaire

bp = Blueprint('liste_rouge', __name__)

RAISON_MAX = 500


def _noms_courants():
    try:
        return annuaire.noms_courants() or {}
    except Exception:
        return {}


def _nom_entree(row, noms, fiche_id=''):
    """Nom lisible : nom courant de l'Annuaire, sinon nom local, sinon fiche."""
    courant = noms.get(str(fiche_id or '').strip()) if fiche_id else None
    if courant and str(courant.get('nom_complet') or '').strip():
        return str(courant.get('nom_complet')).strip()
    local = ' '.join(
        part for part in (
            str(row['nom'] or '').strip(),
            str(row['prenom'] or '').strip(),
        ) if part
    )
    if local:
        return local
    if fiche_id:
        return f'Fiche {fiche_id}'
    return 'Personne inconnue'


@bp.route('/admin/liste-rouge')
@admin_required
def admin_liste_rouge():
    """Afficher les personnes signalées (fiches Annuaire et legacy local)."""
    conn = get_app_db()
    rows = conn.execute('''
        SELECT lr.id, lr.personne_id, lr.annuaire_id, lr.raison, lr.ajoute_le,
               lr.ajoute_par, lr.ajoute_par_identifiant,
               p.nom, p.prenom, p.classe, p.categorie, p.actif,
               p.annuaire_id AS p_annuaire_id
        FROM liste_rouge lr
        LEFT JOIN personnes p ON p.id = lr.personne_id
        ORDER BY (p.actif IS NULL) DESC, p.actif DESC, lr.ajoute_le DESC,
                 p.nom COLLATE NOCASE, p.prenom COLLATE NOCASE, lr.id DESC
    ''').fetchall()
    noms = _noms_courants()
    entrees = []
    for row in rows:
        entree = dict(row)
        fiche_id = str(
            entree.get('annuaire_id') or entree.get('p_annuaire_id') or ''
        ).strip()
        entree['annuaire_id'] = fiche_id
        entree['nom_affiche'] = _nom_entree(entree, noms, fiche_id)
        if entree.get('personne_id') is None:
            entree['actif'] = True
        else:
            entree['actif'] = bool(entree.get('actif'))
        entrees.append(entree)
    return render_template(
        'liste_rouge.html',
        entrees=entrees,
        actifs=sum(1 for entree in entrees if entree['actif']),
        inactifs=sum(1 for entree in entrees if not entree['actif']),
        annuaire_ajouter_url=annuaire.url_ajout_fiche(),
    )


@bp.route('/admin/liste-rouge/ajouter', methods=['POST'])
@admin_required
def ajouter_liste_rouge():
    """Ajouter une fiche Annuaire, ou remplacer le motif si déjà signalée."""
    conn = get_app_db()
    fiche_id = (
        request.form.get('annuaire_id')
        or request.form.get('fiche_id')
        or ''
    ).strip()
    personne_id = request.form.get('personne_id', type=int)
    raison = (request.form.get('raison') or '').strip()

    if not fiche_id and not personne_id:
        flash('Sélectionnez une fiche dans l\'Annuaire à ajouter à la liste rouge.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    if not raison:
        flash('Le motif du signalement est obligatoire.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))
    if len(raison) > RAISON_MAX:
        flash(f'Le motif ne peut pas dépasser {RAISON_MAX} caractères.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    maintenant = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    # Contrat docs/IDENTITY.md §3 : identifiant stable + nom affiché instantané.
    auteur_identifiant, auteur_nom = auteur_courant()
    auteur_nom = auteur_nom or 'admin'
    noms = _noms_courants()

    if fiche_id:
        fiche = annuaire.fiche_liste_rouge(conn, fiche_id)
        if not fiche:
            flash(
                "Cette fiche de l'Annuaire n'est pas disponible pour la "
                "liste rouge. Vérifiez la règle du champ lié ou mettez "
                "l'Annuaire à jour.",
                'danger',
            )
            return redirect(url_for('liste_rouge.admin_liste_rouge'))
        local_id = fiche.get('personne_id') or None
        if local_id is not None:
            local_id = int(local_id)
        nom_affiche = str(fiche.get('nom') or '').strip() or f'Fiche {fiche_id}'
        existante = conn.execute(
            'SELECT id FROM liste_rouge WHERE annuaire_id = ?',
            (fiche_id,),
        ).fetchone()
        if not existante and local_id is not None:
            existante = conn.execute(
                'SELECT id FROM liste_rouge WHERE personne_id = ?',
                (local_id,),
            ).fetchone()
        if existante:
            conn.execute(
                '''UPDATE liste_rouge
                   SET raison = ?, ajoute_le = ?, ajoute_par = ?,
                       ajoute_par_identifiant = ?,
                       annuaire_id = ?,
                       personne_id = COALESCE(?, personne_id)
                   WHERE id = ?''',
                (
                    raison, maintenant, auteur_nom, auteur_identifiant,
                    fiche_id, local_id, existante['id'],
                ),
            )
            cible_id = existante['id']
            action = 'motif mis à jour'
        else:
            cursor = conn.execute(
                '''INSERT INTO liste_rouge
                   (personne_id, annuaire_id, raison, ajoute_le, ajoute_par,
                    ajoute_par_identifiant)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                (
                    local_id, fiche_id, raison, maintenant, auteur_nom,
                    auteur_identifiant,
                ),
            )
            cible_id = cursor.lastrowid
            action = 'ajouté(e) à la liste rouge'
        conn.commit()
        current_app.logger.warning(
            'liste_rouge : %s fiche=%s entree=%s', action, fiche_id, cible_id
        )
        flash(f'{nom_affiche} : {action}.', 'success')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    # Ancien formulaire local : on ne crée plus de nouveau signalement
    # purement local. Une ligne historique existante peut encore être mise à
    # jour ; une personne liée à une fiche passe par la règle Annuaire.
    personne = conn.execute(
        'SELECT id, nom, prenom, annuaire_id FROM personnes WHERE id = ?',
        (personne_id,),
    ).fetchone()
    if not personne:
        flash('Personne introuvable.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))
    fiche_id = str(personne['annuaire_id'] or '').strip()
    nom_affiche = _nom_entree(personne, noms, fiche_id)
    existante = conn.execute(
        '''SELECT id FROM liste_rouge
           WHERE personne_id = ?
              OR (annuaire_id <> '' AND annuaire_id = ?)
           LIMIT 1''',
        (personne_id, fiche_id),
    ).fetchone()
    if existante:
        conn.execute(
            '''UPDATE liste_rouge
               SET raison = ?, ajoute_le = ?, ajoute_par = ?,
                   ajoute_par_identifiant = ?,
                   annuaire_id = CASE WHEN ? <> '' THEN ? ELSE annuaire_id END
               WHERE id = ?''',
            (
                raison, maintenant, auteur_nom, auteur_identifiant,
                fiche_id, fiche_id, existante['id'],
            ),
        )
        action = 'motif mis à jour'
    elif not fiche_id:
        flash(
            "Aucune fiche Annuaire n'est liée à cette personne locale : "
            "créez la fiche dans l'Annuaire FabHome pour l'ajouter à la "
            "liste rouge. Les signalements locaux existants restent "
            "lisibles et retirables.",
            'danger',
        )
        return redirect(url_for('liste_rouge.admin_liste_rouge'))
    else:
        fiche = annuaire.fiche_liste_rouge(conn, fiche_id)
        if not fiche:
            flash(
                "Cette fiche de l'Annuaire n'est pas disponible pour la "
                "liste rouge. Vérifiez la règle du champ lié ou mettez "
                "l'Annuaire à jour.",
                'danger',
            )
            return redirect(url_for('liste_rouge.admin_liste_rouge'))
        local_id = int(fiche.get('personne_id') or personne_id)
        nom_affiche = str(fiche.get('nom') or '').strip() or nom_affiche
        conn.execute(
            '''INSERT INTO liste_rouge
               (personne_id, annuaire_id, raison, ajoute_le, ajoute_par,
                ajoute_par_identifiant)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (
                local_id, fiche_id, raison, maintenant, auteur_nom,
                auteur_identifiant,
            ),
        )
        action = 'ajouté(e) à la liste rouge'
    conn.commit()
    current_app.logger.warning(
        'liste_rouge : %s personne=%s fiche=%s', action, personne_id, fiche_id
    )
    flash(f'{nom_affiche} : {action}.', 'success')
    return redirect(url_for('liste_rouge.admin_liste_rouge'))


@bp.route('/admin/liste-rouge/retirer/<int:entree_id>', methods=['POST'])
@admin_required
def retirer_liste_rouge(entree_id):
    """Retirer définitivement un signalement (sans toucher aux prêts)."""
    conn = get_app_db()
    entree = conn.execute(
        '''SELECT lr.id, lr.annuaire_id, lr.personne_id,
                  p.nom, p.prenom, p.annuaire_id AS p_annuaire_id
           FROM liste_rouge lr
           LEFT JOIN personnes p ON p.id = lr.personne_id
           WHERE lr.id = ?''',
        (entree_id,),
    ).fetchone()
    if not entree:
        flash('Signalement introuvable.', 'warning')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    fiche_id = str(
        entree['annuaire_id'] or entree['p_annuaire_id'] or ''
    ).strip()
    nom_affiche = _nom_entree(entree, _noms_courants(), fiche_id)
    conn.execute('DELETE FROM liste_rouge WHERE id = ?', (entree_id,))
    conn.commit()
    current_app.logger.warning(
        'liste_rouge : retrait entree=%s nom=%s fiche=%s',
        entree_id, nom_affiche, fiche_id,
    )
    flash(
        f'{nom_affiche} a été retiré(e) de la liste rouge.',
        'success',
    )
    return redirect(url_for('liste_rouge.admin_liste_rouge'))
