"""PretGo — Blueprint : prets"""
import hashlib
import hmac
import json
import math
import secrets
import sqlite3
import time

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from database import get_setting
from reservations_logic import (
    compute_expected_return_datetime,
    find_reservation_conflicts_for_loan,
    parse_db_datetime,
)
from poste_personne import auteur_trace_comptoir as auteur_trace
import correspondance_annuaire as corr
import database
import annuaire_personnes as annuaire
from utils import (get_app_db, admin_required, calculer_annee_scolaire, liberer_materiels_pret,
                   appliquer_etat_materiel, normaliser_etat_materiel,
                   verifier_mot_de_passe_admin, TYPE_LONGUE_DUREE, LONGUE_DUREE_DATE)
from datetime import datetime, timedelta

bp = Blueprint('prets', __name__)

# Confirmation liste rouge : 5 essais par minute et par empreinte d'IP.
_LISTE_ROUGE_MAX_ECHECS = 5
_LISTE_ROUGE_FENETRE_SECONDES = 60


def _entree_liste_rouge(conn, personne_id, fiche_id=''):
    """Retourne le signalement d'une personne ou d'une fiche Annuaire, ou None."""
    try:
        pid = int(personne_id) if str(personne_id or '').strip() else None
    except (TypeError, ValueError):
        pid = None
    fid = str(fiche_id or '').strip()
    if not fid and pid is not None:
        ligne = conn.execute(
            'SELECT annuaire_id FROM personnes WHERE id = ?', (pid,)
        ).fetchone()
        if ligne:
            fid = str(ligne['annuaire_id'] or '').strip()
    clauses = []
    params = []
    if fid:
        clauses.append(
            "(lr.annuaire_id = ? OR (lr.personne_id IS NOT NULL AND "
            "lr.personne_id IN (SELECT id FROM personnes WHERE annuaire_id = ?)))"
        )
        params.extend([fid, fid])
    if pid is not None:
        clauses.append('lr.personne_id = ?')
        params.append(pid)
    if not clauses:
        return None
    return conn.execute(
        "SELECT lr.id, lr.raison FROM liste_rouge lr WHERE "
        + ' OR '.join(clauses)
        + ' ORDER BY lr.id LIMIT 1',
        params,
    ).fetchone()


def _ip_key(ip):
    """Empreinte HMAC de l'IP : aucune adresse brute n'est stockée."""
    secret = current_app.secret_key
    if isinstance(secret, str):
        secret = secret.encode('utf-8')
    return hmac.new(secret, ip.encode('utf-8'), hashlib.sha256).hexdigest()


def _purger_echecs_expires(conn, maintenant):
    cursor = conn.execute(
        'DELETE FROM liste_rouge_tentatives WHERE echec_at < ?',
        (maintenant - _LISTE_ROUGE_FENETRE_SECONDES,),
    )
    if cursor.rowcount:
        conn.commit()


def _confirmation_liste_rouge_bloquee(conn, ip):
    maintenant = time.time()
    _purger_echecs_expires(conn, maintenant)
    total = conn.execute(
        'SELECT COUNT(*) FROM liste_rouge_tentatives WHERE ip = ?',
        (_ip_key(ip),),
    ).fetchone()[0]
    return total >= _LISTE_ROUGE_MAX_ECHECS


def _enregistrer_echec_confirmation(conn, ip):
    maintenant = time.time()
    _purger_echecs_expires(conn, maintenant)
    conn.execute(
        'INSERT INTO liste_rouge_tentatives (ip, echec_at) VALUES (?, ?)',
        (_ip_key(ip), maintenant),
    )
    conn.commit()


def _oublier_echecs_confirmation(conn, ip):
    conn.execute(
        'DELETE FROM liste_rouge_tentatives WHERE ip = ?', (_ip_key(ip),)
    )
    conn.commit()


def _etat_retour_depuis_form(form, suffix=''):
    """Lit l'etat constate au retour, avec repli sur 'disponible'."""
    etat = (form.get(f'etat_retour{suffix}') or 'disponible').strip()
    motif = (form.get(f'etat_motif{suffix}') or '').strip()
    return normaliser_etat_materiel(etat, motif)


def _parse_duree(form):
    """Parse les champs de durée depuis le formulaire.
    Retourne (duree_pret_jours, duree_pret_heures, date_retour_prevue, duree_type)."""
    duree_type = form.get('duree_type', 'defaut')
    duree_pret_jours = None
    duree_pret_heures = None
    date_retour_prevue = None

    if duree_type == 'heures':
        h = form.get('duree_heures', '').strip()
        if h:
            try:
                duree_pret_heures = float(h)
            except ValueError:
                pass
    elif duree_type == 'jours':
        j = form.get('duree_jours', '').strip()
        if j:
            try:
                duree_pret_jours = int(j)
            except ValueError:
                pass
    elif duree_type == 'date_precise':
        date_retour_prevue = form.get('date_retour_prevue', '').strip() or None
    elif duree_type == TYPE_LONGUE_DUREE:
        date_retour_prevue = LONGUE_DUREE_DATE
    elif duree_type == 'fin_journee':
        heure_fin = get_setting('heure_fin_journee', '17:45')
        h_fin, m_fin = (int(x) for x in heure_fin.split(':'))
        now = datetime.now()
        fin_journee = now.replace(hour=h_fin, minute=m_fin, second=0, microsecond=0)
        if fin_journee > now:
            delta = (fin_journee - now).total_seconds() / 3600
            duree_pret_heures = round(delta, 2)
        else:
            duree_pret_heures = 0.5

    return duree_pret_jours, duree_pret_heures, date_retour_prevue, duree_type


def _erreur_duree(duree_jours, duree_heures, duree_type):
    """Refuse une durée nulle, négative, non finie ou non représentable."""
    if duree_type == 'jours' and duree_jours is not None:
        if duree_jours <= 0:
            return 'La durée du prêt doit être supérieure à zéro.'
        try:
            datetime.now() + timedelta(days=duree_jours)
        except (OverflowError, ValueError):
            return 'La durée du prêt est trop grande.'
    elif duree_type == 'heures' and duree_heures is not None:
        if not math.isfinite(duree_heures) or duree_heures <= 0:
            return 'La durée du prêt doit être supérieure à zéro.'
        try:
            datetime.now() + timedelta(hours=duree_heures)
        except (OverflowError, ValueError):
            return 'La durée du prêt est trop grande.'
    return None


def _nouveau_jeton_soumission():
    """Jeton aleatoire porte par un formulaire d'ecriture (idempotence)."""
    return secrets.token_urlsafe(24)


