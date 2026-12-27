"""Routes API consommations — CRUD, batch, statistiques, export/import CSV."""

from flask import Blueprint, request, jsonify, Response
from fabsuite_core.auth import admin_required
from fabsuite_core.poste import require_poste_ou_admin
from poste_personne import auteur_trace_comptoir as auteur_trace
from models import (get_db, get_historique_seuils_affiche, get_seuils_alerte,
                    get_seuils_alerte_historique, list_school_years,
                    seuil_depuis_historique, set_seuils_alerte)
from routes.api_reference import rows_to_list, _resolve_nom
import models
import annuaire_personnes
import correspondance_annuaire as corr_annuaire
import utilisateur_actif
from datetime import datetime, timedelta
import csv, io
import logging
import math
import re
from stock_logic import (
    consumed_quantity_for_unit,
    stock_warning_for_missing_article,
    stock_warning_for_quantity,
    stock_warning_for_unit,
)

bp = Blueprint('api_consommations', __name__)

# Petite tolerance pour une horloge de poste legerement en avance.
TOLERANCE_DATE_FUTURE = timedelta(minutes=5)


def _valider_date_saisie(value, *, defaut=None):
    """Valide et normalise une date de saisie ; renvoie (date, erreur).

    Formats acceptes : AAAA-MM-JJ HH:MM[:SS] et AAAA-MM-JJTHH:MM[:SS]
    (datetime-local). Une date illisible ou dans le futur au-dela de la
    tolerance est refusee avec un message francais.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        if defaut is not None:
            return defaut, None
        return None, 'La date de saisie est obligatoire.'
    if not isinstance(value, str):
        return None, 'La date de saisie est invalide.'
    texte = value.strip().replace('T', ' ')
    formats = (
        ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S'),
        ('%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M'),
    )
    for format_entree, format_sortie in formats:
        try:
            date_valeur = datetime.strptime(texte, format_entree)
        except ValueError:
            continue
        if date_valeur > datetime.now() + TOLERANCE_DATE_FUTURE:
            return None, 'La date de saisie ne peut pas être dans le futur.'
        return date_valeur.strftime(format_sortie), None
    return None, 'La date de saisie est invalide (format attendu : AAAA-MM-JJ HH:MM).'


def _contexte_impose():
    """Préparateur imposé par le compte connecté ou la personne du poste."""
    try:
        contexte = utilisateur_actif.contexte_utilisateur_actif()
    except Exception:
        logging.exception('Contexte utilisateur actif indisponible')
        return None
    if not contexte.get('impose'):
        return None
    preparateur = contexte.get('preparateur') if isinstance(contexte.get('preparateur'), dict) else {}
    fiche = contexte.get('fiche') if isinstance(contexte.get('fiche'), dict) else {}
    try:
        preparateur_id = int(preparateur.get('id')) if preparateur.get('id') else None
    except (TypeError, ValueError):
        preparateur_id = None
    fiche_id = str(fiche.get('id') or '').strip()
    nom = str(
        fiche.get('libelle') or preparateur.get('nom')
        or (contexte.get('compte') or {}).get('nom') or ''
    ).strip()
    if not fiche_id and not preparateur_id:
        return None
    return {
        'fiche_id': fiche_id,
        'preparateur_id': preparateur_id,
        'nom': nom,
        'key': f'fiche:{fiche_id}' if fiche_id else f'preparateur:{preparateur_id}',
    }


def _preparateur_impose():
    """Identifiant local imposé (compatibilité), sinon None."""
    impose = _contexte_impose()
    return impose.get('preparateur_id') if impose else None


def _resoudre_principal(db, payload):
    """Préparateur principal : imposé, sinon fiche Annuaire ou id local."""
    impose = _contexte_impose()
    if impose:
        return dict(impose), None
    data = payload or {}
    principal = data.get('preparateur_principal')
    if isinstance(principal, dict):
        fiche_id = principal.get('fiche_id') or principal.get('id') or ''
        preparateur_id = principal.get('preparateur_id') or ''
    else:
        fiche_id = data.get('preparateur_fiche_id') or ''
        preparateur_id = data.get('preparateur_id')
    if isinstance(preparateur_id, str) and preparateur_id.startswith('fiche:'):
        fiche_id = preparateur_id
        preparateur_id = ''
    fiche_id = str(fiche_id or '').strip()
    if fiche_id.startswith('fiche:'):
        fiche_id = fiche_id[len('fiche:'):]
    choix, erreur = annuaire_personnes.resoudre_choix(
        db, fiche_id=fiche_id, preparateur_id=preparateur_id
    )
    if erreur:
        return None, erreur
    if not choix:
        return {'fiche_id': '', 'preparateur_id': None, 'nom': '', 'key': ''}, None
    return {
        'fiche_id': choix.get('fiche_id') or '',
        'preparateur_id': choix.get('preparateur_id') or None,
        'nom': choix.get('libelle') or choix.get('nom') or '',
        'key': choix.get('key') or '',
    }, None


def _resoudre_extras(db, payload, principal):
    """Préparateurs supplémentaires facultatifs (0, 1 ou plusieurs fiches)."""
    data = payload or {}
    valeurs = data.get('preparateurs_supplementaires')
    if valeurs is None:
        valeurs = data.get('autres_preparateurs')
    fiches, erreur = annuaire_personnes.resoudre_supplementaires(
        valeurs, principal=principal, db=db
    )
    if erreur:
        return None, erreur
    extras = [
        {
            'fiche_id': f.get('fiche_id') or '',
            'preparateur_id': f.get('preparateur_id') or None,
            'nom': f.get('libelle') or f.get('nom') or '',
        }
        for f in fiches or ()
    ]
    return extras, None


def _replace_consumption_preparateurs(db, consommation_id, extras):
    db.execute(
        'DELETE FROM consommation_preparateurs WHERE consommation_id = ?',
        (consommation_id,),
    )
    for ordre, extra in enumerate(extras or ()):
        db.execute(
            '''INSERT INTO consommation_preparateurs
               (consommation_id, ordre, fiche_id, preparateur_id, nom)
               VALUES (?, ?, ?, ?, ?)''',
            (
                consommation_id, ordre, extra.get('fiche_id') or '',
                extra.get('preparateur_id') or None, extra.get('nom') or '',
            ),
        )


def _extras_par_consommation(db, ids):
    ids = [int(i) for i in ids if i]
    resultat = {i: [] for i in ids}
    if not ids:
        return resultat
    marques = ','.join('?' * len(ids))
    for ligne in db.execute(
        f'''SELECT consommation_id, ordre, fiche_id, preparateur_id, nom
            FROM consommation_preparateurs
            WHERE consommation_id IN ({marques})
            ORDER BY consommation_id, ordre''',
        ids,
    ).fetchall():
        resultat.setdefault(ligne['consommation_id'], []).append(dict(ligne))
    return resultat


def _to_float(value):
    try:
        if value is None or value == '':
            return None
        if isinstance(value, str):
            value = value.replace(',', '.').strip()
        return float(value)
    except (ValueError, TypeError):
        return None


def _normalize_unit(unit):
    return (unit or '').strip().lower().replace(' ', '')


def _to_bool_int(value):
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return 1 if int(value) != 0 else 0
    text = str(value or '').strip().lower()
    return 1 if text in ('1', 'true', 'oui', 'yes', 'on') else 0


def _normalize_referent_ids(raw_value):
    if raw_value in (None, '', []):
        return []

    values = raw_value if isinstance(raw_value, (list, tuple)) else [raw_value]
    result = []
    seen = set()
    for value in values:
        try:
            referent_id = int(value)
        except (TypeError, ValueError):
            continue
        if referent_id <= 0 or referent_id in seen:
            continue
        seen.add(referent_id)
        result.append(referent_id)
    return result


def _choix_referents_payload(payload):
    """Extrait le choix référent du payload (nouveau format ou ancien)."""
    data = payload or {}
    if 'referent_choix' in data and data.get('referent_choix') is not None:
        return data.get('referent_choix')
    if any(data.get(k) not in (None, '', []) for k in ('referent_fiches', 'referent_libres')):
        tokens = []
        for key in ('referent_fiches', 'referent_libres', 'referent_ids'):
            brut = data.get(key)
            if brut in (None, '', []):
                continue
            valeurs = brut if isinstance(brut, (list, tuple)) else [brut]
            for valeur in valeurs:
                texte = str(valeur or '').strip()
                if not texte:
                    continue
                if key == 'referent_libres':
                    tokens.append({'libre': True, 'nom': texte})
                elif key == 'referent_fiches':
                    tokens.append({'fiche_id': texte})
                else:
                    tokens.append(texte)
        return tokens
    return data.get('referent_ids', data.get('referent_id'))


def _resolve_referent_links(db, raw_value, liens_existants=None):
    """Résout les référents (fiches Annuaire, locaux, ou texte libre autorisé)."""
    return annuaire_personnes.resoudre_referents(
        raw_value, db=db, liens_existants=liens_existants
    )


def _liens_referents_existants(db, consommation_id):
    rows = db.execute(
        '''
        SELECT referent_id, fiche_id, nom_referent
        FROM consommation_referents
        WHERE consommation_id=?
        ORDER BY ordre ASC
        ''',
        (consommation_id,),
    ).fetchall()
    liens = [
        {
            'referent_id': row['referent_id'],
            'fiche_id': str(row['fiche_id'] or ''),
            'nom': str(row['nom_referent'] or ''),
        }
        for row in rows
    ]
    if not liens:
        conso = db.execute(
            'SELECT referent_id, referent_fiche_id, nom_referent FROM consommations WHERE id=?',
            (consommation_id,),
        ).fetchone()
        if conso and (conso['referent_id'] or conso['referent_fiche_id']):
            liens.append({
                'referent_id': conso['referent_id'],
                'fiche_id': str(conso['referent_fiche_id'] or ''),
                'nom': str(conso['nom_referent'] or ''),
            })
    return liens


def _replace_consumption_referents(db, consommation_id, referent_links):
    db.execute('DELETE FROM consommation_referents WHERE consommation_id=?', (consommation_id,))
    for index, link in enumerate(referent_links):
        referent_id = link.get('referent_id', link.get('id'))
        db.execute(
            '''
            INSERT INTO consommation_referents
                (consommation_id, ordre, referent_id, fiche_id, nom_referent)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (
                consommation_id, index, referent_id,
                str(link.get('fiche_id') or ''), link.get('nom') or '',
            ),
        )


def _filtre_referent_sql(valeur, alias='c'):
    """Clause SQL de filtre par référent : id local ou fiche stable h-XXXX."""
    brut = str(valeur or '').strip()
    if not brut:
        return '', []
    if re.match(r'^h-\d{4,}$', brut):
        clause = (
            f' AND ({alias}.referent_fiche_id = ?'
            f' OR EXISTS (SELECT 1 FROM consommation_referents crf'
            f' WHERE crf.consommation_id = {alias}.id AND crf.fiche_id = ?)'
            f' OR {alias}.referent_id IN (SELECT id FROM referents WHERE annuaire_id = ?)'
            f' OR EXISTS (SELECT 1 FROM consommation_referents crf2'
            f' JOIN referents r2 ON r2.id = crf2.referent_id'
            f' WHERE crf2.consommation_id = {alias}.id AND r2.annuaire_id = ?))'
        )
        return clause, [brut, brut, brut, brut]
    try:
        ref_val = int(brut)
    except (TypeError, ValueError):
        return '', []
    clause = (
        f' AND ({alias}.referent_id = ?'
        f' OR EXISTS (SELECT 1 FROM consommation_referents crf'
        f' WHERE crf.consommation_id = {alias}.id AND crf.referent_id = ?))'
    )
    return clause, [ref_val, ref_val]


def _filtre_preparateur_sql(fiche_id='', preparateur_id='', db=None, alias='c'):
    """Clause SQL de filtre préparateur sur la fiche stable h-XXXX.

    Les lignes historiques sans preparateur_fiche_id sont rapprochées via la
    table de correspondance (preparateur_id local -> fiche). Le repli local
    est gardé seulement pour un ancien id sans fiche (compte générique).
    """
    fiche = str(fiche_id or '').strip()
    if fiche.startswith('fiche:'):
        fiche = fiche[len('fiche:'):].strip()
    legacy = str(preparateur_id or '').strip()
    if fiche.startswith('local:'):
        legacy, fiche = fiche[len('local:'):].strip(), ''
    if fiche:
        locaux = annuaire_personnes.preparateurs_locaux_pour_fiche(fiche, db)
        clause = f' AND ({alias}.preparateur_fiche_id = ?'
        params = [fiche]
        if locaux:
            marques = ','.join('?' * len(locaux))
            clause += (
                f' OR (({alias}.preparateur_fiche_id IS NULL'
                f" OR TRIM({alias}.preparateur_fiche_id) = '')"
                f' AND {alias}.preparateur_id IN ({marques}))'
            )
            params.extend(locaux)
        clause += ')'
        return clause, params
    if legacy:
        try:
            local_id = int(legacy)
        except (TypeError, ValueError):
            return '', []
        if local_id <= 0:
            return '', []
        mappee = annuaire_personnes.fiche_pour_preparateur_local(local_id, db)
        if mappee:
            return _filtre_preparateur_sql(fiche_id=mappee, db=db, alias=alias)
        # Repli documenté : compte local sans fiche (ex. compte générique).
        return f' AND {alias}.preparateur_id = ?', [local_id]
    return '', []


def _get_type_row(db, type_activite_id):
    try:
        type_id = int(type_activite_id)
    except (TypeError, ValueError):
        return None
    return db.execute(
        'SELECT id, nom, unite_defaut FROM types_activite WHERE id=?',
        (type_id,),
    ).fetchone()


def _valider_saisie_consommation(db, payload, prefixe=''):
    """Refuse une saisie vide, un type inconnu ou une valeur negative."""
    if not _get_type_row(db, payload.get('type_activite_id')):
        return f"{prefixe}Le type d'activité est obligatoire."
    champs = (
        ('quantite', 'La quantité'),
        ('poids_grammes', 'Le poids'),
        ('longueur_mm', 'La longueur'),
        ('largeur_mm', 'La largeur'),
        ('surface_m2', 'La surface'),
        ('epaisseur', "L'épaisseur"),
        ('nb_feuilles', 'Le nombre de feuilles'),
        ('nb_feuilles_plastique', 'Le nombre de feuilles plastiques'),
    )
    for cle, libelle in champs:
        brut = payload.get(cle)
        if brut in (None, ''):
            continue
        valeur = _to_float(brut)
        if valeur is None or not math.isfinite(valeur):
            return f"{prefixe}{libelle} est invalide."
        if valeur < 0:
            return f"{prefixe}{libelle} : valeur négative interdite."
    return None


def _is_paper_type(type_row):
    if not type_row:
        return False
    type_name = str(type_row['nom'] or '').strip().lower()
    default_unit = str(type_row['unite_defaut'] or '').strip().lower()
    return type_name == 'impression papier' or default_unit == 'feuilles'


def _paper_material_matches(name, format_papier, impression_mode):
    text = str(name or '').strip().lower()
    format_token = str(format_papier or '').strip().lower()
    if not text or not format_token or format_token not in text:
        return False
    if impression_mode == 'couleur':
        return 'couleur' in text
    return 'n&b' in text or 'nb' in text or ('noir' in text and 'blanc' in text)


def _resolve_paper_material_id(db, type_row, action):
    format_papier = str(action.get('format_papier') or '').strip().upper()
    impression_mode = str(action.get('impression_couleur') or '').strip().lower()
    if not format_papier or impression_mode not in ('couleur', 'nb'):
        return None

    try:
        machine_id = int(action.get('machine_id') or 0)
    except (TypeError, ValueError):
        machine_id = 0

    if machine_id:
        rows = db.execute(
            '''
            SELECT m.id, m.nom
            FROM machine_type_materiau mtm
            JOIN materiaux m ON m.id = mtm.materiau_id
            WHERE mtm.machine_id=? AND mtm.type_activite_id=? AND m.actif=1
            ORDER BY m.nom ASC
            ''',
            (machine_id, type_row['id']),
        ).fetchall()
    else:
        rows = db.execute(
            '''
            SELECT DISTINCT m.id, m.nom
            FROM machine_type_materiau mtm
            JOIN machine_type_activite mta
              ON mta.machine_id = mtm.machine_id AND mta.type_activite_id = mtm.type_activite_id
            JOIN materiaux m ON m.id = mtm.materiau_id
            WHERE mtm.type_activite_id=? AND m.actif=1
            ORDER BY m.nom ASC
            ''',
            (type_row['id'],),
        ).fetchall()

    for row in rows:
        if _paper_material_matches(row['nom'], format_papier, impression_mode):
            return row['id']
    return None


def _resolve_effective_material_id(db, action):
    try:
        current_id = int(action.get('materiau_id') or 0)
    except (TypeError, ValueError):
        current_id = 0

    type_row = _get_type_row(db, action.get('type_activite_id'))
    if not _is_paper_type(type_row):
        return current_id or None

    resolved_id = _resolve_paper_material_id(db, type_row, action)
    return resolved_id or (current_id or None)


def _serialize_consumption_detail(db, consommation_id):
    row = db.execute(
        '''
        SELECT c.*,
               COALESCE(p.nom, c.nom_preparateur) as preparateur_nom,
               COALESCE(t.nom, c.nom_type_activite) as type_activite_nom,
               t.icone as type_icone, t.badge_class,
               COALESCE(m.nom, c.nom_machine) as machine_nom,
               COALESCE(cl.nom, c.nom_classe) as classe_nom,
               COALESCE(
                   NULLIF((
                       SELECT GROUP_CONCAT(ref_names.nom, ' | ')
                       FROM (
                           SELECT COALESCE(NULLIF(cr.nom_referent, ''), r2.nom) AS nom
                           FROM consommation_referents cr
                           LEFT JOIN referents r2 ON r2.id = cr.referent_id
                           WHERE cr.consommation_id = c.id
                           ORDER BY cr.ordre ASC
                       ) AS ref_names
                   ), ''),
                   COALESCE(NULLIF(c.nom_referent, ''), r.nom)
               ) as referent_nom,
               r.categorie as referent_categorie,
               COALESCE(mat.nom, c.nom_materiau) as materiau_nom,
               mat.unite as materiau_unite,
               mat.image_path as materiau_image_path
        FROM consommations c
        LEFT JOIN preparateurs p ON c.preparateur_id=p.id
        LEFT JOIN types_activite t ON c.type_activite_id=t.id
        LEFT JOIN machines m ON c.machine_id=m.id
        LEFT JOIN classes cl ON c.classe_id=cl.id
        LEFT JOIN referents r ON c.referent_id=r.id
        LEFT JOIN materiaux mat ON c.materiau_id=mat.id
        WHERE c.id=?
        ''',
        (consommation_id,),
    ).fetchone()
    if not row:
        return None

    payload = dict(row)
    referent_rows = db.execute(
        '''
        SELECT referent_id, fiche_id, nom_referent
        FROM consommation_referents
        WHERE consommation_id=?
        ORDER BY ordre ASC
        ''',
        (consommation_id,),
    ).fetchall()
    liens = []
    for ref in referent_rows:
        rid = int(ref['referent_id']) if ref['referent_id'] else None
        nom = str(ref['nom_referent'] or '').strip()
        if not nom and rid:
            ligne_nom = db.execute(
                'SELECT nom FROM referents WHERE id=?', (rid,)
            ).fetchone()
            nom = str(ligne_nom['nom'] or '').strip() if ligne_nom else ''
        liens.append({
            'referent_id': rid,
            'id': rid,
            'fiche_id': str(ref['fiche_id'] or '').strip(),
            'nom': nom,
        })
    if not liens and (payload.get('referent_id') or payload.get('referent_fiche_id')):
        rid = int(payload['referent_id']) if payload.get('referent_id') else None
        liens.append({
            'referent_id': rid,
            'id': rid,
            'fiche_id': str(payload.get('referent_fiche_id') or '').strip(),
            'nom': str(payload.get('nom_referent') or '').strip(),
        })
    payload['referent_ids'] = [l['referent_id'] for l in liens if l.get('referent_id')]
    payload['referent_fiches'] = [l['fiche_id'] for l in liens if l.get('fiche_id')]
    payload['referent_fiche_id'] = liens[0]['fiche_id'] if liens else str(payload.get('referent_fiche_id') or '')
    payload['referent_liens'] = liens
    extras = _extras_par_consommation(db, [consommation_id]).get(consommation_id, [])
    payload['preparateurs_supplementaires'] = extras
    payload['preparateurs_supplementaires_noms'] = [
        e.get('nom') or '' for e in extras if e.get('nom')
    ]
    corr_annuaire.enrichir_consommations([payload], models.DATA_DIR, detail=True)
    return payload


def _alertes_saisie(db, action, surface, date_saisie, historique=None):
    """Avertissements avant enregistrement d'une saisie.

    Deux cas sont signales sans bloquer : une surface incoherente avec les
    dimensions (unite cm2/mm2) et une quantite qui depasse le seuil configure
    de la categorie. Le client peut reenvoyer la saisie avec
    `confirmer_alertes` pour passer outre.
    """
    from surface_checks import (SEUIL_SURFACE_UNITAIRE_M2, depasse_seuil,
                                diagnose_surface, normaliser_unite,
                                valeur_saisie)

    type_row = _get_type_row(db, action.get('type_activite_id'))
    if not type_row:
        return []
    unite = normaliser_unite(type_row['unite_defaut'])

    alertes = []
    if unite == 'm²':
        diag = diagnose_surface(
            surface, action.get('longueur_mm'), action.get('largeur_mm'))
        if diag['alerte'] == 'unite':
            alertes.append({
                'code': 'unite',
                'type': type_row['nom'],
                'message': (
                    f"{type_row['nom']} : surface {float(surface or 0):g} m², soit "
                    f"{diag['facteur']:g}× les dimensions "
                    f"({diag['surface_dimensions_m2']:g} m² attendu) — "
                    f"unité probablement saisie en cm²/mm² ?"
                ),
                'surface_m2': round(float(surface or 0), 4),
                'proposition_m2': diag['surface_dimensions_m2'],
                'facteur': diag['facteur'],
            })

    if historique is None:
        historique = get_seuils_alerte_historique(db)
    seuil = seuil_depuis_historique(historique.get(type_row['id']), date_saisie)
    if seuil is None and unite == 'm²':
        seuil = SEUIL_SURFACE_UNITAIRE_M2
    valeur = valeur_saisie(
        unite, action.get('poids_grammes'), surface,
        action.get('nb_feuilles'))
    if depasse_seuil(valeur, seuil):
        alertes.append({
            'code': 'seuil',
            'type': type_row['nom'],
            'message': (
                f"{type_row['nom']} : {valeur:g} {unite} dépasse le seuil "
                f"de {seuil:g} {unite}"
            ),
            'valeur': round(valeur, 4),
            'seuil': round(float(seuil), 4),
            'unite': unite,
        })
    return alertes


def _alertes_response(alertes, prefix=''):
    messages = [a['message'] for a in alertes]
    if prefix:
        messages = [f"{prefix} : {m}" for m in messages]
    return jsonify({
        'success': False,
        'code': 'alertes',
        'error': 'Vérifiez la saisie : ' + ' ; '.join(messages),
        'alertes': [dict(a, action=a.get('action', 0)) for a in alertes],
    }), 409


def _surface_from_action(action):
    surface = _to_float(action.get('surface_m2'))
    if surface is not None and math.isfinite(surface) and surface >= 0:
        return surface
    longueur_mm = _to_float(action.get('longueur_mm'))
    largeur_mm = _to_float(action.get('largeur_mm'))
    if (longueur_mm and largeur_mm
            and math.isfinite(longueur_mm) and math.isfinite(largeur_mm)
            and longueur_mm > 0 and largeur_mm > 0):
        return (longueur_mm * largeur_mm) / 1e6
    return None


def _with_surface(action, surface):
    """Injecte la surface calculée des dimensions pour la déduction stock."""
    if surface is not None and action.get('surface_m2') in (None, ''):
        action['surface_m2'] = surface
    return action


def _normalized_occurrence_count(action):
    try:
        count = int(action.get('occurrence_count') or 1)
    except (TypeError, ValueError):
        count = 1
    return max(1, count)


def _resolve_material_row(db, materiau_id):
    if not materiau_id:
        return None
    return db.execute(
        'SELECT nom, count_occurrences FROM materiaux WHERE id=?',
        (materiau_id,),
    ).fetchone()


# Familles d'unités pour lesquelles les occurrences sont applicables.
_OCCURRENCE_UNITS = ('g', 'm²', 'feuilles')
_OCCURRENCE_TYPE_NAMES = ('impression 3d', 'découpe laser', 'cnc / fraisage', 'impression papier')


def _type_supports_occurrences(type_row):
    """Retourne True si le type d'activité est dans une famille qui supporte le multiplicateur."""
    type_name = str(type_row['nom'] or '').strip().lower()
    default_unit = str(type_row['unite_defaut'] or '').strip().lower()
    return default_unit in _OCCURRENCE_UNITS or type_name in _OCCURRENCE_TYPE_NAMES


