"""FabHome — Règles de tri de l'Annuaire (à la Thunderbird/Gmail).

Les règles sont stockées dans ``annuaire_regles_tri`` (ordre d'application,
état actif/inactif, conditions en ET, une seule action). L'aperçu ne fait que
des lectures ; seule :func:`appliquer_regles` écrit dans
``annuaire_tri_classements``. Aucune règle ne peut relier automatiquement un
compte : les actions sont des classements, pas des liens.

Vocabulaire fermé : les conditions et actions sont définies ci-dessous et
validées côté serveur. Les valeurs de nom/prénom sont comparées selon R1
(accents, casse et caractères spéciaux ignorés) ; les motifs techniques
(``*``, ``_``, ``#``, ``_10``, ``S0``) sont comparés au texte débarrassé des
accents et de la casse, en gardant les caractères techniques.
"""

from __future__ import annotations

import calendar
import json
import os
import re
import unicodedata
import urllib.request
from datetime import date, datetime
from typing import Any

import models

# ── Vocabulaire fermé ─────────────────────────────────────────

ACTIONS = {
    'classer_a_part': {
        'libelle': 'Classer comme compte de test ou de service',
        'court': 'Classé à part',
        'famille': 'a_part',
        'icone': '🧪',
    },
    'copie_secondaire': {
        'libelle': 'Classer comme copie secondaire (compte technique)',
        'court': 'Copie secondaire',
        'famille': 'a_part',
        'icone': '👥',
    },
    'ignorer': {
        'libelle': 'Ignorer le compte (ne pas le compter, ne pas le proposer)',
        'court': 'Ignoré',
        'famille': 'ignore',
        'icone': '⏭️',
    },
    'proposer_a_confirmer': {
        'libelle': 'Proposer à confirmer au lieu de relier',
        'court': 'Proposé à confirmer',
        'famille': 'a_confirmer',
        'icone': '🟡',
    },
    'interdire_lien_auto': {
        'libelle': 'Interdire le lien automatique',
        'court': 'Lien automatique interdit',
        'famille': 'lien_interdit',
        'icone': '🚫',
    },
    'a_rattacher': {
        'libelle': 'Marquer « à rattacher »',
        'court': 'À rattacher',
        'famille': 'a_rattacher',
        'icone': '🏷️',
    },
}
ACTION_ORDER = tuple(ACTIONS)

# Champs de condition et opérateurs autorisés (vocabulaire fermé).
CONDITIONS = {
    'nom': {
        'libelle': 'Nom',
        'portee': 'Nom',
        'operateurs': ('contient', 'commence_par', 'est_exactement'),
        'valeur': True,
    },
    'prenom': {
        'libelle': 'Prénom',
        'portee': 'Prénom',
        'operateurs': ('contient', 'commence_par'),
        'valeur': True,
    },
    'nom_et_prenom': {
        'libelle': 'Nom ou prénom',
        'portee': 'Nom et prénom',
        'operateurs': ('contient', 'commence_par', 'est_exactement'),
        'valeur': True,
    },
    'compte_actif': {
        'libelle': 'Le compte est actif',
        'portee': 'Compte',
        'operateurs': ('est',),
        'valeurs': ('oui', 'non'),
    },
    'ancien_compte': {
        'libelle': 'Ancien compte (inactif, sans prêt en cours, activité ancienne)',
        'portee': 'Compte',
        'operateurs': ('est',),
    },
    'fiche_archivee': {
        'libelle': 'La fiche est archivée',
        'portee': 'Fiche',
        'operateurs': ('est',),
        'valeurs': ('oui', 'non'),
    },
    'type': {
        'libelle': 'Le type',
        'portee': 'Fiche / compte',
        'operateurs': ('est',),
        'valeurs': ('eleve', 'enseignant', 'personnel'),
    },
    'classe': {
        'libelle': 'La classe',
        'portee': 'Fiche / compte',
        'operateurs': ('contient',),
        'valeur': True,
    },
    'nom_sans_lettre': {
        'libelle': 'Le nom ne contient aucune lettre',
        'portee': 'Nom',
        'operateurs': ('est',),
    },
    'prenom_vide': {
        'libelle': 'Le prénom est vide',
        'portee': 'Prénom',
        'operateurs': ('est',),
    },
    'situation': {
        'libelle': 'Situation de correspondance',
        'portee': 'Correspondance',
        'operateurs': ('est',),
        'valeurs': ('candidat_unique', 'plusieurs_candidats', 'aucun_candidat'),
    },
}
CONDITION_ORDER = tuple(CONDITIONS)

OPERATEURS_LIBELLES = {
    'contient': 'contient',
    'commence_par': 'commence par',
    'est_exactement': 'est exactement',
    'est': 'est',
}
TYPE_LIBELLES = {
    'eleve': 'Élève',
    'enseignant': 'Enseignant',
    'personnel': 'Personnel',
}
SITUATION_LIBELLES = {
    'candidat_unique': 'un seul candidat (à confirmer)',
    'plusieurs_candidats': 'plusieurs candidats (ambigu)',
    'aucun_candidat': 'aucun candidat',
}

_FIELDS_TEXTE = ('nom', 'prenom', 'nom_et_prenom')

# ── Seuil du critère « ancien compte » (stocké en base avec les règles) ──

SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT = 10
SEUIL_ANCIEN_COMPTE_MOIS_MIN = 1
SEUIL_ANCIEN_COMPTE_MOIS_MAX = 60
_META_SEUIL_ANCIEN_COMPTE = 'regles_tri_seuil_ancien_compte_mois'
_NOM_REGLE_INACTIF_ANCIENNE = (
    'Compte inactif — ignorer (déjà inactif dans PretGo)')
_NOM_REGLE_ANCIEN_COMPTE = (
    'Ancien compte — ignorer (inactif, sans prêt en cours)')