def _lire_idempotence(conn, cle, action):
    if not cle:
        return None
    return conn.execute(
        'SELECT cible_id FROM soumissions_idempotence WHERE cle = ? AND action = ?',
        (cle, action),
    ).fetchone()


def _reserver_idempotence(conn, cle, action, maintenant):
    """Reserve le jeton ; False si une soumission identique existe deja."""
    if not cle:
        return True
    try:
        conn.execute(
            'INSERT INTO soumissions_idempotence (cle, action, cible_id, cree_le) '
            'VALUES (?, ?, NULL, ?)',
            (cle, action, maintenant),
        )
        return True
    except sqlite3.IntegrityError:
        conn.rollback()
        return False


def _finaliser_idempotence(conn, cle, cible_id):
    if cle:
        conn.execute(
            'UPDATE soumissions_idempotence SET cible_id = ? WHERE cle = ?',
            (cible_id, cle),
        )


def _rediriger_doublon_pret(conn, cle):
    """Reponse claire quand un jeton de pret a deja ete utilise."""
    ligne = _lire_idempotence(conn, cle, 'pret')
    cible = ligne['cible_id'] if ligne else None
    if cible:
        existe = conn.execute(
            'SELECT 1 FROM prets WHERE id = ?', (int(cible),)
        ).fetchone()
        if existe:
            flash(
                f"Ce prêt a déjà été enregistré (n° {int(cible)}) : "
                "aucun doublon créé.",
                'info',
            )
            return redirect(url_for('prets.detail_pret', pret_id=int(cible)))
    flash('Cette soumission a déjà été enregistrée : aucun doublon créé.', 'info')
    return redirect(url_for('core.index'))


def _pret_recent_identique(
    conn,
    personne_id,
    descriptif,
    notes,
    duree_jours,
    duree_heures,
    duree_type,
    date_retour_prevue,
    maintenant,
):
    """Repli sans jeton : evite un doublon identique cree dans les 15 s."""
    seuil = (maintenant - timedelta(seconds=15)).strftime('%Y-%m-%d %H:%M:%S')
    lignes = conn.execute(
        '''SELECT id, descriptif_objets, notes, duree_pret_jours,
                  duree_pret_heures, type_duree, date_retour_prevue
           FROM prets
           WHERE personne_id = ? AND descriptif_objets = ?
             AND IFNULL(notes, '') = ? AND IFNULL(retour_confirme, 0) = 0
             AND date_emprunt >= ?
           ORDER BY id DESC LIMIT 5''',
        (personne_id, descriptif, notes or '', seuil),
    ).fetchall()
    for ligne in lignes:
        if (ligne['type_duree'] or '') != (duree_type or ''):
            continue
        if (ligne['date_retour_prevue'] or '') != (date_retour_prevue or ''):
            continue
        if ligne['duree_pret_jours'] != duree_jours:
            continue
        if ligne['duree_pret_heures'] != duree_heures:
            continue
        return ligne['id']
    return None


def _erreur_date_retour(date_retour_prevue, duree_type, base_date=None, maintenant=None):
    """Valide la date precise de retour ; renvoie un message francais ou None."""
    if duree_type == TYPE_LONGUE_DUREE:
        return None
    if date_retour_prevue in (None, ''):
        if duree_type == 'date_precise':
            return 'Choisissez une date de retour prévue.'
        return None
    try:
        date_prevue = datetime.strptime(
            str(date_retour_prevue).strip(), '%Y-%m-%d'
        ).date()
    except (TypeError, ValueError):
        return (
            'Date de retour invalide. Utilisez une date au format AAAA-MM-JJ.'
        )
    maintenant = maintenant or datetime.now()
    plancher = maintenant.date()
    if base_date is not None and base_date > plancher:
        plancher = base_date
    if date_prevue < plancher:
        return 'La date de retour prévue ne peut pas être dans le passé.'
    return None


def _personne_existe(conn, personne_id):
    if not str(personne_id or '').isdigit():
        return False
    return conn.execute(
        'SELECT 1 FROM personnes WHERE id = ?', (int(personne_id),)
    ).fetchone() is not None


def _material_ids_from_items(items):
    """Retourne la liste unique des IDs matériel liés aux items."""
    return sorted({mat_id for _, mat_id in items if mat_id})


def _echeance_prolongation(conn, pret, form, now_dt):
    """Calcule la nouvelle échéance d'une prolongation.

    Retourne (echeance, erreur). Les durées rapides partent de l'échéance
    actuelle, ou de maintenant si le prêt est déjà en retard : une
    prolongation ne peut jamais fixer une date passée.
    """
    mode = (form.get('prolongation_type') or '').strip()
    try:
        h_fin, m_fin = (int(x) for x in get_setting('heure_fin_journee', '17:45').split(':'))
    except (TypeError, ValueError):
        h_fin, m_fin = 17, 45

    if mode == 'jours':
        raw = (form.get('prolongation_jours') or '').strip()
        try:
            jours = int(raw)
        except (TypeError, ValueError):
            return None, 'Durée de prolongation invalide.'
        if not 1 <= jours <= 365:
            return None, 'La prolongation doit être comprise entre 1 et 365 jours.'

        base_dt = parse_db_datetime(pret['date_emprunt']) or now_dt
        echeance_actuelle = compute_expected_return_datetime(
            conn,
            base_dt,
            pret['duree_pret_heures'],
            pret['duree_pret_jours'],
            pret['date_retour_prevue'],
        )
        depart = max(echeance_actuelle, now_dt)
        return depart + timedelta(days=jours), None

    if mode == 'fin_journee':
        echeance = now_dt.replace(hour=h_fin, minute=m_fin, second=0, microsecond=0)
        if echeance <= now_dt:
            echeance += timedelta(days=1)
        return echeance, None

    if mode == 'date_precise':
        raw = (form.get('date_retour_prevue') or '').strip()
        try:
            date_prevue = datetime.strptime(raw, '%Y-%m-%d')
        except (TypeError, ValueError):
            return None, 'Date de retour invalide.'
        echeance = date_prevue.replace(hour=h_fin, minute=m_fin, second=0, microsecond=0)
        if echeance <= now_dt:
            return None, 'La nouvelle échéance doit être postérieure à maintenant.'
        return echeance, None

    return None, 'Type de prolongation inconnu.'