def _occurrence_multiplier_allowed(db, action):
    type_row = _get_type_row(db, action.get('type_activite_id'))
    if not type_row:
        return False

    # Si le type ne supporte pas les occurrences, on n'applique jamais le multiplicateur.
    if not _type_supports_occurrences(type_row):
        return False

    # Le flag matériau est prioritaire — mais seulement dans les familles autorisées.
    material_row = _resolve_material_row(db, action.get('materiau_id'))
    if material_row and material_row['count_occurrences'] in (0, 1):
        return bool(material_row['count_occurrences'])

    # Défaut : activé pour toutes les familles supportées.
    return True


def _apply_occurrence_multiplier(db, action):
    payload = dict(action or {})
    count = _normalized_occurrence_count(payload)
    payload['occurrence_count'] = count

    if count <= 1 or not _occurrence_multiplier_allowed(db, payload):
        return payload

    poids = _to_float(payload.get('poids_grammes'))
    if poids is not None:
        payload['poids_grammes'] = poids * count

    surface = _surface_from_action(payload)
    if surface is not None:
        payload['surface_m2'] = surface * count

    nb_feuilles = _to_float(payload.get('nb_feuilles'))
    if nb_feuilles is not None:
        payload['nb_feuilles'] = int(round(nb_feuilles * count))

    nb_feuilles_plastique = _to_float(payload.get('nb_feuilles_plastique'))
    if nb_feuilles_plastique is not None:
        payload['nb_feuilles_plastique'] = int(round(nb_feuilles_plastique * count))

    payload['quantite'] = count
    payload['unite'] = 'occurrences'
    return payload


def _machine_is_compatible_with_type(db, machine_id, type_activite_id):
    if not machine_id or not type_activite_id:
        return True
    row = db.execute(
        'SELECT 1 FROM machine_type_activite WHERE machine_id=? AND type_activite_id=?',
        (machine_id, type_activite_id)
    ).fetchone()
    return bool(row)


def _machine_ids_for_type(db, type_activite_id):
    if not type_activite_id:
        return set()
    return {
        r['machine_id'] for r in db.execute(
            'SELECT machine_id FROM machine_type_activite WHERE type_activite_id=?',
            (type_activite_id,)
        ).fetchall()
    }