_CONDITION_INACTIF_ANCIENNE = [
    {'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'non'},
]
_CONDITION_ANCIEN_COMPTE = [
    {'champ': 'ancien_compte', 'operateur': 'est', 'valeur': ''},
]


# ── Règles initiales proposées à Steven (toutes désactivées) ──

REGLES_INITIALES = (
    {
        'nom': 'Compte de test ou de service — EXAMEN',
        'conditions': [{'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'EXAMEN'}],
        'action': 'classer_a_part',
    },
    {
        'nom': 'Compte de test ou de service — ESSAI',
        'conditions': [{'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'ESSAI'}],
        'action': 'classer_a_part',
    },
    {
        'nom': 'Compte de test ou de service — REZ',
        'conditions': [{'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'REZ'}],
        'action': 'classer_a_part',
    },
    {
        'nom': 'Compte de test ou de service — UFA',
        'conditions': [{'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'UFA'}],
        'action': 'classer_a_part',
    },
    {
        'nom': 'Copie secondaire — préfixe *',
        'conditions': [{'champ': 'nom_et_prenom', 'operateur': 'commence_par', 'valeur': '*'}],
        'action': 'copie_secondaire',
    },
    {
        'nom': 'Copie secondaire — préfixe _',
        'conditions': [{'champ': 'nom_et_prenom', 'operateur': 'commence_par', 'valeur': '_'}],
        'action': 'copie_secondaire',
    },
    {
        'nom': 'Copie secondaire — préfixe #',
        'conditions': [{'champ': 'nom_et_prenom', 'operateur': 'commence_par', 'valeur': '#'}],
        'action': 'copie_secondaire',
    },
    {
        'nom': 'Copie secondaire — suffixe _10',
        'conditions': [{'champ': 'nom_et_prenom', 'operateur': 'contient', 'valeur': '_10'}],
        'action': 'copie_secondaire',
    },
    {
        'nom': 'Copie secondaire — S00x sans prénom',
        'conditions': [
            {'champ': 'nom', 'operateur': 'commence_par', 'valeur': 'S0'},
            {'champ': 'prenom_vide', 'operateur': 'est', 'valeur': ''},
        ],
        'action': 'copie_secondaire',
    },
    {
        'nom': 'Nom sans aucune lettre',
        'conditions': [{'champ': 'nom_sans_lettre', 'operateur': 'est'}],
        'action': 'copie_secondaire',
    },
    {
        'nom': _NOM_REGLE_ANCIEN_COMPTE,
        'conditions': [
            {'champ': 'ancien_compte', 'operateur': 'est', 'valeur': ''},
        ],
        'action': 'ignorer',
    },
    {
        'nom': 'Compte actif — un seul candidat à confirmer',
        'conditions': [
            {'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'oui'},
            {'champ': 'situation', 'operateur': 'est', 'valeur': 'candidat_unique'},
        ],
        'action': 'proposer_a_confirmer',
    },
    {
        'nom': 'Compte actif — plusieurs candidats (ambigu)',
        'conditions': [
            {'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'oui'},
            {'champ': 'situation', 'operateur': 'est', 'valeur': 'plusieurs_candidats'},
        ],
        'action': 'interdire_lien_auto',
    },
    {
        'nom': 'Compte actif — aucun candidat (à rattacher)',
        'conditions': [
            {'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'oui'},
            {'champ': 'situation', 'operateur': 'est', 'valeur': 'aucun_candidat'},
        ],
        'action': 'a_rattacher',
    },
)


# ── Normalisation R1 ──────────────────────────────────────────

def _sans_accents(valeur: Any) -> str:
    texte = unicodedata.normalize('NFKD', str(valeur or ''))
    return ''.join(c for c in texte if not unicodedata.combining(c))


def normaliser_lettres(valeur: Any) -> str:
    """R1 : seules les lettres comptent, sans accents ni casse."""
    mots = re.findall(r'[a-z]+', _sans_accents(valeur).casefold())
    return ' '.join(mots)


def normaliser_brut(valeur: Any) -> str:
    """Texte sans accents ni casse, caractères techniques conservés."""
    texte = _sans_accents(valeur).casefold().strip()
    return re.sub(r'\s+', ' ', texte)


def _motif_technique(valeur: Any) -> bool:
    """Vrai pour les motifs techniques reconnus (*, _, #, _10, S0…).

    Les tirets, apostrophes, espaces et chiffres d'une valeur alphabétique
    (``Jean-Luc``, ``O'Brien``, ``MARTIN 2``) restent soumis à R1 : seules
    les lettres comptent. Les motifs techniques gardent leurs caractères.
    """
    texte = normaliser_brut(valeur)
    if not texte:
        return False
    if any(c in texte for c in '*_#'):
        return True
    return bool(re.fullmatch(r'[a-z]+\d+[a-z0-9]*', texte))


def _texte_correspond(texte: str, operateur: str, valeur: str) -> bool:
    brut_texte = normaliser_brut(texte)
    brut_valeur = normaliser_brut(valeur)
    if _motif_technique(valeur):
        if operateur == 'commence_par':
            return brut_texte.startswith(brut_valeur)
        if operateur == 'contient':
            return brut_valeur in brut_texte
        # est_exactement : comparaison brute sans accents/casse
        return brut_texte == brut_valeur
    lettres_texte = normaliser_lettres(texte)
    lettres_valeur = normaliser_lettres(valeur)
    if not lettres_valeur:
        return False
    compact_texte = lettres_texte.replace(' ', '')
    compact_valeur = lettres_valeur.replace(' ', '')
    if operateur == 'commence_par':
        return compact_texte.startswith(compact_valeur)
    if operateur == 'est_exactement':
        return (
            compact_texte == compact_valeur
            or sorted(lettres_texte.split()) == sorted(lettres_valeur.split())
        )
    return compact_valeur in compact_texte


def _condition_valide(condition: Any) -> tuple[dict | None, str]:
    if not isinstance(condition, dict):
        return None, 'Condition illisible.'
    champ = str(condition.get('champ') or '').strip()
    if champ not in CONDITIONS:
        return None, f'Condition inconnue : « {champ} ».'
    definition = CONDITIONS[champ]
    operateur = str(condition.get('operateur') or '').strip()
    if operateur not in definition['operateurs']:
        return None, (
            f'Opérateur inconnu pour « {definition["libelle"]} » : '
            f'« {operateur} ».')
    valeur = str(condition.get('valeur') or '').strip()
    if 'valeurs' in definition:
        if valeur not in definition['valeurs']:
            return None, (
                f'Valeur invalide pour « {definition["libelle"]} » : '
                f'« {valeur} ».')
    elif definition.get('valeur'):
        if not valeur:
            return None, f'Valeur obligatoire pour « {definition["libelle"]} ».'
        if len(valeur) > 120:
            return None, 'Valeur de condition trop longue (120 caractères max).'
    else:
        valeur = ''
    return {'champ': champ, 'operateur': operateur, 'valeur': valeur}, ''


def valider_conditions(brutes: Any) -> tuple[list[dict], str]:
    if not isinstance(brutes, list) or not brutes:
        return [], 'Ajoutez au moins une condition.'
    if len(brutes) > 12:
        return [], 'Trop de conditions (12 maximum par règle).'
    propres = []
    for brute in brutes:
        condition, erreur = _condition_valide(brute)
        if erreur:
            return [], erreur
        propres.append(condition)
    return propres, ''


def libelle_condition(condition: dict, seuil_mois: int | None = None) -> str:
    champ = condition['champ']
    operateur = condition['operateur']
    valeur = condition.get('valeur') or ''
    if champ == 'nom_sans_lettre':
        return 'Le nom ne contient aucune lettre'
    if champ == 'prenom_vide':
        return 'Le prénom est vide'
    if champ == 'ancien_compte':
        seuil = seuil_mois or SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT
        return (
            'Ancien compte : inactif, sans prêt en cours, aucune activité '
            f'depuis plus de {seuil} mois'
        )
    if champ == 'compte_actif':
        return 'Le compte est actif' if valeur == 'oui' else "Le compte n'est pas actif"
    if champ == 'fiche_archivee':
        return 'La fiche est archivée' if valeur == 'oui' else "La fiche n'est pas archivée"
    if champ == 'type':
        return f'Le type est « {TYPE_LIBELLES.get(valeur, valeur)} »'
    if champ == 'situation':
        return f'La correspondance est : {SITUATION_LIBELLES.get(valeur, valeur)}'
    champ_libelle = CONDITIONS[champ]['libelle']
    op = OPERATEURS_LIBELLES.get(operateur, operateur)
    if champ == 'classe':
        return f'La classe {op} « {valeur} »'
    return f'{champ_libelle} {op} « {valeur} »'


def libelle_conditions(conditions: list[dict], seuil_mois: int | None = None) -> str:
    return ' ET '.join(
        libelle_condition(c, seuil_mois) for c in conditions)


def portee_condition(condition: dict) -> str:
    definition = CONDITIONS.get(condition.get('champ'), {})
    return definition.get('portee', '')


def decrire_conditions(conditions: list[dict],
                       seuil_mois: int | None = None) -> list[dict]:
    """Conditions prêtes pour l'affichage (phrase + portée nom/prénom/les deux)."""
    return [
        {
            'champ': c.get('champ', ''),
            'portee': portee_condition(c),
            'libelle': libelle_condition(c, seuil_mois),
            'valeur': c.get('valeur', ''),
            'operateur': c.get('operateur', ''),
        }
        for c in conditions or []
    ]


# ── Accès aux données ─────────────────────────────────────────

def _connexion(conn=None):
    return conn if conn is not None else models.get_db()


def get_seuil_ancien_compte(conn=None):
    """Seuil en mois du critère « ancien compte », lu en base à chaque appel.

    Stocké dans ``annuaire_meta`` avec les règles : le modifier dans l'écran
    suffit, sans redémarrage. Valeur par défaut : 10 mois.
    """
    propre = conn is None
    conn = _connexion(conn)
    try:
        row = conn.execute(
            'SELECT value FROM annuaire_meta WHERE key=?',
            (_META_SEUIL_ANCIEN_COMPTE,)).fetchone()
    except Exception:
        row = None
    finally:
        if propre:
            conn.close()
    if row is None:
        return SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT
    try:
        valeur = int(str(row['value']).strip())
    except (TypeError, ValueError):
        return SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT
    if (valeur < SEUIL_ANCIEN_COMPTE_MOIS_MIN
            or valeur > SEUIL_ANCIEN_COMPTE_MOIS_MAX):
        return SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT
    return valeur


def set_seuil_ancien_compte(mois, conn=None):
    """Enregistre le seuil en mois dans ``annuaire_meta`` (validation 1..60)."""
    try:
        valeur = int(str(mois).strip())
    except (TypeError, ValueError):
        return False, 'Seuil invalide : indiquez un nombre entier de mois.'
    if (valeur < SEUIL_ANCIEN_COMPTE_MOIS_MIN
            or valeur > SEUIL_ANCIEN_COMPTE_MOIS_MAX):
        return False, (
            'Le seuil doit être compris entre '
            f'{SEUIL_ANCIEN_COMPTE_MOIS_MIN} et '
            f'{SEUIL_ANCIEN_COMPTE_MOIS_MAX} mois.')
    propre = conn is None
    conn = _connexion(conn)
    try:
        conn.execute(
            'INSERT INTO annuaire_meta (key, value) VALUES (?, ?) '
            'ON CONFLICT(key) DO UPDATE SET value = excluded.value',
            (_META_SEUIL_ANCIEN_COMPTE, str(valeur)))
        if propre:
            conn.commit()
        return True, ''
    finally:
        if propre:
            conn.close()


def _meme_json(a, b) -> bool:
    return (
        json.dumps(a, sort_keys=True, ensure_ascii=False)
        == json.dumps(b, sort_keys=True, ensure_ascii=False)
    )


def migrer_ancien_compte(conn=None):
    """Remplace l'ancienne condition « compte inactif » par « ancien compte ».

    Ne touche que la règle dont les conditions sont encore exactement celles
    livrées (``compte_actif = non``) : une règle personnalisée par Steven
    n'est jamais modifiée. Idempotent.
    """
    propre = conn is None
    conn = _connexion(conn)
    try:
        rows = conn.execute(
            'SELECT id, nom, conditions_json FROM annuaire_regles_tri '
            "WHERE action = 'ignorer'").fetchall()
        modifiees = 0
        for row in rows:
            try:
                conditions = json.loads(row['conditions_json'] or '[]')
            except (TypeError, ValueError):
                continue
            if not _meme_json(conditions, _CONDITION_INACTIF_ANCIENNE):
                continue
            nom = row['nom']
            if nom == _NOM_REGLE_INACTIF_ANCIENNE:
                nom = _NOM_REGLE_ANCIEN_COMPTE
            conn.execute(
                'UPDATE annuaire_regles_tri SET nom=?, conditions_json=?, '
                'modifie_le=CURRENT_TIMESTAMP WHERE id=?',
                (nom, json.dumps(
                    _CONDITION_ANCIEN_COMPTE, ensure_ascii=False),
                 int(row['id'])))
            modifiees += 1
        if propre and modifiees:
            conn.commit()
        return modifiees
    finally:
        if propre:
            conn.close()


def initialiser_regles_si_vide(conn=None):
    """Insère la liste initiale (désactivée) une seule fois, si la table est vide.

    Un marqueur dans ``annuaire_meta`` empêche de réinsérer les règles après
    que Steven les a toutes supprimées volontairement.
    """
    propre = conn is None
    conn = _connexion(conn)
    try:
        modifiees = migrer_ancien_compte(conn)
        seuil_init = conn.execute(
            'SELECT 1 FROM annuaire_meta WHERE key=?',
            (_META_SEUIL_ANCIEN_COMPTE,)).fetchone() is None
        if seuil_init:
            conn.execute(
                'INSERT INTO annuaire_meta (key, value) VALUES (?, ?)',
                (_META_SEUIL_ANCIEN_COMPTE,
                 str(SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT)))
        deja = conn.execute(
            "SELECT value FROM annuaire_meta "
            "WHERE key = 'regles_tri_initialisees'").fetchone()
        if deja is not None:
            if propre and (modifiees or seuil_init):
                conn.commit()
            return 0
        existe = conn.execute(
            'SELECT COUNT(*) AS n FROM annuaire_regles_tri').fetchone()['n']
        if not existe:
            for ordre, regle in enumerate(REGLES_INITIALES, start=1):
                conn.execute(
                    'INSERT INTO annuaire_regles_tri '
                    '(nom, conditions_json, action, actif, ordre) '
                    'VALUES (?, ?, ?, 0, ?)',
                    (regle['nom'],
                     json.dumps(regle['conditions'], ensure_ascii=False),
                     regle['action'], ordre))
        conn.execute(
            "INSERT INTO annuaire_meta (key, value) "
            "VALUES ('regles_tri_initialisees', '1') "
            "ON CONFLICT(key) DO UPDATE SET value = '1'")
        if propre:
            conn.commit()
        return len(REGLES_INITIALES) if not existe else 0
    finally:
        if propre:
            conn.close()


def _ligne_vers_regle(row, seuil_mois=None) -> dict:
    try:
        conditions = json.loads(row['conditions_json'] or '[]')
    except (TypeError, ValueError):
        conditions = []
    if not isinstance(conditions, list):
        conditions = []
    conditions = [
        c for c in conditions
        if isinstance(c, dict) and c.get('champ') in CONDITIONS
    ]
    if seuil_mois is None:
        seuil_mois = SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT
    action = str(row['action'] or '')
    definition = ACTIONS.get(action, {})
    return {
        'id': row['id'],
        'nom': row['nom'],
        'conditions': conditions,
        'conditions_json': row['conditions_json'] or '[]',
        'conditions_libelle': libelle_conditions(conditions, seuil_mois),
        'conditions_detail': decrire_conditions(conditions, seuil_mois),
        'action': action,
        'action_libelle': definition.get('libelle', action),
        'action_court': definition.get('court', action),
        'action_icone': definition.get('icone', ''),
        'action_famille': definition.get('famille', ''),
        'actif': bool(row['actif']),
        'ordre': row['ordre'],
        'cree_le': row['cree_le'] or '',
        'modifie_le': row['modifie_le'] or '',
    }


def list_regles(conn=None):
    propre = conn is None
    conn = _connexion(conn)
    try:
        seuil = get_seuil_ancien_compte(conn)
        rows = conn.execute(
            'SELECT * FROM annuaire_regles_tri ORDER BY ordre, id').fetchall()
        return [_ligne_vers_regle(r, seuil) for r in rows]
    finally:
        if propre:
            conn.close()


def get_regle(regle_id, conn=None):
    propre = conn is None
    conn = _connexion(conn)
    try:
        seuil = get_seuil_ancien_compte(conn)
        row = conn.execute(
            'SELECT * FROM annuaire_regles_tri WHERE id=?',
            (int(regle_id),)).fetchone()
        return _ligne_vers_regle(row, seuil) if row else None
    finally:
        if propre:
            conn.close()


def _prochain_ordre(conn):
    row = conn.execute(
        'SELECT COALESCE(MAX(ordre), 0) + 1 AS n FROM annuaire_regles_tri'
    ).fetchone()
    return int(row['n'])


def _valider_regle(nom, conditions, action):
    nom = str(nom or '').strip()
    if not nom:
        erreur = 'Le nom de la règle est obligatoire.'
    elif len(nom) > 120:
        erreur = 'Nom de règle trop long (120 caractères max).'
    else:
        erreur = ''
    if not erreur and action not in ACTIONS:
        erreur = 'Action inconnue.'
    conditions_propres, erreur_conditions = valider_conditions(conditions)
    if not erreur and erreur_conditions:
        erreur = erreur_conditions
    return nom, conditions_propres, erreur


def creer_regle(nom, conditions, action, actif=False, conn=None):
    nom, conditions_propres, erreur = _valider_regle(nom, conditions, action)
    if erreur:
        return None, erreur
    propre = conn is None
    conn = _connexion(conn)
    try:
        ordre = _prochain_ordre(conn)
        cur = conn.execute(
            'INSERT INTO annuaire_regles_tri '
            '(nom, conditions_json, action, actif, ordre, modifie_le) '
            'VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)',
            (nom, json.dumps(conditions_propres, ensure_ascii=False),
             action, 1 if actif else 0, ordre))
        if propre:
            conn.commit()
        return cur.lastrowid, ''
    finally:
        if propre:
            conn.close()


def modifier_regle(regle_id, nom, conditions, action, conn=None):
    if not get_regle(regle_id, conn=conn):
        return False, 'Règle introuvable.'
    nom, conditions_propres, erreur = _valider_regle(nom, conditions, action)
    if erreur:
        return False, erreur
    propre = conn is None
    conn = _connexion(conn)
    try:
        conn.execute(
            'UPDATE annuaire_regles_tri SET nom=?, conditions_json=?, '
            'action=?, modifie_le=CURRENT_TIMESTAMP WHERE id=?',
            (nom, json.dumps(conditions_propres, ensure_ascii=False),
             action, int(regle_id)))
        if propre:
            conn.commit()
        return True, ''
    finally:
        if propre:
            conn.close()


def basculer_regle(regle_id, conn=None):
    regle = get_regle(regle_id, conn=conn)
    if not regle:
        return None, 'Règle introuvable.'
    propre = conn is None
    conn = _connexion(conn)
    try:
        nouvel_actif = not regle['actif']
        conn.execute(
            'UPDATE annuaire_regles_tri SET actif=?, '
            'modifie_le=CURRENT_TIMESTAMP WHERE id=?',
            (1 if nouvel_actif else 0, int(regle_id)))
        if not nouvel_actif:
            # Une règle désactivée ne doit plus laisser de classement actif.
            conn.execute(
                'DELETE FROM annuaire_tri_classements WHERE regle_id=?',
                (int(regle_id),))
        if propre:
            conn.commit()
        return nouvel_actif, ''
    finally:
        if propre:
            conn.close()


def supprimer_regle(regle_id, conn=None):
    regle = get_regle(regle_id, conn=conn)
    if not regle:
        return False, 'Règle introuvable.'
    propre = conn is None
    conn = _connexion(conn)
    try:
        conn.execute(
            'DELETE FROM annuaire_tri_classements WHERE regle_id=?',
            (int(regle_id),))
        conn.execute(
            'DELETE FROM annuaire_regles_tri WHERE id=?', (int(regle_id),))
        conn.execute(
            'UPDATE annuaire_regles_tri SET ordre=ordre-1 WHERE ordre > ?',
            (regle['ordre'],))
        if propre:
            conn.commit()
        return True, ''
    finally:
        if propre:
            conn.close()


def deplacer_regle(regle_id, direction, conn=None):
    """Réordonne : direction vaut -1 (monter) ou +1 (descendre)."""
    if direction not in (-1, 1):
        return False, 'Direction invalide.'
    regle = get_regle(regle_id, conn=conn)
    if not regle:
        return False, 'Règle introuvable.'
    propre = conn is None
    conn = _connexion(conn)
    try:
        rows = conn.execute(
            'SELECT id, ordre FROM annuaire_regles_tri '
            'ORDER BY ordre, id').fetchall()
        ids = [r['id'] for r in rows]
        try:
            index = ids.index(int(regle_id))
        except ValueError:
            return False, 'Règle introuvable.'
        cible = index + direction
        if cible < 0 or cible >= len(ids):
            return False, ('La règle est déjà en première position.'
                           if direction < 0 else
                           'La règle est déjà en dernière position.')
        ids[index], ids[cible] = ids[cible], ids[index]
        for position, identifiant in enumerate(ids, start=1):
            conn.execute(
                'UPDATE annuaire_regles_tri SET ordre=? WHERE id=?',
                (position, identifiant))
        if propre:
            conn.commit()
        return True, ''
    finally:
        if propre:
            conn.close()


def list_classements(conn=None):
    propre = conn is None
    conn = _connexion(conn)
    try:
        rows = conn.execute(
            'SELECT * FROM annuaire_tri_classements '
            'ORDER BY cible_type, cible_id').fetchall()
        out = []
        for row in rows:
            action = str(row['action'] or '')
            definition = ACTIONS.get(action, {})
            out.append({
                'cible_type': row['cible_type'],
                'cible_id': row['cible_id'],
                'regle_id': row['regle_id'],
                'regle_nom': row['regle_nom'],
                'action': action,
                'action_libelle': definition.get('libelle', action),
                'action_court': definition.get('court', action),
                'applique_le': row['applique_le'] or '',
            })
        return out
    finally:
        if propre:
            conn.close()


def classements_pour_fiches(conn=None):
    """Classements appliqués indexés par identifiant de fiche Annuaire."""
    propre = conn is None
    conn = _connexion(conn)
    try:
        return {
            row['cible_id']: row
            for row in list_classements(conn=conn)
            if row['cible_type'] == 'fiche'
        }
    finally:
        if propre:
            conn.close()


# ── Lecture des comptes pour l'évaluation ─────────────────────

def comptes_depuis_fiches(fiches: list[dict]) -> list[dict]:
    comptes = []
    for fiche in fiches or []:
        comptes.append({
            'cible_type': 'fiche',
            'cible_id': str(fiche.get('id') or ''),
            'nom': str(fiche.get('nom') or ''),
            'prenom': str(fiche.get('prenom') or ''),
            'type_code': str(fiche.get('type_code') or ''),
            'classe': str(fiche.get('classe') or ''),
            'actif': None,  # « compte actif » vise le compte local (PretGo)
            'pret_en_cours': False,
            'derniere_activite': '',
            'archive': str(fiche.get('statut') or '') == 'archive',
            'situation': '',
            'affiche': (str(fiche.get('nom') or '')
                        + (' ' + str(fiche.get('prenom') or '')
                           if fiche.get('prenom') else '')).strip(),
            'source': 'Annuaire',
        })
    return comptes


def comptes_depuis_pretgo(bruts: list[dict]) -> list[dict]:
    correspondance = {
        'a_confirmer': 'candidat_unique',
        'ambigu': 'plusieurs_candidats',
        'sans_fiche': 'aucun_candidat',
        'relie': 'relie',
    }
    categories = {
        'eleve': 'eleve',
        'enseignant': 'enseignant',
        'non_enseignant': 'personnel',
        'personnel': 'personnel',
    }
    comptes = []
    for brut in bruts or []:
        if not isinstance(brut, dict):
            continue
        cible_id = str(brut.get('id') or '').strip()
        if not cible_id:
            continue
        nom = str(brut.get('nom') or '')
        prenom = str(brut.get('prenom') or '')
        situation = str(brut.get('situation') or '')
        if situation in correspondance:
            situation = correspondance[situation]
        comptes.append({
            'cible_type': 'pretgo',
            'cible_id': cible_id,
            'nom': nom,
            'prenom': prenom,
            'type_code': categories.get(
                str(brut.get('categorie') or ''), str(brut.get('categorie') or '')),
            'classe': str(brut.get('classe') or ''),
            'actif': bool(brut.get('actif')),
            'pret_en_cours': bool(brut.get('pret_en_cours')),
            'derniere_activite': str(brut.get('derniere_activite') or ''),
            'archive': bool(brut.get('fiche_archivee')),
            'situation': situation,
            'affiche': (nom + (' ' + prenom if prenom else '')).strip(),
            'source': 'PretGo',
        })
    return comptes


def _http_get_json(url: str, token: str, timeout: float):
    requete = urllib.request.Request(
        url,
        headers={
            'Accept': 'application/json',
            'X-FabSuite-Token': token,
        },
        method='GET',
    )
    with urllib.request.urlopen(requete, timeout=timeout) as reponse:
        charge = reponse.read()
    return json.loads(charge.decode('utf-8'))


def _pretgo_config():
    try:
        from flask import current_app
        config = current_app.config
    except Exception:
        config = {}
    url = str(config.get('PRETGO_URL') or os.environ.get('PRETGO_URL') or '').strip()
    token = str(
        config.get('PRETGO_API_TOKEN')
        or os.environ.get('PRETGO_API_TOKEN') or ''
    ).strip()
    try:
        timeout = float(
            config.get('FABHOME_PRETGO_TIMEOUT')
            or os.environ.get('FABHOME_PRETGO_TIMEOUT') or 3.0)
    except (TypeError, ValueError):
        timeout = 3.0
    timeout = max(0.5, min(timeout, 8.0))
    return url.rstrip('/'), token, timeout


def recuperer_comptes_pretgo():
    """Lit les comptes PretGo via l'API inter-apps, en lecture seule.

    Renvoie ``(comptes, avertissement)``. En cas d'indisponibilité, la liste
    est vide et l'avertissement est lisible : l'aperçu continue sur les fiches
    de l'Annuaire.
    """
    url, token, timeout = _pretgo_config()
    if not url or not token:
        return [], (
            'PretGo non configuré pour FabHome : aperçu limité aux fiches '
            "de l'Annuaire.")
    try:
        charge = _http_get_json(
            url + '/api/fabsuite/comptes-annuaire', token, timeout)
    except Exception:
        return [], (
            'PretGo indisponible : aperçu limité aux fiches de l’Annuaire.')
    if not isinstance(charge, dict) or not isinstance(charge.get('comptes'), list):
        return [], (
            'Réponse PretGo illisible : aperçu limité aux fiches de '
            "l'Annuaire.")
    return comptes_depuis_pretgo(charge['comptes']), ''


def charger_comptes(conn=None):
    """Charge fiches Annuaire + comptes PretGo pour l'aperçu (lecture seule)."""
    propre = conn is None
    conn = _connexion(conn)
    try:
        fiches = [dict(r) for r in conn.execute(
            'SELECT id, nom, prenom, type_code, classe, statut '
            'FROM annuaire_humains ORDER BY id').fetchall()]
    finally:
        if propre:
            conn.close()
    comptes_pretgo, avertissement = recuperer_comptes_pretgo()
    return (
        comptes_depuis_fiches(fiches) + comptes_pretgo,
        len(fiches), len(comptes_pretgo), avertissement,
    )


# ── Évaluation (pure, sans écriture) ──────────────────────────

def _date_ou_none(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur or '').strip()
    if len(texte) < 10:
        return None
    try:
        return date.fromisoformat(texte[:10])
    except ValueError:
        return None


def _retirer_mois(jour: date, mois: int) -> date:
    """Recule d'un nombre de mois calendaires (jour borné au mois cible)."""
    total = jour.year * 12 + (jour.month - 1) - int(mois)
    annee, index = divmod(total, 12)
    mois_cible = index + 1
    dernier_jour = calendar.monthrange(annee, mois_cible)[1]
    return date(annee, mois_cible, min(jour.day, dernier_jour))


def _date_reference(maintenant=None) -> date:
    return _date_ou_none(maintenant) or date.today()


def condition_correspond(compte: dict, condition: dict,
                         seuil_mois=None, maintenant=None) -> bool:
    champ = condition.get('champ')
    operateur = condition.get('operateur')
    valeur = str(condition.get('valeur') or '')
    if champ in _FIELDS_TEXTE:
        if champ == 'nom':
            textes = [compte.get('nom', '')]
        elif champ == 'prenom':
            textes = [compte.get('prenom', '')]
        else:
            textes = [compte.get('nom', ''), compte.get('prenom', '')]
        return any(
            _texte_correspond(str(texte or ''), operateur, valeur)
            for texte in textes
        )
    if champ == 'compte_actif':
        actif = compte.get('actif')
        if actif is None:
            return False
        return bool(actif) == (valeur == 'oui')
    if champ == 'ancien_compte':
        # Recalculé à chaque évaluation : aucune date fixe n'est stockée.
        if compte.get('actif') is not False:
            return False
        if compte.get('pret_en_cours') is not False:
            return False
        derniere = _date_ou_none(compte.get('derniere_activite'))
        if derniere is None:
            return False
        seuil = seuil_mois or SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT
        limite = _retirer_mois(_date_reference(maintenant), seuil)
        return derniere < limite
    if champ == 'fiche_archivee':
        return bool(compte.get('archive')) == (valeur == 'oui')
    if champ == 'type':
        return str(compte.get('type_code') or '') == valeur
    if champ == 'classe':
        return _texte_correspond(str(compte.get('classe') or ''), operateur, valeur)
    if champ == 'nom_sans_lettre':
        return not normaliser_lettres(compte.get('nom', ''))
    if champ == 'prenom_vide':
        return not str(compte.get('prenom') or '').strip()
    if champ == 'situation':
        return str(compte.get('situation') or '') == valeur
    return False


def regle_correspond(compte: dict, regle: dict,
                     seuil_mois=None, maintenant=None) -> bool:
    conditions = regle.get('conditions') or []
    if not conditions:
        return False
    return all(
        condition_correspond(compte, c, seuil_mois, maintenant)
        for c in conditions
    )


def evaluer(comptes: list[dict], regles: list[dict], actives_seulement=True,
            seuil_mois=None, maintenant=None):
    """Applique les règles dans l'ordre : la première condition vraie classe.

    Aucune écriture. Renvoie un dict avec les classements retenus, les
    compteurs par action et les comptes touchés par chaque règle.
    """
    regles_triees = sorted(regles or [], key=lambda r: (r.get('ordre', 0),
                                                        r.get('id', 0)))
    utiles = [
        r for r in regles_triees
        if not actives_seulement or r.get('actif')
    ]
    resultats = []
    par_regle = {
        r['id']: {'regle': r, 'comptes': []} for r in regles_triees
    }
    compteurs = {action: 0 for action in ACTION_ORDER}
    familles = {cle: 0 for cle in
                ('a_part', 'ignore', 'a_confirmer', 'lien_interdit',
                 'a_rattacher')}
    par_source = {}
    for compte in comptes or []:
        for regle in utiles:
            if regle_correspond(compte, regle, seuil_mois, maintenant):
                resultats.append({
                    'cible_type': compte.get('cible_type'),
                    'cible_id': compte.get('cible_id'),
                    'regle_id': regle['id'],
                    'regle_nom': regle['nom'],
                    'action': regle['action'],
                    'affiche': compte.get('affiche', ''),
                    'source': compte.get('source', ''),
                })
                par_regle[regle['id']]['comptes'].append(compte)
                compteurs[regle['action']] = compteurs.get(regle['action'], 0) + 1
                famille = ACTIONS.get(regle['action'], {}).get('famille', '')
                if famille in familles:
                    familles[famille] += 1
                source = compte.get('source', '')
                par_source[source] = par_source.get(source, 0) + 1
                break
    return {
        'classements': resultats,
        'compteurs': compteurs,
        'familles': familles,
        'total': len(resultats),
        'par_source': par_source,
        'par_regle': par_regle,
    }


def correspondances_par_regle(comptes: list[dict], regles: list[dict],
                               seuil_mois=None, maintenant=None):
    """Nombre de comptes correspondant aux conditions de chaque règle."""
    out = {}
    for regle in regles or []:
        out[regle['id']] = sum(
            1 for compte in comptes or []
            if regle_correspond(compte, regle, seuil_mois, maintenant)
        )
    return out


def simuler_apercu(conn=None, maintenant=None):
    """Aperçu complet sans écriture : actif réel + simulation des inactives."""
    propre = conn is None
    conn = _connexion(conn)
    try:
        seuil = get_seuil_ancien_compte(conn)
        regles = list_regles(conn=conn)
        comptes, nb_fiches, nb_pretgo, avertissement = charger_comptes(conn=conn)
    finally:
        if propre:
            conn.close()
    actif = evaluer(comptes, regles, actives_seulement=True,
                    seuil_mois=seuil, maintenant=maintenant)
    simulation = evaluer(comptes, regles, actives_seulement=False,
                         seuil_mois=seuil, maintenant=maintenant)
    correspondances = correspondances_par_regle(
        comptes, regles, seuil_mois=seuil, maintenant=maintenant)
    for regle in regles:
        regle['comptes_concernes'] = correspondances.get(regle['id'], 0)
    return {
        'regles': regles,
        'nb_regles': len(regles),
        'nb_actives': sum(1 for r in regles if r['actif']),
        'actif': actif,
        'simulation': simulation,
        'correspondances': correspondances,
        'nb_fiches': nb_fiches,
        'nb_pretgo': nb_pretgo,
        'avertissement': avertissement,
        'actions': ACTIONS,
        'seuil_ancien_compte_mois': seuil,
    }


# ── Bilan inter-apps : compteurs de l'écran de correspondance ─

def _fabtrack_config():
    try:
        from flask import current_app
        config = current_app.config
    except Exception:
        config = {}
    url = str(
        config.get('FABTRACK_URL') or os.environ.get('FABTRACK_URL') or ''
    ).strip().rstrip('/')
    token = str(
        config.get('PRETGO_API_TOKEN')
        or os.environ.get('PRETGO_API_TOKEN') or ''
    ).strip()
    try:
        timeout = float(
            config.get('FABHOME_PRETGO_TIMEOUT')
            or os.environ.get('FABHOME_PRETGO_TIMEOUT') or 2.0)
    except (TypeError, ValueError):
        timeout = 2.0
    return url, token, max(0.5, min(timeout, 5.0))


def _compteurs_app(url, token, timeout, nom):
    if not url or not token:
        return {
            'disponible': False, 'present': False, 'compteurs': {},
            'erreur': nom + ' non configuré pour FabHome.',
        }
    try:
        charge = _http_get_json(
            url.rstrip('/') + '/api/fabsuite/compteurs-correspondance?fresh=1',
            token, timeout)
    except Exception:
        return {
            'disponible': False, 'present': False, 'compteurs': {},
            'erreur': nom + ' indisponible.',
        }
    if not isinstance(charge, dict) or not isinstance(
            charge.get('compteurs'), dict):
        return {
            'disponible': False, 'present': False, 'compteurs': {},
            'erreur': nom + ' : réponse de compteurs illisible.',
        }
    return {
        'disponible': True,
        'present': bool(charge.get('present', True)),
        'compteurs': charge['compteurs'],
        'compteurs_actifs': (
            charge.get('compteurs_actifs')
            if isinstance(charge.get('compteurs_actifs'), dict) else {}
        ),
        'erreur': '',
    }


def lire_compteurs_correspondance():
    """Lit les compteurs effectifs de PretGo et FabTrack (lecture seule).

    Sert au bilan avant/après du bouton « Appliquer ». Une application
    injoignable n'empêche jamais l'application des règles ; son état est
    simplement signalé dans le bilan.
    """
    url_pretgo, token_pretgo, timeout_pretgo = _pretgo_config()
    url_fabtrack, token_fabtrack, timeout_fabtrack = _fabtrack_config()
    return {
        'pretgo': _compteurs_app(
            url_pretgo, token_pretgo, timeout_pretgo, 'PretGo'),
        'fabtrack': _compteurs_app(
            url_fabtrack, token_fabtrack, timeout_fabtrack, 'FabTrack'),
    }


# ── Application (écriture séparée, jamais de lien) ────────────

def appliquer_regles(conn=None, maintenant=None):
    """Écrit les classements des règles ACTIVES, sans toucher aux liens.

    Remplace uniquement ``annuaire_tri_classements``. Une règle inactive n'a
    aucun effet. Sans règle active, rien n'est écrit.
    """
    propre = conn is None
    conn = _connexion(conn)
    try:
        regles = list_regles(conn=conn)
        actives = [r for r in regles if r['actif']]
        if not actives:
            return {
                'ok': False,
                'erreur': "Aucune règle active : rien n'a été appliqué.",
                'modifies': 0, 'ajoutes': 0, 'changes': 0, 'retires': 0,
                'total': 0,
            }
        comptes, _, _, avertissement = charger_comptes(conn=conn)
        if avertissement:
            return {
                'ok': False,
                'erreur': (
                    'Lecture incomplète : ' + avertissement +
                    " Rien n'a été appliqué."
                ),
                'modifies': 0, 'ajoutes': 0, 'changes': 0, 'retires': 0,
                'total': 0, 'avertissement': avertissement,
            }
        seuil = get_seuil_ancien_compte(conn)
        maintenant = maintenant or datetime.now().isoformat(timespec='seconds')
        resultat = evaluer(comptes, regles, actives_seulement=True,
                           seuil_mois=seuil, maintenant=maintenant)
        avant = lire_compteurs_correspondance()
        anciens = {
            (row['cible_type'], row['cible_id']): row
            for row in conn.execute(
                'SELECT cible_type, cible_id, regle_id, regle_nom, action '
                'FROM annuaire_tri_classements').fetchall()
        }
        nouveaux = {
            (item['cible_type'], item['cible_id']): item
            for item in resultat['classements']
        }
        ajoutes = changes = retires = 0
        for cle, item in nouveaux.items():
            ancien = anciens.get(cle)
            if ancien is None:
                ajoutes += 1
            elif (
                ancien['regle_id'] != item['regle_id']
                or ancien['action'] != item['action']
                or ancien['regle_nom'] != item['regle_nom']
            ):
                changes += 1
        retires = sum(1 for cle in anciens if cle not in nouveaux)
        conn.execute('DELETE FROM annuaire_tri_classements')
        for item in resultat['classements']:
            conn.execute(
                'INSERT INTO annuaire_tri_classements '
                '(cible_type, cible_id, regle_id, regle_nom, action, applique_le) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (item['cible_type'], item['cible_id'], item['regle_id'],
                 item['regle_nom'], item['action'], maintenant))
        if propre:
            conn.commit()
        apres = lire_compteurs_correspondance()
        compteurs_actions = {
            action: int((resultat.get('compteurs') or {}).get(action, 0))
            for action in ACTION_ORDER
        }
        bilan = {
            'compteurs_actions': compteurs_actions,
            'total': len(nouveaux),
            'ajoutes': ajoutes,
            'changes': changes,
            'retires': retires,
            'modifies': ajoutes + changes + retires,
            'regles_actives': len(actives),
            'correspondance': {'avant': avant, 'apres': apres},
        }
        return {
            'ok': True,
            'erreur': '',
            'modifies': ajoutes + changes + retires,
            'ajoutes': ajoutes,
            'changes': changes,
            'retires': retires,
            'total': len(nouveaux),
            'regles_actives': len(actives),
            'avertissement': avertissement,
            'resultat': resultat,
            'bilan': bilan,
        }
    except Exception:
        if propre:
            conn.rollback()
        raise
    finally:
        if propre:
            conn.close()


# ── API inter-apps : classements appliqués ────────────────────

def classements_pour_apps(conn=None):
    """Contrat JSON léger pour PretGo/FabTrack (règle ayant classé un compte)."""
    return {
        'classements': [
            {
                'cible_type': c['cible_type'],
                'cible_id': c['cible_id'],
                'regle_id': c['regle_id'],
                'regle_nom': c['regle_nom'],
                'action': c['action'],
                'action_libelle': c['action_libelle'],
                'applique_le': c['applique_le'],
            }
            for c in list_classements(conn=conn)
        ],
    }
