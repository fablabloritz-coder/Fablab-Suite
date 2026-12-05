"""FabBoard — Planning d'affichage des slides.

Règles (une seule amélioration à la fois) :

- Une slide sans planning reste affichée en permanence : par défaut, rien ne
  change pour les installations existantes.
- Une slide planifiée n'est éligible que certains jours et dans une plage
  horaire. Les plages qui passent minuit (22:00 → 06:00) sont acceptées.
- Dès qu'une slide d'un écran a un planning, la slide de repli de cet écran
  devient obligatoire. Elle ne participe pas au cycle normal et n'est
  affichée que si aucune autre slide ne s'applique.
- Entre plusieurs slides éligibles, la priorité la plus haute passe d'abord,
  puis l'ordre de la liste.
"""

import json

JOURS_SEMAINE = {
    1: 'Lundi',
    2: 'Mardi',
    3: 'Mercredi',
    4: 'Jeudi',
    5: 'Vendredi',
    6: 'Samedi',
    7: 'Dimanche',
}


def _heure(value, libelle):
    """Normalise une heure HH:MM ; retourne None si vide ou invalide."""
    if value in (None, ''):
        return None
    texte = str(value).strip()
    morceaux = texte.split(':')
    if len(morceaux) != 2:
        raise ValueError(f'{libelle} invalide (format attendu HH:MM)')
    try:
        heures, minutes = int(morceaux[0]), int(morceaux[1])
    except ValueError:
        raise ValueError(f'{libelle} invalide (format attendu HH:MM)')
    if not (0 <= heures <= 23 and 0 <= minutes <= 59):
        raise ValueError(f'{libelle} invalide (format attendu HH:MM)')
    return f'{heures:02d}:{minutes:02d}'


def lire_planning(raw):
    """Décode ``planning_json`` ; une valeur illisible équivaut à aucun planning."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    try:
        return normaliser_planning(value)
    except ValueError:
        return {}


def normaliser_planning(value):
    """Valide et normalise un planning ; ``{}`` signifie « toujours affichée ».

    Lève ValueError avec un message utilisateur si la configuration est
    incohérente (heure illisible, début sans fin, plage vide...).
    """
    if value in (None, ''):
        return {}
    if not isinstance(value, dict):
        raise ValueError('Planning invalide')

    jours_bruts = value.get('jours') or []
    if not isinstance(jours_bruts, list):
        raise ValueError('Jours de planning invalides')
    jours = []
    for jour in jours_bruts:
        if isinstance(jour, bool):
            raise ValueError('Jour de planning invalide')
        try:
            jour = int(jour)
        except (TypeError, ValueError):
            raise ValueError('Jour de planning invalide')
        if jour not in JOURS_SEMAINE:
            raise ValueError('Jour de planning invalide')
        if jour not in jours:
            jours.append(jour)
    jours.sort()

    debut = _heure(value.get('debut'), 'Heure de début')
    fin = _heure(value.get('fin'), 'Heure de fin')
    if (debut is None) != (fin is None):
        raise ValueError('Renseignez le début et la fin de la plage horaire')
    if debut is not None and debut == fin:
        raise ValueError('Le début et la fin de la plage doivent être différents')

    try:
        priorite = int(value.get('priorite') or 0)
    except (TypeError, ValueError):
        raise ValueError('Priorité invalide')
    if not 0 <= priorite <= 100:
        raise ValueError('La priorité doit être comprise entre 0 et 100')

    # Une priorité seule ne planifie rien : la slide reste toujours affichée.
    if not jours and debut is None:
        return {}
    return {
        'jours': jours,
        'debut': debut,
        'fin': fin,
        'priorite': priorite,
    }


def planning_configure(planning):
    """Vrai si la slide a au moins une restriction (jours ou plage horaire)."""
    return bool(planning and (planning.get('jours') or planning.get('debut')))


def _minutes(heure):
    heures, minutes = heure.split(':')
    return int(heures) * 60 + int(minutes)


def slide_est_visible(slide, maintenant):
    """Retourne True si le planning de la slide couvre ``maintenant``."""
    planning = slide.get('planning') or {}
    if not planning_configure(planning):
        return True

    debut = planning.get('debut')
    fin = planning.get('fin')
    debut_min = _minutes(debut) if debut else 0
    fin_min = _minutes(fin) if fin else 24 * 60
    courant = maintenant.hour * 60 + maintenant.minute

    jour = maintenant.isoweekday()
    if debut_min < fin_min:
        dans_plage = debut_min <= courant < fin_min
    else:
        # Plage qui passe minuit : le jour de référence est celui du début.
        dans_plage = courant >= debut_min or courant < fin_min
        if courant < fin_min:
            jour = 7 if jour == 1 else jour - 1

    jours = planning.get('jours') or []
    return dans_plage and (not jours or jour in jours)


def resoudre_cycle(slides, repli_id, maintenant):
    """Résout les slides à afficher pour un écran.

    Retourne ``(slides, repli_utilise, planning_actif)``. Sans planning sur
    l'écran, le cycle historique est conservé, slide de repli comprise.
    """
    slides = [s for s in slides if s.get('actif', 1) == 1]
    planning_actif = any(planning_configure(s.get('planning')) for s in slides)
    if not planning_actif:
        return sorted(slides, key=lambda s: (s.get('ordre') or 0, s.get('id') or 0)), False, False

    repli = next((s for s in slides if s.get('id') == repli_id), None)
    normales = [
        s for s in slides
        if s is not repli and slide_est_visible(s, maintenant)
    ]
    normales.sort(key=lambda s: (
        -int((s.get('planning') or {}).get('priorite') or 0),
        s.get('ordre') or 0,
        s.get('id') or 0,
    ))
    if normales:
        return normales, False, True
    if repli is not None:
        return [repli], True, True
    return [], False, True