def _material_is_compatible_with_selection(db, type_activite_id, machine_id, materiau_id):
    if not materiau_id:
        return True

    if machine_id:
        if not type_activite_id:
            return False
        row = db.execute(
            'SELECT 1 FROM machine_type_materiau WHERE machine_id=? AND type_activite_id=? AND materiau_id=?',
            (machine_id, type_activite_id, materiau_id)
        ).fetchone()
        return bool(row)

    if type_activite_id:
        machine_ids = _machine_ids_for_type(db, type_activite_id)
        if not machine_ids:
            return False

        # Matériau autorisé si présent dans au moins une cellule de la matrice pour ce type.
        placeholders = ','.join(['?'] * len(machine_ids))
        cell_row = db.execute(
            f'''SELECT 1
                FROM machine_type_materiau
                WHERE type_activite_id=?
                  AND machine_id IN ({placeholders})
                  AND materiau_id=?
                LIMIT 1''',
            [type_activite_id, *machine_ids, materiau_id]
        ).fetchone()
        if cell_row:
            return True

        return False

    return False


def _validate_action_selection(db, action):
    type_activite_id = action.get('type_activite_id')
    machine_id = action.get('machine_id') or None
    materiau_id = action.get('materiau_id') or None

    if not _machine_is_compatible_with_type(db, machine_id, type_activite_id):
        return 'Machine incompatible avec le type d\'activité choisi.'

    if not _material_is_compatible_with_selection(db, type_activite_id, machine_id, materiau_id):
        return 'Matériau incompatible avec la machine ou le type d\'activité choisi.'

    return None


def _consumed_qty_for_unit(action, stock_unit):
    """Quantité consommée dans l'unité du stock, ou None si non convertible.

    Aucune conversion implicite : seule l'unité canonique du stock est
    comparée à la valeur réellement saisie dans les activités.
    """
    qty, _raison = consumed_quantity_for_unit(action, stock_unit)
    return qty


def _stock_article_for_material(db, materiau_id):
    """Article de stock suivi pour ce matériau, ou None s'il n'y en a pas."""
    try:
        materiau_id = int(materiau_id)
    except (ValueError, TypeError):
        return None

    return db.execute('''
        SELECT id, nom, unite, quantite_actuelle, quantite_minimum
        FROM stock_articles
        WHERE actif=1 AND materiau_id=?
        ORDER BY id ASC
        LIMIT 1
    ''', (materiau_id,)).fetchone()


def _stock_material_name(db, materiau_id):
    if not materiau_id:
        return ''
    try:
        row = db.execute(
            'SELECT nom FROM materiaux WHERE id=?', (materiau_id,)
        ).fetchone()
        return row['nom'] if row else str(materiau_id)
    except Exception:
        logging.warning('Nom du matériau %s introuvable', materiau_id, exc_info=True)
        return str(materiau_id)


def _stock_note(consommation_id, action, suffixe=''):
    note = f"Consommation #{consommation_id}"
    commentaire = (action.get('commentaire') or '').strip()
    if commentaire:
        note += f" — {commentaire[:120]}"
    return note + suffixe


def _stock_auteur():
    """Renvoie (clé stable, nom) de l'auteur du mouvement de stock."""
    try:
        trace = auteur_trace() or {}
        return (
            (trace.get('cle') or '').strip(),
            (trace.get('nom') or '').strip(),
        )
    except Exception:
        logging.warning('Auteur du mouvement stock introuvable', exc_info=True)
        return '', ''


def _write_stock_movement(db, article, mouvement, qty, note):
    """Écrit un mouvement de stock et met l'article à jour.

    Seul point d'écriture du stock d'une consommation : création, modification
    et suppression passent par ici, pour que le stock et l'historique des
    mouvements restent d'accord. La date est l'heure locale et l'auteur est
    enregistré.
    """
    avant = float(article['quantite_actuelle'] or 0)
    apres = avant - qty if mouvement == 'sortie' else avant + qty
    apres = round(apres, 6)
    maintenant = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    auteur_cle, auteur_nom = _stock_auteur()
    db.execute('''
        INSERT INTO stock_mouvements
        (article_id, type, quantite, quantite_avant, quantite_apres,
         source, utilisateur, auteur_cle, notes, date)
        VALUES (?, ?, ?, ?, ?, 'consommation', ?, ?, ?, ?)
    ''', (article['id'], mouvement, qty, avant, apres,
          auteur_nom, auteur_cle, note, maintenant))

    db.execute(
        'UPDATE stock_articles SET quantite_actuelle=?, date_modification=? WHERE id=?',
        (apres, maintenant, article['id'])
    )
    return apres


def _stock_warning_for_action(db, action, article):
    """Message clair quand la quantité d'une action ne peut pas être déduite."""
    materiau_id = action.get('materiau_id')
    mat_nom = _stock_material_name(db, materiau_id)
    if not article:
        return stock_warning_for_missing_article(mat_nom or 'inconnu')
    qty, raison = consumed_quantity_for_unit(action, article['unite'])
    if qty is not None and qty > 0:
        return None
    raisons_quantite = (
        'poids_grammes absent', 'surface_m2 absente',
        'nombre de feuilles absent', 'quantité absente',
    )
    if raison in raisons_quantite:
        return stock_warning_for_quantity(article['nom'], mat_nom)
    return stock_warning_for_unit(article['nom'], article['unite'], raison)


def _execute_stock_step(db, warnings, label, fn):
    """Exécute une écriture de stock sans bloquer la saisie, mais en la signalant.

    Les erreurs sont journalisées et remontées en avertissement ; la saisie
    d'activité reste enregistrée grâce au point de sauvegarde.
    """
    db.execute('SAVEPOINT stock_sync')
    try:
        fn()
        db.execute('RELEASE SAVEPOINT stock_sync')
    except Exception:
        logging.exception('Synchronisation stock impossible (%s)', label)
        try:
            db.execute('ROLLBACK TO SAVEPOINT stock_sync')
            db.execute('RELEASE SAVEPOINT stock_sync')
        except Exception:
            logging.exception('Point de sauvegarde stock non libéré')
        warnings.append(
            "Avertissement stock : la déduction n'a pas pu être enregistrée "
            f"({label}). La saisie est conservée ; vérifiez le stock."
        )


def _decrease_stock_from_action(db, consommation_id, action, warnings=None):
    """Décrémente le stock lié au matériau consommé; ne bloque jamais la saisie."""
    if warnings is None:
        warnings = []
    materiau_id = action.get('materiau_id')
    if not materiau_id:
        return False
    article = _stock_article_for_material(db, materiau_id)
    if not article:
        warning = stock_warning_for_missing_article(
            _stock_material_name(db, materiau_id))
        if warning not in warnings:
            warnings.append(warning)
        return False

    qty, raison = consumed_quantity_for_unit(action, article['unite'])
    if qty is None or qty <= 0:
        warning = _stock_warning_for_action(db, action, article)
        if warning and warning not in warnings:
            warnings.append(warning)
        return False

    _write_stock_movement(
        db, article, 'sortie', qty, _stock_note(consommation_id, action))
    return True


def _apply_stock_delta(db, consommation_id, ancien, nouveau, warnings=None):
    """Ajuste le stock à l'écart entre l'ancienne et la nouvelle saisie.

    Même règle que la création : ce qui est consommé sort du stock. Passer de
    5 à 7 retire 2 de plus, passer de 5 à 3 rend 2, et changer de matériau
    rend l'ancien puis retire le nouveau. `nouveau` vaut None pour une
    suppression : tout est rendu. Les déductions impossibles sont signalées.
    """
    if warnings is None:
        warnings = []
    article_ancien = (_stock_article_for_material(db, ancien.get('materiau_id'))
                      if ancien else None)
    article_nouveau = (_stock_article_for_material(db, nouveau.get('materiau_id'))
                       if nouveau else None)
    if article_ancien:
        qty_ancienne, _ = consumed_quantity_for_unit(
            ancien, article_ancien['unite'])
        if qty_ancienne is None or qty_ancienne <= 0:
            warning = _stock_warning_for_action(db, ancien, article_ancien)
            if warning and warning not in warnings:
                warnings.append(warning)
            qty_ancienne = 0.0
    else:
        qty_ancienne = 0.0

    if article_nouveau:
        qty_nouvelle, _ = consumed_quantity_for_unit(
            nouveau, article_nouveau['unite'])
        if qty_nouvelle is None or qty_nouvelle <= 0:
            warning = _stock_warning_for_action(db, nouveau, article_nouveau)
            if warning and warning not in warnings:
                warnings.append(warning)
            qty_nouvelle = 0.0
    else:
        qty_nouvelle = 0.0
        if nouveau is not None and nouveau.get('materiau_id'):
            warning = stock_warning_for_missing_article(
                _stock_material_name(db, nouveau.get('materiau_id')))
            if warning not in warnings:
                warnings.append(warning)

    if (article_ancien and article_nouveau
            and article_ancien['id'] == article_nouveau['id']):
        delta = round(qty_nouvelle - qty_ancienne, 6)
        if delta > 0:
            _write_stock_movement(
                db, article_nouveau, 'sortie', delta,
                _stock_note(consommation_id, nouveau, ' (correction)'))
        elif delta < 0:
            _write_stock_movement(
                db, article_nouveau, 'entree', -delta,
                _stock_note(consommation_id, nouveau, ' (correction)'))
        return

    if article_ancien and qty_ancienne > 0:
        _write_stock_movement(
            db, article_ancien, 'entree', qty_ancienne,
            _stock_note(consommation_id, ancien, ' (correction)'))
    if article_nouveau and qty_nouvelle > 0:
        _write_stock_movement(
            db, article_nouveau, 'sortie', qty_nouvelle,
            _stock_note(consommation_id, nouveau, ' (correction)'))


DUPLICATE_WINDOW_SECONDS = 120


def _to_number(value):
    try:
        if value in (None, ''):
            return 0.0
        return round(float(value), 3)
    except (TypeError, ValueError):
        return 0.0


def _find_recent_duplicate(db, payload, date_saisie, surface=None):
    """Id d'une consommation identique saisie dans la fenêtre courte, sinon None.

    Sert à repérer un double clic sur « Enregistrer » : même type, même machine,
    même matériau, mêmes quantités et même projet à moins de deux minutes.
    """
    try:
        type_id = int(payload.get('type_activite_id') or 0)
    except (TypeError, ValueError):
        return None
    if not type_id:
        return None

    try:
        machine_id = int(payload.get('machine_id') or 0)
    except (TypeError, ValueError):
        machine_id = 0
    try:
        materiau_id = int(payload.get('materiau_id') or 0)
    except (TypeError, ValueError):
        materiau_id = 0

    date_saisie = date_saisie or datetime.now().strftime('%Y-%m-%d %H:%M')
    window = f'{DUPLICATE_WINDOW_SECONDS} seconds'

    rows = db.execute(
        '''
        SELECT id, quantite, poids_grammes, surface_m2, nb_feuilles, projet_nom, preparateur_id
        FROM consommations
        WHERE type_activite_id = ?
          AND IFNULL(machine_id, 0) = ?
          AND IFNULL(materiau_id, 0) = ?
          AND datetime(date_saisie) BETWEEN datetime(?, ?) AND datetime(?, ?)
        ''',
        (type_id, machine_id, materiau_id, date_saisie, f'-{window}', date_saisie, f'+{window}'),
    ).fetchall()

    projet = str(payload.get('projet_nom') or '').strip().lower()
    try:
        preparateur_id = int(payload.get('preparateur_id') or 0)
    except (TypeError, ValueError):
        preparateur_id = 0

    cible = (
        _to_number(payload.get('quantite')),
        _to_number(payload.get('poids_grammes')),
        _to_number(surface if surface is not None else payload.get('surface_m2')),
        _to_number(payload.get('nb_feuilles')),
    )

    for row in rows:
        if str(row['projet_nom'] or '').strip().lower() != projet:
            continue
        if preparateur_id and row['preparateur_id'] and int(row['preparateur_id']) != preparateur_id:
            continue
        candidat = (
            _to_number(row['quantite']),
            _to_number(row['poids_grammes']),
            _to_number(row['surface_m2']),
            _to_number(row['nb_feuilles']),
        )
        if candidat == cible:
            return row['id']
    return None


def _duplicate_response(duplicate_id, message):
    """Réponse 409 invitant à confirmer explicitement un doublon."""
    return jsonify({
        'success': False,
        'code': 'doublon',
        'duplicate_id': duplicate_id,
        'error': message,
    }), 409


# ── CRUD Consommations ──