def _extract_reservation_items(row):
    """Retourne les items d'une réservation (JSON multi-items + fallback legacy)."""
    if not row:
        return []
    items = []
    raw = row['items_json'] if 'items_json' in row.keys() else None
    if raw:
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, list):
                for item in loaded:
                    if not isinstance(item, dict):
                        continue
                    desc = (item.get('description') or '').strip()
                    mat_id = item.get('materiel_id')
                    try:
                        mat_id = int(mat_id) if mat_id not in (None, '') else None
                    except (TypeError, ValueError):
                        mat_id = None
                    if desc:
                        items.append({'description': desc, 'materiel_id': mat_id})
        except Exception:
            items = []

    if not items:
        desc = (row['numero_inventaire'] or '').strip() if 'numero_inventaire' in row.keys() else ''
        if desc:
            items.append({'description': desc, 'materiel_id': row['materiel_id']})
    return items


def _extract_reservation_category_demands(row):
    """Retourne les demandes explicites par catégorie d'une réservation."""
    if not row:
        return []
    demands = []
    raw = row['demande_categories_json'] if 'demande_categories_json' in row.keys() else None
    if not raw:
        return demands
    try:
        loaded = json.loads(raw)
        if isinstance(loaded, list):
            for item in loaded:
                if not isinstance(item, dict):
                    continue
                category = (item.get('category') or item.get('categorie') or '').strip()
                try:
                    quantity = int(item.get('quantity', 0))
                except (TypeError, ValueError):
                    quantity = 0
                if category and quantity > 0:
                    demands.append({'category': category, 'quantity': quantity})
    except Exception:
        return []
    return demands


def _inventory_map(conn, material_ids):
    """Retourne un dict inventaire par ID pour enrichir les labels en template."""
    ids = sorted({int(mid) for mid in material_ids if mid})
    if not ids:
        return {}
    placeholders = ','.join('?' for _ in ids)
    rows = conn.execute(
        f'''
        SELECT id, numero_inventaire, type_materiel, marque, modele
        FROM inventaire
        WHERE id IN ({placeholders})
        ''',
        ids,
    ).fetchall()
    return {int(r['id']): r for r in rows}


def _split_items_by_kind(items):
    """Sépare les items liés à l'inventaire du texte libre."""
    linked_items = []
    free_text_items = []

    for item in items or []:
        if not item:
            continue

        if hasattr(item, 'keys'):
            keys = set(item.keys())
            desc = ((item['description'] if 'description' in keys else None) or (item['descriptif_objets'] if 'descriptif_objets' in keys else None) or '').strip()
            mat_id = item['materiel_id'] if 'materiel_id' in keys else None
        else:
            desc = (item[0] or '').strip() if len(item) > 0 else ''
            mat_id = item[1] if len(item) > 1 else None

        try:
            mat_id = int(mat_id) if mat_id not in (None, '') else None
        except (TypeError, ValueError):
            mat_id = None

        if not desc and mat_id is None:
            continue

        payload = {'description': desc, 'materiel_id': mat_id}
        if mat_id:
            linked_items.append(payload)
        else:
            free_text_items.append(payload)

    return linked_items, free_text_items


def _items_from_form(form):
    """Lit les items du formulaire avec support du nouveau champ texte libre."""
    linked_descriptions = form.getlist('linked_items_description[]')
    linked_materiel_ids = form.getlist('linked_items_materiel_id[]')
    free_text_items = form.getlist('free_text_items[]')

    legacy_descriptions = form.getlist('items_description[]')
    legacy_materiel_ids = form.getlist('items_materiel_id[]')

    linked_items = []
    if linked_descriptions or linked_materiel_ids:
        max_len = max(len(linked_descriptions), len(linked_materiel_ids))
        for i in range(max_len):
            desc = linked_descriptions[i].strip() if i < len(linked_descriptions) else ''
            mat_raw = linked_materiel_ids[i].strip() if i < len(linked_materiel_ids) else ''
            if not desc:
                continue
            try:
                mat_id = int(mat_raw) if mat_raw else None
            except (TypeError, ValueError):
                mat_id = None
            linked_items.append({'description': desc, 'materiel_id': mat_id})
    else:
        max_len = max(len(legacy_descriptions), len(legacy_materiel_ids))
        for i in range(max_len):
            desc = legacy_descriptions[i].strip() if i < len(legacy_descriptions) else ''
            mat_raw = legacy_materiel_ids[i].strip() if i < len(legacy_materiel_ids) else ''
            if not desc:
                continue
            try:
                mat_id = int(mat_raw) if mat_raw else None
            except (TypeError, ValueError):
                mat_id = None
            linked_items.append({'description': desc, 'materiel_id': mat_id})

    free_items = []
    for text in free_text_items:
        text = (text or '').strip()
        if text:
            free_items.append({'description': text, 'materiel_id': None})

    all_items = linked_items + free_items
    all_items_as_tuples = [
        (item['description'], item['materiel_id'])
        for item in all_items
    ]

    return linked_items, free_items, all_items_as_tuples

