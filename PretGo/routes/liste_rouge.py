"""PretGo — Blueprint : liste rouge des emprunteurs.

La liste rouge est un signalement administratif, facultatif, rattaché à la
fiche de la personne. Elle ne bloque pas un prêt : elle impose la ressaisie du
mot de passe administrateur au moment de la création du prêt.

Le signalement n'est volontairement lié ni à la classe ni à l'année scolaire :
la synchronisation de rentrée met à jour la classe, désactive les absents et
réactive les retours, mais ne touche jamais à cette table. Seul un retrait
manuel efface un signalement.
"""
from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from fabsuite_core.identity import auteur_courant
from utils import admin_required, get_app_db
import annuaire_personnes as annuaire

bp = Blueprint('liste_rouge', __name__)

RAISON_MAX = 500


@bp.route('/admin/liste-rouge')
@admin_required
def admin_liste_rouge():
    """Afficher les personnes signalées, actives ou non."""
    conn = get_app_db()
    entrees = conn.execute('''
        SELECT lr.id, lr.personne_id, lr.raison, lr.ajoute_le, lr.ajoute_par,
               p.nom, p.prenom, p.classe, p.categorie, p.actif
        FROM liste_rouge lr
        JOIN personnes p ON p.id = lr.personne_id
        ORDER BY p.actif DESC, lr.ajoute_le DESC, p.nom, p.prenom
    ''').fetchall()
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
    """Ajouter une personne, ou remplacer le motif si elle est déjà signalée."""
    conn = get_app_db()
    personne_id = request.form.get('personne_id', type=int)
    raison = (request.form.get('raison') or '').strip()

    if not personne_id:
        flash('Sélectionnez une personne à ajouter à la liste rouge.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    personne = conn.execute(
        'SELECT id, nom, prenom FROM personnes WHERE id = ?', (personne_id,)
    ).fetchone()
    if not personne:
        flash('Personne introuvable.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    if not raison:
        flash('Le motif du signalement est obligatoire.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))
    if len(raison) > RAISON_MAX:
        flash(f'Le motif ne peut pas dépasser {RAISON_MAX} caractères.', 'danger')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    existante = conn.execute(
        'SELECT id FROM liste_rouge WHERE personne_id = ?', (personne_id,)
    ).fetchone()
    maintenant = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    # Contrat docs/IDENTITY.md §3 : identifiant stable + nom affiché instantané.
    auteur_identifiant, auteur_nom = auteur_courant()
    auteur_nom = auteur_nom or 'admin'
    if existante:
        conn.execute(
            '''UPDATE liste_rouge
               SET raison = ?, ajoute_le = ?, ajoute_par = ?,
                   ajoute_par_identifiant = ?
               WHERE personne_id = ?''',
            (raison, maintenant, auteur_nom, auteur_identifiant, personne_id),
        )
        action = 'motif mis à jour'
    else:
        conn.execute(
            '''INSERT INTO liste_rouge
               (personne_id, raison, ajoute_le, ajoute_par, ajoute_par_identifiant)
               VALUES (?, ?, ?, ?, ?)''',
            (personne_id, raison, maintenant, auteur_nom, auteur_identifiant),
        )
        action = 'ajouté(e) à la liste rouge'

    conn.commit()
    current_app.logger.warning(
        'liste_rouge : %s personne=%s', action, personne_id
    )
    flash(f'{personne["prenom"]} {personne["nom"]} : {action}.', 'success')
    return redirect(url_for('liste_rouge.admin_liste_rouge'))


@bp.route('/admin/liste-rouge/retirer/<int:entree_id>', methods=['POST'])
@admin_required
def retirer_liste_rouge(entree_id):
    """Retirer définitivement un signalement."""
    conn = get_app_db()
    entree = conn.execute(
        '''SELECT lr.id, p.nom, p.prenom
           FROM liste_rouge lr
           JOIN personnes p ON p.id = lr.personne_id
           WHERE lr.id = ?''',
        (entree_id,),
    ).fetchone()
    if not entree:
        flash('Signalement introuvable.', 'warning')
        return redirect(url_for('liste_rouge.admin_liste_rouge'))

    conn.execute('DELETE FROM liste_rouge WHERE id = ?', (entree_id,))
    conn.commit()
    current_app.logger.warning(
        'liste_rouge : retrait entree=%s personne=%s',
        entree_id, entree['nom'],
    )
    flash(
        f'{entree["prenom"]} {entree["nom"]} a été retiré(e) de la liste rouge.',
        'success',
    )
    return redirect(url_for('liste_rouge.admin_liste_rouge'))