@bp.route('/api/consommations', methods=['GET'])
def api_get_consommations():
    db = get_db()
    try:
        date_debut = request.args.get('date_debut','')
        date_fin   = request.args.get('date_fin','')
        type_activite_id = request.args.get('type_activite_id','')
        preparateur_fiche_id = request.args.get('preparateur_fiche_id','').strip()
        preparateur_id   = request.args.get('preparateur_id','')
        classe_id  = request.args.get('classe_id','')
        referent_id= request.args.get('referent_id','')
        q          = request.args.get('q','').strip()
        try:
            page = max(1, int(request.args.get('page', 1) or 1))
            per_page = min(max(1, int(request.args.get('per_page', 50) or 50)), 10000)
        except (TypeError, ValueError):
            return jsonify({
                'success': False,
                'error': 'Paramètres de pagination invalides.',
            }), 400
        for nom_param, valeur_param in (
            ('type_activite_id', type_activite_id),
            ('classe_id', classe_id),
        ):
            if valeur_param:
                try:
                    int(valeur_param)
                except (TypeError, ValueError):
                    return jsonify({
                        'success': False,
                        'error': f"Paramètre {nom_param} invalide.",
                    }), 400

        query = '''
            SELECT c.*,
                   COALESCE(p.nom, c.nom_preparateur) as preparateur_nom,
                   COALESCE(t.nom, c.nom_type_activite) as type_activite_nom,
                   t.icone as type_icone, t.badge_class,
                   COALESCE(m.nom, c.nom_machine) as machine_nom,
                   COALESCE(cl.nom, c.nom_classe) as classe_nom,
                   COALESCE(
                       NULLIF((
                           SELECT GROUP_CONCAT(ref_names.nom, ' | ')
                           FROM (
                               SELECT COALESCE(NULLIF(cr.nom_referent, ''), r2.nom) AS nom
                               FROM consommation_referents cr
                               LEFT JOIN referents r2 ON r2.id = cr.referent_id
                               WHERE cr.consommation_id = c.id
                               ORDER BY cr.ordre ASC
                           ) AS ref_names
                       ), ''),
                       COALESCE(NULLIF(c.nom_referent, ''), r.nom)
                   ) as referent_nom,
                   r.categorie as referent_categorie,
                     COALESCE(mat.nom, c.nom_materiau) as materiau_nom,
                     mat.unite as materiau_unite,
                     mat.image_path as materiau_image_path
            FROM consommations c
            LEFT JOIN preparateurs p ON c.preparateur_id=p.id
            LEFT JOIN types_activite t ON c.type_activite_id=t.id
            LEFT JOIN machines m ON c.machine_id=m.id
            LEFT JOIN classes cl ON c.classe_id=cl.id
            LEFT JOIN referents r ON c.referent_id=r.id
            LEFT JOIN materiaux mat ON c.materiau_id=mat.id
            WHERE 1=1
        '''
        params = []
        count_q = 'SELECT COUNT(*) as total FROM consommations c WHERE 1=1'
        cp = []

        for col, val, cast in [
            ('c.date_saisie >=', date_debut, str),
            ('c.date_saisie <=', date_fin + ' 23:59:59' if date_fin and len(date_fin) == 10 else date_fin, str),
            ('c.type_activite_id =', type_activite_id, int),
            ('c.classe_id =', classe_id, int),
        ]:
            if val:
                query += f' AND {col} ?'; params.append(cast(val))
                count_q += f' AND {col} ?'; cp.append(cast(val))

        clause_prep, valeurs_prep = _filtre_preparateur_sql(
            preparateur_fiche_id, preparateur_id, db
        )
        if clause_prep:
            query += clause_prep
            params.extend(valeurs_prep)
            count_q += clause_prep
            cp.extend(valeurs_prep)

        if referent_id:
            clause_ref, valeurs_ref = _filtre_referent_sql(referent_id)
            query += clause_ref
            params.extend(valeurs_ref)
            count_q += clause_ref
            cp.extend(valeurs_ref)

        if q:
            query   += ' AND c.projet_nom LIKE ?'; params.append(f'%{q}%')
            count_q += ' AND c.projet_nom LIKE ?'; cp.append(f'%{q}%')

        total = db.execute(count_q, cp).fetchone()['total']
        query += ' ORDER BY c.date_saisie DESC, c.created_at DESC LIMIT ? OFFSET ?'
        params.extend([per_page, (page-1)*per_page])

        lignes = rows_to_list(db.execute(query, params).fetchall())
        extras_map = _extras_par_consommation(db, [l.get('id') for l in lignes])
        for ligne in lignes:
            extras = extras_map.get(ligne.get('id'), [])
            ligne['preparateurs_supplementaires'] = extras
            ligne['preparateurs_supplementaires_noms'] = [
                e.get('nom') or '' for e in extras if e.get('nom')
            ]
        corr_annuaire.enrichir_consommations(lignes, models.DATA_DIR)
        return jsonify({
            'data': lignes,
            'total': total, 'page': page, 'per_page': per_page,
            'pages': max(1, (total + per_page - 1) // per_page),
        })
    finally:
        db.close()


@bp.route('/api/consommations/<int:id>', methods=['GET'])
def api_get_consommation(id):
    db = get_db()
    try:
        payload = _serialize_consumption_detail(db, id)
        if not payload:
            return jsonify({'success': False, 'error': 'Saisie introuvable'}), 404
        return jsonify({'success': True, 'data': payload})
    finally:
        db.close()


@bp.route('/api/consommations', methods=['POST'])
@require_poste_ou_admin
def api_create_consommation():
    data = request.get_json(); db = get_db()
    try:
        if not isinstance(data, dict):
            return jsonify({'success': False, 'error': 'Données invalides'}), 400
        payload = dict(data or {})
        date_valide, erreur_date = _valider_date_saisie(
            payload.get('date_saisie'),
            defaut=datetime.now().strftime('%Y-%m-%d %H:%M'),
        )
        if erreur_date:
            return jsonify({'success': False, 'error': erreur_date}), 400
        payload['date_saisie'] = date_valide
        validation_saisie = _valider_saisie_consommation(db, payload)
        if validation_saisie:
            return jsonify({'success': False, 'error': validation_saisie}), 400
        principal, erreur_principal = _resoudre_principal(db, payload)
        if erreur_principal:
            return jsonify({'success': False, 'error': erreur_principal}), 400
        extras, erreur_extras = _resoudre_extras(db, payload, principal)
        if erreur_extras:
            return jsonify({'success': False, 'error': erreur_extras}), 400
        payload['preparateur_id'] = principal.get('preparateur_id')
        payload['preparateur_fiche_id'] = principal.get('fiche_id') or ''
        payload['materiau_id'] = _resolve_effective_material_id(db, payload)
        payload = _apply_occurrence_multiplier(db, payload)

        validation_error = _validate_action_selection(db, payload)
        if validation_error:
            return jsonify({'success': False, 'error': validation_error}), 400

        surface = _surface_from_action(payload)
        payload = _with_surface(payload, surface)

        if not _to_bool_int(payload.get('confirmer_alertes', 0)):
            alertes = _alertes_saisie(
                db, payload, surface,
                payload.get('date_saisie') or datetime.now().strftime('%Y-%m-%d %H:%M'))
            if alertes:
                return _alertes_response(alertes)

        if not _to_bool_int(payload.get('confirmer_doublon', 0)):
            duplicate_id = _find_recent_duplicate(db, payload, payload.get('date_saisie'), surface)
            if duplicate_id:
                return _duplicate_response(
                    duplicate_id,
                    'Une saisie identique a déjà été enregistrée il y a moins de deux minutes.',
                )

        referent_links, erreur_referents = _resolve_referent_links(
            db, _choix_referents_payload(payload)
        )
        if erreur_referents:
            db.rollback()
            return jsonify({'success': False, 'error': erreur_referents}), 400
        primary_referent = referent_links[0] if referent_links else None

        nom_prep = principal.get('nom') or _resolve_nom(db, 'preparateurs', payload.get('preparateur_id'))
        nom_type = _resolve_nom(db, 'types_activite', payload.get('type_activite_id'))
        nom_mach = _resolve_nom(db, 'machines', payload.get('machine_id'))
        nom_cls  = _resolve_nom(db, 'classes', payload.get('classe_id'))
        nom_mat  = _resolve_nom(db, 'materiaux', payload.get('materiau_id'))
        trace = auteur_trace()

        cur = db.execute('''
            INSERT INTO consommations (
                date_saisie, preparateur_id, preparateur_fiche_id, type_activite_id, machine_id,
                classe_id, referent_id, referent_fiche_id, materiau_id,
                nom_preparateur, nom_type_activite, nom_machine, nom_classe, nom_referent, nom_materiau,
                quantite, unite,
                poids_grammes, longueur_mm, largeur_mm, surface_m2, epaisseur,
                nb_feuilles, format_papier,
                nb_feuilles_plastique, type_feuille, commentaire,
                impression_couleur, projet_nom, projet_personnel,
                identite_cle, identite_nom, poste_id, poste_nom
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (
            payload.get('date_saisie', datetime.now().strftime('%Y-%m-%d %H:%M')),
            payload.get('preparateur_id'), payload.get('preparateur_fiche_id') or '',
            payload.get('type_activite_id'),
            payload.get('machine_id') or None, payload.get('classe_id') or None,
            (primary_referent.get('referent_id') if primary_referent else None),
            (primary_referent.get('fiche_id') if primary_referent else '') or '',
            payload.get('materiau_id') or None,
            nom_prep, nom_type, nom_mach, nom_cls, (primary_referent['nom'] if primary_referent else ''), nom_mat,
            payload.get('quantite') or 0, payload.get('unite',''),
            payload.get('poids_grammes') or None,
            payload.get('longueur_mm') or None, payload.get('largeur_mm') or None,
            surface or None,
            payload.get('epaisseur') or None,
            payload.get('nb_feuilles') or None, payload.get('format_papier') or None,
            payload.get('nb_feuilles_plastique') or None,
            payload.get('type_feuille') or None, payload.get('commentaire',''),
            payload.get('impression_couleur',''),
            payload.get('projet_nom',''),
            _to_bool_int(payload.get('projet_personnel', 0)),
            trace['cle'], trace['nom'], trace['poste_id'], trace['poste_nom'],
        ))

        _replace_consumption_referents(db, cur.lastrowid, referent_links)
        _replace_consumption_preparateurs(db, cur.lastrowid, extras)

        # Synchronisation stock non bloquante (on autorise les stocks négatifs).
        # Les déductions impossibles sont signalées dans la réponse.
        warnings_stock = []
        _execute_stock_step(
            db, warnings_stock, 'création de saisie',
            lambda: _decrease_stock_from_action(
                db, cur.lastrowid, payload, warnings_stock),
        )

        db.commit()
        return jsonify({'success': True, 'id': cur.lastrowid,
                        'avertissements_stock': warnings_stock}), 201
    except Exception:
        db.rollback()
        logging.exception('Enregistrement de consommation impossible')
        return jsonify({'success':False,'error':'Enregistrement impossible (données invalides)'}), 400
    finally:
        db.close()


@bp.route('/api/consommations/batch', methods=['POST'])
@require_poste_ou_admin
def api_create_consommation_batch():
    """Crée plusieurs consommations en une seule requête (multi-action saisie)."""
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'Données invalides'}), 400
    actions = data.get('actions', [])
    if not actions:
        return jsonify({'success': False, 'error': 'Aucune action fournie'}), 400
    date_valide, erreur_date = _valider_date_saisie(
        data.get('date_saisie'),
        defaut=datetime.now().strftime('%Y-%m-%d %H:%M'),
    )
    if erreur_date:
        return jsonify({'success': False, 'error': erreur_date}), 400

    common = {
        'date_saisie': date_valide,
        'preparateur_id': data.get('preparateur_id'),
        'classe_id': data.get('classe_id'),
        'referent_ids': data.get('referent_ids', data.get('referent_id')),
        'referent_choix': data.get('referent_choix'),
        'referent_fiches': data.get('referent_fiches'),
        'referent_libres': data.get('referent_libres'),
        'projet_nom': data.get('projet_nom', ''),
        'projet_personnel': _to_bool_int(data.get('projet_personnel', 0)),
        'confirmer_doublon': _to_bool_int(data.get('confirmer_doublon', 0)),
        'confirmer_alertes': _to_bool_int(data.get('confirmer_alertes', 0)),
    }

    db = get_db()
    ids = []
    warnings_stock = []
    trace = auteur_trace()
    try:
        principal, erreur_principal = _resoudre_principal(db, data)
        if erreur_principal:
            return jsonify({'success': False, 'error': erreur_principal}), 400
        extras, erreur_extras = _resoudre_extras(db, data, principal)
        if erreur_extras:
            return jsonify({'success': False, 'error': erreur_extras}), 400
        common['preparateur_id'] = principal.get('preparateur_id')
        common['preparateur_fiche_id'] = principal.get('fiche_id') or ''
        nom_prep = principal.get('nom') or _resolve_nom(db, 'preparateurs', common['preparateur_id'])
        nom_cls  = _resolve_nom(db, 'classes', common['classe_id'])
        referent_links, erreur_referents = _resolve_referent_links(
            db, _choix_referents_payload(common)
        )
        if erreur_referents:
            db.rollback()
            return jsonify({'success': False, 'error': erreur_referents}), 400
        primary_referent = referent_links[0] if referent_links else None

        for index, action in enumerate(actions, start=1):
            action_payload = dict(action or {})
            erreur_saisie = _valider_saisie_consommation(
                db, action_payload, prefixe=f'Action {index} : '
            )
            if erreur_saisie:
                db.rollback()
                return jsonify({'success': False, 'error': erreur_saisie}), 400
            action_payload['materiau_id'] = _resolve_effective_material_id(db, action_payload)
            action_payload = _apply_occurrence_multiplier(db, action_payload)

            validation_error = _validate_action_selection(db, action_payload)
            if validation_error:
                db.rollback()
                return jsonify({'success': False, 'error': f'Action {index}: {validation_error}'}), 400

            surface = _surface_from_action(action_payload)
            action_payload = _with_surface(action_payload, surface)

            if not common['confirmer_alertes']:
                alertes = _alertes_saisie(
                    db, action_payload, surface, common['date_saisie'])
                if alertes:
                    db.rollback()
                    return _alertes_response(alertes, prefix=f'Action {index}')

            if not common['confirmer_doublon']:
                # Le projet et le préparateur viennent de la saisie commune, pas de l'action.
                detection_payload = dict(action_payload)
                detection_payload['projet_nom'] = common.get('projet_nom', '')
                detection_payload['preparateur_id'] = common.get('preparateur_id')
                duplicate_id = _find_recent_duplicate(
                    db, detection_payload, common['date_saisie'], surface
                )
                if duplicate_id:
                    db.rollback()
                    return _duplicate_response(
                        duplicate_id,
                        f'Action {index} : saisie identique déjà enregistrée il y a moins de deux minutes.',
                    )

            nom_type = _resolve_nom(db, 'types_activite', action_payload.get('type_activite_id'))
            nom_mach = _resolve_nom(db, 'machines', action_payload.get('machine_id'))
            nom_mat  = _resolve_nom(db, 'materiaux', action_payload.get('materiau_id'))

            cur = db.execute('''
                INSERT INTO consommations (
                    date_saisie, preparateur_id, preparateur_fiche_id, type_activite_id, machine_id,
                    classe_id, referent_id, referent_fiche_id, materiau_id,
                    nom_preparateur, nom_type_activite, nom_machine, nom_classe, nom_referent, nom_materiau,
                    quantite, unite,
                    poids_grammes, longueur_mm, largeur_mm, surface_m2, epaisseur,
                    nb_feuilles, format_papier,
                    nb_feuilles_plastique, type_feuille, commentaire,
                    impression_couleur, projet_nom, projet_personnel,
                    identite_cle, identite_nom, poste_id, poste_nom
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                common['date_saisie'], common['preparateur_id'],
                common.get('preparateur_fiche_id') or '',
                action_payload.get('type_activite_id'), action_payload.get('machine_id') or None,
                common.get('classe_id') or None,
                (primary_referent.get('referent_id') if primary_referent else None),
                (primary_referent.get('fiche_id') if primary_referent else '') or '',
                action_payload.get('materiau_id') or None,
                nom_prep, nom_type, nom_mach, nom_cls, (primary_referent['nom'] if primary_referent else ''), nom_mat,
                action_payload.get('quantite') or 0, action_payload.get('unite', ''),
                action_payload.get('poids_grammes') or None,
                action_payload.get('longueur_mm') or None, action_payload.get('largeur_mm') or None,
                surface or None,
                action_payload.get('epaisseur') or None,
                action_payload.get('nb_feuilles') or None, action_payload.get('format_papier') or None,
                action_payload.get('nb_feuilles_plastique') or None,
                action_payload.get('type_feuille') or None, action_payload.get('commentaire', ''),
                action_payload.get('impression_couleur', ''), common['projet_nom'], common['projet_personnel'],
                trace['cle'], trace['nom'], trace['poste_id'], trace['poste_nom'],
            ))
            conso_id = cur.lastrowid
            ids.append(conso_id)

            _replace_consumption_referents(db, conso_id, referent_links)
            _replace_consumption_preparateurs(db, conso_id, extras)

            # Synchronisation stock non bloquante (on autorise les stocks négatifs).
            _execute_stock_step(
                db, warnings_stock, f'action {index}',
                lambda action_payload=action_payload, conso_id=conso_id:
                    _decrease_stock_from_action(
                        db, conso_id, action_payload, warnings_stock),
            )

        db.commit()
        return jsonify({'success': True, 'ids': ids, 'count': len(ids),
                        'avertissements_stock': warnings_stock}), 201
    except Exception:
        db.rollback()
        logging.exception('Enregistrement batch impossible')
        return jsonify({
            'success': False,
            'error': 'Enregistrement impossible (données invalides)',
        }), 400
    finally:
        db.close()


@bp.route('/api/consommations/<int:id>/surface', methods=['PUT'])
@require_poste_ou_admin
def api_update_consommation_surface(id):
    """Corrige la surface d'une saisie existante (et elle seule).

    Utilise par le bouton « Corriger » du tableau des plus grosses saisies :
    quand la surface stockee vaut 10, 100 ou 10 000 fois longueur x largeur,
    la correction proposee est la surface deduite des dimensions.

    La surface est la quantite consommee pour un article de stock en m² : la
    correction applique donc l'ecart au stock, comme toute modification.
    """
    data = request.get_json(silent=True) or {}
    surface = _to_float(data.get('surface_m2'))
    if surface is None or surface < 0:
        return jsonify({'success': False, 'error': 'Surface invalide'}), 400

    db = get_db()
    try:
        row = db.execute(
            'SELECT * FROM consommations WHERE id=?', (id,)
        ).fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'Saisie introuvable'}), 404

        ancien = dict(row)
        nouveau = dict(ancien, surface_m2=round(surface, 4))
        trace = auteur_trace()

        db.execute(
            "UPDATE consommations SET surface_m2=?, "
            "identite_cle=?, identite_nom=?, poste_id=?, poste_nom=?, "
            "updated_at=datetime('now','localtime') WHERE id=?",
            (nouveau['surface_m2'], trace['cle'], trace['nom'],
             trace['poste_id'], trace['poste_nom'], id),
        )
        # La surface corrigée change la matière consommée : le stock suit
        # l'écart, avec la même règle que la modification (PR #307).
        warnings_stock = []
        _execute_stock_step(
            db, warnings_stock, 'correction de surface',
            lambda: _apply_stock_delta(db, id, ancien, nouveau, warnings_stock),
        )
        db.commit()
        return jsonify({
            'success': True,
            'id': id,
            'ancienne_surface_m2': row['surface_m2'],
            'surface_m2': round(surface, 4),
            'avertissements_stock': warnings_stock,
        })
    finally:
        db.close()