@bp.route('/nouveau-pret', methods=['GET', 'POST'])
def nouveau_pret():
    conn = get_app_db()
    reservation_prefill = None
    reservation_prefill_items = []
    reservation_prefill_linked_items = []
    reservation_prefill_free_text_items = []
    reservation_prefill_categories = []
    form_state = None
    jeton_soumission = ''
    if request.method == 'POST':
        jeton_soumission = (request.form.get('jeton_soumission') or '').strip()
        if jeton_soumission:
            deja = _lire_idempotence(conn, jeton_soumission, 'pret')
            if deja:
                return _rediriger_doublon_pret(conn, jeton_soumission)
    else:
        jeton_soumission = _nouveau_jeton_soumission()

    reservation_id_raw = (request.values.get('reservation_id') or '').strip()
    reservation_id = int(reservation_id_raw) if reservation_id_raw.isdigit() else None

    if reservation_id:
        reservation_prefill = conn.execute(
            '''
            SELECT r.*, pe.nom, pe.prenom, pe.classe, pe.categorie,
                   inv.numero_inventaire, inv.type_materiel, inv.marque, inv.modele
            FROM reservations r
            JOIN personnes pe ON pe.id = r.personne_id
            LEFT JOIN inventaire inv ON inv.id = r.materiel_id
            WHERE r.id = ?
            ''',
            (reservation_id,),
        ).fetchone()
        if reservation_prefill and reservation_prefill['statut'] not in ('confirmee', 'demande', 'expiree'):
            flash('Cette réservation ne peut plus être convertie en prêt.', 'warning')
            return redirect(url_for('reservations.reservations'))
        reservation_prefill_items = _extract_reservation_items(reservation_prefill)
        reservation_prefill_categories = _extract_reservation_category_demands(reservation_prefill)
        reservation_prefill_linked_items, reservation_prefill_free_text_items = _split_items_by_kind(reservation_prefill_items)

    if request.method == 'POST':
        raw_personne_id = (request.form.get('personne_id') or '').strip()
        emprunteur = None
        try:
            emprunteur = annuaire.resoudre_emprunteur(request.form, conn)
        except ValueError as exc:
            flash(str(exc), 'danger')
        personne_id = (
            str(emprunteur['personne_id']) if emprunteur else raw_personne_id
        )
        emprunteur_fiche_id = (emprunteur or {}).get('fiche_id', '')
        emprunteur_nom = (emprunteur or {}).get('nom', '')
        if personne_id and not _personne_existe(conn, personne_id):
            flash('Emprunteur introuvable ou invalide.', 'danger')
            personne_id = ''
            emprunteur_fiche_id = ''
            emprunteur_nom = ''
        notes = request.form.get('notes', '').strip()
        lieu_id = request.form.get('lieu_id', '').strip() or None
        form_state = {
            'personne_id': personne_id,
            'emprunteur_fiche_id': emprunteur_fiche_id,
            'emprunteur_libre': (
                '' if emprunteur
                else request.form.get('emprunteur_libre', '').strip()
            ),
            'notes': notes,
            'lieu_id': lieu_id,
            'duree_type': request.form.get('duree_type', 'aucune'),
            'duree_heures': request.form.get('duree_heures', '').strip(),
            'duree_jours': request.form.get('duree_jours', '').strip(),
            'date_retour_prevue': request.form.get('date_retour_prevue', '').strip(),
            'linked_items': [],
            'free_text_items': [],
        }

        linked_items, free_text_items, items = _items_from_form(request.form)
        form_state['linked_items'] = linked_items
        form_state['free_text_items'] = free_text_items

        # ── Gestion de la durée (heures ou jours) ──
        duree_pret_jours, duree_pret_heures, date_retour_prevue, duree_type = _parse_duree(request.form)
        erreur_date = _erreur_date_retour(date_retour_prevue, duree_type)
        erreur_duree = _erreur_duree(duree_pret_jours, duree_pret_heures, duree_type)

        entree_liste_rouge = _entree_liste_rouge(
            conn, personne_id, emprunteur_fiche_id
        )
        blocage_liste_rouge = False
        if entree_liste_rouge:
            ip_client = request.remote_addr or '0.0.0.0'
            if _confirmation_liste_rouge_bloquee(conn, ip_client):
                flash(
                    'Trop de tentatives de confirmation. Réessayez dans une minute.',
                    'danger',
                )
                blocage_liste_rouge = True
            elif not verifier_mot_de_passe_admin(
                request.form.get('admin_password', '')
            ):
                _enregistrer_echec_confirmation(conn, ip_client)
                flash(
                    'Mot de passe administrateur incorrect : le prêt en liste rouge '
                    "n'a pas été enregistré.",
                    'danger',
                )
                blocage_liste_rouge = True
            else:
                _oublier_echecs_confirmation(conn, ip_client)

        if not personne_id or not items:
            flash('Veuillez sélectionner une personne et ajouter au moins un objet.', 'danger')
        elif erreur_date:
            flash(erreur_date, 'danger')
        elif erreur_duree:
            flash(erreur_duree, 'danger')
        elif not blocage_liste_rouge:
            # Protection contre la double soumission : vérification de disponibilité au moment de la soumission
            mat_ids = [mid for _, mid in items if mid]
            already_loaned = []
            if mat_ids:
                ph = ','.join('?' * len(mat_ids))
                already_loaned = conn.execute(
                    f"SELECT type_materiel, numero_inventaire FROM inventaire "
                    f"WHERE id IN ({ph}) AND etat != 'disponible'",
                    mat_ids
                ).fetchall()

            if already_loaned:
                labels = [f"{r['type_materiel']} {r['numero_inventaire']}".strip() for r in already_loaned]
                flash(f"Prêt refusé : objet(s) déjà emprunté(s) ou indisponible(s) : {', '.join(labels)}", 'danger')
            else:
                now_dt = datetime.now()
                expected_return_dt = compute_expected_return_datetime(
                    conn,
                    now_dt,
                    duree_pret_heures,
                    duree_pret_jours,
                    date_retour_prevue,
                )
                conflicts = find_reservation_conflicts_for_loan(
                    conn,
                    _material_ids_from_items(items),
                    expected_return_dt,
                    now_dt=now_dt,
                    exclude_reservation_id=reservation_id,
                )

                if conflicts:
                    for conflict in conflicts:
                        flash(conflict['message'], 'warning')
                    conflict_labels = sorted({conflict['material_label'] for conflict in conflicts if conflict.get('material_label')})
                    if conflict_labels:
                        flash('Objets en conflit: ' + ', '.join(conflict_labels), 'danger')
                    flash('Prêt refusé: conflit avec une réservation future. Les informations saisies ont été conservées.', 'danger')
                else:
                    # Construire le descriptif combiné
                    descriptif = ' + '.join(desc for desc, _ in items)
                    now = now_dt.strftime('%Y-%m-%d %H:%M:%S')

                    if not jeton_soumission:
                        recent_id = _pret_recent_identique(
                            conn, personne_id, descriptif, notes,
                            duree_pret_jours, duree_pret_heures, duree_type,
                            date_retour_prevue, now_dt,
                        )
                        if recent_id:
                            flash(
                                f"Ce prêt vient d'être enregistré (n° {recent_id}) : "
                                "aucun doublon créé.",
                                'info',
                            )
                            return redirect(
                                url_for('prets.detail_pret', pret_id=recent_id)
                            )

                    # Snapshot de la classe au moment du prêt
                    pers = conn.execute('SELECT classe FROM personnes WHERE id = ?', (personne_id,)).fetchone()
                    classe_snap = pers['classe'] if pers else ''
                    annee_scol = calculer_annee_scolaire()

                    # Trace d'auteur dès la création (compte local, SSO ou
                    # personne déclarée sur un poste). Les prêts antérieurs ne
                    # sont jamais réécrits.
                    auteur = auteur_trace()
                    try:
                        if not _reserver_idempotence(
                            conn, jeton_soumission, 'pret', now
                        ):
                            return _rediriger_doublon_pret(conn, jeton_soumission)
                        cursor = conn.execute(
                            '''INSERT INTO prets (personne_id, descriptif_objets, date_emprunt,
                               notes, duree_pret_jours, duree_pret_heures, type_duree, date_retour_prevue,
                               classe_snapshot, annee_scolaire, lieu_id,
                               liste_rouge_override, liste_rouge_raison,
                               modifie_par_cle, modifie_par_nom,
                               modifie_sur_poste_id, modifie_sur_poste_nom,
                               emprunteur_fiche_id, emprunteur_nom)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                            (personne_id, descriptif, now, notes, duree_pret_jours, duree_pret_heures,
                             duree_type, date_retour_prevue, classe_snap, annee_scol, lieu_id,
                             1 if entree_liste_rouge else 0,
                             entree_liste_rouge['raison'] if entree_liste_rouge else '',
                             auteur['cle'], auteur['nom'],
                             auteur['poste_id'], auteur['poste_nom'],
                             emprunteur_fiche_id, emprunteur_nom)
                        )
                        pret_id = cursor.lastrowid

                        # Insérer chaque item dans pret_materiels
                        for desc, mat_id in items:
                            conn.execute(
                                'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                                (pret_id, mat_id, desc)
                            )
                            if mat_id:
                                conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (mat_id,))

                        if reservation_id:
                            conn.execute(
                                '''
                                UPDATE reservations
                                SET statut = 'convertie_en_pret', pret_id = ?, updated_at = CURRENT_TIMESTAMP
                                WHERE id = ?
                                ''',
                                (pret_id, reservation_id),
                            )

                        _finaliser_idempotence(conn, jeton_soumission, pret_id)
                        conn.commit()
                    except sqlite3.IntegrityError:
                        conn.rollback()
                        flash(
                            "Impossible d'enregistrer le prêt : un emprunteur ou "
                            "un objet est introuvable ou en conflit. Vérifiez la sélection.",
                            'danger',
                        )
                    else:
                        if entree_liste_rouge:
                            current_app.logger.warning(
                                'liste_rouge : prêt %s confirmé pour personne=%s',
                                pret_id, personne_id,
                            )
                        flash('Prêt enregistré avec succès !', 'success')
                        return redirect(url_for('core.index'))

    personnes = conn.execute(
        'SELECT * FROM personnes WHERE actif = 1 ORDER BY nom, prenom'
    ).fetchall()
    categories = conn.execute(
        'SELECT * FROM categories_materiel ORDER BY nom'
    ).fetchall()
    inventaire = conn.execute(
        "SELECT * FROM inventaire WHERE actif = 1 AND etat = 'disponible' ORDER BY type_materiel, numero_inventaire"
    ).fetchall()
    lieux = conn.execute(
        'SELECT * FROM lieux WHERE actif = 1 ORDER BY nom'
    ).fetchall()

    duree_defaut = get_setting('duree_alerte_defaut', '7')
    unite_defaut = get_setting('duree_alerte_unite', 'jours')
    personne_selectionnee = (
        form_state['personne_id'] if form_state
        else (reservation_prefill['personne_id'] if reservation_prefill else '')
    )
    selected_fiche_id = ''
    if personne_selectionnee:
        row_emprunteur = conn.execute(
            'SELECT annuaire_id FROM personnes WHERE id = ?',
            (personne_selectionnee,),
        ).fetchone()
        if row_emprunteur:
            selected_fiche_id = row_emprunteur['annuaire_id'] or ''
    if not jeton_soumission:
        jeton_soumission = _nouveau_jeton_soumission()
    return render_template(
        'nouveau_pret.html',
        jeton_soumission=jeton_soumission,
        liste_rouge_selected=bool(
            _entree_liste_rouge(conn, personne_selectionnee, selected_fiche_id)
        ),
        selected_fiche_id=selected_fiche_id,
        **annuaire.contexte_emprunteur(conn),
        personnes=personnes,
        categories=categories,
        inventaire=inventaire,
        lieux=lieux,
        reservation_prefill=reservation_prefill,
        reservation_prefill_items=reservation_prefill_items,
        reservation_prefill_linked_items=reservation_prefill_linked_items,
        reservation_prefill_free_text_items=reservation_prefill_free_text_items,
        reservation_prefill_categories=reservation_prefill_categories,
        form_state=form_state,
        linked_items=(form_state['linked_items'] if form_state else reservation_prefill_linked_items),
        free_text_items=(form_state['free_text_items'] if form_state else reservation_prefill_free_text_items),
        inventory_by_id=_inventory_map(
            conn,
            [
                item['materiel_id']
                for item in (
                    (form_state or {}).get('linked_items')
                    or reservation_prefill_linked_items
                )
                if item.get('materiel_id')
            ],
        ),
        duree_defaut=duree_defaut,
        unite_defaut=unite_defaut,
        heure_fin_journee=get_setting('heure_fin_journee', '17:45'),
        mode_scanner=get_setting('mode_scanner', 'les_deux'),
        scanner_douchette_auto_validate=get_setting('scanner_douchette_auto_validate', '1')
    )



@bp.route('/retour')
def retour():
    conn = get_app_db()
    recherche = request.args.get('q', '').strip()

    if recherche:
        prets = conn.execute('''
            SELECT p.*, pe.nom, pe.prenom, pe.classe, pe.categorie
            FROM prets p
            JOIN personnes pe ON p.personne_id = pe.id
            WHERE p.retour_confirme = 0
            AND (pe.nom LIKE ? OR pe.prenom LIKE ? OR p.descriptif_objets LIKE ?)
            ORDER BY p.date_emprunt DESC
        ''', (f'%{recherche}%', f'%{recherche}%', f'%{recherche}%')).fetchall()
    else:
        prets = conn.execute('''
            SELECT p.*, pe.nom, pe.prenom, pe.classe, pe.categorie
            FROM prets p
            JOIN personnes pe ON p.personne_id = pe.id
            WHERE p.retour_confirme = 0
            ORDER BY p.date_emprunt DESC
        ''').fetchall()

    filtre = (request.args.get('filtre') or '').strip().lower()

    # Progression des retours partiels : objets rendus / objets du prêt.
    objets_total = {}
    objets_rendus = {}
    if prets:
        ids = [pret['id'] for pret in prets]
        placeholders = ','.join('?' * len(ids))
        for row in conn.execute(
            f'SELECT pret_id, COUNT(*) AS total, '
            f'SUM(CASE WHEN IFNULL(retour_confirme, 0) = 1 THEN 1 ELSE 0 END) AS rendus '
            f'FROM pret_materiels WHERE pret_id IN ({placeholders}) GROUP BY pret_id',
            ids,
        ).fetchall():
            objets_total[row['pret_id']] = row['total']
            objets_rendus[row['pret_id']] = row['rendus'] or 0

    if filtre == 'partiels':
        prets = [pret for pret in prets if objets_rendus.get(pret['id'], 0) > 0]

    return render_template('retour.html', prets=prets, recherche=recherche, filtre=filtre,
                           objets_total=objets_total, objets_rendus=objets_rendus)



@bp.route('/retour/<int:pret_id>', methods=['POST'])
def confirmer_retour(pret_id):
    conn = get_app_db()
    signature = request.form.get('signature', '')
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    etat_retour, motif_retour = _etat_retour_depuis_form(request.form, f'_{pret_id}')

    # Récupérer le materiel_id legacy avant de confirmer le retour
    pret = conn.execute(
        'SELECT materiel_id, retour_confirme FROM prets WHERE id = ?', (pret_id,)
    ).fetchone()
    if not pret:
        flash('Prêt non trouvé.', 'danger')
        return redirect(url_for('prets.retour'))
    if pret['retour_confirme']:
        flash(
            'Ce prêt est déjà rendu : aucun retour supplémentaire n’a été enregistré.',
            'warning',
        )
        return redirect(url_for('prets.retour'))

    auteur = auteur_trace()
    curseur = conn.execute(
        '''UPDATE prets SET date_retour = ?, retour_confirme = 1, signature_retour = ?,
           modifie_par_cle = ?, modifie_par_nom = ?,
           modifie_sur_poste_id = ?, modifie_sur_poste_nom = ?
           WHERE id = ? AND IFNULL(retour_confirme, 0) = 0''',
        (now, signature, auteur['cle'], auteur['nom'],
         auteur['poste_id'], auteur['poste_nom'], pret_id)
    )
    if curseur.rowcount == 0:
        conn.rollback()
        flash(
            'Ce prêt est déjà rendu : aucun retour supplémentaire n’a été enregistré.',
            'warning',
        )
        return redirect(url_for('prets.retour'))
    conn.execute(
        "UPDATE pret_materiels SET retour_confirme = 1, date_retour = ? "
        "WHERE pret_id = ? AND IFNULL(retour_confirme, 0) = 0",
        (now, pret_id)
    )
    liberer_materiels_pret(conn, pret_id, pret_row=pret,
                           etat=etat_retour, motif=motif_retour)
    conn.commit()
    flash('Retour confirmé avec succès !', 'success')
    if etat_retour == 'en_reparation':
        flash('Matériel marqué en réparation : il ne sera plus proposé aux réservations.', 'warning')
    elif etat_retour == 'hors_service':
        flash('Matériel marqué hors service : il ne sera plus proposé aux réservations.', 'warning')
    return redirect(url_for('prets.retour'))


@bp.route('/pret/<int:pret_id>/retour-objet/<int:pm_id>', methods=['POST'])
def retourner_objet_pret(pret_id, pm_id):
    """Rend un seul objet d'un prêt : le prêt reste ouvert jusqu'au dernier objet."""
    conn = get_app_db()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    etat_retour, motif_retour = _etat_retour_depuis_form(request.form)

    pret = conn.execute(
        'SELECT id, retour_confirme FROM prets WHERE id = ?', (pret_id,)
    ).fetchone()
    if not pret:
        flash('Prêt non trouvé.', 'danger')
        return redirect(url_for('core.index'))
    if pret['retour_confirme']:
        flash('Ce prêt est déjà retourné.', 'warning')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    item = conn.execute(
        'SELECT id, materiel_id, description, retour_confirme FROM pret_materiels '
        'WHERE id = ? AND pret_id = ?',
        (pm_id, pret_id),
    ).fetchone()
    if not item:
        flash('Objet introuvable pour ce prêt.', 'danger')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))
    if item['retour_confirme']:
        flash('Cet objet a déjà été rendu.', 'warning')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    conn.execute(
        'UPDATE pret_materiels SET retour_confirme = 1, date_retour = ? WHERE id = ?',
        (now, pm_id),
    )
    if item['materiel_id']:
        appliquer_etat_materiel(conn, item['materiel_id'], etat_retour, motif_retour)

    restants = conn.execute(
        'SELECT COUNT(*) AS c FROM pret_materiels '
        'WHERE pret_id = ? AND IFNULL(retour_confirme, 0) = 0',
        (pret_id,),
    ).fetchone()['c']

    if etat_retour == 'en_reparation':
        flash('Objet marqué en réparation.', 'warning')
    elif etat_retour == 'hors_service':
        flash('Objet marqué hors service.', 'warning')

    if restants == 0:
        # Tous les objets sont rendus : le prêt se clôture comme un retour complet.
        auteur = auteur_trace()
        conn.execute(
            '''UPDATE prets SET date_retour = ?, retour_confirme = 1,
               modifie_par_cle = ?, modifie_par_nom = ?,
               modifie_sur_poste_id = ?, modifie_sur_poste_nom = ?
               WHERE id = ?''',
            (now, auteur['cle'], auteur['nom'],
             auteur['poste_id'], auteur['poste_nom'], pret_id),
        )
        flash('Dernier objet rendu : le prêt est clôturé.', 'success')
    else:
        flash(f"{item['description']} rendu — {restants} objet(s) encore emprunté(s).", 'success')

    conn.commit()
    return redirect(url_for('prets.detail_pret', pret_id=pret_id))



@bp.route('/retour/masse', methods=['POST'])
def retour_masse():
    """Confirme le retour de plusieurs prêts en une seule action."""
    pret_ids = request.form.getlist('pret_ids')
    if not pret_ids:
        flash('Aucun prêt sélectionné.', 'warning')
        return redirect(url_for('prets.retour'))

    conn = get_app_db()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    auteur = auteur_trace()
    nb = 0
    for pid in pret_ids:
        if not pid.isdigit():
            continue
        pid = int(pid)
        pret = conn.execute(
            'SELECT materiel_id FROM prets WHERE id = ? AND retour_confirme = 0', (pid,)
        ).fetchone()
        if not pret:
            continue
        conn.execute(
            '''UPDATE prets SET date_retour = ?, retour_confirme = 1, signature_retour = ?,
               modifie_par_cle = ?, modifie_par_nom = ?,
               modifie_sur_poste_id = ?, modifie_sur_poste_nom = ?
               WHERE id = ?''',
            (now, '', auteur['cle'], auteur['nom'],
             auteur['poste_id'], auteur['poste_nom'], pid)
        )
        conn.execute(
            "UPDATE pret_materiels SET retour_confirme = 1, date_retour = ? "
            "WHERE pret_id = ? AND IFNULL(retour_confirme, 0) = 0",
            (now, pid)
        )
        liberer_materiels_pret(conn, pid, pret_row=pret)
        nb += 1
    conn.commit()
    if nb:
        flash(f'{nb} retour(s) confirmé(s) avec succès !', 'success')
    else:
        flash('Aucun retour effectué.', 'warning')
    return redirect(url_for('prets.retour'))



@bp.route('/pret/<int:pret_id>')
def detail_pret(pret_id):
    conn = get_app_db()
    pret = conn.execute('''
        SELECT p.*, pe.nom, pe.prenom, pe.classe, pe.categorie,
               l.nom AS lieu_nom
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        LEFT JOIN lieux l ON p.lieu_id = l.id
        WHERE p.id = ?
    ''', (pret_id,)).fetchone()

    if not pret:
        flash('Prêt non trouvé.', 'danger')
        return redirect(url_for('core.index'))

    # Charger les items multi-matériel
    pret_items = conn.execute('''
        SELECT pm.*, inv.marque, inv.modele, inv.numero_inventaire, inv.image
        FROM pret_materiels pm
        LEFT JOIN inventaire inv ON pm.materiel_id = inv.id
        WHERE pm.pret_id = ?
    ''', (pret_id,)).fetchall()

    # Rétrocompat : ancien champ materiel_id (pour les prêts créés avant multi-matériel)
    materiel_legacy = None
    if not pret_items and pret['materiel_id']:
        materiel_legacy = conn.execute('''
            SELECT image, marque, modele, numero_inventaire
            FROM inventaire WHERE id = ?
        ''', (pret['materiel_id'],)).fetchone()


    return render_template('detail_pret.html', pret=pret,
                           pret_items=pret_items, materiel_legacy=materiel_legacy,
                           date_min=datetime.now().strftime('%Y-%m-%d'),
                           personne_a_rattacher=bool(
                               pret['personne_id'] in corr.personnes_a_rattacher(
                                   conn, database.DATA_DIR,
                                   [pret['personne_id']] if pret['personne_id'] else [],
                               )
                           ))



@bp.route('/pret/modifier/<int:pret_id>', methods=['GET', 'POST'])
@admin_required
def modifier_pret(pret_id):
    conn = get_app_db()

    pret = conn.execute('''
        SELECT p.*, pe.nom, pe.prenom, pe.classe, pe.categorie,
               pe.annuaire_id AS personne_annuaire_id,
               pe.annuaire_nom AS personne_annuaire_nom
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        WHERE p.id = ?
    ''', (pret_id,)).fetchone()

    if not pret:
        flash('Prêt non trouvé.', 'danger')
        return redirect(url_for('core.index'))

    if pret['retour_confirme']:
        flash('Ce prêt est déjà retourné, il ne peut plus être modifié.', 'warning')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    if request.method == 'POST':
        raw_personne_id = (request.form.get('personne_id') or '').strip()
        emprunteur = None
        try:
            emprunteur = annuaire.resoudre_emprunteur(request.form, conn)
        except ValueError as exc:
            flash(str(exc), 'danger')
        personne_id = (
            str(emprunteur['personne_id']) if emprunteur else raw_personne_id
        )
        if emprunteur:
            emprunteur_fiche_id = emprunteur.get('fiche_id', '')
            emprunteur_nom = emprunteur.get('nom', '')
        elif str(pret['personne_id']) == raw_personne_id:
            emprunteur_fiche_id = pret['emprunteur_fiche_id'] or ''
            emprunteur_nom = pret['emprunteur_nom'] or ''
        else:
            emprunteur_fiche_id = ''
            emprunteur_nom = ''
        if personne_id and not _personne_existe(conn, personne_id):
            flash('Emprunteur introuvable ou invalide.', 'danger')
            personne_id = ''
            emprunteur_fiche_id = ''
            emprunteur_nom = ''
        notes = request.form.get('notes', '').strip()
        lieu_id = request.form.get('lieu_id', '').strip() or None

        linked_items, free_text_items, items = _items_from_form(request.form)

        # ── Gestion de la durée ──
        duree_pret_jours, duree_pret_heures, date_retour_prevue, duree_type = _parse_duree(request.form)
        base_dt = parse_db_datetime(pret['date_emprunt']) or datetime.now()
        erreur_date = _erreur_date_retour(
            date_retour_prevue, duree_type, base_date=base_dt.date()
        )
        erreur_duree = _erreur_duree(duree_pret_jours, duree_pret_heures, duree_type)

        if not personne_id or not items:
            flash('Veuillez sélectionner une personne et ajouter au moins un objet.', 'danger')
        elif erreur_date:
            flash(erreur_date, 'danger')
        elif erreur_duree:
            flash(erreur_duree, 'danger')
        else:
            expected_return_dt = compute_expected_return_datetime(
                conn,
                base_dt,
                duree_pret_heures,
                duree_pret_jours,
                date_retour_prevue,
            )
            conflicts = find_reservation_conflicts_for_loan(
                conn,
                _material_ids_from_items(items),
                expected_return_dt,
                now_dt=datetime.now(),
            )
            if conflicts:
                for conflict in conflicts:
                    flash(conflict['message'], 'warning')
                flash('Modification refusée: conflit avec une réservation future.', 'danger')
            else:
                descriptif = ' + '.join(desc for desc, _ in items)

                liberer_materiels_pret(conn, pret_id, pret_row=pret)

                # Supprimer anciens items et recréer
                conn.execute('DELETE FROM pret_materiels WHERE pret_id = ?', (pret_id,))
                for desc, mat_id in items:
                    conn.execute(
                        'INSERT INTO pret_materiels (pret_id, materiel_id, description) VALUES (?, ?, ?)',
                        (pret_id, mat_id, desc)
                    )
                    if mat_id:
                        conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (mat_id,))

                now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

                # Mettre à jour le snapshot de classe si la personne change
                pers_nouveau = conn.execute('SELECT classe FROM personnes WHERE id = ?', (personne_id,)).fetchone()
                classe_snap = pers_nouveau['classe'] if pers_nouveau else ''

                # Trace : clé stable (personne déclarée ou session), nom figé
                # et poste. Les prêts antérieurs ne sont jamais réécrits.
                auteur = auteur_trace()
                conn.execute(
                    '''UPDATE prets SET personne_id=?, descriptif_objets=?, notes=?,
                       duree_pret_jours=?, duree_pret_heures=?, type_duree=?, date_retour_prevue=?,
                       classe_snapshot=?, materiel_id=NULL, lieu_id=?, date_modification=?,
                       modifie_par_cle=?, modifie_par_nom=?,
                       modifie_sur_poste_id=?, modifie_sur_poste_nom=?,
                       emprunteur_fiche_id=?, emprunteur_nom=?
                       WHERE id=?''',
                    (personne_id, descriptif, notes, duree_pret_jours, duree_pret_heures,
                     duree_type, date_retour_prevue, classe_snap, lieu_id, now,
                     auteur['cle'], auteur['nom'],
                     auteur['poste_id'], auteur['poste_nom'],
                     emprunteur_fiche_id, emprunteur_nom, pret_id)
                )
                conn.commit()
                flash('Prêt modifié avec succès.', 'success')
                return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    # Charger les items existants
    pret_items = conn.execute('''
        SELECT pm.*, inv.marque, inv.modele, inv.numero_inventaire
        FROM pret_materiels pm
        LEFT JOIN inventaire inv ON pm.materiel_id = inv.id
        WHERE pm.pret_id = ?
    ''', (pret_id,)).fetchall()
    pret_linked_items, pret_free_text_items = _split_items_by_kind(pret_items)

    personnes = conn.execute(
        'SELECT * FROM personnes WHERE actif = 1 ORDER BY nom, prenom'
    ).fetchall()
    categories = conn.execute(
        'SELECT * FROM categories_materiel ORDER BY nom'
    ).fetchall()
    lieux = conn.execute(
        'SELECT * FROM lieux WHERE actif = 1 ORDER BY nom'
    ).fetchall()

    duree_defaut = get_setting('duree_alerte_defaut', '7')
    unite_defaut = get_setting('duree_alerte_unite', 'jours')
    selected_fiche_id = (
        pret['emprunteur_fiche_id']
        or pret['personne_annuaire_id']
        or ''
    )
    return render_template(
        'modifier_pret.html',
        pret=pret,
        selected_fiche_id=selected_fiche_id,
        **annuaire.contexte_emprunteur(conn),
        pret_items=pret_items,
        pret_linked_items=pret_linked_items,
        pret_free_text_items=pret_free_text_items,
        personnes=personnes,
        categories=categories,
        lieux=lieux,
        duree_defaut=duree_defaut,
        unite_defaut=unite_defaut,
        heure_fin_journee=get_setting('heure_fin_journee', '17:45'),
        mode_scanner=get_setting('mode_scanner', 'les_deux'),
        scanner_douchette_auto_validate=get_setting('scanner_douchette_auto_validate', '1')
    )



@bp.route('/pret/<int:pret_id>/prolonger', methods=['POST'])
@admin_required
def prolonger_pret(pret_id):
    """Prolonge un prêt actif sans repasser par le formulaire de modification."""
    conn = get_app_db()
    pret = conn.execute('SELECT * FROM prets WHERE id = ?', (pret_id,)).fetchone()
    if not pret:
        flash('Prêt non trouvé.', 'danger')
        return redirect(url_for('core.index'))
    if pret['retour_confirme']:
        flash('Ce prêt est déjà retourné : il ne peut plus être prolongé.', 'warning')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))
    if (pret['type_duree'] or '') == TYPE_LONGUE_DUREE:
        flash('Ce prêt est en longue durée : sa date de retour ne se prolonge pas.', 'warning')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    now_dt = datetime.now()
    nouvelle_echeance, erreur = _echeance_prolongation(conn, pret, request.form, now_dt)
    if erreur:
        flash(erreur, 'danger')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    materiel_ids = [
        row['materiel_id']
        for row in conn.execute(
            'SELECT materiel_id FROM pret_materiels WHERE pret_id = ? AND materiel_id IS NOT NULL',
            (pret_id,),
        ).fetchall()
    ]
    conflicts = find_reservation_conflicts_for_loan(
        conn, materiel_ids, nouvelle_echeance, now_dt=now_dt
    )
    if conflicts:
        for conflict in conflicts:
            flash(conflict['message'], 'warning')
        flash('Prolongation refusée : conflit avec une réservation future.', 'danger')
        return redirect(url_for('prets.detail_pret', pret_id=pret_id))

    auteur = auteur_trace()
    conn.execute(
        '''UPDATE prets SET date_retour_prevue = ?, duree_pret_jours = NULL,
           duree_pret_heures = NULL, type_duree = 'date_precise', date_modification = ?,
           modifie_par_cle = ?, modifie_par_nom = ?,
           modifie_sur_poste_id = ?, modifie_sur_poste_nom = ?
           WHERE id = ?''',
        (
            nouvelle_echeance.strftime('%Y-%m-%d'),
            now_dt.strftime('%Y-%m-%d %H:%M:%S'),
            auteur['cle'], auteur['nom'],
            auteur['poste_id'], auteur['poste_nom'],
            pret_id,
        ),
    )
    conn.commit()
    flash(
        f"Prêt prolongé jusqu'au {nouvelle_echeance.strftime('%d/%m/%Y à %H:%M')}.",
        'success',
    )
    return redirect(url_for('prets.detail_pret', pret_id=pret_id))


@bp.route('/pret/supprimer/<int:pret_id>', methods=['POST'])
@admin_required
def supprimer_pret(pret_id):
    conn = get_app_db()
    pret = conn.execute('SELECT materiel_id, retour_confirme FROM prets WHERE id = ?', (pret_id,)).fetchone()
    if pret and not pret['retour_confirme']:
        liberer_materiels_pret(conn, pret_id, pret_row=pret)

    # Evite les erreurs de contrainte FK pour les prêts issus de conversion de réservation.
    conn.execute(
        '''
        UPDATE reservations
        SET pret_id = NULL,
            statut = CASE WHEN statut = 'convertie_en_pret' THEN 'confirmee' ELSE statut END,
            updated_at = CURRENT_TIMESTAMP
        WHERE pret_id = ?
        ''',
        (pret_id,),
    )

    conn.execute('DELETE FROM pret_materiels WHERE pret_id = ?', (pret_id,))
    conn.execute('DELETE FROM prets WHERE id = ?', (pret_id,))
    conn.commit()
    flash('Prêt supprimé.', 'success')
    return redirect(url_for('core.historique'))



@bp.route('/pret/<int:pret_id>/fiche')
def fiche_pret(pret_id):
    """Générer une fiche de prêt pré-remplie imprimable."""
    conn = get_app_db()
    pret = conn.execute('''
        SELECT p.*, pe.nom, pe.prenom, pe.classe, pe.categorie,
               l.nom AS lieu_nom
        FROM prets p
        JOIN personnes pe ON p.personne_id = pe.id
        LEFT JOIN lieux l ON p.lieu_id = l.id
        WHERE p.id = ?
    ''', (pret_id,)).fetchone()

    if not pret:
        flash('Prêt non trouvé.', 'danger')
        return redirect(url_for('core.index'))

    pret_items = conn.execute('''
        SELECT pm.*, inv.marque, inv.modele, inv.numero_inventaire, inv.numero_serie
        FROM pret_materiels pm
        LEFT JOIN inventaire inv ON pm.materiel_id = inv.id
        WHERE pm.pret_id = ?
    ''', (pret_id,)).fetchall()

    nom_etablissement = get_setting('nom_etablissement', '')
    return render_template('fiche_pret.html', pret=pret, pret_items=pret_items,
                           nom_etablissement=nom_etablissement)