@bp.route('/api/consommations/<int:id>', methods=['DELETE'])
@admin_required
def api_delete_consommation(id):
    db = get_db()
    try:
        row = db.execute('SELECT * FROM consommations WHERE id=?', (id,)).fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'Saisie introuvable'}), 404
        # Même règle que la création, à l'envers : ce qui était sorti revient.
        warnings_stock = []
        _execute_stock_step(
            db, warnings_stock, 'suppression de saisie',
            lambda: _apply_stock_delta(db, id, dict(row), None, warnings_stock),
        )
        db.execute('DELETE FROM consommations WHERE id=?',(id,)); db.commit()
        return jsonify({'success': True, 'avertissements_stock': warnings_stock})
    except Exception as e:
        db.rollback()
        logging.exception('Suppression de consommation impossible')
        return jsonify({'success':False,'error':'Suppression impossible'}), 400
    finally:
        db.close()


@bp.route('/api/consommations/<int:id>', methods=['PUT'])
@require_poste_ou_admin
def api_update_consommation(id):
    data = request.get_json(); db = get_db()
    try:
        if not isinstance(data, dict):
            return jsonify({'success': False, 'error': 'Données invalides'}), 400
        ancien = db.execute(
            'SELECT * FROM consommations WHERE id=?', (id,)).fetchone()
        if not ancien:
            return jsonify({'success': False, 'error': 'Saisie introuvable'}), 404

        payload = dict(data or {})
        if 'date_saisie' in payload:
            date_valide, erreur_date = _valider_date_saisie(payload.get('date_saisie'))
            if erreur_date:
                return jsonify({'success': False, 'error': erreur_date}), 400
            payload['date_saisie'] = date_valide
        else:
            payload['date_saisie'] = ancien['date_saisie']
        champs_principal = ('preparateur_principal', 'preparateur_fiche_id', 'preparateur_id')
        if any(k in payload for k in champs_principal):
            principal, erreur_principal = _resoudre_principal(db, payload)
            if erreur_principal:
                # Conserver à l'identique un préparateur historique déjà
                # enregistré (ex. compte générique masqué) sans le proposer.
                fiche_demandee = str(payload.get('preparateur_fiche_id') or '').strip()
                if fiche_demandee.startswith('fiche:'):
                    fiche_demandee = fiche_demandee[len('fiche:'):]
                try:
                    prep_demande = int(payload.get('preparateur_id')) if payload.get('preparateur_id') not in (None, '', 0, '0') else None
                except (TypeError, ValueError):
                    prep_demande = None
                fiche_ancienne = str(ancien['preparateur_fiche_id'] or '') if 'preparateur_fiche_id' in ancien.keys() else ''
                if (
                    (fiche_demandee and fiche_demandee == fiche_ancienne)
                    or (not fiche_demandee and prep_demande is not None and prep_demande == ancien['preparateur_id'])
                ):
                    principal = {
                        'fiche_id': fiche_ancienne,
                        'preparateur_id': ancien['preparateur_id'],
                        'nom': ancien['nom_preparateur'] or _resolve_nom(db, 'preparateurs', ancien['preparateur_id']),
                        'key': f'fiche:{fiche_ancienne}' if fiche_ancienne else f'preparateur:{ancien["preparateur_id"]}',
                    }
                else:
                    return jsonify({'success': False, 'error': erreur_principal}), 400
        else:
            fiche_ancienne = str(ancien['preparateur_fiche_id'] or '') if 'preparateur_fiche_id' in ancien.keys() else ''
            principal = {
                'fiche_id': fiche_ancienne,
                'preparateur_id': ancien['preparateur_id'],
                'nom': ancien['nom_preparateur'] or '',
                'key': '',
            }
        modifies_extras = (
            'preparateurs_supplementaires' in payload
            or 'autres_preparateurs' in payload
        )
        extras = []
        if modifies_extras:
            extras, erreur_extras = _resoudre_extras(db, payload, principal)
            if erreur_extras:
                return jsonify({'success': False, 'error': erreur_extras}), 400
        payload['preparateur_id'] = principal.get('preparateur_id')
        payload['preparateur_fiche_id'] = principal.get('fiche_id') or ''
        payload['materiau_id'] = _resolve_effective_material_id(db, payload)
        payload = _apply_occurrence_multiplier(db, payload)

        validation_error = _validate_action_selection(db, payload)
        if validation_error:
            return jsonify({'success': False, 'error': validation_error}), 400

        surface = _surface_from_action(payload)
        payload = _with_surface(payload, surface)
        modifie_referents = any(
            k in payload for k in (
                'referent_choix', 'referent_ids', 'referent_id',
                'referent_fiches', 'referent_libres',
            )
        )
        existants_ref = _liens_referents_existants(db, id)
        if modifie_referents:
            referent_links, erreur_referents = _resolve_referent_links(
                db, _choix_referents_payload(payload),
                liens_existants=existants_ref,
            )
            if erreur_referents:
                db.rollback()
                return jsonify({'success': False, 'error': erreur_referents}), 400
        else:
            referent_links = existants_ref
        primary_referent = referent_links[0] if referent_links else None

        nom_prep = principal.get('nom') or _resolve_nom(db, 'preparateurs', payload.get('preparateur_id'))
        nom_type = _resolve_nom(db, 'types_activite', payload.get('type_activite_id'))
        nom_mach = _resolve_nom(db, 'machines', payload.get('machine_id'))
        nom_cls  = _resolve_nom(db, 'classes', payload.get('classe_id'))
        nom_mat  = _resolve_nom(db, 'materiaux', payload.get('materiau_id'))
        trace = auteur_trace()

        db.execute('''
            UPDATE consommations SET
                date_saisie=?, preparateur_id=?, preparateur_fiche_id=?, type_activite_id=?, machine_id=?,
                classe_id=?, referent_id=?, referent_fiche_id=?, materiau_id=?,
                nom_preparateur=?, nom_type_activite=?, nom_machine=?, nom_classe=?, nom_referent=?, nom_materiau=?,
                quantite=?, unite=?,
                poids_grammes=?, longueur_mm=?, largeur_mm=?, surface_m2=?, epaisseur=?,
                nb_feuilles=?, format_papier=?,
                nb_feuilles_plastique=?, type_feuille=?, commentaire=?,
                impression_couleur=?,
                projet_nom=?,
                projet_personnel=?,
                identite_cle=?, identite_nom=?, poste_id=?, poste_nom=?,
                updated_at=datetime('now','localtime')
            WHERE id=?
        ''', (
            payload.get('date_saisie'), payload.get('preparateur_id'),
            payload.get('preparateur_fiche_id') or '',
            payload.get('type_activite_id'), payload.get('machine_id') or None,
            payload.get('classe_id') or None,
            (primary_referent.get('referent_id') if primary_referent else None),
            (primary_referent.get('fiche_id') if primary_referent else '') or '',
            payload.get('materiau_id') or None,
            nom_prep, nom_type, nom_mach, nom_cls, (primary_referent['nom'] if primary_referent else ''), nom_mat,
            payload.get('quantite') or 0, payload.get('unite',''),
            payload.get('poids_grammes') or None,
            payload.get('longueur_mm') or None, payload.get('largeur_mm') or None,
            surface or None,
            payload.get('epaisseur') or None,
            payload.get('nb_feuilles') or None, payload.get('format_papier') or None,
            payload.get('nb_feuilles_plastique') or None,
            payload.get('type_feuille') or None, payload.get('commentaire',''),
            payload.get('impression_couleur',''),
            payload.get('projet_nom',''),
            _to_bool_int(payload.get('projet_personnel', 0)),
            trace['cle'], trace['nom'], trace['poste_id'], trace['poste_nom'],
            id,
        ))
        if modifie_referents:
            _replace_consumption_referents(db, id, referent_links)
        if modifies_extras:
            _replace_consumption_preparateurs(db, id, extras)
        warnings_stock = []
        _execute_stock_step(
            db, warnings_stock, 'modification de saisie',
            lambda: _apply_stock_delta(
                db, id, dict(ancien), payload, warnings_stock),
        )
        db.commit()
        return jsonify({'success': True, 'avertissements_stock': warnings_stock})
    except Exception:
        db.rollback()
        logging.exception('Modification de consommation impossible')
        return jsonify({
            'success': False,
            'error': 'Modification impossible (données invalides)',
        }), 400
    finally:
        db.close()


# ── Statistiques ──

def _stats_summary_payload(db, date_debut='', date_fin='', referent_id='', classe_id='', q='',
                           preparateur_fiche_id='', preparateur_id=''):
    """Calcule le résumé statistique d'une période, avec les filtres optionnels."""
    dd = date_debut or ''
    df = date_fin or ''
    q = (q or '').strip()
    w = '1=1'; p = []
    if dd: w+=' AND c.date_saisie >= ?'; p.append(dd)
    if df: w+=' AND c.date_saisie <= ?'; p.append(df + ' 23:59:59' if len(df) == 10 else df)
    if referent_id:
        clause_ref, valeurs_ref = _filtre_referent_sql(referent_id)
        w += clause_ref
        p.extend(valeurs_ref)
    if classe_id: w += ' AND c.classe_id = ?'; p.append(int(classe_id))
    clause_prep, valeurs_prep = _filtre_preparateur_sql(
        preparateur_fiche_id, preparateur_id, db
    )
    if clause_prep:
        w += clause_prep
        p.extend(valeurs_prep)
    if q: w += ' AND c.projet_nom LIKE ?'; p.append(f'%{q}%')

    total = db.execute(f'SELECT COUNT(*) as n FROM consommations c WHERE {w}', p).fetchone()['n']

    by_type = rows_to_list(db.execute(f'''
        SELECT t.nom,t.icone,t.couleur,t.badge_class,COUNT(*) as count
        FROM consommations c JOIN types_activite t ON c.type_activite_id=t.id
        WHERE {w} GROUP BY t.id ORDER BY count DESC''', p).fetchall())

    # Statistiques par fiche Annuaire stable : les lignes historiques dont
    # preparateur_fiche_id est vide sont rattachées via la correspondance.
    mapping_prep = annuaire_personnes.preparateurs_fiche_par_local(db)
    groupes_prep = {}
    lignes_prep = db.execute(f'''
        SELECT c.preparateur_id, c.preparateur_fiche_id,
               COALESCE(p.nom, c.nom_preparateur, '') AS nom,
               COUNT(*) as count
        FROM consommations c
        LEFT JOIN preparateurs p ON c.preparateur_id=p.id
        WHERE {w}
        GROUP BY c.preparateur_id, c.preparateur_fiche_id, nom''', p).fetchall()
    for row in lignes_prep:
        local_id = row['preparateur_id']
        fiche = str(row['preparateur_fiche_id'] or '').strip()
        if not fiche:
            try:
                fiche = mapping_prep.get(int(local_id), '')
            except (TypeError, ValueError):
                fiche = ''
        nom = str(row['nom'] or '').strip() or '—'
        cle = fiche or f'local:{local_id}:{nom}'
        if cle not in groupes_prep:
            groupes_prep[cle] = {
                'nom': nom,
                'preparateur_fiche_id': fiche,
                'count': 0,
            }
        groupes_prep[cle]['count'] += int(row['count'] or 0)
    by_prep = sorted(
        groupes_prep.values(),
        key=lambda item: (-item['count'], item['nom']),
    )

    total_3d = db.execute(f'''
        SELECT COALESCE(SUM(c.poids_grammes),0) as t FROM consommations c
        JOIN types_activite t ON c.type_activite_id=t.id
        WHERE t.unite_defaut='g' AND {w}''', p).fetchone()['t']

    total_decoupe = db.execute(f'''
        SELECT COALESCE(SUM(c.surface_m2),0) as t FROM consommations c
        JOIN types_activite t ON c.type_activite_id=t.id
        WHERE t.unite_defaut='m²' AND {w}''', p).fetchone()['t']

    total_papier = db.execute(f'''
        SELECT COALESCE(SUM(c.nb_feuilles),0) as t FROM consommations c
        JOIN types_activite t ON c.type_activite_id=t.id
        WHERE t.unite_defaut='feuilles' AND {w}''', p).fetchone()['t']

    papier_detail = db.execute(f'''
        SELECT
            COALESCE(SUM(CASE WHEN COALESCE(mat.nom, c.nom_materiau) LIKE '%Couleur%' THEN c.nb_feuilles ELSE 0 END),0) as couleur,
            COALESCE(SUM(CASE WHEN COALESCE(mat.nom, c.nom_materiau) LIKE '%N&B%' THEN c.nb_feuilles ELSE 0 END),0) as nb
        FROM consommations c
        JOIN types_activite t ON c.type_activite_id=t.id
        LEFT JOIN materiaux mat ON c.materiau_id=mat.id
        WHERE t.unite_defaut='feuilles' AND {w}''', p).fetchone()

    return {
        'total_interventions': total,
        'by_type': by_type, 'by_preparateur': by_prep,
        'total_3d_grammes': round(total_3d, 1),
        'total_decoupe_m2': round(total_decoupe, 3),
        'total_papier_feuilles': int(total_papier),
        'total_papier_couleur': int(papier_detail['couleur']),
        'total_papier_nb': int(papier_detail['nb']),
    }


@bp.route('/api/stats/summary')
def api_stats_summary():
    db = get_db()
    try:
        return jsonify(_stats_summary_payload(
            db,
            date_debut=request.args.get('date_debut', ''),
            date_fin=request.args.get('date_fin', ''),
            referent_id=request.args.get('referent_id', ''),
            classe_id=request.args.get('classe_id', ''),
            q=request.args.get('q', ''),
            preparateur_fiche_id=request.args.get('preparateur_fiche_id', ''),
            preparateur_id=request.args.get('preparateur_id', ''),
        ))
    finally:
        db.close()


@bp.route('/api/stats/school-year-summary')
def api_stats_school_year_summary():
    """Résumé des consommations de l'année scolaire configurée (écrans FabBoard)."""
    db = get_db()
    try:
        config, _years = list_school_years(db)
        payload = _stats_summary_payload(db, date_debut=config['debut'], date_fin=config['fin'])
        payload['periode'] = {'label': config['label'], 'debut': config['debut'], 'fin': config['fin']}
        payload['periode_label'] = f"Année scolaire {config['label']}"
        return jsonify(payload)
    finally:
        db.close()


@bp.route('/api/stats/school-years')
def api_stats_school_years():
    """Totaux de consommation par année scolaire (année en cours puis précédentes)."""
    db = get_db()
    try:
        config, years = list_school_years(db)
        data = []
        for year in years:
            totals = db.execute('''
                SELECT COUNT(*) AS interventions,
                       COALESCE(SUM(CASE WHEN t.unite_defaut='g' THEN c.poids_grammes END), 0) AS grammes,
                       COALESCE(SUM(CASE WHEN t.unite_defaut='m²' THEN c.surface_m2 END), 0) AS surface,
                       COALESCE(SUM(CASE WHEN t.unite_defaut='feuilles' THEN c.nb_feuilles END), 0) AS feuilles
                FROM consommations c
                LEFT JOIN types_activite t ON t.id = c.type_activite_id
                WHERE c.date_saisie >= ? AND c.date_saisie <= ?
            ''', (year['debut'], year['fin'] + ' 23:59:59')).fetchone()
            data.append({
                **year,
                'total_interventions': int(totals['interventions'] or 0),
                'total_3d_grammes': round(float(totals['grammes'] or 0), 1),
                'total_decoupe_m2': round(float(totals['surface'] or 0), 3),
                'total_papier_feuilles': int(totals['feuilles'] or 0),
            })
        return jsonify({'success': True, 'config': config, 'data': data})
    finally:
        db.close()


@bp.route('/api/stats/seuils', methods=['GET'])
def api_stats_seuils():
    """Liste les categories d'activite et leur seuil d'alerte configure."""
    from surface_checks import UNITES_QUANTITE, normaliser_unite

    db = get_db()
    try:
        seuils = get_seuils_alerte(db)
        historique = get_seuils_alerte_historique(db)
        categories = []
        for row in db.execute(
            "SELECT id, nom, icone, unite_defaut FROM types_activite "
            "WHERE actif=1 ORDER BY nom"
        ):
            unite = normaliser_unite(row['unite_defaut'])
            if unite not in UNITES_QUANTITE:
                continue
            categories.append({
                'type_id': row['id'],
                'nom': row['nom'],
                'icone': row['icone'] or '',
                'unite': unite,
                'seuil': seuils.get(row['id']),
                'depuis': (historique.get(row['id']) or [{}])[-1].get('depuis', ''),
                'desactive': bool(historique.get(row['id']))
                             and historique[row['id']][-1]['valeur'] <= 0,
                'historique': historique.get(row['id']) or [],
            })
        return jsonify({'success': True, 'categories': categories})
    finally:
        db.close()


@bp.route('/api/stats/seuils', methods=['PUT'])
@admin_required
def api_stats_seuils_put():
    """Enregistre les seuils d'alerte par categorie d'activite.

    Une valeur vide ou nulle desactive le seuil de la categorie.
    """
    data = request.get_json(silent=True) or {}
    seuils = data.get('seuils')
    if not isinstance(seuils, dict):
        return jsonify({
            'success': False,
            'error': 'Format attendu : {"seuils": {"<type_id>": valeur}}',
        }), 400
    db = get_db()
    try:
        set_seuils_alerte(db, seuils, depuis=data.get('depuis'))
    finally:
        db.close()
    return api_stats_seuils()


def _iter_depassements_periode(db, date_debut='', date_fin='', referent_id='',
                               classe_id='', q=''):
    """Saisies au-dessus du seuil de leur epoque, filtrees par periode.

    Utilise l'historique des seuils (et non le seuil courant) : une saisie
    faite pendant une periode desactivee n'est donc jamais signalee.

    Les lignes sont lues en flux : la timeline n'a besoin que des compteurs
    et des 200 premieres lignes, pas de materialiser toute la periode.
    """
    from surface_checks import (COLONNES_QUANTITE, SEUIL_SURFACE_UNITAIRE_M2,
                                depasse_seuil, normaliser_unite,
                                valeur_saisie)

    where = '1=1'
    params = []
    if date_debut:
        where += ' AND c.date_saisie >= ?'
        params.append(date_debut)
    if date_fin:
        where += ' AND c.date_saisie <= ?'
        params.append(date_fin + ' 23:59:59' if len(date_fin) == 10 else date_fin)
    if referent_id:
        clause_ref, valeurs_ref = _filtre_referent_sql(referent_id)
        where += clause_ref
        params.extend(valeurs_ref)
    if classe_id:
        where += ' AND c.classe_id = ?'
        params.append(int(classe_id))
    if q:
        where += ' AND c.projet_nom LIKE ?'
        params.append(f'%{q}%')

    historique = get_seuils_alerte_historique(db)
    # Ecarte en SQL les saisies qui ne peuvent pas depasser un seuil : les
    # types sans historique ne sont surveilles que pour la surface par defaut.
    # Le filtrage Python reste seul juge du seuil exact a la date.
    types_avec_seuil = [
        int(type_id) for type_id, entrees in historique.items()
        if any(entree.get('valeur', 0) > 0 for entree in entrees or [])
    ]
    candidats = ['c.type_activite_id = ?'] * len(types_avec_seuil)
    params_candidats = list(types_avec_seuil)
    candidats.append(
        "COALESCE(t.unite_defaut, '') IN ('m²', 'm2') AND c.surface_m2 > ?")
    params_candidats.append(SEUIL_SURFACE_UNITAIRE_M2)
    where += ' AND (' + ' OR '.join(candidats) + ')'
    params.extend(params_candidats)

    rows = db.execute(f'''
        SELECT c.id, c.date_saisie, c.type_activite_id,
               c.poids_grammes, c.surface_m2, c.nb_feuilles,
               COALESCE(t.nom, c.nom_type_activite, '') AS type_nom,
               COALESCE(t.unite_defaut, '') AS unite_defaut,
               COALESCE(c.projet_nom, '') AS projet_nom,
               COALESCE(c.nom_preparateur, '') AS nom_preparateur,
               COALESCE(NULLIF(c.nom_referent, ''), r.nom, '') AS referent,
               COALESCE(cl.nom, c.nom_classe, '') AS classe
        FROM consommations c
        LEFT JOIN types_activite t ON t.id = c.type_activite_id
        LEFT JOIN referents r ON r.id = c.referent_id
        LEFT JOIN classes cl ON cl.id = c.classe_id
        WHERE {where}
        ORDER BY c.date_saisie DESC''', params)

    for row in rows:
        unite = normaliser_unite(row['unite_defaut'])
        if unite not in COLONNES_QUANTITE:
            continue
        seuil = seuil_depuis_historique(
            historique.get(row['type_activite_id']), row['date_saisie'])
        if seuil is None and unite == 'm²':
            seuil = SEUIL_SURFACE_UNITAIRE_M2
        valeur = valeur_saisie(
            unite, row['poids_grammes'], row['surface_m2'], row['nb_feuilles'])
        if not depasse_seuil(valeur, seuil):
            continue
        yield {
            'id': row['id'],
            'date_saisie': row['date_saisie'],
            'type': row['type_nom'],
            'projet': row['projet_nom'],
            'preparateur': row['nom_preparateur'],
            'referent': row['referent'],
            'classe': row['classe'],
            'valeur': round(valeur, 2),
            'unite': unite,
            'seuil': round(float(seuil), 4),
            'ecart': round(valeur - float(seuil), 2),
            'ratio': round(valeur / float(seuil), 2) if seuil else None,
        }


def _depassements_periode(db, date_debut='', date_fin='', referent_id='',
                          classe_id='', q=''):
    """Version liste de ``_iter_depassements_periode`` pour les exports."""
    return list(_iter_depassements_periode(
        db, date_debut, date_fin, referent_id, classe_id, q))


@bp.route('/api/stats/depassements')
def api_stats_depassements():
    """Saisies recentes qui depassent le seuil de leur categorie.

    Alimente le widget FabBoard « Depassements de seuil » et les notifications
    FabSuite : toutes categories confondues (g, m2, feuilles), du plus fort
    depassement au plus faible.
    """
    from surface_checks import (COLONNES_QUANTITE, SEUIL_SURFACE_UNITAIRE_M2,
                                depasse_seuil, normaliser_unite,
                                valeur_saisie)

    try:
        jours = int(request.args.get('jours', 30))
    except (TypeError, ValueError):
        jours = 30
    jours = min(max(1, jours), 365)
    try:
        limite = int(request.args.get('limit', 20))
    except (TypeError, ValueError):
        limite = 20
    limite = min(max(1, limite), 100)

    debut = (datetime.now().date() - timedelta(days=jours - 1)).isoformat()
    db = get_db()
    try:
        date_debut = request.args.get('date_debut', '')
        date_fin = request.args.get('date_fin', '')
        if date_debut or date_fin:
            lignes = _depassements_periode(
                db, date_debut, date_fin,
                request.args.get('referent_id', ''),
                request.args.get('classe_id', ''),
                request.args.get('q', '').strip(),
            )
            return jsonify({
                'success': True,
                'count': len(lignes),
                'rows': lignes[:limite],
                'periode': {'debut': date_debut, 'fin': date_fin},
            })
        historique = get_seuils_alerte_historique(db)
        rows = db.execute(
            '''SELECT c.id, c.date_saisie, c.type_activite_id, c.poids_grammes,
                      c.surface_m2, c.nb_feuilles,
                      COALESCE(t.nom, c.nom_type_activite, '') AS type_nom,
                      COALESCE(t.unite_defaut, '') AS unite_defaut,
                      c.projet_nom, c.nom_preparateur
               FROM consommations c
               LEFT JOIN types_activite t ON t.id = c.type_activite_id
               WHERE c.date_saisie >= ?
               ORDER BY c.date_saisie DESC
               LIMIT 5000''',
            (debut,),
        ).fetchall()

        depassements = []
        for row in rows:
            unite = normaliser_unite(row['unite_defaut'])
            if unite not in COLONNES_QUANTITE:
                continue
            seuil = seuil_depuis_historique(
                historique.get(row['type_activite_id']), row['date_saisie'])
            if seuil is None and unite == 'm²':
                seuil = SEUIL_SURFACE_UNITAIRE_M2
            valeur = valeur_saisie(
                unite, row['poids_grammes'], row['surface_m2'], row['nb_feuilles'])
            if not depasse_seuil(valeur, seuil):
                continue
            depassements.append({
                'id': row['id'],
                'date_saisie': row['date_saisie'],
                'type': row['type_nom'],
                'projet': row['projet_nom'] or '',
                'preparateur': row['nom_preparateur'] or '',
                'valeur': round(valeur, 2),
                'unite': unite,
                'seuil': round(float(seuil), 4),
                'ratio': round(valeur / float(seuil), 2) if seuil else None,
            })

        depassements.sort(key=lambda d: (d['ratio'] or 0, d['date_saisie']), reverse=True)
        return jsonify({
            'success': True,
            'jours': jours,
            'depuis': debut,
            'count': len(depassements),
            'rows': depassements[:limite],
        })
    finally:
        db.close()


@bp.route('/api/stats/surfaces')
def api_stats_surfaces():
    """Plus grosses saisies d'une categorie sur une periode.

    Alimente le tableau "Plus grosses saisies" de l'ecran Statistiques :
    lignes triees par quantite (decroissante par defaut), dans l'unite de la
    categorie (g, m2 ou feuilles). Chaque ligne est signalee lorsqu'elle
    depasse le seuil configure pour sa categorie, ou que la surface ne peut
    pas correspondre a longueur x largeur.
    """
    from surface_checks import (
        COLONNES_QUANTITE,
        SEUIL_SURFACE_UNITAIRE_M2,
        UNITES_QUANTITE,
        depasse_seuil,
        diagnose_surface,
        normaliser_unite,
        valeur_saisie,
    )

    db = get_db()
    try:
        dd = request.args.get('date_debut', '')
        df = request.args.get('date_fin', '')
        referent_id = request.args.get('referent_id', '')
        classe_id = request.args.get('classe_id', '')
        q = request.args.get('q', '').strip()
        try:
            limit = int(request.args.get('limit', 50))
        except (TypeError, ValueError):
            limit = 50
        limit = min(max(1, limit), 500)
        ordre = 'ASC' if request.args.get('order', 'desc').lower() == 'asc' else 'DESC'

        w = '1=1'
        params = []
        if dd:
            w += ' AND c.date_saisie >= ?'
            params.append(dd)
        if df:
            w += ' AND c.date_saisie <= ?'
            params.append(df + ' 23:59:59' if len(df) == 10 else df)
        if referent_id:
            clause_ref, valeurs_ref = _filtre_referent_sql(referent_id)
            w += clause_ref
            params.extend(valeurs_ref)
        if classe_id:
            w += ' AND c.classe_id = ?'
            params.append(int(classe_id))
        if q:
            w += ' AND c.projet_nom LIKE ?'
            params.append(f'%{q}%')

        # Categorie choisie : restreint les lignes a ce type d'activite et
        # travaille dans son unite (g, m2 ou feuilles). Sans categorie, on
        # conserve le comportement historique : surfaces de decoupe.
        seuils = get_seuils_alerte(db)
        historique = get_seuils_alerte_historique(db)
        type_id = (request.args.get('type_id') or '').strip()
        type_info = None
        if type_id:
            try:
                type_id = int(type_id)
            except (TypeError, ValueError):
                return jsonify({'success': False, 'error': 'Catégorie invalide'}), 400
            type_row = db.execute(
                'SELECT id, nom, unite_defaut FROM types_activite '
                'WHERE id=? AND actif=1',
                (type_id,),
            ).fetchone()
            if not type_row:
                return jsonify({'success': False, 'error': 'Catégorie introuvable'}), 404
            unite = normaliser_unite(type_row['unite_defaut'])
            if unite not in UNITES_QUANTITE:
                return jsonify({
                    'success': False,
                    'error': 'Cette catégorie ne mesure pas de quantité',
                }), 400
            colonne = COLONNES_QUANTITE[unite]
            w += ' AND c.type_activite_id = ?'
            params.append(type_id)
            type_info = {'id': type_row['id'], 'nom': type_row['nom'], 'unite': unite}
            seuil_config = seuils.get(type_id)
            if seuil_config is None and not historique.get(type_id):
                seuil_config = SEUIL_SURFACE_UNITAIRE_M2 if unite == 'm²' else 0
            seuil = float(seuil_config or 0)
        else:
            unite = 'm²'
            colonne = COLONNES_QUANTITE['m²']
            seuil = SEUIL_SURFACE_UNITAIRE_M2

        # Controle de toutes les saisies de la periode (borne de securite),
        # pour compter les alertes independamment du nombre de lignes affichees.
        def _seuil_ligne(date_saisie):
            """Seuil en vigueur a la date de la saisie (dates ignorees avant 2.9)."""
            if not type_id:
                return seuil
            valeur = seuil_depuis_historique(
                historique.get(type_id), date_saisie)
            if valeur is None and unite == 'm²':
                return SEUIL_SURFACE_UNITAIRE_M2
            return valeur or 0

        scan = db.execute(f'''
            SELECT c.id, c.date_saisie, c.poids_grammes, c.surface_m2,
                   c.nb_feuilles, c.longueur_mm, c.largeur_mm
            FROM consommations c
            WHERE {w} AND COALESCE({colonne}, 0) > 0
            ORDER BY {colonne} DESC
            LIMIT 5000
        ''', params).fetchall()
        nb_suspectes = 0
        for row in scan:
            valeur = valeur_saisie(
                unite, row['poids_grammes'], row['surface_m2'], row['nb_feuilles'])
            alerte = ''
            if unite == 'm²':
                alerte = diagnose_surface(
                    row['surface_m2'], row['longueur_mm'], row['largeur_mm'])['alerte']
            if alerte or depasse_seuil(valeur, _seuil_ligne(row['date_saisie'])):
                nb_suspectes += 1

        rows = db.execute(f'''
            SELECT c.id, c.date_saisie, c.poids_grammes, c.surface_m2, c.nb_feuilles,
                   c.longueur_mm, c.largeur_mm, c.projet_nom,
                   COALESCE(t.nom, c.nom_type_activite, '') AS type_nom,
                   COALESCE(m.nom, c.nom_machine, '') AS machine_nom,
                   COALESCE(mat.nom, c.nom_materiau, '') AS materiau_nom,
                   COALESCE(pr.nom, c.nom_preparateur, '') AS preparateur_nom
            FROM consommations c
            LEFT JOIN types_activite t ON t.id = c.type_activite_id
            LEFT JOIN machines m ON m.id = c.machine_id
            LEFT JOIN materiaux mat ON mat.id = c.materiau_id
            LEFT JOIN preparateurs pr ON pr.id = c.preparateur_id
            WHERE {w} AND COALESCE({colonne}, 0) > 0
            ORDER BY {colonne} {ordre}, c.date_saisie {ordre}
            LIMIT ?
        ''', [*params, limit]).fetchall()

        elements = []
        for row in rows:
            valeur = valeur_saisie(
                unite, row['poids_grammes'], row['surface_m2'], row['nb_feuilles'])
            seuil_ligne = _seuil_ligne(row['date_saisie'])
            if unite == 'm²':
                diag = diagnose_surface(
                    row['surface_m2'], row['longueur_mm'], row['largeur_mm'])
            else:
                diag = {
                    'surface_dimensions_m2': None,
                    'facteur': None,
                    'alerte': '',
                    'sans_dimensions': False,
                }
            elements.append({
                'id': row['id'],
                'date_saisie': row['date_saisie'],
                'type': row['type_nom'],
                'machine': row['machine_nom'],
                'materiau': row['materiau_nom'],
                'preparateur': row['preparateur_nom'],
                'projet': row['projet_nom'] or '',
                'longueur_mm': row['longueur_mm'],
                'largeur_mm': row['largeur_mm'],
                'surface_m2': round(float(row['surface_m2'] or 0), 4),
                'poids_grammes': round(float(row['poids_grammes'] or 0), 1),
                'nb_feuilles': int(row['nb_feuilles'] or 0),
                'unite': unite,
                'valeur': round(valeur, 4),
                'seuil': round(seuil_ligne, 4) if seuil_ligne else None,
                'depasse': depasse_seuil(valeur, seuil_ligne),
                'surface_dimensions_m2': diag['surface_dimensions_m2'],
                'facteur': diag['facteur'],
                'alerte': diag['alerte'],
                'sans_dimensions': diag['sans_dimensions'],
            })

        return jsonify({
            'success': True,
            'type': type_info,
            'unite': unite,
            'seuil': round(seuil, 4) if seuil else None,
            'count': len(scan),
            'suspectes': nb_suspectes,
            'seuil_m2': SEUIL_SURFACE_UNITAIRE_M2,
            'scan_limite': len(scan) >= 5000,
            'rows': elements,
        })
    finally:
        db.close()


@bp.route('/api/stats/activity')
def api_stats_activity():
    """Statistiques d'activité journalière : répartition par heure, par jour de semaine, filtrable."""
    db = get_db()
    try:
        dd = request.args.get('date_debut', '')
        df = request.args.get('date_fin', '')
        prep_fiche = request.args.get('preparateur_fiche_id', '').strip()
        prep_id = request.args.get('preparateur_id', '')
        machine_id = request.args.get('machine_id', '')
        w = '1=1'; p = []
        if dd: w += ' AND c.date_saisie >= ?'; p.append(dd)
        if df: w += ' AND c.date_saisie <= ?'; p.append(df + ' 23:59:59' if df and len(df) == 10 else df)
        clause_prep, valeurs_prep = _filtre_preparateur_sql(prep_fiche, prep_id, db)
        if clause_prep:
            w += clause_prep
            p.extend(valeurs_prep)
        if machine_id: w += ' AND c.machine_id = ?'; p.append(int(machine_id))

        by_hour = rows_to_list(db.execute(f'''
            SELECT CAST(strftime('%H', c.date_saisie) AS INTEGER) as hour, COUNT(*) as count
            FROM consommations c WHERE {w}
            GROUP BY hour ORDER BY hour
        ''', p).fetchall())

        by_dow = rows_to_list(db.execute(f'''
            SELECT CAST(strftime('%w', c.date_saisie) AS INTEGER) as dow, COUNT(*) as count
            FROM consommations c WHERE {w}
            GROUP BY dow ORDER BY dow
        ''', p).fetchall())

        mapping_prep = annuaire_personnes.preparateurs_fiche_par_local(db)
        lignes_hp = db.execute(f'''
            SELECT CAST(strftime('%H', c.date_saisie) AS INTEGER) as hour,
                   c.preparateur_id, c.preparateur_fiche_id,
                   COALESCE(pr.nom, c.nom_preparateur, '') AS preparateur,
                   COUNT(*) as count
            FROM consommations c
            LEFT JOIN preparateurs pr ON c.preparateur_id=pr.id
            WHERE {w}
            GROUP BY hour, c.preparateur_id, c.preparateur_fiche_id, preparateur
            ORDER BY hour
        ''', p).fetchall()
        groupes_hp = {}
        for row in lignes_hp:
            local_id = row['preparateur_id']
            fiche = str(row['preparateur_fiche_id'] or '').strip()
            if not fiche:
                try:
                    fiche = mapping_prep.get(int(local_id), '')
                except (TypeError, ValueError):
                    fiche = ''
            nom = str(row['preparateur'] or '').strip() or '—'
            cle = (int(row['hour'] or 0), fiche or f'local:{local_id}:{nom}')
            if cle not in groupes_hp:
                groupes_hp[cle] = {
                    'hour': int(row['hour'] or 0),
                    'preparateur': nom,
                    'preparateur_fiche_id': fiche,
                    'count': 0,
                }
            groupes_hp[cle]['count'] += int(row['count'] or 0)
        by_hour_prep = sorted(
            groupes_hp.values(),
            key=lambda item: (item['hour'], item['preparateur']),
        )

        return jsonify({
            'by_hour': by_hour,
            'by_day_of_week': by_dow,
            'by_hour_prep': by_hour_prep,
        })
    finally:
        db.close()


def _cle_periode(date_saisie, group_by):
    """Cle de regroupement d'une date, identique au SQL de la timeline."""
    jour = str(date_saisie or '')[:10]
    if group_by == 'day':
        return jour
    if group_by == 'month':
        return jour[:7]
    try:
        d = datetime.strptime(jour, '%Y-%m-%d')
    except (TypeError, ValueError):
        return jour[:7]
    return (d - timedelta(days=d.weekday())).strftime('%Y-%m-%d')


@bp.route('/api/stats/timeline')
def api_stats_timeline():
    db = get_db()
    try:
        dd = request.args.get('date_debut','')
        df = request.args.get('date_fin','')
        gb = request.args.get('group_by','month')
        referent_id = request.args.get('referent_id','')
        classe_id   = request.args.get('classe_id','')
        q           = request.args.get('q','').strip()
        w = '1=1'; p = []
        if dd: w+=' AND c.date_saisie >= ?'; p.append(dd)
        if df: w+=' AND c.date_saisie <= ?'; p.append(df + ' 23:59:59' if df and len(df) == 10 else df)
        if referent_id:
            clause_ref, valeurs_ref = _filtre_referent_sql(referent_id)
            w += clause_ref
            p.extend(valeurs_ref)
        if classe_id: w += ' AND c.classe_id = ?'; p.append(int(classe_id))
        if q: w += ' AND c.projet_nom LIKE ?'; p.append(f'%{q}%')

        # Une semaine est identifiee par son lundi : le libelle reste juste
        # autour du 1er janvier et le front peut afficher "semaine du JJ/MM".
        dex = {
            'day': "strftime('%Y-%m-%d',c.date_saisie)",
            'week': ("strftime('%Y-%m-%d',c.date_saisie,"
                     "'weekday 0','-6 days')"),
            'month': "strftime('%Y-%m',c.date_saisie)",
        }.get(gb, "strftime('%Y-%m',c.date_saisie)")

        timeline = rows_to_list(db.execute(f'''
            SELECT {dex} as period,t.nom as type_nom,t.couleur,COUNT(*) as count
            FROM consommations c JOIN types_activite t ON c.type_activite_id=t.id
            WHERE {w} GROUP BY period,t.id ORDER BY period''', p).fetchall())

        timeline_3d = rows_to_list(db.execute(f'''
            SELECT {dex} as period, mat.nom as materiau,
                   COALESCE(SUM(c.poids_grammes),0) as total_g
            FROM consommations c JOIN types_activite t ON c.type_activite_id=t.id
            LEFT JOIN materiaux mat ON c.materiau_id=mat.id
            WHERE t.unite_defaut='g' AND {w}
            GROUP BY period,mat.nom ORDER BY period''', p).fetchall())

        timeline_decoupe = rows_to_list(db.execute(f'''
            SELECT {dex} as period, mat.nom as materiau,
                   COALESCE(SUM(c.surface_m2),0) as total_m2
            FROM consommations c JOIN types_activite t ON c.type_activite_id=t.id
            LEFT JOIN materiaux mat ON c.materiau_id=mat.id
            WHERE t.unite_defaut='m²' AND {w}
            GROUP BY period,mat.nom ORDER BY period''', p).fetchall())

        timeline_papier = rows_to_list(db.execute(f'''
            SELECT {dex} as period,
                   CASE
                       WHEN COALESCE(mat.nom, c.nom_materiau) LIKE '%Couleur%' THEN 'Couleur'
                       WHEN COALESCE(mat.nom, c.nom_materiau) LIKE '%N&B%' THEN 'N&B'
                       ELSE 'Autre'
                   END as type_impression,
                   COALESCE(SUM(c.nb_feuilles),0) as total_feuilles
            FROM consommations c
            JOIN types_activite t ON c.type_activite_id=t.id
            LEFT JOIN materiaux mat ON c.materiau_id=mat.id
            WHERE t.unite_defaut='feuilles' AND {w}
            GROUP BY period, type_impression ORDER BY period''', p).fetchall())

        top_machines = rows_to_list(db.execute(f'''
            SELECT m.nom,t.nom as type_nom,t.couleur,COUNT(*) as count
            FROM consommations c JOIN machines m ON c.machine_id=m.id
            JOIN types_activite t ON c.type_activite_id=t.id
            WHERE {w} GROUP BY m.id ORDER BY count DESC LIMIT 10''', p).fetchall())

        top_classes = rows_to_list(db.execute(f'''
            SELECT cl.nom,COUNT(*) as count FROM consommations c
            JOIN classes cl ON c.classe_id=cl.id
            WHERE {w} GROUP BY cl.id ORDER BY count DESC LIMIT 10''', p).fetchall())

        comptes = {}
        depassements_rows = []
        for ligne in _iter_depassements_periode(
                db, dd, df, referent_id, classe_id, q):
            cle = _cle_periode(ligne['date_saisie'], gb)
            if cle not in comptes:
                comptes[cle] = {'period': cle, 'count': 0, 'types': set()}
            comptes[cle]['count'] += 1
            comptes[cle]['types'].add(ligne['type'])
            if len(depassements_rows) < 200:
                depassements_rows.append(ligne)
        depassements_par_periode = [
            {'period': v['period'], 'count': v['count'],
             'types': sorted(v['types'])}
            for v in sorted(comptes.values(), key=lambda v: v['period'])
        ]

        seuils_periode = []
        for categorie in get_historique_seuils_affiche(db):
            for entree in categorie['entrees']:
                if entree['desactive']:
                    continue
                if dd and entree['date_fin'] and entree['date_fin'] < dd:
                    continue
                if df and entree['date_debut'] and entree['date_debut'] > df:
                    continue
                seuils_periode.append({
                    'type': categorie['nom'],
                    'unite': categorie['unite'],
                    'valeur': entree['valeur'],
                    'debut': entree['date_debut'],
                    'fin': entree['date_fin'],
                })

        return jsonify({
            'timeline': timeline, 'timeline_3d': timeline_3d,
            'timeline_decoupe': timeline_decoupe,
            'timeline_papier': timeline_papier,
            'top_machines': top_machines, 'top_classes': top_classes,
            'depassements': depassements_par_periode,
            'depassements_rows': depassements_rows,
            'seuils_periode': seuils_periode,
        })
    finally:
        db.close()


# ── Export CSV ──

@bp.route('/api/export/csv')
def api_export_csv():
    db = get_db()
    try:
        dd = request.args.get('date_debut','')
        df = request.args.get('date_fin','')
        ta = request.args.get('type_activite_id','')
        w = '1=1'; p = []
        if dd: w+=' AND c.date_saisie >= ?'; p.append(dd)
        if df: w+=' AND c.date_saisie <= ?'; p.append(df + ' 23:59:59' if df and len(df) == 10 else df)
        if ta: w+=' AND c.type_activite_id = ?'; p.append(int(ta))

        rows = db.execute(f'''
            SELECT c.date_saisie,
                   COALESCE(p.nom, c.nom_preparateur) as preparateur,
                   COALESCE(t.nom, c.nom_type_activite) as type_activite,
                   COALESCE(m.nom, c.nom_machine) as machine,
                   COALESCE(cl.nom, c.nom_classe) as classe,
                   COALESCE(NULLIF(c.nom_referent, ''), r.nom) as referent,
                   r.categorie as ref_categorie,
                   COALESCE(mat.nom, c.nom_materiau) as materiau,
                   c.poids_grammes,c.surface_m2,c.longueur_mm,c.largeur_mm,
                   c.epaisseur,c.nb_feuilles,c.format_papier,c.impression_couleur,
                     c.nb_feuilles_plastique,c.type_feuille,c.projet_nom,c.projet_personnel,c.commentaire
            FROM consommations c
            LEFT JOIN preparateurs p ON c.preparateur_id=p.id
            LEFT JOIN types_activite t ON c.type_activite_id=t.id
            LEFT JOIN machines m ON c.machine_id=m.id
            LEFT JOIN classes cl ON c.classe_id=cl.id
            LEFT JOIN referents r ON c.referent_id=r.id
            LEFT JOIN materiaux mat ON c.materiau_id=mat.id
            WHERE {w} ORDER BY c.date_saisie DESC
        ''', p).fetchall()

        out = io.StringIO()
        out.write('\ufeff')
        wr = csv.writer(out, delimiter=';')
        wr.writerow(['Date','Préparateur','Type activité','Machine','Classe',
                      'Référent','Catégorie réf.','Matériau',
                      'Poids (g)','Surface (m²)','Longueur (mm)','Largeur (mm)',
                      'Épaisseur','Nb feuilles','Format papier','Impression couleur','Projet personnel',
                      'Nb feuilles plastique','Type feuille','Projet','Commentaire'])
        for row in rows:
            wr.writerow([row[k] or '' for k in row.keys()])

        out.seek(0)
        return Response(out.getvalue(), mimetype='text/csv',
                        headers={'Content-Disposition':f'attachment; filename=fabtrack_export_{datetime.now().strftime("%Y%m%d")}.csv'})
    finally:
        db.close()


@bp.route('/api/export/stats.csv')
def api_export_stats_csv():
    """Export CSV du résumé statistique (même contenu que l'écran d'export)."""
    db = get_db()
    try:
        data = _stats_summary_payload(db)
        out = io.StringIO()
        out.write('\ufeff')
        wr = csv.writer(out, delimiter=';')
        wr.writerow(['Statistique', 'Valeur'])
        wr.writerow(['Total interventions', data['total_interventions']])
        wr.writerow(['Filament 3D (g)', data['total_3d_grammes']])
        wr.writerow(['Surface découpe (m²)', data['total_decoupe_m2']])
        wr.writerow(['Feuilles papier', data['total_papier_feuilles']])
        wr.writerow([])
        wr.writerow(['Type activité', 'Nombre'])
        for item in data['by_type']:
            wr.writerow([item['nom'], item['count']])
        wr.writerow([])
        wr.writerow(['Préparateur', 'Nombre'])
        for item in data['by_preparateur']:
            wr.writerow([item['nom'], item['count']])
        nom = f"fabtrack_stats_{datetime.now().strftime('%Y%m%d')}.csv"
        return Response(out.getvalue(), mimetype='text/csv',
                        headers={'Content-Disposition': f'attachment; filename={nom}'})
    finally:
        db.close()


# ── Gabarits CSV ──

CSV_TEMPLATES = {
    'machines':   ('nom;type_activite;quantite;marque;zone_travail;puissance;description;principes_conception\n'
                   'Exemple Machine;Impression 3D;1;Marque;300x300 mm;100W;Description;ajout\n'),
    'materiaux':  ('nom;unite;machines\n'
                   'Exemple Matériau;g;Creality CR10-S,Raise 3D Pro\n'),
}

# Les personnes (classes, référents, préparateurs) viennent uniquement de
# l'Annuaire FabHome. Ces entités restent reconnues pour renvoyer un refus
# explicite aux anciens appels, sans jamais créer de fiche locale.
PERSON_CSV_ENTITIES = ('classes', 'referents', 'preparateurs')


def _refus_import_personnes():
    return jsonify({
        'success': False,
        'error': (
            "L'import CSV de personnes n'est plus disponible : l'Annuaire "
            "FabHome est la seule source des personnes. Ajoutez ou modifiez "
            "la fiche dans l'Annuaire."
        ),
        'annuaire_url': annuaire_personnes.url_ajout_fiche(),
    }), 404


@bp.route('/api/template/<entity>')
def api_download_template(entity):
    if entity in PERSON_CSV_ENTITIES:
        return _refus_import_personnes()
    tpl = CSV_TEMPLATES.get(entity)
    if not tpl:
        return jsonify({'error':'Gabarit inconnu'}), 404
    return Response('\ufeff'+tpl, mimetype='text/csv',
                    headers={'Content-Disposition':f'attachment; filename=gabarit_{entity}.csv'})


# ── Import CSV ──

@bp.route('/api/import/<entity>', methods=['POST'])
@admin_required
def api_import_csv(entity):
    """Import en masse depuis un fichier CSV (machines et matériaux seulement)."""
    if entity in PERSON_CSV_ENTITIES:
        return _refus_import_personnes()
    if entity not in CSV_TEMPLATES:
        return jsonify({'success':False,'error':'Entité inconnue'}), 404
    if 'file' not in request.files:
        return jsonify({'success':False,'error':'Aucun fichier'}), 400
    f = request.files['file']
    try:
        content = f.read().decode('utf-8-sig')
    except UnicodeDecodeError:
        return jsonify({
            'success': False,
            'error': 'Fichier CSV illisible : enregistrez-le en UTF-8 puis réessayez.',
        }), 400
    reader = csv.DictReader(io.StringIO(content), delimiter=';')
    db = get_db()
    imported = 0
    errors = []

    try:
        type_map = {r[1]:r[0] for r in db.execute('SELECT id,nom FROM types_activite').fetchall()}

        for i, row in enumerate(reader, start=2):
            try:
                if entity == 'machines':
                    tid = type_map.get(row.get('type_activite','').strip())
                    if not tid:
                        errors.append(f"Ligne {i}: type activité inconnu '{row.get('type_activite','')}'")
                        continue
                    db.execute('INSERT INTO machines (nom,type_activite_id,quantite,marque,zone_travail,puissance,description,principes_conception) VALUES (?,?,?,?,?,?,?,?)',
                               (row['nom'].strip(), tid, int(row.get('quantite',1) or 1),
                                row.get('marque','').strip(), row.get('zone_travail','').strip(),
                                row.get('puissance','').strip(), row.get('description','').strip(),
                                row.get('principes_conception','').strip()))

                elif entity == 'materiaux':
                    db.execute('INSERT OR IGNORE INTO materiaux (nom,unite) VALUES (?,?)',
                               (row['nom'].strip(), row.get('unite','').strip()))

                imported += 1
            except Exception as e:
                errors.append(f"Ligne {i}: {e}")

        db.commit()
        return jsonify({'success':True,'imported':imported,'errors':errors})
    except Exception:
        db.rollback()
        logging.exception('Enregistrement de consommation impossible')
        return jsonify({'success':False,'error':'Enregistrement impossible (données invalides)'}), 400
    finally:
        db.close()


@bp.route('/api/export/depassements.csv')
def api_export_depassements_csv():
    """Export CSV des saisies au-dessus du seuil de leur epoque."""
    db = get_db()
    try:
        lignes = _depassements_periode(
            db,
            request.args.get('date_debut', ''),
            request.args.get('date_fin', ''),
            request.args.get('referent_id', ''),
            request.args.get('classe_id', ''),
            request.args.get('q', '').strip(),
        )
        out = io.StringIO()
        out.write('\ufeff')
        wr = csv.writer(out, delimiter=';')
        wr.writerow(['Date', 'Type', 'Projet', 'Référent', 'Classe',
                     'Préparateur', 'Quantité', 'Unité', 'Seuil', 'Écart',
                     'Ratio'])
        for ligne in lignes:
            wr.writerow([
                ligne['date_saisie'], ligne['type'], ligne['projet'],
                ligne['referent'], ligne['classe'], ligne['preparateur'],
                ligne['valeur'], ligne['unite'], ligne['seuil'],
                ligne['ecart'], ligne['ratio'] if ligne['ratio'] is not None else '',
            ])
        out.seek(0)
        nom = f"fabtrack_depassements_{datetime.now().strftime('%Y%m%d')}.csv"
        return Response(out.getvalue(), mimetype='text/csv',
                        headers={'Content-Disposition': f'attachment; filename={nom}'})
    finally:
        db.close()
